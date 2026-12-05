"""Install ``rx55 daemon`` as a systemd user service (start at login)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

UNIT = "rx55-daemon.service"


def unit_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "systemd" / "user" / UNIT


def unit_text() -> str:
    # Run the same interpreter and package location as the caller, so this
    # also works when rx55 is used from a source checkout (python3 -m rx55).
    pkg_parent = Path(__file__).resolve().parent.parent
    return f"""[Unit]
Description=Genesis RX55 keyboard event daemon (launch keys, player keys, notifications)
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Environment="PYTHONPATH={pkg_parent}"
ExecStart="{sys.executable}" -m rx55 -v daemon
Restart=on-failure
RestartSec=5
# programs started by launch keys must survive a restart of the daemon
KillMode=process

[Install]
WantedBy=graphical-session.target
"""


def _systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True,
                          timeout=20)


def is_active() -> bool:
    try:
        return _systemctl("is-active", UNIT).stdout.strip() == "active"
    except (OSError, subprocess.SubprocessError):
        return False


def install_and_enable() -> None:
    """Write the unit file and ``systemctl --user enable --now`` it.
    Raises RuntimeError with systemctl's message on failure."""
    path = unit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit_text())
    for args in (("daemon-reload",), ("enable", "--now", UNIT)):
        try:
            r = _systemctl(*args)
        except (OSError, subprocess.SubprocessError) as e:
            raise RuntimeError(f"systemctl {' '.join(args)}: {e}") from e
        if r.returncode != 0:
            raise RuntimeError(f"systemctl --user {' '.join(args)} failed:\n"
                               f"{(r.stderr or r.stdout).strip()}")
