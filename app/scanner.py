from io import BytesIO

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from app.analysis_engine import analyze_timeframe, combine_timeframes, support_resistance
from app.ai_reviewer import AIReviewError, NvidiaTradeReviewer, OpenAITradeReviewer
from app.config import settings
from app.market_data import TwelveDataClient, MarketDataError
from app.strategy_analysis import analyze_previous_24h
from app.storage import SignalStore


class Scanner:
    TIMEFRAMES = ["5min", "15min", "1h", "4h"]
    HORIZON_INTERVALS = {"5m": "5min", "10m": "10min", "15m": "15min", "30m": "30min"}

    def __init__(self, market: TwelveDataClient, store: SignalStore, timeframes: list[str], threshold: int):
        self.market, self.store, self.threshold = market, store, threshold
        self.timeframes = self.TIMEFRAMES
        self.last_chart: bytes | None = None
        self.ai_reviewer = (
            OpenAITradeReviewer(settings.openai_api_key, settings.openai_model, settings.openai_reasoning_effort)
            if settings.openai_api_key else
            NvidiaTradeReviewer(settings.nvidia_api_key, settings.nvidia_model)
            if settings.nvidia_api_key else None
        )
        self.primary_reviewer_name = "OpenAI" if settings.openai_api_key else "NVIDIA"
        self.nvidia_reviewer = (
            NvidiaTradeReviewer(settings.nvidia_api_key, settings.nvidia_model)
            if settings.openai_api_key and settings.nvidia_api_key else None
        )
        self.ai_review_cache: dict[tuple[str, str, str], dict] = {}
        self.last_scan_candle: str | None = None
        self.last_signal_reasons: list[str] = []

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

    async def _ten_minute_candles(self, symbol: str, raw: pd.DataFrame | None = None):
        # Twelve Data's common intraday intervals do not include 10 minutes.
        # Build real 10m OHLC candles from 5m candles, aligned to UTC epoch.
        if raw is None:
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
            df = await self.market.candles(symbol, timeframe, outputsize=500 if timeframe == "5min" else 220)
            df = self._closed_candles(df, timeframe)
            if len(df) < 205:
                raise MarketDataError(f"{timeframe}: tahlil uchun shamlar yetarli emas ({len(df)}).")
            frames[timeframe] = df
            results[timeframe] = analyze_timeframe(df.tail(220))

        selected_interval = self.HORIZON_INTERVALS[horizon]
        if horizon == "10m":
            selected_df = await self._ten_minute_candles(symbol, frames["5min"])
        elif selected_interval in frames:
            selected_df = frames[selected_interval].tail(220)
        else:
            selected_df = await self.market.candles(symbol, selected_interval, outputsize=220)
            selected_df = self._closed_candles(selected_df, selected_interval)
            if len(selected_df) < 205:
                raise MarketDataError(f"{horizon}: tahlil uchun shamlar yetarli emas ({len(selected_df)}).")
        selected = analyze_timeframe(selected_df)
        self.last_scan_candle = str(pd.to_datetime(selected_df.datetime.iloc[-1], utc=True))
        self.last_signal_reasons = []
        combined = combine_timeframes(results, self.threshold)

        # Deep context: evaluate the preceding 24 hours of closed 5-minute candles.
        history_24h = frames["5min"]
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

        risk_label = "HIGH"
        if atr and price > 0:
            volatility_pct = (atr / price) * 100
            risk_label = "LOW" if volatility_pct < 0.20 else "MEDIUM" if volatility_pct < 0.50 else "HIGH"

        # Count independent strategy families; correlated indicators inside one
        # family (for example MACD + RSI) count as one reason, not two.
        higher_1h, higher_4h = results["1h"]["direction"], results["4h"]["direction"]
        mid_15m = results["15min"]["direction"]
        votes = strategy.get("strategy_votes", {})
        buy_votes = sum(value > 0 for value in votes.values())
        sell_votes = sum(value < 0 for value in votes.values())
        buy_reasons = [
            reason for reason in strategy.get("strategy_reasons", [])
            if reason.endswith("BUY")
        ]
        sell_reasons = [
            reason for reason in strategy.get("strategy_reasons", [])
            if reason.endswith("SELL")
        ]
        if higher_1h == "BUY":
            buy_reasons.append("1h timeframe BUY confirmation")
        if higher_4h == "BUY":
            buy_reasons.append("4h timeframe BUY confirmation")
        if higher_1h == "SELL":
            sell_reasons.append("1h timeframe SELL confirmation")
        if higher_4h == "SELL":
            sell_reasons.append("4h timeframe SELL confirmation")

        htf_buy_ok = "BUY" in (higher_1h, higher_4h) and "SELL" not in (higher_1h, higher_4h)
        htf_sell_ok = "SELL" in (higher_1h, higher_4h) and "BUY" not in (higher_1h, higher_4h)
        mid_buy_ok = mid_15m != "SELL"
        mid_sell_ok = mid_15m != "BUY"
        # One clear independent strategy-family vote is enough to form a candidate.
        # Entry-candle, EMA/score, timeframe-conflict, and OpenAI checks still apply.
        buy_ready = buy_votes >= 1 and len(buy_reasons) >= 1 and htf_buy_ok
        sell_ready = sell_votes >= 1 and len(sell_reasons) >= 1 and htf_sell_ok
        candidate = "BUY" if buy_ready and not sell_ready else "SELL" if sell_ready and not buy_ready else "WAIT"
        aligned_reasons = buy_reasons if candidate == "BUY" else sell_reasons if candidate == "SELL" else []
        opposing_reasons = sell_reasons if candidate == "BUY" else buy_reasons if candidate == "SELL" else []
        self.last_signal_reasons = aligned_reasons
        last_entry = selected_df.iloc[-1]
        bullish_entry_candle = float(last_entry.close) > float(last_entry.open)
        bearish_entry_candle = float(last_entry.close) < float(last_entry.open)
        selected_buy_ok = (
            price > selected["ema20"] and selected["score"] >= 1
            and selected["adx"] >= 10 and selected["rsi"] < 72
            and bullish_entry_candle
        )
        selected_sell_ok = (
            price < selected["ema20"] and selected["score"] <= -1
            and selected["adx"] >= 12 and selected["rsi"] > 28
            and bearish_entry_candle
        )

        direction, reason = "WAIT", ""
        if candidate == "BUY":
            if not mid_buy_ok:
                reason = f"BUY uchun 15m qarama-qarshi SELL ko‘rsatmoqda; kirish bloklandi."
            elif not selected_buy_ok:
                reason = f"BUY yo‘nalishida {len(aligned_reasons)} ta mustaqil dalil bor, ammo {horizon} yopilgan sham EMA/score/ADX va bullish candle bilan hali tasdiqlanmadi (score={selected['score']}, ADX={selected['adx']:.1f})."
            else:
                direction = "BUY"
                reason = f"{len(aligned_reasons)} ta aniq BUY strategiya dalili, yuqori timeframe konteksti va {horizon} yopilgan entry sham tasdig‘i mos."
        elif candidate == "SELL":
            if not mid_sell_ok:
                reason = "SELL uchun 15m qarama-qarshi BUY ko‘rsatmoqda; kirish bloklandi."
            elif not selected_sell_ok:
                reason = f"SELL yo‘nalishida {len(aligned_reasons)} ta mustaqil dalil bor, ammo {horizon} yopilgan sham EMA/score/ADX va bearish candle bilan hali tasdiqlanmadi (score={selected['score']}, ADX={selected['adx']:.1f})."
            else:
                direction = "SELL"
                reason = f"{len(aligned_reasons)} ta aniq SELL strategiya dalili, yuqori timeframe konteksti va {horizon} yopilgan entry sham tasdig‘i mos."
        else:
            reason = f"BUY {len(buy_reasons)} / SELL {len(sell_reasons)} aniq strategiya dalili. Yo‘nalish va entry sham tasdig‘i bir tomonga mos kelmadi; signal yuborilmadi."

        ai_review = None
        if direction in ("BUY", "SELL"):
            if not self.ai_reviewer:
                # OpenAI is an optional second opinion, not a hard dependency.
                # The deterministic technical filters can still approve a setup.
                ai_review = {"approved": True, "quality": "not configured", "rationale": "OPENAI_API_KEY sozlanmagan; texnik tasdiqlar asosida davom etildi.", "conflicts": []}
                reason += " OpenAI reviewer sozlanmagan; qaror texnik dalillar asosida berildi."
            else:
                candle_stamp = str(pd.to_datetime(history_24h.datetime.iloc[-1], utc=True))
                cache_key = (symbol, horizon, candle_stamp)
                ai_review = self.ai_review_cache.get(cache_key)
                if ai_review is None:
                    hourly = history_24h.copy()
                    hourly["datetime"] = pd.to_datetime(hourly["datetime"], utc=True)
                    hourly = hourly.set_index("datetime").resample("1h").agg({
                        "open": "first", "high": "max", "low": "min", "close": "last"
                    }).dropna().tail(24).reset_index()
                    hourly["datetime"] = hourly["datetime"].astype(str)
                    recent_5m = history_24h.tail(36)[["datetime", "open", "high", "low", "close"]].copy()
                    recent_5m["datetime"] = recent_5m["datetime"].astype(str)
                    evidence_payload = {
                        "symbol": symbol, "proposed_direction": direction, "entry_timeframe": horizon,
                        "current_price": float(price),
                        "24h_strategy": {
                            "direction": strategy["direction"], "watch_bias": strategy.get("bias"),
                            "structure": strategy.get("structure"), "score": strategy["score"],
                            "strategy_votes": strategy.get("strategy_votes"),
                            "strategy_reasons": strategy.get("strategy_reasons"),
                            "aligned_reasons": aligned_reasons,
                            "opposing_reasons": opposing_reasons,
                            "bars": strategy["bars"],
                            "ema20": strategy["ema20"], "ema50": strategy["ema50"],
                            "atr": strategy["atr"], "high": strategy["range_high"],
                            "low": strategy["range_low"], "support": strategy["support"],
                            "resistance": strategy["resistance"], "fib_382": strategy["fib_382"],
                            "fib_618": strategy["fib_618"], "evidence": strategy["evidence"],
                        },
                        "higher_timeframes": {
                            name: {key: results[name][key] for key in ("direction", "score", "close", "rsi", "adx", "ema20", "ema50", "ema200", "reasons")}
                            for name in ("1h", "4h")
                        },
                        "15m_confirmation": {
                            key: results["15min"][key]
                            for key in ("direction", "score", "close", "rsi", "adx", "ema20", "reasons")
                        },
                        "closed_candle_audit": {
                            "bullish": strategy.get("bullish_candles"),
                            "bearish": strategy.get("bearish_candles"),
                            "bullish_engulfings": strategy.get("bullish_engulfings"),
                            "bearish_engulfings": strategy.get("bearish_engulfings"),
                            "bullish_impulses": strategy.get("bullish_impulses"),
                            "bearish_impulses": strategy.get("bearish_impulses"),
                            "last_five_sequence": strategy.get("last_five_sequence"),
                        },
                        "entry_timeframe_data": {
                            "direction": selected["direction"], "score": selected["score"],
                            "close": selected["close"], "rsi": selected["rsi"],
                            "adx": selected["adx"], "ema20": selected["ema20"],
                            "ema50": selected["ema50"], "reasons": selected["reasons"],
                        },
                        "last_24_hourly_ohlc": hourly.to_dict(orient="records"),
                        "all_closed_5m_ohlc_previous_24h": history_24h[["datetime", "open", "high", "low", "close"]].assign(
                            datetime=history_24h["datetime"].astype(str)
                        ).to_dict(orient="records"),
                        "risk_label": risk_label,
                    }
                    try:
                        ai_review = await self.ai_reviewer.review(evidence_payload)
                        ai_review["provider"] = self.primary_reviewer_name
                    except AIReviewError:
                        # OpenAI outages, rate limits and quota errors trigger NVIDIA NIM fallback.
                        if self.nvidia_reviewer:
                            try:
                                ai_review = await self.nvidia_reviewer.review(evidence_payload)
                                ai_review["provider"] = "NVIDIA"
                            except AIReviewError:
                                ai_review = {
                                    "approved": False, "quality": "weak",
                                    "rationale": "OpenAI va NVIDIA AI tekshiruvi vaqtincha ishlamadi; xavfsizlik uchun signal yuborilmadi.",
                                    "conflicts": [], "provider": "AI unavailable",
                                }
                        else:
                            ai_review = {
                                "approved": False, "quality": "weak",
                                "rationale": "OpenAI ishlamadi va NVIDIA_API_KEY sozlanmagan; xavfsizlik uchun signal yuborilmadi.",
                                "conflicts": [], "provider": "AI unavailable",
                            }
                    self.ai_review_cache[cache_key] = ai_review
                    if len(self.ai_review_cache) > 100:
                        self.ai_review_cache.pop(next(iter(self.ai_review_cache)))
                if not ai_review.get("approved") or ai_review.get("quality") != "strong":
                    direction = "WAIT"
                    reason += f" {ai_review.get('provider', 'AI')} mustaqil tekshiruvi signalni tasdiqlamadi: " + ai_review.get("rationale", "dalil yetarli emas")
                else:
                    reason += f" {ai_review.get('provider', 'AI')} mustaqil reviewer tasdiqladi ({ai_review.get('quality', 'strong')}): {ai_review.get('rationale', '')}"

        # Do not alert on extreme volatility even if directional checks agree.
        if direction in ("BUY", "SELL") and risk_label == "HIGH":
            direction = "WAIT"
            reason += " Risk filtri: ATR/price yuqori, shuning uchun signal bloklandi."

        entry = sl = tp1 = tp2 = tp3 = None
        if direction in ("BUY", "SELL") and atr and atr > 0:
            entry = price
            stop_distance = max(1.5 * atr, price * 0.0005)
            if direction == "BUY":
                sl = entry - stop_distance
                tp1, tp2, tp3 = (entry + stop_distance, entry + 1.5 * stop_distance,
                                entry + 2.0 * stop_distance)
            else:
                sl = entry + stop_distance
                tp1, tp2, tp3 = (entry - stop_distance, entry - 1.5 * stop_distance,
                                entry - 2.0 * stop_distance)

        fmt = lambda x: self._fmt(float(x), symbol)
        if direction == "BUY":
            rows = [f"🥇 {symbol}", "", f"🟢 BUY — Entry: {fmt(entry)}", f"Risk: {risk_label}",
                    f"SL: {fmt(sl)}", f"TP1: {fmt(tp1)}", f"TP2: {fmt(tp2)}",
                    f"TP3: {fmt(tp3)}", "", f"Sabab: {reason}"]
        elif direction == "SELL":
            rows = [f"🥇 {symbol}", "", f"🔴 SELL — Entry: {fmt(entry)}", f"Risk: {risk_label}",
                    f"SL: {fmt(sl)}", f"TP1: {fmt(tp1)}", f"TP2: {fmt(tp2)}",
                    f"TP3: {fmt(tp3)}", "", f"Sabab: {reason}"]
        else:
            # No-trade is an internal state. Do not send the user a WAIT signal.
            rows = [
                f"🥇 {symbol}",
                "",
                "🔎 Tahlil yakunlandi — hozircha tasdiqlangan BUY/SELL yo‘q.",
                "Avtomatik monitoring davom etadi; signal tasdiqlansa darhol xabar beraman.",
                f"Qisqa sabab: {reason}",
                f"1h {higher_1h} | 4h {higher_4h} | 15m {mid_15m} | {horizon} {selected['direction']}",
                f"24h strategiya: BUY {strategy.get('buy_votes', 0)} / SELL {strategy.get('sell_votes', 0)}",
            ]
        if direction in ("BUY", "SELL"):
            rows.extend([
                "",
                f"📡 {'MT5 broker feed' if getattr(self.market, 'mt5_enabled', False) else 'Twelve Data API'}",
                f"🧭 1h: {higher_1h} | 4h: {higher_4h} | 15m: {mid_15m} | {horizon}: {selected['direction']} (score {selected['score']}, ADX {selected['adx']:.1f})",
                f"MTF confluence: {combined['confidence']}/100 (yutuq ehtimoli emas)",
                f"🤖 OpenAI reviewer: {(ai_review or {}).get('quality', 'not run')} — {(ai_review or {}).get('rationale', 'candidate signal yo‘q yoki API sozlanmagan')}",
                "Strategiya dalillari:",
            ])
            rows.extend(f"• {item}" for item in strategy["evidence"][:6])
            if aligned_reasons:
                rows.append("Signalni qo‘llagan mustaqil strategiyalar:")
                rows.extend(f"✓ {item}" for item in aligned_reasons[:6])
            if opposing_reasons:
                rows.append("Qarama-qarshi dalillar:")
                rows.extend(f"⚠ {item}" for item in opposing_reasons[:3])
            if ai_review and ai_review.get("conflicts"):
                rows.append("AI e’tirozlari:")
                rows.extend(f"• {item}" for item in ai_review["conflicts"][:3])
            rows.append(f"\n⏱ Entry timeframe: {horizon} | Kontekst: oldingi 24 soat")
        message = "\n".join(rows)
        chart_levels = {
            "support": strategy["support"], "resistance": strategy["resistance"],
            "fib_382": strategy["fib_382"], "fib_618": strategy["fib_618"],
        }
        self.last_chart = self._make_chart(
            history_24h, symbol, chart_levels, entry, sl, tp1, buy_trigger, sell_trigger, "24h strategy"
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
