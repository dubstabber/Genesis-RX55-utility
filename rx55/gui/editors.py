"""Editors for the selected key."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import keycodes as kc
from .. import macrotext
from ..evdev_hid import hid_from_native_scancode
from ..model import (FIRMWARE_FUNCTIONS, MOUSE_BUTTONS, AssignType, KeyAssignment, Macro,
                     Profile, default_assignment)
from .keyboard_view import LOCKABLE

_MOUSE_CODES = {1: 0xF1, 2: 0xF2, 4: 0xF3, 8: 0xF4, 16: 0xF5}   # Qt button -> RX55 code
_KEY_CHOICES = sorted(kc.HID_NAMES.items(), key=lambda kv: kv[0])


def _fill(combo: QComboBox, items) -> None:
    combo.clear()
    for code, name in items:
        combo.addItem(name, code)


def _select_data(combo: QComboBox, value) -> None:
    for i in range(combo.count()):
        if combo.itemData(i) == value:
            combo.setCurrentIndex(i)
            return


class KeyCapture(QLineEdit):
    """Click, then press a key (with modifiers): emits ``captured(mods, code)``."""

    captured = Signal(int, int)
    _MOD_BITS = {0xE0: kc.MOD_CTRL, 0xE4: kc.MOD_CTRL, 0xE1: kc.MOD_SHIFT, 0xE5: kc.MOD_SHIFT,
                 0xE2: kc.MOD_ALT, 0xE6: kc.MOD_ALT, 0xE3: kc.MOD_WIN, 0xE7: kc.MOD_WIN}

    def __init__(self, allow_mods: bool, parent=None):
        super().__init__(parent)
        self.allow_mods = allow_mods
        self.setReadOnly(True)
        self.setPlaceholderText("click here and press a key")
        self._mods = 0

    def keyPressEvent(self, ev):  # noqa: N802
        code = hid_from_native_scancode(ev.nativeScanCode())
        if code is None:
            return
        if self.allow_mods and code in self._MOD_BITS:
            self._mods |= self._MOD_BITS[code]
            return
        self.captured.emit(self._mods if self.allow_mods else 0, code)
        self._mods = 0

    def keyReleaseEvent(self, ev):  # noqa: N802
        code = hid_from_native_scancode(ev.nativeScanCode())
        if code in self._MOD_BITS:
            self._mods &= ~self._MOD_BITS[code]

    def focusOutEvent(self, ev):  # noqa: N802
        self._mods = 0
        super().focusOutEvent(ev)


class MacroRecorder(QLabel):
    """Records key and mouse presses/releases with timing while focused."""

    recorded = Signal(object)  # list[MacroEvent]

    def __init__(self, parent=None):
        super().__init__("click here to record …", parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumHeight(28)
        self.setStyleSheet("QLabel{border:1px dashed #888;border-radius:4px;padding:4px}"
                           "QLabel:focus{border:2px solid #f0a030}")
        self.events: list = []
        self._t = 0.0
        self._down: set[int] = set()

    def start(self) -> None:
        self.events, self._down, self._t = [], set(), 0.0
        self.setText("recording … click elsewhere to stop")
        self.setFocus()

    def _add(self, code: int, down: bool) -> None:
        from ..model import MacroEvent
        now = time.monotonic()
        delay = 0 if not self.events else int((now - self._t) * 1000)
        self._t = now
        self.events.append(MacroEvent(code, down, delay))
        self.setText(f"recording … {len(self.events)} events")
        if len(self.events) >= 40:
            self.clearFocus()

    def keyPressEvent(self, ev):  # noqa: N802
        code = hid_from_native_scancode(ev.nativeScanCode())
        if code is not None and not ev.isAutoRepeat() and code not in self._down:
            self._down.add(code)
            self._add(code, True)

    def keyReleaseEvent(self, ev):  # noqa: N802
        code = hid_from_native_scancode(ev.nativeScanCode())
        if code is not None and not ev.isAutoRepeat() and code in self._down:
            self._down.discard(code)
            self._add(code, False)

    def mousePressEvent(self, ev):  # noqa: N802
        if not self.hasFocus():
            self.start()
            return
        code = _MOUSE_CODES.get(int(ev.button().value))
        if code:
            self._add(code, True)

    def mouseReleaseEvent(self, ev):  # noqa: N802
        code = _MOUSE_CODES.get(int(ev.button().value))
        if code and self.hasFocus() and self.events:
            self._add(code, False)

    def focusOutEvent(self, ev):  # noqa: N802
        super().focusOutEvent(ev)
        if self.events:
            self.recorded.emit(self.events)
        self.setText("click here to record …")


class StdKeyEditor(QWidget):
    """Remap / disable one of the 104 standard keys."""

    changed = Signal()
    CATEGORIES = [("Default", None), ("Key", kc.HID_NAMES), ("Media", kc.MEDIA_NAMES),
                  ("Browser", kc.BROWSER_NAMES), ("Mouse", kc.MOUSE_NAMES)]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile: Profile | None = None
        self.ui_index = 0
        self.title = QLabel()
        self.title.setStyleSheet("font-weight:bold;font-size:14px")
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.category = QComboBox()
        for name, _ in self.CATEGORIES:
            self.category.addItem(name)
        self.target = QComboBox()
        self.capture = KeyCapture(allow_mods=False)
        self.disable = QCheckBox("Disable this key in this profile")
        form = QFormLayout()
        form.addRow("Acts as", self.category)
        form.addRow("", self.target)
        form.addRow("or press", self.capture)
        lay = QVBoxLayout(self)
        lay.addWidget(self.title)
        lay.addLayout(form)
        lay.addWidget(self.disable)
        lay.addWidget(self.note)
        lay.addStretch(1)
        self.category.currentIndexChanged.connect(self._category_changed)
        self.target.activated.connect(lambda _i: self._commit(self.target.currentData()))
        self.capture.captured.connect(lambda _m, code: self._set_code(code))
        self.disable.toggled.connect(self._disable_toggled)
        self._loading = False

    def load(self, profile: Profile, ui_index: int) -> None:
        self._loading = True
        self.profile, self.ui_index = profile, ui_index
        default = kc.UI_KEYS[ui_index]
        cur = profile.keymap[ui_index]
        self.title.setText(f"Key: {kc.code_name(default)}")
        remappable = kc.REMAPPABLE_UI[ui_index]
        for w in (self.category, self.target, self.capture):
            w.setEnabled(remappable)
        self.note.setText("" if remappable else
                          "This key is fixed in the keyboard firmware and cannot be remapped.")
        cat = 0
        if cur != default:
            for i, (_n, table) in enumerate(self.CATEGORIES[1:], 1):
                if cur in table:
                    cat = i
                    break
        self.category.setCurrentIndex(cat)
        self._category_changed(cat)
        _select_data(self.target, cur)
        bits = LOCKABLE.get(default)
        self.disable.setVisible(bool(bits))
        if bits:
            self.disable.setChecked(any(not (profile.lock_flags >> b) & 1 for b in bits))
        self._loading = False

    def _category_changed(self, i: int) -> None:
        table = self.CATEGORIES[i][1]
        self.target.setVisible(table is not None)
        if table is None:
            self.target.clear()
            if not self._loading:
                self._commit(kc.UI_KEYS[self.ui_index])
            return
        _fill(self.target, sorted(table.items(), key=lambda kv: kv[1]))
        if not self._loading and self.profile:
            _select_data(self.target, self.profile.keymap[self.ui_index])

    def _set_code(self, code: int) -> None:
        for i, (_n, table) in enumerate(self.CATEGORIES[1:], 1):
            if table and code in table:
                self.category.setCurrentIndex(i)
                break
        _select_data(self.target, code)
        self._commit(code)

    def _commit(self, code) -> None:
        if self._loading or self.profile is None or code is None:
            return
        self.profile.keymap[self.ui_index] = int(code)
        self.changed.emit()

    def _disable_toggled(self, on: bool) -> None:
        if self._loading or self.profile is None:
            return
        for b in LOCKABLE.get(kc.UI_KEYS[self.ui_index], ()):
            self.profile.lock_flags = (self.profile.lock_flags & ~(1 << b)) | ((0 if on else 1) << b)
        self.changed.emit()


class SlotEditor(QWidget):
    """Action of a programmable key (M1-M7)."""

    changed = Signal()
    KINDS = ["Default", "Shortcut", "Single key", "Media", "Browser", "Mouse",
             "Office preset", "Windows preset", "Macro", "Launch program"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile: Profile | None = None
        self.launch: dict[str, str] = {}
        self.slot = 5
        self._loading = False
        self.title = QLabel()
        self.title.setStyleSheet("font-weight:bold;font-size:14px")
        self.kind = QComboBox()
        self.kind.addItems(self.KINDS)
        self.stack = QStackedWidget()

        # pages
        self.default_lbl = QLabel()
        self.stack.addWidget(self.default_lbl)                                  # 0

        sc = QWidget()                                                          # 1
        self.mod_boxes = {bit: QCheckBox(name) for bit, name in kc.MOD_NAMES.items()}
        self.sc_key = QComboBox()
        _fill(self.sc_key, _KEY_CHOICES)
        self.sc_cap = KeyCapture(allow_mods=True)
        row = QHBoxLayout()
        for b in self.mod_boxes.values():
            row.addWidget(b)
        f = QFormLayout(sc)
        f.addRow("Modifiers", row)
        f.addRow("Key", self.sc_key)
        f.addRow("or press", self.sc_cap)
        self.stack.addWidget(sc)

        sk = QWidget()                                                          # 2
        self.sk_key = QComboBox()
        _fill(self.sk_key, _KEY_CHOICES)
        self.sk_cap = KeyCapture(allow_mods=False)
        f = QFormLayout(sk)
        f.addRow("Key", self.sk_key)
        f.addRow("or press", self.sk_cap)
        self.stack.addWidget(sk)

        self.media = QComboBox()                                                # 3
        _fill(self.media, kc.MEDIA_NAMES.items())
        self.stack.addWidget(self._wrap("Function", self.media))
        self.browser = QComboBox()                                              # 4
        _fill(self.browser, kc.BROWSER_NAMES.items())
        self.stack.addWidget(self._wrap("Function", self.browser))
        self.mouse = QComboBox()                                                # 5
        for p1, name in MOUSE_BUTTONS.items():
            self.mouse.addItem(f"{name} button", (AssignType.MOUSE, p1))
        self.mouse.addItem("left double click", (AssignType.DOUBLE_CLICK, 0))
        self.mouse.addItem("fire key (repeated left click)", (AssignType.FIRE_KEY, 0))
        self.stack.addWidget(self._wrap("Action", self.mouse))
        self.office = QComboBox()                                               # 6
        for name, v in kc.BASE_PRESETS.items():
            self.office.addItem(f"{name}  ({kc.format_combo(*v)})", v)
        self.stack.addWidget(self._wrap("Preset", self.office))
        self.winp = QComboBox()                                                 # 7
        for name, v in kc.ADVANCE_PRESETS.items():
            self.winp.addItem(f"{name}  ({kc.format_combo(*v)})", v)
        self.stack.addWidget(self._wrap("Preset", self.winp))

        mc = QWidget()                                                          # 8
        self.m_name = QLineEdit()
        self.m_name.setMaxLength(24)
        self.m_repeat = QSpinBox()
        self.m_repeat.setRange(1, 255)
        self.m_text = QPlainTextEdit()
        self.m_text.setPlaceholderText("+LeftShift h -LeftShift i 200ms Enter")
        self.m_text.setFixedHeight(64)
        self.m_rec = MacroRecorder()
        self.m_status = QLabel()
        f = QFormLayout(mc)
        f.addRow("Name", self.m_name)
        f.addRow("Repeat", self.m_repeat)
        f.addRow("Events", self.m_text)
        f.addRow("Record", self.m_rec)
        f.addRow("", self.m_status)
        self.stack.addWidget(mc)

        lc = QWidget()                                                          # 9
        self.l_cmd = QLineEdit()
        self.l_cmd.setPlaceholderText("command, e.g. firefox")
        browse = QPushButton("Browse…")
        row = QHBoxLayout()
        row.addWidget(self.l_cmd)
        row.addWidget(browse)
        self.l_status = QLabel()
        self.l_status.setWordWrap(True)
        self.l_service = QPushButton("Run launch keys in the background (start at login)")
        f = QFormLayout(lc)
        f.addRow("Command", row)
        f.addRow("", self.l_status)
        f.addRow("", self.l_service)
        self.stack.addWidget(lc)

        lay = QVBoxLayout(self)
        lay.addWidget(self.title)
        form = QFormLayout()
        form.addRow("Action", self.kind)
        lay.addLayout(form)
        lay.addWidget(self.stack)
        lay.addStretch(1)

        # signals
        self.kind.currentIndexChanged.connect(self._kind_changed)
        for b in self.mod_boxes.values():
            b.toggled.connect(self._commit)
        for c in (self.sc_key, self.sk_key, self.media, self.browser, self.mouse, self.office,
                  self.winp):
            c.currentIndexChanged.connect(self._commit)
        self.sc_cap.captured.connect(self._sc_captured)
        self.sk_cap.captured.connect(lambda _m, code: _select_data(self.sk_key, code))
        # textEdited, not editingFinished: clicking Apply or a key on the drawn
        # keyboard does not move focus, so editingFinished would never fire
        self.m_name.textEdited.connect(self._commit)
        self.m_repeat.valueChanged.connect(self._commit)
        self.m_text.textChanged.connect(self._commit)
        self.m_rec.recorded.connect(lambda evs: self.m_text.setPlainText(macrotext.format(evs)))
        self.l_cmd.textEdited.connect(self._commit)
        browse.clicked.connect(self._browse)
        self.l_service.clicked.connect(self._enable_service)

    @staticmethod
    def _wrap(label: str, w: QWidget) -> QWidget:
        page = QWidget()
        QFormLayout(page).addRow(label, w)
        return page

    # load / commit ---------------------------------------------------
    def load(self, profile: Profile, launch: dict[str, str], slot: int) -> None:
        self._loading = True
        self.profile, self.launch, self.slot = profile, launch, slot
        a = profile.assignments[slot]
        self.title.setText(f"Programmable key {kc.SLOT_NAMES[slot]}")
        self.default_lbl.setText(f"Factory default: {default_assignment(slot).describe()}")
        kind = 0
        if a != default_assignment(slot):
            t = a.type
            if t == AssignType.SHORTCUT:
                kind = 1
            elif t == AssignType.COMBO:
                v = (a.p1, a.p2)
                kind = 6 if v in kc.BASE_PRESETS.values() else 7 if v in kc.ADVANCE_PRESETS.values() else 1
            elif t == AssignType.KEY:
                kind = 2
            elif t == AssignType.MEDIA:
                kind = 4 if a.p2 in kc.BROWSER_NAMES else 3
            elif t in (AssignType.MOUSE, AssignType.DOUBLE_CLICK, AssignType.FIRE_KEY):
                kind = 5
            elif t == AssignType.MACRO:
                kind = 8
            elif t == AssignType.LAUNCH:
                kind = 9
        for bit, box in self.mod_boxes.items():
            box.setChecked(bool(a.p1 & bit) and a.type in (AssignType.SHORTCUT, AssignType.COMBO))
        _select_data(self.sc_key, a.p2)
        _select_data(self.sk_key, a.p2)
        _select_data(self.media, a.p2)
        _select_data(self.browser, a.p2)
        _select_data(self.mouse, (a.type, a.p1 if a.type == AssignType.MOUSE else 0))
        _select_data(self.office, (a.p1, a.p2))
        _select_data(self.winp, (a.p1, a.p2))
        m = profile.macros.get(slot, Macro(f"M{slot}", 1, []))
        self.m_name.setText(m.name)
        self.m_repeat.setValue(max(1, m.repeat))
        self.m_text.setPlainText(macrotext.format(m.events))
        self.l_cmd.setText(launch.get(str(slot), ""))
        self.kind.setCurrentIndex(kind)
        self.stack.setCurrentIndex(kind)
        self._loading = False
        self._update_macro_status()
        if kind == 9:
            self._update_launch_status(recheck=True)

    def _kind_changed(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        if i == 9 and not self._loading:
            self._update_launch_status(recheck=True)
        self._commit()

    def _sc_captured(self, mods: int, code: int) -> None:
        self._loading = True
        for bit, box in self.mod_boxes.items():
            box.setChecked(bool(mods & bit))
        _select_data(self.sc_key, code)
        self._loading = False
        self._commit()

    def _update_launch_status(self, recheck: bool = False) -> None:
        from .. import service
        from ..daemon import daemon_running
        if recheck or not hasattr(self, "_background"):
            self._background = daemon_running() or service.is_active()   # spawns systemctl
        cmd = self.l_cmd.text().strip()
        background = self._background
        self.l_service.setVisible(bool(cmd) and not background)
        if not cmd:
            self.l_status.setText("Enter the command to run when this key is pressed, "
                                  "then press Apply.")
            self.l_status.setStyleSheet("color:#d08000")
        elif background:
            self.l_status.setText("The rx55 background service runs this command whenever "
                                  "the key is pressed.")
            self.l_status.setStyleSheet("")
        else:
            self.l_status.setText("The command runs while this window is open. Enable the "
                                  "background service to use the key at any time.")
            self.l_status.setStyleSheet("")

    def _enable_service(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        from .. import service
        try:
            service.install_and_enable()
        except RuntimeError as e:
            QMessageBox.warning(self, "Background service", str(e))
        else:
            QMessageBox.information(self, "Background service",
                                    f"Installed and started {service.UNIT} (systemd user "
                                    f"service).\nIt starts automatically at login.\n\n"
                                    f"Unit file: {service.unit_path()}")
        self._update_launch_status(recheck=True)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Program to launch")
        if path:
            self.l_cmd.setText(path)
            self._commit()

    def _update_macro_status(self) -> None:
        try:
            evs = macrotext.parse(self.m_text.toPlainText())
            from ..protocol import encode_macro_records
            encode_macro_records(evs)
            self.m_status.setText(f"{len(evs)}/40 events")
            self.m_status.setStyleSheet("")
            return evs
        except ValueError as e:
            self.m_status.setText(str(e))
            self.m_status.setStyleSheet("color:#e05050")
            return None

    def _commit(self, *_args) -> None:
        if self._loading or self.profile is None:
            return
        slot, p = self.slot, self.profile
        k = self.kind.currentIndex()
        a: KeyAssignment | None = None
        if k == 0:
            a = default_assignment(slot)
        elif k == 1:
            mods = sum(bit for bit, box in self.mod_boxes.items() if box.isChecked())
            a = KeyAssignment(AssignType.SHORTCUT, mods, self.sc_key.currentData())
        elif k == 2:
            a = KeyAssignment(AssignType.KEY, 0, self.sk_key.currentData())
        elif k == 3:
            a = KeyAssignment(AssignType.MEDIA, 0, self.media.currentData())
        elif k == 4:
            a = KeyAssignment(AssignType.MEDIA, 0, self.browser.currentData())
        elif k == 5:
            t, p1 = self.mouse.currentData()
            a = KeyAssignment(t, p1)
        elif k in (6, 7):
            mods, code = (self.office if k == 6 else self.winp).currentData()
            a = KeyAssignment(AssignType.COMBO, mods, code)
        elif k == 8:
            evs = self._update_macro_status()
            if evs is None:
                return
            a = KeyAssignment(AssignType.MACRO)
            p.macros[slot] = Macro(self.m_name.text(), self.m_repeat.value(), evs)
        elif k == 9:
            a = KeyAssignment(AssignType.LAUNCH, slot + 1)
            cmd = self.l_cmd.text().strip()
            if cmd:
                self.launch[str(slot)] = cmd
            else:
                self.launch.pop(str(slot), None)
            self._update_launch_status()
        if a is not None:
            p.assignments[slot] = a
        self.changed.emit()


class FirmwareKeyInfo(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignTop | Qt.AlignLeft)

    def load(self, profile: Profile, slot: int) -> None:
        a = profile.assignments[slot]
        fn = FIRMWARE_FUNCTIONS.get(a.p1, a.describe()) if a.type == AssignType.FIRMWARE \
            else a.describe()
        self.setText(f"<b>Key {kc.SLOT_NAMES[slot]}</b><br><br>Built-in function: {fn}.<br>"
                     "This key is handled by the keyboard firmware and is not configurable.")
