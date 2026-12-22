[CmdletBinding()]
param(
    [string]$InstallDirectory = ""
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$defaultBin = Join-Path $HOME ".local/bin"
$managedBin = Join-Path $env:LOCALAPPDATA "ResearchBox/bin"
if ([string]::IsNullOrWhiteSpace($InstallDirectory)) {
    $pathItems = @(
        [Environment]::GetEnvironmentVariable("Path", "Process") -split ";"
        [Environment]::GetEnvironmentVariable("Path", "User") -split ";"
    ) | Where-Object { $_ }
    $InstallDirectory = if ($pathItems -contains $defaultBin) { $defaultBin } else { $managedBin }
}
$InstallDirectory = [IO.Path]::GetFullPath($InstallDirectory)
$start = Join-Path $root "start.ps1"
if (!(Test-Path -LiteralPath $start)) {
    throw "Run this installer from the ResearchBox project directory."
}

New-Item -ItemType Directory -Force -Path $InstallDirectory | Out-Null
$stateDirectory = Join-Path $env:LOCALAPPDATA "ResearchBox"
New-Item -ItemType Directory -Force -Path $stateDirectory | Out-Null
$rootFile = Join-Path $stateDirectory "root.txt"
$launcher = Join-Path $InstallDirectory "researchbox.ps1"
$command = Join-Path $InstallDirectory "researchbox.cmd"
$cliLauncher = Join-Path $InstallDirectory "researchbox-cli.ps1"
$cliCommand = Join-Path $InstallDirectory "researchbox-cli.cmd"

Set-Content -LiteralPath $rootFile -Value $root -Encoding UTF8
Copy-Item -LiteralPath (Join-Path $root "researchbox.ps1") -Destination $launcher -Force
Copy-Item -LiteralPath (Join-Path $root "researchbox-cli.ps1") -Destination $cliLauncher -Force
Set-Content -LiteralPath $command -Encoding ASCII -Value @"
@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0researchbox.ps1" %*
"@
Set-Content -LiteralPath $cliCommand -Encoding ASCII -Value @"
@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0researchbox-cli.ps1" %*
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
if (($env:Path -split ";") -contains $InstallDirectory) {
    Write-Host "Run 'researchbox' in this terminal or a new terminal."
} else {
    Write-Host "Open a new terminal, then run 'researchbox'."
}
Write-Host "Use 'researchbox -Build' after changing frontend code."
Write-Host "Agents can use 'researchbox-cli --help' to access the paper library and AI reader."
Write-Host "Project: $root"
