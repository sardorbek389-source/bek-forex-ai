import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, ReplyKeyboardRemove

from app.config import settings
from app.notifications import send_signal_sms
from app.scanner import Scanner
from app.storage import SignalStore

log = logging.getLogger(__name__)
GOLD = "XAU/USD"
HORIZON = "5m"
SCAN_LOCK = asyncio.Lock()


async def _run_scan_for_message(message: Message, scanner: Scanner, status_text: str) -> None:
    """Show a visible progress message, then replace it with the real scan result."""
    status = await message.answer(status_text)
    try:
        async with SCAN_LOCK:
            result = await scanner.scan(GOLD, horizon=HORIZON)
        await status.edit_text(result[:4090])
        if scanner.last_chart:
            from aiogram.types import BufferedInputFile
            await message.answer_photo(
                BufferedInputFile(scanner.last_chart, filename="XAU_USD_analysis.png"),
                caption="🥇 XAU/USD — texnik tahlil xaritasi",
            )
    except Exception as exc:
        log.exception("Manual Gold analysis failed")
        detail = str(exc).strip() or "Noma’lum tahlil xatosi."
        try:
            await status.edit_text(
                "⚠️ BOZOR TAHLILI BAJARILMADI\n\n"
                "BUY/SELL signal chiqarilmadi. Sabab:\n"
                + detail[:3000]
            )
        except Exception:
            log.exception("Could not update Telegram scan status")


def build_dispatcher(scanner: Scanner, store: SignalStore, mini_app_url: str = "") -> Dispatcher:
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message):
        if message.chat.type != "private":
            await message.answer("Bot faqat shaxsiy chatda ishlaydi.")
            return
        chat_id = message.chat.id
        if not store.claim_owner(chat_id):
            await message.answer("Bu bot shaxsiy foydalanish uchun band qilingan.")
            return
        store.subscribe(chat_id, GOLD, HORIZON)
        await _run_scan_for_message(
            message,
            scanner,
            "⏳ BEK GOLD AI YOZMOQDA...\n\n"
            "XAU/USD bozoridan jonli ma’lumot olinmoqda. "
            "Yopilgan shamlar, 24 soatlik strategiyalar va 1h/4h/15m tasdiqlari tekshirilmoqda.\n"
            "Tahlil tugashi bilan natija shu xabarda chiqadi.\n\n"
            "Avtomatik monitoring ham yoqildi: tasdiqlangan BUY/SELL bo‘lsa darhol xabar keladi.",
        )

    @dp.message(Command("signal"))
    async def manual_signal(message: Message):
        if message.chat.type != "private":
            await message.answer("Bot faqat shaxsiy chatda ishlaydi.")
            return
        if not store.is_owner(message.chat.id):
            await message.answer("Avval /start bosing.")
            return
        await _run_scan_for_message(
            message,
            scanner,
            "⏳ BEK GOLD AI YOZMOQDA...\n\n"
            "XAU/USD yopilgan shamlarini va barcha tasdiqlarni tekshiryapman. "
            "Natija tayyor bo‘lishi bilan yuboraman.",
        )

    @dp.message(Command("stop"))
    async def stop(message: Message):
        if message.chat.type != "private" or not store.is_owner(message.chat.id):
            return
        store.unsubscribe(message.chat.id)
        await message.answer(
            "Gold avtomatik kuzatuvi to‘xtatildi. Qayta yoqish uchun /start bosing.",
            reply_markup=ReplyKeyboardRemove(),
        )

    @dp.message()
    async def ignore_other_messages(message: Message):
        if message.chat.type == "private" and store.is_owner(message.chat.id):
            await message.answer("Gold monitoring faol. Qo‘lda qayta tahlil: /signal | To‘xtatish: /stop")

    return dp


async def _auto_scan_loop(bot: Bot, scanner: Scanner, store: SignalStore):
    # Scan every 30 seconds; only a new closed 5m candle can trigger a new alert.
    last_alert: dict[tuple[str, str], tuple[str, str]] = {}
    last_processed_candle: dict[tuple[str, str], str] = {}

    while True:
        try:
            subscriptions = [
                row for row in store.subscriptions()
                if row[1] == GOLD and row[2] == HORIZON and store.is_owner(row[0])
            ]
            for chat_id, symbol, horizon in subscriptions:
                key = (symbol, horizon)
                try:
                    async with SCAN_LOCK:
                        result = await scanner.scan(symbol, horizon=horizon)
                    candle_stamp = getattr(scanner, "last_scan_candle", None)
                    if not candle_stamp or candle_stamp == last_processed_candle.get(key):
                        continue
                    last_processed_candle[key] = candle_stamp

                    direction = (
                        "BUY" if "🟢 BUY" in result else
                        "SELL" if "🔴 SELL" in result else None
                    )
                    if direction is None:
                        last_alert.pop(key, None)
                        log.info("Gold scan %s: no confirmed setup on candle %s", symbol, candle_stamp)
                        continue

                    reasons = getattr(scanner, "last_signal_reasons", [])
                    if len(reasons) < 4:
                        log.warning("Gold candidate suppressed: only %s evidence items", len(reasons))
                        continue

                    previous = last_alert.get(key)
                    if previous and previous[0] == direction:
                        continue

                    alert = (
                        "🔔 BEK GOLD AI — TASDIQLANGAN SIGNAL\n\n"
                        + result
                        + "\n\nTasdiq: yopilgan 5m sham + 15m/1h/4h konteksti + "
                          "kamida 4 ta dalil + OpenAI reviewer."
                    )
                    try:
                        await bot.send_message(chat_id, alert[:4090])
                        log.info("Telegram Gold %s alert sent to chat %s", direction, chat_id)
                        if scanner.last_chart:
                            from aiogram.types import BufferedInputFile
                            await bot.send_photo(
                                chat_id,
                                BufferedInputFile(scanner.last_chart, filename="XAU_USD_confirmed.png"),
                                caption="🥇 XAU/USD — tasdiqlangan setup xaritasi",
                            )
                    except Exception:
                        log.exception("Could not send Gold Telegram alert to owner chat %s", chat_id)
                        continue

                    try:
                        sms_lines = [
                            line for line in result.splitlines()
                            if line.startswith(("🟢 BUY", "🔴 SELL", "SL:", "TP1:", "TP2:", "TP3:"))
                        ]
                        sms_text = "BEK GOLD AI | " + " | ".join(sms_lines)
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
                            log.info("Sent %s SMS alert(s) for Gold %s", sent, direction)
                        else:
                            log.info("No SMS recipient/provider configured; Telegram alert was sent.")
                    except Exception:
                        log.exception("Gold SMS notification failed")

                    last_alert[key] = (direction, candle_stamp)
                except Exception:
                    log.exception("Gold scheduled scan failed")
        except Exception:
            log.exception("Gold auto-monitor loop failed")

        await asyncio.sleep(30)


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
