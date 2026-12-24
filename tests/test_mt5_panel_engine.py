import numpy as np
import pandas as pd
import pytest

from app.mt5_panel_engine import TIMEFRAMES, analyze_mt5_frames


def market_frame(timeframe: str, periods: int = 320) -> pd.DataFrame:
    now = pd.Timestamp.now(tz="UTC")
    duration = pd.Timedelta({"1m": "1min", "5m": "5min", "15m": "15min", "1h": "1h", "4h": "4h"}[timeframe])
    dates = pd.date_range(end=now - 2 * duration, periods=periods, freq=duration)
    x = np.arange(periods, dtype=float)
    close = 2600 + 0.012 * x + np.sin(x / 6) * 0.25
    open_ = np.r_[close[0] - 0.03, close[:-1]]
    return pd.DataFrame({
        "datetime": dates,
        "open": open_,
        "high": np.maximum(open_, close) + 0.16,
        "low": np.minimum(open_, close) - 0.16,
        "close": close,
        "volume": np.full(periods, 100.0),
    })


def valid_quote() -> dict:
    return {
        "bid": 2603.80,
        "ask": 2604.00,
        "timestamp_utc": pd.Timestamp.now(tz="UTC").isoformat(),
    }


def test_mt5_panel_adapter_runs_python_strategy_families_on_all_timeframes():
    frames = {tf: market_frame(tf) for tf in TIMEFRAMES}
    result = analyze_mt5_frames(frames, valid_quote(), "XAUUSD")
    assert result.direction in {"BUY", "SELL", "WAIT"}
    assert "M1:" in result.report
    assert "M5:" in result.report
    assert "M15:" in result.report
    assert "H1:" in result.report
    assert "H4:" in result.report
    assert "trend:" in result.report
    assert "fibonacci:" in result.report
    assert "order-flow/CVD" in result.report
    assert "EA hech qanday order ochmaydi" in result.report or result.direction == "WAIT"


def test_mt5_panel_adapter_rejects_missing_timeframe():
    frames = {tf: market_frame(tf) for tf in TIMEFRAMES if tf != "4h"}
    with pytest.raises(ValueError, match="4h"):
        analyze_mt5_frames(frames, valid_quote())


def test_mt5_panel_adapter_rejects_stale_market_data():
    frames = {tf: market_frame(tf) for tf in TIMEFRAMES}
    frames["1m"]["datetime"] = pd.date_range(
        end=pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=10),
        periods=len(frames["1m"]),
        freq="1min",
    )
    with pytest.raises(ValueError, match="eskirgan"):
        analyze_mt5_frames(frames, valid_quote())
