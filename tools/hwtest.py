#!/usr/bin/env python3
"""Hardware round-trip test.  WRITES TO THE KEYBOARD.

Backs up one profile (default: 5), exercises every writable block on it,
verifies each write by reading it back, then restores the backup and checks
that the restore is exact.

    python3 tools/hwtest.py --yes [--profile 5] [--backup FILE]
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rx55 import keycodes as kc  # noqa: E402
from rx55.device import Keyboard  # noqa: E402
from rx55.model import AssignType, KeyAssignment, Lighting, Macro, MacroEvent, Profile  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail and not ok else ""))


def run_tests(kb: Keyboard, idx: int, backup: Profile) -> None:
    for hz in (500, 125, 1000):
        kb.write_polling(idx, hz)
        got = kb.read_polling(idx)
        check(f"polling {hz} Hz", got == hz, f"read {got}")

    for flags in (0x33, 0x0F, 0x3F):
        kb.write_lock(idx, flags)
        got = kb.read_lock(idx)
        check(f"lock flags 0x{flags:02X}", got == flags, f"read 0x{got:02X}")

    assigns = list(backup.assignments)
    assigns[5] = KeyAssignment(AssignType.MACRO)                    # M1
    assigns[6] = KeyAssignment(AssignType.MEDIA, 0, 0xBA)           # M2 play/pause
    assigns[7] = KeyAssignment(AssignType.MOUSE, 4)                 # M3 back
    assigns[8] = KeyAssignment(AssignType.KEY, 0, 0x68)             # M4 F13
    assigns[9] = KeyAssignment(AssignType.SHORTCUT, 3, 0x17)        # M5 Ctrl+Shift+T
    assigns[0] = KeyAssignment(AssignType.DOUBLE_CLICK)             # M6
    assigns[1] = KeyAssignment(AssignType.COMBO, 4, 0x2B)           # M7 Alt+Tab
    kb.write_assignments(idx, assigns)
    got = kb.read_assignments(idx)
    check("key assignments", got == assigns,
          f"diff {[(i, a, b) for i, (a, b) in enumerate(zip(assigns, got)) if a != b]}")

    macro = Macro("hwtest", 2, [
        MacroEvent(0xE1, True), MacroEvent(0x0B, True, 50), MacroEvent(0x0B, False, 100),
        MacroEvent(0xE1, False, 6350), MacroEvent(0x0C, True, 9000),
        MacroEvent(0x0C, False, 25000), MacroEvent(0xF1, True, 50000),
        MacroEvent(0xF1, False, 0)])
    kb.write_macro(idx, 5, macro)
    got_m = kb.read_macro(idx, 5)
    check("macro round trip", got_m == macro, f"read {got_m}")

    km = list(backup.keymap)
    km[kc.UI_KEYS.index(0x39)] = 0xE0     # CapsLock -> LeftCtrl
    km[kc.UI_KEYS.index(0x04)] = 0x05     # A -> B
    km[kc.UI_KEYS.index(0x65)] = 0xBA     # Menu -> Play/Pause
    kb.write_keymap(idx, km)
    got_matrix = kb.read_matrix(idx)
    check("keymap round trip", kc.matrix_to_ui_keymap(got_matrix) == km)
    base = bytes(backup.matrix)
    outside = [i for i in range(144) if i not in kc.UI_TO_MATRIX and got_matrix[i] != base[i]]
    check("matrix positions outside UI preserved", not outside, f"changed {outside}")

    lt = backup.lighting
    for variant in (Lighting(lt.switch, lt.effect, 0, 0, lt.control, 20),
                    Lighting(lt.switch, lt.effect, 0, 0, lt.control, lt.timeout)):
        kb.write_lighting(idx, variant)
        got_l = kb.read_lighting(idx)
        check(f"lighting timeout={variant.timeout}", got_l == variant, f"read {got_l}")

    code = kb.get_access_code()
    new = kb.set_access_code(bytes(range(1, 17)))
    check("access code write", kb.get_access_code() == new)
    kb.set_access_code(code)
    check("access code restore", kb.get_access_code() == code)

    kb.session_command()
    check("session command 10 03 00", True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="really write to the keyboard")
    ap.add_argument("--profile", type=int, default=5)
    ap.add_argument("--backup", default="rx55-hwtest-backup.json")
    args = ap.parse_args()
    if not args.yes:
        sys.exit("this test writes to the keyboard; pass --yes")
    idx = args.profile - 1
    with Keyboard.open() as kb:
        backup = kb.read_profile(idx)
        Path(args.backup).write_text(json.dumps(backup.to_dict(), indent=2))
        print(f"backed up profile {args.profile} to {args.backup}")
        try:
            run_tests(kb, idx, backup)
        except Exception:  # noqa: BLE001 - always restore
            traceback.print_exc()
            check("no exceptions", False)
        finally:
            print("restoring backup ...")
            kb.write_profile(idx, backup)
            restored = kb.read_profile(idx)
            same = restored.to_dict() == backup.to_dict()
            check("restore exact", same)
            if not same:
                a, b = restored.to_dict(), backup.to_dict()
                print({k: (a[k], b[k]) for k in a if a[k] != b[k]})
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
