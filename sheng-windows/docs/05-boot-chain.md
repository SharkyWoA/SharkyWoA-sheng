# 05 · 把 UEFI 写进 boot 链（双系统菜单）

> 双系统菜单有两条路线，**本篇讲 Sharky A/B**：
> - 需要"开机直接选 Android / Windows、不用电脑切槽" → 用 [12](12-kshimc-menu.md) 的 kShimC 方案
> - 想保持上游原生 Sharky 菜单 + A/B 切槽 → 本篇
>
> 两者可共存：kShimC 放 `boot_a`，Sharky UEFI 放 `boot_b` 当回退入口。


## 原理

这套 UEFI 是设计成**放在 `boot_a` 里**的：

```
ABL → boot_a (UEFI) → Sharky Boot Menu
                       ├─ Windows（默认，5 s 倒计时）
                       │    → ESP 里的 bootmgfw.efi → Windows
                       └─ HyperOS
                            → 把全部 *_a/_b 分区的 GPT 属性切到 slot B
                            → 清 misc BCB → PSCI SYSTEM_RESET
                            → ABL 启动 boot_b = 原厂 HyperOS
```

要点：

- **UEFI 占 slot A**，HyperOS 留在 **slot B**（原厂 A/B 双槽，出厂两边都有 HyperOS）。
- 选 Windows 时，UEFI 还会顺手把 `boot_a` 的 `tries_remaining` 刷成 7、`successful` 刷成 1（`ShengRefreshActiveSlotABootAttrs`），防止 ABL 因反复重启把 slot A 判死。
- 选 HyperOS 时对 GPT 的改动是**原地**改属性 + CRC，跨所有 4K LUN，然后冷重启，不依赖 fastboot。

## 刷入

```bash
fastboot flash boot_a UEFI-sheng-16gb.img
fastboot --set-active=a
fastboot reboot
```

`boot_a` 大小 0xC000000（192 MiB），UEFI 镜像只有 772 KiB，写在前部即可，尾部残留数据不影响 ABL 解析（按 boot image 头里的 `kernel_size` 读）。

> v1.1.0 的安装器新增了 `--flash-uefi yes|no`：选 yes 时它会自动刷到**非活跃**槽位并切过去，
> 从而完整保留原厂 HyperOS。手动刷 `boot_a` 会覆盖 A 槽里的原厂内核，
> 之后安卓只能走 B 槽 —— 这是本机实际做法。

## 开机表现

- 每次上电都会先起 UEFI，出现 Project Silicium 开机图 → Sharky 菜单。
- 菜单 5 秒倒计时；按任意键停止倒计时，`音量+/-` 切换，`电源/回车` 确认。
- 菜单在 `HasWin11 || HasWinPe` 时显示；只有 WinPE 时直接进 WinPE。

## 注意：切到 HyperOS 之后

选 HyperOS 会切到 slot B 并重启，之后 **ABL 默认启动 `boot_b`**，不再进 UEFI。
要回 Windows：

```bash
# 关机后 音量减 + 电源 进 fastboot
fastboot --set-active=a
fastboot reboot
```

或者重新 `fastboot flash boot_a <UEFI>`（`set-active` 更轻）。

## 实测：菜单的"一次性"语义（2026-12-07，v1.1.16）

三轮实测（UEFI 在 slot B，安卓在 slot A）：

| 轮次 | 操作 | 结果 |
|---|---|---|
| 1 | `fastboot --set-active=b` + 重启 | 出 Sharky 菜单 → 默认 Windows ✅ |
| 2 | 菜单里选 HyperOS | 切到 slot A，**安卓正常启动**（无 fastboot 循环、GPT 未损坏）✅ |
| 3 | 再重启（不按键） | **直接进安卓，没有菜单**（活跃槽仍是 A） |

结论：**菜单里的 HyperOS 是"永久切槽"**，不是"只进一次"。
一旦进了安卓，ABL 之后只会启动 slot A；要回到菜单/Windows 必须：

```bash
fastboot --set-active=b
```

这是 Qualcomm bootctrl 的 1:1 语义（上游 commit `10996c3c` 就是在对齐它），不是 bug。
想要"进一次安卓、下次自动回菜单"，需要上游在切槽时写 `misc` BCB 的 bootonce 标记——目前没有该实现。


## 回退到纯 Android

`boot_a` 里的原厂 HyperOS 内核已被覆盖，回退需要官方 OS4 fastboot 包里的 `boot.img`：

```bash
fastboot flash boot_a boot.img      # 来自 OS4.0.2.0.XPYCNXM fastboot ROM
fastboot --set-active=a
```

如果要彻底恢复原厂分区表，再用第 02 篇的 `gpt_restore.bin`。

## 一键切槽脚本（Windows 桌面）

仓库 `scripts/` 下有两个批处理，放到 Windows 桌面双击即可：

| 脚本 | 作用 |
|---|---|
| `switch-to-android.bat`（切到安卓.bat） | 若在安卓则 `adb reboot bootloader`；等待 fastboot；`fastboot --set-active=a`；`fastboot reboot` |
| `switch-to-windows.bat`（切回Windows.bat） | 同上，改成 `--set-active=b`，重启后出 Sharky 菜单 |

脚本逻辑要点：

- 先探测当前状态（`fastboot devices` / `adb get-state`），已在 fastboot 就跳过 adb 步骤
- 等待用 `ping -n 2 127.0.0.1` 而不是 `timeout`（`timeout` 在输入被重定向时会立刻失败）
- 最多等 40 秒；超时会提示手动进 fastboot
- 结尾 `pause`，错误信息会留在窗口里

实测（2026-12-07）：从 fastboot 双击切到安卓 → 安卓正常启动；在安卓里双击切回 Windows → Sharky 菜单正常。