$ErrorActionPreference = "Stop"

Write-Host "BEK FOREX AI - MT5 read-only bridge setup" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.11+ topilmadi. Avval 64-bit Python 3.11+ o'rnating."
}

$secureToken = Read-Host "Railway/hosting MT5_BRIDGE_TOKEN qiymatini kiriting" -AsSecureString
if ($secureToken.Length -eq 0) {
    throw "MT5_BRIDGE_TOKEN bo'sh bo'lishi mumkin emas."
}
$tokenPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
try {
    $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPtr)
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPtr)
}

$python = (Get-Command python).Source
$repoRoot = Split-Path $PSScriptRoot -Parent
$env:PYTHONPATH = $repoRoot
& $python -m pip install --upgrade pip
& $python -m pip install -r (Join-Path $PSScriptRoot "requirements-windows.txt")

$env:MT5_BRIDGE_TOKEN = $token
$env:MT5_BRIDGE_HOST = "127.0.0.1"
$env:MT5_BRIDGE_PORT = "8765"

Write-Host "Bridge localhost:8765 da ishga tushadi. MT5 terminal ochiq va broker hisobiga ulangan bo'lishi kerak." -ForegroundColor Green
Write-Host "Tunnelni alohida ishga tushiring; 8765 portni internetga bevosita ochmang." -ForegroundColor Yellow

& $python (Join-Path $PSScriptRoot "mt5_bridge.py")
