# sheng-windows

小米平板 6S Pro 12.4（`sheng` / SM8550 / 骁龙 8 Gen 2 / 16 GB）刷 **Windows 11 ARM64 26H2** 的
完整流程记录、脚本与踩坑总结 —— 包括 **无 Linux/macOS、无 admin 的 Windows 主机**上的实操路径、
**16 GB 内存映射合并**，以及两条双系统菜单路线（kShimC / Sharky A/B）。

上游工程：[SharkyWoA](https://github.com/SharkyWoA)（UEFI、驱动、一键安装器，AGPL-3.0）。

> ⚠️ 全程会重写 GPT、覆盖 `boot_a`、压缩/重建 `userdata`，**数据不可恢复**，请先备份。
> 仅供学习交流，风险自负。

---

## 🚦 从哪开始

**看 [docs/00-index.md](docs/00-index.md)** —— 按目标分流：

| 目标 | 入口 |
|---|---|
| 第一次装 Windows（双系统） | [docs/09](docs/09-upstream-official-flow.md) 官方一键安装器 |
| 已装好，升级上游新版本（驱动 + UEFI） | [docs/11](docs/11-maintenance.md) 维护流程 |
| 16 GB 机型 | [docs/06](docs/06-16gb-uefi.md) 合并静态表 |
| 开机菜单直接选 Android / Windows（不用电脑切槽） | [docs/12](docs/12-kshimc-menu.md) kShimC |
| Sharky 原生菜单 + A/B 切槽 | [docs/05](docs/05-boot-chain.md) |
| 出问题 | [docs/07](docs/07-troubleshooting.md) |

---

## 实测设备

| 项目 | 值 |
|---|---|
| 型号 | 小米平板 6S Pro 12.4（`24018RPACC`，`sheng`） |
| SoC | 高通 SM8550（骁龙 8 Gen 2） |
| 内存 / 存储 | 16 GB LPDDR5X / 1 TB UFS 4.0 |
| 系统 | HyperOS `OS4.0.2.0.XPYCNXM` |
| 解锁 | Bootloader 已解锁（`unlocked:yes`） |
| UFS 扇区 | 4096 B（GPT 也是 4K LBA） |

---

## 当前形态（本机已验证）

```
LUN0：userdata 833 GiB | winesp 300 MiB | winstage 10 GiB | win11 128 GiB
boot_a：kShimC 多启动（Android + Windows 菜单，53.01 MiB）
boot_b：Sharky UEFI（备用菜单，fastboot --set-active=b 可回退）
ESP：Windows Boot Manager（bcdboot 重建）
```

开机 → kShimC 菜单（8 s，默认 Android）：
- 选 **Android** → 原厂内核进 HyperOS
- 选 **Windows** → BootShim + UEFI 载荷直接进 Windows 11（跳过 Sharky 菜单）

Windows 任务管理器显示 **≈15 GB**（16 GB 静态表/动态识别生效）。

---

## 版本对齐

| 项 | 值 |
|---|---|
| 上游基线 | **v1.1.16**（屏幕自动旋转） |
| 官方 12 GB UEFI | `12b5e47720ba26eb12298c617e34ea50e410db742291a18451a1d700d52c9c6e` |
| 本仓库 16 GB 合并 | `c625ed2fdaf60faf91a8394538242f8cb8fd0127c2d5dfe96fded2a8043e39e9`（794,624 B） |
| kShimC 最终镜像 | `ecefb2b94522890bd4fd12f58ad63be12001e97071d3f3f607de22c79181c6e0`（53.01 MiB） |

---

## 目录

```
docs/      00 总索引；01-13 分步文档（13 为待提交上游的 issue 草稿）
scripts/   Windows 上可直接跑的脚本（GPT、16GB 合并、切槽 .bat）
patches/   0001/0002 16GB 合并补丁、0003 跳过 Sharky 菜单补丁
```

---

## 已知坑（都是实测踩到的）

| 现象 | 根因 | 处理 |
|---|---|---|
| WinPE 蓝屏 `0xc0000185` | UEFI `ScsiDiskDxe` 单次读 600+ MiB `boot.wim` 时 bounce buffer 溢出 | 升级到 **v1.1.0+** |
| 中文 zh-CN WinPE 找不到系统盘 | `diskpart list disk` 首列是「磁盘」，脚本按 `Disk` 匹配失败 | v1.1.0 已修；或换 en-US ISO |
| 安装完重启却回到安卓 | UEFI 是 `fastboot boot` 临时加载的 | 写进 boot 槽，或改用 kShimC（12） |
| 首次登录提示密码已过期 | unattend 里空密码 | `Shift×5` → SYSTEM cmd → `net user sheng 123456` |
| Windows 只认到 ~10.9 GB | 用了官方 12 GB 静态映射 | 16 GB 合并镜像（06） |
| 选 HyperOS 后回不到 Windows | A/B 槽被切到 A/B，ABL 只认活跃槽 | `fastboot --set-active=…`，或 kShimC（12） |
| 菜单里选 HyperOS 后所有 boot 报 `Device Error` | 旧版 UEFI 切槽写坏 LUN4 GPT | v1.1.16 已修（`10996c3c`）；仍可用 `partition:4` 备份恢复（07） |
| Wi-Fi 持续下载大文件蓝屏 `0x14B` | v1.1.9 之前 WCN7850 `RecoveryPolicy=1` | 升级 v1.1.10+，见（08） |

---

## 许可与归属

- 文档与脚本：MIT（除注明来源者）
- `patches/` 针对上游 AGPL-3.0 工程的修改，按 AGPL-3.0 分发
- 上游分发声明：**请勿转载到酷安、请勿使用国内网盘分发上游文件**
- Windows ISO 请使用微软官方镜像，本仓库不提供任何微软文件
