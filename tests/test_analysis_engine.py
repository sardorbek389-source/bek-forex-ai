import pandas as pd
from app.analysis_engine import analyze_timeframe, combine_timeframes

def candles(direction="up", n=260):
    base = 2000.0
    rows = []
    for i in range(n):
        close = base + (i * 0.8 if direction == "up" else -i * 0.8)
        rows.append({"open": close-0.2, "high": close+0.5, "low": close-0.5, "close": close})
    return pd.DataFrame(rows)

def test_engine_returns_valid_direction():
    result = analyze_timeframe(candles())
    assert result["direction"] in {"BUY", "SELL", "NEUTRAL"}
    assert result["atr"] >= 0
    assert 0 <= result["rsi"] <= 100

def test_consensus_requires_two_timeframes():
    results = {
        "15min": {"direction": "BUY"},
        "1h": {"direction": "BUY"},
        "4h": {"direction": "NEUTRAL"},
    }
    combined = combine_timeframes(results, 70)
    assert combined["direction"] == "BUY"
    assert combined["confidence"] == 67 or combined["direction"] == "NO TRADE"
