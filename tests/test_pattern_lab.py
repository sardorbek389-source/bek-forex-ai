import numpy as np
import pandas as pd

from app.pattern_lab import analyze_chart_patterns, PATTERN_GROUPS, DATA_REQUIREMENTS


def candles(n=260):
    x = np.arange(n)
    close = 2600 + x * 0.025 + np.sin(x / 4) * 0.8
    open_ = np.r_[close[0], close[:-1]]
    return pd.DataFrame({
        "datetime": pd.date_range("2026-12-20", periods=n, freq="min", tz="UTC"),
        "open": open_, "high": np.maximum(open_, close) + 0.3,
        "low": np.minimum(open_, close) - 0.3, "close": close,
        "tick_volume": np.full(n, 100),
    })


def test_pattern_lab_returns_chart_objects_and_groups():
    result = analyze_chart_patterns(candles())
    assert result["pattern_count"] >= 0
    assert result["drawing_count"] > 0
    assert {"candlestick", "classical", "harmonic", "structure", "levels"} <= set(result["groups"])
    assert all({"key", "label", "price", "direction", "kind"} <= set(x) for x in result["objects"])


def test_data_dependent_methods_are_explicitly_marked():
    result = analyze_chart_patterns(candles())
    assert "footprint_delta_cvd" in result["data_requirements"]
    assert "trained_ml" in result["data_requirements"]


def test_requires_sufficient_closed_candles():
    import pytest
    with pytest.raises(ValueError):
        analyze_chart_patterns(candles(40))


def test_extended_laboratory_exports_indicator_and_gann_levels():
    result = analyze_chart_patterns(candles())
    keys = {item["key"] for item in result["objects"]}
    assert {"EMA_9", "EMA_200", "BB_UPPER", "BB_LOWER", "GANN_UP_1X1", "GANN_DN_1X1"} <= keys
    assert {"rsi_14", "williams_r_14", "roc_12_pct", "adx_14", "atr_14"} <= set(result["indicators"])



def test_scanner_exposes_all_requested_analysis_timeframes():
    from app.scanner import Scanner
    assert Scanner.TIMEFRAMES == ["1min", "5min", "15min", "30min", "1h", "4h", "1day"]
    assert {"1h", "4h", "1d"} <= set(Scanner.HORIZON_INTERVALS)
