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

    strategy_votes = {
        "trend": trend_vote,
        "momentum": momentum_vote,
        "structure": structure_vote,
        "break_of_structure": bos_vote,
        "liquidity": liquidity_vote,
        "candles": candle_vote,
    }
    vote_labels = {
        "trend": "24h EMA trend",
        "momentum": "MACD + RSI momentum",
        "structure": "HH/HL yoki LH/LL market structure",
        "break_of_structure": "20-candle BOS",
        "liquidity": "Liquidity sweep/reclaim",
        "candles": "Engulfing + impulse candle pressure",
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
