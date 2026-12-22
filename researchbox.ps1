[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet("start", "stop", "status")]
    [string]$Command = "start",
    [switch]$Build,
    [switch]$Stop,
    [switch]$Status,
    [int]$Port = 8765
)

$ErrorActionPreference = "Stop"

if ($Command -eq "stop") { $Stop = $true }
if ($Command -eq "status") { $Status = $true }
if ($Stop -and $Status) {
    throw "Choose either stop or status."
}

function Get-ResearchBoxListener {
    Get-NetTCPConnection -LocalAddress "127.0.0.1" -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
}

function Get-ResearchBoxProcess($processId) {
    Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction SilentlyContinue
}

if ($Status) {
    $listener = Get-ResearchBoxListener
    if (!$listener) {
        Write-Host "ResearchBox is not running on port $Port."
        exit 0
    }
    $process = Get-ResearchBoxProcess $listener.OwningProcess
    Write-Host "ResearchBox is running at http://127.0.0.1:$Port"
    Write-Host "PID: $($listener.OwningProcess)"
    if ($process -and $process.CommandLine) {
        Write-Host $process.CommandLine
    }
    exit 0
}

if ($Stop) {
    $listener = Get-ResearchBoxListener
    if (!$listener) {
        Write-Host "ResearchBox is not running on port $Port."
        exit 0
    }
    $process = Get-ResearchBoxProcess $listener.OwningProcess
    if (!$process -or $process.CommandLine -notmatch "uvicorn|backend\.main") {
        throw "Port $Port is used by another process. Refusing to stop it."
    }
    Write-Host "Stopping ResearchBox (PID $($listener.OwningProcess))..."
    Stop-Process -Id $listener.OwningProcess
    Start-Sleep -Milliseconds 300
    if (Get-ResearchBoxListener) {
        Stop-Process -Id $listener.OwningProcess -Force -ErrorAction SilentlyContinue
    }
    Write-Host "ResearchBox stopped."
    exit 0
}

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
