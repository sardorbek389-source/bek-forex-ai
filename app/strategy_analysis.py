"""Deep strategy read of the previous 24 hours of closed 5-minute price action.

This is a deterministic technical-analysis layer, not a trained predictive model.
It reports observable evidence and deliberately returns WAIT when evidence conflicts.
"""
import numpy as np
import pandas as pd

from app.analysis_engine import _rsi


def analyze_previous_24h(df: pd.DataFrame) -> dict:
    if df.empty or len(df) < 100:
        raise ValueError(f"24 soatlik strategiya tahlili uchun kamida 100 ta yopilgan 5m sham kerak; {len(df)} ta olindi.")

    data = df.copy().sort_values("datetime").tail(300).reset_index(drop=True)
    close, high, low, opn = data.close, data.high, data.low, data.open
    ema20 = close.ewm(span=20, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    rsi = _rsi(close)
    tr = pd.concat([high-low, (high-close.shift()).abs(), (low-close.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/14, adjust=False).mean()
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    macd_signal = macd.ewm(span=9, adjust=False).mean()

    # Use the most recent 24h window when timestamps are available.
    end = pd.to_datetime(data.datetime.iloc[-1], utc=True)
    start = end - pd.Timedelta(hours=24)
    window = data[pd.to_datetime(data.datetime, utc=True) >= start].copy()
    if len(window) < 50:
        window = data.tail(min(288, len(data))).copy()
    last = window.iloc[-1]
    prior = window.iloc[:-1]
    support = float(prior.low.min())
    resistance = float(prior.high.max())
    current = float(last.close)
    current_atr = float(atr.iloc[-1])
    score, evidence = 0, []

    if ema20.iloc[-1] > ema50.iloc[-1] and current > ema20.iloc[-1]:
        score += 2
        evidence.append("24h trend: narx EMA20 va EMA50 ustida — bullish")
    elif ema20.iloc[-1] < ema50.iloc[-1] and current < ema20.iloc[-1]:
        score -= 2
        evidence.append("24h trend: narx EMA20 va EMA50 ostida — bearish")
    else:
        evidence.append("24h trend: EMA20/EMA50 yo‘nalishi aralash")

    if macd.iloc[-1] > macd_signal.iloc[-1]:
        score += 1
        evidence.append("MACD bullish momentum")
    else:
        score -= 1
        evidence.append("MACD bearish momentum")

    rsi_value = float(rsi.iloc[-1])
    if 52 <= rsi_value < 70:
        score += 1
        evidence.append(f"RSI {rsi_value:.1f}: bullish momentum, overbought emas")
    elif 30 < rsi_value <= 48:
        score -= 1
        evidence.append(f"RSI {rsi_value:.1f}: bearish momentum")
    elif rsi_value >= 70:
        evidence.append(f"RSI {rsi_value:.1f}: overbought — BUY quvib kirmaslik")
    elif rsi_value <= 30:
        evidence.append(f"RSI {rsi_value:.1f}: oversold — SELL quvib kirmaslik")

    # Market structure: compare recent and preceding swing ranges.
    recent = window.tail(36)
    previous = window.iloc[-72:-36] if len(window) >= 72 else window.iloc[:-36]
    if not previous.empty:
        recent_high, recent_low = float(recent.high.max()), float(recent.low.min())
        previous_high, previous_low = float(previous.high.max()), float(previous.low.min())
        if recent_high > previous_high and recent_low > previous_low:
            score += 2
            evidence.append("Market structure: HH + HL — bullish structure")
        elif recent_high < previous_high and recent_low < previous_low:
            score -= 2
            evidence.append("Market structure: LH + LL — bearish structure")
        else:
            evidence.append("Market structure: range / transition, HH-HL yoki LH-LL to‘liq emas")

    # Break of structure against the preceding 20 closed bars.
    structure = window.iloc[-21:-1]
    if not structure.empty:
        prior_high, prior_low = float(structure.high.max()), float(structure.low.min())
        if current > prior_high:
            score += 2
            evidence.append("BOS: oxirgi yopilgan sham oldingi 20 sham high darajasidan yuqorida yopildi")
        elif current < prior_low:
            score -= 2
            evidence.append("BOS: oxirgi yopilgan sham oldingi 20 sham low darajasidan pastda yopildi")
        else:
            evidence.append("BOS: so‘nggi 20 sham diapazoni buzilmagan")

    # Liquidity sweep and reclaim.
    sweep = window.iloc[-13:-1]
    if not sweep.empty:
        old_high, old_low = float(sweep.high.max()), float(sweep.low.min())
        if float(last.high) > old_high and current < old_high:
            score -= 1
            evidence.append("Liquidity: buy-side sweep va rejection kuzatildi")
        elif float(last.low) < old_low and current > old_low:
            score += 1
            evidence.append("Liquidity: sell-side sweep va reclaim kuzatildi")

    # Candle anatomy / engulfing.
    if len(window) >= 2:
        prev = window.iloc[-2]
        bullish_engulf = (last.close > last.open and prev.close < prev.open
                          and last.close >= prev.open and last.open <= prev.close)
        bearish_engulf = (last.close < last.open and prev.close > prev.open
                          and last.open >= prev.close and last.close <= prev.open)
        candle_range = max(float(last.high-last.low), 1e-9)
        body_ratio = abs(float(last.close-last.open)) / candle_range
        if bullish_engulf:
            score += 1
            evidence.append("Candlestick: bullish engulfing")
        elif bearish_engulf:
            score -= 1
            evidence.append("Candlestick: bearish engulfing")
        elif body_ratio >= 0.65 and last.close > last.open:
            score += 1
            evidence.append("Candlestick: kuchli bullish impuls sham")
        elif body_ratio >= 0.65 and last.close < last.open:
            score -= 1
            evidence.append("Candlestick: kuchli bearish impuls sham")

    direction = "BUY" if score >= 4 else "SELL" if score <= -4 else "WAIT"
    # A signal needs a directional structure and momentum agreement, not score alone.
    if direction == "BUY" and not (current > ema20.iloc[-1] and macd.iloc[-1] > macd_signal.iloc[-1]):
        direction = "WAIT"
        evidence.append("Filter: BUY uchun EMA va MACD tasdig‘i bir vaqtda yo‘q")
    if direction == "SELL" and not (current < ema20.iloc[-1] and macd.iloc[-1] < macd_signal.iloc[-1]):
        direction = "WAIT"
        evidence.append("Filter: SELL uchun EMA va MACD tasdig‘i bir vaqtda yo‘q")

    # Retracement zones from the observed 24h range (context only, not standalone entries).
    range_high, range_low = float(window.high.max()), float(window.low.min())
    span = max(range_high-range_low, 1e-9)
    fib_382 = range_high - span * 0.382
    fib_618 = range_high - span * 0.618
    return {
        "direction": direction, "score": score, "bars": len(window),
        "start": str(pd.to_datetime(window.datetime.iloc[0], utc=True)),
        "end": str(end), "price": current, "support": support,
        "resistance": resistance, "atr": current_atr, "rsi": rsi_value,
        "ema20": float(ema20.iloc[-1]), "ema50": float(ema50.iloc[-1]),
        "fib_382": float(fib_382), "fib_618": float(fib_618),
        "range_high": range_high, "range_low": range_low,
        "evidence": evidence,
    }
