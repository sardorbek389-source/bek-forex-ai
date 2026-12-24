$ErrorActionPreference = "Stop"

Write-Host "BEK GOLD AI - MT5 read-only bridge setup" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.11+ topilmadi. Avval 64-bit Python 3.11+ o'rnating."
}

$python = (Get-Command python).Source
$repoRoot = Split-Path $PSScriptRoot -Parent
$tokenDir = Join-Path $env:APPDATA "BEK_GOLD_AI"
New-Item -ItemType Directory -Force -Path $tokenDir | Out-Null
$tokenPath = Join-Path $tokenDir "mt5_bridge_token.txt"

# Reuse the existing local token so the EA and bridge stay paired after restarts.
if (Test-Path -LiteralPath $tokenPath -PathType Leaf) {
    $token = (Get-Content -LiteralPath $tokenPath -Raw).Trim()
} else {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
    } finally {
        $rng.Dispose()
    }
    $token = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    [System.IO.File]::WriteAllText($tokenPath, $token, [System.Text.Encoding]::ASCII)
}

if ([string]::IsNullOrWhiteSpace($token)) {
    throw "Bridge token bo'sh. $tokenPath faylini tekshiring."
}

$env:PYTHONPATH = $repoRoot
& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip yangilash muvaffaqiyatsiz." }
& $python -m pip install -r (Join-Path $PSScriptRoot "requirements-windows.txt")
if ($LASTEXITCODE -ne 0) { throw "Python kutubxonalarini o'rnatish muvaffaqiyatsiz." }

$env:MT5_BRIDGE_TOKEN = $token
$env:MT5_BRIDGE_HOST = "127.0.0.1"
$env:MT5_BRIDGE_PORT = "8765"

Write-Host "Maxfiy token yaratildi/saqlandi: $tokenPath" -ForegroundColor Yellow
Write-Host "Keyin MT5 EA Inputs ichidagi BridgeToken maydoniga shu fayldagi tokenni kiriting." -ForegroundColor Yellow
Write-Host "Bridge localhost:8765 da ishga tushadi. MT5 terminal ochiq va demo hisobga ulangan bo'lishi kerak." -ForegroundColor Green
Write-Host "MT5 WebRequest ruxsati: http://127.0.0.1:8765" -ForegroundColor Yellow
Write-Host "8765 portni internetga bevosita ochmang." -ForegroundColor Yellow

& $python (Join-Path $PSScriptRoot "mt5_bridge.py")
