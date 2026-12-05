import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from rx55.gui.app import diff_sections  # noqa: E402
from rx55.model import AssignType, KeyAssignment, Macro, MacroEvent, Profile  # noqa: E402


def test_diff_sections():
    dev, edit = Profile(), Profile()
    assert diff_sections(dev, edit) == (set(), [])
    edit.polling_hz = 500
    edit.lock_flags = 0x2F
    edit.assignments[5] = KeyAssignment(AssignType.MACRO)
    edit.macros[5] = Macro("x", 1, [MacroEvent(4, True)])
    assert diff_sections(dev, edit) == ({"polling", "lock", "assign"}, [5])
    dev2 = Profile()
    dev2.assignments[5] = KeyAssignment(AssignType.MACRO)
    dev2.macros[5] = Macro("x", 1, [MacroEvent(4, True)])
    edit2 = Profile()
    edit2.assignments[5] = KeyAssignment(AssignType.MACRO)
    edit2.macros[5] = Macro("x", 2, [MacroEvent(4, True)])
    assert diff_sections(dev2, edit2) == (set(), [5])   # only the macro body changed


def test_keyboard_view_layout_covers_all_keys():
    from rx55 import keycodes as kc
    from rx55.gui.keyboard_view import LAYOUT
    std = sorted(k.index for k in LAYOUT if k.kind == "std")
    assert std == list(range(len(kc.UI_KEYS)))
    assert sorted(k.index for k in LAYOUT if k.kind == "slot") == list(range(10))


@pytest.fixture
def window(monkeypatch, tmp_path):
    """MainWindow wired to the firmware emulator; yields (window, fake, app)."""
    import time

    from PySide6.QtWidgets import QApplication, QMessageBox

    import rx55.gui.app as appmod
    import rx55.hidraw
    from rx55.device import FakeTransport, Keyboard

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    fake = FakeTransport()
    monkeypatch.setattr(appmod.Keyboard, "open", classmethod(
        lambda cls, path=None: Keyboard(fake, sleep=lambda s: None)))

    def no_device(*a, **k):
        raise rx55.hidraw.DeviceNotFound("test")
    monkeypatch.setattr(rx55.hidraw, "HidrawTransport", no_device)
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a: errors.append(a)))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a: errors.append(a)))
    app = QApplication.instance() or QApplication([])
    w = appmod.MainWindow()
    w.resize(1280, 760)
    w.show()
    t0 = time.time()
    while w.device is None and time.time() - t0 < 10:
        app.processEvents()
        time.sleep(0.01)
    assert not errors and w.device is not None
    yield w, fake, app
    w.dirty_jobs = lambda: []
    w.close()


def _wait_idle(w, app):
    import time
    t0 = time.time()
    while w.busy and time.time() - t0 < 10:
        app.processEvents()
        time.sleep(0.01)


def _click_slot(w, slot):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from rx55.gui.keyboard_view import LAYOUT
    k = next(k for k in LAYOUT if k.kind == "slot" and k.index == slot)
    s, ox, oy = w.kbview._scale()
    QTest.mouseClick(w.kbview, Qt.LeftButton,
                     pos=QPoint(int(ox + (k.x + .5) * s), int(oy + (k.y + .5) * s)))


def test_widgets_stay_in_gui_thread(window):
    """Regression: a lambda connected to the worker's progress signal ran in
    the worker thread and created the QStatusBar there (segfault on KDE)."""
    from PySide6.QtWidgets import QWidget
    w, _fake, app = window
    main = app.thread()
    assert w.statusBar().thread() is main
    assert all(c.thread() is main for c in w.findChildren(QWidget))


def test_launch_command_survives_apply_and_reselect(window):
    """Regression: the command was only stored on editingFinished, which never
    fires when the user clicks Apply or a key on the drawn keyboard."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QToolBar

    from rx55.config import HostConfig
    w, fake, app = window
    _click_slot(w, 6)                                   # M2
    se = w.slot_editor
    se.kind.setCurrentIndex(9)                          # Launch program
    QTest.mouseClick(se.l_cmd, Qt.LeftButton)
    QTest.keyClicks(se.l_cmd, "librewolf --new-window")
    QTest.mouseClick(w.findChild(QToolBar).widgetForAction(w.a_apply), Qt.LeftButton)
    _wait_idle(w, app)
    assert fake.blocks[(0, 8)][3 + 18:3 + 21] == bytes([11, 7, 0])
    assert HostConfig.load().profiles[0].launch == {"6": "librewolf --new-window"}
    _click_slot(w, 5)
    _click_slot(w, 6)
    assert se.kind.currentText() == "Launch program"
    assert se.l_cmd.text() == "librewolf --new-window"


def test_gui_runs_launch_command_without_daemon(window, monkeypatch):
    import rx55.daemon
    import rx55.gui.app as appmod
    from rx55 import protocol as P
    w, _fake, _app = window
    w.host.profiles[0].launch["6"] = "firefox"
    spawned = []
    monkeypatch.setattr(rx55.daemon, "_spawn", spawned.append)
    w._on_event(P.Event(P.EV_LAUNCH, 0x0007))           # M2 (slot 6) pressed
    w._on_event(P.Event(P.EV_LAUNCH, 0x0107))           # released
    assert spawned == ["firefox"]
    monkeypatch.setattr(appmod, "daemon_running", lambda: True)
    w._on_event(P.Event(P.EV_LAUNCH, 0x0007))           # daemon present: GUI stays out
    assert spawned == ["firefox"]


def test_profile_name_accepts_spaces(window):
    from PySide6.QtTest import QTest
    w, _fake, _app = window
    QTest.keyClicks(w.name_edit, "My game ")
    QTest.keyClicks(w.name_edit, "profile")
    assert w.name_edit.text() == "My game profile"
    assert w.host.profiles[w.cur].name == "My game profile"
