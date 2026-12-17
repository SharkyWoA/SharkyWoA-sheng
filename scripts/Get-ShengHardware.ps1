# Read-only inventory for sheng. Omit serials, UUIDs, host names and network addresses.
[CmdletBinding()]
param([switch]$Json)
$ErrorActionPreference = 'Stop'
$system = Get-CimInstance Win32_ComputerSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object Name,MaxClockSpeed,CurrentClockSpeed,NumberOfCores,NumberOfLogicalProcessors,Family,L2CacheSize,L3CacheSize
$hardware = [ordered]@{
    System = $system | Select-Object Manufacturer,Model,SystemFamily,SystemSKUNumber,SystemType
    Firmware = Get-CimInstance Win32_BIOS | Select-Object Manufacturer,SMBIOSBIOSVersion,SMBIOSMajorVersion,SMBIOSMinorVersion
    Board = Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product,Version
    Processor = $cpu
    Cache = @(Get-CimInstance Win32_CacheMemory | Select-Object Purpose,InstalledSize,MaxCacheSize,Associativity)
    Memory = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Manufacturer,Capacity,Speed,ConfiguredClockSpeed,SMBIOSMemoryType,DataWidth,TotalWidth,DeviceLocator)
    Display = @(Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion,CurrentHorizontalResolution,CurrentVerticalResolution,CurrentRefreshRate)
    Storage = @(Get-CimInstance Win32_DiskDrive | Sort-Object Size -Descending | Select-Object Model,Size,InterfaceType)
    Battery = @(Get-CimInstance Win32_Battery | Select-Object Name,Chemistry,DesignVoltage)
    Network = @(Get-CimInstance Win32_NetworkAdapter -Filter 'PhysicalAdapter=TRUE' | Select-Object Name,Manufacturer)
    Audio = @(Get-CimInstance Win32_SoundDevice | Select-Object Name,Manufacturer,Status)
    DevicesWithErrors = @(Get-CimInstance Win32_PnPEntity -Filter 'ConfigManagerErrorCode <> 0' | Select-Object Name,ConfigManagerErrorCode)
    PlatformInfo = @($system.OEMStringArray | Where-Object { $_ -match '^(Platform|CPU|EPSS maximum OPP \(MHz\)|GPU|Panel|Storage interface|Wireless): ' })
}
if ($Json) { [pscustomobject]$hardware | ConvertTo-Json -Depth 5; return }
foreach ($item in $hardware.GetEnumerator()) {
    Write-Output "`n[$($item.Key)]"
    if (@($item.Value).Count -eq 0) { Write-Output '(none)'; continue }
    $item.Value | Format-List | Out-String -Width 160 | ForEach-Object { $_.Trim() }
}
