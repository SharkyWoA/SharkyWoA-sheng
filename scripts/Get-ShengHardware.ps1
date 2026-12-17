# Read-only inventory for sheng. Omit serials, UUIDs, host names and network addresses.
[CmdletBinding()]
param([switch]$Json)
$ErrorActionPreference = 'Stop'
function Get-ShengCpuInventory {
    # Windows power data, firmware rating and requested EPSS votes are distinct.
    $data = [ordered]@{
        SmbiosMaxMHz = $null
        PpmMaxMHz = @(); PpmCurrentMHz = @(); PpmLimitMHz = @()
        PrimeRequestMinMHz = $null; PrimeRequestMaxMHz = $null
        PrimeUserCapMHz = $null; SampleCount = 0; Notes = @()
    }
    try {
        if (-not ('Sheng.CpuReader' -as [type])) {
            Add-Type -ErrorAction Stop -TypeDefinition @"
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
namespace Sheng {
    public static class CpuReader {
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern uint GetSystemFirmwareTable(uint provider, uint id, [Out] byte[] bytes, uint size);
        [DllImport("kernel32.dll")] static extern uint GetActiveProcessorCount(ushort group);
        [DllImport("powrprof.dll")]
        static extern uint CallNtPowerInformation(int level, IntPtr input, uint size, [Out] uint[] output, uint length);
        [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern SafeFileHandle CreateFile(string path, uint access, uint share, IntPtr attrs, uint mode, uint flags, IntPtr template);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool DeviceIoControl(SafeFileHandle h, uint code, IntPtr input, uint size, [Out] uint[] output, uint length, out uint used, IntPtr ov);

        public static int MaxMHz() {
            const uint rsmb = 0x52534d42;
            uint n = GetSystemFirmwareTable(rsmb, 0, null, 0);
            if (n < 8 || n > 16777216) throw new InvalidOperationException("Invalid RSMB size");
            byte[] b = new byte[n];
            if (GetSystemFirmwareTable(rsmb, 0, b, n) != n || BitConverter.ToUInt32(b,4) != n-8)
                throw new InvalidOperationException("Incomplete RSMB");
            for (int i=8; i+4<=b.Length && b[i]!=127;) {
                int len=b[i+1];
                if (len<4 || i+len>b.Length) break;
                if (b[i]==4 && len>=22) return BitConverter.ToUInt16(b,i+20);
                i+=len;
                while (i+1<b.Length && (b[i]!=0 || b[i+1]!=0)) i++;
                i+=2;
            }
            return 0;
        }
        public static uint[] Power() {
            uint n=GetActiveProcessorCount(0xffff);
            if (n==0 || n>4096) throw new InvalidOperationException("Invalid processor count");
            uint[] rows=new uint[n*6]; // PROCESSOR_POWER_INFORMATION, one row per CPU
            uint rc=CallNtPowerInformation(11,IntPtr.Zero,0,rows,n*24);
            if (rc!=0) throw new InvalidOperationException("ProcessorInformation 0x"+rc.ToString("X8"));
            return rows;
        }
        public static SafeFileHandle OpenPerf() {
            SafeFileHandle h=CreateFile(@"\\.\SM8550Perf",0x80000000,3,IntPtr.Zero,3,0,IntPtr.Zero);
            if (h.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
            return h;
        }
        public static uint ReadPrimeKHz(SafeFileHandle h, bool cap) {
            // GET_PRIME_CAP and GET_STATUS only. Status DWORD 13 is the last Prime request.
            uint[] buf=new uint[cap ? 1 : 14];
            uint used, size=(uint)buf.Length*4;
            if (!DeviceIoControl(h,cap ? 0x8000201cU : 0x80002000U,IntPtr.Zero,0,buf,size,out used,IntPtr.Zero))
                throw new Win32Exception(Marshal.GetLastWin32Error());
            if (used!=size || (!cap && (buf[5]==0 || buf[9]>=buf[5] || buf[13]==0)))
                throw new InvalidOperationException("Invalid SM8550Perf response");
            return buf[buf.Length-1];
        }
    }
}
"@
        }
    } catch { $data.Notes += $_.Exception.GetBaseException().Message; return [pscustomobject]$data }
    try {
        $max = [Sheng.CpuReader]::MaxMHz()
        if ($max) { $data.SmbiosMaxMHz = $max } else { $data.Notes += 'SMBIOS Type 4 maximum unavailable' }
    } catch { $data.Notes += "SMBIOS: $($_.Exception.GetBaseException().Message)" }
    try {
        $rows = [Sheng.CpuReader]::Power()
        for ($i = 0; $i -lt $rows.Length; $i += 6) {
            $data.PpmMaxMHz += $rows[$i+1]
            $data.PpmCurrentMHz += $rows[$i+2]
            $data.PpmLimitMHz += $rows[$i+3]
        }
    } catch { $data.Notes += "PPM: $($_.Exception.GetBaseException().Message)" }
    # Event 55 is emitted during kernel startup, slightly before LastBootUpTime.
    $data.PerformanceImplementation = @()
    try {
        $boot = (Get-CimInstance Win32_OperatingSystem -Property LastBootUpTime).LastBootUpTime
        $filter = @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Processor-Power'; Id=55; StartTime=$boot.AddMinutes(-1)}
        $events = Get-WinEvent -FilterHashtable $filter -MaxEvents 8 -ErrorAction Stop
        $data.PerformanceImplementation = @($events | ForEach-Object {
            $eventData = ([xml]$_.ToXml()).Event.EventData.Data
            foreach ($field in $eventData) {
                if ($field.Name -eq 'PerformanceImplementation') { [int]$field.'#text' }
            }
        } | Sort-Object -Unique)
    } catch { $data.Notes += 'Kernel-Processor-Power event 55 unavailable' }
    $handle = $null
    try {
        $handle = [Sheng.CpuReader]::OpenPerf()
        try { $data.PrimeUserCapMHz = [Sheng.CpuReader]::ReadPrimeKHz($handle, $true) / 1000 }
        catch { $data.Notes += "Prime cap: $($_.Exception.GetBaseException().Message)" }
        for ($i = 0; $i -lt 12; $i++) {
            if ($i) { Start-Sleep -Milliseconds 75 }
            $mhz = [Sheng.CpuReader]::ReadPrimeKHz($handle, $false) / 1000
            if (!$data.SampleCount -or $mhz -lt $data.PrimeRequestMinMHz) { $data.PrimeRequestMinMHz = $mhz }
            if (!$data.SampleCount -or $mhz -gt $data.PrimeRequestMaxMHz) { $data.PrimeRequestMaxMHz = $mhz }
            $data.SampleCount++
        }
    } catch { $data.Notes += "SM8550Perf: $($_.Exception.GetBaseException().Message)" }
    finally { if ($null -ne $handle) { $handle.Dispose() } }
    [pscustomobject]$data
}

function Get-ShengGpuMemory {
    # Query the active primary display through WDDM, without creating a graphics device.
    try {
        if (-not ('Sheng.Inventory.Gpu' -as [type])) {
            Add-Type -ErrorAction Stop -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
namespace Sheng.Inventory {
    public static class Gpu {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        struct Display {
            public int Size;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst=32)] public string Name;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst=128)] public string Description;
            public uint Flags;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst=128)] public string Id, Key;
        }
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        struct Open {
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst=32)] public string Name;
            public uint Handle, LuidLow, LuidHigh, Source;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct Query { public uint Handle, Type; public IntPtr Buffer; public int Size; }
        [DllImport("user32.dll", CharSet=CharSet.Unicode)]
        static extern bool EnumDisplayDevices(string name, uint index, ref Display d, uint flags);
        [DllImport("gdi32.dll")] static extern int D3DKMTOpenAdapterFromGdiDisplayName(ref Open a);
        [DllImport("gdi32.dll")] static extern int D3DKMTQueryAdapterInfo(ref Query q);
        [DllImport("gdi32.dll")] static extern int D3DKMTCloseAdapter(ref uint handle);
        public sealed class Info {
            public string Name, WddmVersion;
            public long DedicatedVideoBytes, DedicatedSystemBytes, SharedSystemBytes;
            public bool? RenderSupported, DisplaySupported, SoftwareDevice;
        }
        public static Info Read() {
            Display d = new Display { Size = Marshal.SizeOf(typeof(Display)) };
            for (uint i = 0; EnumDisplayDevices(null, i, ref d, 0); i++) {
                if ((d.Flags & 5) != 5) continue; // ATTACHED_TO_DESKTOP | PRIMARY_DEVICE
                Open a = new Open { Name = d.Name };
                if (D3DKMTOpenAdapterFromGdiDisplayName(ref a) != 0) return null;
                Query q = new Query { Handle = a.Handle, Type = 3, Size = 24 }; // GETSEGMENTSIZE
                try {
                    q.Buffer = Marshal.AllocHGlobal(q.Size);
                    if (D3DKMTQueryAdapterInfo(ref q) != 0) return null;
                    Info r = new Info { Name = d.Description, DedicatedVideoBytes = Marshal.ReadInt64(q.Buffer),
                        DedicatedSystemBytes = Marshal.ReadInt64(q.Buffer, 8), SharedSystemBytes = Marshal.ReadInt64(q.Buffer, 16) };
                    q.Size = 4;
                    q.Type = 15; // ADAPTERTYPE
                    if (D3DKMTQueryAdapterInfo(ref q) == 0) {
                        int flags = Marshal.ReadInt32(q.Buffer);
                        r.RenderSupported = (flags & 1) != 0;
                        r.DisplaySupported = (flags & 2) != 0;
                        r.SoftwareDevice = (flags & 4) != 0;
                    }
                    q.Type = 13; // DRIVERVERSION
                    if (D3DKMTQueryAdapterInfo(ref q) == 0) {
                        int v = Marshal.ReadInt32(q.Buffer);
                        if (v >= 1000) r.WddmVersion = (v / 1000) + "." + (v % 1000 / 100);
                    }
                    return r;
                } finally {
                    Marshal.FreeHGlobal(q.Buffer);
                    D3DKMTCloseAdapter(ref a.Handle);
                }
            }
            return null;
        }
    }
}
"@
        }
        [Sheng.Inventory.Gpu]::Read()
    } catch { Write-Verbose 'WDDM memory information unavailable.' }
}

$system = Get-CimInstance Win32_ComputerSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object Name,MaxClockSpeed,CurrentClockSpeed,NumberOfCores,NumberOfLogicalProcessors,Family,L2CacheSize,L3CacheSize
$hardware = [ordered]@{
    System = $system | Select-Object Manufacturer,Model,SystemFamily,SystemSKUNumber,SystemType
    Firmware = Get-CimInstance Win32_BIOS | Select-Object Manufacturer,SMBIOSBIOSVersion,SMBIOSMajorVersion,SMBIOSMinorVersion
    Board = Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product,Version
    Processor = $cpu
    CpuFrequency = Get-ShengCpuInventory
    Cache = @(Get-CimInstance Win32_CacheMemory | Select-Object Purpose,InstalledSize,MaxCacheSize,Associativity)
    Memory = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Manufacturer,Capacity,Speed,ConfiguredClockSpeed,SMBIOSMemoryType,DataWidth,TotalWidth,DeviceLocator,BankLabel,PartNumber)
    Display = @(Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion,CurrentHorizontalResolution,CurrentVerticalResolution,CurrentRefreshRate,Status,ConfigManagerErrorCode,AdapterRAM)
    GpuMemory = Get-ShengGpuMemory
    Storage = @(Get-CimInstance Win32_DiskDrive | Sort-Object Size -Descending | Select-Object Model,Size,InterfaceType)
    Battery = @(Get-CimInstance Win32_Battery | Select-Object Name,Chemistry,DesignVoltage)
    Network = @(Get-CimInstance Win32_NetworkAdapter -Filter 'PhysicalAdapter=TRUE' | Select-Object Name,Manufacturer)
    Audio = @(Get-CimInstance Win32_SoundDevice | Select-Object Name,Manufacturer,Status)
    DevicesWithErrors = @(Get-CimInstance Win32_PnPEntity -Filter 'ConfigManagerErrorCode <> 0' | Select-Object Name,ConfigManagerErrorCode)
    PlatformInfo = @($system.OEMStringArray | Where-Object { $_ -match '^(Platform|CPU|EPSS maximum OPP \(MHz\)|GPU|Memory|DDR|Panel|Storage interface|Wireless): ' })
}
if ($Json) { [pscustomobject]$hardware | ConvertTo-Json -Depth 5; return }
$FormatEnumerationLimit = -1
foreach ($item in $hardware.GetEnumerator()) {
    Write-Output "`n[$($item.Key)]"
    if ($null -eq $item.Value -or @($item.Value).Count -eq 0) { Write-Output '(none)'; continue }
    $item.Value | Format-List * | Out-String -Width 160 | ForEach-Object { $_.Trim() }
}
