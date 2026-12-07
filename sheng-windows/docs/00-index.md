# 00 · 总索引与流程梳理

本仓库记录 **小米平板 6S Pro 12.4（`sheng` / SM8550 / 16 GB / 1 TB / HyperOS OS4.0.2.0）**
刷 Windows 11 ARM64 26H2 的完整流程、脚本与踩坑。

> 上游工程：[SharkyWoA](https://github.com/SharkyWoA)（UEFI、驱动、一键安装器，AGPL-3.0）
> 本仓库补充的是：无 Linux/macOS、无 admin 的 Windows 主机上的实操路径、**16 GB 内存映射合并**、
> 以及两条双系统菜单路线（kShimC / Sharky A/B）。

---

## 1. 先选路线

| 你的目标 | 走这条 | 入口文档 |
|---|---|---|
| **第一次装 Windows**（安卓还在，双系统） | 官方一键安装器 | [09](09-upstream-official-flow.md) |
| 已装好 Windows，**升级上游新版本**（驱动 + UEFI） | 维护流程 | [11](11-maintenance.md) |
| **16 GB 机型**（官方只支持 8/12） | 合并静态表 | [06](06-16gb-uefi.md) |
| 想要**开机菜单直接选 Android / Windows**（不用电脑切槽） | kShimC 多启动 | [12](12-kshimc-menu.md) |
| 想用 **Sharky 原生菜单 + A/B 切槽** | A/B 方案 | [05](05-boot-chain.md) |
| 想从零理解原理（GPT / payload / 刷写顺序） | 手工流水线 | [01](01-environment.md)→[04](04-flash.md) |
| 出问题了 | 故障排查 | [07](07-troubleshooting.md) |

> 推荐组合（本机当前形态）：
> **kShimC 主菜单**（`boot_a`，Android + Windows）+ **Sharky UEFI 备用**（`boot_b`）
> + 16 GB 合并镜像 + 官方 `install.bat --update-drivers` 升级驱动。

---

## 2. 三条主线

### 主线 A：全新安装（会重写 GPT）

```
安卓解锁 → fastboot
   → 官方 installer（9）
   → 16 GB UEFI 合并（6）
   → 刷 winstage / 进 WinPE 装 Windows
   → bcdboot 建 ESP
```

### 主线 B：日常维护（不动 Windows 分区）

```
上游发新版（如 v1.1.16）
   → 下载 installer zip
   → patch_uefi_16gb.py 合并 16 GB（6）
   → install.bat --update-drivers --uefi <16GB 镜像>（11）
   → 更新 CHANGELOG/版本表 → 提交
```

### 主线 C：双系统菜单

两条路线二选一（也可共存）：

| | kShimC（推荐） | Sharky A/B |
|---|---|---|
| 菜单 | Android + Windows | Windows + HyperOS |
| 切槽 | 不需要 | 需要 `fastboot --set-active` |
| 文档 | [12](12-kshimc-menu.md) | [05](05-boot-chain.md) |

---

## 3. 文档清单

| # | 文档 | 用途 | 状态 |
|---|---|---|---|
| 01 | [environment](01-environment.md) | Windows 主机搭 Linux 等价工具链 | ✅ |
| 02 | [partition-layout](02-partition-layout.md) | 读 GPT、合并 linux 分区、算布局 | ✅ |
| 03 | [build-payload](03-build-payload.md) | 从 ISO 生成 `winstage` | ✅ |
| 04 | [flash](04-flash.md) | GPT / winstage / UEFI 刷写顺序 | ✅ |
| 05 | [boot-chain](05-boot-chain.md) | Sharky A/B 双系统 + 一键切槽脚本 | ✅ |
| 06 | [16gb-uefi](06-16gb-uefi.md) | 16 GB 静态映射合并 | ✅ |
| 07 | [troubleshooting](07-troubleshooting.md) | `0xc0000185`、蓝屏、密码、LUN4 GPT | ✅ |
| 08 | [driver-update](08-driver-update.md) | 只更新驱动 | ✅ |
| 09 | [upstream-official-flow](09-upstream-official-flow.md) | 官方安装器参数与流程 | ✅ |
| 10 | [upstream-repos](10-upstream-repos.md) | 上游 17 个仓库索引 | ✅ |
| 11 | [maintenance](11-maintenance.md) | 上游更新→合并→刷入→提交 | ✅ |
| 12 | [kshimc-menu](12-kshimc-menu.md) | kShimC 菜单改造（反编译+重编） | ✅ 已实机验证 |
| 13 | [upstream-proposal](13-upstream-proposal.md) | 待提交上游的 issue/PR 草稿 | 📝 |

---

## 4. 版本对齐（当前）

| 项 | 值 |
|---|---|
| 上游基线 | **v1.1.16**（屏幕自动旋转） |
| 官方 12 GB UEFI | `12b5e47720ba26eb12298c617e34ea50e410db742291a18451a1d700d52c9c6e` |
| 本仓库 16 GB 合并 | `c625ed2fdaf60faf91a8394538242f8cb8fd0127c2d5dfe96fded2a8043e39e9`（794,624 B） |
| kShimC 最终镜像 | `ecefb2b94522890bd4fd12f58ad63be12001e97071d3f3f607de22c79181c6e0`（53.01 MiB） |
| 实测内存 | ≈15 GB |

---

## 5. 命令速查

```bash
# 切到安卓 / 回 Windows（A/B 方案；桌面也有 .bat，见 05）
fastboot --set-active=a && fastboot reboot
fastboot --set-active=b && fastboot reboot

# 16 GB 合并
python scripts/patch_uefi_16gb.py -i dist/UEFI-sheng-12gb.img -o UEFI-sheng-16gb.img
python scripts/verify_uefi.py     -i dist/UEFI-sheng-12gb.img -n UEFI-sheng-16gb.img

# 升级驱动 + UEFI（官方）
install.bat --update-drivers --ram 12 --uefi UEFI-sheng-16gb.img --iso <ISO> --non-interactive

# 救砖：LUN4 GPT 损坏（全部 boot 报 Device Error）
fastboot flash partition:4 gpt_restore4_lun4.bin
fastboot erase misc
fastboot continue

# 临时引导 UEFI
fastboot boot UEFI-sheng-16gb.img
```

---

## 6. 三条铁律

1. **先备份**：GPT（`partition:0`、`partition:4`）、`boot_a`、`userdata` 里重要数据
2. **16 GB 机型别用官方 `--ram 12` 的默认镜像**，一定要带 `--uefi` 指定合并版
3. **出现"所有 boot 都 `Device Error`"先查 LUN4 GPT**，不要怀疑镜像（见 07）
