# BEK FOREX AI — expanded market analysis

The desktop branch evaluates closed MT5 candles across M1, M5, M15, M30, H1, H4 and D1, then exports bounded read-only annotations to the MT5 Common Files overlay.

## Implemented OHLC-derived analysis

- Existing 19 strategy-family voting engine: trend/EMA, momentum/RSI/MACD, ADX/DMI, price action, SMC/ICT proxies, market structure, M/W, harmonic swing-ratio heuristic, Bollinger squeeze, mean reversion, Fibonacci, Wyckoff spring/upthrust, tick-volume weighted-price proxy, regression, Donchian, Ichimoku, Stochastic, CCI and session range.
- Pattern lab: M/W, triple tops/bottoms, head-and-shoulders and inverse H&S; doji, engulfing, hammer/rejection, shooting-star/rejection, inside/outside bars, piercing/dark-cloud, harami, morning/evening star, soldiers/crows, marubozu and spinning top candidates.
- Structure/SMC candidates: HH/HL, LH/LL, BOS, CHoCH, equal highs/lows, liquidity sweeps, three-candle FVG and displacement-based order-block proxies, plus OTE reference levels.
- Harmonic candidates: AB=CD, Gartley, Bat, Butterfly, Crab, Shark and Cypher ratio screens.
- Elliott five-swing impulse geometry candidate; it does not claim a definitive wave count.
- Wyckoff spring/upthrust and limited VSA effort/result candidates where MT5 tick-volume is available.
- Gann ATR/time projection reference levels (not full square-of-nine or diagonal fan geometry).
- Classical triangle/wedge candidate screens; EMA 9/20/50/100/200, Bollinger bands, Donchian levels, RSI, Williams %R, ROC, ATR, ADX and DMI snapshots.
- Fibonacci retracements/extensions, previous-day levels, daily pivots, rolling range levels and regression-channel references.
- MT5 chart overlay draws green BUY, red SELL, gold Fibonacci and neutral grey horizontal price annotations with labels. It remains read-only and never places orders.

## Candidate versus confirmed

A catalog entry is not itself a detector. The pattern lab reports candidate, forming, or confirmed states where applicable. Ratio matches and simplified geometry are research-grade heuristics, not institutional-grade pattern recognition and not standalone trade signals. The 19-family strategy votes remain separate from descriptive pattern annotations.

## Data-dependent methods

- Tick-volume-based VSA/volume-weighted calculations are broker tick-volume proxies, not centralized exchange volume.
- True footprint and bid/ask delta/CVD require classified trade/tick data. Spot CFD ticks may not represent centralized traded volume.
- Level-2 order book requires the broker to expose market depth; many XAUUSD CFD feeds do not.
- Futures open interest and COT require a separate futures/CFTC data feed.
- DXY, real yields, silver, COMEX futures and news/fundamentals require synchronized external feeds.
- ML methods must not vote until a timestamp-clean training dataset, leakage controls, walk-forward validation and out-of-sample tests exist.

Unavailable feeds are identified rather than fabricated from OHLC candles.

## Validation still required

- GitHub Actions Python tests and Windows packaging must pass on the latest commit.
- MetaEditor compilation of mt5/BEK_FOREX_AI_Overlay.mq5 must be checked.
- Live MT5 smoke test on a connected demo feed, including reconnect, closed-candle refresh, NO TRADE state and chart annotations.
- Visual check for label overlap and chart-object count on M1/M5.
- No Setup.exe is considered final until those checks pass.