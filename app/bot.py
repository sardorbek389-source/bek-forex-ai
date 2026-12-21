import asyncio
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from app.scanner import Scanner
from app.storage import SignalStore

MENU = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text="🟡 SIGNAL OLISH"), KeyboardButton(text="🥇 XAUUSD TAHLILI")],
    [KeyboardButton(text="💱 BOSHQA FOREX JUFTLIKLARI")],
    [KeyboardButton(text="📜 SIGNAL TARIXI"), KeyboardButton(text="📈 AI STATISTIKASI")]
], resize_keyboard=True)

def build_dispatcher(scanner: Scanner, store: SignalStore) -> Dispatcher:
    dp = Dispatcher()
    cooldowns: dict[int, float] = {}

    @dp.message(CommandStart())
    async def start(message: Message):
        await message.answer("Assalomu alaykum! BEK FOREX AI ishga tayyor. Asosiy instrument: XAUUSD Gold.\nSignal faqat yetarli tasdiq bo'lsa beriladi.", reply_markup=MENU)

    async def run_scan(message: Message, symbol: str):
        now = asyncio.get_running_loop().time()
        if now - cooldowns.get(message.from_user.id, 0) < 30:
            await message.answer("Iltimos, keyingi tahlildan oldin biroz kuting.")
            return
        cooldowns[message.from_user.id] = now
        status = await message.answer(f"🔎 {symbol} bozorini tekshiryapman...")
        try:
            result = await scanner.scan(symbol)
            await status.edit_text(result)
        except Exception as exc:
            await status.edit_text(f"⚠️ Tahlil bajarilmadi: {exc}")

    @dp.message(F.text.in_({"🟡 SIGNAL OLISH", "🥇 XAUUSD TAHLILI"}))
    async def gold(message: Message):
        await run_scan(message, "XAU/USD")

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
            await message.answer("Hozircha signal tarixi bo'sh.")
            return
        await message.answer("\n".join(f"#{r[0]} {r[1]} {r[2]} ({r[3]}%) — {r[4][:16]}" for r in rows))

    @dp.message(F.text == "📈 AI STATISTIKASI")
    async def stats(message: Message):
        rows = store.recent(100)
        await message.answer(f"Saqlangan tahlillar: {len(rows)}\nBu ko'rsatkich hali signal aniqligi yoki foyda statistikasi emas.")

    return dp

async def run_bot(token: str, scanner: Scanner, store: SignalStore):
    bot = Bot(token=token)
    dp = build_dispatcher(scanner, store)
    await dp.start_polling(bot)
