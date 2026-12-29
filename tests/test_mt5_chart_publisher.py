from pathlib import Path

from desktop.mt5_chart_publisher import publish_signal


def test_publish_buy_signal_with_entry_sl_and_targets(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    message = "\n".join([
        "🥇 XAU/USD",
        "🟢 BUY — broker ASK entry: 2345.67",
        "SL: 2340.00",
        "TP1: 2351.34",
        "TP2: 2354.18",
        "TP3: 2357.02",
    ])

    target = publish_signal("XAU/USD", message)
    fields = target.read_text(encoding="ascii").strip().split("|")

    assert target == Path(tmp_path) / "MetaQuotes" / "Terminal" / "Common" / "Files" / "BEK_FOREX_AI" / "signal.csv"
    assert fields[:8] == [
        "1", "XAUUSD", "BUY", "2345.67000000",
        "2340.00000000", "2351.34000000", "2354.18000000", "2357.02000000",
    ]
    assert fields[8].isdigit()


def test_no_trade_clears_previous_levels(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    target = publish_signal("XAU/USD", "Tahlil yakunlandi — hozircha BUY/SELL yo‘q")
    fields = target.read_text(encoding="ascii").strip().split("|")

    assert fields[:8] == [
        "1", "XAUUSD", "NO_TRADE", "0.00000000",
        "0.00000000", "0.00000000", "0.00000000", "0.00000000",
    ]
