# SharkyWoA-sheng

English | [中文](README.md)

> [!CAUTION]
> **分发声明：请勿将本项目及其发布文件发布或转载至酷安，严禁使用任何中国的网盘进行分发。**

Windows 11 ARM64 UEFI, ACPI, signed drivers, GPU/video UMDs, and installer for Xiaomi Pad 6S Pro 12.4 (`sheng`, Qualcomm SM8550).

## Quick Start

- **Update on tablet**: extract the release archive and run `Update-OnTablet.bat` as Administrator.
- **Fresh install / restore Android** (Dual-Boot, Single-Boot, or Restore Android):
  - macOS / Linux: `./installer/install.sh`
  - Windows: `installer\install.bat`

## Clone

```bash
git clone --recurse-submodules https://github.com/ZnCl2-Juenfy/SharkyWoA-sheng.git
```

## Components

- **UEFI & Kit**: [UEFI-sheng](https://github.com/ZnCl2-Juenfy/UEFI-sheng), [SM8550Kit](https://github.com/SharkyWoA/SM8550Kit)
- **GPU & Display**: [Adreno740-KMD](https://github.com/SharkyWoA/Adreno740-KMD), [Adreno740-UMD-Mesa](https://github.com/SharkyWoA/Adreno740-UMD-Mesa), [Adreno740-D3D11-DXVK](https://github.com/SharkyWoA/Adreno740-D3D11-DXVK), [Adreno740-D3D12-VKD3D](https://github.com/SharkyWoA/Adreno740-D3D12-VKD3D), [Adreno740-OpenCL](https://github.com/ZnCl2-Juenfy/Adreno740-OpenCL)
- **Drivers**: [QcomAudio](https://github.com/SharkyWoA/QcomAudio), [QcomIris](https://github.com/SharkyWoA/QcomIris), [QcomCamera](https://github.com/ZnCl2-Juenfy/QcomCamera), [QcomPower](https://github.com/ZnCl2-Juenfy/QcomPower), [QcomSensors](https://github.com/SharkyWoA/QcomSensors), [QcomUsb](https://github.com/SharkyWoA/QcomUsb), [QcomWcn7850](https://github.com/SharkyWoA/QcomWcn7850), [SM8550Perf](https://github.com/SharkyWoA/SM8550Perf), [NovatekTouch](https://github.com/ZnCl2-Juenfy/NovatekTouch), [NanosicKeyboard](https://github.com/SharkyWoA/NanosicKeyboard), [FpcFingerprint](https://github.com/SharkyWoA/FpcFingerprint), [GptGuard](https://github.com/SharkyWoA/GptGuard)

## Fingerprint wake on touch

v1.9.7 restores the wake logic from [upstream PR #72](https://github.com/SharkyWoA/SharkyWoA-sheng/pull/72) and pairs `WinShengFpc` 1.0.50.5 with `ShengKeys` 2.3.1.4. Update both drivers together. During Modern Standby the fingerprint monitor polls for touch and the keys driver requests a display wake. Windows Hello still authenticates the user. Lid closure suppresses wake, and the existing power and volume shortcuts remain available. Device wake behavior and battery impact need hardware testing.

## License

Licensed under the **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)**. See [LICENSE](LICENSE).
