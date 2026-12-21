import asyncio
import logging
from app.bot import run_bot
from app.config import settings
from app.market_data import TwelveDataClient
from app.scanner import Scanner
from app.storage import SignalStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

async def main():
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN yo'q. Render Environment bo'limiga qo'shing.")
    if not settings.twelvedata_api_key:
        raise RuntimeError("TWELVEDATA_API_KEY yo'q. Market-data API kalitini qo'shing.")
    store = SignalStore(settings.database_path)
    market = TwelveDataClient(settings.twelvedata_api_key)
    scanner = Scanner(market, store, settings.timeframes, settings.min_signal_confidence)
    await run_bot(settings.telegram_bot_token, scanner, store)

if __name__ == "__main__":
    asyncio.run(main())
