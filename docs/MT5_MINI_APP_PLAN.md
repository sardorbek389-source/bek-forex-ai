# MT5 + Telegram Mini App implementation plan

## Product scope

- Telegram bot remains the alert and command interface.
- Telegram Mini App provides interactive candlestick charts for XAU/USD and the supported FX symbols.
- Timeframes: 1m, 5m, 10m, 15m, 30m, 1h, 4h, 1d, 1w, 1mo. The 10m series is resampled from closed 5m candles when the upstream feed does not offer native 10m bars.
- Telegram is the only notification channel in this phase. SMS is explicitly deferred.
- The system is signal-only. It must never submit, modify, or close orders in MT5.

## MT5 connectivity architecture

The official MetaTrader5 Python package communicates with a running desktop MT5 terminal. It is not a normal cloud market-data HTTP API and requires the terminal process. Therefore the recommended topology is:

1. Run the MT5 terminal on the user's Windows PC or a dedicated Windows VPS, logged into the intended broker account.
2. Run a small read-only MT5 bridge beside that terminal. It exposes only health, symbol metadata, quotes, and OHLC candles.
3. Expose the bridge to the Railway bot/API through a private authenticated HTTPS tunnel (for example, Cloudflare Tunnel). Do not expose the MT5 terminal or an unauthenticated bridge directly to the public internet.
4. Configure `MT5_BRIDGE_URL` and a long random `MT5_BRIDGE_TOKEN` as deployment secrets. Never commit broker credentials, bot tokens, API keys, or tunnel credentials.
5. The bridge must use read-only market-data functions. Trading/order functions are out of scope and must not be added.

MT5's Python integration is documented at https://www.mql5.com/en/docs/python_metatrader5. The `initialize()` call connects Python to the installed terminal; a broker account may already be selected and saved in that terminal. Keep account passwords inside the terminal's protected local configuration, not in Telegram or source control.

## Mini App chart

Use TradingView Lightweight Charts (Apache 2.0) as the client-side chart renderer. It is a chart library, not a data vendor: candles must come from the authenticated BEK FOREX AI backend/MT5 bridge. Indicators such as EMA, RSI, MACD, ATR and ADX must be calculated by BEK FOREX AI and passed to the chart separately. The Mini App must validate Telegram WebApp init data server-side before returning user-specific data.

The Mini App must be served over HTTPS and registered with @BotFather using its menu button or Main Mini App configuration.

## Signal quality gates

- Use closed candles only; include the candle timestamp and feed source in every analysis.
- Entry, breakout levels, ATR, SL and TP must all use the same selected timeframe and the same broker feed.
- A high ATR classification alone must not force WAIT. It must affect risk classification and position sizing guidance, while signal confirmation remains strategy-based.
- Do not label confluence as win probability. Do not claim accuracy until a reproducible backtest and forward paper-trading report exists.
- Show a specific WAIT reason and the price/condition that would invalidate or confirm the setup.
- Deduplicate notifications by symbol + timeframe + direction + closed-candle timestamp, per Telegram chat subscription.
- No signal may be sent if MT5 data is stale, spread is unavailable/too wide, the broker symbol cannot be mapped, or candle history is incomplete.

## Rollout stages

1. Fix scanner consistency and WAIT explanations; add deterministic regression tests.
2. Implement read-only MT5 bridge and health checks; verify symbol mapping and broker spread.
3. Add a backend market-data interface so the scanner and Mini App use the same MT5 candles.
4. Add the Telegram Mini App chart, timeframe selector, overlays, and signal markers.
5. Add per-user subscriptions and alert deduplication.
6. Run historical replay/backtests and demo-account paper monitoring before relying on alerts.

## Required user-side setup (later step)

- Windows PC or Windows VPS with the broker's MT5 terminal installed and logged into a demo account first.
- Broker name and exact MT5 server name, plus the broker's symbol names for Gold (often but not always XAUUSD).
- A stable HTTPS route to the Windows bridge. Do not send passwords, tokens, or API keys in chat.
- @BotFather access to configure the Mini App URL after deployment.

## Explicitly not in this phase

- Automatic trade execution.
- SMS delivery.
- Claims of guaranteed or near-100% accuracy.
- Publicly exposing MT5 login credentials or the terminal.

Broker symbol suffixes can be mapped with `MT5_XAU_SYMBOL`, `MT5_XAG_SYMBOL`, `MT5_EURUSD_SYMBOL`, `MT5_GBPUSD_SYMBOL`, `MT5_USDJPY_SYMBOL`, `MT5_AUDUSD_SYMBOL`, `MT5_USDCAD_SYMBOL`, `MT5_USDCHF_SYMBOL`, `MT5_NZDUSD_SYMBOL`, and `MT5_GBPJPY_SYMBOL` in the Windows bridge process environment. Defaults are the common unsuffixed names; confirm them against the broker's Market Watch before use.
