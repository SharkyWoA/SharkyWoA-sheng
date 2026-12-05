# Sheng — Windows 11 26H2 ARM64 for Xiaomi Pad 6S Pro 12.4 (`sheng`, SM8550)

Modular open-source UEFI, ACPI, signed ARM64 kernel drivers, native GPU/Video UMDs, and a **one-click Dual-Boot / Single-Boot Windows 11 26H2 ARM64 installer** (`.sh` for macOS/Linux & `.bat` for Windows) for the Xiaomi Pad 6S Pro 12.4 (`sheng`, Qualcomm SM8550 / Adreno 740).

> **Only prerequisite:** bring your own **Windows 11 26H2 ARM64 ISO**.

## Cloning with Submodules

The Adreno 740 graphics stack is split into 4 modular repositories and linked into this main repository via git submodules under `drivers/adreno740/`:

```bash
git clone --recurse-submodules https://github.com/rponeawa/Sheng.git
```

## One-Click Installer (Dual-Boot or Single-Boot)

- **macOS / Linux**:
  ```bash
  ./installer/install.sh
  ```
- **Windows (Run as Administrator)**:
  ```bat
  installer\install.bat
  ```

The interactive installer prompts for:
1. **Install Mode**:
   - **Dual-Boot**: preserves Android (`super`, shrunk `userdata`, stock `boot_a`/`boot_b`), allows repartitioning and entering a custom Windows partition size (GB).
   - **Single-Boot**: installs full-disk Windows 11 on `userdata` + `rescue` ESP.
2. **Windows Account**: username and password (password may be left empty for automatic login).
3. **Windows 11 26H2 ARM64 ISO**: automatically extracts, splits `install.wim` into FAT32-safe `.swm` chunks, generates `unattend.xml`, injects WinPE automation, bundles all signed drivers + firmware, and enters WinPE to finish partitioning, installation, driver injection, and UEFI BCD setup unattended.

## Multi-Repository Architecture (`components.toml`)

### Adreno 740 GPU & Display Stack (Linked via Git Submodules)

| Component | Repository | Submodule Path | Role |
|---|---|---|---|
| GPU KMD | `rponeawa/Adreno740-KMD` | `drivers/adreno740/kmd` | WDDM 2.7 KMD (`Adreno740.sys`): 3048×2032@120/144Hz zero-copy DPU9 scanout, per-device TTBR0 GpuMmu, GMU devfreq DCVS, 4-ring HW preemption, mainline `a7xx_submit`, FIFO syncobj & contiguous timeline semaphores |
| Vulkan & OpenGL UMD | `rponeawa/Adreno740-UMD-Mesa` | `drivers/adreno740/umd/mesa_overlay` | Mesa 27.0 Turnip Vulkan 1.4 ICD (`vulkan_freedreno.dll`) + Zink OpenGL 4.6 WGL ICD (`adreno740_ogl.dll`) + `freedreno/drm/wddm` kernel transport |
| D3D11 Bridge UMD | `rponeawa/Adreno740-D3D11-DXVK` | `drivers/adreno740/umd/d3d11` | Pure-DXVK WDDM D3D11 UMD (`adreno740_d3d11umd.dll` ARM64X + `_x86.dll` WOW64) + Iris D3D11VA hardware video bridge (built on **DXVK** `doitsujin/dxvk` & `anonymix007/dxvk` `umd` branch, adapted from `Droid-VM/virtio-d3d11` and Turing Software LLC `triton`) |
| D3D12 Bridge UMD | `rponeawa/Adreno740-D3D12-VKD3D` | `drivers/adreno740/umd/d3d12` | Clean-room WDDM D3D12 <-> `vkd3d-proton` / Turnip UMD bridge (`adreno740_d3d12umd.dll` ARM64X + `_x86.dll` WOW64) |

> **Note:** The legacy monorepo `rponeawa/Adreno740` is **deprecated** and superseded by the 4 split repositories above.

### Platform, Firmware & Peripheral Drivers

| Component | Repository | Role |
|---|---|---|
| Core Kit | `rponeawa/SM8550Kit` | Shared SM8550 MMIO, RPMh, KLog, local Clang+lld-link+osslsigncode toolchain |
| UEFI & ACPI | `rponeawa/UEFI-sheng` | Mu-Silicium UEFI, dynamic 8/12/16 GB RAM map, UFS 4.0, PCIe0 ECAM, SMMU G735 |
| CPU & Thermal | `rponeawa/SM8550Perf` | Mainline `qcom-cpufreq-hw` + `schedutil` per-cluster EPSS DVFS (L3/Silver/Gold/Prime), TSENS v2 thermal zones, S0ix DRIPS |
| Video Codec | `rponeawa/QcomIris` | SM8550 Iris VPU H.264/HEVC/VP9/AV1 hardware decode/encode + D3D11VA/MFT |
| Wi-Fi 7 & BT | `rponeawa/QcomWcn7850` | Qualcomm WCN7850 PCIe0 Wi-Fi 7 + UART Bluetooth 5.3 |
| Audio | `rponeawa/QcomAudio` | 6× CS35L43 speaker amps + ADSP AudioReach + WCD9380 |
| Touch & Pen | `rponeawa/NovatekTouch` | Novatek NT36532E SPI touchscreen + Xiaomi Pen stylus |
| Keyboard | `rponeawa/NanosicKeyboard` | Nanosic WN8030 magnetic keyboard + touchpad |
| Power | `rponeawa/QcomPower` | PMIC/GLINK battery manager + USB-C PD + MiPPS fast charging + hardware keys |
| Sensors | `rponeawa/QcomSensors` | IMU, ALS, Hall lid sensors, fingerprint |
| Camera | `rponeawa/QcomCamera` | Titan 780 MIPI CSI-2 rear S5KJN1 + front OV32D40 |
| USB-C & DP | `rponeawa/QcomUsb` | DWC3 USB3 + PS5169 DP Alt-Mode + FSA4480 |

## Local Toolchains

- **UEFI**: `docker exec winuefi-builder bash /winuefi/scripts/build_local.sh` (~11s, builds both `UEFI-sheng.img` and `UEFI-sheng-test.img`)
- **Adreno 740 KMD**: `bash drivers/adreno740/scripts/build_kmd_local.sh` (~4s, Clang + lld-link + WDK 10.0.26100 + osslsigncode)
- **Modular SM8550 Drivers**: `python3 scripts/build_all_drivers.py` (~5s)

## License

This repository and all modular driver repositories in the Sheng project are licensed under the **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)**. See [LICENSE](LICENSE) for the full license text.

Upstream third-party projects used by individual components (such as DXVK under zlib, `triton` under MIT, Mesa 3D under MIT, and `vkd3d-proton` under LGPL-2.1) retain their respective upstream licenses.
