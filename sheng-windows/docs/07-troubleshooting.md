# 07 · 故障排查

## 0xc0000185（WinPE 起不来，蓝屏后自动重启回 Android）

**根因（v1.1.0 修复说明）**：
`bootaa64.efi` 一次性把 600+ MiB 的 `boot.wim` 读进内存时，UEFI 的 `ScsiDiskDxe` 单次同步/异步读
超过 `ShengUfsMap < 4 GiB` 的 bounce buffer 上限 → `EFI_OUT_OF_RESOURCES` → `0xc0000185`。

**处理**：用 **v1.1.0+** 的 UEFI（把单次读写分片上限设为 2 MiB）。本仓库的合并镜像就是基于 v1.1.0。

## 0x14B（持续 Wi-Fi 下载时蓝屏重启）

`SOC_SUBSYSTEM_FAILURE`，来自 `qcwlanhmt8380.sys` 的 `WifiDeviceGoNoGo()`：
`RecoveryPolicy = 1` 会直接 `KeBugCheckEx(0x14B)`。

上游 v1.1.10 的修法：

- `RecoveryPolicy = 4`（`WdfDeviceFailedAttemptRestart`，软重启网卡）
- 在 `pci.sys` 真实 GUID 子键下写 `ASPMOptIn=0 / D3ColdSupported=0`
- `DmaAddressWidth = 36`，让 Wi-Fi DMA 能覆盖 Bank 1 高端内存（8/12/16/24 GB 通用）

升级方式：跑上游单文件 `FixWcn7850PciePm.ps1`（管理员 PowerShell，重启生效），
详见 [docs/08](08-driver-update.md#d-v1110-的-wi-fi-0x14b-修复重点)。
## WinPE 找不到系统盘（中文镜像）

`WinShengPeInstall.cmd` 用 `diskpart list disk` 的输出匹配 `Disk`，中文 WinPE 首列是「磁盘」。
v1.1.0 已修（用纯 cmd 内建解析）。临时规避：换 en-US ISO。

## 安装完重启又回到 Android

UEFI 是 `fastboot boot` **临时加载**的，重启即失效 —— 这是设计如此。
要么每次 `fastboot boot UEFI-*.img`，要么把它写进 `boot_a`（05 篇）。

## 首次登录提示 “Your password has expired and must be changed.”

unattend 里创建本地账号时用了空密码，Windows 会要求首次登录修改。

**不需要 WinPE**，用系统自带的无障碍入口即可（需要实体键盘）：

1. 登录界面连按 5 次 `Shift`（或点右下角「辅助功能」图标）
2. 会弹出 **SYSTEM 权限** 的 cmd（v1.1.0 修复脚本预先把 `sethc.exe`/`utilman.exe` 换成 `cmd.exe`）
3. `net user sheng 123456`
4. 关窗，用 `sheng / 123456` 登录
5. **务必恢复被替换的文件**（否则等于留了后门）：

```cmd
copy /y C:\Windows\System32\utilman_orig.exe C:\Windows\System32\utilman.exe
copy /y C:\Windows\System32\sethc_orig.exe   C:\Windows\System32\sethc.exe
```

> 如果想在 WinPE 里离线改：`reg load` 挂载 `W:\Windows\System32\config\SAM` 后删掉对应用户的 `F` 值
> （等于清空密码，先备份 SAM）。风险高于上面的 `net user` 方案。

## 蓝屏/黑屏，但 WinPE 正常

先用 **12 GB 官方镜像** 做对照：能进就说明是 16 GB 静态表或动态 SMEM 的问题；仍蓝屏则看错误码：

| 错误码 | 方向 |
|---|---|
| `0xc000000f` | BCD 读不到（ESP 里的 `\EFI\Microsoft\Boot\BCD`） |
| `0xc000000e` / `0xc0000225` | 找不到可引导设备（ESP/分区表） |
| `0xc0000017` / `0xc000009a` | 内存/资源不足（内存映射问题） |
| `INACCESSIBLE_BOOT_DEVICE (0x7B)` | 存储驱动（`storufs.sys` 是 Windows 自带的，一般不会是它） |

## 两个槽都起不来：`fastboot boot` 与 `continue` 全部报 `Device Error`

**症状**

```
fastboot boot <任意镜像>  ->  FAILED (remote: 'Failed to load/authenticate boot image: Device Error')
fastboot continue          ->  FAILED (remote: 'Failed to load image from partition: Device Error')
fastboot reboot            ->  5 秒后又回到 fastboot
slot-successful:a/b: no    ->  retry-count 每次减 1
```

但 `fastboot flash`、`getvar partition-size` 全部正常 —— 很容易误判成"镜像坏了"或"变砖"。

**根因**：本机实测是 **LUN4（boot_a / boot_b 所在的那颗 UFS LUN）的 GPT 被写坏**。
`getvar partition-size:boot_*` 仍然返回正确值（读的是能解析的那一份 GPT），
但 ABL 真正加载 boot 镜像时按坏掉的那份找 LBA → 读到垃圾 → `EFI_DEVICE_ERROR` → 强制 fastboot。

诱因：UEFI 在启动 Windows 时会跨所有 4K LUN 改写 `*_a/_b` 的 GPT 属性
（`ShengRefreshActiveSlotABootAttrs` / `ShengBootHyperOs`）。LUN4 的分区项不是 32 个而是 **96 个**，
若这一步按错误的 npe/扇区几何写入，就会破坏 LUN4 的 GPT。

**修复**（用官方 fastboot ROM 里的 `gpt_both4.bin`）：

```bash
fastboot flash partition:4 gpt_both4.bin     # 恢复 LUN4 主+备 GPT
fastboot erase misc                          # 清掉可能残留的 BCB
fastboot reboot-bootloader
fastboot --set-active=b
fastboot continue                            # 这次应该 OKAY
```

刷之前先确认 ROM 的 LUN4 布局与设备一致（`boot_a` 应该是 192 MiB / `0xC000000`，
`vendor_boot` 96 MiB，`dtbo` 24 MiB，`imagefv` 48 MiB）。`gpt_both4.bin` 是 11 扇区、96 项、4K LBA。

> 实测：刷完 `partition:4` 后 `fastboot continue` 立刻从 `Device Error` 变成 `OKAY`，设备恢复启动。
> 本机**两次复现**：都是通过 Sharky 菜单选 HyperOS（UEFI 跨 LUN 切槽属性和 CRC）后发生的。
> **该问题已在 UEFI v1.1.16 修复**：上游 commit `10996c3c` 实现与 Qualcomm bootctrl 一致的 1:1 切槽
> （交换 `PartitionTypeGUID` + 更新 UFS `bBootLunEn`），`c93908c5` 又补了 boot header v0–v2 的识别。
> 本机实测（2026-12-07）：菜单选 HyperOS → 安卓正常进系统，之后 `--set-active=b` 回 Windows 也正常，GPT 未再损坏。
> **结论：在这台设备（HyperOS 4、LUN4 96 个分区项）上，不要用菜单的 HyperOS 入口；
> 需要安卓时用 `fastboot --set-active=a`，需要 Windows 时 `fastboot boot UEFI-*.img`。**
> 代价是 slot 属性被重置、boot_b 里的内核需要另行恢复（我们当时为了排查刷了 OS3 的 `boot.img`）。
## A/B 槽相关

```bash
fastboot getvar current-slot        # a / b
fastboot --set-active=a             # 切回 UEFI 所在槽
```

- 选了 HyperOS 之后 ABL 会一直启动 `boot_b`，要回 Windows 必须 `--set-active=a`。
- `boot_a` 被覆盖后，安卓只剩 `boot_b`；若 `boot_b` 有问题，需要官方 fastboot ROM 里的 `boot.img`。

## 救砖路径（按顺序尝试）

1. **音量减 + 电源** → fastboot：可刷 `boot_a`、GPT、stage，几乎全能救。
2. `fastboot boot UEFI-*.img` → 进 Sharky 菜单 → 选 HyperOS / 进 WinPE。
3. Android 系统里 `adb`（KernelSU 有 root）可以挂载 4K FAT32 分区做文件级修复：

```bash
adb shell su -c 'mkdir -p /mnt/t; mount -t vfat -o rw /dev/block/sda31 /mnt/t'
adb shell su -c 'ls /mnt/t'
```

   - `sda30` = winesp(ESP)，`sda31` = winstage，`sda32` = win11
   - 可以直接把 ESP 里的 `bootmgfw.efi` 改名来「隐藏 Windows」，让 UEFI 自动进 WinPE
4. 恢复 GPT：`fastboot flash partition:0 gpt_restore.bin`。

## 其它实测细节

- 4K FAT32 镜像在 Android/Linux 下可直接 `mount -t vfat`，在 Windows 里不能直接挂载。
- `mdir` 显示 >2 GiB 文件为负数是显示 bug。
- `fastboot flash` 到 192 MiB 的 `boot_a` 只写 772 KiB，尾部残留不影响启动。
- Windows 首启会自行重启 1~2 次（specialize/OOBE），此时若从 Android 侧看会以为「失败回安卓」，正常。
