#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fix_hyperos4_migration.py -- one-shot legacy 2-slot -> Single-Slot Multi-OS migration for
HyperOS 4.x (Android 17) devices whose boot.img uses a gzip-compressed kernel and an in-boot
ramdisk (upstream WinShengUefiFlash --dualboot rejects those with code=2).

It performs exactly the host-side sequence verified on real hardware:

  1. patch_dualboot.py patch  (stock boot.img -> single-slot dualboot boot.img)
  2. fastboot flash boot_a <patched>
  3. fastboot flash boot_b <UEFI bridge image>
  4. fastboot reboot        (bridge UEFI auto-migrates GPT A/B + bBootLunEn -> Sharky Boot Menu)

Example:
  python fix_hyperos4_migration.py \
      --stock-boot "boot.img" \
      --dist "dist" \
      --fastboot "C:\\platform-tools\\fastboot.exe"

Rollback (all data preserved):
  fastboot flash boot_a "<stock boot.img>"
  fastboot flash boot_b "<old legacy UEFI-sheng-12gb.img>"
  # if Android still fails: rescue GPT/misc via the rescue kit
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import patch_dualboot  # noqa: E402


def run(cmd: list[str], check: bool = True) -> int:
    print("[RUN]", " ".join(str(c) for c in cmd))
    rc = subprocess.run(cmd).returncode
    if check and rc != 0:
        raise SystemExit(f"[FAIL] command exited {rc}")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(description="HyperOS 4.x single-slot dualboot migration (host-side)")
    ap.add_argument("--stock-boot", type=Path, required=True, help="stock HyperOS boot.img (e.g. from firmware dump)")
    ap.add_argument("--dist", type=Path, required=True, help="release dist/ directory (BootShim + SILICIUM fd + UEFI image)")
    ap.add_argument("--fastboot", default="fastboot", help="fastboot executable")
    ap.add_argument("--boot-slot", default="boot_a", help="partition to receive the patched image (default boot_a)")
    ap.add_argument("--uefi-slot", default="boot_b", help="partition to receive the bridge UEFI (default boot_b)")
    ap.add_argument("--uefi-img", type=Path, default=None, help="bridge UEFI image (default <dist>/UEFI-sheng-12gb.img)")
    ap.add_argument("--ram", choices=["8", "12"], default="12", help="RAM variant for the bridge UEFI image")
    ap.add_argument("--dry-run", action="store_true", help="patch + verify only, do not flash")
    ap.add_argument("--no-reboot", action="store_true", help="do not reboot at the end")
    args = ap.parse_args()

    shim = args.dist / "BootShim.Dualboot.bin"
    fd_name = "SILICIUM_UEFI_12GB.fd" if args.ram == "12" else "SILICIUM_UEFI.fd"
    fd = args.dist / fd_name
    uefi = args.uefi_img or (args.dist / ("UEFI-sheng-12gb.img" if args.ram == "12" else "UEFI-sheng.img"))
    for p in (args.stock_boot, shim, fd, uefi):
        if not p.is_file():
            raise SystemExit(f"[FAIL] missing file: {p}")

    stock = args.stock_boot.read_bytes()
    info = patch_dualboot.inspect_boot_bytes(stock)
    print(f"[IN] stock boot: kind={info.get('kind')} kernel_compression={info.get('kernel_compression')} "
          f"kernel_size={info.get('kernel_size')} ramdisk_size={info.get('ramdisk_size')}")
    if info.get("kind") != "stock-hyperos":
        raise SystemExit("[FAIL] --stock-boot does not look like a stock HyperOS boot image")

    patched, was_update = patch_dualboot.patch_boot_bytes(stock, shim.read_bytes(), fd.read_bytes())
    out_info = patch_dualboot.inspect_boot_bytes(patched)
    print(f"[OK] patched: kind={out_info.get('kind')} kernel_size={out_info.get('kernel_size')} "
          f"ramdisk_size={out_info.get('ramdisk_size')} ramdisk_offset={out_info.get('ramdisk_offset')} "
          f"total={len(patched):,} bytes")
    if out_info.get("kind") != "single-slot-dualboot":
        raise SystemExit("[FAIL] produced image is not a single-slot dualboot image")

    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "boot_dualboot.img"
        out.write_bytes(patched)
        if args.dry_run:
            print("[DRY-RUN] patched image OK; not flashing. File:", out)
            return 0
        run([args.fastboot, "flash", args.boot_slot, str(out)])
        run([args.fastboot, "flash", args.uefi_slot, str(uefi)])
        if not args.no_reboot:
            run([args.fastboot, "reboot"])
    print("[OK] flashed. The bridge UEFI will auto-migrate to Single-Slot Multi-OS and show the Sharky Boot Menu.")
    print('[ROLLBACK] fastboot flash boot_a "<stock boot.img>" ; fastboot flash boot_b "<old UEFI-sheng-12gb.img>"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
