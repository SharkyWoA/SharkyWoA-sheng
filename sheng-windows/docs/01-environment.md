# 01 · 在 Windows 主机上搭出等价工具链

上游 `install.sh` 只支持 macOS / Linux，依赖 `python3 + wimlib-imagex + mcopy/mmd + mkfs.vfat`。
本篇记录如何**不需要管理员权限、不需要 WSL/Docker**，在 Windows 上凑齐等价环境（实测 Windows 11 / PowerShell 5.1 / 非管理员账号）。

## 1. Python（官方 embeddable 包）

```powershell
curl.exe -L -o python-embed.zip https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip
Expand-Archive python-embed.zip -DestinationPath tools\python
tools\python\python.exe -c "import sys;print(sys.version)"
```

上游脚本只用到标准库，embeddable 版够用。运行时建议加：

```powershell
$env:PYTHONUTF8='1'; $env:PYTHONIOENCODING='utf-8'
```

> 坑：`import subprocess` 用 `text=True` 读 `wimlib info` 输出时，会按系统代码页解码而抛
> `UnicodeDecodeError: 'gbk' codec can't decode byte 0xae`。给对应调用加
> `encoding="utf-8", errors="replace"`，或按上面的环境变量跑。

## 2. wimlib-imagex（Windows 官方构建）

```powershell
curl.exe -L -o wimlib.zip https://wimlib.net/downloads/wimlib-1.14.4-windows-x86_64-bin.zip
Expand-Archive wimlib.zip -DestinationPath tools\wimlib
tools\wimlib\wimlib-imagex.exe --version
```

用到的子命令：`info` / `dir` / `split` / `update`（`update` 的指令从 **stdin** 传入，不是文件参数）。

## 3. MSYS2（只为拿 mkfs.fat 与 mcopy）

MSYS2 的 base 包是 tar.xz，解压即可，无需安装器/管理员：

```powershell
curl.exe -L -o msys2-base.tar.xz https://mirrors.tuna.tsinghua.edu.cn/msys2/distrib/msys2-x86_64-latest.tar.xz
tar -xf msys2-base.tar.xz          # 得到 tools\msys64\
```

首次运行初始化（会自动建 keyring）：

```powershell
tools\msys64\usr\bin\bash.exe -lc "pacman -Syy --noconfirm"
tools\msys64\usr\bin\bash.exe -lc "pacman -S --noconfirm --needed dosfstools mingw-w64-ucrt-x86_64-mtools"
```

装好后：

| 工具 | 路径 | 说明 |
|---|---|---|
| `mkfs.fat` | `tools\msys64\usr\bin\mkfs.fat.exe` | dosfstools 4.2，支持 `-S 4096` |
| `mcopy/mmd/mdir` | `tools\msys64\ucrt64\bin\*.exe` | mtools 4.0.50（ucrt64 原生版，不是 msys 版） |

> 坑：
> - **mtools 用相对路径**。ucrt64 版是原生 Windows 程序，`C:\...` 会被当成 mtools 的盘符 `C:`。
>   脚本里 `cd` 到目标目录，用 `stage.img`、`sources/boot.wim` 这种相对路径。
> - `mdir` 对 >2 GiB 的文件会显示成负数（32 位有符号），**只是显示问题**，实际大小正确。

## 4. platform-tools

本机用的是 UotanToolbox 自带的 `fastboot/adb`（`D:\Program Files\UotanToolbox\Bin\platform-tools`）。
版本需支持 **Android Boot Image v4**（`header_version=4`）与 `partition:0` 写入。

## 5. 目录结构建议

```
C:\sheng-work\
├─ tools\           python / wimlib / msys64
├─ repo\            SharkyWoA-sheng 安装包解压（dist/ 里是驱动与 UEFI 镜像）
├─ payload\         generate_payload.py 的输出
├─ stage.raw.img    10 GiB 4K FAT32 启动盘镜像
└─ gpt_dual.bin     双系统 GPT
```

> PowerShell 5.1 读 UTF-8 无 BOM 的 .ps1/.py 会按 ANSI 解析，中文路径会乱码。
> 自写脚本请存成 **UTF-8 with BOM**，或避免在脚本里写中文路径。
