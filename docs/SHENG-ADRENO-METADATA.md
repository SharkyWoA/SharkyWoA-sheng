# Adreno 740 2.19.13.0 driver hardware metadata

The 2.19.13.0 opt-in driver is the first package in this project that publishes the sheng hardware metadata from the KMD. It keeps the 128 MiB SGVR segment and reports the effective LPDDR transfer rate as 8448 MT/s through WDDM adapter performance data. The driver also writes standard display registry values for 128 MiB and the architecture string, then publishes bounded device properties under the `4265e5c8-0794-4268-8643-97908706a91d` key.

The published properties are C510v2, TSMC 4 nm, 6 shader processors, chip ID 0x43050A01, 128 MiB reserved video memory, 8448 MT/s, Xiaomi board vendor, Micron memory vendor, 64-bit width, and LPDDR5 or LPDDR5X tags from the SMBIOS record. The raw SMBIOS parser is bounded and rejects malformed records. It does not invent TDP, ROP/TMU, silicon revision, serial number, part number, or production week when the platform does not provide verified values.

The regular CI workflow remains unchanged. Apply `scripts/adreno740-shared-memory.patch` first, then `scripts/adreno740-vram-test.patch` to build this opt-in package. The package is signed locally as a test driver and keeps the previous driver backup.
