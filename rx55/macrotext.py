"""Human-friendly text form of macros.

Tokens (whitespace separated)::

    +KEY     press KEY            -KEY     release KEY
    KEY      tap KEY (press + release)
    250      wait 250 ms before the next event (also "250ms", "1.5s")

Example: ``+LeftShift h -LeftShift e l l o`` types "Hello".
"""

from __future__ import annotations

import re

from . import keycodes as kc
from .model import MacroEvent

_DELAY_RE = re.compile(r"^(\d+(?:\.\d+)?)(ms|s)?$", re.IGNORECASE)


def parse(text: str, default_delay_ms: int = 50) -> list[MacroEvent]:
    events: list[MacroEvent] = []
    pending: int | None = None

    def add(code: int, down: bool) -> None:
        nonlocal pending
        delay = 0 if not events else (pending if pending is not None else default_delay_ms)
        events.append(MacroEvent(code, down, delay))
        pending = None

    for tok in text.split():
        m = _DELAY_RE.match(tok)
        if m:
            val = float(m.group(1)) * (1000 if (m.group(2) or "").lower() == "s" else 1)
            pending = (pending or 0) + int(round(val))
            continue
        if tok[0] in "+-" and len(tok) > 1:
            add(kc.parse_code(tok[1:]), tok[0] == "+")
        else:
            code = kc.parse_code(tok)
            add(code, True)
            add(code, False)
    return events


def format(events: list[MacroEvent]) -> str:  # noqa: A001 - module-level API
    out: list[str] = []
    for i, ev in enumerate(events):
        if i and ev.delay_ms:
            out.append(f"{ev.delay_ms}ms")
        out.append(("+" if ev.down else "-") + kc.code_name(ev.code))
    return " ".join(out)
