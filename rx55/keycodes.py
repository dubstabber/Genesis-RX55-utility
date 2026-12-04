"""Key code tables for the Genesis RX55.

The keyboard uses a single 8-bit code space for remapping (report 6), macro
events (report 9) and key-assignment parameters (report 8):

* 0x04-0xA4, 0xE0-0xE7: USB HID keyboard usages (page 0x07)
* 0xA0-0xDF (subset):   firmware media / browser / Fn-layer codes
* 0xF1-0xF7:            mouse functions

Tables marked "from Monitor.EXE"/"from Option.exe" were extracted verbatim
from the vendor binaries (addresses in docs/re-notes.md).
"""

from __future__ import annotations

# --------------------------------------------------------------------------
# HID keyboard usages (subset relevant to a 104/105-key board)
# --------------------------------------------------------------------------

HID_NAMES: dict[int, str] = {}

for _i, _c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    HID_NAMES[0x04 + _i] = _c
for _i, _c in enumerate("1234567890"):
    HID_NAMES[0x1E + _i] = _c
for _i in range(12):
    HID_NAMES[0x3A + _i] = f"F{_i + 1}"
for _i in range(12):
    HID_NAMES[0x68 + _i] = f"F{_i + 13}"
for _i, _c in enumerate("123456789"):
    HID_NAMES[0x59 + _i] = f"KP{_c}"

HID_NAMES.update({
    0x28: "Enter", 0x29: "Esc", 0x2A: "Backspace", 0x2B: "Tab", 0x2C: "Space",
    0x2D: "Minus", 0x2E: "Equal", 0x2F: "LeftBracket", 0x30: "RightBracket",
    0x31: "Backslash", 0x32: "NonUSHash", 0x33: "Semicolon", 0x34: "Apostrophe",
    0x35: "Grave", 0x36: "Comma", 0x37: "Period", 0x38: "Slash",
    0x39: "CapsLock", 0x46: "PrintScreen", 0x47: "ScrollLock", 0x48: "Pause",
    0x49: "Insert", 0x4A: "Home", 0x4B: "PageUp", 0x4C: "Delete", 0x4D: "End",
    0x4E: "PageDown", 0x4F: "Right", 0x50: "Left", 0x51: "Down", 0x52: "Up",
    0x53: "NumLock", 0x54: "KPSlash", 0x55: "KPAsterisk", 0x56: "KPMinus",
    0x57: "KPPlus", 0x58: "KPEnter", 0x62: "KP0", 0x63: "KPDot",
    0x64: "NonUSBackslash", 0x65: "Menu", 0x66: "Power", 0x67: "KPEqual",
    0x74: "Execute", 0x75: "Help", 0x77: "Select", 0x78: "Stop", 0x79: "Again",
    0x7A: "Undo", 0x7B: "Cut", 0x7C: "Copy", 0x7D: "Paste", 0x7E: "Find",
    0x7F: "Mute", 0x80: "VolumeUp", 0x81: "VolumeDown", 0x85: "KPComma",
    0x87: "Intl1", 0x88: "Intl2", 0x89: "Intl3", 0x8A: "Intl4", 0x8B: "Intl5",
    0x90: "Lang1", 0x91: "Lang2", 0x92: "Lang3", 0x93: "Lang4", 0x94: "Lang5",
    0xE0: "LeftCtrl", 0xE1: "LeftShift", 0xE2: "LeftAlt", 0xE3: "LeftMeta",
    0xE4: "RightCtrl", 0xE5: "RightShift", 0xE6: "RightAlt", 0xE7: "RightMeta",
})

# --------------------------------------------------------------------------
# Firmware media / browser codes (type-6 assignments and remap targets).
# From Option.exe g_MediaCodes (0x4652BC) / g_BrowserCodes (0x4652CC),
# in the order of the vendor dialogs.
# --------------------------------------------------------------------------

MEDIA_NAMES: dict[int, str] = {
    0xC4: "MediaPlayer", 0xBA: "PlayPause", 0xB8: "MediaStop", 0xBB: "PrevTrack",
    0xB9: "NextTrack", 0xB2: "MediaMute", 0xB1: "MediaVolumeDown", 0xB0: "MediaVolumeUp",
}
BROWSER_NAMES: dict[int, str] = {
    0xBD: "BrowserBack", 0xBE: "BrowserForward", 0xBF: "BrowserStop",
    0xC7: "BrowserRefresh", 0xC1: "BrowserFavorites", 0xB3: "BrowserSearch",
    0xB4: "BrowserHome", 0xB7: "Email", 0xC5: "MyComputer", 0xC6: "Calculator",
}

# --------------------------------------------------------------------------
# Mouse codes (remap targets / macro events). Option.exe VK_to_Name and
# CommitPanelToWorkingKey.
# --------------------------------------------------------------------------

MOUSE_NAMES: dict[int, str] = {
    0xF1: "MouseLeft", 0xF2: "MouseRight", 0xF3: "MouseMiddle",
    0xF4: "MouseBack", 0xF5: "MouseForward",
    0xF6: "MouseDoubleClick", 0xF7: "FireKey",
}

CODE_NAMES: dict[int, str] = {**HID_NAMES, **MEDIA_NAMES, **BROWSER_NAMES, **MOUSE_NAMES}

_ALIASES = {
    "ESCAPE": 0x29, "RETURN": 0x28, "BKSP": 0x2A, "SPACEBAR": 0x2C, "CAPS": 0x39,
    "CTRL": 0xE0, "LCTRL": 0xE0, "RCTRL": 0xE4, "SHIFT": 0xE1, "LSHIFT": 0xE1,
    "RSHIFT": 0xE5, "ALT": 0xE2, "LALT": 0xE2, "RALT": 0xE6, "ALTGR": 0xE6,
    "WIN": 0xE3, "LWIN": 0xE3, "RWIN": 0xE7, "SUPER": 0xE3, "META": 0xE3,
    "LEFTWIN": 0xE3, "RIGHTWIN": 0xE7, "APP": 0x65, "APPLICATION": 0x65,
    "CONTEXT": 0x65, "INS": 0x49, "DEL": 0x4C, "PGUP": 0x4B, "PGDN": 0x4E,
    "PRTSC": 0x46, "PRINT": 0x46, "SCRLK": 0x47, "BREAK": 0x48, "NUMLK": 0x53,
    "-": 0x2D, "=": 0x2E, "[": 0x2F, "]": 0x30, "\\": 0x31, ";": 0x33,
    "'": 0x34, "`": 0x35, ",": 0x36, ".": 0x37, "/": 0x38,
    "LEFTBUTTON": 0xF1, "RIGHTBUTTON": 0xF2, "MIDDLEBUTTON": 0xF3,
}

_BY_NAME: dict[str, int] = {n.upper(): c for c, n in CODE_NAMES.items()}
_BY_NAME.update(_ALIASES)


def code_name(code: int) -> str:
    """Human readable name of a key code (falls back to hex)."""
    return CODE_NAMES.get(code, f"0x{code:02X}")


def parse_code(text: str) -> int:
    """Parse a key name (case-insensitive) or a hex/decimal number."""
    t = text.strip()
    u = t.upper()
    if u in _BY_NAME:
        return _BY_NAME[u]
    try:
        v = int(t, 0)
    except ValueError:
        raise ValueError(f"unknown key name: {text!r}") from None
    if not 0 <= v <= 0xFF:
        raise ValueError(f"key code out of range: {text!r}")
    return v


# --------------------------------------------------------------------------
# Modifier mask used by assignment types 2 and 9.
# --------------------------------------------------------------------------

MOD_CTRL, MOD_SHIFT, MOD_ALT, MOD_WIN = 1, 2, 4, 8
MOD_NAMES = {MOD_CTRL: "Ctrl", MOD_SHIFT: "Shift", MOD_ALT: "Alt", MOD_WIN: "Win"}
_MOD_BY_NAME = {
    "CTRL": MOD_CTRL, "CONTROL": MOD_CTRL, "SHIFT": MOD_SHIFT, "ALT": MOD_ALT,
    "WIN": MOD_WIN, "SUPER": MOD_WIN, "META": MOD_WIN, "GUI": MOD_WIN,
}


def format_combo(mods: int, code: int) -> str:
    parts = [n for bit, n in MOD_NAMES.items() if mods & bit]
    parts.append(code_name(code))
    return "+".join(parts)


def parse_combo(text: str) -> tuple[int, int]:
    """Parse "ctrl+shift+a" into (modifier mask, key code)."""
    parts = [p for p in text.replace(" ", "").split("+") if p]
    if not parts:
        raise ValueError("empty key combination")
    mods = 0
    for p in parts[:-1]:
        bit = _MOD_BY_NAME.get(p.upper())
        if bit is None:
            raise ValueError(f"unknown modifier {p!r} (use ctrl/shift/alt/win)")
        mods |= bit
    return mods, parse_code(parts[-1])


# --------------------------------------------------------------------------
# Layout tables.
# --------------------------------------------------------------------------

# The 104 keys the vendor UI lets you remap, in UI order; each value is the
# key's default code.  From Monitor.EXE g_UiKeyOrder104 (0x41C548).
# Note: the key left of the tall Enter is HID 0x32 (ISO "#~"), not 0x31.
UI_KEYS: tuple[int, ...] = tuple(bytes.fromhex(
    "29 3a 3b 3c 3d 3e 3f 40 41 42 43 44 45 46 47 48 "        # Esc F1-F12 PrtSc ScrLk Pause
    "35 1e 1f 20 21 22 23 24 25 26 27 2d 2e 2a "              # ` 1-0 - = Backspace
    "2b 14 1a 08 15 17 1c 18 0c 12 13 2f 30 28 "              # Tab Q-P [ ] Enter
    "39 04 16 07 09 0a 0b 0d 0e 0f 33 34 32 "                 # Caps A-L ; ' #
    "e1 1d 1b 06 19 05 11 10 36 37 38 e5 "                    # LShift Z-/ RShift
    "e0 e3 e2 2c e6 e7 65 e4 "                                # bottom row
    "49 4c 50 4a 4d 52 51 4b 4e 4f "                          # nav cluster
    "53 5f 5c 59 62 54 60 5d 5a 55 61 5e 5b 63 56 57 58"))    # keypad
assert len(UI_KEYS) == 104

# Factory content of the 144-entry key matrix (report 6, bytes 8..151).
# From Monitor.EXE g_MatrixDefaultKeys144 (0x41C5B0).
MATRIX_DEFAULT: tuple[int, ...] = tuple(bytes.fromhex(
    "90 62 e7 26 ca cc b4 91 98 5d e5 b1 b0 a9 92 24 47 a3 a4 59 a7 e6 d8 1f "
    "57 b2 58 00 55 23 4a 4d 61 dc 32 63 a8 56 4b 22 12 d6 07 34 37 65 d7 94 "
    "60 da e1 cb 54 21 49 c5 18 1c 04 0b 10 11 50 5c 31 2a 89 5a 28 db cd 20 "
    "1a 39 0e 64 1b 8a d0 46 13 2f 33 a6 5b 38 2d 27 b7 5e bb ba b9 c4 25 b8 "
    "0c 30 16 d5 36 87 2e 52 15 17 09 0a 19 05 4e 4f 08 d2 0f d3 06 88 d1 d9 "
    "14 2b 0d dd 1d 8b 35 d4 5f 85 e2 2c 53 51 4c ce 48 a0 a5 a1 e0 a2 e4 1e"))
assert len(MATRIX_DEFAULT) == 144

# Position of each UI key inside the matrix, or None.  Esc, F1-F12 and Left
# Win do not appear in the factory matrix (it holds 0xD0-0xDD there, most
# likely Fn-layer keys), so the vendor software silently ignores remaps of
# those 14 keys.  We do the same.
UI_TO_MATRIX: tuple[int | None, ...] = tuple(
    MATRIX_DEFAULT.index(c) if c in MATRIX_DEFAULT else None for c in UI_KEYS)
REMAPPABLE_UI: tuple[bool, ...] = tuple(p is not None for p in UI_TO_MATRIX)


def ui_keymap_to_matrix(keymap: list[int] | tuple[int, ...],
                        base: bytes | list[int] | tuple[int, ...] | None = None) -> bytes:
    """Build the 144-byte matrix (vendor Keymap_UiToMatrix).

    The vendor always starts from MATRIX_DEFAULT; passing the matrix read
    from the device as ``base`` preserves positions outside the 104 UI keys
    (real devices were seen to differ from the vendor table there)."""
    if len(keymap) != 104:
        raise ValueError("keymap must have 104 entries")
    if base is not None and len(base) != 144:
        raise ValueError("base matrix must have 144 entries")
    m = bytearray(MATRIX_DEFAULT if base is None else base)
    for ui_idx, pos in enumerate(UI_TO_MATRIX):
        if pos is not None:
            m[pos] = keymap[ui_idx] & 0xFF
    return bytes(m)


def matrix_to_ui_keymap(matrix: bytes) -> list[int]:
    """Extract the 104 UI keys from a 144-byte matrix (vendor Keymap_MatrixToUi)."""
    if len(matrix) < 144:
        raise ValueError("matrix must have 144 entries")
    return [matrix[pos] if pos is not None else UI_KEYS[i]
            for i, pos in enumerate(UI_TO_MATRIX)]


DEFAULT_KEYMAP: tuple[int, ...] = UI_KEYS

# --------------------------------------------------------------------------
# Programmable keys (report 8 slots) and their factory defaults.
# From Option.exe g_DefaultSlotType/g_DefaultSlotP1/... (0x454308).
# --------------------------------------------------------------------------

NUM_SLOTS = 15
SLOT_NAMES: tuple[str, ...] = (
    "M6", "M7", "P", "T4", "T5", "M1", "M2", "M3", "M4", "M5",
    "G6", "G7", "G8", "G9", "G10",
)
#: slots that exist on the RX55 and are user-configurable
CONFIGURABLE_SLOTS: tuple[int, ...] = (5, 6, 7, 8, 9, 0, 1)

DEFAULT_SLOT_TYPE = (2, 2, 4, 4, 4, 2, 2, 2, 2, 2, 10, 10, 10, 10, 11)
DEFAULT_SLOT_P1 = (1, 1, 1, 7, 8, 1, 1, 1, 1, 1, 0, 0, 0, 0, 14)
DEFAULT_SLOT_P2 = (0x23, 0x24, 0, 0, 0, 0x1E, 0x1F, 0x20, 0x21, 0x22, 4, 5, 6, 7, 0)


def parse_slot(text: str) -> int:
    """Accept "M1".."M7", "G1".."G10", "T1".."T5" or a raw slot number."""
    u = text.strip().upper()
    if u in SLOT_NAMES:
        return SLOT_NAMES.index(u)
    if u.startswith("G") and u[1:].isdigit() and 1 <= int(u[1:]) <= 10:
        return 4 + int(u[1:])
    if u.startswith("T") and u[1:].isdigit() and 1 <= int(u[1:]) <= 5:
        return int(u[1:]) - 1
    if u.isdigit() and 0 <= int(u) < NUM_SLOTS:
        return int(u)
    raise ValueError(f"unknown programmable key {text!r} (use M1..M7)")


# Presets offered by the vendor "Base" and "Advance" panels (type 9).
BASE_PRESETS: dict[str, tuple[int, int]] = {
    "cut": (MOD_CTRL, 0x1B), "copy": (MOD_CTRL, 0x06), "paste": (MOD_CTRL, 0x19),
    "select-all": (MOD_CTRL, 0x04), "find": (MOD_CTRL, 0x09), "new": (MOD_CTRL, 0x11),
    "print": (MOD_CTRL, 0x13), "save": (MOD_CTRL, 0x16), "undo": (MOD_CTRL, 0x1D),
}
ADVANCE_PRESETS: dict[str, tuple[int, int]] = {
    "switch-window": (MOD_ALT, 0x2B), "close-window": (MOD_ALT, 0x3D),
    "lock-pc": (MOD_WIN, 0x0F), "run": (MOD_WIN, 0x15), "show-desktop": (MOD_WIN, 0x07),
}
