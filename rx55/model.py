"""Data model of the keyboard configuration (one instance per profile)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import IntEnum

from . import keycodes as kc

NUM_PROFILES = 5
MAX_MACRO_EVENTS = 40
MACRO_NAME_LEN = 24
DELAY_UNIT_MS = 50


class AssignType(IntEnum):
    """Programmable-key assignment types (report 8)."""
    NONE = 0
    SHORTCUT = 2       # p1 = modifier mask, p2 = key code
    MACRO = 3          # contents in report 9
    FIRMWARE = 4       # p1 = built-in function id
    FIRE_KEY = 5
    MEDIA = 6          # p2 = 16-bit firmware media code
    MOUSE = 7          # p1 = 1 left, 2 right, 3 middle, 4 back, 5 forward
    DOUBLE_CLICK = 8
    COMBO = 9          # same encoding as SHORTCUT, used for presets
    KEY = 10           # p2 = key code
    LAUNCH = 11        # p1 = slot + 1; program run by the host daemon


MOUSE_BUTTONS = {1: "left", 2: "right", 3: "middle", 4: "back", 5: "forward"}


@dataclass
class KeyAssignment:
    type: int = AssignType.NONE
    p1: int = 0
    p2: int = 0

    # --- wire format (3 bytes in report 8) -------------------------------
    def to_wire(self) -> bytes:
        t = self.type
        if t in (AssignType.SHORTCUT, AssignType.COMBO):
            return bytes((t, self.p1 & 0xFF, self.p2 & 0xFF))
        if t in (AssignType.FIRMWARE, AssignType.MOUSE, AssignType.LAUNCH):
            return bytes((t, self.p1 & 0xFF, 0))
        if t == AssignType.MEDIA:
            return bytes((t, self.p2 & 0xFF, (self.p2 >> 8) & 0xFF))
        if t == AssignType.KEY:
            return bytes((t, 0, self.p2 & 0xFF))
        return bytes((t & 0xFF, 0, 0))

    @classmethod
    def from_wire(cls, b: bytes) -> "KeyAssignment":
        t, a, c = b[0], b[1], b[2]
        if t in (AssignType.SHORTCUT, AssignType.COMBO):
            return cls(t, a, c)
        if t in (AssignType.FIRMWARE, AssignType.MOUSE, AssignType.LAUNCH):
            return cls(t, a, 0)
        if t == AssignType.MEDIA:
            return cls(t, 0, a | (c << 8))
        if t == AssignType.KEY:
            return cls(t, 0, c)
        return cls(t, 0, 0)

    # --- presentation ----------------------------------------------------
    def describe(self) -> str:
        t = self.type
        if t in (AssignType.SHORTCUT, AssignType.COMBO):
            return kc.format_combo(self.p1, self.p2)
        if t == AssignType.KEY:
            return f"key {kc.code_name(self.p2)}"
        if t == AssignType.MEDIA:
            return f"media {kc.code_name(self.p2)}"
        if t == AssignType.MOUSE:
            return f"mouse {MOUSE_BUTTONS.get(self.p1, self.p1)}"
        if t == AssignType.MACRO:
            return "macro"
        if t == AssignType.FIRE_KEY:
            return "fire key"
        if t == AssignType.DOUBLE_CLICK:
            return "left double click"
        if t == AssignType.LAUNCH:
            return "launch program"
        if t == AssignType.FIRMWARE:
            return FIRMWARE_FUNCTIONS.get(self.p1, f"firmware function {self.p1}")
        if t == AssignType.NONE:
            return "none"
        return f"type {t} ({self.p1:#x}, {self.p2:#x})"


def default_assignment(slot: int) -> KeyAssignment:
    return KeyAssignment(kc.DEFAULT_SLOT_TYPE[slot], kc.DEFAULT_SLOT_P1[slot],
                         kc.DEFAULT_SLOT_P2[slot])


@dataclass
class MacroEvent:
    code: int              # key code (HID usage or 0xF1.. mouse)
    down: bool             # True = press, False = release
    delay_ms: int = 0      # delay *before* this event (ignored for the first)

    def describe(self) -> str:
        return f"{'+' if self.down else '-'}{kc.code_name(self.code)}"


@dataclass
class Macro:
    name: str = ""
    repeat: int = 1
    events: list[MacroEvent] = field(default_factory=list)


class LockBit(IntEnum):
    """Bits of report 7 (1 = key enabled); verified on hardware except bit 5."""
    TAB = 0
    CAPS_LOCK = 1
    LEFT_WIN = 2
    RIGHT_WIN = 3
    MENU = 4
    UNKNOWN5 = 5


LOCK_BIT_NAMES = {LockBit.TAB: "tab", LockBit.CAPS_LOCK: "capslock", LockBit.LEFT_WIN: "lwin",
                  LockBit.RIGHT_WIN: "rwin", LockBit.MENU: "menu", LockBit.UNKNOWN5: "bit5"}

#: built-in functions of assignment type 4 (verified on hardware)
FIRMWARE_FUNCTIONS = {1: "profile cycle", 7: "backlight brightness", 8: "Windows-key lock"}


@dataclass
class Lighting:
    switch: int = 1        # LtSwitch: 1 on, 0 off
    effect: int = 0        # LtEffectType; firmware-derived (1 = blinking, i.e. control == 8), writes ignored
    color: int = 4         # LtColor; sent as color+1 when color_flag (no effect on RX55: red LEDs)
    color_flag: int = 0    # LtFlag: send color
    control: int = 4       # LtControl: 1 off, 2 dim, 4 bright, 8 blinking (bright <-> off)
    timeout: int = 15      # LtTimeout


POLLING_RATES_HZ = (125, 500, 1000)


@dataclass
class Profile:
    # --- stored on the keyboard -------------------------------------------
    polling_hz: int = 1000
    keymap: list[int] = field(default_factory=lambda: list(kc.DEFAULT_KEYMAP))
    #: raw 144-byte matrix as read from the device (None = unknown); used as
    #: the base for positions outside the 104 UI keys when writing
    matrix: list[int] | None = None
    lock_flags: int = 0x3F
    assignments: list[KeyAssignment] = field(
        default_factory=lambda: [default_assignment(i) for i in range(kc.NUM_SLOTS)])
    macros: dict[int, Macro] = field(default_factory=dict)
    lighting: Lighting = field(default_factory=Lighting)
    # --- host-side only (as in the vendor software) -----------------------
    name: str = ""
    launch: dict[int, str] = field(default_factory=dict)   # slot -> command
    game_file: str = ""
    media_player: int = 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["macros"] = {str(k): v for k, v in d["macros"].items()}
        d["launch"] = {str(k): v for k, v in d["launch"].items()}
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        p = cls()
        p.polling_hz = int(d.get("polling_hz", p.polling_hz))
        p.keymap = [int(x) for x in d.get("keymap", p.keymap)]
        if len(p.keymap) != 104:
            raise ValueError("keymap must have 104 entries")
        if d.get("matrix") is not None:
            p.matrix = [int(x) for x in d["matrix"]]
            if len(p.matrix) != 144:
                raise ValueError("matrix must have 144 entries")
        p.lock_flags = int(d.get("lock_flags", p.lock_flags))
        if "assignments" in d:
            p.assignments = [KeyAssignment(**a) for a in d["assignments"]]
            if len(p.assignments) != kc.NUM_SLOTS:
                raise ValueError(f"assignments must have {kc.NUM_SLOTS} entries")
        p.macros = {
            int(k): Macro(m.get("name", ""), int(m.get("repeat", 1)),
                          [MacroEvent(**e) for e in m.get("events", [])])
            for k, m in d.get("macros", {}).items()}
        if "lighting" in d:
            p.lighting = Lighting(**d["lighting"])
        p.name = d.get("name", "")
        p.launch = {int(k): v for k, v in d.get("launch", {}).items()}
        p.game_file = d.get("game_file", "")
        p.media_player = int(d.get("media_player", 0))
        return p
