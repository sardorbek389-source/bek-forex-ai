import asyncio
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo

from app.scanner import Scanner
from app.config import settings
from app.notifications import send_signal_sms
from app.storage import SignalStore

log = logging.getLogger(__name__)

MARKETS = {
    "🥇 GOLD — XAU/USD": "XAU/USD",
    "🇪🇺 EURO — EUR/USD": "EUR/USD",
    "🇬🇧 GBP — GBP/USD": "GBP/USD",
    "🇯🇵 USD/JPY": "USD/JPY",
}
MARKET_BUTTONS = list(MARKETS.keys())
MARKET_MENU = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text=MARKET_BUTTONS[0]), KeyboardButton(text=MARKET_BUTTONS[1])],
    [KeyboardButton(text=MARKET_BUTTONS[2]), KeyboardButton(text=MARKET_BUTTONS[3])],
    [KeyboardButton(text="🔔 AUTO SIGNAL ON"), KeyboardButton(text="🔕 AUTO SIGNAL OFF")],
    [KeyboardButton(text="🔔 TANLANGAN BOZORNI KUZATISH")],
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
    pending_horizons: dict[int, str] = {}

    @dp.message(CommandStart())
    async def start(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        pending_markets.pop(user_id, None)
        pending_horizons.pop(user_id, None)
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
            await message.answer("Keyingi tahlildan oldin 30 soniya kuting.", reply_markup=market_menu)
            return
        cooldowns[user_id] = now
        status = await message.answer(
            f"🔎 {symbol} | {horizon} bo‘yicha tekshirilmoqda...\n"
            "Oldingi 24 soatlik grafik, strategiyalar, 1h/4h va OpenAI tasdig‘i tekshirilmoqda. Shoshilmaymiz."
        )
        try:
            result = await scanner.scan(symbol, horizon=horizon)
            await status.edit_text(result)
            if scanner.last_chart:
                from aiogram.types import BufferedInputFile
                await message.answer_photo(
                    BufferedInputFile(scanner.last_chart, filename=f"{symbol.replace('/', '_')}_{horizon}.png"),
                    caption=f"📊 {symbol} — {horizon} bozor grafigi",
                    reply_markup=market_menu,
                )
            else:
                await message.answer("Yangi tahlil uchun bozorni tanlang.", reply_markup=market_menu)
        except Exception:
            log.exception("Manual scan failed for %s (%s)", symbol, horizon)
            await status.edit_text(
                "⚠️ Hozir ishonchli tahlil olishning imkoni bo‘lmadi. "
                "Market-data API limiti yoki ulanishini tekshirish kerak."
            )
            await message.answer("Boshqa bozorni tanlashingiz mumkin.", reply_markup=market_menu)

    @dp.message(F.text.in_(set(MARKETS.keys())))
    async def market_selected(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        pending_markets[user_id] = MARKETS[message.text]
        pending_horizons.pop(user_id, None)
        await message.answer(
            f"Tanlangan bozor: {MARKETS[message.text]}\n\n"
            "Qancha muddatlik savdo uchun tahlil qilay?",
            reply_markup=HORIZON_MENU,
        )

    @dp.message(F.text == "⬅️ Bozorni qayta tanlash")
    async def choose_market_again(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        pending_markets.pop(user_id, None)
        pending_horizons.pop(user_id, None)
        await message.answer("Bozorni tanlang:", reply_markup=market_menu)

    @dp.message(F.text.in_(set(HORIZONS.keys())))
    async def horizon_selected(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        symbol = pending_markets.get(user_id)
        if not symbol:
            await message.answer("Avval bozorni tanlang:", reply_markup=market_menu)
            return
        pending_horizons[user_id] = HORIZONS[message.text]
        await run_scan(message, symbol, HORIZONS[message.text])

    @dp.message(F.text == "🔔 TANLANGAN BOZORNI KUZATISH")
    async def subscribe_selected(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        symbol = pending_markets.get(user_id)
        horizon = pending_horizons.get(user_id)
        if not symbol or not horizon:
            await message.answer("Avval bozor va timeframe tanlab, bir marta tahlil qiling.", reply_markup=market_menu)
            return
        store.subscribe(message.chat.id, symbol, horizon)
        await message.answer(
            f"🔔 Kuzatuv yoqildi: {symbol} · {horizon}. Faqat yangi tasdiqlangan signal bo‘lsa xabar keladi.",
            reply_markup=market_menu,
        )

    @dp.message(F.text == "🔔 AUTO SIGNAL ON")
    async def auto_on(message: Message):
        store.subscribe(message.chat.id, "XAU/USD", "15m")
        await message.answer(
            "✅ XAU/USD · 15m bo‘yicha tasdiqlangan avtomatik signal xabarlari yoqildi.",
            reply_markup=market_menu,
        )

    @dp.message(F.text == "🔕 AUTO SIGNAL OFF")
    async def auto_off(message: Message):
        store.unsubscribe(message.chat.id)
        await message.answer("🔕 Avtomatik signal xabarlari o‘chirildi.", reply_markup=market_menu)

    @dp.message(F.text == "📜 SIGNAL TARIXI")
    async def history(message: Message):
        rows = store.recent(10)
        if not rows:
            await message.answer("Hozircha tahlil tarixi bo‘sh.", reply_markup=market_menu)
            return
        await message.answer(
            "\n".join(f"#{r[0]} {r[1]} {r[2]} ({r[3]}/100) — {r[4][:16]}" for r in rows),
            reply_markup=market_menu,
        )

    @dp.message(F.text == "📈 BOT HOLATI")
    async def bot_status(message: Message):
        rows = store.recent(1)
        last = rows[0][4] if rows else "hali skan bo‘lmagan"
        await message.answer(
            "🟢 Bot jarayoni ishlayapti.\n"
            "Avtomatik monitoring: tanlangan bozor va timeframe'lar.\n"
            f"OpenAI reviewer: {'ULANGAN' if settings.openai_api_key else 'API KEY YO‘Q — BUY/SELL bloklangan'}\n"
            f"SMS: {'Eskiz' if settings.eskiz_email and settings.eskiz_password else 'Twilio' if settings.twilio_account_sid and settings.twilio_auth_token else 'SOZLANMAGAN'}\n"
            f"SMS qabul qiluvchilar: {min(2, len([x for x in settings.signal_sms_to.split(',') if x.strip()]))}/2\n"
            f"Avto-skan oralig‘i: {settings.auto_scan_interval_seconds} soniya\n"
            f"Oxirgi tahlil: {last}\n"
            f"Faol chatlar: {len(store.subscribers())}\n"
            f"Faol kuzatuvlar: {len(store.subscriptions())}",
            reply_markup=market_menu,
        )

    @dp.message(Command("signal"))
    async def signal_command(message: Message):
        user_id = message.from_user.id if message.from_user else message.chat.id
        pending_markets[user_id] = "XAU/USD"
        await message.answer("XAU/USD tanlandi. Savdo muddatini tanlang:", reply_markup=HORIZON_MENU)

    return dp


async def _auto_scan_loop(bot: Bot, scanner: Scanner, store: SignalStore):
    # A candidate must survive two full scans, separated by the configured
    # 10-minute monitoring interval, before Telegram/SMS is sent.
    pending: dict[tuple[str, str], tuple[str, int]] = {}
    last_alert_direction: dict[tuple[str, str], str | None] = {}
    # Require two consecutive WAIT scans before re-arming the same direction.
    # This avoids duplicate alerts from brief noise without suppressing a later setup forever.
    wait_scans_after_alert: dict[tuple[str, str], int] = {}
    while True:
        try:
            subscriptions = store.subscriptions()
            pairs = sorted({(symbol, horizon) for _, symbol, horizon in subscriptions})
            for symbol, horizon in pairs:
                key = (symbol, horizon)
                try:
                    result = await scanner.scan(symbol, horizon=horizon)
                    direction = "BUY" if "🟢 BUY" in result else "SELL" if "🔴 SELL" in result else None
                    if direction is None:
                        # Stay silent. Re-arm only after two consecutive WAIT scans,
                        # so a one-off neutral candle cannot cause duplicate alerts.
                        pending.pop(key, None)
                        if key in last_alert_direction:
                            wait_scans_after_alert[key] = wait_scans_after_alert.get(key, 0) + 1
                            if wait_scans_after_alert[key] >= 2:
                                last_alert_direction.pop(key, None)
                                wait_scans_after_alert.pop(key, None)
                        continue
                    wait_scans_after_alert[key] = 0
                    previous_direction, confirmations = pending.get(key, (None, 0))
                    confirmations = confirmations + 1 if previous_direction == direction else 1
                    pending[key] = (direction, confirmations)
                    if confirmations < 2 or direction == last_alert_direction.get(key):
                        continue

                    # Keep alerts actionable and short; full analysis remains
                    # available through the manual scan, not unsolicited alerts.
                    signal_lines = result.splitlines()
                    entry_line = next((x for x in signal_lines if x.startswith(("🟢 BUY", "🔴 SELL"))), "")
                    sl_line = next((x for x in signal_lines if x.startswith("SL:")), "")
                    tp_line = next((x for x in signal_lines if x.startswith("TP:")), "")
                    risk_line = next((x for x in signal_lines if x.startswith("Risk:")), "")
                    alert = (
                        f"🔔 BEK FOREX AI — TASDIQLANGAN SIGNAL\n"
                        f"{symbol} · {horizon}\n"
                        f"{entry_line}\n{sl_line}\n{tp_line}\n{risk_line}\n"
                        "Tasdiq: 2 ta ketma-ket to‘liq tahlil."
                    )
                    for chat_id, sub_symbol, sub_horizon in subscriptions:
                        if (sub_symbol, sub_horizon) != key:
                            continue
                        try:
                            await bot.send_message(chat_id, alert)
                            if scanner.last_chart:
                                from aiogram.types import BufferedInputFile
                                await bot.send_photo(
                                    chat_id,
                                    BufferedInputFile(scanner.last_chart, filename=f"{symbol.replace('/', '_')}_{horizon}_auto.png"),
                                    caption=f"📊 {symbol} — 24 soatlik strategiya grafigi",
                                )
                        except Exception:
                            log.exception("Could not notify Telegram chat %s", chat_id)

                    try:
                        sms_lines = [
                            line for line in result.splitlines()
                            if line.startswith(("🟢 BUY", "🔴 SELL", "SL:", "TP:"))
                        ]
                        sms_text = f"BEK FOREX AI | {symbol} {horizon} | " + " | ".join(sms_lines) + " | 2x tasdiq"
                        sent = await send_signal_sms(
                            sms_text,
                            recipients=settings.signal_sms_to,
                            eskiz_email=settings.eskiz_email,
                            eskiz_password=settings.eskiz_password,
                            eskiz_from=settings.eskiz_from,
                            twilio_account_sid=settings.twilio_account_sid,
                            twilio_auth_token=settings.twilio_auth_token,
                            twilio_from_number=settings.twilio_from_number,
                        )
                        if sent:
                            log.info("Sent %s SMS alert(s) for %s %s", sent, symbol, direction)
                    except Exception:
                        log.exception("SMS notification failed for %s (%s)", symbol, horizon)
                    last_alert_direction[key] = direction
                except Exception:
                    log.exception("Scheduled scan failed for %s (%s)", symbol, horizon)
        except Exception:
            log.exception("Scheduled subscription scan loop failed")
        await asyncio.sleep(max(60, settings.auto_scan_interval_seconds))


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
