"""Linux hidraw transport (stdlib only)."""

from __future__ import annotations

import errno
import fcntl
import os
import select
from dataclasses import dataclass
from pathlib import Path

from .protocol import CONFIG_USAGE_PAGE, PID, VID

_IOC_WRITE, _IOC_READ = 1, 2


def _ioc(direction: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord("H") << 8) | nr


def HIDIOCSFEATURE(size: int) -> int:  # noqa: N802 (kernel name)
    return _ioc(_IOC_WRITE | _IOC_READ, 0x06, size)


def HIDIOCGFEATURE(size: int) -> int:  # noqa: N802
    return _ioc(_IOC_WRITE | _IOC_READ, 0x07, size)


class DeviceNotFound(RuntimeError):
    pass


@dataclass
class HidrawInfo:
    path: str
    name: str
    phys: str


def _has_usage_page(descriptor: bytes, page: int) -> bool:
    """True if the report descriptor contains a top-level Usage Page ``page``."""
    i = 0
    while i < len(descriptor):
        b = descriptor[i]
        if b == 0xFE:  # long item
            if i + 1 >= len(descriptor):
                break
            i += 3 + descriptor[i + 1]
            continue
        size = (0, 1, 2, 4)[b & 3]
        tag = b & 0xFC
        val = int.from_bytes(descriptor[i + 1:i + 1 + size], "little")
        if tag == 0x04 and val == page:  # Usage Page (global)
            return True
        i += 1 + size
    return False


def find_devices(sysfs: str = "/sys/class/hidraw") -> list[HidrawInfo]:
    """hidraw nodes of RX55 keyboards exposing the configuration collection."""
    found = []
    root = Path(sysfs)
    if not root.is_dir():
        return found
    for node in sorted(root.iterdir()):
        dev = node / "device"
        try:
            uevent = (dev / "uevent").read_text()
            desc = (dev / "report_descriptor").read_bytes()
        except OSError:
            continue
        props = dict(line.split("=", 1) for line in uevent.splitlines() if "=" in line)
        hid_id = props.get("HID_ID", "")
        try:
            _bus, vid, pid = (int(x, 16) for x in hid_id.split(":"))
        except ValueError:
            continue
        if (vid, pid) != (VID, PID) or not _has_usage_page(desc, CONFIG_USAGE_PAGE):
            continue
        found.append(HidrawInfo(f"/dev/{node.name}", props.get("HID_NAME", ""),
                                props.get("HID_PHYS", "")))
    return found


class HidrawTransport:
    """Feature-report and input-report access to one hidraw node."""

    def __init__(self, path: str | None = None):
        if path is None:
            devs = find_devices()
            if not devs:
                raise DeviceNotFound(
                    "Genesis RX55 (1ea7:2001) configuration interface not found")
            path = devs[0].path
        self.path = path
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
        except PermissionError as e:
            raise PermissionError(
                f"{path}: permission denied - install udev/70-genesis-rx55.rules "
                "(see README) or run as root") from e

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def set_feature(self, data: bytes) -> None:
        buf = bytearray(data)
        fcntl.ioctl(self.fd, HIDIOCSFEATURE(len(buf)), buf, True)

    def get_feature(self, report_id: int, size: int) -> bytes:
        buf = bytearray(size)
        buf[0] = report_id
        n = fcntl.ioctl(self.fd, HIDIOCGFEATURE(size), buf, True)
        return bytes(buf[:n]) if n > 0 else bytes(buf)

    def read_input(self, timeout: float | None = None) -> bytes | None:
        """Read one input report (any ID). None on timeout."""
        r, _, _ = select.select([self.fd], [], [], timeout)
        if not r:
            return None
        try:
            return os.read(self.fd, 64)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EINTR):
                return None
            raise
