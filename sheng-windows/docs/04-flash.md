# 04 · 刷写顺序

顺序很重要：**先 GPT，再 stage，最后 boot UEFI**。任何一步失败都应停下，不要继续。

## 0. 前置检查

```bash
fastboot devices                 # 能看到序列号
fastboot getvar product          # sheng
fastboot getvar current-slot     # a / b
fastboot oem device-info         # unlocked: yes
```

确认 `winstage`、`winesp`、`win11` 已在新 GPT 里（第 02 篇），否则后面的分区名都不存在。

## 1. 写 GPT

```bash
fastboot flash partition:0 gpt_dual.bin
fastboot reboot bootloader       # 让 ABL 重新加载分区表
```

> `partition:0` 是 ABL 的特殊目标，写入 45056 字节的 `gpt_both0` 格式（主+备）。
> 不是普通的 `fastboot flash`，但同样是 0.2 s 级。

验证：

```bash
fastboot getvar partition-size:winesp     # 0x12C00000
fastboot getvar partition-size:winstage   # 0x280000000
fastboot getvar partition-size:win11      # 0x20000F9000
```

## 2. 写 winstage（10 GiB）

两种方式：

```bash
# A. 上游脚本：把 raw 镜像切成 448 MiB 的稀疏片逐片刷，临时磁盘占用小
python <repo>/installer/flash_raw_sparse.py --partition winstage --image stage.raw.img

# B. 自己先转成整份 sparse，再一次性刷（需要额外 9 GiB 临时空间）
python -c "from pathlib import Path;import sys;sys.path.insert(0,'<repo>/installer');import generate_payload as g;g.raw_to_android_sparse(Path('stage.raw.img'),Path('stage.simg'))"
fastboot -S 512M flash winstage stage.simg
```

实测 A 方式 19 个有数据的片，每片 `Sending 448 MiB ... 12 s`，全程约 4 分钟。

> 片尾 4 个 448 MiB 全是 0，脚本会跳过，属正常现象。

## 3. 进 WinPE 安装

```bash
fastboot boot UEFI-sheng-16gb.img
```

UEFI 会扫描所有 FAT 卷：

- 找到 `\EFI\Boot\bootaa64.efi` → `HasWinPe = TRUE`
- 找到 `\EFI\Microsoft\Boot\bootmgfw.efi` → `HasWin11 = TRUE`

只有 WinPE、没有 Windows 时，**不显示菜单**，直接进 WinPE（`ShengShowBootMenu` 里的快速分支）。

WinPE 里 `winpeshl.ini` 会跑 `X:\WinShengPeInstall.cmd`：

```
[0/6] 找 UFS 盘（diskpart list disk，容量 ≥ 50 GB）→ 找到磁盘号
[1/6] 找安装介质（各盘符下 sources\install.swm）
[2/6] format W: NTFS (win11) / S: FAT32 (winesp)
[3/6] dism /Apply-Image /ImageFile:install.swm /SWMFile:install*.swm /Index:3 /ApplyDir:W:\
[4/6] 注入 12 个驱动 + UMD + firmware、写 unattend、离线 cert/Vulkan 注册表
[5/6] bcdboot W:\Windows /s S: /f UEFI + testsigning 等 BCD 参数
[6/6] 重命名 bootaa64.efi 为 WinShengPe.efi，跑 WinShengGptFix，落盘日志，重启
```

日志在 `winstage` 根目录：`winsheng_pe_install.log`、`dism_apply.log`。

## 4. 安装完成后的第一次启动

`wpeutil reboot` 之后 ABL 会启动正常槽位 → 因为 UEFI 是 `fastboot boot` 临时加载的，**会回到 Android**。
这是预期行为，不是失败。

此时：

```bash
fastboot boot UEFI-sheng-16gb.img
```

UEFI 这次能同时找到 Win11(ESP) 与 WinPE(stage)，于是显示菜单（默认 Windows，5 s 倒计时）→ 进 Windows 首启（OOBE/specialize，可能自动重启 1~2 次）。

> 想一劳永逸：见 05 篇，把 UEFI 写进 `boot_a`。

## 5. 失败回滚

| 阶段失败 | 回滚 |
|---|---|
| GPT 写坏 | `fastboot flash partition:0 gpt_restore.bin`（第 02 篇备份） |
| stage 写坏 | 重刷 stage，不影响 Android/Windows 分区 |
| Windows 装坏 | WinPE 可重进（stage 还在），重跑安装 |
| boot_a 被覆盖 | 从官方 OS4 fastboot ROM 提取 `boot.img` 刷回 `boot_a` |
