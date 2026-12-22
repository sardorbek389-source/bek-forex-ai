$ErrorActionPreference = "Stop"

Write-Host "BEK FOREX AI - MT5 read-only bridge setup" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.11+ topilmadi. Avval 64-bit Python 3.11+ o'rnating."
}

$token = Read-Host "Railway/hosting MT5_BRIDGE_TOKEN qiymatini kiriting"
if ([string]::IsNullOrWhiteSpace($token)) {
    throw "MT5_BRIDGE_TOKEN bo'sh bo'lishi mumkin emas."
}

$python = (Get-Command python).Source
& $python -m pip install --upgrade pip
& $python -m pip install -r (Join-Path $PSScriptRoot "requirements-windows.txt")

$env:MT5_BRIDGE_TOKEN = $token
$env:MT5_BRIDGE_HOST = "127.0.0.1"
$env:MT5_BRIDGE_PORT = "8765"

Write-Host "Bridge localhost:8765 da ishga tushadi. MT5 terminal ochiq va broker hisobiga ulangan bo'lishi kerak." -ForegroundColor Green
Write-Host "Tunnelni alohida ishga tushiring; 8765 portni internetga bevosita ochmang." -ForegroundColor Yellow

& $python (Join-Path $PSScriptRoot "mt5_bridge.py")
