# Xiaomi Pad 6S Pro keyboard control

This Windows Forms utility provides top-row key mapping, tray controls, an optional sign-in launch, and keyboard backlight controls for the Xiaomi Pad 6S Pro (`sheng`).

Build from this directory using Windows PowerShell 5.1. The executable is written to `build\Xiaomi-TopRow.exe`.

```powershell
.\Build-App.ps1
```

The mapping options and keyboard backlight level are saved per Windows user. Select **应用并保存** to apply and save a brightness level. **关闭背光** saves the off state and **打开背光** restores the last saved nonzero level. The utility reapplies the saved state when launched, including when **登录 Windows 时在托盘启动映射** is enabled.

Backlight control requires the separate WN8030 vendor HID feature collection described in [the keyboard-backlight driver PR](https://github.com/SharkyWoA/SharkyWoA-sheng/pull/11). The utility saves a change after the driver accepts it and returns the requested value.
