# BEK GOLD AI — MT5 chart assistant

## Install
1. MT5: File -> Open Data Folder.
2. Open MQL5 -> Experts.
3. Copy BEK_GOLD_AI_MT5.mq5 into Experts.
4. Open MetaEditor (F4), open the file, compile (F7).
5. In MT5 Navigator, right-click Expert Advisors -> Refresh.
6. Open your broker's Gold chart (XAUUSD, XAUUSDm, GOLD, etc.).
7. Drag BEK_GOLD_AI_MT5 onto the chart and press TAHLIL QILISH.

## Prototype scope
- Button-driven analysis only; no automated orders.
- Reads closed M1/M5/M15/H1/H4 candles.
- EMA/RSI/candle/range vote baseline.
- Draws support/resistance, Fibonacci, heuristic FVG/Order Block, Entry/SL/TP1-TP3 when strict alignment exists, and a dashed scenario.
- If higher timeframes disagree or data is missing, it displays WAIT.

## Important
This is the MT5-native panel and drawing prototype. It is not yet connected to the Python multi-strategy engine or independent AI reviewer in app/. The FVG/OB detection is a simplified price-action proxy, not verified institutional order-flow data. The dashed line is a scenario illustration, not a guaranteed prediction. Backtest and paper-trade before any live use.
