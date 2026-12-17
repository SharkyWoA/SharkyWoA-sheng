# 小米平板 6S Pro 12.4 硬件信息与频率测试

`UEFI-sheng-12gb-prime-test.img` 仅供 12 GB 版 sheng 验证 Windows 启动时的 CPU 频率识别。该镜像采用 Android Boot v4 格式，不能当作单独的 FD 或双启动补丁使用。它没有实机启动验证，也没有自动恢复功能。保留现有可启动环境和恢复手段。仅查看硬件清单无需安装镜像。

## 如何核对 Windows 报告值

在 PowerShell 中运行以下只读命令。项目中的清单脚本位于 `scripts` 目录，独立测试包中它与镜像放在一起。

```powershell
Get-CimInstance Win32_Processor | Select-Object Name,MaxClockSpeed,CurrentClockSpeed
.\Get-ShengHardware.ps1
```

`-Json` 参数可输出 JSON。`host-inventory.json` 是这次测试前的本机记录。请分别比较 `Processor`、`Cache`、`Memory` 和 `PlatformInfo`。内存厂商、配置速率等字段取决于平台协议是否能返回有效数据。固件无法确认的批次信息可能留空。存储列表中的多个条目可能属于同一块 UFS 芯片的不同逻辑单元。

## 怎样判断频率和硬件读数

| 清单字段 | 来源与用途 |
|---|---|
| `Processor.MaxClockSpeed` | Windows WMI 处理器报告值，单位 MHz。 |
| `CpuFrequency.SmbiosMaxMHz` | 固件 SMBIOS Type 4 的最高频率，取整到 MHz。 |
| `CpuFrequency.PpmMaxMHz`、`PpmCurrentMHz`、`PpmLimitMHz` | Windows 处理器电源管理接口的逐核值，最后一项对应 sheng 的 CPU 7。 |
| `CpuFrequency.PerformanceImplementation` | 本次开机 Kernel-Processor-Power 事件 55 报告的性能状态实现类型集合。`[0]` 表示这些事件均报告 None，空数组表示没有可用数据。 |
| `CpuFrequency.PrimeRequestMinMHz`、`PrimeRequestMaxMHz` | 对 SM8550Perf 的 12 次只读短采样，表示超大核请求的频率范围。`PrimeUserCapMHz` 为 0 表示用户没有设置上限。驱动不支持查询时看 `Notes`。 |
| `GpuMemory` | 从主显示设备的 WDDM 接口读取渲染能力、专用和共享内存字节数。共享值为共享额度，不代表已用显存。 |
| `Memory`、`PlatformInfo` | 分别对应 SMBIOS 内存记录和平台描述。没有可靠来源的厂商、部件号和速率可能留空。 |

在 12 GB 实机验证 `6325240` 后，SMBIOS 标称 3187 MHz，CPU 7 的 Windows PPM 报告 2925 MHz，SM8550Perf 采样中出现了 3187.2 MHz 请求，事件 55 的性能状态类型仍为 None。启动时的一次请求没有让 Windows 获得持续的性能反馈。这组数据无法确认瞬时硬件频率，也无法据此认定存在 2.92 GHz 的硬件限频。

`Cache` 的 SMBIOS Type 7 汇总共享 L3 为 8192 KiB。在这台设备上，Windows 逻辑处理器接口为八个核心分别列出一份 8192 KiB，任务管理器合计 64 MiB。显卡为集成式 Adreno 740，WDDM 可报告 0 专用显存。`Display.AdapterRAM` 是驱动提供的兼容值，和 WDDM 分段查询可能不同。

## 独立 DDR 读取测试

`UEFI-sheng-12gb-ddr-test.img` 只用于 12 GB sheng 的独立 UEFI 启动布局。它未启用 Prime 启动调频实验。固件仅在启动时读取已有的高通 SMEM 区域，查询项目 603，经长度、类型、通道数和频率表校验后，将能确认的厂商写入 SMBIOS Type 17。不会修改 DDR 时钟、电压或时序。测试版未经实机验证，没有自动回退功能。

- 在 `PlatformInfo` 查看 `DDR` 开头的两行。`MR5` 为 DRAM 厂商代码。`unavailable or unsupported` 表示未找到记录或布局不匹配。这时厂商留空。旧版安装包固定写入的 SK Hynix、8533 MT/s 和 1050 mV 无法证实实物参数。
- 频率计划中最高启用项的单位为 kHz。尚未核实控制器与数据时钟的比例，不能把这个值直接填入要求 MT/s 的 Type 17 字段。共享内存无法提供完整 SPD 时序，第三方软件的时序和部件号栏可能仍空白。
- [高通早期 DDR 驱动定义](https://github.com/Rivko/android-firmware-qti-sdm670/blob/main/boot_images/QcomPkg/Include/api/boot/ddr_drivers.h#L96)给出了项目编号。[当前构建所用 DDRDetails.h](https://github.com/UniXNU/uefi-sheng/blob/sheng/Silicon/Qualcomm/QcomPkg/Include/Protocol/DDRDetails.h)定义了 AArch64 结构。编译时检查字段偏移，设备是否提供匹配记录需要单独验证。

## 频率测试的范围

- 仅当直接启动 `\EFI\Microsoft\Boot\bootmgfw.efi` 并退出 UEFI 启动服务时，测试版才检查超大核频率表。频率表无效、最高档不匹配、已有相同或更高请求、任一超大核温度读数无效或达到 80 °C 时，跳过本次请求。
- 通过检查后，固件仅请求一次芯片已有的 3187.2 MHz 档位。该请求可能增加启动功耗和发热，持续到后续调频组件更新它。日常版、常规安装包和看门狗测试版不启用该功能。
- Windows 的 `MaxClockSpeed` 以整数 MHz 表示。对比原值和 3187 即可判断启动时请求是否影响系统报告。`CurrentClockSpeed` 可能随负载变化，数值相同也无法证明实测频率。SM8550Perf 的请求记录、SMBIOS 上限和 Windows 电源管理读数各有用途。
- 尚未实现 Windows PEP/CPPC 的动态性能反馈。仅凭静态表或启动时的一次请求，无法保证 Windows 能显示实时频率。

## 硬件描述的依据

- `Resources/sheng.dtb` 记录了三个调频域的最高档位 2016、2803.2、3187.2 MHz，以及每个 CPU 的缓存引用。`scripts/sheng_pptt.py` 根据这些引用生成 ACPI PPTT，两个小核共享的 L2 和所有核心共享的 L3 各计算一次。整颗芯片的 L1 指令和数据缓存各 288 KiB，L2 合计 3456 KiB，L3 为 8192 KiB。部分 Windows 版本可能按逻辑处理器重复计数。
- SMBIOS Type 4 描述 ARMv9 处理器，Type 7 提供缓存容量，Type 11 提供平台与外设型号，Type 17 描述板载 LPDDR5X。Windows 的设备驱动仍负责枚举实际外设。
- 在 UEFI 子模块根目录运行 `python scripts/sheng_pptt.py` 可检查表与设备树是否一致。更新设备树后，使用 `--write` 重新生成并审阅差异。
