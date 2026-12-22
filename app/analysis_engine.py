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


def support_resistance(df: pd.DataFrame, lookback: int = 60) -> dict:
    recent = df.iloc[-(lookback + 1):-1]
    if recent.empty:
        raise ValueError("Support/resistance uchun shamlar yetarli emas.")
    return {"support": float(recent.low.min()), "resistance": float(recent.high.max())}


def analyze_timeframe(df: pd.DataFrame) -> dict:
    if len(df) < 205:
        raise ValueError("EMA200 tahlili uchun kamida 205 ta sham kerak.")
    c, h, l, o = df.close, df.high, df.low, df.open
    ema20 = c.ewm(span=20, adjust=False).mean()
    ema50 = c.ewm(span=50, adjust=False).mean()
    ema200 = c.ewm(span=200, adjust=False).mean()
    rsi = _rsi(c)
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    macd_signal = macd.ewm(span=9, adjust=False).mean()
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/14, adjust=False).mean()
    up_move, down_move = h.diff(), -l.diff()
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
    plus_di = 100 * plus_dm.ewm(alpha=1/14, adjust=False).mean() / atr.replace(0, np.nan)
    minus_di = 100 * minus_dm.ewm(alpha=1/14, adjust=False).mean() / atr.replace(0, np.nan)
    dx = 100 * (plus_di-minus_di).abs() / (plus_di+minus_di).replace(0, np.nan)
    adx = dx.ewm(alpha=1/14, adjust=False).mean()

    i = len(df)-1
    score, reasons = 0, []
    if ema20.iloc[i] > ema50.iloc[i] > ema200.iloc[i]:
        score += 2; reasons.append("Trend: EMA20 > EMA50 > EMA200 bullish")
    elif ema20.iloc[i] < ema50.iloc[i] < ema200.iloc[i]:
        score -= 2; reasons.append("Trend: EMA20 < EMA50 < EMA200 bearish")
    if 50 < rsi.iloc[i] < 70:
        score += 1; reasons.append(f"RSI bullish ({rsi.iloc[i]:.1f})")
    elif 30 < rsi.iloc[i] < 50:
        score -= 1; reasons.append(f"RSI bearish ({rsi.iloc[i]:.1f})")
    elif rsi.iloc[i] >= 70:
        reasons.append(f"RSI overbought ({rsi.iloc[i]:.1f})")
    elif rsi.iloc[i] <= 30:
        reasons.append(f"RSI oversold ({rsi.iloc[i]:.1f})")
    if macd.iloc[i] > macd_signal.iloc[i]:
        score += 1; reasons.append("MACD bullish")
    else:
        score -= 1; reasons.append("MACD bearish")
    if adx.iloc[i] >= 20:
        reasons.append(f"ADX trend strength confirmed ({adx.iloc[i]:.1f})")
    else:
        reasons.append(f"ADX weak/ranging ({adx.iloc[i]:.1f})")

    prior_high, prior_low = h.iloc[-21:-1].max(), l.iloc[-21:-1].min()
    if c.iloc[i] > prior_high:
        score += 2; reasons.append("Price action: 20-candle upside breakout")
    elif c.iloc[i] < prior_low:
        score -= 2; reasons.append("Price action: 20-candle downside breakout")
    body = abs(c.iloc[i]-o.iloc[i])
    candle_range = max(h.iloc[i]-l.iloc[i], 1e-9)
    if c.iloc[i] > o.iloc[i] and body/candle_range > .6:
        score += 1; reasons.append("Candlestick: strong bullish body")
    elif c.iloc[i] < o.iloc[i] and body/candle_range > .6:
        score -= 1; reasons.append("Candlestick: strong bearish body")
    swing_high, swing_low = h.iloc[-11:-1].max(), l.iloc[-11:-1].min()
    if h.iloc[i] > swing_high and c.iloc[i] < swing_high:
        score -= 1; reasons.append("Liquidity heuristic: buy-side sweep/rejection")
    elif l.iloc[i] < swing_low and c.iloc[i] > swing_low:
        score += 1; reasons.append("Liquidity heuristic: sell-side sweep/reclaim")

    direction = "BUY" if score >= 4 else "SELL" if score <= -4 else "NEUTRAL"
    return {"direction": direction, "score": score, "close": float(c.iloc[i]),
            "rsi": float(rsi.iloc[i]), "atr": float(atr.iloc[i]),
            "adx": float(adx.iloc[i]), "ema20": float(ema20.iloc[i]),
            "ema50": float(ema50.iloc[i]), "ema200": float(ema200.iloc[i]),
            "reasons": reasons}


def combine_timeframes(results: dict[str, dict], threshold: int = 80) -> dict:
    higher = [results[x] for x in ("1h", "4h") if x in results]
    lower = [results[x] for x in ("1min", "5min", "15min") if x in results]
    buy_h = sum(x["direction"] == "BUY" for x in higher)
    sell_h = sum(x["direction"] == "SELL" for x in higher)
    buy_l = sum(x["direction"] == "BUY" for x in lower)
    sell_l = sum(x["direction"] == "SELL" for x in lower)
    buy, sell = buy_h + buy_l, sell_h + sell_l
    total = max(len(higher) + len(lower), 1)
    confidence = round(100 * max(buy, sell) / total)
    direction, reasons = "NO TRADE", []
    if len(higher) == 2 and buy_h == 2 and buy_l >= 2:
        direction = "BUY"; reasons.append("Higher timeframe: 1h + 4h bullish; lower frames confirm")
    elif len(higher) == 2 and sell_h == 2 and sell_l >= 2:
        direction = "SELL"; reasons.append("Higher timeframe: 1h + 4h bearish; lower frames confirm")
    else:
        reasons.append("Multi-timeframe alignment incomplete")
    if direction in ("BUY", "SELL"):
        if any(x["adx"] < 18 for x in higher):
            direction = "NO TRADE"; reasons.insert(0, "Filter: 1h/4h ADX below 18; trend strength insufficient")
        elif confidence < threshold:
            direction = "NO TRADE"; reasons.insert(0, f"Filter: confluence {confidence} below minimum {threshold}")
    for timeframe, data in results.items():
        for reason in data.get("reasons", []):
            label = f"{timeframe}: {reason}"
            if label not in reasons:
                reasons.append(label)
    return {"direction": direction, "confidence": confidence,
            "reasons": reasons[:12], "buy": buy, "sell": sell}
