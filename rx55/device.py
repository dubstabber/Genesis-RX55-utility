"""High level access to the keyboard, following the vendor's command sequences."""

from __future__ import annotations

import contextlib
import fcntl
import logging
import os
import secrets
import time
from typing import Callable, Iterator, Protocol

from . import keycodes as kc
from . import protocol as P
from .model import NUM_PROFILES, AssignType, KeyAssignment, Lighting, Macro, Profile

log = logging.getLogger(__name__)


class Transport(Protocol):
    def set_feature(self, data: bytes) -> None: ...
    def get_feature(self, report_id: int, size: int) -> bytes: ...
    def read_input(self, timeout: float | None = None) -> bytes | None: ...
    def close(self) -> None: ...


class DeviceError(RuntimeError):
    pass


def _lock_path() -> str:
    base = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return os.path.join(base, "rx55.lock")


class Keyboard:
    """RX55 configuration interface.

    ``select_delay`` is the pause between a select command and the data read
    (the vendor uses 200 ms); ``sleep`` can be replaced in tests.
    """

    def __init__(self, transport: Transport, *, select_delay: float = 0.2,
                 sleep: Callable[[float], None] = time.sleep, lock: bool = True):
        self.t = transport
        self.select_delay = select_delay
        self.sleep = sleep
        self._lock_fd: int | None = None
        self._lock_depth = 0
        self._use_lock = lock

    @classmethod
    def open(cls, path: str | None = None, **kw) -> "Keyboard":
        from .hidraw import HidrawTransport
        return cls(HidrawTransport(path), **kw)

    def close(self) -> None:
        self.t.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------------
    # low level
    # ------------------------------------------------------------------
    @contextlib.contextmanager
    def transaction(self) -> Iterator[None]:
        """Serialise multi-report exchanges between processes (CLI vs daemon)."""
        if not self._use_lock:
            yield
            return
        if self._lock_depth == 0:
            self._lock_fd = os.open(_lock_path(), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
            fcntl.flock(self._lock_fd, fcntl.LOCK_EX)
        self._lock_depth += 1
        try:
            yield
        finally:
            self._lock_depth -= 1
            if self._lock_depth == 0 and self._lock_fd is not None:
                fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
                os.close(self._lock_fd)
                self._lock_fd = None

    def _get(self, rid: int) -> bytes:
        data = self.t.get_feature(rid, P.REPORT_SIZE[rid])
        log.debug("GET %02X -> %s", rid, data.hex(" "))
        return data

    def _set(self, data: bytes) -> None:
        log.debug("SET %s", data.hex(" "))
        self.t.set_feature(data)

    def wait_status(self, initial_ms: int) -> None:
        """Vendor Dev_WaitStatus_R4: poll report 4 until not busy."""
        delays = [initial_ms, 1000, 1500] + [2000] * 7
        status = None
        for d in delays:
            self.sleep(d / 1000)
            status = P.parse_status(self._get(P.R_SELECT))
            if status != P.STATUS_BUSY:
                break
        if status != P.STATUS_OK:
            raise DeviceError(f"device reported status {status}")

    def _write(self, data: bytes, wait_ms: int) -> None:
        with self.transaction():
            self._set(data)
            self.wait_status(wait_ms)

    def _select_get(self, profile: int, selector: int, rid: int, *, wait_ms: int | None = None) -> bytes:
        with self.transaction():
            self._set(P.select(profile, selector))
            if wait_ms is None:
                self.sleep(self.select_delay)
            else:
                self.wait_status(wait_ms)
            return self._get(rid)

    # ------------------------------------------------------------------
    # global state
    # ------------------------------------------------------------------
    def get_active_profile(self) -> int:
        with self.transaction():
            p = P.parse_active_profile(self._get(P.R_PROFILE))
        if not 0 <= p < NUM_PROFILES:
            raise DeviceError(f"invalid active profile {p}")
        return p

    def set_active_profile(self, profile: int) -> None:
        self._write(P.set_active_profile(profile), 100)

    def get_fw_version(self) -> int:
        with self.transaction():
            return P.parse_fw_version(self._get(P.R_FWVER))

    def get_access_code(self) -> bytes:
        with self.transaction():
            return P.parse_access_code(self._get(P.R_ACCESS))

    def set_access_code(self, code: bytes | None = None) -> bytes:
        if code is None:
            code = secrets.token_bytes(4) + bytes(12)
        self._write(P.write_access_code(code), 100)
        return code

    def session_command(self) -> None:
        self._write(P.session_command(), 100)

    # ------------------------------------------------------------------
    # per-profile blocks
    # ------------------------------------------------------------------
    def read_polling(self, profile: int) -> int:
        return P.parse_polling(self._select_get(profile, P.SEL_POLL, P.R_POLL))

    def write_polling(self, profile: int, hz: int) -> None:
        self._write(P.write_polling(profile, hz), 100)

    def read_matrix(self, profile: int) -> bytes:
        return P.parse_matrix(self._select_get(profile, P.SEL_KEYMAP, P.R_KEYMAP))

    def read_keymap(self, profile: int) -> list[int]:
        return kc.matrix_to_ui_keymap(self.read_matrix(profile))

    def write_keymap(self, profile: int, keymap: list[int], base: bytes | None = None) -> None:
        """Write the 104-key map. Matrix positions outside the UI keys are
        taken from ``base`` or, if omitted, from the device (read-modify-write)."""
        with self.transaction():
            if base is None:
                base = self.read_matrix(profile)
            self._write(P.write_keymap(profile, keymap, base), 200)

    def read_lock(self, profile: int) -> int:
        return P.parse_lock(self._select_get(profile, P.SEL_LOCK, P.R_LOCK))

    def write_lock(self, profile: int, flags: int) -> None:
        self._write(P.write_lock(profile, flags), 100)

    def read_assignments(self, profile: int) -> list[KeyAssignment]:
        return P.parse_assignments(self._select_get(profile, P.SEL_ASSIGN, P.R_ASSIGN))

    def write_assignments(self, profile: int, assigns: list[KeyAssignment]) -> None:
        self._write(P.write_assignments(profile, assigns), 200)

    def read_macro(self, profile: int, slot: int, retries: int = 3) -> Macro:
        last: Exception | None = None
        for attempt in range(retries):
            try:
                return P.parse_macro(self._select_get(profile, slot, P.R_MACRO, wait_ms=300))
            except (DeviceError, OSError) as e:
                last = e
                if attempt + 1 < retries:
                    self.sleep(0.5)
        raise DeviceError(f"reading macro {profile}/{slot} failed: {last}")

    def write_macro(self, profile: int, slot: int, macro: Macro) -> None:
        self._write(P.write_macro(profile, slot, macro), 200)

    def read_lighting(self, profile: int) -> Lighting:
        return P.parse_lighting(self._select_get(profile, P.SEL_LIGHT, P.R_LIGHT))

    def write_lighting(self, profile: int, lt: Lighting) -> None:
        self._write(P.write_lighting(profile, lt), 100)

    # ------------------------------------------------------------------
    # whole profiles
    # ------------------------------------------------------------------
    def read_profile(self, profile: int, *, with_macros: bool = True) -> Profile:
        with self.transaction():
            p = Profile()
            p.polling_hz = self.read_polling(profile)
            p.matrix = list(self.read_matrix(profile))
            p.keymap = kc.matrix_to_ui_keymap(bytes(p.matrix))
            p.lock_flags = self.read_lock(profile)
            p.assignments = self.read_assignments(profile)
            if with_macros:
                for slot, a in enumerate(p.assignments):
                    if a.type == AssignType.MACRO:
                        p.macros[slot] = self.read_macro(profile, slot)
            p.lighting = self.read_lighting(profile)
            return p

    def write_profile(self, profile: int, p: Profile, *, sections: set[str] | None = None) -> None:
        """Write a profile. ``sections`` limits what is written
        (polling, keymap, lock, assign, macros, lighting); default = all."""
        s = sections or {"polling", "keymap", "lock", "assign", "macros", "lighting"}
        with self.transaction():
            if "polling" in s:
                self.write_polling(profile, p.polling_hz)
            if "keymap" in s:
                self.write_keymap(profile, p.keymap, bytes(p.matrix) if p.matrix else None)
            if "lock" in s:
                self.write_lock(profile, p.lock_flags)
            if "assign" in s:
                self.write_assignments(profile, p.assignments)
            if "macros" in s:
                for slot, a in enumerate(p.assignments):
                    if a.type == AssignType.MACRO:
                        self.write_macro(profile, slot, p.macros.get(slot, Macro()))
            if "lighting" in s:
                self.write_lighting(profile, p.lighting)
            self.set_access_code()

    def read_all(self) -> tuple[int, list[Profile]]:
        with self.transaction():
            active = self.get_active_profile()
            profiles = [self.read_profile(i) for i in range(NUM_PROFILES)]
            return active, profiles

    # ------------------------------------------------------------------
    # events
    # ------------------------------------------------------------------
    def events(self, timeout: float | None = None) -> Iterator[P.Event]:
        """Yield device events (input report 3). Stops after ``timeout`` s of silence."""
        while True:
            data = self.t.read_input(timeout)
            if data is None:
                return
            ev = P.parse_event(data)
            if ev is not None:
                yield ev


class FakeTransport:
    """In-memory emulation of the firmware, for tests and offline use.

    It implements the select/read and write semantics documented in
    docs/protocol.md; it is *not* a source of truth about the real device.
    """

    path = "emulator"

    def __init__(self):
        from . import keycodes as kc
        self.active = 0
        self.fw = 100
        self.access = bytes(16)
        self.status = P.STATUS_OK
        self.selected: tuple[int, int] | None = None
        self.blocks: dict[tuple[int, int], bytes] = {}
        for p in range(NUM_PROFILES):
            prof = Profile()
            self.blocks[(p, P.R_POLL)] = P.write_polling(p, prof.polling_hz)
            self.blocks[(p, P.R_KEYMAP)] = P.write_keymap(p, list(kc.DEFAULT_KEYMAP))
            self.blocks[(p, P.R_LOCK)] = P.write_lock(p, prof.lock_flags)
            self.blocks[(p, P.R_ASSIGN)] = P.write_assignments(p, prof.assignments)
            self.blocks[(p, P.R_LIGHT)] = P.write_lighting(p, prof.lighting)
            for s in range(kc.NUM_SLOTS):
                self.blocks[(p, 0x100 + s)] = P.write_macro(p, s, Macro())
        self.log: list[tuple[str, bytes]] = []
        self.inputs: list[bytes] = []

    _SEL_TO_RID = {P.SEL_POLL: P.R_POLL, P.SEL_KEYMAP: P.R_KEYMAP, P.SEL_LOCK: P.R_LOCK,
                   P.SEL_ASSIGN: P.R_ASSIGN, P.SEL_LIGHT: P.R_LIGHT}

    def set_feature(self, data: bytes) -> None:
        data = bytes(data)
        self.log.append(("set", data))
        rid = data[0]
        if rid == P.R_SELECT:
            self.selected = (data[1], data[2])
        elif rid == P.R_PROFILE:
            self.active = data[2]
        elif rid == P.R_ACCESS:
            self.access = data[2:18]
        elif rid == P.R_SESSION:
            pass
        elif rid == P.R_MACRO:
            self.blocks[(data[2], 0x100 + data[3])] = data
        elif rid in (P.R_POLL, P.R_KEYMAP, P.R_LOCK, P.R_ASSIGN, P.R_LIGHT):
            self.blocks[(data[2], rid)] = data
        else:
            raise OSError(32, f"unexpected report {rid:#x}")

    def get_feature(self, report_id: int, size: int) -> bytes:
        self.log.append(("get", bytes((report_id,))))
        if report_id == P.R_SELECT:
            out = bytes((P.R_SELECT, self.status))
        elif report_id == P.R_PROFILE:
            out = bytes((P.R_PROFILE, 3, self.active))
        elif report_id == P.R_FWVER:
            out = bytes((P.R_FWVER, 8, self.fw))
        elif report_id == P.R_ACCESS:
            out = bytes((P.R_ACCESS, 0x12)) + self.access
        else:
            if self.selected is None:
                raise OSError(32, "nothing selected")
            prof, sel = self.selected
            if sel < 0x40:
                expected, key = P.R_MACRO, (prof, 0x100 + sel)
            else:
                expected = self._SEL_TO_RID[sel]
                key = (prof, expected)
            if report_id != expected:
                raise OSError(32, "report does not match selection")
            out = self.blocks[key]
        return out.ljust(size, b"\0")[:size]

    def read_input(self, timeout: float | None = None) -> bytes | None:
        return self.inputs.pop(0) if self.inputs else None

    def close(self) -> None:
        pass
