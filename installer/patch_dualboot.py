#!/usr/bin/env python3
"""
patch_dualboot.py - Single-slot Multi-OS (edk2-msm BootShim.Dualboot) boot.img
patcher, lossless updater, unpatcher, and inspector for Xiaomi Pad 6S Pro (sheng).

Matches WinShengUefiCore.h and BootShim/BootShim.Dualboot.S bit-for-bit.
Zero external dependencies (Python 3 stdlib only).

HyperOS 4.x (Android 17) support
--------------------------------
HyperOS 4.x stock boot images use a gzip-compressed ARM64 kernel and keep a
non-empty ramdisk inside boot.img (no separate vendor_boot ramdisk).  The
in-place C patcher (tools/WinShengUefiFlash.c) intentionally only handles
uncompressed kernels with ramdisk_size == 0, so it returns PATCH_ERR_BOOT_HDR
(code 2) on HyperOS 4.x devices.  This host-side patcher now handles both:

  * gzip kernel   -> decompressed with zlib/gzip and laid out as a raw ARM64
                     Image with BootShim.Dualboot overlaid at +0x00.
  * ramdisk_size>0 -> the stock ramdisk is moved to the page-aligned offset
                     after the new (larger) kernel area and preserved
                     byte-for-byte, so Android still boots.

Usage:
  python3 patch_dualboot.py inspect <boot.img>
  python3 patch_dualboot.py patch --boot <stock_or_patched.img> --shim <BootShim.Dualboot.bin> --fd <SILICIUM_UEFI.fd> --out <boot_dualboot.img>
  python3 patch_dualboot.py unpatch --boot <boot_dualboot.img> --out <boot_stock.img> [--original <stock boot.img>]
  python3 patch_dualboot.py --self-test [--shim <BootShim.Dualboot.bin>]
"""
from __future__ import annotations

import argparse
import gzip
import struct
import sys
import zlib
from pathlib import Path

SECTOR_SIZE = 4096
ALIGN_2M = 2 * 1024 * 1024
ANDROID_MAGIC = b"ANDROID!"
ARM64_MAGIC = b"ARM\x64"
DUALBOOT_SIG = b"EDK2-MSM"
EXT_SIG = b"SHKYDB01"
UNC_SIG = b"UNCOMPRESSED_IMG"

MIN_SHIM_SIZE = 112
MAX_SHIM_SIZE = 512
MIN_FD_SIZE = 64 * 1024
MAX_FD_SIZE = 16 * 1024 * 1024
MIN_KERNEL_SIZE = 4 * 1024 * 1024
MAX_BOOT_SIZE = 128 * 1024 * 1024
# Guard against absurd/decompression-bomb gzip payloads (real HyperOS 4 kernel ~46 MiB).
MAX_DECOMPRESSED_KERNEL = 96 * 1024 * 1024

GZIP_MAGIC = b"\x1f\x8b"
LZ4_MAGIC = b"\x02\x21\x4c\x18"
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


def align_up(v: int, a: int) -> int:
    return (v + (a - 1)) & ~(a - 1)


def kernel_compression(kbase: bytes) -> str:
    if kbase[:2] == GZIP_MAGIC:
        return "gzip"
    if kbase[:4] == LZ4_MAGIC:
        return "lz4"
    if kbase[:4] == ZSTD_MAGIC:
        return "zstd"
    return "none"


def validate_shim(shim: bytes) -> tuple[int, int]:
    if not (MIN_SHIM_SIZE <= len(shim) <= MAX_SHIM_SIZE) or (len(shim) % 4) != 0:
        raise ValueError(f"Invalid BootShim.Dualboot.bin size: {len(shim)} bytes")
    code0 = struct.unpack_from("<I", shim, 0x00)[0]
    if (code0 & 0xFC000000) != 0x14000000:
        raise ValueError(f"BootShim code0 is not an ARM64 B instruction: 0x{code0:08x}")
    if shim[0x38:0x3C] != ARM64_MAGIC:
        raise ValueError("BootShim missing ARM64 magic at +0x38")
    if shim[0x40:0x48] != DUALBOOT_SIG:
        raise ValueError("BootShim missing EDK2-MSM signature at +0x40")
    if shim[0x60:0x68] != EXT_SIG:
        raise ValueError("BootShim missing SHKYDB01 extended metadata signature at +0x60")
    fd_base, fd_size = struct.unpack_from("<QQ", shim, 0x20)
    if fd_base == 0 or not (MIN_FD_SIZE <= fd_size <= MAX_FD_SIZE):
        raise ValueError(f"BootShim invalid FD_BASE=0x{fd_base:x} FD_SIZE=0x{fd_size:x}")
    return fd_base, fd_size


def ramdisk_offset(header: bytes) -> int:
    ksz, rsz = struct.unpack_from("<II", header, 8)
    if rsz == 0:
        return 0
    return align_up(SECTOR_SIZE + align_up(ksz, SECTOR_SIZE), SECTOR_SIZE)


def inspect_boot_bytes(data: bytes) -> dict:
    if len(data) < 2 * SECTOR_SIZE or data[:8] != ANDROID_MAGIC:
        return {"kind": "unknown", "reason": "missing ANDROID! magic or too short"}
    ksz, rsz = struct.unpack_from("<II", data, 8)
    hdr_sz = struct.unpack_from("<I", data, 20)[0]
    hdr_ver = struct.unpack_from("<I", data, 40)[0]
    sig_sz = struct.unpack_from("<I", data, 44)[0]
    kbase = data[SECTOR_SIZE:]
    kstart = 0x14 if kbase[:16] == UNC_SIG else 0
    comp = kernel_compression(kbase)
    info = {
        "header_version": hdr_ver,
        "header_size": hdr_sz,
        "kernel_size": ksz,
        "ramdisk_size": rsz,
        "ramdisk_offset": ramdisk_offset(data[:SECTOR_SIZE]),
        "signature_size": sig_sz,
        "kernel_compression": comp,
        "uncompressed_img_wrapper": kstart == 0x14,
    }
    if len(kbase) >= kstart + 0x68 and kbase[kstart + 0x38:kstart + 0x3C] == ARM64_MAGIC:
        info["arm64_magic"] = True
        info["code0"] = struct.unpack_from("<I", kbase, kstart + 0x00)[0]
        info["code1"] = struct.unpack_from("<I", kbase, kstart + 0x04)[0]
        info["text_offset"] = struct.unpack_from("<Q", kbase, kstart + 0x08)[0]
        info["image_size"] = struct.unpack_from("<Q", kbase, kstart + 0x10)[0]
        info["flags"] = struct.unpack_from("<Q", kbase, kstart + 0x18)[0]
        if kbase[kstart + 0x40:kstart + 0x48] == DUALBOOT_SIG:
            info["kind"] = "single-slot-dualboot"
            info["fd_base"], info["fd_size"], info["orig_kernel_aligned"] = struct.unpack_from(
                "<QQQ", kbase, kstart + 0x20
            )
            info["has_lossless_meta"] = kbase[kstart + 0x60:kstart + 0x68] == EXT_SIG
            if info["has_lossless_meta"]:
                info["orig_image_size"], info["orig_code01"], info["orig_raw_pe"] = struct.unpack_from(
                    "<QQQ", kbase, kstart + 0x48
                )
            return info
    if hdr_ver == 4 and rsz == 0 and 65536 <= ksz < MIN_KERNEL_SIZE:
        info["kind"] = "legacy-uefi"
    elif comp == "gzip" or ksz >= MIN_KERNEL_SIZE:
        info["kind"] = "stock-hyperos"
    else:
        info["kind"] = "unknown"
    return info


def patch_boot_bytes(boot_data: bytes, shim: bytes, uefi_fd: bytes, part_bytes: int = 192 * 1024 * 1024) -> tuple[bytes, bool]:
    if len(boot_data) < 2 * SECTOR_SIZE or boot_data[:8] != ANDROID_MAGIC:
        raise ValueError("Input is not a valid Android Boot Image")
    cur_ksz, rsz = struct.unpack_from("<II", boot_data, 8)
    hdr_sz = struct.unpack_from("<I", boot_data, 20)[0]
    hdr_ver = struct.unpack_from("<I", boot_data, 40)[0]
    # HyperOS 4.x keeps a non-empty ramdisk inside boot.img: allow rsz > 0.
    if hdr_ver != 4 or not (1580 <= hdr_sz <= SECTOR_SIZE):
        raise ValueError(f"Unsupported Android Boot Image header: ver={hdr_ver} rsz={rsz} hdr_sz={hdr_sz}")
    if SECTOR_SIZE + cur_ksz > len(boot_data):
        raise ValueError(f"Invalid or truncated kernel payload: cur_ksz={cur_ksz}, file_len={len(boot_data)}")

    fd_base, _ = validate_shim(shim)
    if not (MIN_FD_SIZE <= len(uefi_fd) <= MAX_FD_SIZE):
        raise ValueError(f"Invalid SILICIUM_UEFI.fd size: {len(uefi_fd)} bytes")
    aligned_fd = align_up(len(uefi_fd), SECTOR_SIZE)

    kbase_raw = boot_data[SECTOR_SIZE:SECTOR_SIZE + cur_ksz]
    comp = kernel_compression(kbase_raw)
    if comp == "gzip":
        try:
            kbase = gzip.decompress(kbase_raw)
        except (OSError, zlib.error) as exc:
            raise ValueError(f"Corrupt gzip HyperOS kernel (kernel_size={cur_ksz}): {exc}") from exc
        if len(kbase) > MAX_DECOMPRESSED_KERNEL:
            raise ValueError(f"Decompressed kernel too large: {len(kbase)} bytes")
    elif comp in ("lz4", "zstd"):
        raise ValueError(f"Kernel payload is compressed with {comp}; only gzip (HyperOS 4.x) and raw ARM64 are supported")
    else:
        kbase = kbase_raw
        if cur_ksz < MIN_KERNEL_SIZE:
            raise ValueError(f"Invalid kernel payload: cur_ksz={cur_ksz}")
    if len(kbase) < MIN_KERNEL_SIZE:
        raise ValueError(f"Kernel payload too small: {len(kbase)} bytes")

    # Preserve the in-boot ramdisk (HyperOS 4.x: ramdisk_size != 0).
    rsz_off = align_up(SECTOR_SIZE + align_up(cur_ksz, SECTOR_SIZE), SECTOR_SIZE)
    ramdisk = b""
    if rsz:
        if rsz_off + rsz > len(boot_data):
            raise ValueError(f"Truncated ramdisk: offset={rsz_off} size={rsz} file_len={len(boot_data)}")
        ramdisk = boot_data[rsz_off:rsz_off + rsz]

    kstart = 0x14 if kbase[:16] == UNC_SIG else 0
    khdr = kbase[kstart:]
    if len(khdr) < 0x68 or khdr[0x38:0x3C] != ARM64_MAGIC:
        raise ValueError("Kernel payload is not a valid ARM64 Linux Image (missing ARMd magic at +0x38)")

    if khdr[0x40:0x48] == DUALBOOT_SIG:
        was_update = True
        patched_branch = struct.unpack_from("<I", khdr, 0x04)[0]
        if (patched_branch & 0xFC000000) != 0x14000000:
            raise ValueError(f"Corrupt dualboot _KernelStart instruction: 0x{patched_branch:08x}")
        text_offset = struct.unpack_from("<Q", khdr, 0x08)[0]
        flags = struct.unpack_from("<Q", khdr, 0x18)[0]
        aligned_orig_k = struct.unpack_from("<Q", khdr, 0x30)[0]
        if aligned_orig_k < MIN_KERNEL_SIZE or kstart + aligned_orig_k > len(kbase):
            raise ValueError(f"Corrupt dualboot _KernelSize=0x{aligned_orig_k:x}")
        if khdr[0x60:0x68] == EXT_SIG:
            orig_img_sz, orig_c01, orig_raw_pe = struct.unpack_from("<QQQ", khdr, 0x48)
        else:
            orig_img_sz = struct.unpack_from("<Q", khdr, 0x10)[0]
            orig_c01 = 0
            orig_raw_pe = aligned_orig_k & 0xFFFFFFFF
        kernel_body = bytearray(kbase[:kstart + aligned_orig_k])
    else:
        was_update = False
        code0, code1 = struct.unpack_from("<II", khdr, 0x00)
        if (code1 & 0xFC000000) == 0x14000000:
            patched_branch = code1
        elif (code0 & 0xFC000000) == 0x14000000:
            imm26 = code0 & 0x03FFFFFF
            if imm26 == 0:
                raise ValueError("Invalid zero-offset ARM64 branch at +0x00")
            patched_branch = 0x14000000 | ((imm26 - 1) & 0x03FFFFFF)
        else:
            raise ValueError(f"Stock kernel lacks ARM64 entry branch (code0=0x{code0:08x} code1=0x{code1:08x})")
        text_offset, orig_img_sz, flags = struct.unpack_from("<QQQ", khdr, 0x08)
        orig_pe = struct.unpack_from("<I", khdr, 0x3C)[0]
        raw_k = len(kbase) - kstart
        orig_c01 = code0 | (code1 << 32)
        orig_raw_pe = raw_k | (orig_pe << 32)
        aligned_orig_k = align_up(raw_k, SECTOR_SIZE)
        kernel_body = bytearray(kbase)
        if aligned_orig_k > raw_k:
            kernel_body.extend(b"\x00" * (aligned_orig_k - raw_k))

    new_ksz = kstart + aligned_orig_k + aligned_fd
    total_bytes = SECTOR_SIZE + align_up(new_ksz, SECTOR_SIZE)
    if total_bytes > MAX_BOOT_SIZE or (part_bytes > 0 and total_bytes + len(ramdisk) > part_bytes):
        raise ValueError(
            f"Patched boot image (kernel {total_bytes} B + ramdisk {len(ramdisk)} B) exceeds limit ({part_bytes} B)"
        )

    needed_img_sz = max(orig_img_sz, aligned_orig_k + aligned_fd)
    patched_img_sz = align_up(needed_img_sz, ALIGN_2M)

    kernel_body[kstart:kstart + len(shim)] = shim
    struct.pack_into("<I", kernel_body, kstart + 0x04, patched_branch)
    struct.pack_into("<Q", kernel_body, kstart + 0x08, text_offset)
    struct.pack_into("<Q", kernel_body, kstart + 0x10, patched_img_sz)
    struct.pack_into("<Q", kernel_body, kstart + 0x18, flags)
    struct.pack_into("<Q", kernel_body, kstart + 0x20, fd_base)
    struct.pack_into("<Q", kernel_body, kstart + 0x28, aligned_fd)
    struct.pack_into("<Q", kernel_body, kstart + 0x30, aligned_orig_k)
    struct.pack_into("<Q", kernel_body, kstart + 0x48, orig_img_sz)
    struct.pack_into("<Q", kernel_body, kstart + 0x50, orig_c01)
    struct.pack_into("<Q", kernel_body, kstart + 0x58, orig_raw_pe)

    if kstart == 0x14:
        struct.pack_into("<I", kernel_body, 0x10, aligned_orig_k + aligned_fd)

    out_hdr = bytearray(boot_data[:SECTOR_SIZE])
    struct.pack_into("<I", out_hdr, 8, new_ksz)
    struct.pack_into("<I", out_hdr, 44, 0)  # Clear stale AVB boot signature size

    fd_padded = uefi_fd + b"\x00" * (aligned_fd - len(uefi_fd))
    out = bytes(out_hdr) + bytes(kernel_body) + fd_padded
    rem = len(out) % SECTOR_SIZE
    if rem:
        out += b"\x00" * (SECTOR_SIZE - rem)
    assert len(out) == total_bytes
    # Keep the stock in-boot ramdisk right after the new (larger) kernel area.
    if ramdisk:
        out += ramdisk
    return out, was_update


def unpatch_boot_bytes(boot_data: bytes, original: bytes | None = None) -> bytes:
    info = inspect_boot_bytes(boot_data)
    if info.get("kind") != "single-slot-dualboot":
        raise ValueError(f"Input is not a single-slot dualboot image (kind={info.get('kind')})")
    if original is not None:
        if original[:8] != ANDROID_MAGIC:
            raise ValueError("--original is not an Android Boot Image")
        return bytes(original)
    if not info.get("has_lossless_meta"):
        raise ValueError("Image lacks SHKYDB01 lossless metadata; cannot unpatch automatically")

    kstart = 0x14 if info["uncompressed_img_wrapper"] else 0
    orig_raw_k = info["orig_raw_pe"] & 0xFFFFFFFF
    orig_pe = (info["orig_raw_pe"] >> 32) & 0xFFFFFFFF
    orig_code0 = info["orig_code01"] & 0xFFFFFFFF
    orig_code1 = (info["orig_code01"] >> 32) & 0xFFFFFFFF
    orig_img_sz = info["orig_image_size"]

    out_hdr = bytearray(boot_data[:SECTOR_SIZE])
    struct.pack_into("<I", out_hdr, 8, kstart + orig_raw_k)
    struct.pack_into("<I", out_hdr, 44, 0)

    kernel = bytearray(boot_data[SECTOR_SIZE:SECTOR_SIZE + kstart + orig_raw_k])
    struct.pack_into("<II", kernel, kstart + 0x00, orig_code0, orig_code1)
    struct.pack_into("<Q", kernel, kstart + 0x10, orig_img_sz)
    struct.pack_into("<QQQ", kernel, kstart + 0x20, 0, 0, 0)
    struct.pack_into("<I", kernel, kstart + 0x3C, orig_pe)
    # Clear dualboot signature & metadata bytes so classifier recognizes stock HyperOS
    kernel[kstart + 0x40:kstart + 0x68] = b"\x00" * 0x28
    if kstart == 0x14:
        struct.pack_into("<I", kernel, 0x10, orig_raw_k)

    out = bytes(out_hdr) + bytes(kernel)
    rem = len(out) % SECTOR_SIZE
    if rem:
        out += b"\x00" * (SECTOR_SIZE - rem)
    return out


def run_self_test(shim_path: Path | None) -> None:
    if shim_path and shim_path.is_file():
        shim = shim_path.read_bytes()
    else:
        shim = bytearray(400)
        struct.pack_into("<IIQQQQQQ4sI8sQQQ8s", shim, 0,
                         0x1400001A, 0x14800000, 0, 0x0BADFACE, 0xA,
                         0xA7100000, 0x00300000, 0xDEADBEEF, ARM64_MAGIC, 0,
                         DUALBOOT_SIG, 0, 0, 0, EXT_SIG)
        shim = bytes(shim)

    # Synthetic exact clone of real Xiaomi Pad 6S Pro (sheng) HyperOS boot_b v4 header & kernel header
    raw_k = 5 * 1024 * 1024 + 123  # Unaligned raw size to stress 4K alignment!
    hdr = bytearray(SECTOR_SIZE)
    struct.pack_into("<8sIIII", hdr, 0, ANDROID_MAGIC, raw_k, 0, 0, 1584)
    struct.pack_into("<I", hdr, 40, 4)
    k = bytearray(align_up(raw_k, SECTOR_SIZE))
    struct.pack_into("<IIQQQ", k, 0, 0xFA405A4D, 0x14A1FFFF, 0, 0x2E00000, 0xA)
    k[0x38:0x3C] = ARM64_MAGIC
    struct.pack_into("<I", k, 0x3C, 0x40)
    k[0x40:0x44] = b"PE\x00\x00"
    k[0x1000:0x1010] = b"HYPEROS_CODE_OK!"
    k[raw_k - 16:raw_k] = b"HYPEROS_TAIL_OK!"
    stock_boot = bytes(hdr) + bytes(k)

    fd_v1 = b"UEFI_FD_V1_" + (b"\xA5" * (0x300000 - 11))
    fd_v2 = b"UEFI_FD_V2_" + (b"\x5A" * (0x300000 - 11))

    assert inspect_boot_bytes(stock_boot)["kind"] == "stock-hyperos"

    # 1. First-time patch stock -> dualboot v1
    db_v1, upd1 = patch_boot_bytes(stock_boot, shim, fd_v1)
    assert not upd1
    i1 = inspect_boot_bytes(db_v1)
    assert i1["kind"] == "single-slot-dualboot"
    assert i1["code1"] == 0x14A1FFFF
    assert i1["orig_image_size"] == 0x2E00000
    assert i1["image_size"] >= max(0x2E00000, align_up(raw_k, SECTOR_SIZE) + 0x300000)
    assert i1["image_size"] % ALIGN_2M == 0
    assert db_v1[SECTOR_SIZE + 0x1000:SECTOR_SIZE + 0x1010] == b"HYPEROS_CODE_OK!"
    assert db_v1[SECTOR_SIZE + raw_k - 16:SECTOR_SIZE + raw_k] == b"HYPEROS_TAIL_OK!"
    fd_off = SECTOR_SIZE + align_up(raw_k, SECTOR_SIZE)
    assert db_v1[fd_off:fd_off + 11] == b"UEFI_FD_V1_"

    # 2. Lossless update dualboot v1 -> dualboot v2
    db_v2, upd2 = patch_boot_bytes(db_v1, shim, fd_v2)
    assert upd2
    i2 = inspect_boot_bytes(db_v2)
    assert i2["kind"] == "single-slot-dualboot"
    assert i2["code1"] == 0x14A1FFFF
    assert i2["orig_image_size"] == 0x2E00000
    assert i2["orig_kernel_aligned"] == align_up(raw_k, SECTOR_SIZE)
    assert db_v2[SECTOR_SIZE + raw_k - 16:SECTOR_SIZE + raw_k] == b"HYPEROS_TAIL_OK!"
    assert db_v2[fd_off:fd_off + 11] == b"UEFI_FD_V2_"
    assert len(db_v2) == len(db_v1)

    # 3. Lossless unpatch dualboot v2 -> stock
    restored = unpatch_boot_bytes(db_v2)
    ir = inspect_boot_bytes(restored)
    assert ir["kind"] == "stock-hyperos"
    assert ir["kernel_size"] == raw_k
    assert ir["code0"] == 0xFA405A4D and ir["code1"] == 0x14A1FFFF
    assert ir["image_size"] == 0x2E00000
    assert restored[SECTOR_SIZE + raw_k - 16:SECTOR_SIZE + raw_k] == b"HYPEROS_TAIL_OK!"

    # 4. Reject lz4/zstd compressed kernels cleanly
    for magic in (LZ4_MAGIC, ZSTD_MAGIC):
        bad = bytearray(stock_boot)
        bad[SECTOR_SIZE:SECTOR_SIZE + len(magic)] = magic
        try:
            patch_boot_bytes(bytes(bad), shim, fd_v1)
            raise AssertionError("Should have rejected compressed kernel!")
        except ValueError as e:
            assert "compressed" in str(e).lower()

    # 5. HyperOS 4.x layout: gzip kernel + non-empty in-boot ramdisk
    raw_k4 = 6 * 1024 * 1024 + 777
    k4 = bytearray(raw_k4)
    struct.pack_into("<IIQQQ", k4, 0, 0xFA405A4D, 0x14A1FFFF, 0, 0x3400000, 0xA)
    k4[0x38:0x3C] = ARM64_MAGIC
    struct.pack_into("<I", k4, 0x3C, 0x40)
    k4[0x2000:0x2010] = b"HYPEROS4_CODE_OK"
    k4[raw_k4 - 16:raw_k4] = b"HYPEROS4_TAIL_OK"
    gz_k4 = gzip.compress(bytes(k4), compresslevel=6, mtime=0)
    ramdisk4 = b"RAMDISK4" + (b"\x5C" * (2 * 1024 * 1024 - 8))
    hdr4 = bytearray(SECTOR_SIZE)
    struct.pack_into("<8sIIII", hdr4, 0, ANDROID_MAGIC, len(gz_k4), len(ramdisk4), 0, 1584)
    struct.pack_into("<I", hdr4, 40, 4)
    stock4 = bytes(hdr4) + gz_k4
    stock4 += b"\x00" * (align_up(len(stock4), SECTOR_SIZE) - len(stock4))
    stock4 += ramdisk4
    i_stock4 = inspect_boot_bytes(stock4)
    assert i_stock4["kind"] == "stock-hyperos"
    assert i_stock4["kernel_compression"] == "gzip"
    assert i_stock4["ramdisk_size"] == len(ramdisk4)

    db4, upd4 = patch_boot_bytes(stock4, shim, fd_v1)
    assert not upd4
    i4 = inspect_boot_bytes(db4)
    assert i4["kind"] == "single-slot-dualboot"
    assert i4["kernel_compression"] == "none"
    assert i4["ramdisk_size"] == len(ramdisk4)
    assert i4["code1"] == 0x14A1FFFF
    assert db4[SECTOR_SIZE + 0x2000:SECTOR_SIZE + 0x2010] == b"HYPEROS4_CODE_OK"
    assert db4[SECTOR_SIZE + raw_k4 - 16:SECTOR_SIZE + raw_k4] == b"HYPEROS4_TAIL_OK"
    new_ram_off = i4["ramdisk_offset"]
    assert db4[new_ram_off:new_ram_off + len(ramdisk4)] == ramdisk4, "ramdisk must be preserved byte-for-byte"
    assert new_ram_off == align_up(SECTOR_SIZE + i4["kernel_size"], SECTOR_SIZE)

    # 6. gzip origin: unpatch without the original restores an equivalent *uncompressed*
    #    stock image (valid, but not byte-identical to the gzip original); passing the
    #    original returns it byte-for-byte.
    restored4 = unpatch_boot_bytes(db4)
    ir4 = inspect_boot_bytes(restored4)
    assert ir4["kind"] == "stock-hyperos"
    assert ir4["kernel_size"] == raw_k4
    assert ir4["kernel_compression"] == "none"
    assert ir4["code0"] == 0xFA405A4D and ir4["code1"] == 0x14A1FFFF
    assert restored4[SECTOR_SIZE + raw_k4 - 16:SECTOR_SIZE + raw_k4] == b"HYPEROS4_TAIL_OK"
    assert unpatch_boot_bytes(db4, original=stock4) == stock4

    print("[PASS] patch_dualboot.py self-test: stock -> v1 -> v2 -> unpatch + gzip reject "
          "+ HyperOS 4.x gzip/ramdisk patch ALL PASSED!")


def main() -> int:
    ap = argparse.ArgumentParser(description="Single-slot Multi-OS boot.img patcher for Xiaomi Pad 6S Pro (sheng)")
    ap.add_argument("--self-test", action="store_true", help="Run built-in round-trip self-test")
    ap.add_argument("--shim", type=Path, default=None, help="BootShim.Dualboot.bin (optional for --self-test)")
    sub = ap.add_subparsers(dest="cmd")

    p_ins = sub.add_parser("inspect", help="Inspect a boot.img file")
    p_ins.add_argument("boot", type=Path)

    p_pat = sub.add_parser("patch", help="Patch stock HyperOS boot.img or update existing dualboot boot.img")
    p_pat.add_argument("--boot", type=Path, required=True)
    p_pat.add_argument("--shim", type=Path, required=True)
    p_pat.add_argument("--fd", type=Path, required=True)
    p_pat.add_argument("--out", type=Path, required=True)

    p_unp = sub.add_parser("unpatch", help="Restore a single-slot dualboot boot.img back to stock HyperOS header")
    p_unp.add_argument("--boot", type=Path, required=True)
    p_unp.add_argument("--out", type=Path, required=True)
    p_unp.add_argument("--original", type=Path, default=None,
                       help="Original stock boot.img (required for gzip HyperOS 4.x images)")

    args = ap.parse_args()
    if args.self_test:
        run_self_test(args.shim)
        return 0
    if args.cmd == "inspect":
        info = inspect_boot_bytes(args.boot.read_bytes())
        for k, v in info.items():
            print(f"  {k}: {hex(v) if isinstance(v, int) and not isinstance(v, bool) and k not in ('header_version', 'header_size') else v}")
        return 0
    if args.cmd == "patch":
        out, was_upd = patch_boot_bytes(args.boot.read_bytes(), args.shim.read_bytes(), args.fd.read_bytes())
        args.out.write_bytes(out)
        print(f"[OK] {'Updated' if was_upd else 'Patched'} single-slot dualboot image: {args.out} ({len(out):,} bytes)")
        return 0
    if args.cmd == "unpatch":
        original = args.original.read_bytes() if args.original else None
        out = unpatch_boot_bytes(args.boot.read_bytes(), original=original)
        args.out.write_bytes(out)
        print(f"[OK] Restored stock boot image: {args.out} ({len(out):,} bytes)")
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
