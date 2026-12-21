"""Apply device labels to project INF files before catalog generation."""
import re
from datetime import datetime
from pathlib import Path

MODEL = 'Xiaomi Pad 6S Pro'
GPU = 'Qualcomm(R) Adreno(TM) 740'
LABELS = {
    'Adreno740': dict(Provider=MODEL, Desc=GPU, Disk=GPU + ' Driver Disk'),
    'AndroidUsb': dict(ProviderName='Xiaomi', DiskName=MODEL + ' Android USB Driver'),
    'WinShengFpc': dict(ManufacturerName='Xiaomi', DiskName=MODEL + ' Fingerprint Driver',
                        DeviceDesc='FPC1553 Fingerprint Sensor'),
    'WinShengGptGuard': dict(Mfg='Xiaomi', DiskName=MODEL + ' UFS GPT Filter',
                             SvcDesc=MODEL + ' UFS GPT Guard Filter'),
    'NanosicKeyboard': dict(ManufacturerName='Nanosic'),
    'NovatekTouch': dict(ManufacturerName='Novatek', DeviceDesc='Novatek NT36532E Touchscreen and Pen Device'),
    'M80pKeys': dict(Provider='Xiaomi'),
    'QcomAudio': {
        'MfgName': 'Qualcomm',
        'QcomAudio.DeviceDesc': 'Qualcomm(R) Aqstic(TM) Audio Adapter Device',
        'QcomAudio.SvcDesc': 'Qualcomm(R) Aqstic(TM) Audio Adapter Driver',
    },
    'QcomCpuPerf': dict(Manufacturer='Qualcomm', Description='Qualcomm(R) CPU Performance Feedback Device'),
    'QcomCamera': dict(DeviceDesc='Qualcomm(R) Spectra(TM) ISP Camera Platform Device'),
    'QcomIris': dict(Mfg='Qualcomm', DevDesc='Qualcomm(R) Iris Video Codec Device',
                     SvcDesc='Qualcomm(R) Iris Video Codec Driver'),
    'QcomPower': dict(ProviderName=MODEL, ManufacturerName='Qualcomm', DiskName=MODEL + ' Battery Driver',
                      DeviceName='Qualcomm(R) Power Management Battery Miniclass Device',
                      ServiceDesc='Qualcomm(R) Power Management Battery Miniclass Driver'),
    'ShengKeys': dict(ProviderName=MODEL, ManufacturerName='Xiaomi', DiskName=MODEL + ' Button Driver',
                      DeviceName=MODEL + ' Power and Volume Buttons', ServiceDesc=MODEL + ' Button HID Driver'),
    'QcomSensors': dict(ManufacturerName='Qualcomm', DeviceDesc='Qualcomm(R) Sensor Platform Device'),
    'QcomUsb': dict(ManufacturerName='Qualcomm', DeviceDesc='Qualcomm(R) USB Type-C Device'),
    'QcomBt7850': dict(ProviderName=MODEL, ManufacturerName='Qualcomm', DiskName=MODEL + ' Bluetooth Driver',
                       DeviceName='Qualcomm(R) Bluetooth Device', ServiceDesc='Qualcomm(R) Bluetooth UART Transport Driver'),
    'QcomWcn7850': dict(ManufacturerName='Qualcomm', DeviceDesc='Qualcomm(R) WCN7850 Wireless Connectivity Device'),
    'SM8550Perf': dict(ManufacturerName='Qualcomm', DeviceDesc='Qualcomm(R) CPU Performance and Thermal Management Device'),
}


def stage_inf(src: Path, dst: Path):
    # Preserve non-ASCII comments, BOM and line endings.
    data = src.read_bytes()
    labels = LABELS[src.stem]
    header, marker, strings = data.partition(b'[Strings]')
    if not marker:
        raise ValueError(f'Missing [Strings] in {src}')
    header, count = re.subn(rb'(?im)^(Provider[ \t]*=[ \t]*)(?:%\w+%|"ZnCl2-Juenfy")',
                            rb'\1"ZnCl2-Juenfy"', header)
    if count != 1:
        raise ValueError(f'Unexpected Provider in {src}')
    # Rank the renamed packages above the previous signed INFs. Keep
    # future upstream dates intact and only bump ties for this release.
    def version(m):
        # The v1.9.7 recovery pair already has a Dec 22 driver date.
        # Rank the upstream wake pair above it, without changing later INFs.
        recovery = {
            ('WinShengFpc', b'12/14/2026', b'1.0.50.0'): b'1.0.50.5',
            ('ShengKeys', b'12/19/2026', b'2.3.0.2'): b'2.3.1.4',
            ('WinShengFpc', b'12/21/2026', b'1.0.50.5'): b'1.0.50.6',
            ('ShengKeys', b'12/21/2026', b'2.3.1.3'): b'2.3.1.5',
        }.get((src.stem, m[2], m[3]))
        if recovery:
            return m[1] + b'12/22/2026,' + recovery
        date = datetime.strptime(m[2].decode(), '%m/%d/%Y')
        if date > datetime(2026, 12, 19):
            return m[0]
        value = m[3]
        if (src.stem, value) in {('Adreno740', b'2.19.17.0'), ('QcomCamera', b'4.4.9.0'),
                                 ('QcomBt7850', b'2.1.7.0')}:
            value = value[:-1] + b'1'
        return m[1] + b'12/19/2026,' + value

    header, count = re.subn(rb'(?im)^(DriverVer[ \t]*=[ \t]*)([0-9/]+),([0-9.]+)', version, header)
    if count != 1:
        raise ValueError(f'Unexpected DriverVer in {src}')
    for key, value in labels.items():
        pattern = rb'(?im)^(' + re.escape(key.encode()) + rb'[ \t]*=[ \t]*")([^"\r\n]*)"'
        strings, count = re.subn(pattern, lambda m: m[1] + value.encode('ascii') + b'"', strings)
        if count != 1:
            raise ValueError(f'Expected one {key} in {src}')
    if src.stem == 'Adreno740':
        header = header.replace(b'HardwareInformation.AdapterString,0x00000000,"Adreno 740"',
                                b'HardwareInformation.AdapterString,0x00000000,"' + GPU.encode() + b'"')
    dst.write_bytes(header + marker + strings)
