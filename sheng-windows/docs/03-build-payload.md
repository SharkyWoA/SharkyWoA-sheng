# 03 · 从官方 ISO 生成 `winstage` 启动镜像

`winstage` 是一个 **4 KiB 扇区的 FAT32 镜像**（UFS 4.0 LUN0 的物理扇区是 4096 B），内容就是一张 Windows 安装 U 盘：
`boot/`、`efi/`、`bootmgr.efi`、`sources/boot.wim`（已注入 WinPE 自动脚本）、`sources/install*.swm`、驱动包等。

## 1. ISO 准备

用微软官方 **Windows 11 ARM64 en-US** ISO（本机实测：`Windows11_Client_arm64_en-us.iso`，build 26300，index 1=Home / 2=Home SL / 3=Pro）。

> 中文 zh-CN ISO 也能装，但上游 v1.0.2 的 `WinShengPeInstall.cmd` 在中文 WinPE 里
> `diskpart list disk` 首列是「磁盘」而不是 `Disk`，会找不到系统盘 —— 上游 v1.1.0 已修。

Windows 上直接双击/`Mount-DiskImage` 挂载即可，记下盘符（例如 `H:`）。

## 2. 让 `generate_payload.py` 用预挂载目录

上游脚本在非 macOS 下走 `mount -o loop`，Windows 上会失败。加一个环境变量分支：

```python
# extract_and_split_iso() 里，mount 之前
forced_root = os.environ.get("WINSHENG_ISO_ROOT")
try:
    if forced_root:
        mount_dir = Path(forced_root)
        mounted = False
    elif sys.platform == "darwin":
        ...
```

## 3. 生成 payload

```powershell
$env:WINSHENG_ISO_ROOT='H:\'
python <repo>\installer\generate_payload.py ^
  --action install --mode dual --win-gb 128 ^
  --username sheng --password= --index 3 ^
  --iso D:\...\Windows11_Client_arm64_en-us.iso ^
  --out C:\sheng-work\payload
```

它会：

1. 生成 `unattend.xml`（语言 en-US、自动登录、首登录跑 `WinShengInit.ps1`）；
2. 生成 `WinShengPeInstall.cmd` / `winpeshl.ini`（分区号按 dual：ESP=30 / STAGE=31 / WIN=32）；
3. 拷贝 `dist/{drivers,firmware,umd,umd_x86,tools}` 与 `scripts/*.ps1`；
4. 从 ISO 复制 `boot/`、`efi/`、`bootmgr.efi`、`sources/boot.wim`；
5. `wimlib split install.wim → install.swm (3500 MiB/卷)`；
6. `wimlib update boot.wim 2`，把 `WinShengPeInstall.cmd`、`winpeshl.ini`、`WinShengGptFix.exe` 注入 WinPE（index 2 = Setup PE）。

> 坑 1：`--password ""` 在 PowerShell 里会被吃掉，用 `--password=`。
> 坑 2：`wimlib info` 的中文/® 字符按 GBK 解码报错 → 给调用加 `encoding="utf-8", errors="replace"`。
> 坑 3：中文 ISO + en-US unattend 会语言不匹配，要么换 en-US ISO，要么把 unattend 改成 zh-CN
> （`InputLocale 0804:00000804`、`SystemLocale/UILanguage/UserLocale = zh-CN`）。

## 4. 构建 4K FAT32 镜像

```bash
bash scripts/build_stage.sh payload stage.raw.img 10240
```

脚本核心：

```bash
truncate -s 10240M stage.raw.img
mkfs.fat -F 32 -S 4096 -s 8 -n WINSTAGE stage.raw.img   # 4096B 扇区, 32KiB 簇
export MTOOLS_SKIP_CHECK=1
mmd -i stage.raw.img ::/sources
mcopy -i stage.raw.img -s sources/boot.wim    ::/sources/
mcopy -i stage.raw.img -s sources/install.swm ::/sources/
... 其余文件 mcopy 到根目录
```

完成后务必检查 BPB：

```python
b[:512][11:13] == b'\x00\x10'   # BytesPerSector = 4096
```

## 5. 尺寸规划

```
payload ≈ 8.2 GiB   (boot.wim 0.6 + install*.swm 7.2 + 驱动/UMD 0.4)
stage   = 10 GiB    (留 ~1.5 GiB 给 FAT 表和 WinPE 写入)
winstage 分区 = 10 GiB   → 与镜像等大，正好
```

`install.wim` 7.2 GiB > FAT32 单文件 4 GiB 上限，所以必须 `wimlib split`（3 卷）。

## 6. 校验

```bash
mcopy -i stage.raw.img ::/sources/boot.wim /tmp/chk.wim
md5sum /tmp/chk.wim payload/sources/boot.wim
```

实测两者一致后再刷写，能避免「刷完才发现镜像坏」的白忙。
