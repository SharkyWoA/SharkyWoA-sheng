#!/usr/bin/env python3
"""把官方 12 GB 的 UEFI-sheng.img 静态内存表扩成 16 GB。

原理：gMemoryDescriptor 是未压缩编译进 UEFI FD 的 72 字节结构体数组，
      name[24]@+0x00, address@+0x20, length@+0x28。
      只需把 "DRAM bank 1 high" 的 length 从 0x240000000 (9 GiB) 改成
      0x340000000 (13 GiB)，高区末尾即从 0xB00000000 推到 0xC00000000。

已验证版本：v1.0.2 / v1.1.0 的 dist/UEFI-sheng-12gb.img（两者表内偏移不同，脚本按名字自动定位）。

用法：
    python patch_uefi_16gb.py -i UEFI-sheng-12gb.img -o UEFI-sheng-16gb.img
"""
from __future__ import annotations

import argparse
import struct
import zlib
from pathlib import Path

HIGH_ADDR = 0x8C0000000
OLD_LEN = 0x240000000   # 9 GiB
NEW_LEN = 0x340000000   # 13 GiB
ENTRY_SIZE = 72


def gunzip_first_member(buf: bytes) -> tuple[bytes, bytes]:
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    data = d.decompress(buf)
    return data, d.unused_data


def gzip_wrap(data: bytes) -> bytes:
    comp = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = comp.compress(data) + comp.flush()
    crc = zlib.crc32(data) & 0xFFFFFFFF
    return b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\x03" + body + struct.pack("<II", crc, len(data) & 0xFFFFFFFF)


def find_bank(fd: bytes, name: bytes) -> int:
    for o in range(0, len(fd) - ENTRY_SIZE, 8):
        if fd[o:o + len(name)] == name:
            addr, ln = struct.unpack_from("<QQ", fd, o + 0x20)
            if addr == HIGH_ADDR:
                return o
    raise SystemExit("DRAM bank 1 high entry not found (unexpected image layout)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", required=True, type=Path, help="官方 12GB UEFI 镜像")
    ap.add_argument("-o", "--output", required=True, type=Path, help="输出的 16GB 镜像")
    ap.add_argument("--high-len", type=lambda s: int(s, 0), default=NEW_LEN)
    args = ap.parse_args()

    img = args.input.read_bytes()
    if img[:8] != b"ANDROID!":
        raise SystemExit("not an Android boot image")
    kernel_size = struct.unpack_from("<I", img, 8)[0]
    kernel = img[4096:4096 + kernel_size]
    fd, dtb = gunzip_first_member(kernel)

    off = find_bank(fd, b"DRAM bank 1 high")
    addr, ln = struct.unpack_from("<QQ", fd, off + 0x20)
    print(f"found entry @0x{off:X} addr=0x{addr:X} len=0x{ln:X} ({ln / 2**30:.2f} GiB)")
    if ln != OLD_LEN:
        print(f"warning: expected 0x{OLD_LEN:X} for the 12GB image, got 0x{ln:X}")

    fd = bytearray(fd)
    struct.pack_into("<Q", fd, off + 0x28, args.high_len)

    new_kernel = gzip_wrap(bytes(fd)) + dtb
    hdr = bytearray(img[:4096])
    struct.pack_into("<I", hdr, 8, len(new_kernel))
    pad = (-len(new_kernel)) % 4096
    out = bytes(hdr) + new_kernel + b"\x00" * pad
    args.output.write_bytes(out)

    print(f"wrote {args.output} ({len(out)} bytes)")
    print(f"  DRAM bank 1 high end -> 0x{addr + args.high_len:X} ({(addr + args.high_len) / 2**30:.0f} GiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
