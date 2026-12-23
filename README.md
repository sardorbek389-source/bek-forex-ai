# BEK FOREX AI

Private-use, single-operator Gold research bot. It analyzes closed market candles and sends an alert only after the rule engine and an independent AI reviewer agree. It does not execute trades.

## Analysis pipeline

1. Monitor XAU/USD Gold only. The bot binds to its first private Telegram operator and automatically starts Gold monitoring on `/start` (no market/timeframe menu or subscription button).
2. Re-scan XAU/USD every minute; the entry timeframe is 1m. Confirmations are counted only across distinct closed 1-minute candles, never repeated cached scans.
3. Evaluate closed candles across 1m/5m/15m/1h/4h; 1m is the execution/entry timeframe while higher frames provide directional context. The strategy laboratory groups trend, momentum, price action, SMC/ICT proxies, BOS/liquidity sweeps, FVG/displacement, chart patterns, Wyckoff spring/upthrust, Fibonacci, volatility, mean reversion, regression, Donchian, Ichimoku, Stochastic, CCI, volume-weighted and session-range methods. Each family emits at most one directional vote; overlapping methods are consolidated to avoid double-counting.
4. Require at least three independent strategy-family votes in one direction, aligned 1h and 4h context, no 15m opposition, a fresh closed 1-minute entry candle and an independent strong AI review.
5. Send qualified entry evidence to the configured OpenAI Responses API model with high reasoning effort. The reviewer can veto but cannot create a trade, alter prices, or bypass deterministic filters. Only a `strong` approval is accepted. Missing API key, API failure or unclear response fails closed to WAIT.
6. Alerts require the same BUY/SELL across two different closed 1-minute candles. Repeated scans of the same cached candle do not count. The scheduled scanner runs every 60 seconds. An entry is valid for the next two 1-minute candles only; after that, cancel it rather than chase the market. WAIT/errors are logged silently.
7. Telegram receives the full analysis, the strongest aligned strategy reasons, unavailable-feed notices and chart. SMS is sent only for a newly confirmed signal, to no more than two configured phone numbers.

Data limitations are explicit: true footprint/order-book/CVD, COMEX open interest, economic news/calendar, DXY and Treasury real-yield confirmation are not inferred from spot OHLC candles. They remain unavailable until their dedicated data feeds are configured. XGBoost/Random Forest/LSTM/HMM/reinforcement-learning models are research-only until a clean historical dataset, walk-forward training and out-of-sample validation are in place; untrained models never vote. A live bid/ask quote with timestamp and an acceptable spread is mandatory; entries use Ask for BUY and Bid for SELL. The entry must show a closed-candle breakout/retest and cannot be chased if already extended. Signals show exact Tashkent issue time, last closed 1m candle, broker Bid/Ask, a narrow retest entry zone, and a two-candle entry expiry. BUY uses Ask and SELL uses Bid. The 1m stop is placed beyond the recent 8-candle swing with an ATR buffer; TP1/TP2/TP3 are 1R/1.5R/2R. TP1 candle/minute pace is a statistical estimate only, never a guaranteed arrival time. USD high-impact releases block entries 30 minutes before through 20 minutes after the event. The FMP calendar returns UTC timestamps. The confluence score is agreement between technical families/timeframes, not a probability of winning. Every family must be validated with out-of-sample backtests and paper trading; no model or indicator guarantees profitable trades.

## Market data

- Preferred: authenticated, read-only MT5 bridge connected to the user's broker terminal.
- Fallback: Twelve Data API.
- When MT5 is connected, the bot uses broker candles and quotes; otherwise it labels Twelve Data as the source.
- The 1-minute entry timeframe uses native closed 1m OHLC candles. The 10-minute timeframe is resampled from closed 5-minute OHLC candles.

## Required environment

- `TELEGRAM_BOT_TOKEN`
- Either `MT5_BRIDGE_URL` + `MT5_BRIDGE_TOKEN`, or `TWELVEDATA_API_KEY`
- `OPENAI_API_KEY` for independent AI review and any BUY/SELL alert. ChatGPT subscription does not include API usage; API billing is separate.
- `FMP_API_KEY` for the USD economic calendar. Required by default: without a working calendar feed, BUY/SELL signals are blocked.
- `SIGNAL_SMS_TO` for SMS recipients (comma-separated, maximum two).

Recommended OpenAI defaults:
- `OPENAI_MODEL=gpt-6.3-astra`
- `OPENAI_REASONING_EFFORT=high`
- `REQUIRE_ECONOMIC_CALENDAR=true` (fail closed)
- `CALENDAR_BLACKOUT_BEFORE_MINUTES=30`
- `CALENDAR_BLACKOUT_AFTER_MINUTES=20`
- `MAX_QUOTE_AGE_SECONDS=20`
- `MAX_GOLD_SPREAD=0.60` (USD)

## Economic calendar

- Provider: Financial Modeling Prep (FMP) stable Economic Calendar endpoint.
- Only USD/US events are used for XAU/USD; high-impact events block new entries 30 minutes before and 20 minutes after by default.
- Calendar timestamps are UTC and displayed in Asia/Tashkent time in bot reports.
- Investing.com does not provide a public API; use an authorised data provider rather than scraping its website. Trading Economics offers live calendar API access but its listed Standard plan is substantially more expensive.

## Uzbekistan SMS

Eskiz is the preferred SMS gateway for Uzbekistan:
- `ESKIZ_EMAIL`
- `ESKIZ_PASSWORD`
- `ESKIZ_FROM` (use the sender ID assigned/approved for the Eskiz account)
- `SIGNAL_SMS_TO` (phone numbers in international digits format, e.g. 998...)

Eskiz credentials are stored only in hosting environment variables, never in source code. Eskiz's current website states a 95 UZS standard domestic SMS price and 100 free test SMS on registration; its service terms say the service is for legal entities, so check eligibility and sender-ID approval with Eskiz before relying on it. If Eskiz is not configured, optional Twilio credentials can be used as fallback; Twilio's Uzbekistan guidance notes carrier restrictions, including Ucell sender-ID requirements.

## Other environment variables

- `DEFAULT_SYMBOL=XAU/USD`
- `SIGNAL_TIMEFRAMES=1min,5min,15min,1h,4h`
- `MIN_SIGNAL_CONFIDENCE=80` (displayed confluence threshold)
- `SCAN_COOLDOWN_SECONDS=30`
- `DATABASE_PATH=data/bek_forex.sqlite3`
- `MINI_APP_URL` (public HTTPS URL ending in `/miniapp`)
- `MT5_BRIDGE_URL`, `MT5_BRIDGE_TOKEN`
- Optional Twilio fallback: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`

## Run locally

Python 3.11+:
1. `pip install -r requirements.txt`
2. Copy `.env.example` to `.env` and fill the required values.
3. `python -m app.main`

## Render

Deploy as a Web Service using `render.yaml`. Add all required secrets in the Render Environment section. The blueprint has auto-deploy disabled so the first deployment can be reviewed. A paid service plan and persistent disk may incur hosting charges.

## Telegram controls

- `/start` — bind the private operator, enable XAU/USD monitoring and run the first analysis.
- `/signal` — run a fresh manual Gold analysis.
- `/stop` — stop automatic monitoring for the operator.

## Telegram Mini App + MetaTrader 5

- The same service serves the Mini App at `/miniapp` and health at `/healthz`.
- Set `MINI_APP_URL` to the public HTTPS URL ending in `/miniapp`.
- The Mini App validates Telegram `initData` server-side and offers 1m, 5m, 10m, 15m, 30m, 1h, 4h, 1d, 1w and 1mo charts.
- Run `bridge/start_bridge.ps1` on Windows next to the logged-in MT5 terminal. Expose the localhost bridge only through an authenticated HTTPS tunnel; do not open its port directly to the public internet.
- No order execution endpoints are included.

## Risk notice

This is an analysis and alerting tool, not financial advice or an execution system. Forex and gold trading can lose money; spreads, slippage, gaps, broker feed differences and API delays can invalidate levels. AI review is a second opinion, not proof of edge. Backtest on historical data and paper-trade before considering any live use.
