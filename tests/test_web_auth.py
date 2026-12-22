import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from fastapi import HTTPException

from app.web import validate_telegram_init_data


def signed_init_data(token="123:bot-token", auth_date=None, user_id=42):
    fields = {
        "auth_date": str(auth_date or int(time.time())),
        "query_id": "test-query",
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_valid_telegram_init_data_returns_user():
    data = signed_init_data()
    user = validate_telegram_init_data(data, "123:bot-token")
    assert user["id"] == 42


def test_tampered_telegram_init_data_is_rejected():
    data = signed_init_data().replace("first_name", "last_name")
    with pytest.raises(HTTPException) as error:
        validate_telegram_init_data(data, "123:bot-token")
    assert error.value.status_code == 401


def test_expired_telegram_init_data_is_rejected():
    data = signed_init_data(auth_date=int(time.time()) - 90000)
    with pytest.raises(HTTPException) as error:
        validate_telegram_init_data(data, "123:bot-token")
    assert error.value.status_code == 401
