@echo off
chcp 936 >nul
setlocal EnableExtensions
title 一键切回 Windows / Sharky 菜单 (slot B)
echo ============================================
echo   一键切回 Windows / Sharky 菜单 (slot B)
echo ============================================
echo.

set "MODE="
fastboot devices 2>nul | findstr /r /c:"fastboot" >nul
if not errorlevel 1 set "MODE=fastboot"
if defined MODE goto have_mode

set "STATE="
for /f %%s in ('adb get-state 2^>nul') do set "STATE=%%s"
if /i "%STATE%"=="device" set "MODE=adb"
if defined MODE goto have_mode

echo [错误] 没检测到设备（adb 状态: %STATE%）
echo   1) 确认 USB 线已连接
echo   2) 安卓里开启 USB 调试，并在弹出的"允许 USB 调试"点允许
echo   3) 或者手动进 fastboot：关机后按住 音量减 + 电源
goto end

:have_mode
if /i "%MODE%"=="adb" (
  echo [1/3] Android 已连接，重启到 bootloader...
  adb reboot bootloader
) else (
  echo [1/3] 已经在 fastboot 模式。
)

echo [2/3] 等待 fastboot（最多 40 秒）...
set /a N=0
:waitfb
ping -n 2 127.0.0.1 >nul
fastboot devices 2>nul | findstr /r /c:"fastboot" >nul
if not errorlevel 1 goto fbready
set /a N+=1
if %N% geq 20 goto nofb
goto waitfb

:fbready
echo [3/3] fastboot --set-active=b
fastboot --set-active=b
fastboot reboot
echo.
echo [OK] 正在启动，稍后会出现 Sharky 菜单（默认 Windows）。
goto end

:nofb
echo.
echo [错误] 等待 40 秒仍未检测到 fastboot。
echo   请手动进 fastboot（关机后按住 音量减 + 电源），再双击本脚本重试。
goto end

:end
echo.
pause