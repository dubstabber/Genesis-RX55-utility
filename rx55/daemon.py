"""Event daemon: does what the vendor Monitor.EXE did on the host side.

* launch-program keys (assignment type 11) run a configured command
* player keys (event 0x6000) are forwarded to MPRIS via ``playerctl``
* profile / Win-lock / macro-recording changes produce desktop notifications
"""

from __future__ import annotations

import fcntl
import logging
import os
import shutil
import subprocess
import sys
import time

from . import keycodes as kc
from . import protocol as P
from .config import HostConfig
from .device import Keyboard
from .hidraw import DeviceNotFound

log = logging.getLogger(__name__)

_PLAYERCTL = {0x21: "next", 0x22: "previous", 0x23: "play-pause", 0x24: "stop"}


def _lock_path() -> str:
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "rx55-daemon.lock")


def daemon_running() -> bool:
    """True if an ``rx55 daemon`` process holds the daemon lock."""
    try:
        fd = os.open(_lock_path(), os.O_RDONLY | os.O_CLOEXEC)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)        # also releases our probe lock
    return False


def _spawn(cmd: str | list[str]) -> None:
    try:
        subprocess.Popen(cmd, shell=isinstance(cmd, str), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except OSError as e:
        log.warning("cannot run %r: %s", cmd, e)


class EventHandler:
    def __init__(self, kb: Keyboard | None, cfg: HostConfig, notify: bool = True):
        self.kb = kb
        self.cfg = cfg
        self.active = 0
        self.desktop_notify = notify

    def notify(self, text: str) -> None:
        log.info("%s", text)
        if self.desktop_notify and self.cfg.notify and shutil.which("notify-send"):
            _spawn(["notify-send", "-a", "Genesis RX55", "-t", "1500", "Genesis RX55", text])

    def handle(self, ev: P.Event) -> None:
        log.debug("event %s", ev.describe())
        c, p = ev.code, ev.param
        if c == P.EV_PROFILE and 1 <= p <= 5:
            self.active = p - 1
            name = self.cfg.profiles[self.active].name
            self.notify(f"Profile {p}" + (f" – {name}" if name else ""))
        elif c == P.EV_WINLOCK:
            self.notify("Windows key unlocked" if p else "Windows key locked")
        elif c == P.EV_LAUNCH and not ev.released:
            if p == 0:
                if shutil.which("rx55-gui"):
                    _spawn(["rx55-gui"])
                return
            slot = (p & 0xFF) - 1
            cmd = self.cfg.profiles[self.active].launch.get(str(slot))
            if cmd:
                log.info("launch key %s (profile %d): running %r",
                         kc.SLOT_NAMES[slot] if 0 <= slot < kc.NUM_SLOTS else slot,
                         self.active + 1, cmd)
                _spawn(cmd)
            else:
                log.warning("launch key slot %d pressed but profile %d has no command for it",
                            slot, self.active + 1)
        elif c == P.EV_MEDIA and not ev.released:
            action = p & 0xFF
            if action == 0x20:
                if self.cfg.media_player_command:
                    _spawn(self.cfg.media_player_command)
            elif action in _PLAYERCTL and shutil.which("playerctl"):
                log.info("player key: playerctl %s", _PLAYERCTL[action])
                _spawn(["playerctl", _PLAYERCTL[action]])
        elif c == P.EV_MACRO_RECORDED:
            self.notify(f"Macro recorded on slot {p - 1}")
        elif c in (P.EV_LIGHT_COLOR, P.EV_LIGHT_LEVEL):
            log.info("%s", ev.describe())


def run(path: str | None = None) -> None:
    """Run forever, reconnecting when the keyboard is unplugged."""
    lock_fd = os.open(_lock_path(), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    for _ in range(20):    # a GUI probing daemon_running() holds the lock for microseconds
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            time.sleep(0.05)
    else:
        sys.exit("rx55 daemon is already running")
    log.info("rx55 daemon started")
    while True:
        try:
            kb = Keyboard.open(path)
        except (DeviceNotFound, FileNotFoundError):
            time.sleep(3)
            continue
        log.info("connected to %s", kb.t.path)
        try:
            h = EventHandler(kb, HostConfig.load())
            try:
                h.active = kb.get_active_profile()
            except Exception as e:  # noqa: BLE001 - keep the daemon alive
                log.warning("cannot read active profile: %s", e)
            while True:
                data = kb.t.read_input(None)
                if data is None:
                    continue
                ev = P.parse_event(data)
                if ev is not None:
                    h.cfg = HostConfig.load()
                    h.handle(ev)
        except OSError as e:
            log.info("device lost (%s), waiting for it to come back", e)
        finally:
            kb.close()
        time.sleep(1)
