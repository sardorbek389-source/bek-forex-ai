from app.storage import SignalStore


def test_signal_requires_two_distinct_closed_candles(tmp_path):
    store = SignalStore(str(tmp_path / "signals.sqlite3"))
    assert store.confirm_candidate("XAU/USD", "BUY", "2026-12-23T10:00:00+00:00") == 1
    # A repeated scan of the same cached candle must not increase confirmation.
    assert store.confirm_candidate("XAU/USD", "BUY", "2026-12-23T10:00:00+00:00") == 1
    assert store.confirm_candidate("XAU/USD", "BUY", "2026-12-23T10:05:00+00:00") == 2


def test_opposite_direction_or_wait_resets_confirmation(tmp_path):
    store = SignalStore(str(tmp_path / "signals.sqlite3"))
    assert store.confirm_candidate("XAU/USD", "BUY", "2026-12-23T10:00:00+00:00") == 1
    assert store.confirm_candidate("XAU/USD", "SELL", "2026-12-23T10:05:00+00:00") == 1
    assert store.confirm_candidate("XAU/USD", None, "2026-12-23T10:10:00+00:00") == 0
    assert store.confirm_candidate("XAU/USD", "SELL", "2026-12-23T10:15:00+00:00") == 1
