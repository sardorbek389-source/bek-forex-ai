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


def _brief_market_update(result: str, candidate: str | None = None, confirmations: int = 0) -> str:
    """Send a compact closed-candle market readout without exposing internal WAIT state."""
    lines = result.splitlines()
    timeframe = next((line for line in lines if line.startswith("🧭 1h:")), "")
    confidence = next((line for line in lines if line.startswith("MTF confluence:")), "")
    strategy = next((line for line in lines if line.startswith("Yo‘nalish:")), "")
    reason = next((line.removeprefix("Sabab: ").strip() for line in lines if line.startswith("Sabab:")), "")
    if candidate in ("BUY", "SELL"):
        side = "🟢 BUY" if candidate == "BUY" else "🔴 SELL"
        status = f"{side} setup | yopilgan 5m sham tasdig‘i: {confirmations}/2"
    else:
        bias = "aniq BUY/SELL ustunligi yo‘q"
        if strategy:
            if "Yo‘nalish: BUY" in strategy:
                bias = "24h yo‘nalish: BUY"
            elif "Yo‘nalish: SELL" in strategy:
                bias = "24h yo‘nalish: SELL"
            elif "Yo‘nalish: NEUTRAL" in strategy:
                bias = "24h yo‘nalish: NEUTRAL"
        status = f"📊 {bias} | entry tasdig‘i yo‘q"
    parts = ["🥇 XAU/USD | 5m tahlil", status]
    if timeframe:
        parts.append(timeframe)
    if confidence:
        parts.append(confidence)
    if reason:
        parts.append("Sabab: " + reason[:180])
    return "\n".join(parts)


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
        await message.answer(
            "🥇 BEK GOLD AI MONITORING YOQILDI\n\n"
            "Bozor: XAU/USD (faqat Gold)\n"
            "Kuzatuv: 24/7, yopilgan 5m shamlar bo‘yicha\n"
            "Tekshiruv: 24 soatlik strategiyalar + 4h/1h/15m/5m tasdiqlari\n"
            "Signal: kamida 4 ta mustaqil dalil, entry tasdig‘i va OpenAI reviewer roziligi bilan.\n\n"
            "Faqat kuchli BUY/SELL tasdiqlansa signal keladi. Har yangi yopilgan 5m shamda qisqa bozor tahlili yuboriladi.\n"
            "To‘xtatish: /stop",
            reply_markup=ReplyKeyboardRemove(),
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
            await message.answer("Gold monitoring faol. To‘xtatish: /stop")

    return dp


async def _auto_scan_loop(bot: Bot, scanner: Scanner, store: SignalStore):
    # Count confirmations only when a NEW closed 5m candle has arrived.
    pending: dict[tuple[str, str], tuple[str, int, str]] = {}
    last_alert_direction: dict[tuple[str, str], str] = {}
    wait_scans_after_alert: dict[tuple[str, str], int] = {}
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
                        pending.pop(key, None)
                        if key in last_alert_direction:
                            wait_scans_after_alert[key] = wait_scans_after_alert.get(key, 0) + 1
                            if wait_scans_after_alert[key] >= 2:
                                last_alert_direction.pop(key, None)
                                wait_scans_after_alert.pop(key, None)
                        await bot.send_message(chat_id, _brief_market_update(result))
                        continue

                    # The scanner itself requires at least four distinct strategy
                    # families; retain this defensive check before notifying.
                    reasons = getattr(scanner, "last_signal_reasons", [])
                    if len(reasons) < 4:
                        log.warning("Gold candidate suppressed: only %s independent reasons", len(reasons))
                        pending.pop(key, None)
                        continue

                    wait_scans_after_alert[key] = 0
                    old_direction, count, _ = pending.get(key, (None, 0, ""))
                    count = count + 1 if old_direction == direction else 1
                    pending[key] = (direction, count, candle_stamp)
                    if count < 2:
                        await bot.send_message(chat_id, _brief_market_update(result, direction, count))
                        continue
                    if direction == last_alert_direction.get(key):
                        continue

                    alert = (
                        "🔔 BEK GOLD AI — TASDIQLANGAN SIGNAL\n\n"
                        + result
                        + "\n\nTasdiq: ikki xil yopilgan 5m sham + kamida 4 ta strategiya dalili + OpenAI."
                    )
                    try:
                        await bot.send_message(chat_id, alert[:4090])
                        if scanner.last_chart:
                            from aiogram.types import BufferedInputFile
                            await bot.send_photo(
                                chat_id,
                                BufferedInputFile(
                                    scanner.last_chart,
                                    filename="XAU_USD_5m_confirmed.png",
                                ),
                                caption="🥇 XAU/USD — tasdiqlangan Gold setup",
                            )
                    except Exception:
                        log.exception("Could not send Gold alert to owner chat %s", chat_id)

                    try:
                        sms_lines = [
                            line for line in result.splitlines()
                            if line.startswith(("🟢 BUY", "🔴 SELL", "SL:", "TP:", "Sabab:"))
                        ]
                        sms_text = "BEK GOLD AI | " + " | ".join(sms_lines) + " | 2 closed-candle confirmations"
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

                    last_alert_direction[key] = direction
                    pending.pop(key, None)
                except Exception:
                    # Do not send noisy WAIT/error messages; retain details in logs.
                    log.exception("Gold scheduled scan failed")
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
