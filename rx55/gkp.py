"""Import/export of the vendor ``.gkp`` profile files (see docs/data-formats.md).

A .gkp file is a Windows INI file (GBK encoded, CRLF) with one ``[Setting]``
section.  Binary members are written with WritePrivateProfileStruct: upper
case hex followed by a one-byte checksum (sum of the data bytes mod 256).
"""

from __future__ import annotations

import struct

from . import keycodes as kc
from .model import AssignType, KeyAssignment, Lighting, Macro, MacroEvent, Profile

RECORD_SIZE = 452
NUM_RECORDS = 32
_NAME_LEN = 20
_PATH_OFF, _PATH_LEN = 192, 260
_EVENTS_OFF, _MAX_EVENTS = 32, 40

_POLL_TO_HZ = {4: 1000, 2: 500, 1: 125}
_HZ_TO_POLL = {v: k for k, v in _POLL_TO_HZ.items()}


def struct_encode(data: bytes) -> str:
    return (data + bytes((sum(data) & 0xFF,))).hex().upper()


def struct_decode(text: str, size: int) -> bytes:
    raw = bytes.fromhex(text.strip())
    if len(raw) != size + 1:
        raise ValueError(f"struct has {len(raw) - 1} bytes, expected {size}")
    data, ck = raw[:-1], raw[-1]
    if sum(data) & 0xFF != ck:
        raise ValueError("struct checksum mismatch")
    return data


def _parse_ini(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    section = None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if section == "setting" and "=" in line:
            k, v = line.split("=", 1)
            values[k.strip().lower()] = v.strip()
    return values


def _decode_record(rec: bytes, slot: int, profile: Profile) -> None:
    _idx, typ, p1, _pad, p2 = struct.unpack_from("<BBBBH", rec, 0)
    profile.assignments[slot] = KeyAssignment(typ, p1, p2)
    path = rec[_PATH_OFF:_PATH_OFF + _PATH_LEN].split(b"\0")[0]
    if path:
        profile.launch[slot] = path.decode("gbk", "replace")
    if typ == AssignType.MACRO:
        name = rec[6:6 + _NAME_LEN].split(b"\0")[0].decode("gbk", "replace")
        count, repeat = struct.unpack_from("<HI", rec, 26)
        events: list[MacroEvent] = []
        prev_after = 0
        for i in range(min(count, _MAX_EVENTS)):
            code, flag, after = struct.unpack_from("<BBH", rec, _EVENTS_OFF + 4 * i)
            events.append(MacroEvent(code, flag == 1, prev_after if i else 0))
            prev_after = after
        profile.macros[slot] = Macro(name, repeat or 1, events)


def _encode_record(slot: int, profile: Profile) -> bytes:
    rec = bytearray(RECORD_SIZE)
    if slot >= kc.NUM_SLOTS:
        return bytes(rec)
    a = profile.assignments[slot]
    struct.pack_into("<BBBBH", rec, 0, slot, a.type, a.p1 & 0xFF, 0, a.p2 & 0xFFFF)
    m = profile.macros.get(slot)
    if a.type == AssignType.MACRO and m is not None:
        name = m.name.encode("gbk", "replace")[:_NAME_LEN - 1]
        rec[6:6 + len(name)] = name
        evs = m.events[:_MAX_EVENTS]
        struct.pack_into("<HI", rec, 26, len(evs), m.repeat)
        for i, ev in enumerate(evs):
            after = evs[i + 1].delay_ms if i + 1 < len(evs) else 0
            struct.pack_into("<BBH", rec, _EVENTS_OFF + 4 * i, ev.code,
                             1 if ev.down else 2, min(after, 0xFFFF))
    path = profile.launch.get(slot)
    if path:
        p = path.encode("gbk", "replace")[:_PATH_LEN - 1]
        rec[_PATH_OFF:_PATH_OFF + len(p)] = p
    return bytes(rec)


def loads(text: str) -> Profile:
    v = _parse_ini(text)

    def num(key: str, default: int) -> int:
        try:
            return int(v.get(key.lower(), default))
        except ValueError:
            return default

    p = Profile()
    p.name = v.get("profilename", "")
    p.game_file = v.get("gamefile", "")
    p.media_player = num("MediaOption", 0)
    p.lighting = Lighting(
        switch=num("LtSwitch", 1), effect=num("LtEffectType", 0),
        color=num("LtColor", 4), color_flag=num("LtFlag", 0),
        control=num("LtControl", 4), timeout=num("LtTimeout", 15))
    p.polling_hz = _POLL_TO_HZ.get(num("PollingRate", 4), 1000)
    flags = 0
    for i in range(6):
        if num(f"ModifyKey{i}", 1):
            flags |= 1 << i
    p.lock_flags = flags
    if "standardkey" in v:
        p.keymap = list(struct_decode(v["standardkey"], 104))
    for slot in range(kc.NUM_SLOTS):
        key = f"macrokeyinfo{slot}"
        if key in v:
            _decode_record(struct_decode(v[key], RECORD_SIZE), slot, p)
    return p


def load(path: str) -> Profile:
    with open(path, "rb") as f:
        return loads(f.read().decode("gbk", "replace"))


def dumps(p: Profile) -> str:
    lt = p.lighting
    lines = [
        "[Setting]",
        f"ProFileName={p.name}",
        f"GameFile={p.game_file}",
        f"MediaOption={p.media_player}",
        "HDDKeyboard=1",
        f"LtSwitch={lt.switch}",
        f"LtEffectType={lt.effect}",
        f"LtFlag={lt.color_flag}",
        f"LtColor={lt.color}",
        f"LtControl={lt.control}",
        "LtSaving=50",
        f"LtTimeout={lt.timeout}",
        f"PollingRate={_HZ_TO_POLL.get(p.polling_hz, 4)}",
    ]
    lines += [f"ModifyKey{i}={(p.lock_flags >> i) & 1}" for i in range(6)]
    lines.append(f"standardkey={struct_encode(bytes(p.keymap))}")
    lines += [f"MacroKeyInfo{i}={struct_encode(_encode_record(i, p))}" for i in range(NUM_RECORDS)]
    lines.append(f"apmLightInfo={struct_encode(bytes(16))}")
    return "\r\n".join(lines) + "\r\n"


def dump(p: Profile, path: str) -> None:
    with open(path, "wb") as f:
        f.write(dumps(p).encode("gbk", "replace"))
