# Data formats

## 1. Profile structure (15 404 bytes, in-memory and shared memory)

| Offset | Size | `.gkp` key | Meaning |
|---|---|---|---|
| 0 | 250 | `ProFileName` | profile name |
| 250 | 502 | `GameFile` | executable that auto-activates this profile |
| 752 | 4 | `MediaOption` | player for the media keys (0 WMP, 1 iTunes, 2 Real, 3 Winamp) |
| 756 | 4 | `HDDKeyboard` | always 1, unused |
| 760 | 4 | `LtSwitch` | backlight on/off → report 10 byte 4 |
| 764 | 4 | `LtEffectType` | → report 10 byte 5 |
| 768 | 4 | `LtFlag` | → report 10 byte 7 (send colour) |
| 772 | 4 | `LtColor` | → report 10 byte 6 (+1) |
| 776 | 4 | `LtControl` | → report 10 byte 8 |
| 780 | 4 | `LtSaving` | default 50, never sent |
| 784 | 4 | `LtTimeout` | → report 10 byte 9 |
| 788 | 4 | `PollingRate` | 4 = 1000 Hz, 2 = 500 Hz, 1 = 125 Hz |
| 792 | 6×4 | `ModifyKey0..5` | key-lock bits (report 7), 1 = enabled |
| 816 | 104 | `standardkey` | key map, UI order (see §3) |
| 920 | 32×452 | `MacroKeyInfo0..31` | programmable-key records (only 0–14 used) |
| 15388 | 16 | `apmLightInfo` | always zero, unused |

Factory defaults (`Profile_InitDefaults`, Option.exe `0x41E3E0`):
LtColor 4, LtControl 4, PollingRate 4, MediaOption 0, HDDKeyboard 1,
LtSwitch 1, LtEffectType 0, LtFlag 0, LtSaving 50, LtTimeout 15, all
ModifyKey 1, standard key map, slot defaults from `protocol.md` §2.5.

### Programmable-key record (452 bytes)

| Offset | Size | Meaning |
|---|---|---|
| 0 | 1 | slot index |
| 1 | 1 | assignment type (protocol.md §2.5) |
| 2 | 1 | p1 |
| 3 | 1 | padding |
| 4 | 2 | p2 (16-bit for media codes) |
| 6 | 20 | macro name |
| 26 | 2 | number of macro events (≤ 40) |
| 28 | 4 | macro repeat count |
| 32 | 40×4 | events: `code`, `flag` (1 press, 2 release), `u16 delay_after_ms` |
| 192 | 260 | program path for type 11 (launch) |

Note the event delay is the delay *after* the event, whereas on the wire
it is encoded *before* the next event.

## 2. `.gkp` file

A Windows INI file, GBK encoded, CRLF line ends, one `[Setting]` section
containing the keys above. Integers are decimal. Binary members
(`standardkey`, `MacroKeyInfoN`, `apmLightInfo`) are written with
`WritePrivateProfileStruct`: upper-case hex of the data followed by one
checksum byte = sum of the data bytes mod 256.

Older files additionally contain `LeftWin`, `RightWin`, `Context`,
`CapsLock`, `Tab`, `FnStatus`, which V1.13 ignores.

`config.ini` uses the same struct encoding, e.g.
`[HidAccessCode] Code=B19C3E50000000000000000000000000DB`.

## 3. Key codes

The keyboard uses USB HID keyboard usages (page 7) plus:

* **Media / browser codes** (assignment type 6 and remap targets):

  | Code | Function | Code | Function |
  |---|---|---|---|
  | C4 | Media player | BD | Browser back |
  | BA | Play/Pause | BE | Browser forward |
  | B8 | Stop | BF | Browser stop |
  | BB | Previous | C7 | Browser refresh |
  | B9 | Next | C1 | Favorites |
  | B2 | Mute | B3 | Search |
  | B1 | Volume − | B4 | WWW home |
  | B0 | Volume + | B7 | E-mail |
  |    |          | C5 | My computer |
  |    |          | C6 | Calculator |

  Other codes present in the factory matrix (`A0`–`A9`, `CA`–`CE`,
  `D0`–`DD`) are probably Fn-layer functions — unverified.
* **Mouse codes**: `F1` left, `F2` right, `F3` middle, `F4` back,
  `F5` forward, `F6` left double click, `F7` fire key.

### UI key order (the 104 entries of `standardkey`)

```
Esc F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12 PrtSc ScrLk Pause
` 1 2 3 4 5 6 7 8 9 0 - = Backspace
Tab Q W E R T Y U I O P [ ] Enter
CapsLock A S D F G H J K L ; ' #(0x32)
LShift Z X C V B N M , . / RShift
LCtrl LWin LAlt Space RAlt RWin Menu RCtrl
Insert Delete Left Home End Up Down PageUp PageDown Right
NumLock KP7 KP4 KP1 KP0 KP/ KP8 KP5 KP2 KP* KP9 KP6 KP3 KP. KP- KP+ KPEnter
```

The board is ISO-shaped (tall Enter); the key left of Enter sends HID
`0x32` (Non-US `#`), there is no `0x64` key.

**Esc, F1–F12 and Left Win cannot be remapped**: their default codes do not
occur in the factory matrix (`g_MatrixDefaultKeys144`), so the vendor's
`Keymap_UiToMatrix` skips them. 90 keys are effectively remappable.

### Vendor preset actions (type 9)

| Panel | Name | Mods | Key |
|---|---|---|---|
| Base | Cut / Copy / Paste / Select all / Find / New / Print / Save / Undo | Ctrl | X C V A F N P S Z |
| Advance | Switch window | Alt | Tab |
| Advance | Close window | Alt | F4 |
| Advance | Lock PC | Win | L |
| Advance | Run | Win | R |
| Advance | Show desktop | Win | D |
| Advance | Assign a launch | → type 11 | |
