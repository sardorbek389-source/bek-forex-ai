"""SMS notifications via Eskiz (Uzbekistan) with optional Twilio fallback."""
import logging
import time

import httpx

log = logging.getLogger(__name__)
_ESKIZ_TOKEN = ""
_ESKIZ_TOKEN_EXPIRY = 0.0
ESKIZ_BASE = "https://notify.eskiz.uz/api"


async def _eskiz_token(email: str, password: str, client: httpx.AsyncClient, force: bool = False) -> str:
    global _ESKIZ_TOKEN, _ESKIZ_TOKEN_EXPIRY
    if not force and _ESKIZ_TOKEN and time.monotonic() < _ESKIZ_TOKEN_EXPIRY:
        return _ESKIZ_TOKEN
    response = await client.post(
        f"{ESKIZ_BASE}/auth/login",
        files={"email": (None, email), "password": (None, password)},
    )
    response.raise_for_status()
    payload = response.json()
    token = (payload.get("data") or {}).get("token") or payload.get("token")
    if not token:
        raise RuntimeError("Eskiz login javobida token topilmadi.")
    _ESKIZ_TOKEN = token
    _ESKIZ_TOKEN_EXPIRY = time.monotonic() + 25 * 24 * 60 * 60
    return token


async def _send_eskiz(message: str, *, email: str, password: str, sender: str, recipients: str) -> int:
    targets = [item.strip().lstrip("+") for item in recipients.split(",") if item.strip()][:2]
    if not (email and password and sender and targets):
        return 0
    sent = 0
    async with httpx.AsyncClient(timeout=25) as client:
        token = await _eskiz_token(email, password, client)
        for phone in targets:
            if not phone.isdigit():
                log.error("Skipping invalid Eskiz recipient; use digits only: %s", phone)
                continue
            response = await client.post(
                f"{ESKIZ_BASE}/message/sms/send",
                headers={"Authorization": f"Bearer {token}"},
                files={"mobile_phone": (None, phone), "message": (None, message[:600]), "from": (None, sender)},
            )
            if response.status_code == 401:
                token = await _eskiz_token(email, password, client, force=True)
                response = await client.post(
                    f"{ESKIZ_BASE}/message/sms/send",
                    headers={"Authorization": f"Bearer {token}"},
                    files={"mobile_phone": (None, phone), "message": (None, message[:600]), "from": (None, sender)},
                )
            response.raise_for_status()
            payload = response.json()
            if payload.get("status") in ("waiting", "success") or payload.get("id"):
                sent += 1
            else:
                log.error("Eskiz did not accept SMS: %s", payload)
    return sent


async def _send_twilio(message: str, *, account_sid: str, auth_token: str,
                       from_number: str, recipients: str) -> int:
    targets = [item.strip() for item in recipients.split(",") if item.strip()][:2]
    if not (account_sid and auth_token and from_number and targets):
        return 0
    url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
    sent = 0
    async with httpx.AsyncClient(timeout=20) as client:
        for target in targets:
            response = await client.post(
                url, data={"From": from_number, "To": target, "Body": message[:600]},
                auth=(account_sid, auth_token),
            )
            if response.is_success:
                sent += 1
            else:
                log.error("Twilio SMS failed (HTTP %s): %s", response.status_code, response.text[:300])
    return sent


async def send_signal_sms(
    message: str, *, recipients: str = "",
    eskiz_email: str = "", eskiz_password: str = "", eskiz_from: str = "4546",
    twilio_account_sid: str = "", twilio_auth_token: str = "", twilio_from_number: str = "",
) -> int:
    """Send only to the first two configured recipients; prefer the Uzbekistan SMS gateway."""
    if eskiz_email and eskiz_password:
        return await _send_eskiz(
            message, email=eskiz_email, password=eskiz_password,
            sender=eskiz_from, recipients=recipients,
        )
    return await _send_twilio(
        message, account_sid=twilio_account_sid, auth_token=twilio_auth_token,
        from_number=twilio_from_number, recipients=recipients,
    )
