# Adreno 740 2.19.15.0 driver hardware metadata

The 2.19.15.0 driver publishes the sheng hardware metadata from the KMD. It keeps the 128 MiB SGVR segment and reports the effective LPDDR transfer rate as 8448 MT/s through WDDM adapter performance data. The driver also writes standard display registry values for 128 MiB and the architecture string, then publishes bounded device properties under the `4265e5c8-0794-4268-8643-97908706a91d` key.

The published properties are C510v2, TSMC 4 nm, 6 shader processors, chip ID 0x43050A01, 128 MiB reserved video memory, 8448 MT/s, Xiaomi board vendor, detected memory vendor, 64-bit width, and LPDDR5 or LPDDR5X tags from the SMBIOS record. The raw SMBIOS parser is bounded and rejects malformed records. It does not invent TDP, ROP/TMU, silicon revision, serial number, part number, or production week when the platform does not provide verified values.

CI applies `scripts/adreno740-shared-memory.patch`, `scripts/adreno740-vram-test.patch` and `scripts/adreno740-fault-recovery.patch` in that order. The effective transfer rate is a fixed display value based on a 4224 MHz clock plan. The driver does not change clocks. CPU-Z ARM64 1.06 may display 1056 MHz and omit custom PnP fields.

## 2.19.16.0 fault recovery test build

The hardware metadata stays unchanged. A confirmed SMMU translation fault with a GPU hang interrupt now blocks further submissions until recovery. The driver preserves the first fault snapshot and records the last submit PID for the matching hardware ASID and page table. That PID is a diagnostic hint and may have submitted multiple commands.

Buffer retirement snapshots the last fence on each mapped address space's rings. A newer completed fence on a separate ring no longer hides an older pending reference. Run `python3 tests/replay_adreno_fault.py drivers/adreno740/kmd clang --sanitize` after applying the patches to test the wait and hangcheck policies offline. This test does not identify the origin of a bad GPU address or exercise hardware resets.

## 2.19.18.0 GPU recovery and upstream display changes

This build pairs KMD 8341675 with the matching D3D11, D3D12 and Mesa updates for DPU9 UBWC 4.0. It keeps the 128 MiB reservation, 8448 MT/s reporting and OpenCL 1.0.8. Presentation checks all producer rings in the current recovery epoch and defers frames with unpublished writes. CPU copies skip compressed surfaces.

The first CP error interrupt can contain the only live SMMU translation fault. The driver latches it before clearing the status and recovers after releasing the submission locks. The log records a best-effort mapping lookup using the hardware page table and fault address. A busy lookup is inconclusive.

GPU address changes and VidMm mapping updates now finish under the buffer lock. Close rechecks ownership after waiting. The software shrinker skips WILLNEED buffers with live GPU addresses because a shader can reference them indirectly. This can increase resident memory use. Explicit DONTNEED and Windows-managed eviction remain available.

## 2.19.19.0 VidMm integration

This build uses upstream KMD `6bac177` for VidMm residency and eviction. The fork retains fault logging and cross-ring waits, the 128 MiB reservation and the 8448 MT/s display value. CI runs the driver's `tests/test_vidmm.py` after applying all three patches to check remapping, rollback and fence ordering alongside the fault replay.

## 2.19.20.0 login regression mitigation (v1.9.5)

Restore the pre-merge KMD base `83416750` and its matching recovery patch while keeping the other component updates. The higher INF version supersedes 2.19.19.0. Verify PIN sign-in, desktop composition, lock and resume on hardware. A crash dump is still needed to attribute the reported APC_INDEX_MISMATCH.
