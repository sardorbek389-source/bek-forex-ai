# BEK FOREX AI

Telegram-first Forex analysis bot. XAU/USD (Gold) is the primary instrument; additional FX symbols can be requested.

## Current capabilities
- Twelve Data market-data adapter (API key required).
- Multi-timeframe analysis (default 15m, 1h, 4h).
- EMA trend, RSI, MACD, Bollinger Bands, ATR, ADX, Fibonacci zones, breakout/retest, swing-structure and liquidity-sweep heuristics.
- Candlestick reversal/continuation pattern checks.
- Evidence-based consensus: returns BUY/SELL only when the configured confidence threshold and multi-timeframe checks pass; otherwise reports NO TRADE.
- Telegram controls for Gold scan, other FX symbols, history and bot status.
- SQLite signal audit history.

## Important limitations
This is an analysis and paper-signal tool, not an execution bot. It does not place trades or guarantee results. SMC/order-block and chart-pattern detection are rule-based approximations, not institutional order-flow data or computer-vision chart recognition. News sentiment, ML/XGBoost, walk-forward validation and a verified backtest suite are not yet implemented. Do not treat confidence as a probability of profit.

## Local run
1. Python 3.11+.
2. Create and activate a virtual environment.
3. Install dependencies with pip install -r requirements.txt.
4. Copy .env.example to .env; set TELEGRAM_BOT_TOKEN and TWELVEDATA_API_KEY.
5. Run python -m app.main.

## Render
Create a Background Worker from this repository. Render reads render.yaml; add both secrets under Environment. Keep autoDeploy disabled until you have reviewed the first deployment. A persistent disk or managed database is recommended if signal history must survive restarts; SQLite on an ephemeral worker filesystem is not durable.

## Data provider
The app currently uses Twelve Data time_series endpoint. Confirm your Twelve Data plan supports the requested symbols and intervals, including XAU/USD. API limits may restrict frequent scans.
