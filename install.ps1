[CmdletBinding()]
param(
    [string]$InstallDirectory = (Join-Path $env:LOCALAPPDATA "ResearchBox/bin")
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$InstallDirectory = [IO.Path]::GetFullPath($InstallDirectory)
$start = Join-Path $root "start.ps1"
if (!(Test-Path -LiteralPath $start)) {
    throw "Run this installer from the ResearchBox project directory."
}

New-Item -ItemType Directory -Force -Path $InstallDirectory | Out-Null
$stateDirectory = Split-Path -Parent $InstallDirectory
$rootFile = Join-Path $stateDirectory "root.txt"
$launcher = Join-Path $InstallDirectory "researchbox.ps1"
$command = Join-Path $InstallDirectory "researchbox.cmd"

Set-Content -LiteralPath $rootFile -Value $root -Encoding UTF8
Copy-Item -LiteralPath (Join-Path $root "researchbox.ps1") -Destination $launcher -Force
Set-Content -LiteralPath $command -Encoding ASCII -Value @"
@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0researchbox.ps1" %*
"@

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$pathItems = @($userPath -split ";" | Where-Object { $_ })
if ($pathItems -notcontains $InstallDirectory) {
    [Environment]::SetEnvironmentVariable(
        "Path",
        (($pathItems + $InstallDirectory) -join ";"),
        "User"
    )
}

if (($env:Path -split ";") -notcontains $InstallDirectory) {
    $env:Path = "$InstallDirectory;$env:Path"
}

Write-Host "ResearchBox command installed."
Write-Host "Open a new terminal, then run 'researchbox'."
Write-Host "Use 'researchbox -Build' after changing frontend code."
Write-Host "Project: $root"
