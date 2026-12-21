import asyncio
import logging
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from app.scanner import Scanner
from app.storage import SignalStore

log = logging.getLogger(__name__)

MENU = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text="🟡 SIGNAL OLISH"), KeyboardButton(text="🥇 XAUUSD TAHLILI")],
    [KeyboardButton(text="💱 BOSHQA FOREX JUFTLIKLARI")],
    [KeyboardButton(text="🔔 AUTO SIGNAL ON"), KeyboardButton(text="🔕 AUTO SIGNAL OFF")],
    [KeyboardButton(text="📜 SIGNAL TARIXI"), KeyboardButton(text="📈 BOT HOLATI")]
], resize_keyboard=True)

def build_dispatcher(scanner: Scanner, store: SignalStore) -> Dispatcher:
    dp = Dispatcher()
    cooldowns: dict[int, float] = {}

    @dp.message(CommandStart())
    async def start(message: Message):
        store.subscribe(message.chat.id)
        await message.answer(
            "Assalomu alaykum! BEK FOREX AI ishga tayyor.\n"
            "🥇 Asosiy bozor: XAUUSD Gold.\n"
            "Bot bozorni 24/7 kuzatadi va har 15 daqiqada tahlil qiladi. "
            "Signal faqat shartlar tasdiqlansa yuboriladi.\n\n"
            "AUTO SIGNAL ON/OFF — sizga signal xabarlari yuborilishini boshqaradi.",
            reply_markup=MENU
        )

    async def run_scan(message: Message, symbol: str):
        now = asyncio.get_running_loop().time()
        if now - cooldowns.get(message.from_user.id, 0) < 30:
            await message.answer("Iltimos, keyingi tahlildan oldin 30 soniya kuting.")
            return
        cooldowns[message.from_user.id] = now
        status = await message.answer(f"🔎 {symbol} bozorini tekshiryapman...")
        try:
            result = await scanner.scan(symbol)
            await status.edit_text(result)
        except Exception:
            log.exception("Manual scan failed for %s", symbol)
            await status.edit_text("⚠️ Tahlil bajarilmadi. API kaliti, limit yoki market-data ulanishini tekshirish kerak.")

    @dp.message(F.text.in_({"🟡 SIGNAL OLISH", "🥇 XAUUSD TAHLILI"}))
    async def gold(message: Message):
        await run_scan(message, "XAU/USD")

    @dp.message(F.text == "🔔 AUTO SIGNAL ON")
    async def auto_on(message: Message):
        store.subscribe(message.chat.id)
        await message.answer("✅ Sizga avtomatik signal xabarlari yoqildi. XAUUSD 24/7 kuzatiladi; yangi tasdiqlangan signal bo'lsa yuboraman.", reply_markup=MENU)

    @dp.message(F.text == "🔕 AUTO SIGNAL OFF")
    async def auto_off(message: Message):
        store.unsubscribe(message.chat.id)
        await message.answer("🔕 Sizga avtomatik signal xabarlari o'chirildi. Botning bozor monitoringi davom etadi.", reply_markup=MENU)

    @dp.message(F.text == "💱 BOSHQA FOREX JUFTLIKLARI")
    async def pairs(message: Message):
        await message.answer("Juftlikni ISO formatida yuboring (masalan: EUR/USD, GBP/USD, USD/JPY).")

    @dp.message(F.text.regexp(r"^[A-Z]{3}/[A-Z]{3}$"))
    async def pair_scan(message: Message):
        await run_scan(message, message.text.strip())

    @dp.message(F.text == "📜 SIGNAL TARIXI")
    async def history(message: Message):
        rows = store.recent(10)
        if not rows:
            await message.answer("Hozircha tahlil tarixi bo'sh.")
            return
        await message.answer("\n".join(f"#{r[0]} {r[1]} {r[2]} ({r[3]}/100) — {r[4][:16]}" for r in rows))

    @dp.message(F.text == "📈 BOT HOLATI")
    async def bot_status(message: Message):
        rows = store.recent(1)
        last = rows[0][4] if rows else "hali skan bo'lmagan"
        await message.answer(
            "🟢 Bot ishlayapti.\n"
            "Bozor: XAUUSD\n"
            "Monitoring: har 15 daqiqada\n"
            f"Oxirgi tahlil: {last}\n"
            f"Avto-xabar obunachilari: {len(store.subscribers())}"
        )

    @dp.message(Command("signal"))
    async def signal_command(message: Message):
        await run_scan(message, "XAU/USD")

    return dp

async def _auto_scan_loop(bot: Bot, scanner: Scanner, store: SignalStore):
    # Monitoring is independent of notification subscriptions: analysis continues 24/7.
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
                        await bot.send_message(chat_id, "🔔 BEK FOREX AI — YANGI XAUUSD SIGNAL\n\n" + result)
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
