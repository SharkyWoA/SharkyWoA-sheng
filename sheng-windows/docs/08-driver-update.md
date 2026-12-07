# 08 · 只更新驱动（不重装系统）

上游每个版本除了 UEFI，还会更新 `dist/drivers` 下的签名驱动。典型例子是 **v1.1.2**：

> 修复：连接磁吸键盘并开机时，新插入充电器无法充电。

v1.1.2 相对 v1.1.0 只改了这些文件（UEFI 镜像**字节相同**）：

```
drivers/QcomAudio/{QcomAudio.sys,QcomAudio.inf,QcomAudio.cat}
drivers/NanosicKeyboard/{NanosicKeyboard.sys,NanosicKeyboard.inf,NanosicKeyboard.cat}
```

对应地，只更新驱动有两种做法。

## A. 在运行中的 Windows 里更新（最快）

1. 把新版驱动目录拷到平板（USB/MTP/网盘都行），例如 `C:\drv-v1.1.2\`
2. **管理员** PowerShell / cmd：

```cmd
certutil -addstore -f ROOT            C:\drv-v1.1.2\QcomAudio\winsheng_test.cer
certutil -addstore -f TrustedPublisher C:\drv-v1.1.2\QcomAudio\winsheng_test.cer

pnputil /add-driver C:\drv-v1.1.2\QcomAudio\QcomAudio.inf /install
pnputil /add-driver C:\drv-v1.1.2\NanosicKeyboard\NanosicKeyboard.inf /install
```

3. 重启（音频/充电相关的状态机需要重新初始化）。

检查是否生效：

```cmd
pnputil /enum-drivers | findstr /i "qcomaudio nanosic"
```

> 驱动是 `winsheng_test.cer` 签名的测试签名驱动，BCD 里已开 `testsigning`（安装时写入），
> 所以 `pnputil` 能装；若提示签名不受信任，先做上面两条 `certutil`。

回滚：`pnputil /delete-driver oemXX.inf /uninstall`（编号从 `pnputil /enum-drivers` 里找），
再从旧版安装包里把 `dist/drivers/...` 覆盖回去。

## B. 离线注入（系统进不去时的通用做法）

与上游 `install.sh --update-drivers` 等价，只是用 WinPE 手工做：

1. 进 WinPE（把 UEFI 写进 `boot_a` 时，菜单里选 Windows 进不去可用 `fastboot boot UEFI-*.img`）
2. WinPE 里：

```cmd
diskpart
  list volume
  select volume <WIN11 卷号>
  assign letter=W
exit

dism /English /Image:W:\ /ScratchDir:W:\WinSheng\PeScratch ^
     /Add-Driver /Driver:X:\drivers /Recurse /ForceUnsigned
```

3. 重启。

## C. 上游脚本（Linux/macOS 主机）

```bash
./installer/install.sh --update-drivers --ram 12
```

它会构建一个 ~650 MiB 的轻量 WinPE，离线更新 12 个驱动 + UMD + 固件，不动用户数据。

## 版本对照

| 上游版本 | UEFI 镜像 sha256（12gb） | 主要变化 |
|---|---|---|
| v1.0.2 | `587407f6…` | 首个 8GB/12GB 双镜像版本 |
| v1.1.0 | `7ddf35d3…` | 修 `0xc0000185`（ScsiDiskDxe 分片 2 MiB）、SMEM 402 动态内存表、安装器支持 `--flash-uefi` |
| v1.1.2 | `7ddf35d3…`（相同） | QcomAudio + NanosicKeyboard 驱动更新：磁吸键盘开机时插充电器不充电 |
| v1.1.10 | `d00a49aa…` | WCN7850 Wi-Fi `0x14B` 蓝屏修复（`RecoveryPolicy=4`、`pci.sys` GUID PM、36-bit DMA）、Adreno740/触摸/相机/传感器驱动更新、新增 `WinShengUefiFlash.exe` 与官方 `install.bat` |
| v1.1.16 | `12b5e477…` | 屏幕自动旋转（QcomAudio v2.3.3.0 + QcomSensors v2.2.5.0 的 QSH 加速度计）、Adreno740 x86 UMD 同步、QcomUsb 更新 |
| v1.1.17 | `12b5e477…` | **Adreno740.sys v2.15.0.0**：WDDM 2.7 `SupportSmoothRotation` + 四向 `RotationSupport`（3048×2032@120Hz 零拷贝 MDP9 直翻），修复设置里"显示方向"灰掉；**WCN7850 `0x1000007E` 蓝屏修复**（`EnableSecondaryStation=0`） |

本仓库的 16GB 合并镜像：
v1.1.0 / v1.1.2 → `4918fd74…`，v1.1.10 → `6d647f9e…`。

## D. v1.1.10 的 Wi-Fi `0x14B` 修复（重点）

如果你已经装过 v1.1.9 / v1.1.10-pre，**不需要重下 123 MiB 整包**，上游单独提供了
[`FixWcn7850PciePm.ps1`](https://github.com/SharkyWoA/SharkyWoA-sheng/releases/download/v1.1.10/FixWcn7850PciePm.ps1)。

在平板**管理员 PowerShell**里跑一次并重启：

```powershell
powershell -ExecutionPolicy Bypass -File .\FixWcn7850PciePm.ps1
```

它做的事（来自上游说明）：

- `RecoveryPolicy` 从 `1`（直接 `KeBugCheckEx(0x14B)`）改成 **`4`**（`WdfDeviceFailedAttemptRestart`，软重启网卡，不蓝屏）
- 在 `pci.sys` 真实 GUID 子键 `Device Parameters\e5b3b5ac-9725-4f78-963f-03dfb1d828c7` 下写
  `ASPMOptIn=0` / `ASPMOptOut=1` / `D3ColdSupported=0` / `RecoveryDisabled=1`
- `PCIEPolicy=1`，关掉 `S0D3ColdEnable` / `S0IdleEnable` / `LowPowerListenEnable` / `D3TimingOpEnable` 等
- `powercfg` 无线节能 AC+DC 设为 0，`Set-NetAdapterPowerManagement` 关选择性挂起/WoWLAN
- `DmaAddressWidth=36`、`NumOfMapRegisters=64`、`RxBufferBudget=4096`，**保留 Wi-Fi 7 (802.11be)**

> 我们的机器是 v1.1.2 驱动基线，**必须**先走 A/B 更新驱动（QcomWcn7850 及其配套），
> 再跑这个脚本；只跑脚本而驱动是旧版的话部分键值不生效。

## E. v1.1.10 起有官方 Windows 安装器

v1.1.10 的包里新增了 `installer/install.bat`，可以直接在 Windows 上双击，
选择「更新所有驱动 + UEFI」。本仓库 `docs/01` 里那套 MSYS2/Python 手工工具链，
只在我们当时（v1.1.0，还没有 install.bat）才有必要。

