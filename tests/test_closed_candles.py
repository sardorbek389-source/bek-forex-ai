import pandas as pd

from app.scanner import Scanner


def test_closed_candles_discards_current_forming_bar():
    now = pd.Timestamp.now(tz="UTC").floor("min")
    frame = pd.DataFrame({
        "datetime": [now - pd.Timedelta(minutes=5), now - pd.Timedelta(minutes=1)],
        "open": [1.0, 1.1], "high": [1.2, 1.3],
        "low": [0.9, 1.0], "close": [1.1, 1.2],
    })
    result = Scanner._closed_candles(frame, "5min")
    assert len(result) == 1
    assert result.iloc[0]["close"] == 1.1


def test_closed_candles_keeps_last_completed_bar():
    now = pd.Timestamp.now(tz="UTC").floor("min")
    frame = pd.DataFrame({
        "datetime": [now - pd.Timedelta(minutes=10), now - pd.Timedelta(minutes=5)],
        "open": [1.0, 1.1], "high": [1.2, 1.3],
        "low": [0.9, 1.0], "close": [1.1, 1.2],
    })
    result = Scanner._closed_candles(frame, "5min")
    assert len(result) == 2



def test_one_minute_entry_timeframe_is_enabled():
    assert Scanner.HORIZON_INTERVALS["1m"] == "1min"


def test_closed_candles_discards_current_forming_one_minute_bar():
    now = pd.Timestamp.now(tz="UTC").floor("min")
    frame = pd.DataFrame({
        "datetime": [now - pd.Timedelta(minutes=1), now],
        "open": [1.0, 1.1], "high": [1.2, 1.3],
        "low": [0.9, 1.0], "close": [1.1, 1.2],
    })
    result = Scanner._closed_candles(frame, "1min")
    assert len(result) == 1
    assert result.iloc[0]["close"] == 1.1
