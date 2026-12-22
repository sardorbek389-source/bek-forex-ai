from io import BytesIO

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from app.analysis_engine import analyze_timeframe, combine_timeframes, support_resistance
from app.market_data import TwelveDataClient, MarketDataError
from app.strategy_analysis import analyze_previous_24h
from app.storage import SignalStore


class Scanner:
    TIMEFRAMES = ["1min", "5min", "15min", "1h", "4h"]
    HORIZON_INTERVALS = {"5m": "5min", "10m": "10min", "15m": "15min", "30m": "30min"}

    def __init__(self, market: TwelveDataClient, store: SignalStore, timeframes: list[str], threshold: int):
        self.market, self.store, self.threshold = market, store, threshold
        self.timeframes = self.TIMEFRAMES
        self.last_chart: bytes | None = None

    @staticmethod
    def _fmt(value: float, symbol: str) -> str:
        decimals = 3 if "JPY" in symbol else 2 if symbol in ("XAU/USD", "XAG/USD") else 5
        return f"{value:.{decimals}f}"

    @staticmethod
    def _closed_candles(df: pd.DataFrame, interval: str) -> pd.DataFrame:
        durations = {
            "1min": pd.Timedelta(minutes=1), "5min": pd.Timedelta(minutes=5),
            "15min": pd.Timedelta(minutes=15), "30min": pd.Timedelta(minutes=30),
            "1h": pd.Timedelta(hours=1), "4h": pd.Timedelta(hours=4),
        }
        duration = durations.get(interval)
        if duration is None or df.empty or "datetime" not in df.columns:
            return df
        result = df.copy()
        result["datetime"] = pd.to_datetime(result["datetime"], utc=True, errors="coerce")
        result = result.dropna(subset=["datetime"])
        if result.empty:
            return result
        now = pd.Timestamp.now(tz="UTC")
        last_start = result["datetime"].iloc[-1]
        if last_start + duration > now:
            result = result.iloc[:-1]
        return result.reset_index(drop=True)

    async def _ten_minute_candles(self, symbol: str):
        # Twelve Data's common intraday intervals do not include 10 minutes.
        # Build real 10m OHLC candles from 5m candles, aligned to UTC epoch.
        raw = await self.market.candles(symbol, "5min", outputsize=500)
        raw = self._closed_candles(raw, "5min")
        if "datetime" not in raw.columns:
            raise MarketDataError("10m shamlarini tuzish uchun vaqt ustuni topilmadi.")
        data = raw.copy()
        data["datetime"] = pd.to_datetime(data["datetime"], utc=True, errors="coerce")
        data = data.dropna(subset=["datetime"]).set_index("datetime")
        grouped = data.resample("10min", origin="epoch", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna()
        # Discard the currently forming 10m candle.
        if not grouped.empty:
            now = pd.Timestamp.now(tz="UTC")
            if grouped.index[-1] + pd.Timedelta(minutes=10) > now:
                grouped = grouped.iloc[:-1]
        grouped = grouped.reset_index().rename(columns={"index": "datetime"})
        if len(grouped) < 205:
            raise MarketDataError(
                f"10m tahlili uchun kamida 205 ta to‘liq sham kerak; {len(grouped)} ta olindi."
            )
        return grouped

    async def scan(self, symbol: str, horizon: str = "5m") -> str:
        if horizon not in self.HORIZON_INTERVALS:
            raise MarketDataError(f"Qo‘llab-quvvatlanmaydigan muddat: {horizon}")
        results, frames = {}, {}
        for timeframe in self.timeframes:
            df = await self.market.candles(symbol, timeframe, outputsize=220)
            df = self._closed_candles(df, timeframe)
            if len(df) < 205:
                raise MarketDataError(f"{timeframe}: tahlil uchun shamlar yetarli emas ({len(df)}).")
            frames[timeframe] = df
            results[timeframe] = analyze_timeframe(df)

        selected_interval = self.HORIZON_INTERVALS[horizon]
        if horizon == "10m":
            selected_df = await self._ten_minute_candles(symbol)
        elif selected_interval in frames:
            selected_df = frames[selected_interval]
        else:
            selected_df = await self.market.candles(symbol, selected_interval, outputsize=220)
            selected_df = self._closed_candles(selected_df, selected_interval)
            if len(selected_df) < 205:
                raise MarketDataError(f"{horizon}: tahlil uchun shamlar yetarli emas ({len(selected_df)}).")
        selected = analyze_timeframe(selected_df)
        combined = combine_timeframes(results, self.threshold)

        # Deep context: evaluate the preceding 24 hours of closed 5-minute candles.
        history_24h = await self.market.candles(symbol, "5min", outputsize=400)
        history_24h = self._closed_candles(history_24h, "5min")
        strategy = analyze_previous_24h(history_24h)

        # A signal is based on the full 24h strategy context, then confirmed by
        # higher-timeframe direction and the selected entry timeframe. Avoid the
        # old double-breakout gate, which made valid setups almost impossible.
        price = selected["close"]
        atr = selected["atr"]
        levels = support_resistance(selected_df, lookback=20)
        buffer = max(0.10 * atr, price * 0.00003) if atr and atr > 0 else price * 0.0001
        buy_trigger = levels["resistance"] + buffer
        sell_trigger = levels["support"] - buffer

        candidate = strategy["direction"]
        higher = [results[x]["direction"] for x in ("1h", "4h")]
        htf_buy_ok = "BUY" in higher and "SELL" not in higher
        htf_sell_ok = "SELL" in higher and "BUY" not in higher
        selected_buy_ok = (
            price > selected["ema20"] and selected["score"] >= 2
            and selected["adx"] >= 15
        )
        selected_sell_ok = (
            price < selected["ema20"] and selected["score"] <= -2
            and selected["adx"] >= 15
        )

        direction, reason = "WAIT", ""
        if candidate == "BUY":
            if not htf_buy_ok:
                reason = f"24h BUY bias bor, lekin 1h/4h tasdig‘i to‘liq emas (1h={higher[0]}, 4h={higher[1]})."
            elif not selected_buy_ok:
                reason = "24h BUY bias tasdiqlandi; entry timeframe'da EMA20, momentum va ADX tasdig‘ini kutyapmiz."
            else:
                direction = "BUY"
                reason = f"24h BUY strategy (score {strategy['score']}), 1h/4h yo‘nalishi va {horizon} momentum tasdiqlandi."
        elif candidate == "SELL":
            if not htf_sell_ok:
                reason = f"24h SELL bias bor, lekin 1h/4h tasdig‘i to‘liq emas (1h={higher[0]}, 4h={higher[1]})."
            elif not selected_sell_ok:
                reason = "24h SELL bias tasdiqlandi; entry timeframe'da EMA20, momentum va ADX tasdig‘ini kutyapmiz."
            else:
                direction = "SELL"
                reason = f"24h SELL strategy (score {strategy['score']}), 1h/4h yo‘nalishi va {horizon} momentum tasdiqlandi."
        else:
            reason = "24 soatlik strategiya hozircha yo‘nalish bermadi; bozor strukturasi va momentumni kuzatyapmiz."

        risk_label = "HIGH"
        if atr and price > 0:
            volatility_pct = (atr / price) * 100
            risk_label = "LOW" if volatility_pct < 0.20 else "MEDIUM" if volatility_pct < 0.50 else "HIGH"

        if direction in ("BUY", "SELL") and risk_label == "HIGH":
            reason += " Volatillik yuqori: pozitsiya hajmini kamaytirish kerak."

        entry = sl = tp = None
        if direction in ("BUY", "SELL") and atr and atr > 0:
            entry = price
            stop_distance = max(1.5 * atr, price * 0.0005)
            if direction == "BUY":
                sl, tp = entry - stop_distance, entry + 1.5 * stop_distance
            else:
                sl, tp = entry + stop_distance, entry - 1.5 * stop_distance

        fmt = lambda x: self._fmt(float(x), symbol)
        if direction == "BUY":
            rows = [f"🥇 {symbol}", "", f"🟢 BUY — {fmt(entry)}", f"Risk: {risk_label}",
                    f"SL: {fmt(sl)}", f"TP: {fmt(tp)}", "", f"Sabab: {reason}"]
        elif direction == "SELL":
            rows = [f"🥇 {symbol}", "", f"🔴 SELL — {fmt(entry)}", f"Risk: {risk_label}",
                    f"SL: {fmt(sl)}", f"TP: {fmt(tp)}", "", f"Sabab: {reason}"]
        else:
            rows = [f"🥇 {symbol}", "", "🟡 WAIT — hozir kirmang",
                    f"Risk: {risk_label}", "", f"Sabab: {reason}"]
            if strategy["direction"] == "BUY":
                rows.append(f"Kuzatiladigan zona: {fmt(strategy['fib_382'])}–{fmt(strategy['fib_618'])}; keyingi breakout: {fmt(buy_trigger)}.")
            elif strategy["direction"] == "SELL":
                rows.append(f"Kuzatiladigan zona: {fmt(strategy['fib_618'])}–{fmt(strategy['fib_382'])}; keyingi breakout: {fmt(sell_trigger)}.")
        rows.extend([
            "",
            "🧠 OLDINGI 24 SOAT STRATEGIYA TAHLILI",
            f"Yo‘nalish: {strategy['direction']} | Score: {strategy['score']} | Shamlar: {strategy['bars']}",
            f"24h High: {fmt(strategy['range_high'])} | Low: {fmt(strategy['range_low'])}",
            f"Support: {fmt(strategy['support'])} | Resistance: {fmt(strategy['resistance'])}",
            f"EMA20: {fmt(strategy['ema20'])} | EMA50: {fmt(strategy['ema50'])} | RSI: {strategy['rsi']:.1f}",
            f"Fibonacci 38.2%: {fmt(strategy['fib_382'])} | 61.8%: {fmt(strategy['fib_618'])}",
            "Strategiya dalillari:",
        ])
        rows.extend(f"• {item}" for item in strategy["evidence"][:8])
        rows.append(f"\n⏱ Entry timeframe: {horizon} | Asosiy kontekst: oldingi 24 soat")
        message = "\n".join(rows)
        chart_levels = {
            "support": strategy["support"], "resistance": strategy["resistance"],
            "fib_382": strategy["fib_382"], "fib_618": strategy["fib_618"],
        }
        self.last_chart = self._make_chart(
            history_24h, symbol, chart_levels, entry, sl, tp, None, None, "24h strategy"
        )
        self.store.add(symbol, direction, combined["confidence"], message)
        return message

    @staticmethod
    def _make_chart(df, symbol, levels, entry=None, sl=None, tp=None,
                    buy_trigger=None, sell_trigger=None, horizon="5m"):
        view = df.tail(288).copy()
        close = view.close
        ema20 = close.ewm(span=20, adjust=False).mean()
        ema50 = close.ewm(span=50, adjust=False).mean()
        fig, ax = plt.subplots(figsize=(11, 5))
        ax.plot(range(len(view)), close, label="Close", linewidth=1.5)
        ax.plot(range(len(view)), ema20, label="EMA20", linewidth=1)
        ax.plot(range(len(view)), ema50, label="EMA50", linewidth=1)
        ax.axhline(levels["support"], linestyle="--", label="Support")
        ax.axhline(levels["resistance"], linestyle="--", label="Resistance")
        if "fib_382" in levels:
            ax.axhline(levels["fib_382"], linestyle=":", label="Fib 38.2%")
        if "fib_618" in levels:
            ax.axhline(levels["fib_618"], linestyle=":", label="Fib 61.8%")
        for value, label in ((buy_trigger, "BUY trigger"), (sell_trigger, "SELL trigger"),
                             (entry, "ENTRY"), (sl, "SL"), (tp, "TP")):
            if value is not None:
                ax.axhline(value, linestyle=":", label=label)
        ax.set_title(f"{symbol} | {horizon} technical map")
        ax.set_xlabel("Recent candles")
        ax.set_ylabel("Price")
        ax.grid(True, alpha=.2)
        ax.legend(loc="best", fontsize=8)
        fig.tight_layout()
        output = BytesIO()
        fig.savefig(output, format="png", dpi=140)
        plt.close(fig)
        return output.getvalue()
