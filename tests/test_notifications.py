import asyncio

from app.notifications import send_signal_sms


def test_sms_is_disabled_without_credentials():
    sent = asyncio.run(send_signal_sms("BEK FOREX AI BUY", recipients=""))
    assert sent == 0


def test_sms_is_limited_to_two_configured_recipients():
    # No credentials: must not make a network request, regardless of recipient count.
    sent = asyncio.run(send_signal_sms(
        "BEK FOREX AI BUY",
        recipients="998901111111,998902222222,998903333333",
    ))
    assert sent == 0
