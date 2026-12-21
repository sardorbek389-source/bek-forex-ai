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
    if len(df) < 60:
        raise ValueError("Tahlil uchun kamida 60 ta sham kerak.")
    c, h, l = df.close, df.high, df.low
    ema20, ema50, ema200 = c.ewm(span=20).mean(), c.ewm(span=50).mean(), c.ewm(span=200).mean()
    rsi = _rsi(c)
    macd = c.ewm(span=12).mean() - c.ewm(span=26).mean()
    macd_signal = macd.ewm(span=9).mean()
    mid = c.rolling(20).mean()
    std = c.rolling(20).std()
    upper, lower = mid + 2*std, mid - 2*std
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.rolling(14).mean()
    plus_dm = h.diff().clip(lower=0)
    minus_dm = (-l.diff()).clip(lower=0)
    plus_di = 100 * plus_dm.ewm(alpha=1/14, adjust=False).mean() / atr.replace(0, np.nan)
    minus_di = 100 * minus_dm.ewm(alpha=1/14, adjust=False).mean() / atr.replace(0, np.nan)
    dx = 100 * (plus_di-minus_di).abs() / (plus_di+minus_di).replace(0, np.nan)
    adx = dx.ewm(alpha=1/14, adjust=False).mean()
    last = len(df)-1
    score = 0
    reasons = []
    if ema20.iloc[last] > ema50.iloc[last] > ema200.iloc[last]:
        score += 2; reasons.append("EMA20 > EMA50 > EMA200: bullish trend")
    elif ema20.iloc[last] < ema50.iloc[last] < ema200.iloc[last]:
        score -= 2; reasons.append("EMA20 < EMA50 < EMA200: bearish trend")
    if rsi.iloc[last] > 55:
        score += 1; reasons.append(f"RSI bullish ({rsi.iloc[last]:.1f})")
    elif rsi.iloc[last] < 45:
        score -= 1; reasons.append(f"RSI bearish ({rsi.iloc[last]:.1f})")
    if macd.iloc[last] > macd_signal.iloc[last]:
        score += 1; reasons.append("MACD bullish state")
    else:
        score -= 1; reasons.append("MACD bearish state")
    if adx.iloc[last] >= 20:
        reasons.append(f"ADX trend strength {adx.iloc[last]:.1f}")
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
    direction = "BUY" if score >= 3 else "SELL" if score <= -3 else "NEUTRAL"
    fib_high, fib_low = h.iloc[-50:].max(), l.iloc[-50:].min()
    return {"direction": direction, "score": score, "close": float(c.iloc[last]),
            "rsi": float(rsi.iloc[last]), "atr": float(atr.iloc[last]),
            "adx": float(adx.iloc[last]), "upper": float(upper.iloc[last]),
            "lower": float(lower.iloc[last]), "fib_618": float(fib_high-(fib_high-fib_low)*.618),
            "reasons": reasons}

def combine_timeframes(results: dict[str, dict], threshold: int = 70) -> dict:
    values = list(results.values())
    buy = sum(1 for x in values if x["direction"] == "BUY")
    sell = sum(1 for x in values if x["direction"] == "SELL")
    confidence = round(100 * max(buy, sell) / max(len(values), 1))
    direction = "BUY" if buy > sell else "SELL" if sell > buy else "NO TRADE"
    if confidence < threshold or max(buy, sell) < 2:
        direction = "NO TRADE"
    return {"direction": direction, "confidence": confidence, "buy": buy, "sell": sell}
