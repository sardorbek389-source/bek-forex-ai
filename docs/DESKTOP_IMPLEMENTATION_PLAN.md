# BEK FOREX AI Desktop — implementation plan

## Product decision

Build a Windows desktop application as the primary analysis workstation, and keep Telegram as a remote notification/control companion. Reuse the existing Python analysis engine; do not fork or rewrite the strategy logic.

- Primary instrument: XAU/USD (broker symbol is configurable, e.g. XAUUSD or GOLD).
- Primary market-data source: the user's logged-in MetaTrader 5 terminal and broker feed.
- Fallback market-data source: Twelve Data only when explicitly enabled; it is credit/rate limited.
- Desktop UI: local Windows application. The desktop process owns the scanner, local SQLite database, charts, logs and settings.
- Telegram: optional notifications and remote commands. It is not required to perform a local desktop scan.
- No order placement or account trading endpoints. Read-only analysis only.

## Important limit clarification

Using MT5 broker quotes/candles removes Twelve Data API-credit consumption from the primary market-data path. It does not make the system literally unlimited: broker history/quotes, terminal availability, network, PC uptime and any optional cloud provider still have limits. ChatGPT subscription does not include OpenAI API credits. To avoid per-review OpenAI API charges, the desktop build should support a local model adapter (for example, Ollama) as an optional reviewer; deterministic rules remain authoritative and the model may veto but never invent a trade or price.

## Current repository audit (2026-12-25)

Existing reusable modules:
- `app/advanced_strategies.py`: 18 vote modules across trend, momentum, market structure, price action, SMC/ICT proxies, chart patterns, harmonic/wave heuristics, Wyckoff/VSA proxies, volatility, Fibonacci, market-profile proxy, statistics, Donchian, Ichimoku, Stochastic, CCI and session range.
- `app/scanner.py`: multi-timeframe scan, risk checks, quote freshness/spread checks, entry/SL/TP calculation, chart output and signal confirmation.
- `app/market_data.py`: MT5 HTTP bridge client and Twelve Data fallback/cache.
- `bridge/mt5_bridge.py`: authenticated read-only MT5 HTTP bridge, closed candles and bid/ask.
- `app/storage.py`: SQLite signal history and two-operator Telegram authorization.
- `miniapp/`: Telegram Mini App chart frontend.
- `app/bot.py`: Telegram manual scan and periodic monitoring.

Known integration constraints to resolve before release:
1. `app/main.py` currently requires a Telegram token and starts the bot; a desktop entry point must not require Telegram credentials.
2. `Scanner.scan()` currently blocks a candidate if the OpenAI reviewer is absent or errors. A local reviewer adapter or an explicit, clearly-labelled deterministic-only analysis mode is needed; do not silently claim independent AI review occurred.
3. `app/config.py` has no desktop-specific settings or local-model configuration yet.
4. The MT5 bridge is read-only and already excludes the forming candle. Keep it bound to localhost on Windows; never expose its port directly to the public internet.
5. The Twelve Data cache reduces repeated calls but cannot remove provider quotas. Desktop MT5 mode should fail clearly if the bridge/terminal is disconnected rather than silently switching to a paid API.
6. README, `.env.example` and settings defaults should be reconciled for calendar and reviewer requirements. Missing optional feeds must be labelled unavailable, never fabricated.
7. Existing ML entries in the strategy catalogue are research-only; do not count untrained ML models as votes.

## Desktop screens

1. Overview: MT5 connection, broker symbol, Bid/Ask, spread, last closed candle, current scan state.
2. Live chart: candlesticks, timeframe selector, EMA, RSI, ATR, S/R, FVG, OB and Fibonacci overlays.
3. Strategy laboratory: every family/module vote, rationale, conflicts and unavailable external feeds.
4. Signal workspace: BUY / SELL / NO TRADE, entry, invalidation, SL, TP1–TP3, R:R, quote timestamp and expiry.
5. Backtesting: historical replay, walk-forward split, win rate, profit factor, max drawdown, expectancy and sample size.
6. Journal: all scans, alerts, outcomes, errors and data-source metadata in local SQLite.
7. Settings: broker symbol mapping, MT5 connection, scan cadence, risk limits, optional local reviewer and Telegram notification token.

## Implementation sequence

### Phase A — safe desktop foundation
- Add a separate desktop entry point; preserve `python -m app.main` for the existing bot.
- Add a GUI shell (PySide6) with a background asyncio worker so scans do not freeze the UI.
- Add local configuration and SQLite paths under the user's app-data directory.
- Add a read-only MT5 connection check and explicit source status.
- Do not require Telegram, Twelve Data, OpenAI or FMP to open the desktop.

### Phase B — analysis integration
- Reuse `Scanner` and existing strategy families.
- Separate analysis result from notification delivery.
- Introduce reviewer interface: OpenAI API (optional) or local Ollama (optional); display reviewer state. Never label deterministic-only mode as AI-reviewed.
- Preserve closed-candle, stale-data, bid/ask, spread, risk and signal-expiry gates.
- Display data gaps (footprint/CVD/order book, DXY, real yields, COMEX OI, news) as unavailable until real feeds are configured.

### Phase C — backtesting and validation
- Build a no-lookahead historical replay using closed candles.
- Add walk-forward and out-of-sample testing; include spread, commission and slippage assumptions.
- Report trade count and uncertainty alongside performance metrics.
- Require demo/paper-trading validation before any live-use consideration.

### Phase D — Telegram companion
- Desktop can send qualified alerts to Telegram; local PC must be running for this mode.
- Keep two-account allowlist and current 1-minute scan / 10-minute heartbeat behaviour.
- A separately hosted Telegram service is optional if notifications must continue while the PC is off; that hosted service needs its own persistent data source and may incur hosting/provider costs.

### Phase E — Windows installer
- Package the app as a Windows installer only after the desktop workflow passes tests.
- Include setup checks for Python/runtime, MT5 terminal, broker symbol, local database and optional Ollama.
- Provide logs, safe update/rollback and uninstall.
- Installer must not contain Telegram tokens, API keys or broker credentials.

## Acceptance criteria

- Desktop starts without Telegram or cloud API credentials.
- MT5 disconnected state is explicit; no stale or fabricated quote can produce a signal.
- MT5 mode does not call Twelve Data.
- No OpenAI API call occurs in local-only mode.
- Every signal has closed-candle evidence, strategy-family rationale, broker Bid/Ask, spread, SL/TP, expiry and a recorded timestamp.
- No order execution is implemented.
- Tests cover cache behaviour, stale data, duplicate candle scans, rate limits, strategy votes, risk filters and UI responsiveness.
- Installer is produced only after tests and a Windows MT5 demo run pass.
