# sheng 12 GiB SGVR experiment

This opt-in test measures whether Windows includes a 128 MiB firmware reservation in DXGI DedicatedVideoMemory. It reduces the RAM available to Windows. The GPU has no new allocation path and no expected performance gain. Both boot failure and display failure are possible. Keep a boot image backup, the previous display package and an external recovery method available.

## Firmware and verification

Only `UEFI-sheng-12gb-vram-test.img` from UEFI-sheng `f6fab79` requests pages for the Windows Boot Manager path. When the entire range `[0xA40000000, 0xA48000000)` is free, UEFI reserves it and publishes an SGVR v1 ACPI record. The normal images retain their previous memory layout.

Before changing firmware, run `python scripts/check_sheng_vram.py --baseline <new-directory>` on the 12 GiB tablet. After restarting into Windows with the previous display driver, run `python scripts/check_sheng_vram.py <same-directory>`. Require exit code 0 before installing the experimental KMD. The check compares the boot time, SGVR record, Windows physical ranges and the drop in usable RAM (128 MiB with 16 MiB tolerance). For upgrades from the 1 GiB test, reuse the original baseline from before any SGVR reservation. Windows should regain 896 MiB. Keep baseline files local.

## Optional KMD 2.19.13.0 with driver metadata

Use a clean `f9ee2ff` KMD checkout. Apply the following patches from the project root in order.

```sh
git -C drivers/adreno740/kmd apply ../../../scripts/adreno740-shared-memory.patch
git -C drivers/adreno740/kmd apply ../../../scripts/adreno740-vram-test.patch
clang -Wall -Wextra -Werror drivers/adreno740/kmd/tests/test_sheng_vram_host.c -o test_sgvr
./test_sgvr
```

Follow the existing ARM64 WDK job after its patch step, adding `aux_klib.lib` to the linker inputs. The regular CI build only applies the first patch. The experimental driver checks the record and excludes overlap with Windows RAM at device start. It reports the reserved range as a second segment and publishes the bounded sheng hardware metadata described in SHENG-ADRENO-METADATA.md through QUERYSEGMENT4. All application allocation and eviction masks retain the original shared-memory path. No mapping or transfer into the reservation is implemented.

Verify the active driver, DXGI and the Windows About page independently. WMI AdapterRAM alone does not establish success. To roll back, restore the previous display driver and the original boot image, then restart and check the visible RAM.

