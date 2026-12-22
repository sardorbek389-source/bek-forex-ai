import numpy as np
import pandas as pd

from app.strategy_analysis import analyze_previous_24h


def make_trend(direction):
    periods = 320
    dates = pd.date_range("2026-12-20", periods=periods, freq="5min", tz="UTC")
    if direction == "up":
        trend = np.linspace(2600.0, 2601.0, periods)
        phase = 1.83
        opens = -0.15
    else:
        trend = np.linspace(2600.0, 2599.0, periods)
        phase = 1.03
        opens = 0.15
    close = trend + np.sin(np.arange(periods) / 4 + phase) * 0.2
    return pd.DataFrame({
        "datetime": dates,
        "open": close + opens,
        "high": close + 0.35,
        "low": close - 0.35,
        "close": close,
    })


def test_previous_24h_analysis_detects_bullish_setup():
    result = analyze_previous_24h(make_trend("up"))
    assert result["bars"] >= 200
    assert result["direction"] == "BUY"
    assert result["support"] < result["resistance"]
    assert result["fib_618"] < result["fib_382"]
    assert result["evidence"]


def test_previous_24h_analysis_detects_bearish_setup():
    result = analyze_previous_24h(make_trend("down"))
    assert result["bars"] >= 200
    assert result["direction"] == "SELL"
    assert result["support"] < result["resistance"]
