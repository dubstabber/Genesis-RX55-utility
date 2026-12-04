#!/usr/bin/env python3
"""Print every input report of all RX55 hidraw nodes (both interfaces).

    python3 tools/capture.py [SECONDS]
"""

from __future__ import annotations

import os
import select
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rx55 import keycodes as kc  # noqa: E402
from rx55 import protocol as P  # noqa: E402


def nodes() -> list[str]:
    out = []
    for n in sorted(Path("/sys/class/hidraw").iterdir()):
        try:
            hid_id = dict(line.split("=", 1) for line in
                          (n / "device" / "uevent").read_text().splitlines() if "=" in line)["HID_ID"]
        except (OSError, KeyError):
            continue
        if hid_id.upper().endswith("00001EA7:00002001"):
            out.append(f"/dev/{n.name}")
    return out


def decode(data: bytes, boot: bool) -> str:
    if boot:  # interface 0: modifiers, reserved, 10 key slots (12 bytes)
        mods = [kc.code_name(0xE0 + i) for i in range(8) if data[0] >> i & 1]
        keys = [kc.code_name(c) for c in data[2:] if c]
        return "keys " + (" ".join(mods + keys) or "(none)")
    rid = data[0]
    if rid == 1:
        return f"mouse buttons={data[1]:05b} x={int.from_bytes(data[2:4], 'little', signed=True)} " \
               f"y={int.from_bytes(data[4:6], 'little', signed=True)} wheel={data[6]}"
    if rid == 2:
        return f"consumer usage 0x{int.from_bytes(data[1:3], 'little'):03X}"
    if rid == 0x12:
        return f"system control {data[1]:03b}"
    ev = P.parse_event(data)
    if ev:
        return f"EVENT {ev.code:#06x} param {ev.param:#06x}: {ev.describe()}"
    return "?"


def main(on_event=None) -> None:
    """``on_event(ev)`` may return True to stop the capture."""
    duration = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
    fds = {}
    for path in nodes():
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError as e:
            print(f"{path}: {e}", flush=True)
            continue
        desc = (Path("/sys/class/hidraw") / Path(path).name / "device" / "report_descriptor").read_bytes()
        fds[fd] = (path, desc.startswith(bytes.fromhex("05010906")))
    print("capturing", [p for p, _ in fds.values()], flush=True)
    t0 = time.monotonic()
    while time.monotonic() - t0 < duration:
        r, _, _ = select.select(list(fds), [], [], 0.5)
        for fd in r:
            try:
                data = os.read(fd, 64)
            except BlockingIOError:
                continue
            path, boot = fds[fd]
            print(f"{time.monotonic() - t0:7.3f} {path} {data.hex(' ')}  | {decode(data, boot)}",
                  flush=True)
            ev = None if boot else P.parse_event(data)
            if ev and on_event and on_event(ev):
                return


if __name__ == "__main__":
    main()
