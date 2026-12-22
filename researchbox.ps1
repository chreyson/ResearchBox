[CmdletBinding()]
param(
    [switch]$Build,
    [int]$Port = 8765
)

$ErrorActionPreference = "Stop"

$rootFile = Join-Path $env:LOCALAPPDATA "ResearchBox/root.txt"
if (!(Test-Path -LiteralPath $rootFile)) {
    throw "ResearchBox is not installed. Run install.ps1 from the project directory first."
}

$root = (Get-Content -LiteralPath $rootFile -Raw).Trim()
$start = Join-Path $root "start.ps1"
if (!(Test-Path -LiteralPath $start)) {
    throw "ResearchBox project directory is unavailable: $root. Run install.ps1 again."
}

$startArgs = @("-Port", $Port)
if ($Build) {
    $startArgs += "-Build"
}
& powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File $start @startArgs
exit $LASTEXITCODE
