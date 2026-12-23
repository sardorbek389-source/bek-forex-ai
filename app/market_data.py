import logging
import time

import httpx
import pandas as pd

log = logging.getLogger(__name__)

class MarketDataError(RuntimeError):
    pass

class TwelveDataClient:
    BASE_URL = "https://api.twelvedata.com/time_series"

    # Cache closed candles for most of their interval. Higher-timeframe candles
    # do not change every scan, so refetching them wastes API credits.
    CACHE_TTL = {"1min": 45, "5min": 240, "15min": 720, "30min": 1440, "1h": 3000, "4h": 12000}

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._cache: dict[tuple[str, str], tuple[float, pd.DataFrame]] = {}
        self._rate_limited_until = 0.0

    @staticmethod
    def _normalise_quote(payload: dict, fetched_at=None) -> dict:
        """Normalise a broker quote or an indicative last-traded price."""
        from datetime import datetime, timezone
        try:
            bid, ask = float(payload["bid"]), float(payload["ask"])
            stamp = payload.get("last_quote_at") or payload.get("timestamp")
            if stamp is None:
                raise ValueError("quote timestamp missing")
            stamp = int(stamp)
            if bid <= 0 or ask <= 0 or ask < bid:
                raise ValueError("invalid bid/ask")
            return {
                "bid": bid, "ask": ask, "spread": ask - bid,
                "timestamp_utc": datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
                "source": "Twelve Data quote", "indicative": False,
            }
        except (KeyError, TypeError, ValueError, OverflowError):
            pass

        # Twelve Data's quote endpoint often omits bid/ask for spot metals.
        # Use its live /price endpoint so technical analysis can still complete.
        # This is a last-traded/reference price, NOT an executable broker quote.
        try:
            price = float(payload.get("price") or payload.get("close"))
        except (TypeError, ValueError):
            price = 0.0
        if price <= 0:
            raise MarketDataError(
                "Twelve Data bid/ask bermadi va quote javobida yaroqli price/close ham yo‘q."
            )
        stamp_dt = fetched_at or datetime.now(timezone.utc)
        return {
            "bid": price, "ask": price, "spread": 0.0,
            "timestamp_utc": stamp_dt.astimezone(timezone.utc).isoformat(),
            "source": "Twelve Data indicative last price",
            "indicative": True,
        }

    async def quote(self, symbol: str) -> dict:
        if not self.api_key:
            raise MarketDataError("TWELVEDATA_API_KEY sozlanmagan.")
        params = {"symbol": symbol, "apikey": self.api_key, "format": "JSON"}
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get("https://api.twelvedata.com/quote", params=params)
                response.raise_for_status()
                payload = response.json()
                if payload.get("status") == "error":
                    raise MarketDataError(str(payload.get("message") or "Twelve Data quote topilmadi."))

                # Prefer genuine bid/ask when the provider supplies them.
                try:
                    return self._normalise_quote(payload)
                except MarketDataError:
                    pass

                try:
                    price_response = await client.get(
                        "https://api.twelvedata.com/price", params=params
                    )
                    price_response.raise_for_status()
                    price_payload = price_response.json()
                    if price_payload.get("status") == "error":
                        raise MarketDataError(str(price_payload.get("message") or "Twelve Data live price topilmadi."))
                    return self._normalise_quote(price_payload)
                except (httpx.HTTPError, MarketDataError):
                    # Some symbols/plans expose the last close in /quote even
                    # when /price is unavailable. Use it only as an indicative
                    # reference and never label it a broker execution quote.
                    return self._normalise_quote(payload)
        except MarketDataError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise MarketDataError(f"Twelve Data quote/price xatosi: {exc}") from exc

    async def candles(self, symbol: str, interval: str, outputsize: int = 250) -> pd.DataFrame:
        if not self.api_key:
            raise MarketDataError("TWELVEDATA_API_KEY sozlanmagan.")
        key = (symbol, interval)
        now = time.monotonic()
        cached = self._cache.get(key)
        ttl = self.CACHE_TTL.get(interval, 30)
        if cached:
            cached_at, cached_frame = cached
            # Some feeds legitimately return fewer rows than requested (history
            # depth, weekends, or symbol availability). Requiring the full requested
            # outputsize here caused the bot to bypass its cache on every scan and
            # burn API credits until the provider rate-limited it.
            if now - cached_at < ttl and not cached_frame.empty:
                # Return the available rows; the scanner validates the minimum
                # candle count and reports a precise data-depth error if needed.
                return cached_frame.tail(outputsize).copy()

        if now < self._rate_limited_until:
            remaining = max(1, int(self._rate_limited_until - now))
            raise MarketDataError(
                f"Twelve Data vaqtinchalik rate-limit holatida. {remaining} soniyadan keyin qayta urinib ko‘ring."
            )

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
                self._rate_limited_until = time.monotonic() + 900
                raise MarketDataError(
                    "Twelve Data API limiti (HTTP 429). Yangi so‘rovlar 15 daqiqaga to‘xtatildi; API kvotasi yoki tarifini tekshiring."
                ) from exc
            raise MarketDataError(f"Market-data serveri HTTP {status} xatosini qaytardi.") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise MarketDataError(f"Market-data serveriga ulanish xatosi: {exc}") from exc
        # Twelve Data may return quota errors in a JSON body with HTTP 200.
        api_code = str(payload.get("code", ""))
        api_message = str(payload.get("message", ""))
        if api_code == "429" or "run out of api" in api_message.lower() or "api credits" in api_message.lower():
            self._rate_limited_until = time.monotonic() + 900
            raise MarketDataError(
                "Twelve Data API kredit/so‘rov limiti tugadi. 15 daqiqa so‘rovlar to‘xtatildi; kvota va tarifni tekshiring."
            )
        if payload.get("status") == "error" or "values" not in payload:
            raise MarketDataError(api_message or "Bozor ma'lumoti topilmadi.")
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

    async def quote(self, symbol: str) -> dict:
        if self.mt5_enabled:
            quote = await self._bridge_get("/api/quote", {"symbol": symbol})
            quote["source"] = "MT5 broker"
            return quote
        return await self.fallback.quote(symbol)

    async def health(self) -> dict:
        if not self.mt5_enabled:
            return {"configured": False, "source": "Twelve Data fallback"}
        return await self._bridge_get("/health")
