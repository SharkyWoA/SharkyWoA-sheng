# 11 · 日常维护流程（上游更新 → 合并 16GB → 跑官方安装器 → 提交仓库）

这是本机验证过的固定动作，上游每发一版就照做一遍。

## 0. 前置工具（放在固定位置，一次性）

```
C:\sheng-work\insttools\full\            7-Zip 完整版（7z.exe + 7z.dll，必须完整版，7za 不支持 ISO9660）
C:\sheng-work\insttools\                  wimlib-imagex.exe + libwim-15.dll（DLL 必须同目录）
D:\Users\Admin\Documents\sheng16\tools\python\   Python 3.12 embeddable
```

`install.bat` 要求 **7-Zip 完整版**（`7za.exe` 只带 7z 格式，解不出 ISO）；
要求 **wimlib-imagex.exe 同级目录有 libwim-15.dll**，否则 `wimlib info` 直接 `0xC0000135`。

获取方式（都不需要管理员）：

```powershell
# 7-Zip 完整版：用 7zr 解 7-Zip 安装器的 7z SFX
curl.exe -sSL -o 7zr.exe       https://www.7-zip.org/a/7zr.exe
curl.exe -sSL -o 7zinst.exe    https://www.7-zip.org/a/7z2501.exe
.\7zr.exe x -y -o tools\7z-full 7zinst.exe        # 7z.exe + 7z.dll
# wimlib
curl.exe -sSL -o wimlib.zip    https://wimlib.net/downloads/wimlib-1.14.4-windows-x86_64-bin.zip
```

## 1. 拉上游新版本

```powershell
# 以 v1.1.16 为例
$tag = 'v1.1.16'
curl.exe -sSL -o installer-$tag.zip `
  "https://github.com/SharkyWoA/SharkyWoA-sheng/releases/download/$tag/SharkyWoA-sheng-installer-$tag.zip"
tar -xf installer-$tag.zip -C C:\sheng-work\$tag
```

## 2. 合并 16GB 内存表

```powershell
python scripts\patch_uefi_16gb.py `
  -i C:\sheng-work\$tag\SharkyWoA-sheng\dist\UEFI-sheng-12gb.img `
  -o C:\sheng-work\$tag\UEFI-sheng-16gb-$tag.img

python scripts\verify_uefi.py `
  -i C:\sheng-work\$tag\SharkyWoA-sheng\dist\UEFI-sheng-12gb.img `
  -n C:\sheng-work\$tag\UEFI-sheng-16gb-$tag.img
```

期望：`fd differing bytes: 1 ['0xff8c']`、`dtb preserved: True`、`高区 -> 0xC00000000`。

## 2b. （可选）需要 kShimC 菜单时，重建 kShimC 镜像

如果日常用的是 kShimC 菜单（[12](12-kshimc-menu.md)），每次上游更新 UEFI 后要重打一次：

1. 用新 UEFI 解出 FD（`zlib.decompressobj` + `BootShim`）
2. 按 `docs/12` 第 3 节的补丁跳过 Sharky 菜单（或等上游合并 `0003`）
3. `10_make_payload.sh` 拼 payload → `11_repack2.py` 重打 53 MiB 的 `boot_a` 镜像
4. `fastboot flash boot_a boot_a_android_windows.img`

> 如果上游接受了 `docs/13` 的提议，这一步可以简化为直接用官方 Windows-only 构建。
## 3. 先判断：这次要不要动 UEFI

**先比 UEFI 哈希**（这是决定用哪条命令的唯一依据）：

```powershell
$old = 'C:\sheng-work\v1116\SharkyWoA-sheng\dist'
$new = 'C:\sheng-work\v1117\SharkyWoA-sheng\dist'
Get-ChildItem "$new\*.img" | ForEach-Object {
  $o = Join-Path $old $_.Name
  if (Test-Path $o) {
    $h1 = (Get-FileHash $o -Algorithm SHA256).Hash
    $h2 = (Get-FileHash $_.FullName -Algorithm SHA256).Hash
    "{0,-26} {1}" -f $_.Name, $(if ($h1 -eq $h2) { 'SAME' } else { "CHANGED  $h2" })
  }
}
```

| 判断结果 | 含义 | 用的命令 |
|---|---|---|
| **UEFI 全部 `SAME`** | 上游只改了驱动/脚本（如 v1.1.17） | `--flash-uefi no` |
| **UEFI `CHANGED` + 当前菜单是 kShimC**（`boot_a` 是 53 MiB 多启动镜像） | 驱动要更新，但**不能**让安装器写 UEFI 槽（会顶掉 kShimC） | 先按 2b 重建 kShimC，再用 `--flash-uefi no` |
| **UEFI `CHANGED` + 当前是 Sharky A/B**（`boot_b` 是 UEFI 槽） | 驱动和 UEFI 一起更新 | 默认 `auto`（原地更新现有 UEFI 槽） |

怎么判断当前是哪套菜单：**看开机菜单**——
`Android / Windows` → kShimC；`Windows / HyperOS` → Sharky A/B。

### 3.1 只更新驱动（UEFI 未变，或已用 kShimC）

```bat
set PATH=C:\sheng-work\insttools\full;C:\sheng-work\insttools;D:\Users\Admin\Documents\sheng16\tools\python;%PATH%

install.bat --update-drivers --ram 12 --flash-uefi no ^
  --iso D:\Users\Admin\Desktop\SharkyWoA-sheng\out_installer\Win11_ARM64_en-US.iso ^
  --non-interactive
```

`--flash-uefi no` 的语义：**只临时 `fastboot boot` 进 WinPE，不写任何 boot 槽**。
日志里会看到 `Booting WinSheng UEFI (UEFI-sheng-12gb.img)`——那是临时引导，WinPE 里 12 GB 映射无所谓。

### 3.2 驱动 + UEFI 一起更新（Sharky A/B 方案）

```bat
install.bat --update-drivers --ram 12 ^
  --iso D:\Users\Admin\Desktop\SharkyWoA-sheng\out_installer\Win11_ARM64_en-US.iso ^
  --uefi C:\sheng-work\$tag\UEFI-sheng-16gb-$tag.img ^
  --non-interactive
```

默认 `auto` = 进 WinPE 后**原地更新现有 UEFI 槽**（带 readback 校验），`winesp`/`winstage` 会重刷，
Windows 分区和 HyperOS 不动。

> 如果当前是 kShimC 菜单但 UEFI 变了，**不要**用 3.2：安装器写 UEFI 槽会把 `boot_a` 的 kShimC 顶掉。
> 正确顺序是：重建 kShimC（2b）→ 刷 `boot_a`（kShimC 自带新 UEFI）→ 3.1 只更新驱动。

### 3.3 两种模式共同点

1. 从 ISO 抽 `sources/boot.wim`（不拆 install.wim）
2. 注入 `WinShengPeInstall.cmd` / `winpeshl.ini` / `WinShengGptFix.exe`
   （3.2 才会额外注入 `UEFI-update.img`）
3. 构建 4K FAT32 的 `winstage`（约 1.4 GiB）→ 擦 `winesp` → 刷 `winstage`
4. `fastboot boot` 进 WinPE：离线更新 12 个驱动 + UMD + 固件 + Wi-Fi PM（3.2 再加 UEFI）
5. 自动重启回 Windows

全程约 10–15 分钟，不改 Windows 分区、不动 HyperOS。

## 4. 提交仓库

```powershell
# 更新 CHANGELOG / docs/06 版本表 / docs/08 驱动表
# 用 GitHub Git Data API 一次性提交（本机脚本 push_repo.ps1）
$env:GH_TOKEN='<fine-grained PAT>'
$env:GH_MSG="docs: sync upstream $tag"
powershell -ExecutionPolicy Bypass -File C:\sheng-work\push_repo.ps1
```

提交后立刻 **revoke** token。

## 5. 验证

| 项 | 方法 |
|---|---|
| UEFI 版本 | 开机 Sharky 菜单正常、`fastboot getvar` 正常 |
| 16GB 内存 | Windows 任务管理器 → 内存 ≈15 GB |
| 驱动版本 | 设备管理器 / `pnputil /enum-drivers` |
| 新功能 | v1.1.16 起：屏幕自动旋转；v1.1.17 起：四向旋转 + `Adreno740.sys 2.15.0.0` |

## 6. 回退

- UEFI 刷坏/启动异常：`fastboot flash partition:4 gpt_restore4_lun4.bin`（LUN4 GPT 备份），再刷回旧 UEFI 镜像
- 驱动异常：WinPE 里重跑 `WinShengPeDrivers.cmd`，或 `pnputil /delete-driver`
- 需要安卓：`fastboot --set-active=a`；回 Windows：`fastboot --set-active=b`
