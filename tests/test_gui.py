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
