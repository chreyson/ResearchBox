param([switch]$Build, [int]$Port = 8765)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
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

