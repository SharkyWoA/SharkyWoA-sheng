[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'Xiaomi-TopRow.cs'
$outputDirectory = Join-Path $PSScriptRoot 'build'
$outputAssembly = Join-Path $outputDirectory 'Xiaomi-TopRow.exe'
New-Item -Path $outputDirectory -ItemType Directory -Force | Out-Null

# Windows PowerShell 5.1 provides the .NET Framework WinForms assemblies.
Add-Type -TypeDefinition ([IO.File]::ReadAllText($source)) `
    -ReferencedAssemblies System.Windows.Forms,System.Drawing,System.Management `
    -OutputAssembly $outputAssembly -OutputType WindowsApplication

Get-Item -LiteralPath $outputAssembly
