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

    # --- Extended OHLC-only laboratories (candidate labels; never blind votes) ---
    # Add indicator references as visible chart levels.
    for period in (9, 20, 50, 100, 200):
        if len(c) >= period:
            line(f"EMA_{period}", f"EMA {period}", c.ewm(span=period, adjust=False).mean().iloc[-1],
                 "BUY" if c.iloc[-1] >= c.ewm(span=period, adjust=False).mean().iloc[-1] else "SELL", "indicator")
    sma20 = c.rolling(20).mean()
    sd20 = c.rolling(20).std(ddof=0)
    line("BB_UPPER", "Bollinger upper", (sma20 + 2 * sd20).iloc[-1], "SELL", "indicator")
    line("BB_LOWER", "Bollinger lower", (sma20 - 2 * sd20).iloc[-1], "BUY", "indicator")
    line("DONCHIAN_HIGH", "Donchian 20 high", h.iloc[-21:-1].max(), "SELL", "indicator")
    line("DONCHIAN_LOW", "Donchian 20 low", l.iloc[-21:-1].min(), "BUY", "indicator")

    # Additional candlestick formations on the last three closed bars.
    p2 = d.iloc[-3]
    p1 = d.iloc[-2]
    def bull(row): return float(row.close) > float(row.open)
    def bear(row): return float(row.close) < float(row.open)
    if bear(p1) and bull(last) and last.open < p1.close and last.close > (p1.open+p1.close)/2 and last.close < p1.open:
        add("Piercing Line", "BUY", "candidate", "Bullish close recovers more than half of prior bearish body")
    if bull(p1) and bear(last) and last.open > p1.close and last.close < (p1.open+p1.close)/2 and last.close > p1.open:
        add("Dark Cloud Cover", "SELL", "candidate", "Bearish close penetrates prior bullish body")
    if body < 0.12*rng and upper/rng < 0.25 and lower/rng < 0.25:
        add("Spinning Top", "NEUTRAL", "candidate")
    if body/rng > 0.85:
        add("Marubozu", "BUY" if bull(last) else "SELL", "candidate")
    if bear(p1) and bull(last) and last.open >= p1.close and last.close <= p1.open:
        add("Bullish Harami", "BUY", "candidate")
    if bull(p1) and bear(last) and last.open <= p1.close and last.close >= p1.open:
        add("Bearish Harami", "SELL", "candidate")
    if len(d) >= 3 and bear(p2) and body > 0 and bull(last):
        mid_body = (float(p2.open)+float(p2.close))/2
        if abs(float(p1.close)-float(p1.open)) < 0.25*abs(float(p2.close)-float(p2.open)) and last.close > mid_body:
            add("Morning Star", "BUY", "candidate")
    if len(d) >= 3 and bull(p2) and body > 0 and bear(last):
        mid_body = (float(p2.open)+float(p2.close))/2
        if abs(float(p1.close)-float(p1.open)) < 0.25*abs(float(p2.close)-float(p2.open)) and last.close < mid_body:
            add("Evening Star", "SELL", "candidate")
    last3 = d.tail(3)
    if all(bull(row) for row in [last3.iloc[0], last3.iloc[1], last3.iloc[2]]) and all(
        float(last3.iloc[i].close) > float(last3.iloc[i-1].close) for i in (1,2)
    ):
        add("Three White Soldiers", "BUY", "candidate")
    if all(bear(row) for row in [last3.iloc[0], last3.iloc[1], last3.iloc[2]]) and all(
        float(last3.iloc[i].close) < float(last3.iloc[i-1].close) for i in (1,2)
    ):
        add("Three Black Crows", "SELL", "candidate")

    # SMC / ICT: swing breaks, change of character, FVG, liquidity sweeps and OB proxies.
    if len(highs) >= 1 and len(lows) >= 1:
        swing_hi = highs[-1][1]
        swing_lo = lows[-1][1]
        prior_hi = highs[-2][1] if len(highs) >= 2 else swing_hi
        prior_lo = lows[-2][1] if len(lows) >= 2 else swing_lo
        if close > swing_hi:
            add("BOS bullish", "BUY", "confirmed", f"Closed above confirmed swing high {swing_hi:.3f}")
            if close < prior_hi:
                add("CHoCH bullish", "BUY", "candidate", "Structure changed above prior swing")
        if close < swing_lo:
            add("BOS bearish", "SELL", "confirmed", f"Closed below confirmed swing low {swing_lo:.3f}")
            if close > prior_lo:
                add("CHoCH bearish", "SELL", "candidate", "Structure changed below prior swing")
        if float(last.high) > swing_hi and close < swing_hi:
            add("Buy-side liquidity sweep", "SELL", "candidate", f"High swept {swing_hi:.3f}, close returned below")
        if float(last.low) < swing_lo and close > swing_lo:
            add("Sell-side liquidity sweep", "BUY", "candidate", f"Low swept {swing_lo:.3f}, close returned above")
        if abs(swing_hi-prior_hi) <= 0.15*atr:
            line("EQUAL_HIGHS", "Equal highs / buy-side liquidity", (swing_hi+prior_hi)/2, "SELL", "structure")
            add("Equal Highs", "NEUTRAL", "candidate")
        if abs(swing_lo-prior_lo) <= 0.15*atr:
            line("EQUAL_LOWS", "Equal lows / sell-side liquidity", (swing_lo+prior_lo)/2, "BUY", "structure")
            add("Equal Lows", "NEUTRAL", "candidate")

    bullish_fvg = bearish_fvg = None
    for i in range(max(2, len(d)-80), len(d)):
        if float(l.iloc[i]) > float(h.iloc[i-2]):
            bullish_fvg = (float(h.iloc[i-2]), float(l.iloc[i]), i)
        if float(h.iloc[i]) < float(l.iloc[i-2]):
            bearish_fvg = (float(h.iloc[i]), float(l.iloc[i-2]), i)
    if bullish_fvg:
        lo_z, hi_z, idx = bullish_fvg
        if close >= lo_z:
            line("BULL_FVG_LOW", "Bullish FVG lower", lo_z, "BUY", "zone")
            line("BULL_FVG_HIGH", "Bullish FVG upper", hi_z, "BUY", "zone")
            add("Bullish FVG", "BUY", "candidate", f"Three-candle imbalance at bars {idx-2}:{idx}")
    if bearish_fvg:
        lo_z, hi_z, idx = bearish_fvg
        if close <= hi_z:
            line("BEAR_FVG_LOW", "Bearish FVG lower", lo_z, "SELL", "zone")
            line("BEAR_FVG_HIGH", "Bearish FVG upper", hi_z, "SELL", "zone")
            add("Bearish FVG", "SELL", "candidate", f"Three-candle imbalance at bars {idx-2}:{idx}")

    # Order-block / breaker candidates: last opposite candle before displacement.
    recent_high = float(h.iloc[-21:-1].max())
    recent_low = float(l.iloc[-21:-1].min())
    if close > recent_high and float(last.close-last.open) > 0.6*atr:
        for i in range(len(d)-2, max(-1, len(d)-16), -1):
            if bear(d.iloc[i]):
                zlo, zhi = float(l.iloc[i]), float(h.iloc[i])
                line("BULL_OB_LOW", "Bullish order block low", zlo, "BUY", "zone")
                line("BULL_OB_HIGH", "Bullish order block high", zhi, "BUY", "zone")
                add("Bullish Order Block proxy", "BUY", "candidate", "Last bearish candle before bullish displacement")
                break
    if close < recent_low and float(last.open-last.close) > 0.6*atr:
        for i in range(len(d)-2, max(-1, len(d)-16), -1):
            if bull(d.iloc[i]):
                zlo, zhi = float(l.iloc[i]), float(h.iloc[i])
                line("BEAR_OB_LOW", "Bearish order block low", zlo, "SELL", "zone")
                line("BEAR_OB_HIGH", "Bearish order block high", zhi, "SELL", "zone")
                add("Bearish Order Block proxy", "SELL", "candidate", "Last bullish candle before bearish displacement")
                break
    # Optimal Trade Entry retracement band from the most recent 100-bar range.
    if span > 0:
        line("OTE_62", "OTE 62%", hi-span*0.62, "NEUTRAL", "fibonacci")
        line("OTE_79", "OTE 79%", hi-span*0.79, "NEUTRAL", "fibonacci")

    # Additional classical formations: rectangle, flags/pennants, cup/handle and V/U reversals.
    consolidation = d.tail(20)
    cons_range = float(consolidation.high.max()-consolidation.low.min())
    if cons_range <= 2.2*atr:
        add("Rectangle / trading range", "NEUTRAL", "candidate",
            f"20-bar range width {cons_range:.3f}; breakout direction not confirmed")
        line("RECT_TOP", "Rectangle range high", float(consolidation.high.max()), "SELL", "pattern")
        line("RECT_BOTTOM", "Rectangle range low", float(consolidation.low.min()), "BUY", "pattern")
    impulse = d.iloc[-30:-15]
    flag = d.iloc[-15:]
    if len(impulse) == 15 and len(flag) == 15:
        impulse_move = float(impulse.close.iloc[-1]-impulse.open.iloc[0])
        flag_range = float(flag.high.max()-flag.low.min())
        if abs(impulse_move) >= 3*atr and flag_range <= abs(impulse_move)*0.55:
            if impulse_move > 0:
                add("Bull Flag candidate", "BUY", "candidate", "Strong upward pole followed by a narrow consolidation")
            else:
                add("Bear Flag candidate", "SELL", "candidate", "Strong downward pole followed by a narrow consolidation")
    cup_window = d.tail(80)
    if len(cup_window) == 80:
        left_rim = float(cup_window.high.iloc[:20].max())
        cup_low = float(cup_window.low.iloc[20:60].min())
        right_rim = float(cup_window.high.iloc[60:70].max())
        handle_low = float(cup_window.low.iloc[70:].min())
        depth = max(left_rim-cup_low, 1e-9)
        if abs(left_rim-right_rim) <= 0.8*atr and handle_low >= right_rim-0.5*depth:
            add("Cup and Handle candidate", "BUY", "candidate",
                "Rims are aligned and handle retracement is limited; breakout still required")
            line("CUP_RIM", "Cup rim / breakout", (left_rim+right_rim)/2, "BUY", "pattern")
    left_side = c.iloc[-80:-60]
    cup_middle = c.iloc[-60:-20]
    right_side = c.iloc[-20:]
    if len(left_side) == 20 and len(cup_middle) == 40 and len(right_side) == 20:
        left_mid, center, right_mid = float(left_side.mean()), float(cup_middle.min()), float(right_side.mean())
        if center < min(left_mid, right_mid)-0.8*atr and abs(left_mid-right_mid) <= 1.2*atr:
            add("Rounding Bottom candidate", "BUY", "candidate", "Broad U-shaped recovery; neckline breakout required")
    prior_move = float(c.iloc[-11]-c.iloc[-21])
    current_move = float(c.iloc[-1]-c.iloc[-11])
    if prior_move < -2.5*atr and current_move > 1.5*atr:
        add("V-Reversal bullish candidate", "BUY", "candidate", "Sharp downside impulse followed by upside recovery")
    elif prior_move > 2.5*atr and current_move < -1.5*atr:
        add("V-Reversal bearish candidate", "SELL", "candidate", "Sharp upside impulse followed by downside recovery")

    # Harmonic X-A-B-C-D candidates from five alternating confirmed pivots.
    pivots = sorted([(i, v, "H") for i, v in highs] + [(i, v, "L") for i, v in lows])
    if len(pivots) >= 5:
        q = pivots[-5:]
        # Collapse adjacent same-type pivots to keep an alternating swing sequence.
        alt = []
        for item in q:
            if alt and alt[-1][2] == item[2]:
                if (item[1] > alt[-1][1]) == (item[2] == "H"):
                    alt[-1] = item
            else:
                alt.append(item)
        if len(alt) == 5:
            x0, a0, b0, c0, d0 = alt
            xa = abs(a0[1]-x0[1]); ab = abs(b0[1]-a0[1])
            bc = abs(c0[1]-b0[1]); cd = abs(d0[1]-c0[1])
            if min(xa,ab,bc,cd) > 0:
                r_ab = ab/xa; r_bc = bc/ab; r_cd = cd/ab
                bullish_shape = [z[2] for z in alt] == ["L","H","L","H","L"]
                bearish_shape = [z[2] for z in alt] == ["H","L","H","L","H"]
                direction = "BUY" if bullish_shape else "SELL" if bearish_shape else "NEUTRAL"
                harmonic_specs = {
                    "Gartley": (0.55,0.68,0.35,0.95,0.70,0.86),
                    "Bat": (0.35,0.55,0.35,0.95,0.82,0.94),
                    "Butterfly": (0.72,0.82,0.35,0.95,1.18,1.38),
                    "Crab": (0.35,0.68,0.35,0.95,1.50,1.75),
                    "Shark": (0.35,0.90,0.90,1.20,1.00,1.80),
                    "Cypher": (0.35,0.65,1.20,1.50,0.70,0.82),
                }
                for name, (ab_min,ab_max,bc_min,bc_max,cd_min,cd_max) in harmonic_specs.items():
                    if ab_min <= r_ab <= ab_max and bc_min <= r_bc <= bc_max and cd_min <= r_cd <= cd_max:
                        add(f"{name} harmonic candidate", direction, "candidate",
                            f"XA/AB={r_ab:.3f}, AB/BC={r_bc:.3f}, AB/CD={r_cd:.3f}; PRZ needs validation")
                if 0.85 <= r_cd <= 1.15 and 0.382 <= r_ab <= 0.886:
                    add("AB=CD harmonic candidate", direction, "candidate",
                        f"AB/CD={r_cd:.3f}; ratio match only, not a trade trigger")

    # Elliott wave heuristic: only report a plausible five-swing impulse, never assert exact counts.
    if len(pivots) >= 6:
        q = pivots[-6:]
        vals = [z[1] for z in q]
        types = [z[2] for z in q]
        alternating = all(types[i] != types[i-1] for i in range(1, len(types)))
        up_impulse = alternating and types[0] == "L" and vals[1] > vals[0] and vals[2] > vals[0] and vals[3] > vals[1] and vals[4] > vals[2] and vals[5] > vals[3]
        down_impulse = alternating and types[0] == "H" and vals[1] < vals[0] and vals[2] < vals[0] and vals[3] < vals[1] and vals[4] < vals[2] and vals[5] < vals[3]
        if up_impulse:
            add("Elliott 5-wave bullish impulse candidate", "BUY", "candidate",
                "Six alternating pivots satisfy a basic impulse geometry; wave rules and degree remain unconfirmed")
        elif down_impulse:
            add("Elliott 5-wave bearish impulse candidate", "SELL", "candidate",
                "Six alternating pivots satisfy a basic impulse geometry; wave rules and degree remain unconfirmed")

    # Wyckoff / VSA proxies use tick volume only when the feed provides it.
    box = d.iloc[-60:-1]
    box_hi, box_lo = float(box.high.max()), float(box.low.min())
    vol_name = "volume" if "volume" in d.columns else "tick_volume" if "tick_volume" in d.columns else None
    if float(last.low) < box_lo and close > box_lo:
        add("Wyckoff Spring", "BUY", "candidate", "Range low swept and reclaimed")
    if float(last.high) > box_hi and close < box_hi:
        add("Wyckoff Upthrust", "SELL", "candidate", "Range high swept and rejected")
    if vol_name:
        volumes = pd.to_numeric(d[vol_name], errors="coerce").fillna(0)
        base_vol = float(volumes.tail(50).iloc[:-1].median())
        if base_vol > 0 and float(volumes.iloc[-1]) > 1.8*base_vol:
            spread = float(last.high-last.low)
            if spread < 0.65*atr and abs(float(last.close-last.open)) < 0.25*atr:
                add("VSA No Demand / No Supply candidate", "NEUTRAL", "candidate",
                    "High tick-volume with narrow spread and small body; feed is tick-volume proxy")
            elif spread > 1.5*atr and float(last.close-last.open) > 0:
                add("VSA effort/result bullish candidate", "BUY", "candidate", "Wide spread with elevated tick volume")
            elif spread > 1.5*atr and float(last.close-last.open) < 0:
                add("VSA effort/result bearish candidate", "SELL", "candidate", "Wide spread with elevated tick volume")

    # Gann: project 1x1-style ATR/time reference levels; diagonal angles need chart-time objects.
    gann_unit = atr / 10.0
    line("GANN_UP_1X1", "Gann 1x1 projected +10 bars", close + 10*gann_unit, "BUY", "gann")
    line("GANN_DN_1X1", "Gann 1x1 projected -10 bars", max(1e-9, close - 10*gann_unit), "SELL", "gann")
    line("GANN_HALF", "Gann half-range", (hi+lo)/2, "NEUTRAL", "gann")

    # Classical compression / triangle / wedge candidates from pivot regression slopes.
    if len(highs) >= 3 and len(lows) >= 3:
        hp, lp = highs[-5:], lows[-5:]
        hs = np.polyfit([z[0] for z in hp], [z[1] for z in hp], 1)[0] if len(hp) >= 2 else 0
        ls = np.polyfit([z[0] for z in lp], [z[1] for z in lp], 1)[0] if len(lp) >= 2 else 0
        if hs < 0 < ls:
            add("Symmetrical Triangle candidate", "NEUTRAL", "candidate", "Lower highs and higher lows")
        elif abs(hs) < 0.05*atr and ls > 0.05*atr:
            add("Ascending Triangle candidate", "BUY", "candidate", "Flat resistance with rising swing lows")
        elif abs(ls) < 0.05*atr and hs < -0.05*atr:
            add("Descending Triangle candidate", "SELL", "candidate", "Flat support with falling swing highs")
        elif hs > 0.05*atr and ls > hs:
            add("Rising Wedge candidate", "SELL", "candidate", "Both boundaries rising; lower boundary steeper")
        elif hs < -0.05*atr and ls < hs:
            add("Falling Wedge candidate", "BUY", "candidate", "Both boundaries falling; upper boundary steeper")

    # Wilder RSI, Williams %R, ROC, ATR and ADX snapshot; values are informational.
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi14 = 100 - 100/(1+rs)
    will_hi, will_lo = h.rolling(14).max(), l.rolling(14).min()
    willr = -100*(will_hi-c)/(will_hi-will_lo).replace(0, np.nan)
    roc = c.pct_change(12)*100
    plus_dm = h.diff().clip(lower=0)
    minus_dm = (-l.diff()).clip(lower=0)
    plus_di = 100*plus_dm.ewm(alpha=1/14, adjust=False).mean()/tr.ewm(alpha=1/14, adjust=False).mean().replace(0,np.nan)
    minus_di = 100*minus_dm.ewm(alpha=1/14, adjust=False).mean()/tr.ewm(alpha=1/14, adjust=False).mean().replace(0,np.nan)
    dx = 100*(plus_di-minus_di).abs()/(plus_di+minus_di).replace(0,np.nan)
    adx14 = dx.ewm(alpha=1/14, adjust=False).mean()
    indicators = {
        "rsi_14": round(float(rsi14.iloc[-1]), 2) if np.isfinite(rsi14.iloc[-1]) else None,
        "williams_r_14": round(float(willr.iloc[-1]), 2) if np.isfinite(willr.iloc[-1]) else None,
        "roc_12_pct": round(float(roc.iloc[-1]), 3) if np.isfinite(roc.iloc[-1]) else None,
        "atr_14": round(float(atr), 5),
        "adx_14": round(float(adx14.iloc[-1]), 2) if np.isfinite(adx14.iloc[-1]) else None,
        "plus_di": round(float(plus_di.iloc[-1]), 2) if np.isfinite(plus_di.iloc[-1]) else None,
        "minus_di": round(float(minus_di.iloc[-1]), 2) if np.isfinite(minus_di.iloc[-1]) else None,
        "bollinger_width": round(float((4*sd20.iloc[-1]/sma20.iloc[-1])*100), 3) if sma20.iloc[-1] else None,
    }

    # Make keys unique before exporting; one annotation per horizontal chart level.
    unique_objects = {}
    for obj in objects:
        unique_objects[obj["key"]] = obj
    objects = list(unique_objects.values())

    return {
        "patterns": patterns,
        "objects": objects[:80],
        "pattern_count": len(patterns),
        "drawing_count": len(objects[:80]),
        "indicators": indicators,
        "groups": PATTERN_GROUPS,
        "data_requirements": DATA_REQUIREMENTS,
        "note": "Pattern candidates are probabilistic; forming patterns are not confirmed entries.",
    }
