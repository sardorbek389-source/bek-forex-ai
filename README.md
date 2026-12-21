# BEK FOREX AI

Telegram bot for rule-based XAU/USD (Gold) market analysis. It can scan on demand or monitor Gold every 15 minutes for Telegram chats that enable AUTO SCAN.

## Implemented
- Twelve Data candle feed.
- Multi-timeframe analysis on 15m, 1h and 4h by default.
- EMA 20/50/200 trend structure, RSI, MACD, ATR and ADX.
- 20-candle breakout and strong-candle confirmation.
- Conservative consensus: BUY/SELL requires all configured timeframes to agree, ADX >= 18 on each timeframe, and the configured confluence threshold. Otherwise NO TRADE.
- ATR-based indicative Entry, Stop Loss and TP1/TP2/TP3 levels.
- Telegram manual scan, other FX pair scan, signal history and persistent auto-scan subscriptions in SQLite.

The displayed confluence score measures agreement between timeframes. It is NOT a probability of winning, expected return, or verified accuracy. This version does not include a trained ML model, live news sentiment, institutional order-flow/SMC data, broker spread checks, or validated backtests. Do not interpret simple indicator rules as guaranteed AI predictions.

## Environment
Required:
- TELEGRAM_BOT_TOKEN
- TWELVEDATA_API_KEY

Optional:
- DEFAULT_SYMBOL (default XAU/USD)
- SIGNAL_TIMEFRAMES (default 15min,1h,4h)
- MIN_SIGNAL_CONFIDENCE (default 100)
- SCAN_COOLDOWN_SECONDS (default 30)
- DATABASE_PATH (default data/bek_forex.sqlite3)

## Run locally
Python 3.11+:
1. pip install -r requirements.txt
2. Copy .env.example to .env and fill both required keys.
3. python -m app.main

## Render
Deploy as a Background Worker using render.yaml. The Blueprint is configured with autoDeploy disabled so the first deployment can be reviewed. Add both required secrets in Render Environment before deploying.

## Telegram controls
- /start — show menu
- /signal — scan XAUUSD
- SIGNAL OLISH — scan XAUUSD
- BOSHQA FOREX JUFTLIKLARI — then send a pair such as EUR/USD
- AUTO SCAN ON — subscribe this chat to 15-minute XAUUSD monitoring
- AUTO SCAN OFF — stop scheduled alerts
- SIGNAL TARIXI — recent analysis history

## Risk notice
This is educational analysis software, not financial advice or an execution system. It does not place trades. Forex and gold trading can lose money, data may be delayed or unavailable, and market gaps/slippage can invalidate levels. No system can promise 100% or near-100% safety. Paper-test and independently verify every level before considering a trade. SQLite history on Render's ephemeral filesystem may be lost on redeploy unless persistent storage is configured.
