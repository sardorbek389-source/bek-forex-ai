import asyncio
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo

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
MARKET_MENU = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text=MARKET_BUTTONS[0]), KeyboardButton(text=MARKET_BUTTONS[1])],
    [KeyboardButton(text=MARKET_BUTTONS[2]), KeyboardButton(text=MARKET_BUTTONS[3])],
    [KeyboardButton(text=MARKET_BUTTONS[4]), KeyboardButton(text=MARKET_BUTTONS[5])],
    [KeyboardButton(text=MARKET_BUTTONS[6]), KeyboardButton(text=MARKET_BUTTONS[7])],
    [KeyboardButton(text=MARKET_BUTTONS[8]), KeyboardButton(text=MARKET_BUTTONS[9])],
    [KeyboardButton(text="🔔 AUTO SIGNAL ON"), KeyboardButton(text="🔕 AUTO SIGNAL OFF")],
    [KeyboardButton(text="📜 SIGNAL TARIXI"), KeyboardButton(text="📈 BOT HOLATI")],
], resize_keyboard=True)
HORIZONS = {"5 daqiqa": "5m", "10 daqiqa": "10m", "30 daqiqa": "30m"}
HORIZON_MENU = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text="5 daqiqa"), KeyboardButton(text="10 daqiqa"), KeyboardButton(text="30 daqiqa")],
    [KeyboardButton(text="⬅️ Bozorni qayta tanlash")],
], resize_keyboard=True)


def build_dispatcher(scanner: Scanner, store: SignalStore, mini_app_url: str = "") -> Dispatcher:
    dp = Dispatcher()
    market_menu = ReplyKeyboardMarkup(
        keyboard=MARKET_MENU.keyboard + (
            [[KeyboardButton(text="📊 MINI APP — GRAFIK", web_app=WebAppInfo(url=mini_app_url))]]
            if mini_app_url else []
        ),
        resize_keyboard=True,
    )
    cooldowns: dict[int, float] = {}
    pending_markets: dict[int, str] = {}

    @dp.message(CommandStart())
    async def start(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        pending_markets.pop(user_id, None)
        await message.answer(
            "Assalomu alaykum! BEK FOREX AI.\n"
            "Avval tahlil qilinadigan bozorni tanlang.\n"
            "🥇 Asosiy bozor: XAU/USD Gold.",
            reply_markup=market_menu,
        )

    async def run_scan(message: Message, symbol: str, horizon: str):
        user_id = message.from_user.id if message.from_user else message.chat.id
        now = asyncio.get_running_loop().time()
        if now - cooldowns.get(user_id, 0) < 30:
            await message.answer("Keyingi tahlildan oldin 30 soniya kuting.", reply_markup=MARKET_MENU)
            return
        cooldowns[user_id] = now
        status = await message.answer(
            f"🔎 {symbol} | {horizon} bo‘yicha tekshirilmoqda...\n"
            "Trend, narx harakati va xavf filtrlari tekshirilmoqda."
        )
        try:
            result = await scanner.scan(symbol, horizon=horizon)
            await status.edit_text(result)
            if scanner.last_chart:
                from aiogram.types import BufferedInputFile
                await message.answer_photo(
                    BufferedInputFile(scanner.last_chart, filename=f"{symbol.replace('/', '_')}_{horizon}.png"),
                    caption=f"📊 {symbol} — {horizon} bozor grafigi",
                    reply_markup=MARKET_MENU,
                )
            else:
                await message.answer("Yangi tahlil uchun bozorni tanlang.", reply_markup=MARKET_MENU)
        except Exception:
            log.exception("Manual scan failed for %s (%s)", symbol, horizon)
            await status.edit_text(
                "⚠️ Hozir ishonchli tahlil olishning imkoni bo‘lmadi. "
                "Market-data API limiti yoki ulanishini tekshirish kerak."
            )
            await message.answer("Boshqa bozorni tanlashingiz mumkin.", reply_markup=MARKET_MENU)

    @dp.message(F.text.in_(set(MARKETS.keys())))
    async def market_selected(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        pending_markets[user_id] = MARKETS[message.text]
        await message.answer(
            f"Tanlangan bozor: {MARKETS[message.text]}\n\n"
            "Qancha muddatlik savdo uchun tahlil qilay?",
            reply_markup=HORIZON_MENU,
        )

    @dp.message(F.text == "⬅️ Bozorni qayta tanlash")
    async def choose_market_again(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        pending_markets.pop(user_id, None)
        await message.answer("Bozorni tanlang:", reply_markup=MARKET_MENU)

    @dp.message(F.text.in_(set(HORIZONS.keys())))
    async def horizon_selected(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        symbol = pending_markets.get(user_id)
        if not symbol:
            await message.answer("Avval bozorni tanlang:", reply_markup=MARKET_MENU)
            return
        await run_scan(message, symbol, HORIZONS[message.text])

    @dp.message(F.text == "🔔 AUTO SIGNAL ON")
    async def auto_on(message: Message):
        store.subscribe(message.chat.id)
        await message.answer(
            "✅ XAU/USD bo‘yicha tasdiqlangan avtomatik signal xabarlari yoqildi.",
            reply_markup=MARKET_MENU,
        )

    @dp.message(F.text == "🔕 AUTO SIGNAL OFF")
    async def auto_off(message: Message):
        store.unsubscribe(message.chat.id)
        await message.answer("🔕 Avtomatik signal xabarlari o‘chirildi.", reply_markup=MARKET_MENU)

    @dp.message(F.text == "📜 SIGNAL TARIXI")
    async def history(message: Message):
        rows = store.recent(10)
        if not rows:
            await message.answer("Hozircha tahlil tarixi bo‘sh.", reply_markup=MARKET_MENU)
            return
        await message.answer(
            "\n".join(f"#{r[0]} {r[1]} {r[2]} ({r[3]}/100) — {r[4][:16]}" for r in rows),
            reply_markup=MARKET_MENU,
        )

    @dp.message(F.text == "📈 BOT HOLATI")
    async def bot_status(message: Message):
        rows = store.recent(1)
        last = rows[0][4] if rows else "hali skan bo‘lmagan"
        await message.answer(
            "🟢 Bot jarayoni ishlayapti.\n"
            "Avtomatik monitoring: XAU/USD, har 15 daqiqada.\n"
            f"Oxirgi tahlil: {last}\n"
            f"Avto-xabar obunachilari: {len(store.subscribers())}",
            reply_markup=MARKET_MENU,
        )

    @dp.message(Command("signal"))
    async def signal_command(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        pending_markets[user_id] = "XAU/USD"
        await message.answer("XAU/USD tanlandi. Savdo muddatini tanlang:", reply_markup=HORIZON_MENU)

    return dp


async def _auto_scan_loop(bot: Bot, scanner: Scanner, store: SignalStore):
    last_alert_direction = None
    while True:
        try:
            result = await scanner.scan("XAU/USD", horizon="15m")
            direction = "BUY" if "🟢 BUY" in result else "SELL" if "🔴 SELL" in result else None
            if direction is None:
                last_alert_direction = None
            elif direction != last_alert_direction:
                for chat_id in store.subscribers():
                    try:
                        await bot.send_message(chat_id, "🔔 BEK FOREX AI — YANGI XAU/USD SIGNAL\n\n" + result)
                        if scanner.last_chart:
                            from aiogram.types import BufferedInputFile
                            await bot.send_photo(
                                chat_id,
                                BufferedInputFile(scanner.last_chart, filename="XAU_USD_auto.png"),
                                caption="📊 XAU/USD — 15m grafik",
                            )
                    except Exception:
                        log.exception("Could not notify Telegram chat %s", chat_id)
                last_alert_direction = direction
        except Exception:
            log.exception("Scheduled XAU/USD scan failed")
        await asyncio.sleep(15 * 60)


async def run_bot(token: str, scanner: Scanner, store: SignalStore, mini_app_url: str = ""):
    bot = Bot(token=token)
    dp = build_dispatcher(scanner, store, mini_app_url)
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
