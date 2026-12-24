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
- Manual **TAHLIL QILISH** button plus automatic re-analysis on every newly opened M1 candle (which means the previous M1 candle has closed); no automated orders.
- Reads closed M1/M5/M15/H1/H4 candles.
- EMA/RSI/candle/range vote baseline.
- Draws support/resistance, Fibonacci, heuristic FVG/Order Block, Entry/SL/TP1-TP3 when strict alignment exists, and a dashed scenario.
- It accumulates consecutive M1 confirmations for a candidate direction (3 by default). Until confirmation, the panel reports that evidence is being collected and does not draw Entry/SL/TP levels.
- If higher timeframes disagree or candle history is missing, it keeps monitoring and explains that confirmation/data is not ready rather than presenting a trade entry.

## Important
This is the MT5-native panel and drawing prototype. It is not yet connected to the Python multi-strategy engine or independent AI reviewer in app/. The FVG/OB detection is a simplified price-action proxy, not verified institutional order-flow data. The dashed line is a scenario illustration, not a guaranteed prediction. Backtest and paper-trade before any live use.


## Continuous monitoring
`AutoAnalyzeOnNewM1Bar` defaults to `true`. Keep MT5 running and connected to the broker; the EA checks when a new M1 candle begins, then analyzes the newly closed candle and the five timeframe snapshots. `ConfirmedBarsRequired` defaults to 3 consecutive aligned M1 checks before a BUY/SELL plan is drawn. This is a simple persistence filter in the prototype, not a statistical guarantee. The current chart button still allows an immediate manual scan.
