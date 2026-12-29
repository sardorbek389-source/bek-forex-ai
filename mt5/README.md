# BEK GOLD AI — MT5 chart assistant

## Architecture
The chart panel is an analysis-only MT5 Expert Advisor. It reads broker candles and Bid/Ask from the logged-in MT5 terminal through a local, authenticated Python bridge. The bridge calls the repository's existing `app/advanced_strategies.py` and `app/analysis_engine.py` on M1, M5, M15, H1 and H4 closed candles.

The advanced engine evaluates independent strategy families including trend, momentum, ADX/DMI, price action, SMC/ICT OHLC proxies (BOS, sweeps, FVG and OB), market structure, chart patterns, harmonic swing ratios, volatility, mean reversion, Fibonacci, Wyckoff proxies, volume-profile proxy, regression, Donchian, Ichimoku, Stochastic, CCI and session range. It reports each active family's evidence. It does not pretend to have exchange footprint/CVD, true order-book liquidity, DXY/yields, futures open interest, live news, or trained ML models when those feeds/models are not configured.

## Windows setup
1. Install 64-bit Python 3.11+ and MetaTrader 5 desktop. Log in to a broker **demo** account and open the broker's XAUUSD/Gold symbol.
2. Download/clone this repository branch to Windows. Open PowerShell in the repository folder and run:
   `Set-ExecutionPolicy -Scope Process Bypass`
   then:
   ` .\bridge\start_bridge.ps1`
3. On first run, the script generates a private random token and saves it to `%APPDATA%\BEK_GOLD_AI\mt5_bridge_token.txt`. It installs the Python dependencies and starts the bridge. Keep this PowerShell window open. The bridge listens only on `127.0.0.1:8765`. On later runs it reuses the same token.
4. In MT5, open Tools -> Options -> Expert Advisors and enable WebRequest for URL `http://127.0.0.1:8765`.
5. In MT5 choose File -> Open Data Folder and copy the folder path. Compile the EA from a **second** PowerShell window opened in the repository root:
   `powershell -ExecutionPolicy Bypass -File .\mt5\compile_mt5.ps1 -MetaEditorPath "C:\Program Files\MetaTrader 5\metaeditor64.exe" -TerminalDataFolder "PASTE_MT5_DATA_FOLDER_PATH"`
   Replace both paths with the actual MetaEditor executable path and MT5 Data Folder. The helper checks the MetaEditor log for `0 errors` and confirms the `.ex5` exists.
6. In MT5 open an XAUUSD chart, attach `BEK_GOLD_AI_MT5`, and enable Algo Trading only if required for the EA to receive events; the EA contains no trade-execution functions. In the EA Inputs, set `BridgeToken` to the contents of `%APPDATA%\BEK_GOLD_AI\mt5_bridge_token.txt` and keep `UsePythonEngine=true`.
7. Press **TAHLIL QILISH**. Automatic analysis runs on each new M1 candle. Confirm that the panel displays the broker data and Python strategy report.

Do not expose port 8765 directly to the public internet. The bridge is local to the Windows machine and uses a bearer token. Never use a live account for the initial validation; demo-test first.

## Panel behavior
- The EA requests 500 closed candles for each of M1/M5/M15/H1/H4 plus a live broker Bid/Ask quote.
- The Python adapter rejects missing/stale candle histories, stale quotes and excessive spread.
- It evaluates all supported deterministic strategy families on all five timeframes; the M1 independent family votes are the primary setup trigger, while 15m and 1h/4h are conflict filters.
- Entry/SL/TP1/TP2/TP3 are drawn only when the deterministic direction, candle, EMA, ADX, RSI, higher-timeframe and volatility gates pass. Otherwise the report states the exact missing evidence and continues monitoring.
- Support/resistance, local Fibonacci, heuristic FVG/OB zones and a dashed scenario illustration are chart annotations. Scenario lines are not forecasts or guarantees.
- No order placement, modification, closing, `OrderSend` or `CTrade` execution is implemented.

## Verification status
GitHub Actions Python checks have passed for the recorded commit. MetaEditor compilation and a broker demo-terminal forward test are still required; neither is claimed as completed by the source changes alone. Do not attach to a live account until those checks and demo forward testing are complete.
