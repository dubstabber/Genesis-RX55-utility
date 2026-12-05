# Reverse-engineering notes (IDA database map)

IDBs live in `re/GamingKeyboard/*.i64` (not committed). Names below were
applied in the databases.

## hiddriver.dll (base 0x10000000)

| Address | Name | Notes |
|---|---|---|
| 0x100016D0 | `Open_DevMonitor(hwnd, eventMsg, attachMsg)` | starts hidden-window thread, enumerates devices |
| 0x10001840 | `Open_FeatureDevice` | → `EnumAndOpenHidDevices(1)` |
| 0x10001AE0 / 0x10001B10 | `SetFeature` / `GetFeature` | `HidD_SetFeature/GetFeature(g_hFeatureDevice, buf, len)` |
| 0x10001BB0 | `TryOpenHidDevice_MatchVidPidUsage` | VID 0x1EA7, PID 0x2001; feature: UsagePage 0x0B Usage 0; monitor: UsagePage 0x0A Usage 0 |
| 0x10002010 | `ReadMonitorInputReport_PostEvent` | report ID 3 → `PostMessage(wnd, msg, b1|b2<<8, b3|b4<<8)` for events 0x1000…0x7000, 0xA000…0xF000, 0xFD00 |
| 0x10001230 | `OnDeviceChange` | hot-plug (DBT_DEVICEARRIVAL / REMOVECOMPLETE) |

## Monitor.EXE (base 0x400000) — IDB created during this analysis

| Address | Name |
|---|---|
| 0x4035C0 | `LoadHidDriverDll` |
| 0x4044F0 / 0x404510 | `Hid_SetFeature` / `Hid_GetFeature` wrappers |
| 0x404B40 | `Dev_WaitStatus_R4` |
| 0x404530 / 0x404FA0 | `Dev_GetActiveProfile_R5` / `Dev_SetActiveProfile_R5` |
| 0x404650 / 0x405070 | `Dev_ReadKeymap_R6` / `Dev_WriteKeymap_R6` |
| 0x4046F0 / 0x405130 | `Dev_ReadKeyLockFlags_R7` / `Dev_WriteKeyLockFlags_R7` |
| 0x404990 / 0x404BE0 | `Dev_ReadKeyAssign_R8` / `Dev_WriteKeyAssign_R8` |
| 0x4042B0 / 0x404D60 | `Dev_ReadMacro_R9` / `Dev_WriteMacro_R9` |
| 0x4048A0 / 0x4051B0 | `Dev_ReadLighting_R10` / `Dev_WriteLighting_R10` |
| 0x404580 / 0x404FF0 | `Dev_ReadPollingRate_R11` / `Dev_WritePollingRate_R11` |
| 0x404850 | `Dev_ReadFwVersion_R12` |
| 0x4027B0 | `Dev_Cmd_R16` (always `10 03 00`) |
| 0x403530 / 0x404AE0 | `Dev_ReadAccessCode_R17` / `Dev_WriteAccessCode_R17` |
| 0x4025C0 | `Dev_ReadAll` |
| 0x405300 | `Dev_WriteAllDirty` |
| 0x4018F0 | `DeviceWorkerThread` (thread msg 0x671) |
| 0x401620 | `OnDeviceEvent` (event dispatcher) |
| 0x403B90 | `OnEvt_Profile_Light_WinLock` |
| 0x405C60 | `OnEvt_LaunchProgram` |
| 0x405520 / 0x4055D0 / 0x4058D0 | media-key handling |
| 0x403E00 | `OnEvt_MacroRecorded` |
| 0x403EB0 | game auto-switch (foreground process vs `GameFile`) |
| 0x405D10 / 0x405D60 | `Keymap_UiToMatrix` / `Keymap_MatrixToUi` |
| 0x406A50 / 0x4074A0 | `Gkp_Save` / `Gkp_Load` |
| 0x41C548 | `g_UiKeyOrder104` |
| 0x41C5B0 | `g_MatrixDefaultKeys144` |

Profile base inside Monitor's object: `this + 76 + 15404*profile`
(`this + 72` holds the active profile index).

## Option.exe (base 0x400000)

| Address | Name |
|---|---|
| 0x40A1A0 | `CommitPanelToWorkingKey` — the switch that reveals every assignment type |
| 0x4106F0 | `ApplyWorkingKeyToProfile` |
| 0x41E3E0 | `Profile_InitDefaults` |
| 0x41F700 / 0x41FAA0 | `Hid_to_VK` / `VK_to_Name` |
| 0x40C210 | `MacroRecord_KbHook` |
| 0x454308 / 0x454318 / 0x454328 | default slot type / p1 / p2 |
| 0x4652BC / 0x4652CC | media / browser code tables |
| 0x4652E0 / 0x4652EC | Base presets (p1 / p2) |
| 0x465300 / 0x465308 | Advance presets (p1 / p2) |
| 0x455228 | 128 × {VK, HID code, scancode} table |

Shared profile array: `0x46A230` = active profile, profiles from
`0x46A234`, working copy of the edited key record at `0x469EF0`.

## Hardware verification log (2026-12-04, fw 101)

* `tools/hwtest.py` on profile 5: polling, lock flags, key assignments,
  macro (incl. 9/25/50 s delays), key map, lighting (13-byte report),
  access code, `10 03 00` — 16/16 round trips pass, restore exact.
* `tools/capture.py` key tests: single keys, media B0/B1 → consumer
  E9/EA, macro timing, launch event press/release, ScrollLock remap,
  lock bits (Tab=0, CapsLock=1, LWin=2, RWin=3, Menu=4), type-4 functions
  (P = profile cycle, brightness, Win lock).
* All five profiles restored byte-for-byte from the initial backup.
* 2026-12-05 `tools/lighttest.py` (profile 5 active, user watching): colour
  codes 1–7 with flag=1 are stored but the LEDs stay red; on/off works;
  brightness 1 = off, 2 = dim, 4 = bright, 8 = same as 4; effect byte is
  derived from brightness and not writable.

## Open questions

* Meaning of `LtTimeout`; whether brightness 8 differs from 4 in some way
  (e.g. a slow breathing effect) — the firmware flags it with effect=1.
* Lock bit 5.
* Which physical key sits at matrix position 12 (device: `B1`, vendor
  table: `B0`), and the Fn-layer codes `A0`–`A9`, `CA`–`CE`, `D0`–`DD`.
* Purpose of report `10 03 00`; whether report 15 does anything.
