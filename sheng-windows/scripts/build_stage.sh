#!/usr/bin/env bash
# 在 MSYS2 里构建 4 KiB 扇区的 FAT32 winstage 镜像（对应 UFS 4.0 LUN0）。
#
# 用法：
#   bash build_stage.sh <payload目录> <输出镜像> <大小MiB>
#
# 例：
#   bash build_stage.sh payload stage.raw.img 10240
#
# 依赖：/usr/bin/mkfs.fat（dosfstools 4.2）、/ucrt64/bin/{mmd,mcopy}（mtools 4.0.50）
set -euo pipefail

PAYLOAD="$1"
IMG="$2"
SIZE_MB="${3:-10240}"

[ -d "$PAYLOAD" ] || { echo "payload dir not found: $PAYLOAD" >&2; exit 1; }
[ -x /usr/bin/mkfs.fat ] || { echo "mkfs.fat missing: pacman -S dosfstools" >&2; exit 1; }
[ -x /ucrt64/bin/mcopy.exe ] || { echo "mtools missing: pacman -S mingw-w64-ucrt-x86_64-mtools" >&2; exit 1; }

echo "[1/3] ${IMG} = ${SIZE_MB} MiB"
rm -f "$IMG"
truncate -s "${SIZE_MB}M" "$IMG"

echo "[2/3] mkfs.fat -F 32 -S 4096 -s 8"
/usr/bin/mkfs.fat -F 32 -S 4096 -s 8 -n WINSTAGE "$IMG"

export MTOOLS_SKIP_CHECK=1

echo "[3/3] copy payload"
# 注意：mtools（ucrt64 原生程序）要用相对路径，C:\... 会被当成 mtools 盘符
cd "$PAYLOAD"
/ucrt64/bin/mmd.exe -i "../${IMG}" ::/sources

for f in sources/*; do
  echo "  -> /sources/$(basename "$f")"
  /ucrt64/bin/mcopy.exe -i "../${IMG}" -s "$f" ::/sources/
done

for item in *; do
  [ "$item" = "sources" ] && continue
  echo "  -> /$item"
  /ucrt64/bin/mcopy.exe -i "../${IMG}" -s "$item" ::/
done

cd ..
echo "=== root ==="
/ucrt64/bin/mdir.exe -i "$IMG" ::/
echo "=== sources ==="
/ucrt64/bin/mdir.exe -i "$IMG" ::/sources/

# 校验 BPB：BytesPerSector 必须是 4096
python - "$IMG" <<'PY'
import sys
b = open(sys.argv[1], "rb").read(512)
bps = int.from_bytes(b[11:13], "little")
print(f"[check] BytesPerSector={bps}")
sys.exit(0 if bps == 4096 else 1)
PY

echo "STAGE_BUILD_OK"
