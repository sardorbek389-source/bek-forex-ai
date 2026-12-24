"""Read-only MetaTrader 5 HTTP bridge.

Run this on Windows next to an installed, logged-in MT5 terminal.
Never expose port 8765 directly to the public internet; put it behind an
authenticated HTTPS tunnel. This service deliberately has no order endpoints.
"""
from __future__ import annotations

import hmac
import os
from datetime import datetime, timezone
from typing import Annotated

import MetaTrader5 as mt5
import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse
from app.mt5_panel_engine import analyze_mt5_frames

TOKEN = os.environ.get("MT5_BRIDGE_TOKEN", "")
HOST = os.environ.get("MT5_BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("MT5_BRIDGE_PORT", "8765"))
SYMBOL_MAP = {
    "XAU/USD": os.environ.get("MT5_XAU_SYMBOL", "XAUUSD"),
    "XAG/USD": os.environ.get("MT5_XAG_SYMBOL", "XAGUSD"),
    "EUR/USD": os.environ.get("MT5_EURUSD_SYMBOL", "EURUSD"),
    "GBP/USD": os.environ.get("MT5_GBPUSD_SYMBOL", "GBPUSD"),
    "USD/JPY": os.environ.get("MT5_USDJPY_SYMBOL", "USDJPY"),
    "AUD/USD": os.environ.get("MT5_AUDUSD_SYMBOL", "AUDUSD"),
    "USD/CAD": os.environ.get("MT5_USDCAD_SYMBOL", "USDCAD"),
    "USD/CHF": os.environ.get("MT5_USDCHF_SYMBOL", "USDCHF"),
    "NZD/USD": os.environ.get("MT5_NZDUSD_SYMBOL", "NZDUSD"),
    "GBP/JPY": os.environ.get("MT5_GBPJPY_SYMBOL", "GBPJPY"),
}
TF = {
    "1m": mt5.TIMEFRAME_M1,
    "5m": mt5.TIMEFRAME_M5,
    "15m": mt5.TIMEFRAME_M15,
    "30m": mt5.TIMEFRAME_M30,
    "1h": mt5.TIMEFRAME_H1,
    "4h": mt5.TIMEFRAME_H4,
    "1d": mt5.TIMEFRAME_D1,
    "1w": mt5.TIMEFRAME_W1,
    "1mo": mt5.TIMEFRAME_MN1,
    "1w": mt5.TIMEFRAME_W1,
    "1mo": mt5.TIMEFRAME_MN1,
}

app = FastAPI(title="BEK FOREX AI — Read-only MT5 Bridge", version="0.1.0")


def authorize(authorization: Annotated[str | None, Header()] = None):
    if not TOKEN:
        raise HTTPException(status_code=503, detail="MT5_BRIDGE_TOKEN is not configured")
    supplied = authorization or ""
    expected = f"Bearer {TOKEN}"
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized")


def ensure_terminal():
    if not mt5.terminal_info() and not mt5.initialize():
        raise HTTPException(status_code=503, detail=f"MT5 terminal unavailable: {mt5.last_error()}")


def resolve_symbol(symbol: str) -> str:
    key = symbol.strip().upper().replace(" ", "")
    normalized = key if "/" in key else (key[:3] + "/" + key[3:] if len(key) == 6 else key)
    actual = SYMBOL_MAP.get(normalized, symbol.strip())
    info = mt5.symbol_info(actual)
    if info is None:
        raise HTTPException(status_code=404, detail=f"Broker symbol not found: {actual}. Set the correct MT5 symbol mapping.")
    if not info.visible and not mt5.symbol_select(actual, True):
        raise HTTPException(status_code=503, detail=f"Could not enable broker symbol: {actual}")
    return actual


def rates_frame(symbol: str, timeframe: int, count: int) -> pd.DataFrame:
    # start_pos=1 intentionally excludes the currently forming candle.
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 1, count)
    if rates is None or len(rates) == 0:
        raise HTTPException(status_code=503, detail=f"No closed candles from MT5: {mt5.last_error()}")
    frame = pd.DataFrame(rates)
    frame["time"] = pd.to_datetime(frame["time"], unit="s", utc=True)
    frame = frame.rename(columns={"time": "datetime", "tick_volume": "volume"})
    return frame.sort_values("datetime").reset_index(drop=True)


@app.on_event("startup")
def startup():
    if not TOKEN:
        raise RuntimeError("Set MT5_BRIDGE_TOKEN before starting the bridge.")
    if not mt5.initialize():
        raise RuntimeError(f"Could not connect to MT5 terminal: {mt5.last_error()}")


@app.on_event("shutdown")
def shutdown():
    mt5.shutdown()


@app.get("/health", dependencies=[Depends(authorize)])
def health():
    ensure_terminal()
    terminal = mt5.terminal_info()
    account = mt5.account_info()
    return {
        "ok": terminal is not None,
        "terminal_connected": bool(terminal and terminal.connected),
        "trade_allowed": bool(terminal and terminal.trade_allowed),
        "account_server": getattr(account, "server", None),
        "account_currency": getattr(account, "currency", None),
        "read_only_bridge": True,
        "server_time_utc": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/symbols", dependencies=[Depends(authorize)])
def symbols():
    ensure_terminal()
    result = []
    for requested, actual in SYMBOL_MAP.items():
        info = mt5.symbol_info(actual)
        if info is not None:
            result.append({
                "symbol": requested,
                "broker_symbol": actual,
                "digits": info.digits,
                "point": info.point,
                "trade_mode": info.trade_mode,
            })
    return {"symbols": result}


@app.get("/api/quote", dependencies=[Depends(authorize)])
def quote(symbol: str = Query("XAU/USD")):
    ensure_terminal()
    actual = resolve_symbol(symbol)
    tick = mt5.symbol_info_tick(actual)
    info = mt5.symbol_info(actual)
    if tick is None or info is None or tick.bid <= 0 or tick.ask <= 0:
        raise HTTPException(status_code=503, detail="Broker bid/ask quote unavailable")
    return {
        "symbol": symbol,
        "broker_symbol": actual,
        "bid": tick.bid,
        "ask": tick.ask,
        "spread": tick.ask - tick.bid,
        "spread_points": (tick.ask - tick.bid) / info.point if info.point else None,
        "digits": info.digits,
        "timestamp_utc": datetime.fromtimestamp(tick.time, timezone.utc).isoformat(),
    }


@app.get("/api/candles", dependencies=[Depends(authorize)])
def candles(
    symbol: str = Query("XAU/USD"),
    timeframe: str = Query("5m"),
    limit: int = Query(500, ge=50, le=2000),
):
    ensure_terminal()
    actual = resolve_symbol(symbol)
    if timeframe == "10m":
        frame = rates_frame(actual, mt5.TIMEFRAME_M5, min(limit * 2 + 10, 5000))
        frame = frame.set_index("datetime")
        frame = frame.resample("10min", origin="epoch", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna()
        now = pd.Timestamp.now(tz="UTC")
        if not frame.empty and frame.index[-1] + pd.Timedelta(minutes=10) > now:
            frame = frame.iloc[:-1]
        frame = frame.tail(limit).reset_index()
    else:
        if timeframe not in TF:
            raise HTTPException(status_code=400, detail="Supported: 1m, 5m, 10m, 15m, 30m, 1h, 4h, 1d, 1w, 1mo")
        frame = rates_frame(actual, TF[timeframe], limit)
    if len(frame) < 50:
        raise HTTPException(status_code=503, detail="Not enough closed candle history")
    frame["datetime"] = frame["datetime"].map(lambda x: x.isoformat())
    return JSONResponse({
        "symbol": symbol,
        "broker_symbol": actual,
        "timeframe": timeframe,
        "source": "MetaTrader 5",
        "candles": frame[["datetime", "open", "high", "low", "close", "volume"]].to_dict("records"),
    })




@app.get("/api/panel-analysis", dependencies=[Depends(authorize)])
def panel_analysis(symbol: str = Query("XAUUSD")):
    """Run the repository's Python strategy families on live, closed MT5 candles."""
    ensure_terminal()
    actual = resolve_symbol(symbol)
    tf_map = {
        "1m": mt5.TIMEFRAME_M1,
        "5m": mt5.TIMEFRAME_M5,
        "15m": mt5.TIMEFRAME_M15,
        "1h": mt5.TIMEFRAME_H1,
        "4h": mt5.TIMEFRAME_H4,
    }
    frames = {name: rates_frame(actual, tf, 500) for name, tf in tf_map.items()}
    tick = mt5.symbol_info_tick(actual)
    info = mt5.symbol_info(actual)
    if tick is None or info is None or tick.bid <= 0 or tick.ask <= tick.bid:
        raise HTTPException(status_code=503, detail="MT5 broker Bid/Ask quote unavailable")
    quote_data = {
        "bid": float(tick.bid),
        "ask": float(tick.ask),
        "digits": int(info.digits),
        "timestamp_utc": datetime.fromtimestamp(tick.time, timezone.utc).isoformat(),
    }
    try:
        result = analyze_mt5_frames(frames, quote_data, actual)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    values = [result.direction]
    for value in (result.entry, result.stop_loss, result.tp1, result.tp2, result.tp3):
        values.append("0" if value is None else f"{value:.{info.digits}f}")
    header = "RESULT|" + "|".join(values)
    return PlainTextResponse(header + "\n" + result.report)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


@app.get("/api/panel-analysis", dependencies=[Depends(authorize)])
def panel_analysis(symbol: str = Query("XAUUSD")):
    """Run the repository's Python strategy families on live, closed MT5 candles."""
    ensure_terminal()
    actual = resolve_symbol(symbol)
    tf_map = {
        "1m": mt5.TIMEFRAME_M1,
        "5m": mt5.TIMEFRAME_M5,
        "15m": mt5.TIMEFRAME_M15,
        "1h": mt5.TIMEFRAME_H1,
        "4h": mt5.TIMEFRAME_H4,
    }
    frames = {name: rates_frame(actual, tf, 500) for name, tf in tf_map.items()}
    tick = mt5.symbol_info_tick(actual)
    info = mt5.symbol_info(actual)
    if tick is None or info is None or tick.bid <= 0 or tick.ask <= tick.bid:
        raise HTTPException(status_code=503, detail="MT5 broker Bid/Ask quote unavailable")
    quote_data = {
        "bid": float(tick.bid),
        "ask": float(tick.ask),
        "digits": int(info.digits),
        "timestamp_utc": datetime.fromtimestamp(tick.time, timezone.utc).isoformat(),
    }
    try:
        result = analyze_mt5_frames(frames, quote_data, actual)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    values = [result.direction]
    for value in (result.entry, result.stop_loss, result.tp1, result.tp2, result.tp3):
        values.append("0" if value is None else f"{value:.{info.digits}f}")
    header = "RESULT|" + "|".join(values)
    return PlainTextResponse(header + "\n" + result.report)
