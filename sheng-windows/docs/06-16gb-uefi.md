# 06 · 16GB 内存映射：原理、补丁、与 v1.1.0 合并

## 1. SM8550 的 DRAM 布局

```
低区  0x00000000_80000000 .. 0x00000001_00000000   2 GiB（被各种 carveout 切）
高区  0x00000008_80000000 起                       从 34 GiB 开始的一段
```

官方 UEFI 的静态表只给 8 GB / 12 GB 两套（`SHENG_12GB_MEMORY_MAP` 宏切换）：

| SKU | `DRAM bank 1 low` | `DRAM bank 1 high` | 高区末尾 |
|---|---|---|---|
| 8 GB | `0x880000000 + 0x3B300000` | `0x8C0000000 + 0x140000000` (5 GiB) | `0xA00000000` (40 GiB) |
| 12 GB | `0x880000000 + 0x39D00000` | `0x8C0000000 + 0x240000000` (9 GiB) | `0xB00000000` (44 GiB) |
| **16 GB** | `0x880000000 + 0x39D00000` | `0x8C0000000 + 0x340000000` (13 GiB) | **`0xC00000000` (48 GiB)** |

16 GB 机型只差高区长度：`0x140000000 → 0x340000000` 这种量级的改动，作者源码注释里其实已经写了
`16 GiB (0xC00000000)`，只是没有对应的静态表分支。

## 2. 两条实现路径

### A. 源码补丁（推荐，需要作者那套 UEFI 构建容器）

`patches/0001-uefi-sheng-16gb-memory-map.patch`（针对 v1.0.2 生成）：

- `Library/MemoryMapLib/MemoryMapLib.c` 增加 `#elif defined (SHENG_16GB_MEMORY_MAP)` 分支，
  复用 12 GiB 已验证的 carveout（包含 `0xE7CB0000..0xF3800000` 保留段），只把上 bank 扩到 13 GiB；
- `scripts/build_local.sh` 支持 `SHENG_16GB_MEMORY_MAP=1`；
- CI 追加构建 `UEFI-sheng-16gb.img`。

```bash
git apply patches/0001-uefi-sheng-16gb-memory-map.patch
docker exec -e SHENG_16GB_MEMORY_MAP=1 winuefi-builder bash /winuefi/scripts/build_local.sh
```

### B. 二进制补丁（没有构建环境时的实用做法）

静态表是**未压缩**编译进 FD 的，结构体 72 字节：

```
name[24] @ +0x00 | ... | address @ +0x20 (u64) | length @ +0x28 (u64)
```

只需要把 `DRAM bank 1 high` 的 length 从 `0x240000000` 改成 `0x340000000`，一字节：

| 版本 | 表内偏移 | 长度字段 | 变化 |
|---|---|---|---|
| v1.0.2 12gb | 0xEF60 | 0xEF88 | `0x02 → 0x03` |
| v1.1.0 12gb | 0xFF60 | 0xFF88 | `0x02 → 0x03` |

```bash
python scripts/patch_uefi_16gb.py -i UEFI-sheng-12gb.img -o UEFI-sheng-16gb.img
python scripts/verify_uefi.py     -i UEFI-sheng-12gb.img -n UEFI-sheng-16gb.img
```

脚本会：解压（gzip）→ 定位条目 → 改 8 字节 → 重新 gzip → 拼回 Android Boot Image v4 → 校验 dtb 未变。

实测（v1.1.0 基线）：

```
fd differing bytes: 1 ['0xff8c']
dtb preserved: True (140142 bytes)
DRAM bank 1 high  addr=0x8C0000000 len=0x340000000 end=0xC00000000 (13.00 GiB)
sha256 4918fd7418bec71ee6c88930fcb30a3eafe6742c3d5fb78007977cac41e9266c
```

## 3. v1.1.0 的动态内存表

v1.1.0 的 UEFI 新增：

- `ShengSmemFindItem402()`：从 SMEM `0x81D00000` 的 `$TOC`/`$PRT` 分区表里读 **Item 402 = RAM partition table**；
- `ShengPrepareMemoryMapFromSmem()`：按硬件真实 RAM 段落构建 UEFI 内存描述符（带 `[MEMMAP]` 日志）。

也就是说：**它可能已经能在 16 GB 机器上自动识别出全部内存**，不必依赖静态表。
静态表退化成「SMEM 读不到时的兜底」。

因此本仓库的合并版 UEFI 是：

```
v1.1.0 官方 12gb 镜像  +  静态表兜底改成 16 GB
```

两者不冲突：动态路径正常时用 SMEM；动态失败时静态表至少也是 16 GB。

## 4. 验证内存是否真的认到

进入 Windows 后看 **任务管理器 → 性能 → 内存**：

| 显示 | 含义 |
|---|---|
| ≈15.0–15.7 GB | 16 GB 生效 |
| ≈10.9 GB | 走了 12 GB 静态表（动态 SMEM 没读到） |
| ≈8 GB | 走了 8 GB 兜底 |

也可以用 `wmic computersystem get TotalPhysicalMemory`（WinPE 里可用）。

> v1.1.17 的 UEFI 与 v1.1.16 字节相同（`12b5e477…`），16 GB 合并镜像继续用 `c625ed2f…`。
> 2026-12-07 实测：v1.1.16 UEFI + 16GB 合并镜像，Windows 任务管理器显示 **≈15 GB**；
> 官方 `install.bat --update-drivers` 升级后屏幕自动旋转生效。

## 5. 版本对照（v1.0.2 / v1.1.0 / v1.1.2 / v1.1.10）

| 上游版本 | `dist/UEFI-sheng-12gb.img` sha256 | 说明 |
|---|---|---|
| v1.0.2 | `587407f6d16c30851a5399201a575bbdc1953ad94d9e8f70bb323d5020797813` | 旧版，WinPE 会因 `0xc0000185` 起不来 |
| v1.1.0 | `7ddf35d3ace9731f24e607a497e72b115541e6be907b2c5a6281ae5fb128ab62` | 修复 ScsiDiskDxe 分片、SMEM 402 |
| v1.1.2 | `7ddf35d3…`（与 v1.1.0 **完全相同**） | 只更新驱动（QcomAudio / NanosicKeyboard），UEFI 未变 |
| v1.1.10 | `d00a49aaf9fe54d2b2d532411e68dd62f7d702046268e6ca882d51b56fc292fc` | UEFI 再次更新（含 16 GB 内存空洞、boot header v0–v2 修复）；另修 WCN7850 Wi-Fi `0x14B` |
| v1.1.16 | `12b5e47720ba26eb12298c617e34ea50e410db742291a18451a1d700d52c9c6e` | 屏幕自动旋转传感器（QcomAudio/QcomSensors）+ Adreno740 UMD 同步；UEFI 再次更新 |

对应合并后的 16 GB 镜像：

| 基线 | 合并镜像 sha256 |
|---|---|
| v1.1.0 / v1.1.2 | `4918fd7418bec71ee6c88930fcb30a3eafe6742c3d5fb78007977cac41e9266c` |
| v1.1.10 | `6d647f9e67c51b061b7e38b848e3f8096bbf3d253c64411ff2afdd677e793ecf` |
| v1.1.16 | `c625ed2fdaf60faf91a8394538242f8cb8fd0127c2d5dfe96fded2a8043e39e9` |

两者都满足：FD 内只差 1 字节（`0xFF8C`，`0x02 → 0x03`）、`sheng.dtb` 140142 字节未变、文件 790528 字节。

```
高区 0x8C0000000 + 0x340000000 -> 0xC00000000
```

