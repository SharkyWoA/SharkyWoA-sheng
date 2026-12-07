# 13 · 提交上游的 issue / PR 草稿

上游：`SharkyWoA/UEFI-sheng` —— <https://github.com/SharkyWoA/UEFI-sheng>

> 现状：本仓库的 fine-grained token 只授权了 `aa1010565143/sheng-windows`，
> 对 `SharkyWoA/UEFI-sheng` 只有读权限（`push=false`），`POST /issues` 返回
> `403 Resource not accessible by personal access token`。
> **需要你手动发**（或给 token 加上该仓库的 Issues: Write 权限后重试）。

---

## 建议的提交方式（二选一）

1. **Issue**：把下面「Issue 正文」整段贴到 New issue
2. **PR**（更受欢迎）：fork `UEFI-sheng` → 在 `Include/ShengAutoBoot.c` 加编译开关 →
   提交 PR，正文用同一段 + 附上补丁

---

## Issue 标题

```
feat(ShengAutoBoot): allow Windows-only builds (skip Sharky menu for kShimC multi-boot)
```

## Issue 正文

```markdown
## Context

On Xiaomi Pad 6S Pro 12.4 (`sheng`, SM8550, HyperOS 4 / `OS4.0.2.0.XPYCNXM`) I boot
`UEFI-sheng` as a **payload inside a kShimC multi-boot image** (`MultiBootKernelPatcher`,
`vendor/kshim`). The kShimC manifest already gives a clean 2-entry boot menu:

```
kShimC menu
  1. Android   (stock kernel, BASE_IMAGE)
  2. Windows   (FreeExec + COPY to 0xFFC00000 → BootShim + SILICIUM_UEFI.fd)
```

So the `Sharky Boot Menu` (Windows / HyperOS) appears **on top of** the kShimC menu and is
redundant — the Android/HyperOS choice is already handled one level up. Its `HyperOS` card is
also misleading in this configuration (slot semantics are managed by kShimC, not by the slot
switch path).

## Current behaviour

`Include/ShengAutoBoot.c` hardcodes exactly 2 items and enters an interactive `for(;;)` loop:

```c
/*   Strictly 2 items:
 *     0: Windows (default)
 *     1: HyperOS
 *   Vol+/Vol- toggles selection, Power/Enter confirms. */
```

There is no build flag or PCD to render fewer items, and no way to skip the menu without
patching the source (menu strings are baked glyphs — no plain-text `Windows`/`HyperOS` in the
FD, and modules are LZMA-compressed, so binary patching is not practical).

## Proposal

Add a build-time option (Kconfig / PCD / `#if`) such as `SHENG_BOOT_MENU_ITEMS` or
`SHENG_BOOT_MENU_WINDOWS_ONLY`, that either:

1. renders a **single Windows card**, or
2. skips the interactive menu entirely when only Windows is present,
   while still keeping the existing WinPE auto-boot branch (`!HasWin11 && HasWinPe`).

## Minimal patch used here (option 2)

```diff
--- a/Include/ShengAutoBoot.c
+++ b/Include/ShengAutoBoot.c
@@
   /* In automated WinPE-only staging (no Windows 11 installed yet), clear screen & boot WinPE immediately */
   if (!HasWin11 && HasWinPe) {
     ShengClearScreenToBlack (Gop);
     return 1;
   }
 
+  /* Windows-only build: the HyperOS card is removed. Skip the interactive
+   * menu entirely and let the caller load Windows directly. The Android /
+   * Windows choice is handled one level up by kShimC's boot menu. */
+  ShengClearScreenToBlack (Gop);
+  return 0;
+
   if (gST != NULL && gST->ConOut != NULL) {
     gST->ConOut->EnableCursor (gST->ConOut, FALSE);
   }
```

With that, the rest of `ShengShowBootMenu()` (rendering + `for(;;)`) becomes unreachable, the
caller continues to load Windows EFI via `Paths[]`, and `ShengBootHyperOs()` is unreachable.

## Verification (real hardware, 2026-12-07)

- `SILICIUM_UEFI.fd` 3,145,728 bytes, payload `BootShim(192) + FD`, load @ `0xFFC00000`,
  max `0x400000`; repacked into a 53.01 MiB Android boot v4 image (`boot_a`)
- Device boots kShimC menu → `Windows` → UEFI loads Windows 11 26H2 directly, **no Sharky menu**
- Device boots kShimC menu → `Android` → stock HyperOS kernel boots normally
- 16 GB RAM correctly detected (≈15 GB visible in Windows)

A configurable option would avoid carrying a local patch on every firmware update. Happy to
open a PR with the `#if` guard + Kconfig entry if you think this fits the architecture.
```

---

## 可附上的文件

- 补丁：[`patches/0003-uefi-skip-sharky-menu.diff`](../patches/0003-uefi-skip-sharky-menu.diff)
- 完整复现：见 [12](12-kshimc-menu.md)（WSL1 + codeload + 子模块锁定 SHA）

## 发完之后

- 如果上游接受，`docs/12` 里"每次升级要重编打补丁"的负担就可以去掉
- 如果上游想保留菜单只隐藏 HyperOS 卡片，则改用 `SharkyBootMenu.h` 的单卡片渲染实现
