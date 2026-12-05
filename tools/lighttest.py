#!/usr/bin/env python3
"""Interactive backlight test.  WRITES TO THE KEYBOARD.

Temporarily activates one profile (default 5), steps through lighting
values while showing a desktop notification for every step, logs what the
keyboard reports back, then restores the profile and the active profile.
Watch the keyboard and note what each step looks like.

    python3 tools/lighttest.py --yes [--profile 5] [--hold 6]
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rx55 import protocol as P  # noqa: E402
from rx55.device import Keyboard  # noqa: E402


def notify(text: str) -> None:
    print(text, flush=True)
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "RX55 light test", "-t", "5000",
                        "RX55 light test", text], check=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="really write to the keyboard")
    ap.add_argument("--profile", type=int, default=5)
    ap.add_argument("--hold", type=float, default=6.0, help="seconds per step")
    ap.add_argument("--start-delay", type=float, default=10.0)
    ap.add_argument("--quick", action="store_true",
                    help="only on/off and the four brightness levels")
    args = ap.parse_args()
    if not args.yes:
        sys.exit("this test writes to the keyboard; pass --yes")
    idx = args.profile - 1
    with Keyboard.open() as kb:
        active = kb.get_active_profile()
        base = kb.read_lighting(idx)
        print(f"active profile {active + 1}; profile {args.profile} lighting: {base}")
        on = replace(base, switch=1, effect=0, color_flag=0)
        steps = [("baseline (current settings)", base),
                 ("backlight OFF (switch=0)", replace(on, switch=0)),
                 ("back ON, no colour sent", on)]
        steps += [(f"colour byte {c} (flag=1)", replace(on, color=c - 1, color_flag=1))
                  for c in range(1, 8)]
        steps += [("colour flag cleared again", on),
                  ("effect=1", replace(on, effect=1)),
                  ("effect=2", replace(on, effect=2))]
        if args.quick:
            steps = [("backlight OFF", replace(base, switch=0)), ("backlight ON", base)]
            steps += [(f"brightness {lvl}/4 (value {v})", replace(base, control=v))
                      for lvl, v in enumerate((1, 2, 4, 8), 1)]
        notify(f"starting in {args.start_delay:.0f} s – watch the keyboard backlight "
               f"({len(steps)} steps, {args.hold:.0f} s each)")
        time.sleep(args.start_delay)
        try:
            kb.set_active_profile(idx)
            for n, (label, lt) in enumerate(steps, 1):
                kb.write_lighting(idx, lt)
                raw = kb._select_get(idx, P.SEL_LIGHT, P.R_LIGHT)
                notify(f"step {n}/{len(steps)}: {label}")
                print(f"    wrote {P.write_lighting(idx, lt).hex(' ')}\n"
                      f"    read  {raw.hex(' ')}", flush=True)
                time.sleep(args.hold)
        finally:
            kb.write_lighting(idx, base)
            kb.set_active_profile(active)
            notify(f"finished – profile {args.profile} restored, profile {active + 1} active")
            print("restored:", kb.read_lighting(idx) == base)


if __name__ == "__main__":
    main()
