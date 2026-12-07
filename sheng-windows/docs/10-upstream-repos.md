# 10 · 上游仓库索引（17 个仓库的定位与构建/刷写相关说明）

上游组织：<https://github.com/SharkyWoA>。刷机动作全部集中在 `SharkyWoA-sheng` 的安装器里，
其余仓库提供 UEFI、驱动、GPU 栈的源码/二进制。下面按"刷机时用得到什么"整理。

## 1. 与刷机直接相关

| 仓库 | 作用 | 刷机相关产物 |
|---|---|---|
| [`SharkyWoA-sheng`](https://github.com/SharkyWoA/SharkyWoA-sheng) | 主仓库：安装器 + payload + 驱动打包 | `install.bat` / `install.sh`、`dist/UEFI-sheng*.img`、`dist/drivers/*`、`dist/tools/*` |
| [`UEFI-sheng`](https://github.com/SharkyWoA/UEFI-sheng) | Mu-Silicium UEFI + Sharky Boot Menu + ACPI | `dist/UEFI-sheng.img`（8GB）/ `-12gb.img`；源码构建见下 |
| [`SM8550Kit`](https://github.com/SharkyWoA/SM8550Kit) | 平台头文件、GENI/SMMU、Clang 工具链 | 编译 UEFI/驱动时用 |
| [`SM8550Perf`](https://github.com/SharkyWoA/SM8550Perf) | EPSS DVFS + TSENS 热控驱动 | `SM8550Perf.sys/.inf/.cat` |

## 2. GPU / 显示栈

| 仓库 | 作用 |
|---|---|
| [`Adreno740-KMD`](https://github.com/SharkyWoA/Adreno740-KMD) | WDDM 2.7 内核驱动 `Adreno740.sys`，源码构建：`bash drivers/adreno740/scripts/build_kmd_local.sh`（Clang + lld-link + WDK + osslsigncode） |
| [`Adreno740-UMD-Mesa`](https://github.com/SharkyWoA/Adreno740-UMD-Mesa) | Turnip Vulkan 1.4 + Zink OpenGL 4.6（`vulkan_freedreno.dll` / `adreno740_ogl.dll`） |
| [`Adreno740-D3D11-DXVK`](https://github.com/SharkyWoA/Adreno740-D3D11-DXVK) | D3D11 → DXVK UMD（ARM64X + x86 WOW64） |
| [`Adreno740-D3D12-VKD3D`](https://github.com/SharkyWoA/Adreno740-D3D12-VKD3D) | D3D12 → vkd3d-proton UMD |

UMD 都是预编译好放在 `dist/umd*` 里的，安装器会 robocopy 到 `C:\Windows\System32` / `SysWOW64`。

## 3. 外设驱动（12 个签名驱动）

| 仓库 | 设备 |
|---|---|
| [`QcomAudio`](https://github.com/SharkyWoA/QcomAudio) | ADSP、WCD9380、6× CS35L43、PM8550B 充电/UCSI |
| [`QcomWcn7850`](https://github.com/SharkyWoA/QcomWcn7850) | Wi-Fi 7 + BT 5.3 |
| [`QcomIris`](https://github.com/SharkyWoA/QcomIris) | 视频编解码（H.264/HEVC/VP9/AV1） |
| [`QcomPower`](https://github.com/SharkyWoA/QcomPower) | 电池 miniport + GPIO 按键 |
| [`QcomSensors`](https://github.com/SharkyWoA/QcomSensors) | 光线/IMU/Hall |
| [`QcomCamera`](https://github.com/SharkyWoA/QcomCamera) | 前后摄 AVStream |
| [`QcomUsb`](https://github.com/SharkyWoA/QcomUsb) | DWC3 + PS5169 DP Alt-Mode |
| [`NovatekTouch`](https://github.com/SharkyWoA/NovatekTouch) | 触控 + 手写笔 |
| [`NanosicKeyboard`](https://github.com/SharkyWoA/NanosicKeyboard) | POGO 磁吸键盘/触摸板/背光 |

## 4. 上游 README 里与构建/刷写有关的原文要点

- **`SharkyWoA-sheng`**：
  - 唯一前置：自备 Windows 11 26H2 ARM64 ISO（v1.1.10 起也可 `--download-iso` 自动下）
  - `./installer/install.sh` 交互：全新安装（dual/single）或「更新所有驱动 + UEFI」
  - `--flash-uefi auto|yes|no`：auto=原地更新现有槽；yes=刷非活跃槽；no=临时 boot
  - 内置 8GB / 12GB 两套 UEFI 内存表；**16GB 暂未适配**（README 原文）
- **`UEFI-sheng`**：
  - 12 GiB 内存表是"ABL 设备树解析失败时的兜底"，本地构建：
    `docker exec -e SHENG_12GB_MEMORY_MAP=1 winuefi-builder bash /winuefi/scripts/build_local.sh`
  - 本地工具链：`docker exec winuefi-builder bash /winuefi/scripts/build_local.sh`（约 11 s）
- **`Adreno740-KMD`**：`bash build_kmd_local.sh` 构建 + 签名
- 其余驱动仓库：README 主要是组件说明，构建统一走 `scripts/build_all_drivers.py`

## 5. 结论

1. **刷机只需要看 `SharkyWoA-sheng`**（安装器）和 `UEFI-sheng`（内存表/引导）。
2. 其余 15 个仓库是**驱动/GPU 栈源码**，由安装器把预编译产物打进 `winstage`，不需要单独刷。
3. 16GB 机型：上游仍未适配，用本仓库 `scripts/patch_uefi_16gb.py` 合并静态表，再用
   `install.bat --ram 12 --uefi <16GB 镜像>` 走官方流程（见 `docs/09`）。
