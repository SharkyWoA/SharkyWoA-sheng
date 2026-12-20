#!/usr/bin/env python3
"""Prepare the SM8550Perf sources in a separate build directory.

Retain all EPSS requests, including boost rows. The cached telemetry
records the hardware response separately. Only the diagnostic build
provides the on-demand interrupt status read.
"""
import argparse
import os
from pathlib import Path
import subprocess

OLD = "            if (d > 0 && (((row >> 16) & 7U) == 1U)) continue;"
NEW = (
    "            /* Include boost-marked rows in the request range. The\n"
    "             * delivered frequency remains subject to platform limits. */"
)
MARKERS = (
    "Include boost-marked rows in the request range.",
    "Keep single-core boost rows in the software request range.",
    "SM8550 EPSS turbo rows (core_count==1) are the official top OPPs",
)
OLD_VER = "DriverVer   = 12/13/2026,2.3.3.0"
NEW_VER = "DriverVer   = 12/20/2026,2.3.6.0"


def stage_perf(root: Path, output: Path, diagnostics: bool = False) -> Path:
    output = output.resolve()
    if root.resolve() == output:
        raise ValueError("Use a separate staging directory for SM8550Perf")
    c = Path("src/SM8550Perf.c")
    inf = Path("SM8550Perf.inf")
    source = (root / c).read_text(encoding="utf-8")
    meta = (root / inf).read_text(encoding="utf-8")
    if source.count(OLD) == 1:
        source = source.replace(OLD, NEW)
    elif source.count(OLD) != 0:
        raise ValueError("Unexpected SM8550Perf sources or INF version")
    source = source.replace("best_non_turbo", "best_requestable")
    if meta.count(OLD_VER) == 1:
        meta = meta.replace(OLD_VER, NEW_VER)
    elif NEW_VER not in meta:
        raise ValueError("Unexpected SM8550Perf INF version")
    if (not any(marker in source for marker in MARKERS) or OLD in source or
            "best_non_turbo" in source or "best_requestable" not in source):
        raise ValueError("SM8550Perf source does not expose all requestable OPPs")
    (output / c.parent).mkdir(parents=True, exist_ok=True)
    (output / c).write_bytes(source.encode())
    (output / inf).write_bytes(meta.encode())
    patches = ["feedback"]
    if diagnostics:
        patches.append("diagnostics")
    for patch in patches:
        diff = Path(__file__).resolve().with_name(f"sm8550perf-{patch}.patch")
        subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--whitespace=error", diff], cwd=output,
                       env={**os.environ, "GIT_CEILING_DIRECTORIES": str(output.parent)}, check=True)
    final = (output / c).read_text(encoding="utf-8")
    version = "2.3.8.0" if diagnostics else "2.3.7.0"
    if ("#define IOCTL_PERF_GET_EPSS" not in final or
            ("#define IOCTL_PERF_SAMPLE_IRQ" in final) != diagnostics or
            OLD in final or
            "," + version not in (output / inf).read_text(encoding="utf-8")):
        raise ValueError(f"Incomplete SM8550Perf {version} build inputs")
    return output


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("drivers/SM8550Perf"))
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--diagnostics", action="store_true")
    args = ap.parse_args()
    print(stage_perf(args.root, args.output, args.diagnostics))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
