$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python Launcher topilmadi. Python 3.11 x64 o'rnating."
}

py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --name "BEK FOREX AI" --collect-all MetaTrader5 --collect-all PySide6 --hidden-import bridge.mt5_bridge --hidden-import app.scanner --hidden-import desktop.mt5_chart_publisher desktop_app.py

Write-Host "Build tugadi. Dist papkasini tekshiring: dist\BEK FOREX AI"
