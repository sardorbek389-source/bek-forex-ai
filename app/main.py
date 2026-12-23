import asyncio
import logging
import os

import uvicorn

from app.bot import run_bot
from app.ai_reviewer import OpenAITradeReviewer
from app.config import settings
from app.economic_calendar import FMPEconomicCalendar
from app.market_data import HybridMarketDataClient, TwelveDataClient
from app.scanner import Scanner
from app.storage import SignalStore
from app.web import create_web_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


async def main():
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN yo'q. Deployment Environment bo‘limiga qo‘shing.")
    if not settings.twelvedata_api_key and not (settings.mt5_bridge_url and settings.mt5_bridge_token):
        raise RuntimeError("TWELVEDATA_API_KEY yoki MT5_BRIDGE_URL + MT5_BRIDGE_TOKEN sozlanishi kerak.")

    store = SignalStore(settings.database_path)
    fallback = TwelveDataClient(settings.twelvedata_api_key)
    market = HybridMarketDataClient(fallback, settings.mt5_bridge_url, settings.mt5_bridge_token)
    reviewer = OpenAITradeReviewer(settings.openai_api_key, settings.openai_model, settings.openai_reasoning_effort) if settings.openai_api_key else None
    calendar = FMPEconomicCalendar(settings.fmp_api_key)
    scanner = Scanner(market, store, settings.timeframes, settings.min_signal_confidence, reviewer=reviewer, calendar=calendar, settings=settings)

    web_app = create_web_app(market, settings.telegram_bot_token)
    server = uvicorn.Server(uvicorn.Config(
        web_app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")),
        log_level="info", proxy_headers=True,
    ))
    web_task = asyncio.create_task(server.serve())
    try:
        await run_bot(settings.telegram_bot_token, scanner, store, settings.mini_app_url)
    finally:
        server.should_exit = True
        await web_task


if __name__ == "__main__":
    asyncio.run(main())
