"""Clickable drawing of the RX55 layout."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .. import keycodes as kc
from ..model import LockBit

SHORT = {
    "Esc": "Esc", "PrintScreen": "PrtSc", "ScrollLock": "ScrLk", "Pause": "Pause",
    "Grave": "`", "Minus": "-", "Equal": "=", "Backspace": "Bksp", "Tab": "Tab",
    "LeftBracket": "[", "RightBracket": "]", "Enter": "Enter", "CapsLock": "Caps",
    "Semicolon": ";", "Apostrophe": "'", "NonUSHash": "#", "Backslash": "\\",
    "LeftShift": "Shift", "RightShift": "Shift", "Comma": ",", "Period": ".", "Slash": "/",
    "LeftCtrl": "Ctrl", "RightCtrl": "Ctrl", "LeftMeta": "Win", "RightMeta": "Win",
    "LeftAlt": "Alt", "RightAlt": "AltGr", "Space": "", "Menu": "Menu",
    "Insert": "Ins", "Delete": "Del", "Home": "Home", "End": "End", "PageUp": "PgUp",
    "PageDown": "PgDn", "Up": "↑", "Down": "↓", "Left": "←", "Right": "→",
    "NumLock": "Num", "KPSlash": "/", "KPAsterisk": "*", "KPMinus": "-", "KPPlus": "+",
    "KPEnter": "Ent", "KPDot": ".",
}


def short_label(code: int) -> str:
    name = kc.code_name(code)
    if name in SHORT:
        return SHORT[name]
    if name.startswith("KP") and len(name) == 3:
        return name[2]
    return name


@dataclass
class KeyGeom:
    kind: str            # "std" (UI index) or "slot" (programmable slot)
    index: int
    x: float
    y: float
    w: float = 1.0
    h: float = 1.0
    iso_enter: bool = False


def _layout() -> list[KeyGeom]:
    keys: list[KeyGeom] = []
    ui = {c: i for i, c in enumerate(kc.UI_KEYS)}
    X = 1.5  # main block origin (left of it: M1-M5)

    def std(code, x, y, w=1.0, h=1.0, iso=False):
        keys.append(KeyGeom("std", ui[code], x, y, w, h, iso))

    # function row
    std(0x29, X, 0)
    for i in range(4):
        std(0x3A + i, X + 2 + i, 0)
        std(0x3E + i, X + 6.5 + i, 0)
        std(0x42 + i, X + 11 + i, 0)
    for i, c in enumerate((0x46, 0x47, 0x48)):
        std(c, X + 15.25 + i, 0)
    # number row
    y = 1.25
    for i, c in enumerate((0x35, 0x1E, 0x1F, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27,
                           0x2D, 0x2E)):
        std(c, X + i, y)
    std(0x2A, X + 13, y, 2)
    # QWERTY row
    y = 2.25
    std(0x2B, X, y, 1.5)
    for i, c in enumerate((0x14, 0x1A, 0x08, 0x15, 0x17, 0x1C, 0x18, 0x0C, 0x12, 0x13, 0x2F, 0x30)):
        std(c, X + 1.5 + i, y)
    std(0x28, X + 13.5, y, 1.5, 2, iso=True)
    # home row
    y = 3.25
    std(0x39, X, y, 1.75)
    for i, c in enumerate((0x04, 0x16, 0x07, 0x09, 0x0A, 0x0B, 0x0D, 0x0E, 0x0F, 0x33, 0x34, 0x32)):
        std(c, X + 1.75 + i, y)
    # shift row
    y = 4.25
    std(0xE1, X, y, 2.25)
    for i, c in enumerate((0x1D, 0x1B, 0x06, 0x19, 0x05, 0x11, 0x10, 0x36, 0x37, 0x38)):
        std(c, X + 2.25 + i, y)
    std(0xE5, X + 12.25, y, 2.75)
    # bottom row
    y = 5.25
    x = X
    for c, w in ((0xE0, 1.25), (0xE3, 1.25), (0xE2, 1.25), (0x2C, 6.25), (0xE6, 1.25),
                 (0xE7, 1.25), (0x65, 1.25), (0xE4, 1.25)):
        std(c, x, y, w)
        x += w
    # navigation cluster
    N = X + 15.25
    for i, c in enumerate((0x49, 0x4A, 0x4B)):
        std(c, N + i, 1.25)
    for i, c in enumerate((0x4C, 0x4D, 0x4E)):
        std(c, N + i, 2.25)
    std(0x52, N + 1, 4.25)
    for i, c in enumerate((0x50, 0x51, 0x4F)):
        std(c, N + i, 5.25)
    # keypad
    K = N + 3.25
    for i, c in enumerate((0x53, 0x54, 0x55, 0x56)):
        std(c, K + i, 1.25)
    for i, c in enumerate((0x5F, 0x60, 0x61)):
        std(c, K + i, 2.25)
    std(0x57, K + 3, 2.25, 1, 2)
    for i, c in enumerate((0x5C, 0x5D, 0x5E)):
        std(c, K + i, 3.25)
    for i, c in enumerate((0x59, 0x5A, 0x5B)):
        std(c, K + i, 4.25)
    std(0x58, K + 3, 4.25, 1, 2)
    std(0x62, K, 5.25, 2)
    std(0x63, K + 2, 5.25)
    # programmable keys: M1-M5 left, M6 M7 P brightness win-lock right
    for i, slot in enumerate((5, 6, 7, 8, 9)):
        keys.append(KeyGeom("slot", slot, 0, 1.25 + i))
    R = K + 4.5
    for i, slot in enumerate((0, 1, 2, 3, 4)):
        keys.append(KeyGeom("slot", slot, R, 1.25 + i))
    return keys


LAYOUT = _layout()
WIDTH_U = max(k.x + k.w for k in LAYOUT)
HEIGHT_U = max(k.y + k.h for k in LAYOUT)
SLOT_LABELS = {0: "M6", 1: "M7", 2: "P", 3: "☀", 4: "Win\nlock", 5: "M1", 6: "M2", 7: "M3",
               8: "M4", 9: "M5"}
LOCKABLE = {0x2B: (LockBit.TAB,), 0x39: (LockBit.CAPS_LOCK,), 0x65: (LockBit.MENU,),
            0xE3: (LockBit.LEFT_WIN,), 0xE7: (LockBit.RIGHT_WIN,)}

C_BG = QColor("#1e2124")
C_KEY = QColor("#3b4046")
C_KEY_FIXED = QColor("#2c3035")
C_KEY_SLOT = QColor("#4b3a6b")
C_KEY_FW = QColor("#34363a")
C_REMAP = QColor("#2d7dd2")
C_DISABLED = QColor("#a33b3b")
C_SELECT = QColor("#f0a030")
C_TEXT = QColor("#e8e8e8")
C_SUB = QColor("#9fd0ff")


class KeyboardView(QWidget):
    """Emits ``selected(kind, index)`` when a key is clicked."""

    selected = Signal(str, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(760, 230)
        self.keymap: list[int] = list(kc.DEFAULT_KEYMAP)
        self.lock_flags = 0x3F
        self.slot_text: dict[int, str] = {}
        self.current: tuple[str, int] | None = None

    def set_state(self, keymap: list[int], lock_flags: int, slot_text: dict[int, str]) -> None:
        self.keymap, self.lock_flags, self.slot_text = list(keymap), lock_flags, dict(slot_text)
        self.update()

    def select(self, kind: str, index: int) -> None:
        self.current = (kind, index)
        self.update()
        self.selected.emit(kind, index)

    # geometry ---------------------------------------------------------
    def _scale(self) -> tuple[float, float, float]:
        m = 10
        s = min((self.width() - 2 * m) / WIDTH_U, (self.height() - 2 * m) / HEIGHT_U)
        ox = (self.width() - s * WIDTH_U) / 2
        oy = (self.height() - s * HEIGHT_U) / 2
        return s, ox, oy

    def _path(self, k: KeyGeom, s: float, ox: float, oy: float) -> QPainterPath:
        p = QPainterPath()
        g = 0.06 * s
        if k.iso_enter:
            x0, y0 = ox + k.x * s + g, oy + k.y * s + g
            x1, y1 = ox + (k.x + k.w) * s - g, oy + (k.y + k.h) * s - g
            xm, ym = ox + (k.x + 0.25) * s + g, oy + (k.y + 1) * s - g
            p.moveTo(x0, y0)
            p.lineTo(x1, y0)
            p.lineTo(x1, y1)
            p.lineTo(xm, y1)
            p.lineTo(xm, ym)
            p.lineTo(x0, ym)
            p.closeSubpath()
        else:
            p.addRoundedRect(QRectF(ox + k.x * s + g, oy + k.y * s + g,
                                    k.w * s - 2 * g, k.h * s - 2 * g), 0.12 * s, 0.12 * s)
        return p

    def _key_at(self, pos: QPointF) -> KeyGeom | None:
        s, ox, oy = self._scale()
        for k in LAYOUT:
            if self._path(k, s, ox, oy).contains(pos):
                return k
        return None

    def event(self, ev):  # noqa: D401 - Qt API
        if ev.type() == QEvent.ToolTip:
            k = self._key_at(ev.position() if hasattr(ev, "position") else QPointF(ev.pos()))
            if k is None:
                QToolTip.hideText()
            elif k.kind == "std":
                default, cur = kc.UI_KEYS[k.index], self.keymap[k.index]
                text = kc.code_name(default)
                if cur != default:
                    text += f" → {kc.code_name(cur)}"
                if not kc.REMAPPABLE_UI[k.index]:
                    text += " (fixed in firmware)"
                QToolTip.showText(ev.globalPos(), text, self)
            else:
                QToolTip.showText(ev.globalPos(), f"{kc.SLOT_NAMES[k.index]}: "
                                  f"{self.slot_text.get(k.index, '') or 'built-in function'}", self)
            return True
        return super().event(ev)

    def mousePressEvent(self, ev):  # noqa: N802 (Qt API)
        k = self._key_at(ev.position())
        if k is not None:
            self.select(k.kind, k.index)

    # painting ---------------------------------------------------------
    def paintEvent(self, _ev):  # noqa: N802
        s, ox, oy = self._scale()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        qp.fillRect(self.rect(), C_BG)
        f_main = QFont(self.font())
        f_main.setPixelSize(max(8, int(s * 0.27)))
        f_sub = QFont(self.font())
        f_sub.setPixelSize(max(7, int(s * 0.21)))
        for k in LAYOUT:
            path = self._path(k, s, ox, oy)
            rect = path.boundingRect()
            if k.iso_enter:
                rect = QRectF(rect.x(), rect.y(), rect.width(), s * 0.94)
            sub = ""
            outline = QColor("#55595e")
            if k.kind == "std":
                default = kc.UI_KEYS[k.index]
                label = short_label(default)
                cur = self.keymap[k.index]
                fill = C_KEY if kc.REMAPPABLE_UI[k.index] else C_KEY_FIXED
                if cur != default:
                    fill, sub = C_REMAP, "→ " + short_label(cur)
                bits = LOCKABLE.get(default, ())
                if bits and any(not (self.lock_flags >> b) & 1 for b in bits):
                    fill, sub = C_DISABLED, "off"
            else:
                label = SLOT_LABELS.get(k.index, kc.SLOT_NAMES[k.index])
                fill = C_KEY_FW if k.index in (2, 3, 4) else C_KEY_SLOT
                sub = self.slot_text.get(k.index, "")
            if self.current == (k.kind, k.index):
                outline = C_SELECT
            qp.setPen(QPen(outline, 2 if outline == C_SELECT else 1))
            qp.setBrush(fill)
            qp.drawPath(path)
            qp.setPen(C_TEXT)
            qp.setFont(f_main)
            if sub:
                top = QRectF(rect.x(), rect.y() + 2, rect.width(), rect.height() * 0.55)
                qp.drawText(top, Qt.AlignCenter, label)
                qp.setPen(C_SUB)
                qp.setFont(f_sub)
                bot = QRectF(rect.x() + 1, rect.y() + rect.height() * 0.5,
                             rect.width() - 2, rect.height() * 0.45)
                qp.drawText(bot, Qt.AlignCenter, qp.fontMetrics().elidedText(
                    sub, Qt.ElideRight, int(bot.width())))
            else:
                qp.drawText(rect, Qt.AlignCenter, label)
        qp.end()
