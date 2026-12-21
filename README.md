# SharkyWoA-sheng

[English](README.en.md) | 中文

> [!CAUTION]
> **分发声明：请勿将本项目及其发布文件发布或转载至酷安，严禁使用任何中国的网盘进行分发。**

小米平板 6S Pro 12.4（`sheng`，高通 SM8550）的 Windows 11 ARM64 UEFI、ACPI、签名驱动、GPU/视频用户态驱动与安装工具。

## 快速开始

- **平板内更新**：解压 Release 压缩包，以管理员身份运行 `Update-OnTablet.bat`。
- **全新安装 / 恢复安卓单系统**（双系统、单系统、恢复安卓）：
  - macOS / Linux：`./installer/install.sh`
  - Windows：`installer\install.bat`

## 克隆仓库

```bash
git clone --recurse-submodules https://github.com/ZnCl2-Juenfy/SharkyWoA-sheng.git
```

## 组件仓库

- **UEFI 与基础工具**：[UEFI-sheng](https://github.com/ZnCl2-Juenfy/UEFI-sheng)、[SM8550Kit](https://github.com/SharkyWoA/SM8550Kit)
- **GPU 与显示**：[Adreno740-KMD](https://github.com/SharkyWoA/Adreno740-KMD)、[Adreno740-UMD-Mesa](https://github.com/SharkyWoA/Adreno740-UMD-Mesa)、[Adreno740-D3D11-DXVK](https://github.com/SharkyWoA/Adreno740-D3D11-DXVK)、[Adreno740-D3D12-VKD3D](https://github.com/SharkyWoA/Adreno740-D3D12-VKD3D)、[Adreno740-OpenCL](https://github.com/ZnCl2-Juenfy/Adreno740-OpenCL)
- **驱动**：[QcomAudio](https://github.com/SharkyWoA/QcomAudio)、[QcomIris](https://github.com/SharkyWoA/QcomIris)、[QcomCamera](https://github.com/ZnCl2-Juenfy/QcomCamera)、[QcomPower](https://github.com/ZnCl2-Juenfy/QcomPower)、[QcomSensors](https://github.com/SharkyWoA/QcomSensors)、[QcomUsb](https://github.com/SharkyWoA/QcomUsb)、[QcomWcn7850](https://github.com/SharkyWoA/QcomWcn7850)、[SM8550Perf](https://github.com/SharkyWoA/SM8550Perf)、[NovatekTouch](https://github.com/ZnCl2-Juenfy/NovatekTouch)、[NanosicKeyboard](https://github.com/SharkyWoA/NanosicKeyboard)、[FpcFingerprint](https://github.com/SharkyWoA/FpcFingerprint)、[GptGuard](https://github.com/SharkyWoA/GptGuard)

## 指纹触摸唤醒

合入上游 [PR #72](https://github.com/SharkyWoA/SharkyWoA-sheng/pull/72)。请一同更新 `WinShengFpc` 1.0.50.5 和 `ShengKeys` 2.3.1.4。现代待机息屏时，指纹驱动轮询触摸信号，按键驱动请求亮屏，解锁仍需 Windows Hello 验证。合盖期间会抑制唤醒。保留电源键和音量键组合快捷功能。实机待机功耗和唤醒效果有待验证。

## 许可证

本项目采用 **GNU Affero General Public License v3.0 或更高版本（`AGPL-3.0-or-later`）** 开源，详见 [LICENSE](LICENSE)。
