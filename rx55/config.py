"""Host-side settings that the keyboard does not store (as in the vendor
software): launch-program commands, media player, profile names, game files."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "rx55" / "config.json"


@dataclass
class HostProfile:
    name: str = ""
    launch: dict[str, str] = field(default_factory=dict)   # slot -> shell command
    game_file: str = ""


@dataclass
class HostConfig:
    profiles: list[HostProfile] = field(default_factory=lambda: [HostProfile() for _ in range(5)])
    media_player_command: str = ""      # run on the "launch player" key
    notify: bool = True                 # desktop notifications for keyboard events

    @classmethod
    def load(cls, path: Path | None = None) -> "HostConfig":
        path = path or config_path()
        try:
            data = json.loads(path.read_text())
        except FileNotFoundError:
            return cls()
        cfg = cls()
        for i, p in enumerate(data.get("profiles", [])[:5]):
            cfg.profiles[i] = HostProfile(p.get("name", ""),
                                          {str(k): v for k, v in p.get("launch", {}).items()},
                                          p.get("game_file", ""))
        cfg.media_player_command = data.get("media_player_command", "")
        cfg.notify = bool(data.get("notify", True))
        return cfg

    def save(self, path: Path | None = None) -> None:
        path = path or config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2))
        tmp.replace(path)
