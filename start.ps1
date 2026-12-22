param([switch]$Build, [switch]$Stop, [switch]$Status, [int]$Port = 8765)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Get-ResearchBoxListener {
    Get-NetTCPConnection -LocalAddress "127.0.0.1" -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
}

$listener = Get-ResearchBoxListener
if ($Status) {
    if ($listener) {
        Write-Host "ResearchBox is running at http://127.0.0.1:$Port (PID $($listener.OwningProcess))"
    } else {
        Write-Host "ResearchBox is not running on port $Port."
    }
    exit 0
}
if ($Stop) {
    if (!$listener) {
        Write-Host "ResearchBox is not running on port $Port."
        exit 0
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

if ($listener) {
    Write-Host "A service is already using port $Port."
    Write-Host "If this is ResearchBox, open http://127.0.0.1:$Port or run 'researchbox -Stop'."
    exit 0
}

$python = Join-Path $PSScriptRoot ".venv/Scripts/python.exe"
if (!(Test-Path -LiteralPath $python)) {
    python -m venv .venv
    if ($LASTEXITCODE) { throw "Python 3.11+ required" }
    $Build = $true
}
if ($Build -or !(Test-Path -LiteralPath "web/out/index.html")) {
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv pip install --python $python -r requirements.txt
    } else {
        & $python -m pip install -r requirements.txt
    }
    if ($LASTEXITCODE) { throw "Python dependency installation failed" }
    Push-Location web
    try {
        npm.cmd ci --no-fund --no-audit
        if ($LASTEXITCODE) { throw "npm ci failed" }
        npm.cmd run build
        if ($LASTEXITCODE) { throw "Build failed" }
    } finally { Pop-Location }
}
Write-Host "ResearchBox   http://127.0.0.1:$Port"
& $python -m uvicorn backend.main:app --host 127.0.0.1 --port $Port

