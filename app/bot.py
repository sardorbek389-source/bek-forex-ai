import asyncio
import logging
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile
from app.scanner import Scanner
from app.storage import SignalStore

log = logging.getLogger(__name__)

MARKETS = {
    "🥇 XAUUSD — GOLD": "XAU/USD",
    "🥈 XAGUSD — SILVER": "XAG/USD",
    "🇪🇺 EURUSD": "EUR/USD",
    "🇬🇧 GBPUSD": "GBP/USD",
    "🇯🇵 USDJPY": "USD/JPY",
    "🇦🇺 AUDUSD": "AUD/USD",
    "🇨🇦 USDCAD": "USD/CAD",
    "🇨🇭 USDCHF": "USD/CHF",
    "🇳🇿 NZDUSD": "NZD/USD",
    "🇬🇧 GBPJPY": "GBP/JPY",
}

MARKET_BUTTONS = list(MARKETS.keys())
MENU = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text=MARKET_BUTTONS[0]), KeyboardButton(text=MARKET_BUTTONS[1])],
    [KeyboardButton(text=MARKET_BUTTONS[2]), KeyboardButton(text=MARKET_BUTTONS[3])],
    [KeyboardButton(text=MARKET_BUTTONS[4]), KeyboardButton(text=MARKET_BUTTONS[5])],
    [KeyboardButton(text=MARKET_BUTTONS[6]), KeyboardButton(text=MARKET_BUTTONS[7])],
    [KeyboardButton(text=MARKET_BUTTONS[8]), KeyboardButton(text=MARKET_BUTTONS[9])],
    [KeyboardButton(text="🔔 AUTO SIGNAL ON"), KeyboardButton(text="🔕 AUTO SIGNAL OFF")],
    [KeyboardButton(text="📜 SIGNAL TARIXI"), KeyboardButton(text="📈 BOT HOLATI")],
], resize_keyboard=True)

def build_dispatcher(scanner: Scanner, store: SignalStore) -> Dispatcher:
    dp = Dispatcher()
    cooldowns: dict[int, float] = {}

    @dp.message(CommandStart())
    async def start(message: Message):
        await message.answer(
            "Assalomu alaykum! BEK FOREX AI ishga tayyor.\n"
            "Quyidan 10 ta mashhur bozorni tanlang — tanlangan bozor bo'yicha texnik tahlil, "
            "BUY/SELL/NO TRADE va ENTRY/SL/TP darajalarini chiqaraman.\n\n"
            "🥇 Asosiy bozor: XAUUSD Gold.\n"
            "Avtomatik monitoring 24/7 ishlaydi; hozircha avtomatik signal xabarlari XAUUSD uchun.",
            reply_markup=MENU
        )

    async def run_scan(message: Message, symbol: str):
        user_id = message.from_user.id if message.from_user else message.chat.id
        now = asyncio.get_running_loop().time()
        if now - cooldowns.get(user_id, 0) < 30:
            await message.answer("Iltimos, keyingi tahlildan oldin 30 soniya kuting.")
            return
        cooldowns[user_id] = now
        status = await message.answer(f"⏳ {symbol} — bozor tekshirilmoqda. 1m, 5m, 15m, 1h va 4h timeframe hamda strategiyalar solishtirilmoqda. Biroz kuting...")
        try:
            result = await scanner.scan(symbol)
            await status.edit_text(result)\n            if scanner.last_chart:\n                await message.answer_photo(\n                    photo=__import__("aiogram").types.BufferedInputFile(scanner.last_chart, filename="bek-forex-analysis.png"),\n                    caption=f"📊 {symbol} — EMA20/50 va Support/Resistance xaritasi"\n                )
        except Exception:
            log.exception("Manual scan failed for %s", symbol)
            await status.edit_text(
                "⚠️ Tahlil bajarilmadi. Market-data API kaliti, API limiti yoki "
                "tanlangan instrument qo'llab-quvvatlanishini tekshirish kerak."
            )

    @dp.message(F.text.in_(set(MARKETS.keys())))
    async def market_selected(message: Message):
        await run_scan(message, MARKETS[message.text])

    @dp.message(F.text == "🔔 AUTO SIGNAL ON")
    async def auto_on(message: Message):
        store.subscribe(message.chat.id)
        await message.answer(
            "✅ Avtomatik signal xabarlari yoqildi. Sizga XAUUSD bo'yicha yangi tasdiqlangan "
            "BUY/SELL signali yuboriladi. Bot monitoringni 24/7 davom ettiradi.",
            reply_markup=MENU
        )

    @dp.message(F.text == "🔕 AUTO SIGNAL OFF")
    async def auto_off(message: Message):
        store.unsubscribe(message.chat.id)
        await message.answer(
            "🔕 Sizga avtomatik signal xabarlari o'chirildi. Bozor monitoringi davom etadi.",
            reply_markup=MENU
        )

    @dp.message(F.text == "📜 SIGNAL TARIXI")
    async def history(message: Message):
        rows = store.recent(10)
        if not rows:
            await message.answer("Hozircha tahlil tarixi bo'sh.", reply_markup=MENU)
            return
        await message.answer(
            "\n".join(f"#{r[0]} {r[1]} {r[2]} ({r[3]}/100) — {r[4][:16]}" for r in rows),
            reply_markup=MENU
        )

    @dp.message(F.text == "📈 BOT HOLATI")
    async def bot_status(message: Message):
        rows = store.recent(1)
        last = rows[0][4] if rows else "hali skan bo'lmagan"
        await message.answer(
            "🟢 Bot jarayoni ishlayapti.\n"
            "Asosiy monitoring: XAUUSD\n"
            "Tekshiruv oralig'i: 15 daqiqa\n"
            f"Oxirgi tahlil: {last}\n"
            f"Avto-xabar obunachilari: {len(store.subscribers())}",
            reply_markup=MENU
        )

    @dp.message(Command("signal"))
    async def signal_command(message: Message):
        await run_scan(message, "XAU/USD")

    return dp

async def _auto_scan_loop(bot: Bot, scanner: Scanner, store: SignalStore):
    # Continuous background market monitoring; Telegram alerts are opt-in.
    last_alert_direction = None
    while True:
        try:
            result = await scanner.scan("XAU/USD")
            direction = "BUY" if "Signal: BUY" in result else "SELL" if "Signal: SELL" in result else None
            if direction is None:
                last_alert_direction = None
            elif direction != last_alert_direction:
                for chat_id in store.subscribers():
                    try:
                        await bot.send_message(
                            chat_id,
                            "🔔 BEK FOREX AI — YANGI XAUUSD SIGNAL\n\n" + result,
                            reply_markup=MENU
                        )
                    except Exception:
                        log.exception("Could not notify Telegram chat %s", chat_id)
                last_alert_direction = direction
        except Exception:
            log.exception("Scheduled XAUUSD scan failed")
        await asyncio.sleep(15 * 60)

async def run_bot(token: str, scanner: Scanner, store: SignalStore):
    bot = Bot(token=token)
    dp = build_dispatcher(scanner, store)
    auto_task = asyncio.create_task(_auto_scan_loop(bot, scanner, store))
    try:
        await dp.start_polling(bot)
    finally:
        auto_task.cancel()
        try:
            await auto_task
        except asyncio.CancelledError:
            pass
        await bot.session.close()
