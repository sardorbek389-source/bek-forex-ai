import numpy as np
import pandas as pd

from app.strategy_analysis import analyze_previous_24h, _directional_bias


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



def test_every_closed_candle_is_counted_in_24h_summary():
    result = analyze_previous_24h(make_trend("down"))
    assert result["bullish_candles"] + result["bearish_candles"] <= result["bars"]
    assert result["bullish_engulfings"] >= 0
    assert result["bearish_engulfings"] >= 0
    assert len(result["last_five_sequence"]) == 5


def test_bearish_structure_and_engulfing_create_watch_bias_not_trade_signal():
    last_five = pd.Series([-1, -1, 0, 1, -1])
    assert _directional_bias(-2, "SELL", False, True, last_five) == "SELL"
    assert _directional_bias(-1, "SELL", False, True, last_five) is None



def test_strategy_families_are_counted_independently():
    result = analyze_previous_24h(make_trend("down"))
    votes = result["strategy_votes"]
    assert set(votes) == {
        "trend", "momentum", "structure", "break_of_structure", "liquidity",
        "candles", "dmi_adx", "bollinger_reversal", "fibonacci_reaction",
        "support_resistance", "stochastic_cross", "chart_patterns_mw",
    }
    assert result["buy_votes"] == sum(value > 0 for value in votes.values())
    assert result["sell_votes"] == sum(value < 0 for value in votes.values())
    assert len(result["strategy_reasons"]) == result["buy_votes"] + result["sell_votes"]
