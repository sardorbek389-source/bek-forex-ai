from datetime import datetime, timezone

import pytest

from app.market_data import MarketDataError, TwelveDataClient


def test_twelve_data_bid_ask_quote_is_preserved():
    quote = TwelveDataClient._normalise_quote({
        "bid": "2650.10",
        "ask": "2650.30",
        "timestamp": 1798051200,
    })
    assert quote["bid"] == 2650.10
    assert quote["ask"] == 2650.30
    assert quote["spread"] == pytest.approx(0.20)
    assert quote["indicative"] is False


def test_twelve_data_price_only_payload_becomes_indicative_quote():
    fetched = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    quote = TwelveDataClient._normalise_quote({"price": "2650.25"}, fetched_at=fetched)
    assert quote["bid"] == quote["ask"] == 2650.25
    assert quote["spread"] == 0
    assert quote["indicative"] is True
    assert quote["source"] == "Twelve Data indicative last price"
    assert quote["timestamp_utc"] == fetched.isoformat()


def test_twelve_data_rejects_payload_without_any_price():
    with pytest.raises(MarketDataError, match="price/close"):
        TwelveDataClient._normalise_quote({"symbol": "XAU/USD"})
