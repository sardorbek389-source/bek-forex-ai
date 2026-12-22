import numpy as np
import pandas as pd

from app.strategy_analysis import analyze_previous_24h


def test_previous_24h_analysis_returns_strategy_evidence():
    periods = 320
    dates = pd.date_range("2026-12-20", periods=periods, freq="5min", tz="UTC")
    trend = np.linspace(2600.0, 2620.0, periods)
    noise = np.sin(np.arange(periods) / 4) * 0.7
    close = trend + noise
    frame = pd.DataFrame({
        "datetime": dates,
        "open": close - 0.15,
        "high": close + 0.35,
        "low": close - 0.35,
        "close": close,
    })

    result = analyze_previous_24h(frame)

    assert result["bars"] >= 100
    assert result["direction"] == "BUY"
    assert result["support"] < result["resistance"]
    assert result["fib_618"] < result["fib_382"]
    assert result["evidence"]

def test_previous_24h_analysis_detects_bearish_structure():
    periods = 320
    dates = pd.date_range("2026-12-20", periods=periods, freq="5min", tz="UTC")
    trend = np.linspace(2620.0, 2600.0, periods)
    noise = np.sin(np.arange(periods) / 4) * 0.7
    close = trend + noise
    frame = pd.DataFrame({
        "datetime": dates,
        "open": close + 0.15,
        "high": close + 0.35,
        "low": close - 0.35,
        "close": close,
    })
    result = analyze_previous_24h(frame)
    assert result["direction"] == "SELL"
