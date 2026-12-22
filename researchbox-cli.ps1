[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Arguments
)

$ErrorActionPreference = "Stop"
$rootFile = Join-Path $env:LOCALAPPDATA "ResearchBox/root.txt"
if (!(Test-Path -LiteralPath $rootFile)) {
    throw "ResearchBox is not installed. Run install.ps1 from the project directory first."
}
$root = (Get-Content -LiteralPath $rootFile -Raw).Trim()
$python = Join-Path $root ".venv/Scripts/python.exe"
if (!(Test-Path -LiteralPath $python)) {
    throw "ResearchBox Python environment is unavailable. Run researchbox -Build first."
}
& $python (Join-Path $root "researchbox_cli.py") @Arguments
exit $LASTEXITCODE
