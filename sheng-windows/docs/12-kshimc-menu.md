# 12 · kShimC 多启动菜单改造（Android + Windows，去掉 Sharky 菜单里的 HyperOS）

> 设备：小米平板 6S Pro 12.4（sheng / SM8550）
> 目标：把开机菜单从 **Sharky Boot Menu（Windows / HyperOS）** 换成
> **kShimC 菜单（Android / Windows）**，并把 Sharky 侧改成"无菜单直接进 Windows"
> 状态：已在实机刷入验证

---

## 1. 结论

| 问题 | 答案 |
|---|---|
| kShimC 的启动顺序由什么决定 | boot 镜像内嵌的 **manifest**（不是编译期硬编码） |
| 菜单显示的文字从哪来 | manifest 里 `name` 字段（表格中 `role=UNKNOWN` 的条目） |
| UEFI 固件该怎么放 | 条目类型 `FreeExec` + flags `COPY`，搬到 `0xFFC00000`，上限 `0x400000` |
| Sharky 菜单在哪 | UEFI 源码 `Include/ShengAutoBoot.c`，硬编码两项 |
| 能不能只改二进制 | **不能**。菜单文字是烘焙字形，固件里没有明文 `Windows`/`HyperOS`，EDK2 模块还做了 LZMA 压缩 |
| 最终方案 | kShimC 菜单：`Android` + `Windows`；UEFI 侧跳过 Sharky 菜单直接加载 Windows；HyperOS 入口随之消失 |

---

## 2. kShimC 侧：镜像结构与菜单原理

### 2.1 boot_a 的分层

`boot_a` 仍是标准 **Android boot image v4**（page 4096，header 1584 字节填充到 4096），
但 `kernel` 字段不是内核，而是 **MultiBootKernelPatcher 打包 blob**：

```
entry 0   stock Android kernel   (BaseImage，ABL 继续加载 init_boot / vendor_boot / dtbo)
entry 1   第二个可执行载荷        (原方案是 Linux Image，本方案是 UEFI 固件)
entry 2   DTB                    (可选，/chosen bootargs 会被改写)
entry 3   initrd                 (可选 Blob)
entry N   Shim                   (4 MiB kShimC runtime，必须位于末位)
```

### 2.2 manifest（magic `0x464D504B`）

头部：`entry_count` / `default_entry` / `timeout_ms`，以及一个保存原厂 boot 头信息的
`base_image` 备份槽（`instructions` / `image_size` / `manifest_offset` / `manifest_size` / `shim_offset`）。

条目（56 字节 + 变长 `name`）：

| 字段 | 作用 |
|---|---|
| `offset` / `size` | payload 在 blob 内位置 |
| `type` | `Linux(1)` `FreeExec(2)` `Shim(3)` `Blob(4)` `DTB(5)` `Manifest(6)` |
| `flags` | `BASE_IMAGE(1)` `COPY(2)` `EXECUTABLE(4)` `HAS_DTB(8)` `QC_ABOOT(16)` |
| `load_address` | `COPY` 时的搬移目标 |
| `entry_offset` | 跳转入口偏移 |
| `dtb_entry` / `alignment` / `copy_size_max` | 关联 DTB / 对齐 / 目标区上限 |
| `name` | **菜单显示名** |

### 2.3 菜单生成（`vendor/kshim/src/core/main.c`）

```c
for (uint32_t i = 0; i + 1 < view->manifest->header.entry_count; ++i) {
    const MANIFEST_ENTRY *entry = view->entries[i];
    if (!(entry->flags & MF_ENTRY_FLAG_EXECUTABLE)) continue;   // 只列可执行条目
    memcpy(labels[count], entry->name, n);                      // 名字取自 manifest
    ...
}
```

- `is_executable_type()` 把 `LINUX` / `FREE_EXEC` / `SHIM` 都视为可启动目标
- `CONFIG_KSHIM_MENU_SINGLE_LINUX=y` 只减少固定行（隐藏 internal / TF），不影响 manifest 条目
- `KSHIM_MENU_ROLE_UNKNOWN` 的条目同样进入候选数组

### 2.4 启动执行路径（`main.c:1331`）

```c
if (entry->flags & MF_ENTRY_FLAG_COPY) {
    uint64_t source_address = linux_base + entry->offset;
    memmove((void *)entry->load_address, (const void *)source_address, entry->size);
    sync_image_cache(entry->load_address, entry->size);
    prepare_boot();
    if (entry->type == MF_ENTRY_TYPE_LINUX)
        arm64_boot_linux(entry->load_address, selected_device_tree, entry->entry_offset);
    arm64_boot_image(entry->load_address + entry->entry_offset, selected_device_tree, ...);
}
```

`FreeExec + COPY` 的条目被搬到 `load_address` 后以设备树指针作为 x0 跳转 —— 与
`uefi_boot.c` 里内嵌 UEFI 固件的交接方式一致。项目约定的地址：

```
CONFIG_KSHIM_UEFI_LOAD_ADDRESS = 0xFFC00000
CONFIG_KSHIM_UEFI_MAX_SIZE     = 0x400000
```

### 2.5 打包配置（MultiBootKernelPatcher INI）

最终使用的配置：

```ini
[Pack]
Shim = sheng-runtime-windows.bin
Output = packed.bin
Default = Image-00
Timeout = 8000

[Image-00]
Name = Android
Path = stock-kernel.raw
Type = Linux
BaseImage = true
Align = 21

[Image-01]
Name = Windows
Path = uefi-payload-bootshim.bin
Type = FreeExec
CopyTo = 0xFFC00000
CopySizeMax = 0x400000
EntryOffset = 0
Align = 21

[Manifest]
Type = Manifest
```

生成结果：

```
0  Linux     BASE_IMAGE,EXECUTABLE   size=46676480   Android
1  FreeExec  COPY,EXECUTABLE         size=3145920    Windows
2  Shim      EXECUTABLE              size=4194304    Attached Shim
```

### 2.6 runtime 标签等长替换

预编译 runtime 的菜单标签在只读段，`Linux` 与 `Android` 相邻：

```
0x0CF128 (848168): "Linux\0\0\0"     ← 8 字节槽位
0x0CF130 (848176): "Android\0"
```

`Windows\0` 也是 8 字节，可以原地替换，不涉及指针/重定位，也不需要交叉编译：

```python
rt[848168:848176] = b'Windows\x00'
```

---

## 3. Sharky UEFI 侧：为什么只能重编

镜像结构：`UEFI-sheng.img` = header 4096 + `gzip(BootShim.bin(192) + SILICIUM_UEFI.fd) + sheng.dtb(140142)`。

> 这是**多成员 gzip**：`gzip.decompress()` 会因尾部 DTB 报 `BadGzipFile`，
> 必须用 `zlib.decompressobj(16 + zlib.MAX_WBITS)`，`unused_data` 才是 DTB。

菜单在 `Include/ShengAutoBoot.c`，严格两项、硬编码：

```c
/*   Strictly 2 items:
 *     0: Windows (default)
 *     1: HyperOS
 *   Vol+/Vol- toggles selection, Power/Enter confirms. */
```

对固件做完整字符串扫描：`Windows` / `Android` / `Sharky` / `Boot Menu` 的 ASCII 与 UTF-16 命中都是 **0**；
两处 `HyperOS` 只是调试日志和内存映射区名。菜单文字走烘焙字形（`SharkyBootMenuFont.h`），
EDK2 模块 LZMA 压缩 → **只能改源码重编**。

### 3.1 跳过菜单的补丁（3 行）

在 `ShengShowBootMenu()` 的 WinPE 分支之后插入：

```c
  /* Windows-only build: the HyperOS card is removed. Skip the interactive
   * menu entirely and let the caller load Windows directly. The Android /
   * Windows choice is handled one level up by kShimC's boot menu. */
  ShengClearScreenToBlack (Gop);
  return 0;
```

之后原菜单渲染与 `for(;;)` 成为不可达代码，调用方继续走 `Paths[]` 加载 Windows EFI，
`ShengBootHyperOs()` 不可达。

补丁：`patches/0003-uefi-skip-sharky-menu.diff`（本仓库收录）。

---

## 4. 构建环境（封锁条件下的完整复现）

上游 CI 跑在 `ubuntu-24.04`，本机遇到多层封锁，用 WSL1 绕过：

### 4.1 WSL2 不可用 → WSL1

```
VirtualMachinePlatform  = DisabledWithPayloadRemoved
DISM /enable-feature    = 0x800f0806
```

WSL1 只需要 `Microsoft-Windows-Subsystem-Linux`：

```powershell
curl -o ubuntu.tar.gz https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/ubuntu-base-24.04.5-base-amd64.tar.gz
wsl --import Ubuntu-24.04 C:\wsl\ubuntu-24.04 ubuntu.tar.gz --version 1
```

WSL1 的 DNS 会被重写回不可用的 `fec0::`，需要：

```bash
printf '[network]\ngenerateResolvConf = false\n' > /etc/wsl.conf
wsl --terminate Ubuntu-24.04
printf 'nameserver 223.5.5.5\nnameserver 119.29.29.29\n' > /etc/resolv.conf
printf 'Acquire::ForceIPv4 "true";\n' > /etc/apt/apt.conf.d/99force-ipv4
```

### 4.2 github.com 被封 → codeload 组装源码树

| 主机 | 状态 |
|---|---|
| `github.com` | ❌ 连接重置 |
| `codeload.github.com` | ✅ |
| `api.github.com` | ✅ |
| `objects.githubusercontent.com` | ✅ |

`git clone --recurse-submodules` 失败（`GnuTLS recv error -110`），改用 codeload tarball 递归拼装。

### 4.3 子模块必须按父仓库锁定的 commit 取

抓分支 HEAD 会导致 `AsmMacroLib.patch` 打不上。正确做法：从父仓库 tree API 取 `mode == "160000"` 的 SHA：

```bash
GET https://api.github.com/repos/UniXNU/uefi-sheng/git/trees/sheng?recursive=1   # 过滤 mode == "160000"
```

本次锁定的子模块：

| 子模块 | SHA |
|---|---|
| `Binaries` | `a1501e0c` |
| `Common/Mu` | `b8d46c71` |
| `Common/Mu_OEM_Sample` | `b70b4b7b` |
| `Mu_Basecore` | `cfb93724` |
| `Silicium-ACPI` | `2d465ad7` |
| `openssl` | `67b5686b` |

### 4.4 stuart 子模块校验

tarball 组装的目录不是 git 仓库 → `ERROR - Invalid Git Repository at Binaries`。
逐个子模块 `git init` + `git add -A` + `commit`（含 `Mu_Basecore` 的 9 个嵌套子模块）。

### 4.5 外部工具

| 依赖 | 问题 | 解决 |
|---|---|---|
| `mu_nasm` | Linux 上需 mono | `apt install mono-devel ca-certificates-mono` |
| `Mu-Basetools` | release 资产走被封锁的 `github.com` | `api.github.com/.../releases/assets/{id}` + `Accept: application/octet-stream` 取回，本地 HTTP 托管并指向 ext_dep 的 `source`（sha256 仍校验通过） |

构建结果：`SILICIUM_UEFI.fd` 3,145,728 字节，`FVMAIN [99%Full]`，`0058 Images Verified`，`Return Code: 0x00000000`。

---

## 5. 踩坑清单

| # | 现象 | 根因 | 解决 |
|---|---|---|---|
| 1 | 菜单第二项显示 `Linux` | 预编译 runtime 标签编译进只读段，不读 manifest | 等长替换 `Linux\0\0\0` → `Windows\0` |
| 2 | 选 Windows 黑屏 | UEFI 载荷漏了 192 字节 `BootShim.bin` | `cat BootShim.bin FD > payload` |
| 3 | `gzip.decompress` 报 `BadGzipFile` | 多成员 gzip（固件 + 尾部 DTB） | `zlib.decompressobj(16+MAX_WBITS)` |
| 4 | `git apply` 打不上内核补丁 | 子模块抓了分支 HEAD | 按 tree API 的 `mode=160000` SHA 取 |
| 5 | `Invalid Git Repository at Binaries` | tarball 目录不是 git 仓库 | 逐个子模块 `git init` + commit |
| 6 | `stuart` 缺 `mu_nasm` / `Mu-Basetools` | 缺 mono；资产在被封域名 | 装 mono；API 资产端点 + 本地 HTTP |
| 7 | `build_uefi.py` 跳过更新 | `Build/` 存在即短路 | 删除 `Build/` 再构建 |
| 8 | 补丁源 `source:` 指向本地仍失败 | 端口/服务未起 | 构建前先验证 HTTP 200 |

---

## 6. 产物与校验

| 文件 | 说明 | sha256 |
|---|---|---|
| `boot_a_android_windows.img` | 53.01 MiB，刷 `boot_a` | `ecefb2b94522890bd4fd12f58ad63be12001e97071d3f3f607de22c79181c6e0` |
| `SILICIUM_UEFI_nohyperos.fd` | 3,145,728 字节 | `b4f36bc8d1c83aee296fa23008dea0f233e02907b599c50807fd3e08aad38f72` |
| `uefi-payload-new-firmware.bin` | BootShim + 新固件，3,145,920 字节 | `8a4565f0457bc48c2401a09bc861740505481233dd7bafb495e8445d0c6764f9` |
| `uefi-payload-original-firmware.bin` | 回退用 | `0c249183a0161dcfaa65126b2e9c469d30ad3a140d634d7db8bc230e158b09de` |
| `sheng-runtime-windows.bin` | 4 MiB，标签已改 | `e0c4cfc49b5bac874a44cecdbe2f3b71fc70167c926ba02435e49e69df416a4c` |
| `stock-kernel.raw` | 原厂裸 ARM64 内核 | `18054a71afae7d1cdecf025c9741ce667a748703bcfabcb9ce197191ae7dc1f3` |

---

## 7. 刷入 / 回滚

```bash
# 刷入（boot_a，192 MiB 分区）
fastboot flash boot_a boot_a_android_windows.img
fastboot reboot
```

刷入后菜单：

```
kShimC 启动菜单
  1. Android   ← 原厂内核，默认项，8 秒倒计时
  2. Windows   ← BootShim + UEFI 固件 → 直接进 Windows（跳过 Sharky 菜单）
```

回滚：

```bash
fastboot flash boot_a <官方 OS4 的 boot.img>
```

---

## 8. 与本仓库 A/B 双系统方案的关系

| | 本仓库 docs/05 的 A/B 方案 | kShimC 方案（本篇） |
|---|---|---|
| 菜单 | Sharky Boot Menu（UEFI） | kShimC（MultiBootKernelPatcher） |
| 菜单在哪 | `boot_b`（UEFI 槽） | `boot_a` 内嵌 blob |
| 切到 Android | 菜单选 HyperOS → 切 slot A | 菜单选 Android → 直接 boot 原厂内核 |
| 切回 Windows | 菜单选 Windows（同槽） | 菜单选 Windows → COPY UEFI 载荷跳转 |
| 需要 fastboot 切槽 | **需要**（进安卓后） | **不需要** |
| 代价 | 双槽，切换要电脑 | 单一 `boot_a` 镜像 54 MB，覆盖原厂内核 |

两者可以共存：kShimC 放 `boot_a`，Sharky UEFI 留在 `boot_b`，需要时
`fastboot --set-active=b` 回退到 Sharky 菜单。

> ⚠️ kShimC 里内嵌的 UEFI 是**源码重编的 DEBUG 构建**，不含本仓库的 16 GB 静态表补丁；
> 16 GB 机型靠的是上游 v1.1.x 的 SMEM 402 动态识别。如果任务管理器只看到 12 GB，
> 需要把 `UEFI-sheng-16gb-*.img` 解出的 FD 替换进 payload（改 `10_make_payload.sh` / `11_repack2.py` 的输入）。
> 另外这个 UEFI 已去掉 HyperOS 入口 → 菜单里只剩 Windows，安卓由 kShimC 负责。

---

## 9. 实机验证（2026-12-07）

| 项目 | 结果 |
|---|---|
| 菜单内容 | ✅ `Android` + `Windows` 两项，无 HyperOS |
| Android 启动 | ✅ 选中后正常进 HyperOS（原厂内核） |
| Windows 启动 | ✅ 选中后跳转 UEFI 载荷直接进 Windows（Sharky 菜单已跳过） |
| 内存 | ✅ 任务管理器仍显示 **≈15 GB**（16 GB 机型，SMEM 动态识别生效） |

结论：kShimC 方案在 16 GB / OS4.0.2.0 的 sheng 上可用，且**不需要再 fastboot 切槽**。
日常双系统用 kShimC 菜单即可；Sharky UEFI 留在 `boot_b` 作为回退入口（`fastboot --set-active=b`）。
## 9. 许可证与上游建议

- kShimC 源码：GPL-3.0；UEFI-sheng：AGPL-3.0
- 再分发二进制/源码请遵守对应许可证
- 建议把 `0003-uefi-skip-sharky-menu.diff` 提交上游 `SharkyWoA/UEFI-sheng`，
  或改成"隐藏 HyperOS 卡片但保留单卡片渲染"的正式实现（需改 `SharkyBootMenu.h` 渲染逻辑）
