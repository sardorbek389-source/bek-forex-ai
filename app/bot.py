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
HORIZON = "1m"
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
            await message.answer(
                "Botda faqat 2 ta Telegram akkauntga ruxsat berilgan. "
                "Hozircha ikkala joy ham band."
            )
            return
        store.subscribe(chat_id, GOLD, HORIZON)
        await _run_scan_for_message(
            message,
            scanner,
            "⏳ BEK GOLD AI YOZMOQDA...\n\n"
            "XAU/USD bozoridan jonli ma’lumot olinmoqda. "
            "Yopilgan 1m shamlar va barcha mavjud strategiya oilalari (jumladan Fibonacci) tekshirilmoqda; 5m/15m/1h/4h kontekst ham nazorat qilinadi.\n"
            "Tahlil tugashi bilan natija shu xabarda chiqadi.\n\n"
            "Avtomatik monitoring yoqildi: XAU/USD har 1 daqiqada qayta tekshiriladi. Faqat tasdiqlangan BUY/SELL signali yuboriladi.",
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
    # Scan XAU/USD every minute. Send a heartbeat to Telegram every 10 minutes,
    # plus an immediate alert whenever a new confirmed BUY/SELL entry appears.
    # Keep alert deduplication independent for each authorized Telegram account.
    last_alert: dict[tuple[int, str, str], str] = {}
    last_heartbeat: dict[int, float] = {}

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
                    if not candle_stamp:
                        continue

                    direction = (
                        "BUY" if "🟢 BUY —" in result else
                        "SELL" if "🔴 SELL —" in result else None
                    )
                    alert_key = (chat_id, symbol, horizon)
                    is_new_signal = direction is not None and last_alert.get(alert_key) != direction
                    now = asyncio.get_running_loop().time()
                    heartbeat_due = now - last_heartbeat.get(chat_id, 0.0) >= 600

                    # Full analysis runs every minute with cached market candles.
                    # Send a new confirmed entry immediately, otherwise only the
                    # compact ENTRY BOR/YO‘Q status at each 10-minute checkpoint.
                    if not is_new_signal and not heartbeat_due:
                        continue

                    if direction:
                        status_line = f"🟢 BOR — {direction}"
                        heading = (
                            "🔔 YANGI TASDIQLANGAN ENTRY"
                            if is_new_signal else
                            "⏱ 10 DAQIQALIK TEKSHIRUV"
                        )
                        report = f"{status_line}\n\n{heading}\n\n{result}"
                    else:
                        status_line = "🔴 YO‘Q"
                        heading = "⏱ 10 DAQIQALIK TEKSHIRUV"
                        reason_line = next(
                            (line for line in result.splitlines() if line.startswith("Qisqa sabab:")),
                            "Qisqa sabab: Entry shartlari to‘liq tasdiqlanmadi."
                        )
                        report = f"{status_line}\n\n{heading}\n{reason_line}"
                    try:
                        await bot.send_message(chat_id, report[:4090])
                        last_heartbeat[chat_id] = now
                        log.info(
                            "Telegram Gold update sent to chat %s (direction=%s, new_signal=%s, candle=%s)",
                            chat_id, direction, is_new_signal, candle_stamp
                        )
                        if is_new_signal and scanner.last_chart:
                            from aiogram.types import BufferedInputFile
                            await bot.send_photo(
                                chat_id,
                                BufferedInputFile(scanner.last_chart, filename="XAU_USD_analysis.png"),
                                caption="🥇 XAU/USD — tasdiqlangan entry xaritasi",
                            )
                    except Exception:
                        log.exception("Could not send Gold update to owner chat %s", chat_id)
                        continue

                    # SMS is reserved for a newly confirmed direction, not routine heartbeats.
                    if is_new_signal and direction:
                        try:
                            sms_lines = [
                                line for line in result.splitlines()
                                if line.startswith(("🟢 BUY", "🔴 SELL", "Entry:", "SL:", "TP1:", "TP2:", "TP3:"))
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
                        except Exception:
                            log.exception("Gold SMS notification failed")

                    if is_new_signal and direction:
                        last_alert[alert_key] = direction
                except Exception as exc:
                    log.exception("Gold scheduled scan failed")
                    now = asyncio.get_running_loop().time()
                    if now - last_heartbeat.get(chat_id, 0.0) >= 600:
                        try:
                            await bot.send_message(
                                chat_id,
                                "⚠️ TEKSHIRILMADI\\n\\n"
                                "🥇 XAU/USD bozor ma’lumoti/API vaqtincha mavjud emas.\n"
                                "Bozor ma’lumoti/API vaqtincha mavjud emas; shuning uchun BUY/SELL entry bor yoki yo‘qligini hozir tasdiqlab bo‘lmaydi.\n\n"
                                f"Sabab: {str(exc)[:700]}"
                            )
                            last_heartbeat[chat_id] = now
                        except Exception:
                            log.exception("Could not send Gold data-unavailable heartbeat")
        except Exception:
            log.exception("Gold auto-monitor loop failed")

        await asyncio.sleep(60)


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
