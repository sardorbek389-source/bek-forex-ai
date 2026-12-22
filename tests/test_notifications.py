import asyncio

from app.notifications import send_signal_sms


def test_sms_is_disabled_without_credentials():
    sent = asyncio.run(send_signal_sms(
        "BEK FOREX AI BUY",
        account_sid="",
        auth_token="",
        from_number="",
        recipients="",
    ))
    assert sent == 0
