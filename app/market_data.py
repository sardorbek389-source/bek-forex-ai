import logging
import time

import httpx
import pandas as pd

log = logging.getLogger(__name__)

class MarketDataError(RuntimeError):
    pass

class TwelveDataClient:
    BASE_URL = "https://api.twelvedata.com/time_series"

    # Keep recent candles in memory so manual and scheduled scans share API calls.
    # TTLs are deliberately shorter than each candle interval.
    CACHE_TTL = {"1min": 20, "5min": 45, "15min": 90, "30min": 120, "1h": 180, "4h": 240}

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._cache: dict[tuple[str, str], tuple[float, pd.DataFrame]] = {}

    async def candles(self, symbol: str, interval: str, outputsize: int = 250) -> pd.DataFrame:
        if not self.api_key:
            raise MarketDataError("TWELVEDATA_API_KEY sozlanmagan.")
        key = (symbol, interval)
        now = time.monotonic()
        cached = self._cache.get(key)
        ttl = self.CACHE_TTL.get(interval, 30)
        if cached:
            cached_at, cached_frame = cached
            if now - cached_at < ttl and len(cached_frame) >= outputsize:
                return cached_frame.tail(outputsize).copy()

        params = {"symbol": symbol, "interval": interval, "outputsize": outputsize,
                  "apikey": self.api_key, "format": "JSON", "timezone": "UTC"}
        try:
            async with httpx.AsyncClient(timeout=25) as client:
                response = await client.get(self.BASE_URL, params=params)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 429:
                raise MarketDataError(
                    "Twelve Data API limiti tugadi (HTTP 429). Biroz kuting yoki yuqoriroq API limitidan foydalaning."
                ) from exc
            raise MarketDataError(f"Market-data serveri HTTP {status} xatosini qaytardi.") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise MarketDataError(f"Market-data serveriga ulanish xatosi: {exc}") from exc
        if payload.get("status") == "error" or "values" not in payload:
            raise MarketDataError(payload.get("message", "Bozor ma'lumoti topilmadi."))
        df = pd.DataFrame(payload["values"])
        for col in ("open", "high", "low", "close"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna(subset=["open", "high", "low", "close"])
        df = df.sort_values("datetime").reset_index(drop=True)
        self._cache[key] = (time.monotonic(), df.copy())
        # Bound memory if a long-running bot monitors many symbols.
        if len(self._cache) > 250:
            oldest = min(self._cache, key=lambda item: self._cache[item][0])
            self._cache.pop(oldest, None)
        return df.tail(outputsize).copy()


class HybridMarketDataClient:
    """Prefer the user's MT5 broker feed when configured; otherwise use Twelve Data."""

    INTERVALS = {
        "1min": "1m", "5min": "5m", "10min": "10m", "15min": "15m",
        "30min": "30m", "1h": "1h", "4h": "4h", "1day": "1d",
        "1week": "1w", "1month": "1mo",
    }

    def __init__(self, fallback: TwelveDataClient, bridge_url: str = "", bridge_token: str = ""):
        self.fallback = fallback
        self.bridge_url = bridge_url.rstrip("/")
        self.bridge_token = bridge_token

    @property
    def mt5_enabled(self) -> bool:
        return bool(self.bridge_url and self.bridge_token)

    async def _bridge_get(self, path: str, params: dict | None = None):
        headers = {"Authorization": f"Bearer {self.bridge_token}"}
        try:
            async with httpx.AsyncClient(timeout=12) as client:
                response = await client.get(self.bridge_url + path, params=params, headers=headers)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise MarketDataError(f"MT5 bridge bilan aloqa xatosi: {exc}") from exc

    async def candles(self, symbol: str, interval: str, outputsize: int = 250) -> pd.DataFrame:
        if not self.mt5_enabled:
            if interval == "10min":
                raw = await self.fallback.candles(symbol, "5min", min(outputsize * 2 + 10, 5000))
                raw["datetime"] = pd.to_datetime(raw["datetime"], utc=True, errors="coerce")
                raw = raw.dropna(subset=["datetime"]).set_index("datetime")
                frame = raw.resample("10min", origin="epoch", label="left", closed="left").agg({
                    "open": "first", "high": "max", "low": "min", "close": "last"
                }).dropna()
                if not frame.empty and frame.index[-1] + pd.Timedelta(minutes=10) > pd.Timestamp.now(tz="UTC"):
                    frame = frame.iloc[:-1]
                return frame.tail(outputsize).reset_index()
            return await self.fallback.candles(symbol, interval, outputsize)
        timeframe = self.INTERVALS.get(interval)
        if not timeframe:
            raise MarketDataError(f"MT5 timeframe qo‘llab-quvvatlanmaydi: {interval}")
        payload = await self._bridge_get("/api/candles", {
            "symbol": symbol, "timeframe": timeframe, "limit": min(max(outputsize, 50), 2000)
        })
        frame = pd.DataFrame(payload.get("candles", []))
        if frame.empty:
            raise MarketDataError("MT5 bridge yopilgan shamlarni qaytarmadi.")
        frame["datetime"] = pd.to_datetime(frame["datetime"], utc=True, errors="coerce")
        for col in ("open", "high", "low", "close"):
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
        return frame.dropna(subset=["datetime", "open", "high", "low", "close"]).sort_values("datetime").reset_index(drop=True)

    async def quote(self, symbol: str) -> dict | None:
        if not self.mt5_enabled:
            return None
        return await self._bridge_get("/api/quote", {"symbol": symbol})

    async def health(self) -> dict:
        if not self.mt5_enabled:
            return {"configured": False, "source": "Twelve Data fallback"}
        return await self._bridge_get("/health")
