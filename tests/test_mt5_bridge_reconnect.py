import asyncio

import httpx
import pytest

from app.market_data import HybridMarketDataClient, MarketDataError, TwelveDataClient


def _client():
    return HybridMarketDataClient(TwelveDataClient(""), "http://127.0.0.1:8765", "test-token")


def test_mt5_bridge_retries_transient_server_error(monkeypatch):
    calls = {"count": 0}
    original_client = httpx.AsyncClient

    def handler(request):
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(503, request=request)
        return httpx.Response(200, json={"ok": True}, request=request)

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        "app.market_data.httpx.AsyncClient",
        lambda **kwargs: original_client(transport=transport, **kwargs),
    )

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr("app.market_data.asyncio.sleep", no_wait)
    result = asyncio.run(_client()._bridge_get("/health"))

    assert result == {"ok": True}
    assert calls["count"] == 2


def test_mt5_bridge_fails_closed_after_three_transient_errors(monkeypatch):
    calls = {"count": 0}
    original_client = httpx.AsyncClient

    def handler(request):
        calls["count"] += 1
        return httpx.Response(503, request=request)

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        "app.market_data.httpx.AsyncClient",
        lambda **kwargs: original_client(transport=transport, **kwargs),
    )

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr("app.market_data.asyncio.sleep", no_wait)
    with pytest.raises(MarketDataError, match="3 urinishdan keyin"):
        asyncio.run(_client()._bridge_get("/api/candles"))

    assert calls["count"] == 3


def test_mt5_bridge_does_not_retry_auth_or_symbol_errors(monkeypatch):
    calls = {"count": 0}
    original_client = httpx.AsyncClient

    def handler(request):
        calls["count"] += 1
        return httpx.Response(401, request=request)

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        "app.market_data.httpx.AsyncClient",
        lambda **kwargs: original_client(transport=transport, **kwargs),
    )

    with pytest.raises(MarketDataError, match="401 Unauthorized"):
        asyncio.run(_client()._bridge_get("/health"))

    assert calls["count"] == 1
