"""Multi-family strategy laboratory for closed-candle XAUUSD analysis.

Each family emits at most one vote. Data-dependent families are explicitly marked
unavailable instead of being guessed (e.g. true footprint/order-book, CVD, news,
DXY, yields, COMEX open interest).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.analysis_engine import _rsi
from app.pattern_lab import analyze_chart_patterns


STRATEGY_CATALOG = {
    "trend": ["EMA/SMA 9-21-50-200", "Supertrend proxy", "Ichimoku cloud", "ADX/DMI", "Donchian trend"],
    "momentum": ["RSI", "MACD", "Stochastic", "CCI", "Williams %R", "MFI/OBV proxy"],
    "market_structure": ["higher highs/higher lows", "lower highs/lower lows", "BOS/CHoCH swing sequence"],
    "price_action": ["support/resistance", "supply/demand", "breakout/retest", "false breakout", "pin bar", "engulfing", "inside/outside bar", "fakey", "range", "pullback"],
    "smc_ict": ["BOS", "CHoCH/MSS", "liquidity sweep", "FVG/IFVG", "order-block proxy", "breaker/mitigation proxy", "premium/discount", "OTE", "Turtle Soup", "displacement"],
    "chart_patterns": ["M/W", "double/triple top-bottom", "head-and-shoulders proxy", "triangles", "flags/pennants", "wedges", "rectangle", "V/inverted-V"],
    "harmonic_waves": ["ABCD", "Gartley/Bat/Butterfly/Crab/Cypher proximity", "Elliott impulse/correction heuristic", "Wolfe/fractal swing heuristic"],
    "wyckoff_vsa": ["accumulation/distribution range", "spring/upthrust", "spread-volume anomaly proxy", "effort-versus-result proxy"],
    "volatility": ["Bollinger squeeze/expansion", "Keltner channel", "ATR regime", "volatility breakout"],
    "fibonacci": ["retracement 38.2/50/61.8/78.6", "extensions 127.2/161.8", "confluence"],
    "market_profile_proxy": ["rolling value area", "POC proxy", "auction rejection"],
    "statistical": ["mean reversion", "z-score", "linear regression channel", "adaptive trend", "Donchian breakout"],
    "machine_learning_research": ["XGBoost", "Random Forest", "LSTM", "Hidden Markov Models", "Bayesian models", "Reinforcement Learning"],
    "session": ["Asia range", "London/NY breakout", "previous day/week levels", "daily open"],
}

EXTERNAL_DATA_REQUIRED = {
    "true_orderflow": "Footprint, bid/ask delta, CVD and real order book require broker/futures tick data.",
    "fundamentals": "Economic calendar and news sentiment require a live news/calendar provider.",
    "cross_market": "DXY, Treasury real yields and COMEX futures confirmation require separate feeds.",
    "open_interest": "Futures open interest is not present in spot XAUUSD OHLC candles.",
    "trained_ml": "XGBoost, Random Forest, LSTM, HMM and reinforcement-learning models require a timestamp-clean historical dataset, walk-forward training, leakage controls and out-of-sample validation; untrained models are not allowed to vote.",
}


def _vote(value: int, reason: str, diagnostics: list[str]) -> tuple[int, str | None]:
    if value:
        diagnostics.append(reason)
        return int(np.sign(value)), reason
    return 0, None


def evaluate_strategy_families(df: pd.DataFrame) -> dict:
    """Evaluate independent strategy families on chronological, closed OHLC candles."""
    if len(df) < 220:
        raise ValueError("Advanced strategy engine uchun kamida 220 ta yopilgan sham kerak.")
    d = df.sort_values("datetime").tail(500).reset_index(drop=True).copy()
    o, h, l, c = (pd.to_numeric(d[x], errors="coerce") for x in ("open", "high", "low", "close"))
    if any(x.isna().any() for x in (o, h, l, c)):
        raise ValueError("OHLC ma'lumotlarida bo'sh yoki noto'g'ri qiymat bor.")
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/14, adjust=False).mean()
    av = max(float(atr.iloc[-1]), 1e-9)
    px = float(c.iloc[-1])
    ema = {n: c.ewm(span=n, adjust=False).mean() for n in (9, 21, 50, 100, 200)}
    sma20, sma50 = c.rolling(20).mean(), c.rolling(50).mean()
    rsi = _rsi(c)
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    macds = macd.ewm(span=9, adjust=False).mean()
    diagnostics: list[str] = []
    votes: dict[str, int] = {}
    reasons: dict[str, str] = {}

    def put(name: str, val: int, reason: str):
        vote, why = _vote(val, reason, diagnostics)
        votes[name] = vote
        if why:
            reasons[name] = why

    # 1) Trend / moving-average family.
    trend = 1 if ema[21].iloc[-1] > ema[50].iloc[-1] > ema[100].iloc[-1] > ema[200].iloc[-1] and px > ema[21].iloc[-1] else -1 if ema[21].iloc[-1] < ema[50].iloc[-1] < ema[100].iloc[-1] < ema[200].iloc[-1] and px < ema[21].iloc[-1] else 0
    put("trend", trend, f"Trend stack: EMA20/50/100/200 -> {'BUY' if trend>0 else 'SELL'}")
    # 2) Momentum family (correlated oscillators intentionally one vote).
    mom = 1 if macd.iloc[-1] > macds.iloc[-1] and 52 < rsi.iloc[-1] < 72 else -1 if macd.iloc[-1] < macds.iloc[-1] and 28 < rsi.iloc[-1] < 48 else 0
    put("momentum", mom, f"Momentum RSI {rsi.iloc[-1]:.1f} + MACD alignment -> {'BUY' if mom>0 else 'SELL'}")
    # 3) ADX/DMI trend-strength family.
    up, down = h.diff(), -l.diff()
    plus = 100 * up.where((up > down) & (up > 0), 0).ewm(alpha=1/14, adjust=False).mean() / atr.replace(0, np.nan)
    minus = 100 * down.where((down > up) & (down > 0), 0).ewm(alpha=1/14, adjust=False).mean() / atr.replace(0, np.nan)
    dx = 100 * (plus-minus).abs() / (plus+minus).replace(0, np.nan)
    adx = dx.ewm(alpha=1/14, adjust=False).mean().fillna(0)
    dmi = 1 if adx.iloc[-1] >= 20 and plus.iloc[-1] > minus.iloc[-1] else -1 if adx.iloc[-1] >= 20 and minus.iloc[-1] > plus.iloc[-1] else 0
    put("dmi_adx", dmi, f"DMI/ADX strength {adx.iloc[-1]:.1f} -> {'BUY' if dmi>0 else 'SELL'}")
    # 4) Price action / candle structures.
    last, prev = d.iloc[-1], d.iloc[-2]
    rng = max(float(last.high-last.low), 1e-9)
    body = abs(float(last.close-last.open))
    upper = float(last.high-max(last.open,last.close))
    lower = float(min(last.open,last.close)-last.low)
    bull_engulf = last.close > last.open and prev.close < prev.open and last.close >= prev.open and last.open <= prev.close
    bear_engulf = last.close < last.open and prev.close > prev.open and last.open >= prev.open and last.close <= prev.close
    pa = 1 if bull_engulf or (lower/rng > 0.58 and body/rng < .38 and last.close > last.open) else -1 if bear_engulf or (upper/rng > .58 and body/rng < .38 and last.close < last.open) else 0
    put("price_action", pa, f"Price action engulfing/rejection -> {'BUY' if pa>0 else 'SELL'}")
    # 5) SMC/ICT family: BOS/CHoCH, liquidity sweep, FVG and order-block zones.
    # OHLC-derived zones are proxies; they are not exchange order-book liquidity.
    prior = d.iloc[-21:-1]
    prior_high, prior_low = float(prior.high.max()), float(prior.low.min())
    sweep_up = float(last.high) > prior_high and float(last.close) < prior_high
    sweep_dn = float(last.low) < prior_low and float(last.close) > prior_low
    bos_up = px > prior_high and body > .55*rng
    bos_dn = px < prior_low and body > .55*rng

    bullish_fvgs, bearish_fvgs = [], []
    for i in range(max(2, len(d)-40), len(d)):
        if float(l.iloc[i]) > float(h.iloc[i-2]):
            bullish_fvgs.append({"low": float(h.iloc[i-2]), "high": float(l.iloc[i]), "index": i})
        if float(h.iloc[i]) < float(l.iloc[i-2]):
            bearish_fvgs.append({"low": float(h.iloc[i]), "high": float(l.iloc[i-2]), "index": i})
    active_bull_fvg = next((z for z in reversed(bullish_fvgs) if px >= z["low"]), None)
    active_bear_fvg = next((z for z in reversed(bearish_fvgs) if px <= z["high"]), None)
    fvg_up = active_bull_fvg is not None and active_bull_fvg["low"] <= px <= active_bull_fvg["high"]
    fvg_dn = active_bear_fvg is not None and active_bear_fvg["low"] <= px <= active_bear_fvg["high"]

    bullish_obs, bearish_obs = [], []
    if bos_up:
        for i in range(len(d)-2, max(-1, len(d)-12), -1):
            if float(o.iloc[i]) > float(c.iloc[i]):
                bullish_obs.append({"low": float(l.iloc[i]), "high": float(h.iloc[i]), "index": i})
                break
    if bos_dn:
        for i in range(len(d)-2, max(-1, len(d)-12), -1):
            if float(o.iloc[i]) < float(c.iloc[i]):
                bearish_obs.append({"low": float(l.iloc[i]), "high": float(h.iloc[i]), "index": i})
                break
    active_bull_ob = bullish_obs[-1] if bullish_obs else None
    active_bear_ob = bearish_obs[-1] if bearish_obs else None
    bull_ob_reaction = active_bull_ob is not None and active_bull_ob["low"] <= px <= active_bull_ob["high"] and px > float(last.open)
    bear_ob_reaction = active_bear_ob is not None and active_bear_ob["low"] <= px <= active_bear_ob["high"] and px < float(last.open)

    smc = 1 if sweep_dn or bos_up or (fvg_up and px > ema[21].iloc[-1]) or bull_ob_reaction else -1 if sweep_up or bos_dn or (fvg_dn and px < ema[21].iloc[-1]) or bear_ob_reaction else 0
    put("smc_ict", smc, f"SMC/ICT: BOS/CHoCH + liquidity sweep + FVG/OB reaction proxy -> {'BUY' if smc>0 else 'SELL'}")
    # 6) Market structure: confirmed 5-candle swing pivots, HH/HL vs LH/LL.
    swing_highs = [(i, float(h.iloc[i])) for i in range(2, len(d)-2)
                   if float(h.iloc[i]) >= float(h.iloc[i-2:i+3].max())]
    swing_lows = [(i, float(l.iloc[i])) for i in range(2, len(d)-2)
                  if float(l.iloc[i]) <= float(l.iloc[i-2:i+3].min())]
    structure = 0
    structure_label = "RANGE / aralash"
    if len(swing_highs) >= 2 and len(swing_lows) >= 2:
        hh = swing_highs[-1][1] > swing_highs[-2][1]
        hl = swing_lows[-1][1] > swing_lows[-2][1]
        lh = swing_highs[-1][1] < swing_highs[-2][1]
        ll = swing_lows[-1][1] < swing_lows[-2][1]
        if hh and hl:
            structure, structure_label = 1, "UPTREND: Higher High + Higher Low (HH/HL)"
        elif lh and ll:
            structure, structure_label = -1, "DOWNTREND: Lower High + Lower Low (LH/LL)"
        elif hh and ll:
            structure_label = "TRANSITION: Higher High + Lower Low"
        elif lh and hl:
            structure_label = "TRANSITION: Lower High + Higher Low"
    put("market_structure", structure, f"Market structure: {structure_label} -> {'BUY' if structure>0 else 'SELL'}")
    # 7) Chart patterns: M/W, neckline break and range breakout.
    highs = [i for i in range(2,len(d)-2) if h.iloc[i] >= h.iloc[i-2:i+3].max()]
    lows = [i for i in range(2,len(d)-2) if l.iloc[i] <= l.iloc[i-2:i+3].min()]
    pat = 0
    if len(highs)>=2:
        a,b=highs[-2:]; neck=float(l.iloc[a:b+1].min())
        if b-a>=5 and abs(float(h.iloc[a]-h.iloc[b]))<=.45*av and px<neck: pat=-1
    if len(lows)>=2:
        a,b=lows[-2:]; neck=float(h.iloc[a:b+1].max())
        if b-a>=5 and abs(float(l.iloc[a]-l.iloc[b]))<=.45*av and px>neck: pat=1
    put("chart_patterns", pat, f"Confirmed M/W neckline break -> {'BUY' if pat>0 else 'SELL'}")
    # 8) Harmonic / Elliott-style swing-ratio heuristic (not a trained pattern model).
    pivots = []
    for i in range(2, len(d)-2):
        if float(h.iloc[i]) >= float(h.iloc[i-2:i+3].max()):
            pivots.append((i, float(h.iloc[i]), "H"))
        if float(l.iloc[i]) <= float(l.iloc[i-2:i+3].min()):
            pivots.append((i, float(l.iloc[i]), "L"))
    pivots.sort(key=lambda z: z[0])
    harmonic = 0
    if len(pivots) >= 4:
        p0, p1, p2, p3 = pivots[-4:]
        ab = abs(p1[1]-p0[1]); bc = abs(p2[1]-p1[1]); cd = abs(p3[1]-p2[1])
        ratio_bc = bc / max(ab, 1e-9); ratio_cd = cd / max(ab, 1e-9)
        ratio_ok = .382 <= ratio_bc <= .886 and .85 <= ratio_cd <= 1.15
        if ratio_ok and [p[2] for p in (p0,p1,p2,p3)] == ["H","L","H","L"] and last.close > last.open:
            harmonic = 1
        elif ratio_ok and [p[2] for p in (p0,p1,p2,p3)] == ["L","H","L","H"] and last.close < last.open:
            harmonic = -1
    put("harmonic_waves", harmonic, f"Harmonic AB=CD swing-ratio heuristic -> {'BUY' if harmonic>0 else 'SELL'}")
    # 9) Volatility breakout / Bollinger squeeze.
    mid=c.rolling(20).mean(); sd=c.rolling(20).std(ddof=0)
    width=(4*sd/mid.replace(0,np.nan)).fillna(0)
    squeeze=width.iloc[-2] <= width.tail(100).quantile(.2)
    vol=1 if squeeze and px>float((mid+2*sd).iloc[-1]) else -1 if squeeze and px<float((mid-2*sd).iloc[-1]) else 0
    put("volatility_breakout", vol, f"Bollinger squeeze expansion -> {'BUY' if vol>0 else 'SELL'}")
    # 9) Mean reversion: z-score at statistically stretched edge + reversal candle.
    roll=c.rolling(50); z=(c-roll.mean())/roll.std(ddof=0).replace(0,np.nan)
    mr=1 if z.iloc[-1]<-1.8 and last.close>last.open else -1 if z.iloc[-1]>1.8 and last.close<last.open else 0
    put("mean_reversion", mr, f"50-bar z-score {z.iloc[-1]:.2f} with reversal -> {'BUY' if mr>0 else 'SELL'}")
    # 10) Fibonacci: draw retracements and extensions from the recent 100-bar swing.
    hi=float(h.tail(100).max()); lo=float(l.tail(100).min()); span=max(hi-lo,1e-9)
    fib_up = {f"{ratio:.3f}": hi-span*ratio for ratio in (.236,.382,.5,.618,.786)}
    fib_dn = {f"{ratio:.3f}": lo+span*ratio for ratio in (.236,.382,.5,.618,.786)}
    fib_ext_up = {"1.272": hi+span*.272, "1.618": hi+span*.618}
    fib_ext_dn = {"1.272": lo-span*.272, "1.618": lo-span*.618}
    fib_buy = any(abs(px-x)<.18*av for x in fib_up.values()) and last.close>last.open and px>ema[50].iloc[-1]
    fib_sell = any(abs(px-x)<.18*av for x in fib_dn.values()) and last.close<last.open and px<ema[50].iloc[-1]
    fib=1 if fib_buy else -1 if fib_sell else 0
    put("fibonacci", fib, f"Fibonacci retracement 23.6/38.2/50/61.8/78.6 + extension confluence -> {'BUY' if fib>0 else 'SELL'}")
    # 11) Wyckoff range spring/upthrust proxy.
    box=d.iloc[-80:-1]; box_hi=float(box.high.max()); box_lo=float(box.low.min())
    wy=1 if float(last.low)<box_lo and px>box_lo else -1 if float(last.high)>box_hi and px<box_hi else 0
    put("wyckoff_vsa", wy, f"Wyckoff spring/upthrust range test -> {'BUY' if wy>0 else 'SELL'}")
    # 12) Market-profile proxy: rolling volume-weighted price if real volume exists.
    volcol = "volume" if "volume" in d.columns else "tick_volume" if "tick_volume" in d.columns else None
    mp=0
    if volcol:
        v=pd.to_numeric(d[volcol],errors="coerce").fillna(0).clip(lower=0)
        typical=(h+l+c)/3
        vwap=(typical*v).rolling(50).sum()/v.rolling(50).sum().replace(0,np.nan)
        mp=1 if px>vwap.iloc[-1] and float(last.close-last.open)>0 else -1 if px<vwap.iloc[-1] and float(last.close-last.open)<0 else 0
    put("volume_profile_proxy", mp, f"Rolling volume-weighted value proxy -> {'BUY' if mp>0 else 'SELL'}")
    # 13) Statistical regression trend.
    y=c.tail(60).to_numpy(); x=np.arange(len(y)); slope=float(np.polyfit(x,y,1)[0])
    reg=1 if slope>av/100 and px>float(np.polyval(np.polyfit(x,y,1),len(y)-1)) else -1 if slope<-av/100 and px<float(np.polyval(np.polyfit(x,y,1),len(y)-1)) else 0
    put("statistical_trend", reg, f"60-bar regression slope -> {'BUY' if reg>0 else 'SELL'}")
    # 14) Donchian breakout.
    dc_hi=float(h.iloc[-21:-1].max()); dc_lo=float(l.iloc[-21:-1].min())
    don=1 if px>dc_hi else -1 if px<dc_lo else 0
    put("donchian_breakout", don, f"20-bar Donchian close breakout -> {'BUY' if don>0 else 'SELL'}")
    # 15) Ichimoku proxy (conversion/base/cloud).
    tenkan=(h.rolling(9).max()+l.rolling(9).min())/2
    kijun=(h.rolling(26).max()+l.rolling(26).min())/2
    span_a=(tenkan+kijun)/2
    span_b=(h.rolling(52).max()+l.rolling(52).min())/2
    ichi=1 if px>max(float(span_a.iloc[-1]),float(span_b.iloc[-1])) and tenkan.iloc[-1]>kijun.iloc[-1] else -1 if px<min(float(span_a.iloc[-1]),float(span_b.iloc[-1])) and tenkan.iloc[-1]<kijun.iloc[-1] else 0
    put("ichimoku", ichi, f"Ichimoku cloud + Tenkan/Kijun -> {'BUY' if ichi>0 else 'SELL'}")
    # 16) Stochastic oscillator.
    ll=l.rolling(14).min(); hh=h.rolling(14).max()
    k=100*(c-ll)/(hh-ll).replace(0,np.nan); ds=k.rolling(3).mean()
    st=1 if k.iloc[-2]<=ds.iloc[-2] and k.iloc[-1]>ds.iloc[-1] and k.iloc[-1]<35 else -1 if k.iloc[-2]>=ds.iloc[-2] and k.iloc[-1]<ds.iloc[-1] and k.iloc[-1]>65 else 0
    put("stochastic", st, f"Stochastic reversal crossover -> {'BUY' if st>0 else 'SELL'}")
    # 17) CCI.
    tp=(h+l+c)/3; ma=tp.rolling(20).mean(); md=tp.rolling(20).apply(lambda a: np.mean(np.abs(a-np.mean(a))),raw=True)
    cci=(tp-ma)/(0.015*md.replace(0,np.nan))
    cc=1 if cci.iloc[-2]<-100 and cci.iloc[-1]>-100 else -1 if cci.iloc[-2]>100 and cci.iloc[-1]<100 else 0
    put("cci", cc, f"CCI threshold re-entry -> {'BUY' if cc>0 else 'SELL'}")
    # 18) Session range: only if timestamp metadata is valid; use UTC hours.
    sess=0
    if "datetime" in d:
        times=pd.to_datetime(d.datetime,utc=True,errors="coerce")
        recent=d.loc[times.dt.date==times.iloc[-1].date()].copy()
        if len(recent)>=12:
            asian=recent.loc[pd.to_datetime(recent.datetime,utc=True).dt.hour.between(0,6)]
            if len(asian)>=3:
                ah=float(asian.high.max()); al=float(asian.low.min())
                sess=1 if px>ah and last.close>last.open else -1 if px<al and last.close<last.open else 0
    put("session_range", sess, f"UTC Asian-range breakout -> {'BUY' if sess>0 else 'SELL'}")

    pattern_analysis = analyze_chart_patterns(d)
    active_buy=sum(v>0 for v in votes.values()); active_sell=sum(v<0 for v in votes.values())
    return {
        "votes": votes, "reasons": reasons, "diagnostics": diagnostics,
        "buy_families": active_buy, "sell_families": active_sell,
        "catalog": STRATEGY_CATALOG, "external_data_required": EXTERNAL_DATA_REQUIRED,
        "pattern_analysis": pattern_analysis,
        "evaluated_families": len(votes),
        "indicator_snapshot": {
            "rsi_14": round(float(rsi.iloc[-1]), 2),
            "macd": round(float(macd.iloc[-1]), 5),
            "macd_signal": round(float(macds.iloc[-1]), 5),
            "ema_9": round(float(ema[9].iloc[-1]), 3),
            "ema_21": round(float(ema[21].iloc[-1]), 3),
            "ema_50": round(float(ema[50].iloc[-1]), 3),
            "ema_100": round(float(ema[100].iloc[-1]), 3),
            "ema_200": round(float(ema[200].iloc[-1]), 3),
            "adx_14": round(float(adx.iloc[-1]), 2),
            "plus_di": round(float(plus.iloc[-1]), 2),
            "minus_di": round(float(minus.iloc[-1]), 2),
            "stochastic_k": round(float(k.iloc[-1]), 2),
            "cci_20": round(float(cci.iloc[-1]), 2),
            "atr_14": round(float(av), 4),
            "market_structure": structure_label,
        },
        "levels": {
            "fib_up": fib_up, "fib_down": fib_dn,
            "fib_extensions_up": fib_ext_up, "fib_extensions_down": fib_ext_dn,
            "bullish_fvg": active_bull_fvg, "bearish_fvg": active_bear_fvg,
            "bullish_order_block": active_bull_ob, "bearish_order_block": active_bear_ob,
            "swing_high": hi, "swing_low": lo,
        },
    }
