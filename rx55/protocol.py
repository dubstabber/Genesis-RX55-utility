"""Wire format of the RX55 feature/input reports (see docs/protocol.md).

Everything here is pure: functions build or parse ``bytes`` and never touch
the device.  All buffers include the report-ID byte at index 0.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from . import keycodes as kc
from .model import (DELAY_UNIT_MS, MACRO_NAME_LEN, MAX_MACRO_EVENTS, KeyAssignment,
                    Lighting, Macro, MacroEvent)

VID, PID = 0x1EA7, 0x2001
CONFIG_USAGE_PAGE = 0x0B
EVENT_USAGE_PAGE = 0x0A

# report IDs
R_EVENT = 0x03
R_SELECT = 0x04
R_PROFILE = 0x05
R_KEYMAP = 0x06
R_LOCK = 0x07
R_ASSIGN = 0x08
R_MACRO = 0x09
R_LIGHT = 0x0A
R_POLL = 0x0B
R_FWVER = 0x0C
R_UNUSED_0F = 0x0F
R_SESSION = 0x10
R_ACCESS = 0x11

#: total report size including the ID byte (from the HID report descriptor)
REPORT_SIZE = {
    R_SELECT: 3, R_PROFILE: 3, R_KEYMAP: 152, R_LOCK: 4, R_ASSIGN: 48,
    R_MACRO: 130, R_LIGHT: 13, R_POLL: 8, R_FWVER: 8, R_UNUSED_0F: 8,
    R_SESSION: 3, R_ACCESS: 18,
}

# selectors for report 4
SEL_KEYMAP = 0x40
SEL_LOCK = 0x50
SEL_ASSIGN = 0x60
SEL_LIGHT = 0x70
SEL_POLL = 0x80

STATUS_OK = 1
STATUS_BUSY = 3

_HZ_TO_INTERVAL = {1000: 1, 500: 2, 125: 8}
_INTERVAL_TO_HZ = {1: 1000, 2: 500, 8: 125}


def _report(rid: int, body: bytes | bytearray = b"") -> bytes:
    """Report ``rid`` padded with zeros to its descriptor size."""
    size = REPORT_SIZE[rid]
    data = bytes((rid,)) + bytes(body)
    if len(data) > size:
        raise ValueError(f"report {rid:#x} too long ({len(data)} > {size})")
    return data + bytes(size - len(data))


def _check_profile(p: int) -> int:
    if not 0 <= p <= 4:
        raise ValueError(f"profile must be 0-4, got {p}")
    return p


# --------------------------------------------------------------------------
# select / status / profile
# --------------------------------------------------------------------------

def select(profile: int, selector: int) -> bytes:
    return _report(R_SELECT, bytes((_check_profile(profile), selector)))


def parse_status(resp: bytes) -> int:
    return resp[1]


def set_active_profile(profile: int) -> bytes:
    return _report(R_PROFILE, bytes((3, _check_profile(profile))))


def parse_active_profile(resp: bytes) -> int:
    return resp[2]


def parse_fw_version(resp: bytes) -> int:
    return resp[2]


def session_command() -> bytes:
    return _report(R_SESSION, bytes((3, 0)))


def write_access_code(code: bytes) -> bytes:
    if len(code) != 16:
        raise ValueError("access code must be 16 bytes")
    return _report(R_ACCESS, bytes((0x12,)) + code)


def parse_access_code(resp: bytes) -> bytes:
    return bytes(resp[2:18])


# --------------------------------------------------------------------------
# polling rate (report 11)
# --------------------------------------------------------------------------

def write_polling(profile: int, hz: int) -> bytes:
    if hz not in _HZ_TO_INTERVAL:
        raise ValueError(f"polling rate must be one of {sorted(_HZ_TO_INTERVAL)}")
    return _report(R_POLL, bytes((8, _check_profile(profile), _HZ_TO_INTERVAL[hz])))


def parse_polling(resp: bytes) -> int:
    # Vendor: 1 -> 1000 Hz, 8 -> 125 Hz, anything else -> 500 Hz.
    return _INTERVAL_TO_HZ.get(resp[3], 500)


# --------------------------------------------------------------------------
# key matrix (report 6)
# --------------------------------------------------------------------------

def write_keymap(profile: int, keymap: list[int], base: bytes | None = None) -> bytes:
    body = (bytes((0x98, _check_profile(profile), 0, 0, 0, 0, 0))
            + kc.ui_keymap_to_matrix(keymap, base))
    return _report(R_KEYMAP, body)


def parse_matrix(resp: bytes) -> bytes:
    return bytes(resp[8:152])


def parse_keymap(resp: bytes) -> list[int]:
    return kc.matrix_to_ui_keymap(parse_matrix(resp))


# --------------------------------------------------------------------------
# lock flags (report 7)
# --------------------------------------------------------------------------

def write_lock(profile: int, flags: int) -> bytes:
    return _report(R_LOCK, bytes((4, _check_profile(profile), flags & 0x3F)))


def parse_lock(resp: bytes) -> int:
    return resp[3] & 0x3F


# --------------------------------------------------------------------------
# programmable keys (report 8)
# --------------------------------------------------------------------------

def write_assignments(profile: int, assigns: list[KeyAssignment]) -> bytes:
    if len(assigns) != kc.NUM_SLOTS:
        raise ValueError(f"need {kc.NUM_SLOTS} assignments")
    body = bytearray((0x30, _check_profile(profile)))
    for a in assigns:
        body += a.to_wire()
    return _report(R_ASSIGN, body)


def parse_assignments(resp: bytes) -> list[KeyAssignment]:
    return [KeyAssignment.from_wire(resp[3 + 3 * i:6 + 3 * i]) for i in range(kc.NUM_SLOTS)]


# --------------------------------------------------------------------------
# macros (report 9)
# --------------------------------------------------------------------------

MAX_DELAY_UNITS = 4 * 255 + 127
_MAX_EXT_RECORDS = 10
_MAX_RECORDS = 50


def encode_macro_records(events: list[MacroEvent]) -> list[tuple[int, int]]:
    """Encode events into (code, data) records, inserting delay extensions."""
    if len(events) > MAX_MACRO_EVENTS:
        raise ValueError(f"a macro holds at most {MAX_MACRO_EVENTS} events")
    recs: list[tuple[int, int]] = []
    ext = 0
    for i, ev in enumerate(events):
        if not 0 <= ev.code <= 0xFF or ev.code in (0, 1, 2, 3):
            raise ValueError(f"invalid macro key code {ev.code:#x}")
        n = 0 if i == 0 else min(MAX_DELAY_UNITS, max(0, round(ev.delay_ms / DELAY_UNIT_MS)))
        if n > 127:
            if ext >= _MAX_EXT_RECORDS:
                raise ValueError("too many long delays (max 10 delays over 6.35 s per macro)")
            if n <= 127 + 255:
                recs.append((1, n - 127))
                n = 127
            elif n <= 127 + 2 * 255:
                e = math.ceil((n - 127) / 2)
                recs.append((2, e))
                n -= 2 * e
            else:
                e = math.ceil((n - 127) / 4)
                recs.append((3, e))
                n -= 4 * e
            ext += 1
        recs.append((ev.code, (n & 0x7F) | (0 if ev.down else 0x80)))
    if len(recs) > _MAX_RECORDS:
        raise ValueError("macro too long")
    return recs


def decode_macro_records(recs: list[tuple[int, int]]) -> list[MacroEvent]:
    """Inverse of :func:`encode_macro_records` (vendor Dev_ReadMacro_R9)."""
    events: list[MacroEvent] = []
    extra = 0
    for code, data in recs:
        if code in (1, 2, 3):
            extra += data * (1, 2, 4)[code - 1]
            continue
        units = (data & 0x7F) + extra
        extra = 0
        events.append(MacroEvent(code, not (data & 0x80),
                                 0 if not events else units * DELAY_UNIT_MS))
        if len(events) >= MAX_MACRO_EVENTS:
            break
    return events


def write_macro(profile: int, slot: int, macro: Macro) -> bytes:
    if not 0 <= slot < kc.NUM_SLOTS:
        raise ValueError("slot out of range")
    recs = encode_macro_records(macro.events)
    name = macro.name.encode("ascii", "replace")[:MACRO_NAME_LEN]
    body = bytearray((0x82, _check_profile(profile), slot, max(1, min(255, macro.repeat))))
    body += name.ljust(MACRO_NAME_LEN, b"\0")
    body.append(len(recs))
    for c, d in recs:
        body += bytes((c, d))
    return _report(R_MACRO, body)


def parse_macro(resp: bytes) -> Macro:
    count = min(resp[29], _MAX_RECORDS)
    recs = [(resp[30 + 2 * i], resp[31 + 2 * i]) for i in range(count)]
    name = resp[5:5 + MACRO_NAME_LEN].split(b"\0")[0].decode("ascii", "replace").rstrip()
    return Macro(name=name, repeat=resp[4], events=decode_macro_records(recs))


# --------------------------------------------------------------------------
# lighting (report 10)
# --------------------------------------------------------------------------

def write_lighting(profile: int, lt: Lighting) -> bytes:
    body = bytes((
        0x0C, _check_profile(profile), 1,
        lt.switch & 0xFF, lt.effect & 0xFF,
        ((lt.color + 1) & 0xFF) if lt.color_flag else 0,
        1 if lt.color_flag else 0,
        lt.control & 0xFF, lt.timeout & 0xFF, 1, 1, 0x7F))
    return _report(R_LIGHT, body)


def parse_lighting(resp: bytes) -> Lighting:
    return Lighting(switch=resp[4], effect=resp[5],
                    color=(resp[6] - 1) if resp[6] else 0, color_flag=0,
                    control=resp[8], timeout=resp[9])


# --------------------------------------------------------------------------
# events (input report 3)
# --------------------------------------------------------------------------

EV_PROFILE = 0x1000
EV_LIGHT_COLOR = 0x2000
EV_LIGHT_LEVEL = 0x3000
EV_LAUNCH = 0x4000
EV_WINLOCK = 0x5000
EV_MEDIA = 0x6000
EV_MACRO_RECORDED = 0x7000

EVENT_NAMES = {
    EV_PROFILE: "profile", EV_LIGHT_COLOR: "light-color", EV_LIGHT_LEVEL: "light-level",
    EV_LAUNCH: "launch", EV_WINLOCK: "win-lock", EV_MEDIA: "media",
    EV_MACRO_RECORDED: "macro-recorded",
}

MEDIA_EVENT_NAMES = {0x20: "launch-player", 0x21: "next", 0x22: "previous",
                     0x23: "play-pause", 0x24: "stop"}


@dataclass(frozen=True)
class Event:
    code: int
    param: int     # for launch/media events the high byte is 1 on key release

    @property
    def released(self) -> bool:
        return self.code in (EV_LAUNCH, EV_MEDIA) and bool(self.param >> 8)

    @property
    def name(self) -> str:
        return EVENT_NAMES.get(self.code, f"0x{self.code:04X}")

    def describe(self) -> str:
        c, p = self.code, self.param
        if c == EV_PROFILE:
            return f"profile switched to {p}"
        if c == EV_LIGHT_COLOR:
            return f"backlight colour {p}"
        if c == EV_LIGHT_LEVEL:
            return f"backlight brightness {p}"
        if c == EV_LAUNCH:
            if p == 0:
                return "open configuration"
            return f"launch key slot {(p & 0xFF) - 1} {'released' if p >> 8 else 'pressed'}"
        if c == EV_WINLOCK:
            return "Windows keys unlocked" if p else "Windows keys locked"
        if c == EV_MEDIA:
            act = MEDIA_EVENT_NAMES.get(p & 0xFF, f"{p & 0xFF:#x}")
            return f"media {act} ({'release' if p >> 8 else 'press'})"
        if c == EV_MACRO_RECORDED:
            return f"macro recorded on slot {p - 1}"
        return f"event 0x{c:04X} param 0x{p:04X}"


def parse_event(data: bytes) -> Event | None:
    if len(data) < 5 or data[0] != R_EVENT:
        return None
    return Event(data[1] | (data[2] << 8), data[3] | (data[4] << 8))
