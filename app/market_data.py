import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

import httpx
import pandas as pd

log = logging.getLogger(__name__)

class MarketDataError(RuntimeError):
    pass

class TwelveDataClient:
    BASE_URL = "https://api.twelvedata.com/time_series"

    # Cache closed candles for most of their interval. Higher-timeframe candles
    # do not change every scan, so refetching them wastes API credits.
    CACHE_TTL = {"1min": 55, "5min": 240, "15min": 720, "30min": 1440, "1h": 3000, "4h": 12000}

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._cache: dict[tuple[str, str], tuple[float, pd.DataFrame]] = {}
        self._quote_cache: dict[str, tuple[float, dict]] = {}
        self._rate_limited_until = 0.0
        self._rate_limit_kind = ""
        self._rate_limit_detail = ""

    def _ensure_not_limited(self) -> None:
        remaining = self._rate_limited_until - time.monotonic()
        if remaining > 0:
            seconds = max(1, int(remaining))
            if self._rate_limit_kind == "quota":
                raise MarketDataError(
                    f"Twelve Data API kredit kvotasi tugagan yoki yetarli emas. "
                    f"Avtomatik so‘rovlar vaqtincha to‘xtatilgan ({seconds} soniya qoldi). "
                    f"Provider javobi: {self._rate_limit_detail or 'quota exhausted'}"
                )
            raise MarketDataError(
                f"Twelve Data qisqa muddatli rate-limit qo‘ydi. "
                f"Avtomatik so‘rovlar {seconds} soniyaga to‘xtatildi."
            )

    def _set_rate_limit(self, kind: str, detail: str = "", retry_after: str | None = None) -> None:
        # Credit exhaustion is distinct from a burst/throughput 429. Do not
        # hammer the provider; re-check quota at a slow cadence.
        if kind == "quota":
            # Daily-credit exhaustion is not a one-hour burst limit. Pause until
            # the next UTC day boundary (plus a small reset buffer) so the bot
            # does not waste another request while the provider quota is still empty.
            now_utc = datetime.now(timezone.utc)
            next_day = (now_utc + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            cooldown = max(3600, int((next_day - now_utc).total_seconds()) + 90)
        else:
            try:
                cooldown = max(30, min(900, int(float(retry_after)))) if retry_after else 60
            except (TypeError, ValueError):
                cooldown = 60
        self._rate_limit_kind = kind
        self._rate_limit_detail = detail[:240]
        self._rate_limited_until = time.monotonic() + cooldown
        log.warning("Twelve Data %s limit; requests paused for %s seconds: %s",
                    kind, cooldown, self._rate_limit_detail)

    @staticmethod
    def _quota_exhausted(message: str, code: str = "") -> bool:
        text = f"{code} {message}".lower()
        return any(term in text for term in (
            "run out of api", "api credit", "credits for the day",
            "credits for today", "daily api limit", "monthly api limit",
            "quota exhausted", "quota exceeded", "credits exhausted",
            "not enough credits", "credit limit", "daily limit reached",
            "monthly limit reached", "trial limit", "plan limit",
        ))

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
        cached = self._quote_cache.get(symbol)
        now = time.monotonic()
        if cached and now - cached[0] < 20:
            return dict(cached[1])
        self._ensure_not_limited()
        params = {"symbol": symbol, "apikey": self.api_key, "format": "JSON"}
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get("https://api.twelvedata.com/quote", params=params)
                if response.status_code == 429:
                    detail = response.text
                    quota = self._quota_exhausted(detail)
                    self._set_rate_limit("quota" if quota else "burst", detail,
                                         response.headers.get("Retry-After"))
                    self._ensure_not_limited()
                response.raise_for_status()
                payload = response.json()
                if payload.get("status") == "error":
                    detail = str(payload.get("message") or "Twelve Data quote topilmadi.")
                    code = str(payload.get("code", ""))
                    if self._quota_exhausted(detail, code):
                        self._set_rate_limit("quota", detail)
                    raise MarketDataError(detail)

                # Prefer genuine bid/ask when the provider supplies them.
                try:
                    result = self._normalise_quote(payload)
                    self._quote_cache[symbol] = (time.monotonic(), result)
                    return dict(result)
                except MarketDataError:
                    pass

                try:
                    price_response = await client.get(
                        "https://api.twelvedata.com/price", params=params
                    )
                    if price_response.status_code == 429:
                        detail = price_response.text
                        quota = self._quota_exhausted(detail)
                        self._set_rate_limit("quota" if quota else "burst", detail,
                                             price_response.headers.get("Retry-After"))
                        self._ensure_not_limited()
                    price_response.raise_for_status()
                    price_payload = price_response.json()
                    if price_payload.get("status") == "error":
                        detail = str(price_payload.get("message") or "Twelve Data live price topilmadi.")
                        code = str(price_payload.get("code", ""))
                        if self._quota_exhausted(detail, code):
                            self._set_rate_limit("quota", detail)
                        raise MarketDataError(detail)
                    result = self._normalise_quote(price_payload)
                    self._quote_cache[symbol] = (time.monotonic(), result)
                    return dict(result)
                except MarketDataError as exc:
                    if self._rate_limited_until > time.monotonic():
                        raise
                    # Some symbols/plans expose the last close in /quote even
                    # when /price is unavailable. Use it only as an indicative
                    # reference and never label it a broker execution quote.
                    result = self._normalise_quote(payload)
                    self._quote_cache[symbol] = (time.monotonic(), result)
                    return dict(result)
                except httpx.HTTPError:
                    # Some symbols/plans expose the last close in /quote even
                    # when /price is unavailable. Use it only as an indicative
                    # reference and never label it a broker execution quote.
                    result = self._normalise_quote(payload)
                    self._quote_cache[symbol] = (time.monotonic(), result)
                    return dict(result)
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

        self._ensure_not_limited()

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
                detail = exc.response.text
                quota = self._quota_exhausted(detail)
                self._set_rate_limit("quota" if quota else "burst", detail,
                                     exc.response.headers.get("Retry-After"))
                self._ensure_not_limited()
            raise MarketDataError(f"Market-data serveri HTTP {status} xatosini qaytardi.") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise MarketDataError(f"Market-data serveriga ulanish xatosi: {exc}") from exc
        # Twelve Data may return quota errors in a JSON body with HTTP 200.
        api_code = str(payload.get("code", ""))
        api_message = str(payload.get("message", ""))
        if self._quota_exhausted(api_message, api_code):
            self._set_rate_limit("quota", api_message or api_code)
            self._ensure_not_limited()
        if api_code == "429":
            self._set_rate_limit("burst", api_message or api_code)
            self._ensure_not_limited()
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
        """Read MT5 data with bounded reconnect retries; never fall back to paid feeds."""
        headers = {"Authorization": f"Bearer {self.bridge_token}"}
        last_error: Exception | None = None
        async with httpx.AsyncClient(timeout=8) as client:
            for attempt in range(3):
                try:
                    response = await client.get(
                        self.bridge_url + path, params=params, headers=headers
                    )
                    # Authentication/configuration and missing-symbol errors are
                    # permanent for this request; retrying cannot make them safe.
                    if response.status_code in (400, 401, 403, 404):
                        response.raise_for_status()
                    response.raise_for_status()
                    payload = response.json()
                    if not isinstance(payload, dict):
                        raise ValueError("MT5 bridge returned a non-object response")
                    return payload
                except (httpx.HTTPError, ValueError) as exc:
                    last_error = exc
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500:
                        break
                    if attempt < 2:
                        await asyncio.sleep(0.5 * (2 ** attempt))
        raise MarketDataError(
            f"MT5 bridge bilan aloqa uzildi; 3 urinishdan keyin ham tiklanmadi: {last_error}. "
            "Xavfsizlik uchun boshqa data-providerga avtomatik o'tilmadi."
        ) from last_error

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
