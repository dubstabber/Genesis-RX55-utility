from rx55 import daemon
from rx55 import protocol as P
from rx55.config import HostConfig


def test_launch_and_media_act_on_press_only(monkeypatch):
    spawned = []
    monkeypatch.setattr(daemon, "_spawn", spawned.append)
    monkeypatch.setattr(daemon.shutil, "which", lambda name: f"/usr/bin/{name}")
    cfg = HostConfig(notify=False)
    cfg.profiles[2].launch["1"] = "firefox"
    h = daemon.EventHandler(kb=None, cfg=cfg)
    h.handle(P.Event(P.EV_PROFILE, 3))                 # profile 3 becomes active
    h.handle(P.Event(P.EV_LAUNCH, 0x0002))             # slot 1 pressed
    h.handle(P.Event(P.EV_LAUNCH, 0x0102))             # ... released
    h.handle(P.Event(P.EV_MEDIA, 0x0023))              # play/pause pressed
    h.handle(P.Event(P.EV_MEDIA, 0x0123))              # ... released
    assert spawned == ["firefox", ["playerctl", "play-pause"]]
