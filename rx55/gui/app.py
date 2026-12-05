"""Main window of the RX55 configuration GUI."""

from __future__ import annotations

import copy
import json
import logging
import sys
import traceback

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog,
                               QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMessageBox, QPushButton, QRadioButton,
                               QStackedWidget, QStatusBar, QTabBar, QToolBar, QVBoxLayout, QWidget)

from .. import gkp
from .. import keycodes as kc
from .. import protocol as P
from ..config import HostConfig
from ..daemon import EventHandler, daemon_running
from ..device import Keyboard
from ..model import NUM_PROFILES, AssignType, LockBit, Profile
from .editors import FirmwareKeyInfo, SlotEditor, StdKeyEditor
from .keyboard_view import KeyboardView

log = logging.getLogger(__name__)
WIN_BITS = (1 << LockBit.LEFT_WIN) | (1 << LockBit.RIGHT_WIN)


def diff_sections(dev: Profile, edit: Profile) -> tuple[set[str], list[int]]:
    """Sections of ``edit`` that differ from the device copy, plus macro slots."""
    s = set()
    if dev.polling_hz != edit.polling_hz:
        s.add("polling")
    if dev.keymap != edit.keymap:
        s.add("keymap")
    if dev.lock_flags != edit.lock_flags:
        s.add("lock")
    if dev.assignments != edit.assignments:
        s.add("assign")
    if dev.lighting != edit.lighting:
        s.add("lighting")
    macros = [slot for slot, a in enumerate(edit.assignments)
              if a.type == AssignType.MACRO and (dev.assignments[slot].type != AssignType.MACRO
                                                 or dev.macros.get(slot) != edit.macros.get(slot))]
    return s, macros


class DeviceWorker(QObject):
    """Runs all device I/O in a background thread."""

    loaded = Signal(object)
    applied = Signal(object)
    active_changed = Signal(int)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self):
        super().__init__()
        self.kb: Keyboard | None = None
        self.cancel = False    # set from the GUI thread on exit; reads stop early

    def _kb(self) -> Keyboard:
        if self.kb is None:
            self.kb = Keyboard.open()
        return self.kb

    def _guarded(self, fn, *args) -> None:
        try:
            fn(*args)
        except Exception as e:  # noqa: BLE001 - report everything to the UI
            log.error("device error: %s", e)
            log.debug("%s", traceback.format_exc())
            if self.kb is not None:
                self.kb.close()
                self.kb = None
            self.failed.emit(str(e))

    @Slot()
    def load(self):
        self._guarded(self._load)

    @Slot(object)
    def apply(self, jobs):
        self._guarded(self._apply, jobs)

    @Slot(int)
    def set_active(self, idx):
        self._guarded(self._set_active, idx)

    def _load(self):
        kb = self._kb()
        self.progress.emit("reading keyboard …")
        fw = kb.get_fw_version()
        active = kb.get_active_profile()
        profiles = []
        for i in range(NUM_PROFILES):
            if self.cancel:
                return
            self.progress.emit(f"reading profile {i + 1}/5 …")
            profiles.append(kb.read_profile(i))
        log.info("read 5 profiles from %s (firmware %d, active profile %d)",
                 kb.t.path, fw, active + 1)
        self.loaded.emit({"fw": fw, "active": active, "profiles": profiles, "path": kb.t.path})

    def _apply(self, jobs):
        kb = self._kb()
        done = []
        with kb.transaction():
            for idx, dev, edit, sections, macro_slots in jobs:
                self.progress.emit(f"writing profile {idx + 1} …")
                log.info("writing profile %d: %s%s", idx + 1, ", ".join(sorted(sections)) or "-",
                         f", macros {macro_slots}" if macro_slots else "")
                if "polling" in sections:
                    kb.write_polling(idx, edit.polling_hz)
                if "keymap" in sections:
                    kb.write_keymap(idx, edit.keymap, bytes(dev.matrix) if dev.matrix else None)
                if "lock" in sections:
                    kb.write_lock(idx, edit.lock_flags)
                if "assign" in sections:
                    kb.write_assignments(idx, edit.assignments)
                for slot in macro_slots:
                    kb.write_macro(idx, slot, edit.macros[slot])
                if "lighting" in sections:
                    kb.write_lighting(idx, edit.lighting)
                done.append(idx)
            if done:
                kb.set_access_code()
        self.applied.emit(done)

    def _set_active(self, idx):
        self._kb().set_active_profile(idx)
        self.active_changed.emit(idx)


class EventThread(QThread):
    """Forwards keyboard events (profile switch, brightness, Win lock)."""

    # NB: must not be called "event" - that would shadow QObject.event()
    device_event = Signal(object)

    def run(self):
        from ..hidraw import HidrawTransport
        while not self.isInterruptionRequested():
            try:
                t = HidrawTransport()
            except Exception:  # noqa: BLE001 - retry until the keyboard appears
                for _ in range(20):          # 2 s, but stay responsive to shutdown
                    if self.isInterruptionRequested():
                        return
                    self.msleep(100)
                continue
            try:
                while not self.isInterruptionRequested():
                    data = t.read_input(0.5)
                    ev = P.parse_event(data) if data else None
                    if ev:
                        self.device_event.emit(ev)
            except OSError:
                pass
            finally:
                t.close()


class MainWindow(QMainWindow):
    req_load = Signal()
    req_apply = Signal(object)
    req_active = Signal(int)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Genesis RX55 configuration")
        self.host = HostConfig.load()
        self.device: list[Profile] | None = None
        self.edit: list[Profile] = [Profile() for _ in range(NUM_PROFILES)]
        self.active = 0
        self.cur = 0
        self.busy = False

        # Widgets must only ever be created/touched in the GUI thread: create the
        # status bar now (statusBar() creates it lazily) and route every
        # cross-thread signal through a queued connection to a bound method.
        self.setStatusBar(QStatusBar(self))
        q = Qt.ConnectionType.QueuedConnection

        # worker thread
        self.thread_ = QThread(self)
        self.worker = DeviceWorker()
        self.worker.moveToThread(self.thread_)
        self.req_load.connect(self.worker.load, q)
        self.req_apply.connect(self.worker.apply, q)
        self.req_active.connect(self.worker.set_active, q)
        self.worker.loaded.connect(self._on_loaded, q)
        self.worker.applied.connect(self._on_applied, q)
        self.worker.active_changed.connect(self._on_active_changed, q)
        self.worker.failed.connect(self._on_failed, q)
        self.worker.progress.connect(self._on_progress, q)
        self.thread_.start()
        self.events = EventThread(self)
        self.events.device_event.connect(self._on_event, q)
        self.events.start()

        # acts as the daemon (launch / player keys) while no rx55 daemon runs
        self.handler = EventHandler(None, self.host, notify=False)
        self._shut_down = False
        self._build_ui()
        self.reload()

    # UI ---------------------------------------------------------------
    def _build_ui(self):
        tb = QToolBar("main")
        tb.setMovable(False)
        self.addToolBar(tb)

        def act(text, slot, shortcut=None):
            a = QAction(text, self)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            tb.addAction(a)
            return a

        self.a_reload = act("Read from keyboard", self.reload, "F5")
        self.a_apply = act("Apply", self.apply, "Ctrl+S")
        tb.addSeparator()
        act("Import .gkp…", self.import_gkp)
        act("Export .gkp…", self.export_gkp)
        tb.addSeparator()
        act("Backup…", self.backup)
        act("Restore…", self.restore)

        self.tabs = QTabBar()
        for i in range(NUM_PROFILES):
            self.tabs.addTab(f"Profile {i + 1}")
        self.tabs.currentChanged.connect(self._tab_changed)

        self.kbview = KeyboardView()
        self.kbview.selected.connect(self._key_selected)

        self.std_editor = StdKeyEditor()
        self.slot_editor = SlotEditor()
        self.fw_info = FirmwareKeyInfo()
        hint = QLabel("Click a key on the keyboard above to change what it does.")
        hint.setWordWrap(True)
        self.editor_stack = QStackedWidget()
        for w in (hint, self.std_editor, self.slot_editor, self.fw_info):
            self.editor_stack.addWidget(w)
        self.std_editor.changed.connect(self._edited)
        self.slot_editor.changed.connect(self._edited)
        key_box = QGroupBox("Selected key")
        QVBoxLayout(key_box).addWidget(self.editor_stack)

        prof_box = QGroupBox("Profile settings")
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("profile name (stored on this computer)")
        self.name_edit.textEdited.connect(self._name_changed)
        self.poll_group = QButtonGroup(self)
        poll_row = QHBoxLayout()
        for hz in (125, 500, 1000):
            rb = QRadioButton(f"{hz} Hz")
            self.poll_group.addButton(rb, hz)
            poll_row.addWidget(rb)
        self.poll_group.idClicked.connect(self._poll_changed)
        self.light_on = QCheckBox("on")
        self.light_on.toggled.connect(self._light_changed)
        self.brightness = QComboBox()
        # observed on the RX55: 1 = LEDs off, 2 = dim, 4 = bright, 8 = blinking
        for label, v in (("1 – off", 1), ("2 – dim", 2), ("3 – bright", 4),
                         ("4 – blinking", 8)):
            self.brightness.addItem(label, v)
        self.brightness.setToolTip("Same levels as the brightness key below P.\n"
                                   "The RX55 backlight is red only; colour cannot be changed.")
        self.brightness.activated.connect(self._light_changed)
        self.win_lock = QCheckBox("disable both Windows keys")
        self.win_lock.toggled.connect(self._win_changed)
        self.active_lbl = QLabel()
        self.activate_btn = QPushButton("Make active on keyboard")
        self.activate_btn.clicked.connect(lambda: self._request(self.req_active.emit, self.cur))
        reset_btn = QPushButton("Reset profile to defaults")
        reset_btn.clicked.connect(self._reset_profile)
        form = QFormLayout(prof_box)
        form.addRow("Name", self.name_edit)
        form.addRow("Polling rate", poll_row)
        light_row = QHBoxLayout()
        light_row.addWidget(self.light_on)
        light_row.addWidget(QLabel("brightness"))
        light_row.addWidget(self.brightness)
        light_row.addStretch(1)
        form.addRow("Backlight", light_row)
        form.addRow("Windows keys", self.win_lock)
        form.addRow(self.active_lbl, self.activate_btn)
        form.addRow("", reset_btn)

        bottom = QHBoxLayout()
        bottom.addWidget(key_box, 3)
        bottom.addWidget(prof_box, 2)
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.addWidget(self.tabs)
        lay.addWidget(self.kbview, 1)
        lay.addLayout(bottom)
        self.setCentralWidget(central)
        self.resize(1180, 720)
        self._refresh()

    # state helpers ------------------------------------------------------
    def _request(self, emit, *args):
        if self.busy:
            return
        self.busy = True
        self._refresh()
        emit(*args)

    def dirty_jobs(self):
        if self.device is None:
            return []
        jobs = []
        for i in range(NUM_PROFILES):
            s, m = diff_sections(self.device[i], self.edit[i])
            if s or m:
                jobs.append((i, self.device[i], copy.deepcopy(self.edit[i]), s, m))
        return jobs

    def _refresh(self):
        p = self.edit[self.cur]
        hp = self.host.profiles[self.cur]
        dirty = {j[0] for j in self.dirty_jobs()}
        for i in range(NUM_PROFILES):
            name = self.host.profiles[i].name.strip() or f"Profile {i + 1}"
            mark = ("● " if i == self.active and self.device is not None else "") + name
            self.tabs.setTabText(i, mark + (" *" if i in dirty else ""))
        slot_text = {}
        for slot, a in enumerate(p.assignments):
            if a.type == AssignType.MACRO:
                slot_text[slot] = p.macros.get(slot).name if slot in p.macros else "macro"
            elif a.type in (AssignType.SHORTCUT, AssignType.COMBO):
                slot_text[slot] = kc.format_combo(a.p1, a.p2)
            elif a.type == AssignType.LAUNCH:
                slot_text[slot] = "launch"
            elif a.type == AssignType.FIRMWARE:
                slot_text[slot] = ""
            else:
                slot_text[slot] = a.describe().split(" ", 1)[-1]
        self.kbview.set_state(p.keymap, p.lock_flags, slot_text)
        widgets = (self.name_edit, self.light_on, self.brightness, self.win_lock)
        for w in widgets:
            w.blockSignals(True)
        if self.name_edit.text() != hp.name:      # don't disturb typing
            self.name_edit.setText(hp.name)
        btn = self.poll_group.button(p.polling_hz)
        if btn:
            btn.setChecked(True)
        self.light_on.setChecked(bool(p.lighting.switch))
        i = self.brightness.findData(p.lighting.control)
        self.brightness.setCurrentIndex(i if i >= 0 else 2)
        self.win_lock.setChecked(not (p.lock_flags & WIN_BITS))
        for w in widgets:
            w.blockSignals(False)
        connected = self.device is not None
        self.a_apply.setEnabled(connected and bool(dirty) and not self.busy)
        self.a_reload.setEnabled(not self.busy)
        self.activate_btn.setEnabled(connected and not self.busy and self.cur != self.active)
        self.active_lbl.setText(f"Active on keyboard: profile {self.active + 1}"
                                if connected else "Keyboard not connected")

    def _reload_editor(self):
        sel = self.kbview.current
        p = self.edit[self.cur]
        if sel is None:
            self.editor_stack.setCurrentIndex(0)
        elif sel[0] == "std":
            self.std_editor.load(p, sel[1])
            self.editor_stack.setCurrentIndex(1)
        elif sel[1] in (2, 3, 4):
            self.fw_info.load(p, sel[1])
            self.editor_stack.setCurrentIndex(3)
        else:
            self.slot_editor.load(p, self.host.profiles[self.cur].launch, sel[1])
            self.editor_stack.setCurrentIndex(2)

    # slots ------------------------------------------------------------
    def _tab_changed(self, i):
        self.cur = i
        self._reload_editor()
        self._refresh()

    def _key_selected(self, _kind, _index):
        self._reload_editor()

    def _edited(self):
        # host-side settings (launch commands) are not part of the device diff
        self.host.save()
        self._refresh()

    def _name_changed(self):
        self.host.profiles[self.cur].name = self.name_edit.text()
        self.host.save()
        self._refresh()

    def _poll_changed(self, hz):
        self.edit[self.cur].polling_hz = hz
        self._refresh()

    def _light_changed(self, *_):
        lt = self.edit[self.cur].lighting
        lt.switch = 1 if self.light_on.isChecked() else 0
        lt.control = self.brightness.currentData()
        self._refresh()

    def _win_changed(self, disabled):
        p = self.edit[self.cur]
        p.lock_flags = (p.lock_flags & ~WIN_BITS) | (0 if disabled else WIN_BITS)
        self._reload_editor()
        self._refresh()

    def _reset_profile(self):
        p = Profile()
        p.matrix = self.edit[self.cur].matrix
        self.edit[self.cur] = p
        self._reload_editor()
        self._refresh()

    def reload(self):
        if self.dirty_jobs() and QMessageBox.question(
                self, "Discard changes?", "Discard the changes that were not applied?") \
                != QMessageBox.Yes:
            return
        self._request(self.req_load.emit)

    def apply(self):
        jobs = self.dirty_jobs()
        if jobs:
            self._request(self.req_apply.emit, jobs)
        self.host.save()

    def _on_progress(self, msg: str):
        self.statusBar().showMessage(msg)

    def _on_loaded(self, data):
        self.busy = False
        self.device = data["profiles"]
        self.edit = copy.deepcopy(self.device)
        self.active = data["active"]
        self.statusBar().showMessage(f"{data['path']} – firmware version {data['fw']}")
        self.tabs.setCurrentIndex(self.active)
        self._tab_changed(self.active)

    def _on_applied(self, done):
        self.busy = False
        for i in done:
            self.device[i] = copy.deepcopy(self.edit[i])
            if self.device[i].matrix is not None:
                self.device[i].matrix = list(kc.ui_keymap_to_matrix(self.edit[i].keymap,
                                                                    bytes(self.device[i].matrix)))
                self.edit[i].matrix = list(self.device[i].matrix)
        self.statusBar().showMessage(f"saved to keyboard ({len(done)} profile(s))", 5000)
        self._refresh()

    def _on_active_changed(self, idx):
        self.busy = False
        self.active = idx
        self._refresh()

    def _on_failed(self, msg):
        self.busy = False
        self.statusBar().showMessage(f"error: {msg}")
        if self.device is None:
            QMessageBox.warning(self, "Keyboard not available",
                                f"{msg}\n\nYou can still edit profiles and export them as .gkp.")
        else:
            QMessageBox.critical(self, "Keyboard error", msg)
        self._refresh()

    def _on_event(self, ev: P.Event):
        log.info("keyboard event: %s", ev.describe())
        if ev.code == P.EV_LAUNCH and ev.param == 0:
            self.raise_()
            self.activateWindow()
        elif ev.code in (P.EV_LAUNCH, P.EV_MEDIA):
            if daemon_running():
                log.info("handled by the rx55 daemon")
            else:
                self.handler.cfg, self.handler.active = self.host, self.active
                self.handler.handle(ev)
        if ev.code == P.EV_PROFILE and 1 <= ev.param <= 5:
            self.active = ev.param - 1
        elif self.device is not None and ev.code in (P.EV_LIGHT_LEVEL, P.EV_WINLOCK):
            # the firmware changed the active profile itself: follow it in both copies
            for prof in (self.device[self.active], self.edit[self.active]):
                if ev.code == P.EV_LIGHT_LEVEL:
                    prof.lighting.control = ev.param
                else:
                    prof.lock_flags = (prof.lock_flags & ~WIN_BITS) | (WIN_BITS if ev.param else 0)
        self.statusBar().showMessage(ev.describe(), 4000)
        self._refresh()

    # files --------------------------------------------------------------
    def import_gkp(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import profile", "", "Profiles (*.gkp)")
        if not path:
            return
        try:
            p = gkp.load(path)
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, "Import failed", str(e))
            return
        p.matrix = self.edit[self.cur].matrix
        self.edit[self.cur] = p
        hp = self.host.profiles[self.cur]
        hp.name = p.name or hp.name
        hp.launch.update({str(k): v for k, v in p.launch.items()})
        self._reload_editor()
        self._refresh()

    def export_gkp(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export profile", "profile.gkp",
                                              "Profiles (*.gkp)")
        if not path:
            return
        p = copy.deepcopy(self.edit[self.cur])
        hp = self.host.profiles[self.cur]
        p.name = hp.name or f"Profile {self.cur + 1}"
        p.launch = {int(k): v for k, v in hp.launch.items()}
        gkp.dump(p, path)

    def backup(self):
        path, _ = QFileDialog.getSaveFileName(self, "Backup all profiles", "rx55-backup.json",
                                              "JSON (*.json)")
        if path:
            with open(path, "w") as f:
                json.dump({"format": "rx55-backup-1", "active": self.active,
                           "profiles": [p.to_dict() for p in self.edit]}, f, indent=2)

    def restore(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore profiles", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path) as f:
                data = json.load(f)
            profiles = [Profile.from_dict(d) for d in data["profiles"]]
        except (OSError, ValueError, KeyError) as e:
            QMessageBox.critical(self, "Restore failed", str(e))
            return
        self.edit = profiles
        self._reload_editor()
        self._refresh()
        self.statusBar().showMessage("backup loaded – press Apply to write it to the keyboard")

    def closeEvent(self, ev):  # noqa: N802
        if self.dirty_jobs() and QMessageBox.question(
                self, "Unsaved changes", "Quit without writing the changes to the keyboard?") \
                != QMessageBox.Yes:
            ev.ignore()
            return
        self.shutdown()
        ev.accept()

    def shutdown(self):
        """Stop the background threads (idempotent; also run on aboutToQuit)."""
        if self._shut_down:
            return
        self._shut_down = True
        self.worker.cancel = True  # a running read stops after the current profile
        self.events.requestInterruption()
        self.events.wait()        # returns within ~0.5 s (read timeout / retry step)
        self.thread_.quit()
        self.thread_.wait()       # let a running read/write finish (never abort mid-write)


def main() -> None:
    import signal

    from PySide6.QtCore import QTimer
    level = logging.DEBUG if "-vv" in sys.argv else logging.INFO if "-v" in sys.argv \
        else logging.WARNING
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    app = QApplication(sys.argv)
    app.setApplicationName("rx55")
    w = MainWindow()
    app.aboutToQuit.connect(w.shutdown)
    # Ctrl+C in the terminal: close the window normally (Qt would otherwise
    # ignore the signal until the next Python callback)
    signal.signal(signal.SIGINT, lambda *_: w.close())
    tick = QTimer()
    tick.timeout.connect(lambda: None)
    tick.start(250)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
