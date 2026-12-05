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


def test_widgets_stay_in_gui_thread(monkeypatch, tmp_path):
    """Regression: a lambda connected to the worker's progress signal ran in
    the worker thread and created the QStatusBar there (segfault on KDE)."""
    import time

    from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

    import rx55.gui.app as appmod
    import rx55.hidraw
    from rx55.device import FakeTransport, Keyboard

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(appmod.Keyboard, "open", classmethod(
        lambda cls, path=None: Keyboard(FakeTransport(), sleep=lambda s: None)))

    def no_device(*a, **k):
        raise rx55.hidraw.DeviceNotFound("test")
    monkeypatch.setattr(rx55.hidraw, "HidrawTransport", no_device)
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a: errors.append(a)))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a: errors.append(a)))

    app = QApplication.instance() or QApplication([])
    w = appmod.MainWindow()
    try:
        t0 = time.time()
        while w.device is None and time.time() - t0 < 10:
            app.processEvents()
            time.sleep(0.01)
        assert not errors and w.device is not None
        main = app.thread()
        assert w.statusBar().thread() is main
        assert all(c.thread() is main for c in w.findChildren(QWidget))
    finally:
        w.dirty_jobs = lambda: []
        w.close()
