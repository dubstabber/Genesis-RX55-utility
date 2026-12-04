# rx55 — open-source configuration for the Genesis RX55 keyboard

A Linux replacement for the vendor's Windows "Gaming Keyboard" software
(V1.13) for the **Natec Genesis RX55** (USB `1ea7:2001`, "WFDZ Gaming
Keyboard"). The protocol was reverse engineered from the vendor binaries;
see [`docs/`](docs/).

Status: the protocol implementation is complete per static analysis and
covered by unit tests; it is being validated on hardware (see
`docs/re-notes.md` → open questions).

## Features

* read/write all 5 on-board profiles; switch the active profile
* polling rate (125 / 500 / 1000 Hz)
* remap 90 of the 104 standard keys (Esc, F1–F12, Left Win are fixed in firmware)
* programmable keys M1–M7: shortcuts, single keys, media/browser keys,
  mouse buttons, double click, fire key, presets, macros, launch program
* macros: up to 40 events, delays up to ~57 s, repeat count
* disable Tab / Caps Lock / Menu / Win keys per profile; backlight brightness
* import/export vendor `.gkp` profiles; JSON backup/restore
* event daemon replacing `Monitor.EXE`: launch-program keys, player keys
  (via `playerctl`), notifications on profile / Win-lock changes

## Setup

```sh
sudo cp udev/70-genesis-rx55.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger
pip install --user .          # or run in place: python3 -m rx55 ...
```

## Usage

```sh
rx55 info                                # firmware version, active profile
rx55 dump --all                          # show everything stored on the keyboard
rx55 profile 2                           # activate profile 2
rx55 polling 500 -p 2
rx55 remap CapsLock LeftCtrl             # in the active profile
rx55 assign M1 shortcut ctrl+shift+t
rx55 assign M2 media PlayPause
rx55 assign M3 mouse back
rx55 assign M4 launch "firefox"          # run by 'rx55 daemon'
rx55 macro M5 '+LeftShift h -LeftShift e l l o' --repeat 1
rx55 lock -- -win -capslock             # disable Win and Caps Lock keys
rx55 export my.gkp / rx55 import my.gkp
rx55 backup all.json / rx55 restore all.json
rx55 events                              # watch keyboard events
rx55 daemon                              # host-side features (autostart it)
```

## Layout

* `rx55/` — Python package (stdlib only; GUI will use PySide6)
  * `protocol.py` – report encoding/decoding
  * `device.py` – command sequences, firmware emulator for tests
  * `hidraw.py` – Linux transport
  * `gkp.py` – vendor profile files
* `docs/` — protocol and file-format documentation, RE notes
* `tests/` — `python3 -m pytest`
* `re/` — vendor binaries and IDA databases (not committed)

Not affiliated with Natec/Genesis. Licensed GPL-3.0-or-later.
