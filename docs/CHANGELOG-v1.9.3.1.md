# Xiaomi Pad 6S Pro v1.9.3.1

## English

- Integrate upstream PR #72 fingerprint touch wake, pairing WinShengFpc 1.0.50.0 with ShengKeys 2.3.0.2 while retaining key chords and lid arbitration. The screen-off monitor polls at 10 Hz. Windows Hello still authenticates users. Hardware wake behavior and battery impact remain unverified.
- Apply Qualcomm-style device labels before catalog signing. Display branding uses Xiaomi and Xiaomi Pad 6S Pro. Hardware IDs, internal service names, compatibility paths, upstream attribution and licenses remain intact. Non-Qualcomm components retain their hardware vendors.
- Rebuild regular 8/12/16 GB firmware with Xiaomi BIOS manufacturer and UEFI-Xiaomi Pad 6S Pro version labels, retaining DDR inventory and 128 MiB SGVR. Updating firmware is required for BIOS labels to change.
- Project INF provider and signing certificate CN are ZnCl2-Juenfy. This is a new independent test certificate, not an official Xiaomi/Qualcomm or upstream signature. DER SHA-256 `20e5add347cb79a9c02da875fd1f183ec365316bf69519935f4fc18305deab83`. The vendor Microsoft-signed Wi-Fi package is unchanged. The installer trusts the packaged test certificate.
- Retain the QcomAudio 2.4.24.0 microphone fix at 48 kHz, with sample-rate and camera 4K experiments still reverted. Retain Adreno 2.19.17 recovery fixes, 128 MiB memory reservation, the 8448 display value and OpenCL 1.0.8 scheduling and reset handling. Update OpenCL platform branding.
- Refresh package dates or revisions so Windows can select renamed packages over older installed INFs.
- The experimental 12 GB 3.19 GHz CPU feedback firmware and companion driver are NOT automatically installed by this regular release. Existing feedback-trial users should skip the UEFI update to retain that experiment.
- ARM64 compilation and offline wake, lid and key-chord checks passed. This complete installer and 8/16 GB firmware have not received device installation testing. GPU white-screen recovery is not confirmed fixed. Back up and prepare external recovery before updating.

## 中文

- 合入上游 PR #72 的指纹触摸唤醒，配套 WinShengFpc 1.0.50.0 与 ShengKeys 2.3.0.2。保留按键组合快捷功能和合盖仲裁。现代待机下采用 10 Hz 触摸信号轮询，Windows Hello 负责身份验证。实机唤醒及耗电尚未验证。
- 项目驱动采用高通风格设备名称，非高通部件保留真实硬件厂商。显示中的 SharkyWoA 改为 Xiaomi，sheng 改为 Xiaomi Pad 6S Pro。服务内部名、ACPI/硬件 ID、目录和兼容文件名保留。公开代码仍保留上游来源及许可证。
- 固件 BIOS 厂商改为 Xiaomi，版本显示为 UEFI-Xiaomi Pad 6S Pro。包含重新构建的 8、12、16 GB 常规固件，保留 DDR 信息和 128 MiB SGVR 配置。固件标识需更新 UEFI 后生效。
- 项目驱动提供商和自签数字签名者统一为 ZnCl2-Juenfy。使用新独立测试证书，非小米或高通官方签名，非上游签名。证书 DER SHA-256 为 `20e5add347cb79a9c02da875fd1f183ec365316bf69519935f4fc18305deab83`。原厂 Microsoft 签名 Wi-Fi 包保持原样。安装器会信任包内测试证书。
- 保留音频 2.4.24.0 的麦克风修复、48 kHz 配置，继续撤销多采样率及相机 4K 实验。GPU 包延续 2.19.17 的故障恢复修复、128 MiB 显存及 8448 显示值。OpenCL 1.0.8 保留低优先级提交和故障隔离，修改平台与厂商显示。
- 为改名驱动更新包日期或版本，避免系统继续选择同版本旧包。升级时请保持指纹与按键驱动版本配套。
- 注意，12 GB 的 3.19 GHz CPU 反馈仍是独立实验固件和配套驱动，本次完整安装器不会自动部署该实验方案。已使用 CPU 反馈实验的机器要保留当前固件，可仅更新驱动并跳过 UEFI。
- ARM64 编译和离线唤醒、合盖、快捷键测试已通过。尚未完成此整包的实机安装测试，8/16 GB 固件未上机验证，GPU 白屏问题未确认根治。升级前备份，准备外部恢复设备。
