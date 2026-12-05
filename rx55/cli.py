"""Command line interface: ``rx55 <command> ...``  (profiles are numbered 1-5)."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from . import gkp, macrotext
from . import keycodes as kc
from . import protocol as P
from .config import HostConfig
from .device import Keyboard
from .hidraw import find_devices
from .model import (LOCK_BIT_NAMES, MOUSE_BUTTONS, POLLING_RATES_HZ, AssignType, KeyAssignment,
                    LockBit, Macro, Profile, default_assignment)


def _profile_arg(kb: Keyboard, args) -> int:
    if args.profile is None:
        return kb.get_active_profile()
    if not 1 <= args.profile <= 5:
        raise SystemExit("profile must be 1-5")
    return args.profile - 1


def _print_profile(idx: int, p: Profile, host: HostConfig) -> None:
    hp = host.profiles[idx]
    print(f"Profile {idx + 1}" + (f" ({hp.name})" if hp.name else ""))
    print(f"  polling rate : {p.polling_hz} Hz")
    lt = p.lighting
    print(f"  lighting     : {'on' if lt.switch else 'off'}, control={lt.control}, "
          f"effect={lt.effect}, timeout={lt.timeout}"
          + (f", color={lt.color}" if lt.color_flag else ""))
    locked = [LOCK_BIT_NAMES[LockBit(b)] for b in range(6) if not (p.lock_flags >> b) & 1]
    print(f"  disabled keys: {', '.join(locked) if locked else 'none'} (flags 0x{p.lock_flags:02X})")
    print("  programmable keys:")
    for slot in (5, 6, 7, 8, 9, 0, 1, 2, 3, 4):
        a = p.assignments[slot]
        desc = a.describe()
        if a.type == AssignType.MACRO and slot in p.macros:
            m = p.macros[slot]
            desc += f" '{m.name}' x{m.repeat}: {macrotext.format(m.events)}"
        if a.type == AssignType.LAUNCH:
            desc += f": {hp.launch.get(str(slot), '(not configured)')}"
        print(f"    {kc.SLOT_NAMES[slot]:<3} {desc}")
    remaps = [(i, c) for i, c in enumerate(p.keymap) if c != kc.UI_KEYS[i]]
    if remaps:
        print("  remapped keys:")
        for i, c in remaps:
            print(f"    {kc.code_name(kc.UI_KEYS[i]):<12} -> {kc.code_name(c)}")


# ----------------------------------------------------------------------
# commands
# ----------------------------------------------------------------------

def cmd_list(args) -> None:
    devs = find_devices()
    if not devs:
        print("no Genesis RX55 found")
        return
    for d in devs:
        print(f"{d.path}  {d.name}  {d.phys}")


def cmd_info(args) -> None:
    with Keyboard.open(args.device) as kb:
        print(f"device          : {kb.t.path}")
        print(f"firmware version: {kb.get_fw_version()}")
        print(f"active profile  : {kb.get_active_profile() + 1}")
        print(f"access code     : {kb.get_access_code().hex()}")


def cmd_dump(args) -> None:
    host = HostConfig.load()
    with Keyboard.open(args.device) as kb:
        if args.all:
            active, profiles = kb.read_all()
            idxs = list(range(5))
        else:
            idx = _profile_arg(kb, args)
            profiles = {idx: kb.read_profile(idx)}
            active, idxs = kb.get_active_profile(), [idx]
    if args.json:
        print(json.dumps({"active": active,
                          "profiles": {str(i + 1): profiles[i].to_dict() for i in idxs}},
                         indent=2))
        return
    print(f"active profile: {active + 1}")
    for i in idxs:
        _print_profile(i, profiles[i], host)


def cmd_backup(args) -> None:
    with Keyboard.open(args.device) as kb:
        active, profiles = kb.read_all()
    host = HostConfig.load()
    for i, p in enumerate(profiles):
        hp = host.profiles[i]
        p.name, p.game_file = hp.name, hp.game_file
        p.launch = {int(k): v for k, v in hp.launch.items()}
    with open(args.file, "w") as f:
        json.dump({"format": "rx55-backup-1", "active": active,
                   "profiles": [p.to_dict() for p in profiles]}, f, indent=2)
    print(f"saved 5 profiles to {args.file}")


def cmd_restore(args) -> None:
    with open(args.file) as f:
        data = json.load(f)
    profiles = [Profile.from_dict(d) for d in data["profiles"]]
    targets = range(5) if args.profile is None else [args.profile - 1]
    with Keyboard.open(args.device) as kb:
        for i in targets:
            print(f"writing profile {i + 1} ...")
            kb.write_profile(i, profiles[i])
        if args.profile is None and "active" in data:
            kb.set_active_profile(int(data["active"]))
    _store_host_fields({i: profiles[i] for i in targets})


def _store_host_fields(profiles: dict[int, Profile]) -> None:
    host = HostConfig.load()
    for i, p in profiles.items():
        hp = host.profiles[i]
        hp.name = p.name or hp.name
        hp.game_file = p.game_file or hp.game_file
        hp.launch.update({str(k): v for k, v in p.launch.items()})
    host.save()


def cmd_profile(args) -> None:
    with Keyboard.open(args.device) as kb:
        if args.number is None:
            print(kb.get_active_profile() + 1)
        else:
            if not 1 <= args.number <= 5:
                raise SystemExit("profile must be 1-5")
            kb.set_active_profile(args.number - 1)


def cmd_polling(args) -> None:
    with Keyboard.open(args.device) as kb:
        idx = _profile_arg(kb, args)
        if args.hz is None:
            print(f"{kb.read_polling(idx)} Hz")
        else:
            kb.write_polling(idx, args.hz)


def cmd_remap(args) -> None:
    with Keyboard.open(args.device) as kb:
        idx = _profile_arg(kb, args)
        km = kb.read_keymap(idx)
        if args.reset:
            km = list(kc.DEFAULT_KEYMAP)
        else:
            if not args.key or not args.target:
                raise SystemExit("usage: rx55 remap KEY TARGET  (or --reset)")
            src = kc.parse_code(args.key)
            if src not in kc.UI_KEYS:
                raise SystemExit(f"{args.key} is not one of the 104 remappable keys")
            ui = kc.UI_KEYS.index(src)
            if not kc.REMAPPABLE_UI[ui]:
                raise SystemExit(f"{kc.code_name(src)} cannot be remapped on this keyboard")
            km[ui] = src if args.target.lower() == "default" else kc.parse_code(args.target)
        kb.write_keymap(idx, km)


def _parse_action(words: list[str], slot: int) -> tuple[KeyAssignment, str | None]:
    """Returns the assignment and, for 'launch', the command to store."""
    if not words:
        raise SystemExit("missing action")
    kind, rest = words[0].lower(), " ".join(words[1:])
    if kind == "default":
        return default_assignment(slot), None
    if kind in ("shortcut", "combo"):
        mods, code = kc.parse_combo(rest)
        return KeyAssignment(AssignType.SHORTCUT, mods, code), None
    if kind == "key":
        return KeyAssignment(AssignType.KEY, 0, kc.parse_code(rest)), None
    if kind == "media":
        code = kc.parse_code(rest)
        return KeyAssignment(AssignType.MEDIA, 0, code), None
    if kind == "mouse":
        by_name = {v: k for k, v in MOUSE_BUTTONS.items()}
        if rest.lower() in by_name:
            return KeyAssignment(AssignType.MOUSE, by_name[rest.lower()]), None
        if rest.lower() in ("double", "double-click"):
            return KeyAssignment(AssignType.DOUBLE_CLICK), None
        if rest.lower() in ("fire", "fire-key"):
            return KeyAssignment(AssignType.FIRE_KEY), None
        raise SystemExit("mouse action: left/right/middle/back/forward/double-click/fire")
    if kind == "preset":
        presets = {**kc.BASE_PRESETS, **kc.ADVANCE_PRESETS}
        if rest not in presets:
            raise SystemExit(f"presets: {', '.join(presets)}")
        mods, code = presets[rest]
        return KeyAssignment(AssignType.COMBO, mods, code), None
    if kind == "launch":
        if not rest:
            raise SystemExit("launch needs a command")
        return KeyAssignment(AssignType.LAUNCH, slot + 1), rest
    raise SystemExit("actions: default | shortcut COMBO | key KEY | media NAME | "
                     "mouse BUTTON | preset NAME | launch COMMAND  (macros: rx55 macro)")


def cmd_assign(args) -> None:
    slot = kc.parse_slot(args.slot)
    assignment, launch_cmd = _parse_action(args.action, slot)
    with Keyboard.open(args.device) as kb:
        idx = _profile_arg(kb, args)
        assigns = kb.read_assignments(idx)
        assigns[slot] = assignment
        kb.write_assignments(idx, assigns)
    if launch_cmd is not None:
        host = HostConfig.load()
        host.profiles[idx].launch[str(slot)] = launch_cmd
        host.save()
        print("launch commands are executed by 'rx55 daemon'")


def cmd_macro(args) -> None:
    slot = kc.parse_slot(args.slot)
    events = macrotext.parse(args.events, args.delay)
    macro = Macro(args.name or f"Pro-M{slot}", args.repeat, events)
    with Keyboard.open(args.device) as kb:
        idx = _profile_arg(kb, args)
        with kb.transaction():
            assigns = kb.read_assignments(idx)
            assigns[slot] = KeyAssignment(AssignType.MACRO)
            kb.write_assignments(idx, assigns)
            kb.write_macro(idx, slot, macro)
    print(f"{kc.SLOT_NAMES[slot]}: {len(events)} events: {macrotext.format(events)}")


_LOCK_GROUPS = {"tab": [LockBit.TAB], "capslock": [LockBit.CAPS_LOCK], "menu": [LockBit.MENU],
                "lwin": [LockBit.LEFT_WIN], "rwin": [LockBit.RIGHT_WIN],
                "win": [LockBit.LEFT_WIN, LockBit.RIGHT_WIN], "bit5": [LockBit.UNKNOWN5]}


def cmd_lock(args) -> None:
    """rx55 lock [-KEY | +KEY ...]: '-win' disables the Windows keys, '+win' enables them."""
    with Keyboard.open(args.device) as kb:
        idx = _profile_arg(kb, args)
        flags = kb.read_lock(idx)
        if args.flags is not None:
            flags = args.flags & 0x3F
        for spec in args.changes:
            if spec[:1] not in "+-" or spec[1:].lower() not in _LOCK_GROUPS:
                raise SystemExit(f"use +KEY/-KEY with KEY in {', '.join(_LOCK_GROUPS)}")
            mask = sum(1 << b for b in _LOCK_GROUPS[spec[1:].lower()])
            flags = (flags | mask) if spec[0] == "+" else (flags & ~mask)
        if args.flags is None and not args.changes:
            off = [LOCK_BIT_NAMES[LockBit(b)] for b in range(6) if not (flags >> b) & 1]
            print(f"disabled: {', '.join(off) if off else 'none'}  (flags 0x{flags:02X})")
            return
        kb.write_lock(idx, flags)


def cmd_light(args) -> None:
    with Keyboard.open(args.device) as kb:
        idx = _profile_arg(kb, args)
        lt = kb.read_lighting(idx)
        changed = False
        for name in ("switch", "control", "effect", "timeout"):
            v = getattr(args, name)
            if v is not None:
                setattr(lt, name, v)
                changed = True
        if args.color is not None:
            if not 1 <= args.color <= 7:
                raise SystemExit("colour code must be 1-7")
            lt.color, lt.color_flag, changed = args.color - 1, 1, True
        if not changed:
            print(lt)
            return
        kb.write_lighting(idx, lt)


def cmd_import(args) -> None:
    p = gkp.load(args.file)
    with Keyboard.open(args.device) as kb:
        idx = _profile_arg(kb, args)
        kb.write_profile(idx, p)
    _store_host_fields({idx: p})
    print(f"imported {args.file} into profile {idx + 1}")


def cmd_export(args) -> None:
    with Keyboard.open(args.device) as kb:
        idx = _profile_arg(kb, args)
        p = kb.read_profile(idx)
    hp = HostConfig.load().profiles[idx]
    p.name = hp.name or f"Profile {idx + 1}"
    p.game_file = hp.game_file
    p.launch = {int(k): v for k, v in hp.launch.items()}
    gkp.dump(p, args.file)
    print(f"exported profile {idx + 1} to {args.file}")


def cmd_events(args) -> None:
    with Keyboard.open(args.device) as kb:
        print("waiting for keyboard events (Ctrl+C to stop)")
        try:
            while True:
                data = kb.t.read_input(None)
                if not data:
                    continue
                ev = P.parse_event(data)
                if ev:
                    print(ev.describe(), flush=True)
                elif args.raw:
                    print("input", data.hex(" "), flush=True)
        except KeyboardInterrupt:
            pass


def cmd_daemon(args) -> None:
    from .daemon import run
    run(args.device)


def cmd_raw(args) -> None:
    with Keyboard.open(args.device) as kb, kb.transaction():
        if args.op == "set":
            data = bytes.fromhex("".join(args.data))
            kb.t.set_feature(data)
            print("ok")
        else:
            rid = int(args.data[0], 0)
            size = int(args.data[1], 0) if len(args.data) > 1 else P.REPORT_SIZE.get(rid, 64)
            print(kb.t.get_feature(rid, size).hex(" "))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="rx55", description="Genesis RX55 keyboard configuration")
    ap.add_argument("-d", "--device", help="hidraw node (default: auto-detect)")
    ap.add_argument("-v", "--verbose", action="count", default=0)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, func, help_, profile=True):
        p = sub.add_parser(name, help=help_)
        if profile:
            p.add_argument("-p", "--profile", type=int, help="profile 1-5 (default: active)")
        p.set_defaults(func=func)
        return p

    add("list", cmd_list, "list detected keyboards", profile=False)
    add("info", cmd_info, "firmware version and active profile", profile=False)
    p = add("dump", cmd_dump, "show a profile stored on the keyboard")
    p.add_argument("--all", action="store_true", help="all five profiles")
    p.add_argument("--json", action="store_true")
    p = add("backup", cmd_backup, "save all profiles to a JSON file", profile=False)
    p.add_argument("file")
    p = add("restore", cmd_restore, "write profiles from a JSON backup")
    p.add_argument("file")
    p = add("profile", cmd_profile, "get or set the active profile", profile=False)
    p.add_argument("number", type=int, nargs="?")
    p = add("polling", cmd_polling, "get or set the USB polling rate")
    p.add_argument("hz", type=int, nargs="?", choices=POLLING_RATES_HZ)
    p = add("remap", cmd_remap, "remap a key (e.g. 'rx55 remap CapsLock LeftCtrl')")
    p.add_argument("key", nargs="?")
    p.add_argument("target", nargs="?", help="key name, media/mouse code or 'default'")
    p.add_argument("--reset", action="store_true", help="restore the factory key map")
    p = add("assign", cmd_assign, "assign an action to M1-M7")
    p.add_argument("slot", help="M1..M7")
    p.add_argument("action", nargs=argparse.REMAINDER)
    p = add("macro", cmd_macro, "store a macro on M1-M7")
    p.add_argument("slot")
    p.add_argument("events", help="e.g. '+LeftShift h -LeftShift i 200ms Enter'")
    p.add_argument("--name", default="")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--delay", type=int, default=50, help="default delay between events (ms)")
    p = add("lock", cmd_lock, "disable/enable Tab, CapsLock, Menu, Win keys "
            "(e.g. 'rx55 lock -- -win -capslock')")
    p.add_argument("changes", nargs="*", help="+KEY / -KEY: tab capslock menu lwin rwin win")
    p.add_argument("--flags", type=lambda s: int(s, 0), help="raw 6-bit value (1 = enabled)")
    p = add("light", cmd_light, "show/set lighting parameters")
    p.add_argument("--switch", type=int, choices=(0, 1))
    p.add_argument("--control", "--brightness", dest="control", type=int, choices=(1, 2, 4, 8),
                   help="1 = off, 2 = dim, 4 = bright, 8 = blinking")
    p.add_argument("--effect", type=int, help="ignored by the RX55 firmware (derived from "
                   "brightness)")
    p.add_argument("--timeout", type=int)
    p.add_argument("--color", type=int, help="colour code 1-7 (stored, but the RX55's LEDs "
                   "are red only; for other models)")
    p = add("import", cmd_import, "write a vendor .gkp profile to the keyboard")
    p.add_argument("file")
    p = add("export", cmd_export, "save a profile as vendor .gkp")
    p.add_argument("file")
    p = add("events", cmd_events, "print keyboard events", profile=False)
    p.add_argument("--raw", action="store_true", help="also print other input reports")
    add("daemon", cmd_daemon, "handle launch/media keys and notifications", profile=False)
    p = add("raw", cmd_raw, "debug: raw feature report access", profile=False)
    p.add_argument("op", choices=("get", "set"))
    p.add_argument("data", nargs="+", help="get: ID [SIZE]   set: HEX BYTES")

    args = ap.parse_args(argv)
    logging.basicConfig(level=(logging.WARNING, logging.INFO, logging.DEBUG)[min(args.verbose, 2)],
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        args.func(args)
    except PermissionError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
