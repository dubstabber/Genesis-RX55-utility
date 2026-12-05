# Genesis RX55 — USB/HID configuration protocol

Status: derived from static analysis of `hiddriver.dll`, `Monitor.EXE` and
`Option.exe` (vendor software "Gaming Keyboard", V1.13, OEM "SENBIZ", 2012/2013)
and **verified on a real RX55 (firmware version 101)** with
`tools/hwtest.py` (write/read-back of every block) and `tools/capture.py`
(functional key tests). Items marked **(unverified)** are still open.

## 1. Device identification

| Field | Value |
|---|---|
| USB VID:PID | `1EA7:2001` (`lsusb`: "SHARKOON Technologies GmbH Gaming Keyboard") |
| HID name | `WFDZ Gaming Keyboard` |
| Interface 0 | Keyboard, no report IDs, 12-byte report: modifiers, reserved, 10 key slots (10KRO) |
| Interface 1 | Composite: mouse, consumer, system control, **event** and **config** collections |

The vendor DLL enumerates HID interfaces and opens two top-level collections of
interface 1 (on Windows every top-level collection is a separate device):

| Purpose | UsagePage | Usage | Used for |
|---|---|---|---|
| "DevMonitor" | `0x000A` | `0x0000` | Input report `0x03` (device → host events) |
| "FeatureDevice" | `0x000B` | `0x0000` | Feature reports `0x04`–`0x11` (configuration) |

On Linux both collections live in the same `hidraw` node (the one for
interface 1, e.g. `/dev/hidraw3`). Feature reports are accessed with
`HIDIOCSFEATURE`/`HIDIOCGFEATURE`; event reports arrive via `read()` mixed with
the mouse (ID 1), consumer (ID 2) and system-control (ID 0x12) input reports.

### Interface 1 report descriptor (decoded)

```
Mouse            ID 0x01  5 buttons, X/Y 16-bit rel, wheel, AC pan
Consumer         ID 0x02  1 x 16-bit usage (0..0x23C)
System control   ID 0x12  3 bits (power/sleep/wake)
UP 0x0A (event)  ID 0x03  Input,   4 bytes
UP 0x0B (config) ID 0x04  Feature, 2 bytes
                 ID 0x05  Feature, 2 bytes
                 ID 0x06  Feature, 151 bytes
                 ID 0x07  Feature, 3 bytes
                 ID 0x08  Feature, 47 bytes
                 ID 0x09  Feature, 129 bytes
                 ID 0x0A  Feature, 12 bytes
                 ID 0x0B  Feature, 7 bytes
                 ID 0x0C  Feature, 7 bytes
                 ID 0x0F  Feature, 7 bytes   (never used by the vendor software)
                 ID 0x10  Feature, 2 bytes
                 ID 0x11  Feature, 17 bytes
```

Sizes below always **include** the report-ID byte (so report 6 = 152 bytes).

## 2. General conventions

* The keyboard stores **5 profiles** (0–4). Almost every command carries the
  profile index.
* **Reading** a block: send a *select* command (feature report 4), wait
  ~200 ms, then `GET_FEATURE` the data report.
* **Writing** a block: `SET_FEATURE` the data report, whose byte 1 is the
  total report length (incl. ID) and byte 2 the profile, then poll the status
  (report 4) until it is no longer "busy".
* Multi-byte values are little-endian.
* Data read back with `GET_FEATURE` has the same layout as the write
  (`<id> <len> <profile> data…`), so a block can be read, modified and
  written back verbatim. Verified for reports 6, 7, 8, 9, 10, 11.

### 2.1 Report 0x04 — select / status

*Select (SET, 3 bytes):* `04 <profile> <selector>`

| Selector | Block made readable | Read with report |
|---|---|---|
| `0x00`–`0x0E` | macro of key slot N | `0x09` |
| `0x40` | key matrix (remap table) | `0x06` |
| `0x50` | key-lock flags | `0x07` |
| `0x60` | programmable-key assignments | `0x08` |
| `0x70` | lighting | `0x0A` |
| `0x80` | polling rate | `0x0B` |

*Status (GET, 3 bytes):* `04 <status> ..` — `1` = OK/done, `3` = busy,
anything else = failure.

Vendor wait algorithm (`Dev_WaitStatus_R4`): sleep `initial` ms
(100/200/300 depending on the command), read status; while it is `3`, sleep
1000, 1500, 2000, 2000… ms and retry, at most 10 polls. Success iff the final
status is `1`.

### 2.2 Report 0x05 — active profile

* GET (3 bytes): byte 2 = active profile 0–4.
* SET (3 bytes): `05 03 <profile>` then wait status (100 ms).

### 2.3 Report 0x06 — key matrix / remapping (152 bytes)

* Read: select `0x40`, GET report 6. Bytes 8..151 = 144-byte matrix table.
* Write: `06 98 <profile> 00 00 00 00 00 <matrix[144]>`, wait status (200 ms).

Each matrix entry is the key code produced by one physical matrix position.
The factory table (`g_MatrixDefaultKeys144`, Monitor.EXE `0x41C5B0`) is:

```
90 62 E7 26 CA CC B4 91 98 5D E5 B1 B0 A9 92 24 47 A3 A4 59 A7 E6 D8 1F
57 B2 58 00 55 23 4A 4D 61 DC 32 63 A8 56 4B 22 12 D6 07 34 37 65 D7 94
60 DA E1 CB 54 21 49 C5 18 1C 04 0B 10 11 50 5C 31 2A 89 5A 28 DB CD 20
1A 39 0E 64 1B 8A D0 46 13 2F 33 A6 5B 38 2D 27 B7 5E BB BA B9 C4 25 B8
0C 30 16 D5 36 87 2E 52 15 17 09 0A 19 05 4E 4F 08 D2 0F D3 06 88 D1 D9
14 2B 0D DD 1D 8B 35 D4 5F 85 E2 2C 53 51 4C CE 48 A0 A5 A1 E0 A2 E4 1E
```

Remapping a key: locate the position whose *factory* code equals the key's
default HID usage and store the new code there. The vendor UI only exposes
the 104 keys of a standard US layout (order in `docs/data-formats.md`); the
remaining positions (Fn layer, media keys…) are written back unchanged.

**Important:** the vendor software always starts from the factory table and
only overlays the 104 UI keys, i.e. it never preserves positions from the
device. A real keyboard (fw 101) reports `B1` (Volume −) at position 12 in
all five profiles where the vendor table has `B0` (Volume +), so the vendor
behaviour would silently change that key. Our implementation therefore does
read-modify-write and preserves every position outside the 104 UI keys.

Esc, F1–F12 and Left Win are not in the factory table (positions holding
`D0`–`DD` are the likely candidates), so they cannot be remapped this way.

Verified: remapping ScrollLock → F20 makes ScrollLock send HID `0x6F`.

### 2.4 Report 0x07 — key-lock flags (4 bytes)

* Read: select `0x50`, GET report 7, byte 3 = flags.
* Write: `07 04 <profile> <flags>`, wait status (100 ms).

Bit *i* = `ModifyKey<i>` in the profile; **1 = key enabled, 0 = disabled**
(default `0x3F`). A disabled key sends no report at all. Verified on
hardware:

| Bit | Key |
|---|---|
| 0 | Tab |
| 1 | Caps Lock |
| 2 | Left Win |
| 3 | Right Win |
| 4 | Menu (Application) |
| 5 | unknown (none of the above; perhaps Fn) **(unverified)** |

The Win-lock key on the keyboard toggles bits 2+3 of the **active profile in
the firmware itself** (observed `0x11` → `0x1D`) and lights the "Win" LED
while the keys are locked.

### 2.5 Report 0x08 — programmable key assignments (48 bytes)

* Read: select `0x60`, GET report 8.
* Write: `08 30 <profile>` + 15 × `<type> <a> <b>`, wait status (200 ms).

Slot order (from the vendor skin, `skin_Config.ini`):

| Slot | Skin name | Physical key | Factory default |
|---|---|---|---|
| 0 | T1 | M6 | type 2, Ctrl+6 |
| 1 | T2 | M7 | type 2, Ctrl+7 |
| 2 | T3 | P (right column) | type 4, 1 = cycle profile |
| 3 | T4 | right column, below P | type 4, 7 = backlight brightness |
| 4 | T5 | right column, bottom | type 4, 8 = Windows-key lock |
| 5–9 | G1–G5 | M1–M5 | type 2, Ctrl+1 … Ctrl+5 |
| 10–13 | G6–G9 | not present on RX55 | type 10, keys A/B/C/D |
| 14 | G10 | not present on RX55 | type 11, 0x0E |

Only slots 0,1 and 5–9 are configurable in the vendor UI.

Assignment types (`<a>`, `<b>` = the two parameter bytes on the wire):

| Type | Meaning | Wire `<a>` `<b>` | Vendor UI |
|---|---|---|---|
| 2 | Shortcut | modifier mask, HID usage | "Shortcut" dialog |
| 3 | Macro (contents in report 9) | `00 00` | "Macro" |
| 4 | Built-in firmware function | function id, `00` | not editable |
| 5 | Fire key (auto-repeat left click) | `00 00` | Mouse → "Fire Key" |
| 6 | Media / browser key | 16-bit media code (LE) | "Media Control", "Browser" |
| 7 | Mouse button | 1=Left 2=Right 3=Middle 4=Back 5=Forward, `00` | Mouse |
| 8 | Left double click | `00 00` | Mouse → "Left Double Click" |
| 9 | Key combination | modifier mask, HID usage | "Base", "Advance" |
| 10 | Single key | `00`, HID usage | "Single Key" |
| 11 | Launch program (handled by host) | slot+1, `00` | Advance → "Assign a launch" |

Modifier mask: bit0 Ctrl, bit1 Shift, bit2 Alt, bit3 Win (HID left-modifier
bit order).

Types 2 and 9 carry identical data; the vendor UI uses 2 for user-recorded
shortcuts and 9 for its preset lists. Media codes, Base/Advance presets: see
`docs/data-formats.md`.

Type 4 functions (verified by pressing the keys): 1 = cycle active profile
(event `0x1000`), 7 = step backlight brightness (event `0x3000`),
8 = toggle Windows-key lock (event `0x5000`). The vendor labels all three
"Mode Switch" and does not let the user change them.

Verified functionally: type 10 (single key F13–F15), type 6 with `B0`/`B1`
(→ consumer usages `0xE9` Volume Up / `0xEA` Volume Down), type 3 (macro),
type 11 (launch: event `0x4000`).

### 2.6 Report 0x09 — macro (130 bytes)

* Read: select `<slot>` (0–14), wait status (300 ms), GET report 9.
* Write (only for slots whose type is 3):

```
off  size  field
0    1     09
1    1     0x82 (130, length)
2    1     profile
3    1     slot (0-14)
4    1     repeat count (1 = play once; vendor never sends 0)
5    24    name, ASCII, NUL padded (the device returns it, the
           vendor UI shows "Pro<p>-M<s>" if empty)
29   1     number of 2-byte action records that follow (≤ 50)
30   100   action records <code> <data>
```
then wait status (200 ms).

Action records:

* **Key event** — `code` = key code (HID usage, or `F1`–`F5` mouse
  buttons), `data` bit 7 = 1 for *release*, 0 for *press*; bits 0–6 = delay
  *before* this event in 50 ms units (0–127). The first event's delay is
  ignored (always 0).
* **Delay extension** — `code` ∈ {1, 2, 3}: adds `data × 1`, `data × 2` or
  `data × 4` units to the delay of the **next** key event. At most 10
  extension records per macro. (Codes 1–3 are HID "error" usages, so they
  never collide with real keys.)

Encoder used by the vendor (n = delay in 50 ms units, before event *i*>0):

| n | records emitted |
|---|---|
| 0–127 | `key, n` |
| 128–381 | `01, n-127` then `key, 127` |
| 382–636 | `02, (n-127)/2` then `key, n - 2*((n-127)/2)` |
| ≥ 637 | `03, (n-127)/4` then `key, n - 4*((n-127)/4)` |

The vendor encoder has two bugs we do not copy: rounding uses the *next*
event's delay, and the remainder in the 2×/4× cases can reach 128–130, which
overflows into the release bit. Our encoder picks the extension so that the
remainder is ≤ 127. Maximum delay ≈ 4×255+127 = 1147 units ≈ 57 s.
Maximum 40 key events per macro.

Verified: macros with 9 s, 25 s and 50 s delays (extension records 1, 2
and 3) read back identically; playback timing matches (50 ms / 500 ms gaps
measured at 51 ms / 506 ms).

### 2.7 Report 0x0A — lighting (13 bytes, vendor sends 12)

* Read: select `0x70`, GET report 10.
* Write: `0A 0C <profile> 01 <switch> <effect> <color> <colorflag> <control> <timeout> 01 01 7F`,
  wait status (100 ms). The vendor fills byte 12 with `7F` but passes a
  12-byte length; the device returns all 13 bytes on read
  (`0a 0d <p> 01 01 00 00 00 04 0f 01 01 7f`), and accepts 13-byte writes.

| Byte | Profile field | Notes |
|---|---|---|
| 4 | `LtSwitch` | backlight on (1) / off (0) — verified |
| 5 | `LtEffectType` | **read-only**: the firmware reports 1 (animated) when byte 8 = 8, else 0; written values are ignored (verified) |
| 6 | `LtColor`+1 | colour code 1–7, used only when byte 7 = 1. The firmware stores it, but the RX55's LEDs are **red only** – no visible change for any code (verified) |
| 7 | `LtFlag` | 1 = byte 6 valid; vendor software always sends 0 |
| 8 | `LtControl` | **backlight mode**: 1 = LEDs off, 2 = dim, 4 = bright, 8 = blinking (fades/switches between fully bright and fully off); stepped by the brightness key (event `0x3000`); default 4 (verified) |
| 9 | `LtTimeout` | default 15 **(unverified meaning)** |

Why colour never changed with the vendor software: the backlight dialog in
Option.exe writes `LtColor` (as a bitmask: 1 red, 2 green, 4 blue; only the
red and blue buttons are visible in the RX55 skin) but nothing in Option.exe
ever sets `LtFlag` (profile offset `0x300` is written only by the defaults
and the `.gkp` loader), and Monitor sends the colour only when `LtFlag` is
set. Monitor also interprets the value as an index (`LtColor = event
param - 1`), contradicting the dialog's bitmask. The colour feature is
shared OEM code for other models; on the RX55 it is moot because the LEDs
are single-colour. Tested with `tools/lighttest.py`.

### 2.8 Report 0x0B — polling rate (8 bytes)

* Read: select `0x80`, GET report 11, byte 3.
* Write: `0B 08 <profile> <interval>`, wait status (100 ms).

`interval` = USB polling interval in ms: `1` = 1000 Hz, `2` = 500 Hz,
`8` = 125 Hz. (Profile file stores 4 / 2 / 1 respectively.)

### 2.9 Report 0x0C — firmware version (8 bytes)

GET only; byte 2 = version (the tested keyboard reports 101).

### 2.10 Report 0x10 — session command (3 bytes)

`10 03 00`, then wait status (100 ms). Sent by Monitor after a full read of the
device and when it exits. The device acknowledges it with status 1; no
visible effect. Purpose unknown **(unverified)**.

### 2.11 Report 0x11 — access code (18 bytes)

* GET: bytes 2–17 = 16-byte opaque value.
* SET: `11 12 <16 bytes>`, wait status (100 ms).

Scratch value stored on the keyboard. Monitor writes a new code (32-bit tick
count, rest zero) after every configuration change and keeps a copy in
`config.ini` `[HidAccessCode]` — a cheap "has the device been reconfigured
elsewhere" check. Not needed for operation.

## 3. Device → host events (input report 0x03, 5 bytes)

`03 00 <event> <param_lo> <param_hi>` — the DLL forms
`event_word = b1 | b2<<8` (so b1 is always 0) and `param = b3 | b4<<8`.

| Event | Param | Meaning / vendor reaction |
|---|---|---|
| `0x1000` | 1–5 | Active profile changed on the keyboard → profile = param-1, OSD (verified) |
| `0x2000` | 1–7 | Backlight colour changed → `LtColor` = param-1 |
| `0x3000` | 1,2,4,8 | Backlight brightness changed → `LtControl` = param (verified) |
| `0x4000` | 0 | Open the configuration UI |
| `0x4000` | 1–15 | Launch-program key (type 11): sent on press with `param_hi` = 0 and again on release with `param_hi` = 1 (verified); the host runs the program for slot `param_lo`-1 on press |
| `0x5000` | 0 / 1 | Windows keys locked / unlocked (ModifyKey 2 and 3) → OSD (verified: 1 = unlocked, Win LED off) |
| `0x6000` | lo = 0x20–0x24, hi = 0 press | Player keys handled in software: 0x20 launch player, 0x21 next, 0x22 previous, 0x23 play/pause, 0x24 stop |
| `0x7000` | slot+1 (1–15) | On-the-fly macro recorded into slot → host re-reads report 8 and the macro, then rewrites the macro (normalising it) |

The DLL also forwards `0xA000`–`0xF000` and `0xFD00`, which Monitor ignores.

On a profile switch the keyboard first sends "all released" reports on every
collection (empty keyboard report, zero mouse report and a 3-byte
`03 00 00`), then the `0x1000` event.

## 4. Vendor command sequences

**Read everything** (`Dev_ReadAll`, Monitor.EXE `0x4025C0`), 200 ms between
steps:
1. GET 5 (active profile)
2. for p in 0..4: polling rate (select 0x80 / GET 11)
3. for p: key matrix (0x40 / 6)
4. for p: lock flags (0x50 / 7)
5. for p: key assignments (0x60 / 8)
6. for p, for every slot of type 3: macro (slot / 9), up to 3 tries 500 ms apart
7. for p: lighting (0x70 / 10)
8. GET 12 (firmware version)
9. SET 17 (new access code), then SET `10 03 00`

**Write changed sections** (`Dev_WriteAllDirty`, `0x405300`): SET 5 (if the
active profile changed), then for each dirty profile: 11, 6, 7, 8, each
macro of type 3, 10; finally SET 17 (new access code).
