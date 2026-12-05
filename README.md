# rx55 — open-source configuration for the Genesis RX55 keyboard

A Linux replacement for the vendor's Windows "Gaming Keyboard" software
(V1.13) for the **Natec Genesis RX55** (USB `1ea7:2001`, "WFDZ Gaming
Keyboard"). The protocol was reverse engineered from the vendor binaries;
see [`docs/`](docs/).
![rx55-gui main window](docs/images/rx55-gui.png)

Status: every configuration block has been verified on a real RX55
(firmware 101) by write/read-back tests and functional key tests; see
`docs/re-notes.md` for the verification log and the few open questions.

## Features

* GUI (`rx55-gui`): clickable RX55 layout, per-key editors, macro recorder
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
pip install --user '.[gui]'   # or run in place: python3 -m rx55 ... / python3 -m rx55.gui.app

# optional: daemon for launch/player keys and notifications, desktop entry
cp packaging/rx55-daemon.service ~/.config/systemd/user/
systemctl --user enable --now rx55-daemon
cp packaging/rx55.desktop ~/.local/share/applications/
```

## Usage

`rx55-gui` opens the editor: pick a profile tab, click a key, change it,
then **Apply** (only changed sections are written). Use `-v` (or `-vv` for
raw HID traffic) to log what it does.

**Launch-program keys** only tell the computer "key pressed"; the command
itself runs on the PC (as with the vendor's Monitor.exe). While the GUI is
open it runs them itself; to have them work at any time, click *Run launch
keys in the background* on the key's page, which installs and starts the
`rx55-daemon` systemd user service (or run `rx55 daemon` yourself).

The same is available from the command line:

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

* `rx55/` — Python package (core is stdlib only)
  * `protocol.py` – report encoding/decoding
  * `device.py` – command sequences, firmware emulator for tests
  * `hidraw.py` – Linux transport
  * `gkp.py` – vendor profile files
  * `cli.py`, `daemon.py` – command line and event daemon
  * `gui/` – PySide6 application
* `tools/` — `hwtest.py` (hardware round-trip test, writes one profile and
  restores it), `capture.py` (dump input reports of both interfaces)
* `udev/`, `packaging/` — udev rule, systemd user unit, desktop entry
* `docs/` — protocol and file-format documentation, RE notes
* `tests/` — `python3 -m pytest`
* `re/` — vendor binaries and IDA databases (not committed)

Not affiliated with Natec/Genesis. Licensed under the GNU General Public License
v3.0 or (at your option) any later version — see [LICENSE](LICENSE).
