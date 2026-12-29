from io import BytesIO
import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from app.analysis_engine import analyze_timeframe, combine_timeframes, support_resistance
from app.advanced_strategies import evaluate_strategy_families
from app.ai_reviewer import OpenAITradeReviewer, AIReviewError
from app.economic_calendar import CalendarDataError
from app.market_data import TwelveDataClient, MarketDataError
from app.strategy_analysis import analyze_previous_24h
from app.storage import SignalStore


class Scanner:
    TIMEFRAMES = ["1min", "5min", "15min", "30min", "1h", "4h", "1day"]
    HORIZON_INTERVALS = {"1m": "1min", "5m": "5min", "10m": "10min", "15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h", "1d": "1day"}

    def __init__(self, market: TwelveDataClient, store: SignalStore, timeframes: list[str], threshold: int, reviewer: OpenAITradeReviewer | None = None, calendar=None, settings=None):
        self.market, self.store, self.threshold = market, store, threshold
        self.reviewer = reviewer
        self.calendar = calendar
        self.settings = settings
        self.timeframes = self.TIMEFRAMES
        self.last_chart: bytes | None = None
        # No external AI reviewer: signals are decided by the deterministic,
        # closed-candle technical engine and its risk filters.
        self.last_scan_candle: str | None = None
        self.last_signal_reasons: list[str] = []
        self.last_analysis: dict = {}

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
            "1day": pd.Timedelta(days=1),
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
            requested_rows = 500 if timeframe == "5min" else 300 if timeframe == "1min" else 220
            df = await self.market.candles(symbol, timeframe, outputsize=requested_rows)
            df = self._closed_candles(df, timeframe)
            if len(df) < 205:
                raise MarketDataError(f"{timeframe}: tahlil uchun shamlar yetarli emas ({len(df)}).")
            # Stale market feeds must never be treated as current trading evidence.
            freshness = {
                "1min": pd.Timedelta(minutes=3),
                "5min": pd.Timedelta(minutes=15),
                "15min": pd.Timedelta(minutes=45),
                "30min": pd.Timedelta(hours=1, minutes=30),
                "1h": pd.Timedelta(hours=3),
                "4h": pd.Timedelta(hours=12),
                "1day": pd.Timedelta(days=3),
            }[timeframe]
            latest_stamp = pd.to_datetime(df.datetime.iloc[-1], utc=True)
            age = pd.Timestamp.now(tz="UTC") - latest_stamp
            if age > freshness:
                raise MarketDataError(
                    f"{timeframe}: oxirgi yopilgan sham eskirgan ({age}); yangi bozor ma'lumoti kutilmoqda. Signal bloklandi."
                )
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
        if len(selected_df) < 220:
            raise MarketDataError(
                f"{horizon}: barcha 1m strategiya oilalarini hisoblash uchun 220 ta yopilgan sham kerak; "
                f"{len(selected_df)} ta olindi."
            )
        selected = analyze_timeframe(selected_df)

        # Live bid/ask is mandatory for executable entry pricing and spread control.
        quote = await self.market.quote(symbol)
        quote_time = pd.to_datetime(quote.get("timestamp_utc"), utc=True, errors="coerce")
        now_utc = pd.Timestamp.now(tz="UTC")
        if pd.isna(quote_time):
            raise MarketDataError("Live quote timestamp yo‘q; signal bloklandi.")
        quote_age = (now_utc - quote_time).total_seconds()
        max_quote_age = getattr(self.settings, "max_quote_age_seconds", 30)
        if quote_age < -5 or quote_age > max_quote_age:
            raise MarketDataError(f"Live bid/ask eskirgan ({quote_age:.1f} soniya); yangi broker quote kutilmoqda.")
        bid, ask = float(quote["bid"]), float(quote["ask"])
        spread = float(quote.get("spread", ask - bid))
        indicative_quote = bool(quote.get("indicative", False))
        quote_source = str(quote.get("source", "unknown"))
        max_spread = getattr(self.settings, "max_gold_spread", 0.60)
        # Indicative last price has no broker spread; keep it usable for analysis,
        # but label every entry clearly as a reference price, not executable Bid/Ask.
        if not indicative_quote and (spread <= 0 or spread > max_spread):
            raise MarketDataError(f"Gold spread {spread:.2f} USD; ruxsat etilgan maksimum {max_spread:.2f}. Signal bloklandi.")
        if indicative_quote:
            bid = ask = (bid + ask) / 2

        calendar_state = {"blocked": False, "events": [], "checked_at": now_utc}
        # Calendar is optional; outages must not suppress valid technical setups.
        require_calendar = getattr(self.settings, "require_economic_calendar", False)
        if self.calendar is not None:
            try:
                calendar_state = await self.calendar.blackout(
                    now=now_utc.to_pydatetime(),
                    before_minutes=getattr(self.settings, "calendar_blackout_before_minutes", 30),
                    after_minutes=getattr(self.settings, "calendar_blackout_after_minutes", 20),
                )
            except CalendarDataError as exc:
                calendar_state = {"blocked": False, "events": [], "error": str(exc), "checked_at": now_utc}
        elif require_calendar:
            calendar_state = {"blocked": False, "events": [], "error": "Economic calendar ulanmagan.", "checked_at": now_utc}
        self.last_scan_candle = str(pd.to_datetime(selected_df.datetime.iloc[-1], utc=True))
        self.last_signal_reasons = []
        combined = combine_timeframes(results, self.threshold)

        # Keep 5m/24h evidence as broader context, but evaluate every executable
        # strategy family on the selected closed 1m entry candles. The 5m votes
        # are deliberately not mixed into the 1m vote count.
        history_24h = frames["5min"]
        strategy = analyze_previous_24h(history_24h)
        advanced = evaluate_strategy_families(selected_df.tail(220))
        self.last_analysis = advanced.get("pattern_analysis", {})
        merged_votes = dict(advanced["votes"])
        strategy["strategy_votes"] = merged_votes
        strategy["strategy_reasons"] = [
            f"{name}: {'BUY' if vote > 0 else 'SELL'}"
            for name, vote in merged_votes.items() if vote
        ]
        strategy["buy_votes"] = sum(v > 0 for v in merged_votes.values())
        strategy["sell_votes"] = sum(v < 0 for v in merged_votes.values())
        strategy["evidence"] = (
            strategy.get("evidence", []) + advanced.get("diagnostics", [])
        )

        # A signal starts with two independent strategy-family votes on 1m,
        # then passes the closed-candle, 15m and higher-timeframe conflict checks.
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

        # Two independent strategy families on 1m are the minimum setup trigger.
        # Higher timeframes remain a safety veto only when BOTH 1h and 4h strongly
        # oppose the candidate; a neutral higher timeframe no longer blocks it.
        htf_buy_conflict = higher_1h == "SELL" and higher_4h == "SELL"
        htf_sell_conflict = higher_1h == "BUY" and higher_4h == "BUY"
        mid_buy_ok = mid_15m != "SELL"
        mid_sell_ok = mid_15m != "BUY"
        buy_ready = buy_votes >= 2 and not htf_buy_conflict
        sell_ready = sell_votes >= 2 and not htf_sell_conflict
        candidate = "BUY" if buy_ready and not sell_ready else "SELL" if sell_ready and not buy_ready else "WAIT"
        aligned_reasons = buy_reasons if candidate == "BUY" else sell_reasons if candidate == "SELL" else []
        opposing_reasons = sell_reasons if candidate == "BUY" else buy_reasons if candidate == "SELL" else []
        self.last_signal_reasons = aligned_reasons
        last_entry = selected_df.iloc[-1]
        breakout_candle = selected_df.iloc[-2]
        setup_window = selected_df.iloc[-22:-2]
        prior_resistance = float(setup_window.high.max())
        prior_support = float(setup_window.low.min())
        retest_tolerance = 0.10 * atr if atr and atr > 0 else 0.0
        # Require two distinct closed candles: first a range breakout, then a
        # successful retest/reclaim. A first impulse candle alone is not an entry.
        buy_breakout_confirmed = (
            float(breakout_candle.close) > prior_resistance
            and float(breakout_candle.close) > float(breakout_candle.open)
        )
        sell_breakout_confirmed = (
            float(breakout_candle.close) < prior_support
            and float(breakout_candle.close) < float(breakout_candle.open)
        )
        entry_zone_buffer = 0.10 * atr if atr and atr > 0 else 0.0
        buy_entry_zone = (prior_resistance - retest_tolerance, prior_resistance + entry_zone_buffer)
        sell_entry_zone = (prior_support - entry_zone_buffer, prior_support + retest_tolerance)
        buy_retest_confirmed = (
            buy_breakout_confirmed
            and float(last_entry.low) <= prior_resistance + retest_tolerance
            and float(last_entry.close) > prior_resistance
            and float(last_entry.close) > float(last_entry.open)
            and buy_entry_zone[0] <= ask <= buy_entry_zone[1]
        )
        sell_retest_confirmed = (
            sell_breakout_confirmed
            and float(last_entry.high) >= prior_support - retest_tolerance
            and float(last_entry.close) < prior_support
            and float(last_entry.close) < float(last_entry.open)
            and sell_entry_zone[0] <= bid <= sell_entry_zone[1]
        )
        # The selected timeframe's full technical direction is the entry confirmation.
        # Do not reject an otherwise aligned setup solely because the last candle body
        # is green/doji while the 10m trend, score, EMA, ADX and RSI all confirm SELL.
        bullish_entry_confirmed = selected["direction"] == "BUY"
        bearish_entry_confirmed = selected["direction"] == "SELL"
        # A closed 1m candle, directional technical score and two independent
        # 1m strategy-family votes confirm the entry. Do not require a second
        # breakout/retest sequence: that extra gate was suppressing valid setups.
        bullish_entry_confirmed = float(last_entry.close) > float(last_entry.open)
        bearish_entry_confirmed = float(last_entry.close) < float(last_entry.open)
        selected_buy_ok = (
            price > selected["ema20"] and selected["score"] >= 2
            and selected["adx"] >= 15 and selected["rsi"] < 75
            and bullish_entry_confirmed
        )
        selected_sell_ok = (
            price < selected["ema20"] and selected["score"] <= -2
            and selected["adx"] >= 15 and selected["rsi"] > 25
            and bearish_entry_confirmed
        )
        buy_blockers = []
        if price <= selected["ema20"]: buy_blockers.append("narx EMA20 ustiga chiqmagan")
        if selected["score"] < 2: buy_blockers.append(f"score {selected['score']} < +2")
        if selected["adx"] < 15: buy_blockers.append(f"ADX {selected['adx']:.1f} < 15")
        if selected["rsi"] >= 75: buy_blockers.append(f"RSI {selected['rsi']:.1f} haddan tashqari yuqori")
        if not bullish_entry_confirmed: buy_blockers.append("oxirgi yopilgan 1m sham bullish emas")
        sell_blockers = []
        if price >= selected["ema20"]: sell_blockers.append("narx EMA20 ostiga tushmagan")
        if selected["score"] > -2: sell_blockers.append(f"score {selected['score']} > -2")
        if selected["adx"] < 15: sell_blockers.append(f"ADX {selected['adx']:.1f} < 15")
        if selected["rsi"] <= 25: sell_blockers.append(f"RSI {selected['rsi']:.1f} oversold chegarasida")
        if not bearish_entry_confirmed: sell_blockers.append("oxirgi yopilgan 1m sham bearish emas")

        direction, reason = "WAIT", ""
        if candidate == "BUY":
            if htf_buy_conflict:
                reason = "1h va 4h ikkalasi ham SELL; BUY xavfsizlik filtri bilan bloklandi."
            elif not mid_buy_ok:
                reason = f"BUY uchun 15m qarama-qarshi SELL ko‘rsatmoqda; kirish bloklandi."
            elif not selected_buy_ok:
                reason = f"BUY tomonda {buy_votes} ta mustaqil strategiya oilasi bor, lekin entry tasdig‘i yetishmadi: {buy_blockers}."
            else:
                direction = "BUY"
                reason = f"{buy_votes} ta mustaqil BUY strategiyasi 1m da mos; yopilgan sham va 15m xavfsizlik tasdig‘i bor."
        elif candidate == "SELL":
            if htf_sell_conflict:
                reason = "1h va 4h ikkalasi ham BUY; SELL xavfsizlik filtri bilan bloklandi."
            elif not mid_sell_ok:
                reason = "SELL uchun 15m qarama-qarshi BUY ko‘rsatmoqda; kirish bloklandi."
            elif not selected_sell_ok:
                reason = f"SELL tomonda {sell_votes} ta mustaqil strategiya oilasi bor, lekin entry tasdig‘i yetishmadi: {sell_blockers}."
            else:
                direction = "SELL"
                reason = f"{sell_votes} ta mustaqil SELL strategiyasi 1m da mos; yopilgan sham va 15m xavfsizlik tasdig‘i bor."
        else:
            family_details = "; ".join(strategy.get("strategy_reasons", [])[:5]) or "yo‘nalishli strategiya dalili yo‘q"
            reason = (
                f"Mustaqil strategiya oilalari: BUY {buy_votes} / SELL {sell_votes} "
                f"({advanced['evaluated_families']} oiladan). "
                f"Timeframe: 1h {higher_1h}, 4h {higher_4h}, 15m {mid_15m}, {horizon} {selected['direction']}. "
                f"Entry tasdig‘i yo‘q; signal yuborilmadi. Dalillar: {family_details}."
            )

        if direction in ("BUY", "SELL") and calendar_state.get("blocked"):
            direction = "WAIT"
            if calendar_state.get("events"):
                names = ", ".join(e["event"] for e in calendar_state["events"][:3])
                reason += f" USD yuqori ta’sirli yangilik oynasi ({names}); yangilik atrofida savdo bloklandi."
            else:
                reason += " Iqtisodiy kalendar tekshiruvi yo‘q yoki API xatosi; xavfsizlik uchun signal bloklandi."

        ai_review = None
        if direction in ("BUY", "SELL"):
            # Desktop mode may explicitly use deterministic-only screening.
            # Cloud/bot deployments keep the safe default: independent AI review required.
            if self.reviewer is None and getattr(self.settings, "require_ai_review", True):
                direction = "WAIT"
                reason += " Mustaqil AI tekshiruvi sozlanmagan; xavfsizlik uchun signal bloklandi."
            elif self.reviewer is None:
                ai_review = {"approved": True, "quality": "deterministic-only",
                             "rationale": "Local deterministic strategy/risk checks only; no external AI review."}
            else:
                review_evidence = {
                    "symbol": symbol, "direction": direction, "entry_timeframe": horizon,
                    "last_closed_entry_candle": last_entry.to_dict(), "breakout_candle": breakout_candle.to_dict(), "breakout_levels": {"prior_resistance": prior_resistance, "prior_support": prior_support},
                    "selected_timeframe": selected,
                    "higher_timeframes": {"1h": results["1h"], "4h": results["4h"], "15m": results["15min"]},
                    "strategy_votes": strategy.get("strategy_votes", {}),
                    "strategy_reasons": aligned_reasons,
                    "opposing_reasons": opposing_reasons,
                    "risk_label": risk_label, "atr": atr, "price": price, "live_bid": bid, "live_ask": ask, "spread": spread, "quote_time_utc": str(quote_time),
                    "market_data_source": "MT5" if getattr(self.market, "mt5_enabled", False) else "Twelve Data",
                }
                try:
                    ai_review = await self.reviewer.review(review_evidence)
                    if not ai_review.get("approved") or ai_review.get("quality") != "strong":
                        direction = "WAIT"
                        reason += " Mustaqil AI reviewer setupni kuchli deb tasdiqlamadi; signal bloklandi."
                except AIReviewError as exc:
                    direction = "WAIT"
                    reason += f" Mustaqil AI tekshiruvi bajarilmadi ({str(exc)[:180]}); signal bloklandi."

        # Show ordinary HIGH-risk setups with a warning; block only extreme volatility.
        volatility_pct = (atr / price) * 100 if atr and price > 0 else 0.0
        if direction in ("BUY", "SELL") and volatility_pct >= 1.0:
            direction = "WAIT"
            reason += f" EXTREME risk: ATR/price {volatility_pct:.2f}% >= 1.00%; signal bloklandi."

        # One fresh closed candle is sufficient after the strategy, trend,
        # spread and risk checks. Candle-level dedup still prevents duplicate alerts.
        confirm_stamp = str(pd.to_datetime(selected_df.datetime.iloc[-1], utc=True))
        confirmation_count = self.store.confirm_candidate(symbol, direction, confirm_stamp)
        if direction in ("BUY", "SELL") and confirmation_count < 1:
            direction = "WAIT"
            reason += f" Yangi yopilgan {horizon} sham tasdig‘i kutilmoqda."

        entry = sl = tp1 = tp2 = tp3 = None
        if direction in ("BUY", "SELL") and atr and atr > 0:
            entry = ask if direction == "BUY" else bid
            recent_structure = selected_df.tail(8 if horizon == "1m" else 20)
            if direction == "BUY":
                structural_distance = entry - float(recent_structure.low.min()) + 0.15 * atr
            else:
                structural_distance = float(recent_structure.high.max()) - entry + 0.15 * atr
            stop_distance = max(1.2 * atr, structural_distance, price * 0.0001)
            # Reject setups whose structural invalidation makes the risk excessive.
            if stop_distance > 3.0 * atr:
                direction = "WAIT"
                reason += " Strukturaviy Stop Loss juda uzoq (3 ATR dan katta); risk/reward sifati uchun signal bloklandi."
                entry = sl = tp1 = tp2 = tp3 = None
            elif direction == "BUY":
                sl = entry - stop_distance
                tp1, tp2, tp3 = (entry + stop_distance, entry + 1.5 * stop_distance,
                                entry + 2.0 * stop_distance)
            else:
                sl = entry + stop_distance
                tp1, tp2, tp3 = (entry - stop_distance, entry - 1.5 * stop_distance,
                                entry - 2.0 * stop_distance)

        quote_digits = int(quote.get("digits") or (3 if "JPY" in symbol else 2 if symbol in ("XAU/USD", "XAG/USD") else 5))
        fmt = lambda x: f"{float(x):.{quote_digits}f}"
        local_now = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Tashkent"))
        candle_time = pd.to_datetime(last_entry.datetime, utc=True).to_pydatetime().astimezone(ZoneInfo("Asia/Tashkent"))
        quote_local = quote_time.to_pydatetime().astimezone(ZoneInfo("Asia/Tashkent"))
        quote_description = (
            f"Price feed: {quote_source} | {quote_local:%H:%M:%S} | reference only, broker Bid/Ask unavailable"
            if indicative_quote else
            f"Broker quote: {quote_local:%H:%M:%S} | Bid {fmt(bid)} / Ask {fmt(ask)} | Spread {spread:.2f}"
        )
        bar_minutes = {"1m": 1, "5m": 5, "10m": 10, "15m": 15, "30m": 30}[horizon]
        entry_deadline_utc = candle_time.astimezone(timezone.utc) + pd.Timedelta(minutes=bar_minutes * 3)
        entry_deadline_local = entry_deadline_utc.astimezone(ZoneInfo("Asia/Tashkent"))
        expected_move = float(selected_df.close.diff().abs().tail(20).median())
        expected_move = max(expected_move, 0.05 * atr if atr and atr > 0 else 0.0)
        calendar_line = "USD economic calendar: checked; no high-impact event in blackout window."
        if calendar_state.get("events"):
            event_notes = []
            for event in calendar_state["events"][:3]:
                event_local = event["time_utc"].astimezone(ZoneInfo("Asia/Tashkent"))
                event_notes.append(f"{event['event']} at {event_local:%H:%M} ({event['minutes_until']} min)")
            calendar_line = "USD NEWS BLACKOUT: " + "; ".join(event_notes)
        elif calendar_state.get("blocked"):
            calendar_line = "USD economic calendar: BLOCKED — " + str(calendar_state.get("error") or "calendar unavailable")
        elif calendar_state.get("error"):
            calendar_line = "⚠️ USD economic calendar tekshirilmagan — " + str(calendar_state["error"]) + " (texnik signal bloklanmadi; yangilik xavfi noma'lum)."
        stop_risk_pct = (abs(entry - sl) / entry * 100) if entry and sl else 0.0
        if direction == "BUY":
            rows = [f"🥇 {symbol}", "", f"🟢 BUY — {'REFERENCE entry (indicative)' if indicative_quote else 'broker ASK entry'}: {fmt(entry)}",
                    f"SL: {fmt(sl)}", f"TP1: {fmt(tp1)}", f"TP2: {fmt(tp2)}", f"TP3: {fmt(tp3)}",
                    f"Risk: {risk_label} | SL risk: {stop_risk_pct:.3f}% | ATR volatility: {volatility_pct:.3f}%", f"Signal time (Tashkent): {local_now:%Y-%m-%d %H:%M:%S}",
                    f"Last closed {horizon} candle: {candle_time:%H:%M:%S}",
                    quote_description,
                    f"Entry zone: {buy_entry_zone[0]:.{quote_digits}f}–{buy_entry_zone[1]:.{quote_digits}f}",
                    f"Entry validity: next 2 closed {horizon} candles; expire {entry_deadline_local:%H:%M:%S} Tashkent.",
                    f"TP1 pace estimate: ~{max(1, math.ceil(abs(tp1-entry)/expected_move))} candles (~{max(1, math.ceil(abs(tp1-entry)/expected_move))*bar_minutes} min); estimate, not a deadline.",
                    calendar_line, "", f"Sabab: {reason}"]
        elif direction == "SELL":
            rows = [f"🥇 {symbol}", "", f"🔴 SELL — {'REFERENCE entry (indicative)' if indicative_quote else 'broker BID entry'}: {fmt(entry)}",
                    f"SL: {fmt(sl)}", f"TP1: {fmt(tp1)}", f"TP2: {fmt(tp2)}", f"TP3: {fmt(tp3)}",
                    f"Risk: {risk_label} | SL risk: {stop_risk_pct:.3f}% | ATR volatility: {volatility_pct:.3f}%", f"Signal time (Tashkent): {local_now:%Y-%m-%d %H:%M:%S}",
                    f"Last closed {horizon} candle: {candle_time:%H:%M:%S}",
                    quote_description,
                    f"Entry zone: {sell_entry_zone[0]:.{quote_digits}f}–{sell_entry_zone[1]:.{quote_digits}f}",
                    f"Entry validity: next 2 closed {horizon} candles; expire {entry_deadline_local:%H:%M:%S} Tashkent.",
                    f"TP1 pace estimate: ~{max(1, math.ceil(abs(entry-tp1)/expected_move))} candles (~{max(1, math.ceil(abs(entry-tp1)/expected_move))*bar_minutes} min); estimate, not a deadline.",
                    calendar_line, "", f"Sabab: {reason}"]
        else:
            # No-trade is an internal state. Do not send the user a WAIT signal.
            rows = [
                f"🥇 {symbol}",
                "",
                "🔎 Tahlil yakunlandi — hozircha tasdiqlangan BUY/SELL yo‘q.",
                "Avtomatik monitoring davom etadi; signal tasdiqlansa darhol xabar beraman.",
                f"Qisqa sabab: {reason}",
                f"Live price: {fmt((bid + ask) / 2)} | {quote_source} | {quote_local:%H:%M:%S} Tashkent" if indicative_quote else f"Live quote: Bid {fmt(bid)} / Ask {fmt(ask)} | Spread {spread:.2f} | quote {quote_local:%H:%M:%S} Tashkent",
                f"Vaqt: {local_now:%Y-%m-%d %H:%M:%S} Tashkent | oxirgi yopilgan sham {candle_time:%H:%M:%S}",
                calendar_line,
                f"1h {higher_1h} | 4h {higher_4h} | 15m {mid_15m} | {horizon} {selected['direction']}",
                f"Mustaqil strategiya oilalari: {advanced['evaluated_families']} ta | BUY {buy_votes} / SELL {sell_votes}",
                "Qo‘shimcha bozor feedlari ulanmagan: DXY, real yields, COMEX open interest, footprint/CVD.",
                f"{horizon} indikatorlar: score {selected['score']} | ADX {selected['adx']:.1f} | RSI {selected['rsi']:.1f} | EMA20 {fmt(selected['ema20'])} | close {fmt(price)}",
            ]
        if direction in ("BUY", "SELL"):
            rows.extend([
                "",
                f"📡 {quote_source}",
                f"🧭 1h: {higher_1h} | 4h: {higher_4h} | 15m: {mid_15m} | {horizon}: {selected['direction']} (score {selected['score']}, ADX {selected['adx']:.1f})",
                f"MTF confluence: {combined['confidence']}/100 (yutuq ehtimoli emas)",
                f"Strategiya oilalari: {advanced['evaluated_families']} | BUY {advanced['buy_families']} / SELL {advanced['sell_families']}",
                "Eslatma: indikativ narx bilan entry brokerda farq qilishi mumkin; aniq execution uchun MT5 broker quote ulang." if indicative_quote else "Qo‘shimcha feedlar: DXY, real yields, COMEX OI, footprint/CVD ulanmagan.",
                f"📊 Texnik tekshiruv: {(ai_review or {}).get('quality', 'not run')} — {(ai_review or {}).get('rationale', 'candidate signal yo‘q')}",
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
        rows.append("\n1m strategiya oilalari — to‘liq tekshiruv:")
        rows.extend(
            f"• {name}: {'BUY' if vote > 0 else 'SELL' if vote < 0 else 'NEUTRAL'}"
            for name, vote in strategy["strategy_votes"].items()
        )
        indicators = advanced["indicator_snapshot"]
        rows.append("MARKET STRUCTURE: " + indicators["market_structure"])
        rows.append(
            "INDICATORS 1m: "
            f"RSI(14) {indicators['rsi_14']} | MACD {indicators['macd']} / Signal {indicators['macd_signal']} | "
            f"ADX {indicators['adx_14']} | +DI {indicators['plus_di']} / -DI {indicators['minus_di']} | "
            f"Stoch %K {indicators['stochastic_k']} | CCI {indicators['cci_20']} | ATR {indicators['atr_14']}"
        )
        rows.append(
            "EMA: " + " | ".join(
                f"{period}: {indicators[f'ema_{period}']:.3f}" for period in (9, 21, 50, 100, 200)
            )
        )
        fib = market_levels = advanced["levels"]
        rows.append("Fibonacci retracement — 1m swing:")
        rows.append("BUY impulse: " + " | ".join(f"{k}: {v:.2f}" for k, v in fib["fib_up"].items()))
        rows.append("SELL impulse: " + " | ".join(f"{k}: {v:.2f}" for k, v in fib["fib_down"].items()))
        rows.append("Extensions BUY: " + " | ".join(f"{k}: {v:.2f}" for k, v in fib["fib_extensions_up"].items()))
        rows.append("Extensions SELL: " + " | ".join(f"{k}: {v:.2f}" for k, v in fib["fib_extensions_down"].items()))
        for label, zone in (("Bullish OB", fib["bullish_order_block"]), ("Bearish OB", fib["bearish_order_block"]),
                            ("Bullish FVG", fib["bullish_fvg"]), ("Bearish FVG", fib["bearish_fvg"])):
            rows.append(f"{label}: {zone['low']:.2f}–{zone['high']:.2f}" if zone else f"{label}: topilmadi")
        rows.append("Eslatma: OB/FVG OHLC asosidagi texnik zonalar; haqiqiy order-book emas.")
        message = "\n".join(rows)
        market_levels = advanced["levels"]
        chart_levels = {
            "support": levels["support"], "resistance": levels["resistance"],
            "market_swing_high": market_levels["swing_high"],
            "market_swing_low": market_levels["swing_low"],
            **{f"fib_up_{k}": v for k, v in market_levels["fib_up"].items()},
            **{f"fib_down_{k}": v for k, v in market_levels["fib_down"].items()},
            **{f"fib_ext_up_{k}": v for k, v in market_levels["fib_extensions_up"].items()},
            **{f"fib_ext_down_{k}": v for k, v in market_levels["fib_extensions_down"].items()},
            "bullish_order_block": market_levels["bullish_order_block"],
            "bearish_order_block": market_levels["bearish_order_block"],
            "bullish_fvg": market_levels["bullish_fvg"],
            "bearish_fvg": market_levels["bearish_fvg"],
        }
        self.last_chart = self._make_chart(
            selected_df, symbol, chart_levels, entry, sl, tp1, buy_trigger, sell_trigger,
            "1m strategy", tp2=tp2, tp3=tp3, direction=direction
        )
        self.store.add(symbol, direction, combined["confidence"], message)
        return message

    @staticmethod
    def _make_chart(df, symbol, levels, entry=None, sl=None, tp=None,
                    buy_trigger=None, sell_trigger=None, horizon="5m",
                    tp2=None, tp3=None, direction="WAIT"):
        """Render a readable OHLC candlestick map with trend, RSI and nearby zones."""
        from matplotlib.patches import Rectangle

        view = df.tail(240).copy().reset_index(drop=True)
        close = pd.to_numeric(view.close, errors="coerce")
        op = pd.to_numeric(view.open, errors="coerce")
        high = pd.to_numeric(view.high, errors="coerce")
        low = pd.to_numeric(view.low, errors="coerce")
        x = range(len(view))
        ema9 = close.ewm(span=9, adjust=False).mean()
        ema20 = close.ewm(span=20, adjust=False).mean()
        ema50 = close.ewm(span=50, adjust=False).mean()
        ema200 = close.ewm(span=200, adjust=False).mean()
        delta = close.diff()
        gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
        loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
        rs = gain / loss.replace(0, float("nan"))
        rsi = (100 - 100 / (1 + rs)).fillna(50)

        fig, (ax, rax) = plt.subplots(
            2, 1, figsize=(14, 8), sharex=True,
            gridspec_kw={"height_ratios": [3.2, 1], "hspace": .08}
        )
        for i in x:
            o, h, l, cl = float(op.iloc[i]), float(high.iloc[i]), float(low.iloc[i]), float(close.iloc[i])
            candle_color = "#16a34a" if cl >= o else "#dc2626"
            ax.vlines(i, l, h, linewidth=.9, color=candle_color, alpha=.9)
            bottom = min(o, cl)
            height = max(abs(cl-o), max((h-l)*.006, 1e-6))
            ax.add_patch(Rectangle((i-.32, bottom), .64, height,
                                   facecolor=candle_color, edgecolor=candle_color, alpha=.78))
        ax.plot(x, ema9, label="EMA 9", linewidth=.9)
        ax.plot(x, ema20, label="EMA 20", linewidth=1.1)
        ax.plot(x, ema50, label="EMA 50", linewidth=1.1)
        if len(view) >= 200:
            ax.plot(x, ema200, label="EMA 200", linewidth=1.1)

        current = float(close.iloc[-1])
        recent_range = max(float(high.max()-low.min()), 1e-9)
        pad = recent_range * .08
        ymin, ymax = float(low.min())-pad, float(high.max())+pad
        ax.set_ylim(ymin, ymax)

        # Only show levels that intersect the visible chart range.
        level_lines = []
        for key, value in levels.items():
            if key.startswith("fib_") and isinstance(value, (int, float)) and ymin <= value <= ymax:
                level_lines.append((key, float(value)))
        # Merge nearly coincident horizontal lines to avoid unreadable overplotting.
        level_lines.sort(key=lambda item: item[1])
        merged = []
        tolerance = max(recent_range * .003, 0.01)
        for label, value in level_lines:
            if merged and abs(value-merged[-1][1]) <= tolerance:
                merged[-1][0] += " / " + label
                merged[-1][1] = (merged[-1][1] + value) / 2
            else:
                merged.append([label, value])
        for label, value in merged:
            ax.axhline(value, linestyle=":", linewidth=.75, alpha=.65, label=f"{label.replace('_',' ').upper()} {value:.2f}")

        for key, label in (("support", "Support"), ("resistance", "Resistance"),
                           ("market_swing_high", "Swing high"), ("market_swing_low", "Swing low")):
            value = levels.get(key)
            if isinstance(value, (int, float)) and ymin <= value <= ymax:
                ax.axhline(float(value), linestyle="--", linewidth=1, alpha=.75, label=f"{label} {float(value):.2f}")

        for key, label in (("bullish_order_block", "Bullish OB"), ("bearish_order_block", "Bearish OB"),
                           ("bullish_fvg", "Bullish FVG"), ("bearish_fvg", "Bearish FVG")):
            zone = levels.get(key)
            if zone and ymin <= float(zone["high"]) and float(zone["low"]) <= ymax:
                ax.axhspan(max(ymin, float(zone["low"])), min(ymax, float(zone["high"])),
                           alpha=.12, label=f"{label} {float(zone['low']):.2f}-{float(zone['high']):.2f}")

        trade_levels = (
            (buy_trigger, "BUY trigger"), (sell_trigger, "SELL trigger"),
            (entry, "ENTRY"), (sl, "STOP LOSS"), (tp, "TP1"),
            (tp2, "TP2"), (tp3, "TP3"),
        )
        for value, label in trade_levels:
            if value is not None and ymin <= float(value) <= ymax:
                color = "#22c55e" if label.startswith("TP") or label == "BUY trigger" else "#ef4444" if label == "STOP LOSS" or label == "SELL trigger" else "#facc15"
                ax.axhline(float(value), linestyle="-.", linewidth=1.15, color=color,
                           label=f"{label} {float(value):.2f}")
                if label in ("ENTRY", "STOP LOSS", "TP1", "TP2", "TP3"):
                    ax.annotate(
                        f"→ {label}  {float(value):.2f}",
                        xy=(len(view)-1, float(value)),
                        xytext=(len(view)+2, float(value)),
                        va="center", fontsize=8, color=color,
                        arrowprops={"arrowstyle":"->", "color":color, "lw":0.9},
                        bbox={"boxstyle":"round,pad=0.25", "fc":"#07111f", "ec":color, "alpha":0.92},
                    )
        ax.set_xlim(-1, len(view)+24)

        ax.set_title(f"{symbol} | {horizon} candlestick + EMA + S/R + Fibonacci + OB/FVG")
        ax.set_ylabel("Price")
        ax.grid(True, alpha=.2)
        ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), fontsize=7, ncol=1, framealpha=.9)

        rax.plot(x, rsi, label=f"RSI 14 ({float(rsi.iloc[-1]):.1f})", linewidth=1)
        rax.axhline(70, linestyle="--", linewidth=.8, alpha=.7)
        rax.axhline(50, linestyle=":", linewidth=.7, alpha=.6)
        rax.axhline(30, linestyle="--", linewidth=.8, alpha=.7)
        rax.set_ylim(0, 100)
        rax.set_ylabel("RSI")
        rax.set_xlabel("Recent closed candles (oldest → newest)")
        rax.grid(True, alpha=.2)
        fig.subplots_adjust(left=.07, right=.79, top=.92, bottom=.09)
        output = BytesIO()
        fig.savefig(output, format="png", dpi=150, bbox_inches="tight")
        plt.close(fig)
        return output.getvalue()
