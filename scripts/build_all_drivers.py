#!/usr/bin/env python3
"""
build_all_drivers.py - Cross-compile, PE-verify, and Authenticode-sign all modular
Windows 11 ARM64 drivers for Xiaomi Pad 6S Pro (sheng, SM8550).
"""
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
KIT = (ROOT / "kit" / "SM8550Kit") if (ROOT / "kit" / "SM8550Kit" / "tools" / "win_arm64_build.py").exists() else (WORKSPACE / "SM8550Kit")
DIST = ROOT / "dist" / "drivers"
NANOSIC_BACKLIGHT_PATCH = ROOT / "drivers" / "patches" / "NanosicKeyboard-backlight.patch"

DRIVERS = [
    ("SM8550Perf",      ["src/SM8550Perf.c"], []),
    ("NovatekTouch",    ["src/NovatekTouch.c", "src/NvtTouchCore.c", "src/NvtProtocol.c", "src/GeniSpi.c"], ["hidclass.sys:HidRegisterMinidriver"]),
    ("NanosicKeyboard", ["src/NanosicKeyboard.c", "src/GeniI2c.c", "src/QcomRpmh.c", "src/Wn8030.c", "src/QcomDevAuth.c"], ["hidclass.sys:HidRegisterMinidriver"]),
    ("QcomPower",       ["src/QcomPower.c", "src/QcomSmem.c", "src/QcomGlink.c", "src/ShengBattmgr.c"], ["battc.sys:BatteryClassInitializeDevice,BatteryClassIoctl,BatteryClassStatusNotify,BatteryClassSystemControl,BatteryClassQueryWmiDataBlock,BatteryClassUnload", "wmilib.sys:WmiCompleteRequest"]),
    ("QcomWcn7850",     ["src/QcomWcn7850.c", "src/QcomRpmh.c", "src/MhiBoot.c"], []),
    ("QcomUsb",         ["src/QcomUsb.c"], []),
]

def build_driver(name, srcs, imports, source_dir, output_dir):
    cmd = [
        sys.executable, str(KIT / "tools" / "win_arm64_build.py"),
        "--name", name,
        "--include", str(source_dir / "src"),
        "--inf", str(source_dir / f"{name}.inf"),
        "--out-dir", str(output_dir),
    ]
    for src in srcs:
        cmd += ["--src", str(source_dir / src)]
    for imp in imports:
        cmd += ["--import-lib", imp]
    subprocess.check_call(cmd)


def main() -> int:
    manifest = tomllib.loads((ROOT / "components.toml").read_text())
    print(f"Building modular drivers for {manifest['board']['model']} ({manifest['board']['soc']})")
    DIST.mkdir(parents=True, exist_ok=True)
    for name, srcs, imports in DRIVERS:
        sub_dir = ROOT / "drivers" / name
        drv_dir = sub_dir if (sub_dir / "src").exists() else (WORKSPACE / name)
        output_dir = drv_dir / "out"
        if name == "NanosicKeyboard":
            # Build the parent project's changes from a copy of the pinned driver.
            with tempfile.TemporaryDirectory(prefix="sheng-nanosic-") as staging:
                source_dir = Path(staging)
                shutil.copytree(drv_dir / "src", source_dir / "src")
                shutil.copy2(drv_dir / f"{name}.inf", source_dir)
                subprocess.check_call(["git", "apply", str(NANOSIC_BACKLIGHT_PATCH)], cwd=source_dir)
                build_driver(name, srcs, imports, source_dir, output_dir)
        else:
            build_driver(name, srcs, imports, drv_dir, output_dir)
        target = DIST / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(output_dir / "pkg", target)
    print(f"\n[OK] Packaged modular drivers into {DIST}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
