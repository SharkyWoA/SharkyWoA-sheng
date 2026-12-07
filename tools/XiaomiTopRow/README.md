# Xiaomi Pad 6S Pro keyboard control

This Windows Forms utility provides top-row key mapping, tray controls, optional sign-in launch, and persistent backlight settings. Build in Windows PowerShell 5.1 with `.\Build-App.ps1`. The executable is written to `build\Xiaomi-TopRow.exe`.

**应用并保存** applies and saves the brightness for the current Windows user. **关闭背光** saves the off state. **打开背光** restores the last nonzero level. The app reapplies the saved setting on launch and when the magnetic keyboard reconnects.

Backlight control uses report `0x1F` on the WN8030 vendor HID collection `0xFF56/0x01`. The driver build applies `drivers/NanosicKeyboard-backlight.patch` to the pinned v1.4.0 keyboard sources before compiling both ARM64 drivers.
