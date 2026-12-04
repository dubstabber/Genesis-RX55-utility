# The vendor Windows software

"Gaming Keyboard" V1.13 for the Genesis RX55. OEM strings identify the
developer as **SENBIZ** (`SENBIZ-M2 GamingKeyboardMonitor`,
`SENBIZ-S16_Gaming_Keyboard_configure`); the HID product string is
`WFDZ Gaming Keyboard`. All binaries are 32-bit MFC applications built
2012–2013.

## Components

| File | Role |
|---|---|
| `Monitor.EXE` | Tray application, always running. Owns the device: loads `hiddriver.dll`, reads the configuration on attach, writes changes, reacts to keyboard events (OSD, launch keys, media keys, macro recording), auto-switches profiles by foreground game. Window class/title `SENBIZ-M2 GamingKeyboardMonitor`. |
| `Option.exe` | The skinned configuration UI ("Gaming Keyboard Option"). Never talks to the device itself. |
| `hiddriver.dll` | Thin HID layer: device enumeration, feature reports, input-report thread, hot-plug notifications. Exports `Open_DevMonitor`, `Close_DevMonitor`, `Open_FeatureDevice`, `Close_FeatureDevice`, `SetFeature`, `GetFeature`, `Hid_Read`, `Hid_Write`. |
| `OSD.exe` | On-screen display (profile number, Win-lock, macro name, CPU/RAM). Window `SENBIZ_Gaming_Keyboard_OSD`; text is passed via `config.ini` `[OSDData]`. |
| `lan.dll` | Resource-only DLL with the English UI strings. |
| `config/Default0..4.gkp` | Factory profiles (identical except the name). |
| `config.ini` | Global state: current profile, OSD switches, firmware version, HID access code. |
| `skins/*.ini, *.jpg, *.bmp` | UI skin: button positions per dialog. `skin_Config.ini` maps UI button ids to keys (ids 1–15 = programmable keys T1–T5/G1–G10, 40–143 = the 104 standard keys). |
| `Applets\*.exe` (referenced, not shipped here) | `CpuRam.exe`, `EmailPOP3.exe`, `OSDSkype.exe` helpers. |

## Data flow

```
Option.exe --(shared memory "SENBIZ-M2_Gaming_Keyboard_Share_Data")--> Monitor.EXE
           --(PostThreadMessage 0x671, wParam: 1 write dirty, 2 read all,
                                          3 set active profile, 4 macro recorded)
Monitor.EXE --hiddriver.dll--> HidD_SetFeature / HidD_GetFeature  (collection UP 0x0B)
keyboard --input report 3--> hiddriver thread --PostMessage--> Monitor.EXE
```

The shared memory holds the active profile index followed by five
15 404-byte profile structures (see `data-formats.md`) plus per-section
"dirty" flags that Option.exe computes by diffing the edited copy against the
original (`sub_40F6C0`). Monitor then writes only the changed sections.

## Host-side features (not stored in the keyboard)

* **Launch program** keys: the keyboard only reports "slot N pressed"
  (event `0x4000`); Monitor runs the path stored in the profile record.
* **Media player keys** (event `0x6000`): Monitor drives the selected player
  (`MediaOption`: 0 Windows Media Player, 1 iTunes, 2 RealPlayer, 3 Winamp)
  with window messages / WM_APPCOMMAND.
* **Game profiles**: every 2 s Monitor compares the foreground process'
  executable name with each profile's `GameFile` and activates the match.
* **OSD**: profile change, Win-lock state, macro name, optional CPU/RAM,
  e-mail and Skype notifications.
* **Software macro player** (`SoftMacro_Play`, `0x402800`): legacy code that
  replays macros with `keybd_event`/`mouse_event` (mouse codes `F0`–`F4`
  there); not reachable from the RX55 code paths we traced.

## Startup / hot-plug

On device arrival Monitor waits 8 s, opens the feature collection, reads the
access code (report 17) into `config.ini`, performs the full read
(`Dev_ReadAll`), sends report `10 03 00`, writes the profiles to
`config\*.gkp` and notifies Option.exe (`0x4E6`). On exit it sends
`10 03 00` again.
