import httpx
import pandas as pd

class MarketDataError(RuntimeError):
    pass

class TwelveDataClient:
    BASE_URL = "https://api.twelvedata.com/time_series"

    def __init__(self, api_key: str):
        self.api_key = api_key

    async def candles(self, symbol: str, interval: str, outputsize: int = 250) -> pd.DataFrame:
        if not self.api_key:
            raise MarketDataError("TWELVEDATA_API_KEY sozlanmagan.")
        params = {"symbol": symbol, "interval": interval, "outputsize": outputsize,
                  "apikey": self.api_key, "format": "JSON", "timezone": "UTC"}
        try:
            async with httpx.AsyncClient(timeout=25) as client:
                response = await client.get(self.BASE_URL, params=params)
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise MarketDataError(f"Market-data serveriga ulanish xatosi: {exc}") from exc
        if payload.get("status") == "error" or "values" not in payload:
            raise MarketDataError(payload.get("message", "Bozor ma'lumoti topilmadi."))
        df = pd.DataFrame(payload["values"])
        for col in ("open", "high", "low", "close"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna(subset=["open", "high", "low", "close"])
        return df.sort_values("datetime").reset_index(drop=True)
