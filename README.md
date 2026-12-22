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
Deploy as a Web Service using render.yaml so the Telegram Mini App can be served over HTTPS. The Blueprint is configured with autoDeploy disabled so the first deployment can be reviewed. Add both required secrets in Render Environment before deploying.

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

## Telegram Mini App + MetaTrader 5

- The same service serves the Telegram Mini App at `/miniapp` and health at `/healthz`.
- Set `MINI_APP_URL` to the public HTTPS URL ending in `/miniapp`; the bot then shows a Mini App launch button.
- Set `MT5_BRIDGE_URL` and `MT5_BRIDGE_TOKEN` to use the authenticated read-only Windows MT5 bridge. If both are absent, Twelve Data is used as a clearly labelled fallback.
- The Mini App validates Telegram `initData` server-side and offers 1m, 5m, 10m, 15m, 30m, 1h, 4h, 1d, 1w and 1mo charts.
- The MT5 bridge is in `bridge/` and must run on Windows next to the logged-in MT5 terminal. Run `powershell -ExecutionPolicy Bypass -File bridge/start_bridge.ps1`; enter the same `MT5_BRIDGE_TOKEN` configured in hosting. Keep the local bridge behind an authenticated HTTPS tunnel.
- No order execution endpoints are included. Telegram alerts only; SMS is deferred.

- Auto-alert subscriptions are stored per Telegram chat, market and timeframe. Use **TANLANGAN BOZORNI KUZATISH** after choosing a market and horizon; **AUTO SIGNAL OFF** removes that chat's subscriptions.
- The documented default confluence threshold is 80/100. This is an agreement score, not a win probability.
