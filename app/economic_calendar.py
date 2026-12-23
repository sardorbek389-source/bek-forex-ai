from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import httpx


class CalendarDataError(RuntimeError):
    pass


class FMPEconomicCalendar:
    """USD macro calendar gate. Fail closed when configured as mandatory."""

    URL = "https://financialmodelingprep.com/stable/economic-calendar"

    def __init__(self, api_key: str, cache_seconds: int = 300):
        self.api_key = api_key
        self.cache_seconds = cache_seconds
        self._cached_at: float | None = None
        self._events: list[dict] = []

    async def events(self, now: datetime | None = None) -> list[dict]:
        if not self.api_key:
            raise CalendarDataError("FMP_API_KEY sozlanmagan; iqtisodiy kalendar tekshiruvi yo‘q.")
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None:
            raise ValueError("Calendar time must be timezone-aware.")
        if self._cached_at is not None and time.monotonic() - self._cached_at < self.cache_seconds:
            return list(self._events)

        start = now.astimezone(timezone.utc).date()
        end = (start + timedelta(days=2))
        params = {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "apikey": self.api_key,
        }
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.get(self.URL, params=params)
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise CalendarDataError(f"FMP iqtisodiy kalendar API xatosi: {exc}") from exc
        if not isinstance(payload, list):
            raise CalendarDataError("FMP iqtisodiy kalendar noto‘g‘ri format qaytardi.")

        normalized = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            currency = str(item.get("currency") or "").upper()
            country = str(item.get("country") or "").upper()
            impact = str(item.get("impact") or "").strip().lower()
            if currency != "USD" and country != "US":
                continue
            try:
                stamp = datetime.fromisoformat(str(item["date"]).replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=timezone.utc)
                stamp = stamp.astimezone(timezone.utc)
            except (KeyError, TypeError, ValueError):
                continue
            normalized.append({
                "time_utc": stamp,
                "event": str(item.get("event") or "USD economic release"),
                "impact": impact or "unknown",
                "currency": currency or "USD",
                "actual": item.get("actual"),
                "estimate": item.get("estimate"),
                "previous": item.get("previous"),
            })
        self._events = normalized
        self._cached_at = time.monotonic()
        return list(normalized)

    async def blackout(self, now: datetime | None = None,
                       before_minutes: int = 30, after_minutes: int = 20) -> dict:
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None:
            raise ValueError("Calendar time must be timezone-aware.")
        events = await self.events(now)
        active = []
        for event in events:
            if event["impact"] != "high":
                continue
            delta = (event["time_utc"] - now.astimezone(timezone.utc)).total_seconds() / 60
            if -after_minutes <= delta <= before_minutes:
                active.append({**event, "minutes_until": round(delta)})
        return {"blocked": bool(active), "events": active, "checked_at": now.astimezone(timezone.utc)}
