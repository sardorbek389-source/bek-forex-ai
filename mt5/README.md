# BEK GOLD AI — MT5 chart assistant

## Architecture
The chart panel is an analysis-only MT5 Expert Advisor. It reads broker candles and Bid/Ask from the logged-in MT5 terminal through a local, authenticated Python bridge. The bridge calls the repository's existing `app/advanced_strategies.py` and `app/analysis_engine.py` on M1, M5, M15, H1 and H4 closed candles.

The advanced engine evaluates independent strategy families including trend, momentum, ADX/DMI, price action, SMC/ICT OHLC proxies (BOS, sweeps, FVG and OB), market structure, chart patterns, harmonic swing ratios, volatility, mean reversion, Fibonacci, Wyckoff proxies, volume-profile proxy, regression, Donchian, Ichimoku, Stochastic, CCI and session range. It reports each active family's evidence. It does not pretend to have exchange footprint/CVD, true order-book liquidity, DXY/yields, futures open interest, live news, or trained ML models when those feeds/models are not configured.

## Windows setup
1. Install 64-bit Python 3.11+ and MetaTrader 5 desktop. Log in to the broker and open the XAUUSD/Gold symbol.
2. From the repository folder, run PowerShell: `Set-ExecutionPolicy -Scope Process Bypass`, then `.ridge\start_bridge.ps1`.
3. Enter a strong private `MT5_BRIDGE_TOKEN` when prompted. The script saves it locally to `%APPDATA%\\BEK_GOLD_AI\\mt5_bridge_token.txt` so you can copy it into EA Inputs. Keep the terminal window open. The bridge binds only to `127.0.0.1:8765`.
4. In MT5, open Tools -> Options -> Expert Advisors and enable WebRequest for URL `http://127.0.0.1:8765`.
5. Compile `mt5/BEK_GOLD_AI_MT5.mq5` in MetaEditor (F7). Attach it to the broker's Gold chart.
6. In the EA Inputs, set `BridgeToken` to the same token entered in PowerShell. Keep `UsePythonEngine=true`.
7. Press **TAHLIL QILISH**. The EA also requests a fresh Python analysis when each new M1 candle opens.

Do not expose port 8765 directly to the public internet. The bridge is local to the Windows machine and uses a bearer token. If a remote tunnel is ever used, it must be authenticated and HTTPS-protected.

## Panel behavior
- The EA requests 500 closed candles for each of M1/M5/M15/H1/H4 plus a live broker Bid/Ask quote.
- The Python adapter rejects missing/stale candle histories, stale quotes and excessive spread.
- It evaluates all supported deterministic strategy families on all five timeframes; the M1 independent family votes are the primary setup trigger, while 15m and 1h/4h are conflict filters.
- Entry/SL/TP1/TP2/TP3 are drawn only when the deterministic direction, candle, EMA, ADX, RSI, higher-timeframe and volatility gates pass. Otherwise the report states the exact missing evidence and continues monitoring.
- Support/resistance, local Fibonacci, heuristic FVG/OB zones and a dashed scenario illustration are chart annotations. Scenario lines are not forecasts or guarantees.
- No order placement, modification, closing, `OrderSend` or `CTrade` execution is implemented.

## Verification status
Python unit tests should be run on the branch before use. MetaEditor compilation and a broker demo-terminal test are still required; neither is claimed as completed by the source changes alone. Do not attach to a live account until those checks and demo forward testing are complete.
