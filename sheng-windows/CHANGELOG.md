# Changelog

本仓库跟踪上游 [SharkyWoA/SharkyWoA-sheng](https://github.com/SharkyWoA/SharkyWoA-sheng) 的发布，
并维护一份 16 GB 内存映射的 UEFI 合并镜像。

## 2026-12-07 · docs/11 增加「只更新驱动 / 同时更新 UEFI」分支判断

- 先比 `dist/*.img` 的 sha256：全 `SAME` → 只更新驱动；有 `CHANGED` → 看当前菜单方案
- 三种情况对应三条命令：
  - UEFI 未变 → `--flash-uefi no`（只临时引导 WinPE）
  - UEFI 变了 + kShimC → 先重建 kShimC（2b）再 `--flash-uefi no`
  - UEFI 变了 + Sharky A/B → 默认 `auto` 原地更新 UEFI 槽
- 附哈希对比脚本和"看开机菜单判断方案"的识别方法
## 2026-12-07 · 同步上游 v1.1.17

**上游变化**

- **Adreno740.sys v2.15.0.0**：开启 WDDM 2.7 `SupportSmoothRotation`，补齐四向 `RotationSupport`
  （`Identity` / `Rotate90` / `Rotate180` / `Rotate270` + `Offset0`），120 Hz MDP9 零拷贝直翻路径
  上做 DWM 预旋转，修复 Windows 设置里"显示方向"灰掉、以及物理旋转屏幕不跟随的问题
- **WCN7850 `0x1000007E` 蓝屏修复**：根因是 `EnableSecondaryStation=1` 创建 Secondary STA 后
  空闲 VDEV teardown 把 `[Port+0x40]` 清空，后续手动扫描触发空指针；`FixWcn7850PciePm.ps1`
  增加 `EnableSecondaryStation=0`
- **UEFI 未变**：`UEFI-sheng-12gb.img` 仍为 `12b5e47720ba26eb12298c617e34ea50e410db742291a18451a1d700d52c9c6e`

**本仓库**

- 16 GB 合并镜像无需重建，继续用 `c625ed2fdaf60faf91a8394538242f8cb8fd0127c2d5dfe96fded2a8043e39e9`
- `docs/08` 版本表补 v1.1.17 行；`docs/06` 注明 UEFI 未变
- 升级方式：`install.bat --update-drivers`（桌面 `SharkyWoA-sheng` 换成 v1.1.17 解压包）
- 实机验证（2026-12-07）：`install.bat --update-drivers --flash-uefi no` 刷入后，Adreno740 **2.15.0.0**、四向旋转正常、Wi-Fi 正常
## 2026-12-07 · kShimC 方案实机验证通过

- 刷入 `boot_a_android_windows.img`（`ecefb2b9…`）后：
  - 菜单：`Android` + `Windows` 两项 ✅
  - Android / Windows 均能正常启动 ✅
  - Windows 内存仍 **≈15 GB**（16 GB 机型动态识别生效）✅
- 结论：日常双系统可完全用 kShimC 菜单，**不再需要 fastboot 切槽**；
  Sharky UEFI 保留在 `boot_b` 作为回退入口
## 2026-12-07 · 收录 kShimC 多启动菜单改造

- 新增 [docs/12](docs/12-kshimc-menu.md)：把 kShimC 菜单改成 Android + Windows，
  UEFI 侧跳过 Sharky 菜单（`patches/0003-uefi-skip-sharky-menu.diff`）
- 记录 kShimC manifest 结构、`FreeExec + COPY` 到 `0xFFC00000` 的 UEFI 交接方式、
  WSL1 + codeload + 子模块锁定 SHA 的完整复现路径，以及 8 个踩坑点
- 产物：`boot_a_android_windows.img`（53.01 MiB，`ecefb2b9…`）
## 2026-12-07 · 确认上游 A/B 槽修复（v1.1.16）

- 上游 `UEFI-sheng` commit `10996c3c`：1:1 Qualcomm ABL / bootctrl A/B 切槽
  （交换 `PartitionTypeGUID` + 更新 UFS `bBootLunEn`），修 HyperOS fastboot 循环
- `c93908c5`：切槽时识别 Android boot header v0–v2（triple-boot slot_b）
- 实测（v1.1.16 16GB 镜像）：
  - Sharky 菜单选 HyperOS → 安卓正常启动（slot a，`boot_completed=1`）
  - 再 `fastboot --set-active=b` → 重启回到 Sharky 菜单 → Windows 正常
  - LUN4 GPT 未再损坏（此前旧版 UEFI 两次写坏）
- 结论：`docs/07` 里"不要用菜单 HyperOS"的警告对 v1.1.16 及以后**不再适用**；
  GPT 备份与恢复步骤保留作为保险
## 2026-12-07 · 实机验证通过

- 设备：sheng / 16 GB / 1 TB / HyperOS OS4.0.2.0.XPYCNXM
- 组合：UEFI `UEFI-sheng-16gb-v1.1.16.img`（`c625ed2f…`）+ 官方 `install.bat --update-drivers`
- 结果：
  - Windows 正常启动（Sharky 菜单 → 默认 Windows）
  - 内存显示 **≈15 GB**（16 GB 静态表生效）
  - 屏幕**自动旋转**生效（v1.1.16 的 QSH 加速度计）
  - 安卓保留在 slot A（`fastboot --set-active=a` 切换）
## 2026-12-07 · 同步上游 v1.1.16

**上游变化（v1.1.16）**

- **屏幕自动旋转**：`QcomAudio v2.3.3.0` 通过 ADSP FastRPC `sensorspd` 订阅 QSH `icm4x6xx` 加速度计，
  `QcomSensors v2.2.5.0` 输出 HUTRR39b HID 3D 加速度计给 Windows 的 `SensorsHidClassDriver` /
  `Simple Device Orientation Sensor`（同时保留光感、Hall、指纹中断）
- Adreno740 x86 包一致性：`vulkan_freedreno_x86.dll` / `adreno740_ogl_x86.dll` 与 `dist/umd_x86` 同步并重签 `Adreno740.cat`
- 累计包含 v1.1.11–v1.1.15：USB3 外置盘、全双工音频崩溃、Chromium GPU 光栅化、WCN7850 空闲/重连修复、Adreno 主line 对齐
- **UEFI 再次更新**：`UEFI-sheng-12gb.img` → `12b5e477…`

**本仓库**

- 16 GB 合并镜像基于 v1.1.16 重建：
  `sha256 c625ed2fdaf60faf91a8394538242f8cb8fd0127c2d5dfe96fded2a8043e39e9`（794624 字节）
- `docs/06`、`docs/08` 版本表补 v1.1.16 行
- 升级方式：官方 `install.bat --update-drivers`（Windows）或 `./installer/install.sh --update-drivers`
## 2026-12-06 · 事故记录：LUN4 GPT 被写坏导致双槽全挂

刷 v1.1.10 UEFI 到 `boot_a` 后，设备进入"任何 boot 都报 `Device Error`、两个槽都起不来"的状态。

- 症状：`fastboot boot` / `continue` 均 `Device Error`，`reboot` 5 秒回 fastboot，slot retry 递减
- 根因：**LUN4 的 GPT 损坏**（UEFI 跨 LUN 改 `*_a/_b` 属性时几何不匹配；LUN4 是 96 个分区项）
- 修复：`fastboot flash partition:4 <官方 ROM>/gpt_both4.bin` + `erase misc` + `reboot-bootloader` + `continue`
- 结论：**恢复后暂时留在 v1.0.2 的 16GB UEFI**，v1.1.10 的 UEFI 待上游确认后再上

详见 [docs/07](docs/07-troubleshooting.md)。
## 2026-12-06 · 同步上游 v1.1.10

**上游变化（v1.1.10）**

- 修复 **WCN7850 Wi-Fi 持续下载大文件时的 `0x14B` 蓝屏**：
  `RecoveryPolicy = 4`、补 `pci.sys` 真实 GUID 电源管理键、`DmaAddressWidth = 36`、保留 Wi-Fi 7
- **UEFI 再次更新**：`UEFI-sheng-12gb.img` → `d00a49aa…`（含 16 GB 内存空洞、boot header v0–v2 修复）
- 驱动：Adreno740（KMD + D3D11 UMD）、NovatekTouch、QcomAudio、QcomCamera、QcomSensors
- 工具：`WinShengGptFix.exe` 更新，新增 `WinShengUefiFlash.exe`
- 新增 `installer/install.bat`（官方 Windows 安装器）与 `sheng-debug-linux-v2.img`
- 单独附件 `FixWcn7850PciePm.ps1`：老用户免重下整包的 Wi-Fi 修复脚本

**本仓库**

- 16 GB 合并镜像基于 v1.1.10 重建：
  `sha256 6d647f9e67c51b061b7e38b848e3f8096bbf3d253c64411ff2afdd677e793ecf`
  （相对 v1.1.10 12gb 仍只差 1 字节、dtb 未变）
- 新增 [docs/08](docs/08-driver-update.md) 的 Wi-Fi `0x14B` 修复一节与官方 `install.bat` 说明
- [docs/07](docs/07-troubleshooting.md) 增加 `0x14B` 条目
- [docs/06](docs/06-16gb-uefi.md) 版本对照补 v1.1.10 行
## 2026-12-06 · 同步上游 v1.1.2

**上游变化（v1.1.2）**

- 修复：平板连接磁吸键盘并开机时，新插入的充电器无法充电
  → 驱动更新：`QcomAudio`、`NanosicKeyboard`（`*.sys/.inf/.cat`）
- 移除 `dist/UEFI-sheng-test.img`
- **UEFI 镜像未变**：`UEFI-sheng-12gb.img` 仍是 `7ddf35d3…`，与 v1.1.0 逐字节相同

**本仓库**

- 新增 [docs/08-driver-update.md](docs/08-driver-update.md)：在线 `pnputil` / 离线 DISM 两种只更新驱动的做法
- [docs/06-16gb-uefi.md](docs/06-16gb-uefi.md) 增加版本对照表
- 合并镜像结论：16 GB 版在 v1.1.0 / v1.1.2 上完全相同
  `sha256 4918fd7418bec71ee6c88930fcb30a3eafe6742c3d5fb78007977cac41e9266c`
- 已用 v1.1.2 的 12gb 镜像重新跑过 `patch_uefi_16gb.py`，产物与原 16GB 镜像哈希一致

## 2026-12-06 · 初始版本（基于 v1.1.0）

- Windows 11 ARM64 全流程（环境、分区、payload、刷写、引导链、救砖）
- 16 GB 静态内存映射的源码补丁与二进制补丁
- 实测设备：小米平板 6S Pro 12.4 / 16 GB / 1 TB / HyperOS OS4.0.2.0
