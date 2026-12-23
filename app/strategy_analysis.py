"""Evidence-based analysis of every closed 5-minute candle in the previous 24 hours."""
import pandas as pd

from app.analysis_engine import _rsi


def _directional_bias(score: int, structure: str, bullish_engulf: bool,
                      bearish_engulf: bool, last_five: pd.Series) -> str | None:
    """A directional watch bias is weaker than a trade signal; entry filters still apply."""
    up_count = int((last_five > 0).sum())
    down_count = int((last_five < 0).sum())
    if score >= 2 and structure == "BUY" and (bullish_engulf or up_count >= 3):
        return "BUY"
    if score <= -2 and structure == "SELL" and (bearish_engulf or down_count >= 3):
        return "SELL"
    return None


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
    trend_vote = momentum_vote = structure_vote = bos_vote = liquidity_vote = candle_vote = 0

    if ema20.iloc[-1] > ema50.iloc[-1] and current > ema20.iloc[-1]:
        score += 2
        trend_vote = 1
        evidence.append("24h trend: EMA20 > EMA50 va narx EMA20 ustida (bullish)")
    elif ema20.iloc[-1] < ema50.iloc[-1] and current < ema20.iloc[-1]:
        score -= 2
        trend_vote = -1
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
    if macd.iloc[-1] > macd_signal.iloc[-1] and 52 <= rsi_value < 70:
        momentum_vote = 1
    elif macd.iloc[-1] < macd_signal.iloc[-1] and 30 < rsi_value <= 48:
        momentum_vote = -1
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
    else:
        evidence.append(f"RSI {rsi_value:.1f}: momentum neytral")

    # Compare the latest 3-hour swing with the preceding 3-hour swing.
    recent = window.tail(36)
    prior_swing = window.iloc[-72:-36]
    structure = "NEUTRAL"
    if len(prior_swing) >= 20:
        rh, rl = float(recent.high.max()), float(recent.low.min())
        ph, pl = float(prior_swing.high.max()), float(prior_swing.low.min())
        if rh > ph and rl > pl:
            score += 2
            structure = "BUY"
            structure_vote = 1
            evidence.append("Structure: Higher High + Higher Low (bullish)")
        elif rh < ph and rl < pl:
            score -= 2
            structure = "SELL"
            structure_vote = -1
            evidence.append("Structure: Lower High + Lower Low (bearish)")
        else:
            evidence.append("Structure: range/transition — aniq HH-HL yoki LH-LL yo‘q")

    prior20 = window.iloc[-21:-1]
    if len(prior20) == 20:
        prior_high, prior_low = float(prior20.high.max()), float(prior20.low.min())
        if current > prior_high:
            bos_vote = 1
            score += 2
            evidence.append("BOS bullish: 5m close oldingi 20 sham high darajasidan yuqori")
        elif current < prior_low:
            bos_vote = -1
            score -= 2
            evidence.append("BOS bearish: 5m close oldingi 20 sham low darajasidan past")
        else:
            evidence.append("BOS: 20 sham diapazoni buzilmagan")

    prior12 = window.iloc[-13:-1]
    if len(prior12) == 12:
        old_high, old_low = float(prior12.high.max()), float(prior12.low.min())
        if float(last.high) > old_high and current < old_high:
            score -= 1
            liquidity_vote = -1
            evidence.append("Liquidity sweep: yuqori likvidlik olindi, narx ichkarida yopildi")
        elif float(last.low) < old_low and current > old_low:
            score += 1
            liquidity_vote = 1
            evidence.append("Liquidity sweep: pastki likvidlik olindi, narx qayta yuqorida yopildi")

    # Evaluate each closed candle against the previous candle, not just the final chart image.
    candle_sign = (window.close > window.open).astype(int) - (window.close < window.open).astype(int)
    bullish_engulf = bearish_engulf = False
    bullish_engulfs = bearish_engulfs = 0
    for i in range(1, len(window)):
        prev, cur = window.iloc[i - 1], window.iloc[i]
        bull = (cur.close > cur.open and prev.close < prev.open
                and cur.close >= prev.open and cur.open <= prev.close)
        bear = (cur.close < cur.open and prev.close > prev.open
                and cur.open >= prev.open and cur.close <= prev.close)
        bullish_engulfs += int(bull)
        bearish_engulfs += int(bear)
        if i == len(window) - 1:
            bullish_engulf, bearish_engulf = bull, bear

    candle_range = (window.high - window.low).clip(lower=1e-9)
    body_ratio = (window.close - window.open).abs() / candle_range
    bullish_impulses = int(((candle_sign > 0) & (body_ratio >= .65)).sum())
    bearish_impulses = int(((candle_sign < 0) & (body_ratio >= .65)).sum())
    bullish_count = int((candle_sign > 0).sum())
    bearish_count = int((candle_sign < 0).sum())
    last_five = candle_sign.tail(5)
    if bullish_engulf:
        score += 1
        evidence.append("Oxirgi yopilgan sham: bullish engulfing")
    elif bearish_engulf:
        score -= 1
        evidence.append("Oxirgi yopilgan sham: bearish engulfing")
    elif body_ratio.iloc[-1] >= .65 and last.close > last.open:
        score += 1
        evidence.append("Oxirgi yopilgan sham: kuchli bullish impuls")
    elif body_ratio.iloc[-1] >= .65 and last.close < last.open:
        score -= 1
        evidence.append("Oxirgi yopilgan sham: kuchli bearish impuls")

    # Count candle pressure as one family, not as dozens of correlated votes.
    if bearish_engulfs >= max(3, bullish_engulfs * 1.5) and bearish_impulses > bullish_impulses:
        candle_vote = -1
    elif bullish_engulfs >= max(3, bearish_engulfs * 1.5) and bullish_impulses > bearish_impulses:
        candle_vote = 1

    # Additional independent strategy families (closed candles only).
    # DMI/ADX trend-strength confirmation.
    plus_dm = window.high.diff()
    minus_dm = -window.low.diff()
    tr_series = pd.concat([
        window.high - window.low,
        (window.high - window.close.shift()).abs(),
        (window.low - window.close.shift()).abs(),
    ], axis=1).max(axis=1)
    atr_series = tr_series.ewm(alpha=1/14, adjust=False).mean()
    plus_di_series = 100 * plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0).ewm(alpha=1/14, adjust=False).mean() / atr_series.replace(0, 1e-9)
    minus_di_series = 100 * minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0).ewm(alpha=1/14, adjust=False).mean() / atr_series.replace(0, 1e-9)
    dx_series = 100 * (plus_di_series - minus_di_series).abs() / (plus_di_series + minus_di_series).replace(0, 1e-9)
    adx_series = dx_series.ewm(alpha=1/14, adjust=False).mean()
    adx_value = float(adx_series.iloc[-1])
    dmi_vote = 1 if adx_value >= 18 and plus_di_series.iloc[-1] > minus_di_series.iloc[-1] else -1 if adx_value >= 18 and minus_di_series.iloc[-1] > plus_di_series.iloc[-1] else 0
    evidence.append(f"DMI/ADX: ADX {adx_value:.1f}, +DI {plus_di_series.iloc[-1]:.1f}, -DI {minus_di_series.iloc[-1]:.1f}")

    # Bollinger mean-reversion setup; requires a closed-candle reversal.
    bb_mid = close.rolling(20).mean()
    bb_std = close.rolling(20).std(ddof=0)
    bb_upper, bb_lower = bb_mid + 2 * bb_std, bb_mid - 2 * bb_std
    bollinger_vote = 0
    if current <= float(bb_lower.iloc[-1]) and rsi_value < 38 and last.close > last.open:
        bollinger_vote = 1
    elif current >= float(bb_upper.iloc[-1]) and rsi_value > 62 and last.close < last.open:
        bollinger_vote = -1
    evidence.append(f"Bollinger(20,2): close {current:.2f}; bands {bb_lower.iloc[-1]:.2f}/{bb_upper.iloc[-1]:.2f}")

    # Fibonacci retracement reaction: confluence with a directional rejection candle.
    fib_high, fib_low = float(window.high.max()), float(window.low.min())
    fib_span = max(fib_high - fib_low, 1e-9)
    fib_382_level, fib_618_level = fib_high - fib_span * .382, fib_high - fib_span * .618
    fib_tolerance = max(float(atr.iloc[-1]) * .20, current * .0002)
    fib_vote = 0
    if structure == "BUY" and min(abs(current - fib_382_level), abs(current - fib_618_level)) <= fib_tolerance and last.close > last.open:
        fib_vote = 1
    elif structure == "SELL" and min(abs(current - fib_382_level), abs(current - fib_618_level)) <= fib_tolerance and last.close < last.open:
        fib_vote = -1
    evidence.append(f"Fibonacci: 38.2% {fib_382_level:.2f}, 61.8% {fib_618_level:.2f}")

    # Support/resistance breakout or rejection using the preceding 48 closed bars.
    sr_window = window.iloc[-49:-1]
    sr_vote = 0
    if len(sr_window) >= 30:
        resistance_48, support_48 = float(sr_window.high.max()), float(sr_window.low.min())
        if current > resistance_48 and last.close > last.open:
            sr_vote = 1
        elif current < support_48 and last.close < last.open:
            sr_vote = -1
        elif float(last.high) > resistance_48 and current < resistance_48:
            sr_vote = -1
        elif float(last.low) < support_48 and current > support_48:
            sr_vote = 1
    evidence.append("Support/resistance: " + ("BUY breakout/reclaim" if sr_vote > 0 else "SELL breakout/rejection" if sr_vote < 0 else "range ichida"))

    # Stochastic oscillator crossover, confirmed by the current candle.
    lowest_14, highest_14 = low.rolling(14).min(), high.rolling(14).max()
    stoch_k = 100 * (close - lowest_14) / (highest_14 - lowest_14).replace(0, 1e-9)
    stoch_d = stoch_k.rolling(3).mean()
    stoch_vote = 0
    if len(stoch_k) >= 3 and stoch_k.iloc[-2] <= stoch_d.iloc[-2] and stoch_k.iloc[-1] > stoch_d.iloc[-1] and stoch_k.iloc[-1] < 35:
        stoch_vote = 1
    elif len(stoch_k) >= 3 and stoch_k.iloc[-2] >= stoch_d.iloc[-2] and stoch_k.iloc[-1] < stoch_d.iloc[-1] and stoch_k.iloc[-1] > 65:
        stoch_vote = -1
    evidence.append(f"Stochastic(14,3): K {stoch_k.iloc[-1]:.1f}, D {stoch_d.iloc[-1]:.1f}")

    # Double-top / double-bottom (M/W) approximation from separated swing points.
    pattern_vote = 0
    pattern_window = window.tail(100).reset_index(drop=True)
    pivot_highs = [i for i in range(2, len(pattern_window)-2)
                   if pattern_window.high.iloc[i] >= pattern_window.high.iloc[i-2:i+3].max()]
    pivot_lows = [i for i in range(2, len(pattern_window)-2)
                  if pattern_window.low.iloc[i] <= pattern_window.low.iloc[i-2:i+3].min()]
    pattern_tol = max(float(atr.iloc[-1]) * .35, current * .0003)
    if len(pivot_highs) >= 2:
        p1, p2 = pivot_highs[-2], pivot_highs[-1]
        h1, h2 = float(pattern_window.high.iloc[p1]), float(pattern_window.high.iloc[p2])
        neckline = float(pattern_window.low.iloc[p1:p2+1].min())
        if p2 - p1 >= 5 and abs(h1-h2) <= pattern_tol and current < neckline:
            pattern_vote = -1
    if len(pivot_lows) >= 2:
        p1, p2 = pivot_lows[-2], pivot_lows[-1]
        l1, l2 = float(pattern_window.low.iloc[p1]), float(pattern_window.low.iloc[p2])
        neckline = float(pattern_window.high.iloc[p1:p2+1].max())
        if p2 - p1 >= 5 and abs(l1-l2) <= pattern_tol and current > neckline:
            pattern_vote = 1
    evidence.append("Chart pattern: " + ("M/double-top breakdown" if pattern_vote < 0 else "W/double-bottom breakout" if pattern_vote > 0 else "confirmed M/W pattern not found"))

    strategy_votes = {
        "trend": trend_vote,
        "momentum": momentum_vote,
        "structure": structure_vote,
        "break_of_structure": bos_vote,
        "liquidity": liquidity_vote,
        "candles": candle_vote,
        "dmi_adx": dmi_vote,
        "bollinger_reversal": bollinger_vote,
        "fibonacci_reaction": fib_vote,
        "support_resistance": sr_vote,
        "stochastic_cross": stoch_vote,
        "chart_patterns_mw": pattern_vote,
    }
    vote_labels = {
        "trend": "24h EMA trend",
        "momentum": "MACD + RSI momentum",
        "structure": "HH/HL yoki LH/LL market structure",
        "break_of_structure": "20-candle BOS",
        "liquidity": "Liquidity sweep/reclaim",
        "candles": "Engulfing + impulse candle pressure",
        "dmi_adx": "ADX + Directional Movement Index",
        "bollinger_reversal": "Bollinger Bands mean-reversion",
        "fibonacci_reaction": "Fibonacci 38.2/61.8 reaction",
        "support_resistance": "Support/resistance breakout or rejection",
        "stochastic_cross": "Stochastic oscillator crossover",
        "chart_patterns_mw": "M/W double-top or double-bottom pattern",
    }
    strategy_reasons = [
        f"{vote_labels[name]}: {'BUY' if vote > 0 else 'SELL'}"
        for name, vote in strategy_votes.items() if vote
    ]
    buy_votes = sum(vote > 0 for vote in strategy_votes.values())
    sell_votes = sum(vote < 0 for vote in strategy_votes.values())

    direction = "BUY" if score >= 3 else "SELL" if score <= -3 else "WAIT"
    if direction == "BUY" and not (current > ema20.iloc[-1] and macd.iloc[-1] > macd_signal.iloc[-1] and rsi_value < 70):
        direction = "WAIT"
        evidence.append("Filter: BUY uchun EMA, MACD va RSI tasdig‘i to‘liq emas")
    elif direction == "SELL" and not (current < ema20.iloc[-1] and macd.iloc[-1] < macd_signal.iloc[-1] and rsi_value > 30):
        direction = "WAIT"
        evidence.append("Filter: SELL uchun EMA, MACD va RSI tasdig‘i to‘liq emas")

    bias = _directional_bias(int(score), structure, bullish_engulf, bearish_engulf, last_five)
    if direction == "WAIT" and bias:
        evidence.append(
            f"Watch bias: {bias} — structure va yopilgan shamlar shu tomonni qo‘llayapti; "
            "bu hali entry signali emas."
        )

    evidence.append(
        f"24h shamlar tekshiruvi: bullish {bullish_count}, bearish {bearish_count}; "
        f"engulfing B/S {bullish_engulfs}/{bearish_engulfs}; "
        f"kuchli impuls B/S {bullish_impulses}/{bearish_impulses}."
    )
    recent_sequence = "".join("↑" if x > 0 else "↓" if x < 0 else "·" for x in last_five)

    range_high, range_low = float(window.high.max()), float(window.low.min())
    span = max(range_high-range_low, 1e-9)
    return {
        "direction": direction, "bias": bias, "structure": structure,
        "score": score, "strategy_votes": strategy_votes,
        "strategy_reasons": strategy_reasons,
        "strategy_diagnostics": evidence,
        "buy_votes": buy_votes, "sell_votes": sell_votes,
        "bars": len(window),
        "bullish_candles": bullish_count, "bearish_candles": bearish_count,
        "bullish_engulfings": bullish_engulfs, "bearish_engulfings": bearish_engulfs,
        "bullish_impulses": bullish_impulses, "bearish_impulses": bearish_impulses,
        "last_five_sequence": recent_sequence,
        "start": str(window.datetime.iloc[0]), "end": str(end),
        "price": current, "support": float(previous.low.min()),
        "resistance": float(previous.high.max()), "atr": float(atr.iloc[-1]),
        "rsi": rsi_value, "ema20": float(ema20.iloc[-1]), "ema50": float(ema50.iloc[-1]),
        "fib_382": range_high-span*.382, "fib_618": range_high-span*.618,
        "range_high": range_high, "range_low": range_low, "evidence": evidence,
    }
