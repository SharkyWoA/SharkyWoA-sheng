#!/usr/bin/env python3
"""校验 UEFI 引导镜像：头部、gzip、dtb、内存表；并对比补丁前后差异。

用法：
    python verify_uefi.py -i UEFI-sheng-12gb.img
    python verify_uefi.py -i UEFI-sheng-12gb.img -n UEFI-sheng-16gb.img
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import zlib
from pathlib import Path

ENTRY_SIZE = 72


def load(path: Path):
    b = path.read_bytes()
    if b[:8] != b"ANDROID!":
        raise SystemExit(f"{path}: not an Android boot image")
    ks = struct.unpack_from("<I", b, 8)[0]
    hdr_size = struct.unpack_from("<I", b, 20)[0]
    hdr_ver = struct.unpack_from("<I", b, 40)[0]
    kernel = b[4096:4096 + ks]
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    fd = d.decompress(kernel)
    dtb = d.unused_data
    return b, ks, hdr_size, hdr_ver, fd, dtb


def banks(fd: bytes):
    for o in range(0, len(fd) - ENTRY_SIZE, 8):
        if fd[o:o + 4] == b"DRAM":
            name = fd[o:o + 24].split(b"\x00")[0].decode("ascii", "replace")
            addr, ln = struct.unpack_from("<QQ", fd, o + 0x20)
            yield o, name, addr, ln


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", required=True, type=Path)
    ap.add_argument("-n", "--new", type=Path, default=None)
    args = ap.parse_args()

    b, ks, hdr_size, hdr_ver, fd, dtb = load(args.input)
    print(f"{args.input.name}: img={len(b)} kernel=0x{ks:X} hdr={hdr_size} ver={hdr_ver} "
          f"fd={len(fd)} dtb={len(dtb)} sha256={hashlib.sha256(b).hexdigest()}")
    for o, name, addr, ln in banks(fd):
        print(f"  {name:18s} off=0x{o:X} addr=0x{addr:X} len=0x{ln:X} end=0x{addr+ln:X} ({ln / 2**30:.2f} GiB)")

    if args.new:
        b2, ks2, hdr2, ver2, fd2, dtb2 = load(args.new)
        assert hdr2 == hdr_size and ver2 == hdr_ver, "header layout changed"
        diffs = [i for i in range(min(len(fd), len(fd2))) if fd[i] != fd2[i]]
        print(f"\n{args.new.name}: img={len(b2)} fd={len(fd2)} diffs={len(diffs)} "
              f"{[hex(x) for x in diffs]} dtb_preserved={dtb2 == dtb} sha256={hashlib.sha256(b2).hexdigest()}")
        for o, name, addr, ln in banks(fd2):
            if name == "DRAM bank 1 high":
                print(f"  {name} now ends at 0x{addr+ln:X} ({(addr+ln) / 2**30:.0f} GiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
