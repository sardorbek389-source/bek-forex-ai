import numpy as np
import pandas as pd

def _rsi(s: pd.Series, period: int = 14) -> pd.Series:
    delta = s.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    value = 100 - (100 / (1 + rs))
    value = value.mask((loss == 0) & (gain > 0), 100)
    value = value.mask((gain == 0) & (loss > 0), 0)
    return value.fillna(50)

def analyze_timeframe(df: pd.DataFrame) -> dict:
    if len(df) < 210:
        raise ValueError("EMA200 tahlili uchun kamida 210 ta sham kerak.")
    c, h, l = df.close, df.high, df.low
    ema20 = c.ewm(span=20, adjust=False).mean()
    ema50 = c.ewm(span=50, adjust=False).mean()
    ema200 = c.ewm(span=200, adjust=False).mean()
    rsi = _rsi(c)
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    macd_signal = macd.ewm(span=9, adjust=False).mean()
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.rolling(14).mean()
    plus_dm = h.diff().clip(lower=0)
    minus_dm = (-l.diff()).clip(lower=0)
    plus_di = 100 * plus_dm.ewm(alpha=1/14, adjust=False).mean() / atr.replace(0, np.nan)
    minus_di = 100 * minus_dm.ewm(alpha=1/14, adjust=False).mean() / atr.replace(0, np.nan)
    dx = 100 * (plus_di-minus_di).abs() / (plus_di+minus_di).replace(0, np.nan)
    adx = dx.ewm(alpha=1/14, adjust=False).mean()
    last = len(df)-1
    score, reasons = 0, []
    if ema20.iloc[last] > ema50.iloc[last] > ema200.iloc[last] and c.iloc[last] > ema20.iloc[last]:
        score += 2; reasons.append("EMA20 > EMA50 > EMA200: bullish trend")
    elif ema20.iloc[last] < ema50.iloc[last] < ema200.iloc[last] and c.iloc[last] < ema20.iloc[last]:
        score -= 2; reasons.append("EMA20 < EMA50 < EMA200: bearish trend")
    if 50 < rsi.iloc[last] < 70:
        score += 1; reasons.append(f"RSI bullish zone ({rsi.iloc[last]:.1f})")
    elif 30 < rsi.iloc[last] < 50:
        score -= 1; reasons.append(f"RSI bearish zone ({rsi.iloc[last]:.1f})")
    if macd.iloc[last] > macd_signal.iloc[last]:
        score += 1; reasons.append("MACD bullish")
    else:
        score -= 1; reasons.append("MACD bearish")
    if adx.iloc[last] >= 20:
        reasons.append(f"ADX trend strength {adx.iloc[last]:.1f}")
    else:
        reasons.append(f"ADX weak trend ({adx.iloc[last]:.1f})")
    prior_high, prior_low = h.iloc[-21:-1].max(), l.iloc[-21:-1].min()
    if c.iloc[last] > prior_high:
        score += 1; reasons.append("20-candle upside breakout")
    elif c.iloc[last] < prior_low:
        score -= 1; reasons.append("20-candle downside breakout")
    body = abs(c.iloc[last]-df.open.iloc[last])
    candle_range = max(h.iloc[last]-l.iloc[last], 1e-9)
    if c.iloc[last] > df.open.iloc[last] and body/candle_range > .6:
        score += 1; reasons.append("Strong bullish candle")
    elif c.iloc[last] < df.open.iloc[last] and body/candle_range > .6:
        score -= 1; reasons.append("Strong bearish candle")
    direction = "BUY" if score >= 4 else "SELL" if score <= -4 else "NEUTRAL"
    return {"direction": direction, "score": score, "close": float(c.iloc[last]),
            "rsi": float(rsi.iloc[last]), "atr": float(atr.iloc[last]),
            "adx": float(adx.iloc[last]), "ema20": float(ema20.iloc[last]),
            "ema50": float(ema50.iloc[last]), "ema200": float(ema200.iloc[last]),
            "reasons": reasons}

def combine_timeframes(results: dict[str, dict], threshold: int = 85) -> dict:
    values = list(results.values())
    buy = sum(1 for x in values if x["direction"] == "BUY")
    sell = sum(1 for x in values if x["direction"] == "SELL")
    agreement = max(buy, sell) / max(len(values), 1)
    confidence = round(100 * agreement)
    direction = "BUY" if buy == len(values) else "SELL" if sell == len(values) else "NO TRADE"
    # Require unanimous directional agreement, ADX trend strength, and minimum confluence threshold.
    if direction in ("BUY", "SELL"):
        if any(x["adx"] < 18 for x in values) or confidence < threshold:
            direction = "NO TRADE"
    return {"direction": direction, "confidence": confidence, "buy": buy, "sell": sell}
