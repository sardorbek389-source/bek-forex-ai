"""MT5-native multi-timeframe adapter for the existing Python strategy engine.

Consumes only closed candles read from the local MT5 terminal. It deliberately
returns analysis and levels only; it never creates or modifies orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import pandas as pd

from app.advanced_strategies import evaluate_strategy_families
from app.analysis_engine import analyze_timeframe


TIMEFRAMES = ("1m", "5m", "15m", "1h", "4h")
MT5_TIMEFRAMES = {"1m": "M1", "5m": "M5", "15m": "M15", "1h": "H1", "4h": "H4"}
MIN_BARS = 220
MAX_AGE_SECONDS = {"1m": 180, "5m": 900, "15m": 2700, "1h": 10800, "4h": 43200}


@dataclass
class PanelResult:
    direction: str
    entry: float | None
    stop_loss: float | None
    tp1: float | None
    tp2: float | None
    tp3: float | None
    report: str


def _closed_frame(frame: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    required = {"datetime", "open", "high", "low", "close"}
    if not required.issubset(frame.columns):
        raise ValueError(f"{timeframe}: OHLC/time ustunlari yetishmaydi.")
    data = frame.copy()
    data["datetime"] = pd.to_datetime(data["datetime"], utc=True, errors="coerce")
    for col in ("open", "high", "low", "close"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=["datetime", "open", "high", "low", "close"])
    data = data.sort_values("datetime").drop_duplicates("datetime").reset_index(drop=True)
    if len(data) < MIN_BARS:
        raise ValueError(f"{timeframe}: {MIN_BARS} ta yopilgan sham kerak; {len(data)} ta mavjud.")
    latest = data.datetime.iloc[-1]
    age = (pd.Timestamp.now(tz="UTC") - latest).total_seconds()
    if age < -5 or age > MAX_AGE_SECONDS[timeframe]:
        raise ValueError(f"{timeframe}: ma'lumot eskirgan yoki kelajak vaqti ({age:.0f}s); signal bloklandi.")
    return data.tail(500).reset_index(drop=True)


def analyze_mt5_frames(frames: dict[str, pd.DataFrame], quote: dict, symbol: str = "XAUUSD") -> PanelResult:
    normalized: dict[str, pd.DataFrame] = {}
    base: dict[str, dict] = {}
    advanced: dict[str, dict] = {}
    for tf in TIMEFRAMES:
        if tf not in frames:
            raise ValueError(f"{tf}: timeframe ma'lumoti yuborilmadi.")
        normalized[tf] = _closed_frame(frames[tf], tf)
        base[tf] = analyze_timeframe(normalized[tf].tail(220))
        advanced[tf] = evaluate_strategy_families(normalized[tf].tail(220))

    bid, ask = float(quote["bid"]), float(quote["ask"])
    spread = ask - bid
    if bid <= 0 or ask <= bid or spread > 0.60:
        raise ValueError(f"Broker quote/spread yaroqsiz: spread={spread:.3f}; signal bloklandi.")
    quote_time = pd.to_datetime(quote.get("timestamp_utc"), utc=True, errors="coerce")
    quote_age = (pd.Timestamp.now(tz="UTC") - quote_time).total_seconds() if not pd.isna(quote_time) else float("inf")
    if pd.isna(quote_time) or quote_age < -5 or quote_age > 30:
        raise ValueError("Broker Bid/Ask quote eskirgan yoki vaqt belgisi noto'g'ri; signal bloklandi.")

    m1 = advanced["1m"]
    votes = m1["votes"]
    buy_votes = sum(v > 0 for v in votes.values())
    sell_votes = sum(v < 0 for v in votes.values())
    higher_buy_conflict = base["1h"]["direction"] == "SELL" and base["4h"]["direction"] == "SELL"
    higher_sell_conflict = base["1h"]["direction"] == "BUY" and base["4h"]["direction"] == "BUY"
    candidate = "BUY" if buy_votes >= 2 and not higher_buy_conflict and sell_votes == 0 else (
        "SELL" if sell_votes >= 2 and not higher_sell_conflict and buy_votes == 0 else "WAIT"
    )
    selected = base["1m"]
    last = normalized["1m"].iloc[-1]
    price = float(selected["close"])
    atr = float(selected["atr"])
    direction, blockers = "WAIT", []

    if candidate == "BUY":
        if base["15m"]["direction"] == "SELL":
            blockers.append("15m SELL qarama-qarshiligi")
        if price <= selected["ema20"]:
            blockers.append("narx EMA20 ustida emas")
        if selected["score"] < 2:
            blockers.append(f"1m score {selected['score']} < +2")
        if selected["adx"] < 15:
            blockers.append(f"ADX {selected['adx']:.1f} < 15")
        if selected["rsi"] >= 75:
            blockers.append(f"RSI {selected['rsi']:.1f} juda yuqori")
        if float(last.close) <= float(last.open):
            blockers.append("oxirgi yopilgan M1 sham bullish emas")
        if not blockers:
            direction = "BUY"
    elif candidate == "SELL":
        if base["15m"]["direction"] == "BUY":
            blockers.append("15m BUY qarama-qarshiligi")
        if price >= selected["ema20"]:
            blockers.append("narx EMA20 ostida emas")
        if selected["score"] > -2:
            blockers.append(f"1m score {selected['score']} > -2")
        if selected["adx"] < 15:
            blockers.append(f"ADX {selected['adx']:.1f} < 15")
        if selected["rsi"] <= 25:
            blockers.append(f"RSI {selected['rsi']:.1f} oversold")
        if float(last.close) >= float(last.open):
            blockers.append("oxirgi yopilgan M1 sham bearish emas")
        if not blockers:
            direction = "SELL"
    else:
        blockers.append(f"mustaqil strategiyalar: BUY {buy_votes}, SELL {sell_votes}; kamida 2 ta bir yo'nalishli oila va qarama-qarshi dalilsiz holat kerak")

    volatility_pct = (atr / price) * 100 if price > 0 else 0
    if direction != "WAIT" and volatility_pct >= 1.0:
        direction = "WAIT"
        blockers.append(f"ATR/price {volatility_pct:.2f}% — ekstremal volatilitet")

    entry = sl = tp1 = tp2 = tp3 = None
    if direction in ("BUY", "SELL"):
        entry = ask if direction == "BUY" else bid
        recent = normalized["1m"].tail(8)
        if direction == "BUY":
            distance = max(1.2 * atr, entry - float(recent.low.min()) + 0.15 * atr, price * 0.0001)
        else:
            distance = max(1.2 * atr, float(recent.high.max()) - entry + 0.15 * atr, price * 0.0001)
        if distance > 3.0 * atr:
            direction = "WAIT"
            entry = None
            blockers.append("strukturaviy SL masofasi 3 ATR dan katta")
        elif direction == "BUY":
            sl = entry - distance
            tp1, tp2, tp3 = entry + distance, entry + 1.5 * distance, entry + 2 * distance
        else:
            sl = entry + distance
            tp1, tp2, tp3 = entry - distance, entry - 1.5 * distance, entry - 2 * distance

    lines = [
        f"BEK GOLD AI | {symbol} | MT5 real broker ma'lumoti",
        f"YAKUNIY HOLAT: {direction} | Bid {bid:.2f} | Ask {ask:.2f} | Spread {spread:.2f}",
        f"M1 strategiya oilalari: BUY {buy_votes} / SELL {sell_votes} / jami {m1['evaluated_families']}",
    ]
    for tf in TIMEFRAMES:
        b, a = base[tf], advanced[tf]
        lines.append(f"{MT5_TIMEFRAMES[tf]}: {b['direction']} | score {b['score']} | RSI {b['rsi']:.1f} | ADX {b['adx']:.1f} | BUY {a['buy_families']} / SELL {a['sell_families']}")
        for name, vote in a["votes"].items():
            label = "BUY" if vote > 0 else "SELL" if vote < 0 else "NEUTRAL"
            reason = a["reasons"].get(name, "hozircha yo'nalishli tasdiq yo'q")
            lines.append(f"  {name}: {label} | {reason}")
    if blockers:
        lines.append("KIRISHGA YETISHMAYOTGAN DALILLAR:")
        lines.extend(f"- {item}" for item in blockers)
        lines.append("Holat: DALIL YIG'ILMOQDA. Keyingi yopilgan M1 shamda qayta tekshiriladi.")
    if direction in ("BUY", "SELL"):
        lines.append(f"ENTRY {entry:.2f} | SL {sl:.2f} | TP1 {tp1:.2f} | TP2 {tp2:.2f} | TP3 {tp3:.2f}")
        lines.append("Bu tahlil signali; EA hech qanday order ochmaydi.")
    lines.append("Tashqi feed talab qiladigan order-flow/CVD, DXY, yangiliklar va o'qitilgan ML modellari bu hisobga kiritilmagan.")
    return PanelResult(direction, entry, sl, tp1, tp2, tp3, "\n".join(lines))
