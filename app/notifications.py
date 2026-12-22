"""Optional Twilio SMS notifications for confirmed trading signals."""
import logging

import httpx

log = logging.getLogger(__name__)


async def send_signal_sms(
    message: str,
    *,
    account_sid: str = "",
    auth_token: str = "",
    from_number: str = "",
    recipients: str = "",
) -> int:
    """Send one SMS per configured recipient; return the successful send count.

    SMS is deliberately a no-op unless every credential and at least one
    recipient is configured. Callers should invoke this only after a new
    BUY/SELL signal has passed the scanner's confirmation filters.
    """
    targets = [item.strip() for item in recipients.split(",") if item.strip()][:2]
    if not (account_sid and auth_token and from_number and targets):
        return 0

    # Keep alerts short to reduce multi-segment SMS charges.
    body = message[:600]
    url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
    sent = 0
    async with httpx.AsyncClient(timeout=20) as client:
        for target in targets:
            response = await client.post(
                url,
                data={"From": from_number, "To": target, "Body": body},
                auth=(account_sid, auth_token),
            )
            if response.is_success:
                sent += 1
            else:
                log.error("Twilio SMS failed (HTTP %s): %s", response.status_code, response.text[:300])
    return sent
