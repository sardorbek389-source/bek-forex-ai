"""Pattern and chart-object laboratory for read-only MT5 analysis.

Detections are descriptive candidates, not guaranteed trade signals. Every emitted
object is derived from closed OHLC candles; data-dependent methods are marked
unavailable rather than fabricated.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


PATTERN_GROUPS = {
    "candlestick": [
        "Doji", "Hammer", "Hanging Man", "Shooting Star", "Inverted Hammer",
        "Bullish/Bearish Engulfing", "Piercing Line", "Dark Cloud Cover",
        "Morning Star", "Evening Star", "Harami", "Inside Bar", "Outside Bar",
        "Three White Soldiers", "Three Black Crows", "Marubozu", "Spinning Top",
    ],
    "classical": [
        "Double Top (M)", "Double Bottom (W)", "Triple Top", "Triple Bottom",
        "Head and Shoulders", "Inverse Head and Shoulders", "Ascending Triangle",
        "Descending Triangle", "Symmetrical Triangle", "Rising Wedge",
        "Falling Wedge", "Bull/Bear Flag", "Pennant", "Rectangle Range",
        "Cup and Handle candidate", "Rounding Bottom candidate", "V-Reversal",
    ],
    "harmonic": [
        "AB=CD", "Gartley candidate", "Bat candidate", "Butterfly candidate",
        "Crab candidate", "Shark candidate", "Cypher candidate", "Three Drives",
    ],
    "structure": [
        "HH/HL", "LH/LL", "BOS", "CHoCH", "MSS", "Liquidity Sweep",
        "Equal Highs", "Equal Lows", "Premium/Discount", "FVG", "Order Block proxy",
    ],
    "levels": [
        "Fibonacci 23.6/38.2/50/61.8/78.6", "Fib extensions 127.2/161.8",
        "Swing High/Low", "Previous Day High/Low", "Rolling Support/Resistance",
        "Pivot Points", "VWAP proxy", "Regression Channel",
    ],
}

DATA_REQUIREMENTS = {
    "footprint_delta_cvd": "Requires bid/ask classified tick data; OHLC candles cannot reconstruct true delta/CVD.",
    "order_book_depth": "Requires live Level-2 order-book data from the broker/exchange.",
    "open_interest_cot": "Requires futures open-interest/COT feed; spot XAUUSD candles do not contain it.",
    "cross_market": "DXY, real yields, silver and futures confirmation require separate synchronized feeds.",
    "news_fundamentals": "Requires a live economic-calendar/news source.",
    "trained_ml": "Requires clean historical labels, walk-forward training and out-of-sample validation.",
}


def _pivots(values: pd.Series, radius: int = 3, high: bool = True):
    found = []
    for i in range(radius, len(values) - radius):
        window = values.iloc[i-radius:i+radius+1]
        value = float(values.iloc[i])
        if value == (float(window.max()) if high else float(window.min())):
            found.append((i, value))
    return found


def analyze_chart_patterns(frame: pd.DataFrame) -> dict:
    """Return descriptive pattern candidates and price-level drawing primitives."""
    if len(frame) < 80:
        raise ValueError("Pattern laboratoriyasi uchun kamida 80 ta yopilgan sham kerak.")
    d = frame.sort_values("datetime").tail(500).reset_index(drop=True)
    o, h, l, c = (pd.to_numeric(d[k], errors="coerce") for k in ("open", "high", "low", "close"))
    if any(s.isna().any() for s in (o, h, l, c)):
        raise ValueError("OHLC ustunlarida noto'g'ri qiymat bor.")
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    atr = max(float(tr.rolling(14).mean().iloc[-1]), 1e-9)
    last = d.iloc[-1]
    close = float(c.iloc[-1])
    highs, lows = _pivots(h), _pivots(l, high=False)
    patterns, objects = [], []

    def add(name, direction="NEUTRAL", confidence="candidate", detail=""):
        patterns.append({"name": name, "direction": direction, "status": confidence, "detail": detail})

    def line(key, label, price, direction="NEUTRAL", kind="level"):
        if np.isfinite(price) and price > 0:
            objects.append({"key": key, "label": label, "price": round(float(price), 5),
                            "direction": direction, "kind": kind})

    # Confirmed five-bar swing structure (the final three bars are not used as pivots).
    if len(highs) >= 2 and len(lows) >= 2:
        h1, h2 = highs[-2:]
        l1, l2 = lows[-2:]
        if h2[1] > h1[1] and l2[1] > l1[1]:
            add("HH/HL market structure", "BUY", detail="Higher High + Higher Low")
        elif h2[1] < h1[1] and l2[1] < l1[1]:
            add("LH/LL market structure", "SELL", detail="Lower High + Lower Low")
        line("SWING_HIGH", "Swing High", highs[-1][1], "SELL")
        line("SWING_LOW", "Swing Low", lows[-1][1], "BUY")

    # M/W: require separated, similarly priced pivots and a confirmed neckline break.
    for label, pivots, sign in (("Double Top (M)", highs, -1), ("Double Bottom (W)", lows, 1)):
        if len(pivots) >= 2:
            a, b = pivots[-2:]
            if b[0] - a[0] >= 5 and abs(a[1] - b[1]) <= 0.45 * atr:
                segment = l.iloc[a[0]:b[0]+1] if sign < 0 else h.iloc[a[0]:b[0]+1]
                neckline = float(segment.min() if sign < 0 else segment.max())
                confirmed = close < neckline if sign < 0 else close > neckline
                add(label, "SELL" if sign < 0 else "BUY",
                    "confirmed" if confirmed else "forming",
                    f"Neckline {neckline:.3f}" + (" broken" if confirmed else " not broken"))
                line("M_W_NECK", f"{label} neckline", neckline,
                     "SELL" if sign < 0 else "BUY", "pattern")

    # Triple tops/bottoms from the last three confirmed pivots.
    for label, pivots, sign in (("Triple Top", highs, -1), ("Triple Bottom", lows, 1)):
        if len(pivots) >= 3:
            trio = pivots[-3:]
            spread = max(x[1] for x in trio) - min(x[1] for x in trio)
            if trio[-1][0] - trio[0][0] >= 8 and spread <= 0.55 * atr:
                add(label, "SELL" if sign < 0 else "BUY", "forming",
                    "Three swing points within 0.55 ATR; neckline confirmation required")

    # Head-and-shoulders: three alternating swing highs/lows with middle extreme.
    if len(highs) >= 3:
        a, b, z = highs[-3:]
        if b[1] > max(a[1], z[1]) and abs(a[1]-z[1]) <= 0.65*atr:
            neckline = float(l.iloc[a[0]:z[0]+1].min())
            confirmed = close < neckline
            add("Head and Shoulders", "SELL", "confirmed" if confirmed else "forming",
                f"Neckline {neckline:.3f}")
            line("HS_NECK", "H&S neckline", neckline, "SELL", "pattern")
    if len(lows) >= 3:
        a, b, z = lows[-3:]
        if b[1] < min(a[1], z[1]) and abs(a[1]-z[1]) <= 0.65*atr:
            neckline = float(h.iloc[a[0]:z[0]+1].max())
            confirmed = close > neckline
            add("Inverse Head and Shoulders", "BUY", "confirmed" if confirmed else "forming",
                f"Neckline {neckline:.3f}")
            line("IHS_NECK", "Inverse H&S neckline", neckline, "BUY", "pattern")

    # Candle formations on the last closed bar.
    rng = max(float(last.high-last.low), 1e-12)
    body = abs(float(last.close-last.open))
    upper = float(last.high-max(last.open,last.close))
    lower = float(min(last.open,last.close)-last.low)
    prev = d.iloc[-2]
    bull_engulf = last.close > last.open and prev.close < prev.open and last.close >= prev.open and last.open <= prev.close
    bear_engulf = last.close < last.open and prev.close > prev.open and last.open >= prev.close and last.close <= prev.open
    if bull_engulf: add("Bullish Engulfing", "BUY", "confirmed")
    if bear_engulf: add("Bearish Engulfing", "SELL", "confirmed")
    if body/rng < 0.1: add("Doji", "NEUTRAL", "confirmed")
    if lower/rng > 0.58 and body/rng < 0.38: add("Hammer / rejection", "BUY" if last.close >= last.open else "NEUTRAL", "candidate")
    if upper/rng > 0.58 and body/rng < 0.38: add("Shooting Star / rejection", "SELL" if last.close <= last.open else "NEUTRAL", "candidate")
    if float(last.high) < float(prev.high) and float(last.low) > float(prev.low):
        add("Inside Bar", "NEUTRAL", "confirmed")
    if float(last.high) > float(prev.high) and float(last.low) < float(prev.low):
        add("Outside Bar", "NEUTRAL", "confirmed")

    # Fibonacci retracements/extensions and rolling levels.
    hi, lo = float(h.tail(100).max()), float(l.tail(100).min())
    span = max(hi-lo, 1e-9)
    for ratio in (0.236, 0.382, 0.5, 0.618, 0.786):
        line(f"FIB_{ratio:.3f}", f"Fib {ratio*100:.1f}%", hi-span*ratio, "NEUTRAL", "fibonacci")
    line("FIB_EXT_1272", "Fib extension 127.2%", hi+span*0.272, "BUY", "fibonacci")
    line("FIB_EXT_1618", "Fib extension 161.8%", hi+span*0.618, "BUY", "fibonacci")
    line("RANGE_HIGH", "100-bar resistance", hi, "SELL")
    line("RANGE_LOW", "100-bar support", lo, "BUY")
    line("MIDPOINT", "Premium / Discount midpoint", (hi+lo)/2, "NEUTRAL", "fibonacci")

    # Daily pivots when datetime data is available.
    times = pd.to_datetime(d["datetime"], utc=True, errors="coerce")
    if times.notna().any():
        day = times.iloc[-1].date()
        previous = d.loc[times.dt.date < day]
        if not previous.empty:
            prev_day = previous.loc[pd.to_datetime(previous.datetime, utc=True).dt.date == previous.iloc[-1].datetime.date()]
            if not prev_day.empty:
                ph, pl, pc = float(prev_day.high.max()), float(prev_day.low.min()), float(prev_day.close.iloc[-1])
                pivot = (ph+pl+pc)/3
                line("PDH", "Previous Day High", ph, "SELL")
                line("PDL", "Previous Day Low", pl, "BUY")
                line("PIVOT", "Daily Pivot", pivot)
                line("R1", "Pivot R1", 2*pivot-pl, "SELL")
                line("S1", "Pivot S1", 2*pivot-ph, "BUY")

    # Regression channel and moving averages are chart annotations, not votes.
    x = np.arange(len(c.tail(100)))
    y = c.tail(100).to_numpy()
    slope, intercept = np.polyfit(x, y, 1)
    fitted = intercept + slope*x
    residual = y-fitted
    width = float(np.std(residual))*2
    line("REG_MID", "Regression mid", fitted[-1])
    line("REG_UP", "Regression upper", fitted[-1]+width, "SELL")
    line("REG_DN", "Regression lower", fitted[-1]-width, "BUY")

    return {
        "patterns": patterns,
        "objects": objects[:80],
        "pattern_count": len(patterns),
        "drawing_count": len(objects[:80]),
        "groups": PATTERN_GROUPS,
        "data_requirements": DATA_REQUIREMENTS,
        "note": "Pattern candidates are probabilistic; forming patterns are not confirmed entries.",
    }
