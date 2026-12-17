# 小米平板 6S Pro 12.4 硬件信息与频率测试

`UEFI-sheng-12gb-prime-test.img` 仅供 12 GB 版 sheng 验证 Windows 启动时的 CPU 频率识别。该镜像采用 Android Boot v4 格式，不能当作单独的 FD 或双启动补丁使用。它没有实机启动验证，也没有自动恢复功能。保留现有可启动环境和恢复手段。仅查看硬件清单无需安装镜像。

## 如何核对 Windows 报告值

在 PowerShell 中运行以下只读命令。项目中的清单脚本位于 `scripts` 目录，独立测试包中它与镜像放在一起。

```powershell
Get-CimInstance Win32_Processor | Select-Object Name,MaxClockSpeed,CurrentClockSpeed
.\Get-ShengHardware.ps1
```

`-Json` 参数可输出 JSON。`host-inventory.json` 是这次测试前的本机记录。请分别比较 `Processor`、`Cache`、`Memory` 和 `PlatformInfo`。内存厂商、配置速率等字段取决于平台协议是否能返回有效数据。固件无法确认的批次信息可能留空。存储列表中的多个条目可能属于同一块 UFS 芯片的不同逻辑单元。

## 频率测试的范围

- 仅当直接启动 `\EFI\Microsoft\Boot\bootmgfw.efi` 并退出 UEFI 启动服务时，测试版才检查超大核频率表。频率表无效、最高档不匹配、已有相同或更高请求、任一超大核温度读数无效或达到 80 °C 时，跳过本次请求。
- 通过检查后，固件仅请求一次芯片已有的 3187.2 MHz 档位。该请求可能增加启动功耗和发热，持续到后续调频组件更新它。日常版、常规安装包和看门狗测试版不启用该功能。
- Windows 的 `MaxClockSpeed` 以整数 MHz 表示。对比原值和 3187 即可判断启动时请求是否影响系统报告。`CurrentClockSpeed` 可能随负载变化，数值相同也无法证明实测频率。SM8550Perf 的请求记录、SMBIOS 上限和 Windows 电源管理读数各有用途。
- 尚未实现 Windows PEP/CPPC 的动态性能反馈。仅凭静态表或启动时的一次请求，无法保证 Windows 能显示实时频率。

## 硬件描述的依据

- `Resources/sheng.dtb` 记录了三个调频域的最高档位 2016、2803.2、3187.2 MHz，以及每个 CPU 的缓存引用。`scripts/sheng_pptt.py` 根据这些引用生成 ACPI PPTT，两个小核共享的 L2 和所有核心共享的 L3 各计算一次。整颗芯片的 L1 指令和数据缓存各 288 KiB，L2 合计 3456 KiB，L3 为 8192 KiB。部分 Windows 版本可能按逻辑处理器重复计数。
- SMBIOS Type 4 描述 ARMv9 处理器，Type 7 提供缓存容量，Type 11 提供平台与外设型号，Type 17 描述板载 LPDDR5X。Windows 的设备驱动仍负责枚举实际外设。
- 在 UEFI 子模块根目录运行 `python scripts/sheng_pptt.py` 可检查表与设备树是否一致。更新设备树后，使用 `--write` 重新生成并审阅差异。
