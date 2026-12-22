"""Telegram Mini App API with server-side initData validation."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time

import pandas as pd
from pathlib import Path
from urllib.parse import parse_qsl

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.market_data import MarketDataError

WEB_DIR = Path(__file__).resolve().parent.parent / "miniapp"


def validate_telegram_init_data(init_data: str, bot_token: str, max_age: int = 86400) -> dict:
    if not init_data or not bot_token:
        raise HTTPException(status_code=401, detail="Telegram sessiyasi topilmadi.")
    values = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = values.pop("hash", "")
    if not received_hash:
        raise HTTPException(status_code=401, detail="Telegram initData hash mavjud emas.")
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(received_hash, expected_hash):
        raise HTTPException(status_code=401, detail="Telegram sessiyasi tekshiruvdan o‘tmadi.")
    auth_date = int(values.get("auth_date", "0"))
    if auth_date <= 0 or auth_date > int(time.time()) + 30 or int(time.time()) - auth_date > max_age:
        raise HTTPException(status_code=401, detail="Telegram sessiyasi eskirgan. Mini App'ni qayta oching.")
    try:
        user = json.loads(values.get("user", "{}"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=401, detail="Telegram foydalanuvchi ma'lumoti noto‘g‘ri.") from exc
    if not user.get("id"):
        raise HTTPException(status_code=401, detail="Telegram foydalanuvchisi aniqlanmadi.")
    return user


def create_web_app(market, bot_token: str) -> FastAPI:
    app = FastAPI(title="BEK FOREX AI Mini App", docs_url=None, redoc_url=None)

    @app.get("/healthz")
    async def healthz():
        return {"ok": True, "service": "bek-forex-miniapp"}

    @app.get("/miniapp")
    async def miniapp():
        return FileResponse(WEB_DIR / "index.html", media_type="text/html")

    @app.get("/api/miniapp/candles")
    async def miniapp_candles(
        symbol: str = Query("XAU/USD"),
        timeframe: str = Query("5m"),
        x_telegram_init_data: str | None = Header(default=None),
    ):
        validate_telegram_init_data(x_telegram_init_data or "", bot_token)
        allowed_symbols = {"XAU/USD", "XAG/USD", "EUR/USD", "GBP/USD", "USD/JPY",
                           "AUD/USD", "USD/CAD", "USD/CHF", "NZD/USD", "GBP/JPY"}
        if symbol not in allowed_symbols:
            raise HTTPException(status_code=400, detail="Noma'lum bozor.")
        interval_map = {"1m": "1min", "5m": "5min", "10m": "10min", "15m": "15min",
                        "30m": "30min", "1h": "1h", "4h": "4h", "1d": "1day",
                        "1w": "1week", "1mo": "1month"}
        if timeframe not in interval_map:
            raise HTTPException(status_code=400, detail="Noma'lum timeframe.")
        try:
            frame = await market.candles(symbol, interval_map[timeframe], 500)
        except MarketDataError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        frame = frame.tail(500).copy()
        frame["time"] = frame["datetime"].astype(str)
        candles = []
        for row in frame.to_dict("records"):
            candles.append({
                "time": int(pd.to_datetime(row["time"], utc=True).timestamp()),
                "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
            })
        source = "MetaTrader 5" if getattr(market, "mt5_enabled", False) else "Twelve Data"
        return {"symbol": symbol, "timeframe": timeframe, "source": source, "candles": candles}

    @app.get("/api/miniapp/health")
    async def miniapp_health(x_telegram_init_data: str | None = Header(default=None)):
        validate_telegram_init_data(x_telegram_init_data or "", bot_token)
        try:
            return await market.health()
        except MarketDataError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")
    return app
