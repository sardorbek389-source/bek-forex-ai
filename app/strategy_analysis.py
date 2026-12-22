"""Evidence-based analysis of the previous 24 hours of closed 5-minute candles."""
import pandas as pd

from app.analysis_engine import _rsi


def analyze_previous_24h(df: pd.DataFrame) -> dict:
    if df.empty or len(df) < 100:
        raise ValueError(
            f"24 soatlik tahlil uchun kamida 100 ta yopilgan 5m sham kerak; {len(df)} ta olindi."
        )

    data = df.copy().sort_values("datetime").reset_index(drop=True)
    data["datetime"] = pd.to_datetime(data["datetime"], utc=True, errors="coerce")
    data = data.dropna(subset=["datetime"]).tail(500).reset_index(drop=True)
    end = data.datetime.iloc[-1]
    window = data[data.datetime >= end - pd.Timedelta(hours=24)].copy().reset_index(drop=True)
    if len(window) < 200:
        raise ValueError(f"To‘liq 24 soatlik tahlil uchun yetarli yopilgan 5m sham yo‘q: {len(window)}/200.")

    close, high, low = window.close, window.high, window.low
    ema20 = close.ewm(span=20, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    rsi = _rsi(close)
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    macd_signal = macd.ewm(span=9, adjust=False).mean()
    tr = pd.concat([high-low, (high-close.shift()).abs(), (low-close.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/14, adjust=False).mean()

    last = window.iloc[-1]
    previous = window.iloc[:-1]
    current = float(last.close)
    score, evidence = 0, []

    if ema20.iloc[-1] > ema50.iloc[-1] and current > ema20.iloc[-1]:
        score += 2
        evidence.append("24h trend: EMA20 > EMA50 va narx EMA20 ustida (bullish)")
    elif ema20.iloc[-1] < ema50.iloc[-1] and current < ema20.iloc[-1]:
        score -= 2
        evidence.append("24h trend: EMA20 < EMA50 va narx EMA20 ostida (bearish)")
    else:
        evidence.append("24h trend: EMA20/EMA50 aralash — trend zaif")

    if macd.iloc[-1] > macd_signal.iloc[-1]:
        score += 1
        evidence.append("MACD bullish momentum")
    elif macd.iloc[-1] < macd_signal.iloc[-1]:
        score -= 1
        evidence.append("MACD bearish momentum")

    rsi_value = float(rsi.iloc[-1])
    if 52 <= rsi_value < 70:
        score += 1
        evidence.append(f"RSI {rsi_value:.1f}: bullish momentum")
    elif 30 < rsi_value <= 48:
        score -= 1
        evidence.append(f"RSI {rsi_value:.1f}: bearish momentum")
    elif rsi_value >= 70:
        evidence.append(f"RSI {rsi_value:.1f}: overbought — BUYni quvib kirmaslik")
    elif rsi_value <= 30:
        evidence.append(f"RSI {rsi_value:.1f}: oversold — SELLni quvib kirmaslik")

    recent = window.tail(36)
    prior_swing = window.iloc[-72:-36]
    if len(prior_swing) >= 20:
        rh, rl = float(recent.high.max()), float(recent.low.min())
        ph, pl = float(prior_swing.high.max()), float(prior_swing.low.min())
        if rh > ph and rl > pl:
            score += 2
            evidence.append("Structure: Higher High + Higher Low (bullish)")
        elif rh < ph and rl < pl:
            score -= 2
            evidence.append("Structure: Lower High + Lower Low (bearish)")
        else:
            evidence.append("Structure: range/transition — aniq HH-HL yoki LH-LL yo‘q")

    # BOS: last fully closed 5m candle must close beyond the preceding 20-candle range.
    prior20 = window.iloc[-21:-1]
    if len(prior20) == 20:
        prior_high, prior_low = float(prior20.high.max()), float(prior20.low.min())
        if current > prior_high:
            score += 2
            evidence.append("BOS bullish: 5m close oldingi 20 sham high darajasidan yuqori")
        elif current < prior_low:
            score -= 2
            evidence.append("BOS bearish: 5m close oldingi 20 sham low darajasidan past")
        else:
            evidence.append("BOS: 20 sham diapazoni buzilmagan")

    prior12 = window.iloc[-13:-1]
    if len(prior12) == 12:
        old_high, old_low = float(prior12.high.max()), float(prior12.low.min())
        if float(last.high) > old_high and current < old_high:
            score -= 1
            evidence.append("Liquidity sweep: yuqori likvidlik olindi, narx ichkarida yopildi")
        elif float(last.low) < old_low and current > old_low:
            score += 1
            evidence.append("Liquidity sweep: pastki likvidlik olindi, narx qayta yuqorida yopildi")

    if len(window) >= 2:
        prev = window.iloc[-2]
        bullish_engulf = last.close > last.open and prev.close < prev.open and last.close >= prev.open and last.open <= prev.close
        bearish_engulf = last.close < last.open and prev.close > prev.open and last.open >= prev.open and last.close <= prev.close
        candle_range = max(float(last.high-last.low), 1e-9)
        body_ratio = abs(float(last.close-last.open)) / candle_range
        if bullish_engulf:
            score += 1
            evidence.append("Candlestick: bullish engulfing")
        elif bearish_engulf:
            score -= 1
            evidence.append("Candlestick: bearish engulfing")
        elif body_ratio >= .65 and last.close > last.open:
            score += 1
            evidence.append("Candlestick: kuchli bullish impuls")
        elif body_ratio >= .65 and last.close < last.open:
            score -= 1
            evidence.append("Candlestick: kuchli bearish impuls")

    # Lower the old overly restrictive threshold from +/-4 to +/-3, while
    # retaining trend + MACD agreement and avoiding exhausted RSI entries.
    direction = "BUY" if score >= 3 else "SELL" if score <= -3 else "WAIT"
    if direction == "BUY" and not (current > ema20.iloc[-1] and macd.iloc[-1] > macd_signal.iloc[-1] and rsi_value < 70):
        direction = "WAIT"
        evidence.append("Filter: BUY uchun EMA, MACD va RSI tasdig‘i to‘liq emas")
    elif direction == "SELL" and not (current < ema20.iloc[-1] and macd.iloc[-1] < macd_signal.iloc[-1] and rsi_value > 30):
        direction = "WAIT"
        evidence.append("Filter: SELL uchun EMA, MACD va RSI tasdig‘i to‘liq emas")

    range_high, range_low = float(window.high.max()), float(window.low.min())
    span = max(range_high-range_low, 1e-9)
    return {
        "direction": direction, "score": score, "bars": len(window),
        "start": str(window.datetime.iloc[0]), "end": str(end),
        "price": current, "support": float(previous.low.min()),
        "resistance": float(previous.high.max()), "atr": float(atr.iloc[-1]),
        "rsi": rsi_value, "ema20": float(ema20.iloc[-1]), "ema50": float(ema50.iloc[-1]),
        "fib_382": range_high-span*.382, "fib_618": range_high-span*.618,
        "range_high": range_high, "range_low": range_low, "evidence": evidence,
    }
