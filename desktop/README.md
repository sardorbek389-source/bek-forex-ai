# BEK FOREX AI Desktop (Windows)

This is a separate desktop entry point. It does not start Telegram, does not use OpenAI API, and does not place trades.

## Current scope
- PySide6 Windows dashboard.
- Local MT5 read-only bridge bound to 127.0.0.1:8765.
- XAU/USD, EUR/USD, GBP/USD and USD/JPY symbol selection (broker symbol mappings may need adjustment).
- Closed-candle analysis through the existing strategy scanner.
- SQLite signal history under %APPDATA%\BEK FOREX AI.
- Automatic refresh every 60 seconds while the app is open.

## Requirements
- Windows 10/11 x64.
- Python 3.11 x64 for source run/build.
- MetaTrader 5 desktop terminal installed, broker account logged in, Algo Trading not required for read-only market data.
- Broker must provide history for selected symbols.
- The terminal must remain open and connected while analysis runs.

## Run from source
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe desktop_app.py
```

## Build
Run PowerShell as a normal user:
```powershell
.\desktop\build_windows.ps1
```
PyInstaller output is placed in dist. A signed installer and a clean Windows-machine test are still required before distributing a production Setup.exe.

## Security
- Bridge binds only to localhost; never expose port 8765 to the internet.
- A fresh random bearer token is generated per app run and passed only to the local bridge process.
- No broker password is stored by this app; log in through the official MT5 terminal.
- The app has no order placement endpoint and no trade execution function.
- No OpenAI API key, Twelve Data key, Telegram token, or cloud account is required.
- Local deterministic analysis is a technical screening tool, not a probability guarantee. Verify all signals on a demo account.
