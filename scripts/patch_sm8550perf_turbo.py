#!/usr/bin/env python3
"""Allow SM8550 EPSS turbo LUT rows to be used as the top OPPs on Windows.

SM8550 EPSS exposes the highest OPP of each cluster as a turbo row
(core_count == 1): Silver 2016 MHz, Gold 2803.2 MHz, Prime 3187.2 MHz.
The original SM8550Perf discover_epss_luts() skipped those rows for every
non-zero domain, which capped best_non_turbo[] at the next non-turbo bin
(1670.4 / 2707.2 / 2956.8 MHz), so 3.19 GHz was unreachable even when
prime_cap_khz was "uncapped". Include the turbo rows in the maximum OPP
selection; the existing thermal governor still limits sustained load.

Also bump the package revision to 2.3.4.0 so the fixed driver replaces the
previously installed 2.3.3.0 package during an in-place update.
"""
import argparse
from pathlib import Path

OLD = "            if (d > 0 && (((row >> 16) & 7U) == 1U)) continue;"
NEW = (
    "            /* SM8550 EPSS turbo rows (core_count==1) are the official top OPPs\n"
    "             * (Silver 2016 / Gold 2803.2 / Prime 3187.2 MHz); include them. */"
)
MARKER = "SM8550 EPSS turbo rows (core_count==1) are the official top OPPs"
OLD_VER = "DriverVer   = 12/13/2026,2.3.3.0"
NEW_VER = "DriverVer   = 12/17/2026,2.3.4.0"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("drivers/SM8550Perf"))
    args = ap.parse_args()
    root = args.root.resolve()
    src = root / "src" / "SM8550Perf.c"
    if not src.is_file():
        raise SystemExit(f"SM8550Perf source tree not found at {root}")
    text = src.read_text(encoding="utf-8").replace("\r\n", "\n")
    if MARKER in text:
        print("[patch] SM8550Perf turbo rows already included")
    else:
        if OLD not in text:
            raise SystemExit("SM8550Perf turbo-skip anchor not found")
        text = text.replace(OLD, NEW, 1)
        src.write_text(text, encoding="utf-8", newline="\n")
        print("[patch] included SM8550 EPSS turbo rows in top OPP selection")

    inf = root / "SM8550Perf.inf"
    if not inf.is_file():
        raise SystemExit(f"SM8550Perf.inf not found at {inf}")
    it = inf.read_text(encoding="utf-8").replace("\r\n", "\n")
    if NEW_VER in it:
        print("[patch] SM8550Perf.inf DriverVer already 2.3.4.0")
    else:
        if OLD_VER not in it:
            raise SystemExit("SM8550Perf.inf DriverVer anchor not found")
        it = it.replace(OLD_VER, NEW_VER, 1)
        inf.write_text(it, encoding="utf-8", newline="\n")
        print("[patch] bumped SM8550Perf.inf DriverVer to 2.3.4.0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
