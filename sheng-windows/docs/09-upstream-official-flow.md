# 09 · 上游官方刷机流程（v1.1.10，已合并进本仓库）

本仓库最初是在 **v1.1.0 时代**、官方还没有 Windows 安装器的情况下写的"手工流水线"。
从 **v1.1.10** 起上游已经提供完整的 `install.bat`（Windows）/ `install.sh`（macOS/Linux），
本篇把官方流程整理进来，和本仓库的手工流程做对照。

> 结论先行：
> - **能跑官方安装器就跑官方**（少踩坑，且 UEFI 更新有回读校验）。
> - 官方只支持 **8GB / 12GB** 静态内存表；**16GB 机型**仍需本仓库的合并镜像（`docs/06`）。

## 1. 官方安装器能力（v1.1.10）

```bash
./installer/install.sh [options]
# 或 Windows:
installer\install.bat [options]
```

| 选项 | 说明 |
|---|---|
| `--action install\|update-drivers` | 全新安装 / 只更新所有驱动 + UEFI |
| `--update-drivers` | 等价于 `--action update-drivers` |
| `--ram 8\|12` | 选择静态 UEFI 内存表（官方没有 16） |
| `--mode dual\|single` | 双系统（保留 Android）/ 单系统全盘 Windows |
| `--win-gb <GB>` | 双系统时 Windows 分区大小（默认 64） |
| `--repartition yes\|no` | 是否压缩 userdata 给 Windows 腾地方 |
| `--wipe-userdata yes\|no` | 改完 GPT 后是否擦除 Android userdata/metadata（默认 no） |
| `--user` / `--pass` | Windows 本地管理员账号/密码 |
| `--iso <path>` | 本地 Windows 11 ARM64 ISO |
| `--download-iso` | 从微软 CDN 自动下载 en-US ARM64 ISO（约 6.80 GiB，断点续传） |
| `--index <N>` | WIM 版本索引（默认自动识别 Pro / IoT Enterprise LTSC） |
| `--uefi <path>` | 覆盖 UEFI 镜像（可用于 16GB 合并镜像） |
| `--flash-uefi auto\|yes\|no` | **UEFI 落盘方式**（见下） |
| `--non-interactive` / `--dry-run` | 无人值守 / 只生成 payload 不碰设备 |

### `--flash-uefi` 三种模式

| 值 | 行为 | 适用 |
|---|---|---|
| `auto` | **原地更新已存在的 UEFI 槽**（`update-drivers` 的默认），带回读校验，不动 HyperOS | 已装好 Windows，只更新驱动/UEFI |
| `yes` | 刷到**非活跃 boot 槽**并切换，原厂 HyperOS 完整保留在原槽 | 首次建立"开机直出 Sharky 菜单" |
| `no` | 只 `fastboot boot` 临时进 WinPE，不写 boot 槽 | 先试装、不想动引导链 |

> 这正是我们手工时代踩坑的点：我们直接 `fastboot flash boot_a` 把原厂 HyperOS 覆盖了，
> 而官方 `--flash-uefi yes` 会写到**非活跃槽**，更安全。

## 2. 官方流程（全新安装，推荐）

1. 平板解锁 BL，进 fastboot
2. 解压发布包（`SharkyWoA-sheng-installer-v1.1.10.zip`）
3. 运行：
   - Windows：双击 `installer\install.bat`
   - macOS/Linux：`./installer/install.sh`
   - 无 ISO：加 `--download-iso`
4. 依次选择：操作（全新安装）→ 内存版本（8/12）→ 模式（dual/single）→ Windows 分区大小 → 账号密码
5. 脚本会：生成 GPT（`partition:0`）→ 生成 `winstage`（4K FAT32）→ 刷入 → 进 WinPE 无人值守安装 → 注入 12 个驱动/UMD/固件 → `bcdboot` → 重启

## 3. 官方流程（只更新驱动 + UEFI）

1. 平板进 fastboot
2. `installer\install.bat --update-drivers`（或 `./installer/install.sh --update-drivers`）
3. 脚本自动识别当前 UEFI 槽（`boot_a`/`boot_b`），**原地**更新 UEFI 并回读校验
4. 进 WinPE 离线更新驱动 → 重启

这是目前升级到 v1.1.10（Wi-Fi `0x14B` 修复）最省事的方式。

## 4. 与本仓库手工流程的对照

| 步骤 | 官方 | 本仓库（v1.1.0 时代手工） |
|---|---|---|
| 生成 GPT | 内置 `gen_dual_gpt.py` | 我们用修正版 `scripts/gen_gpt.py`（userdata 起始 `0x2F3900`） |
| 构建 winstage | 内置 | `scripts/build_stage.sh`（MSYS2 mtools） |
| 刷入 | 内置 `flash_raw_sparse.py` | 同左（直接复用上游） |
| Windows 宿主机支持 | v1.1.10 起有 `install.bat` | 我们手工搭 Python/wimlib/MSYS2 |
| 16GB 内存 | 不支持 | `scripts/patch_uefi_16gb.py` 合并静态表 |
| UEFI 落盘 | `--flash-uefi`（含非活跃槽方案） | 直接 `flash boot_a`（曾踩 LUN4 GPT 坑，见 `docs/07`） |

## 5. 16GB 机型怎么走官方流程

官方 `--ram` 只接受 8/12，但可以用 `--uefi` 指定我们合并好的 16GB 镜像：

```bash
./installer/install.sh --ram 12 --uefi /path/UEFI-sheng-16gb-v1.1.10.img
```

Windows：

```bat
installer\install.bat --ram 12 --uefi C:\path\UEFI-sheng-16gb-v1.1.10.img
```

注意：`--ram 12` 只是让脚本选默认镜像时不出错，实际引导的是 `--uefi` 指定的那个。

## 6. 上游各仓库来源

| 仓库 | 内容 |
|---|---|
| `SharkyWoA/SharkyWoA-sheng` | 安装器、payload、驱动打包、发布 |
| `SharkyWoA/UEFI-sheng` | UEFI 源码（`MemoryMapLib.c` 的 8/12GB 静态表、SMEM 402 动态表） |
| `SharkyWoA/Adreno740-*` | GPU KMD / Mesa / DXVK / vkd3d UMD |
| `SharkyWoA/Qcom*`、`NovatekTouch`、`NanosicKeyboard` | 外设驱动 |
| `SharkyWoA/SM8550Kit` | 平台头文件与构建工具链 |

上游分发声明：**请勿转载到酷安，请勿使用国内网盘分发上游文件。**
