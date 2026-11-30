"""Перевірка підпису Telegram initData — https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app"""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

MAX_AUTH_AGE_SEC = 24 * 3600


def validate_init_data(init_data: str, bot_token: str) -> dict | None:
    """Повертає розпарсені поля initData, якщо підпис справжній і не прострочений; інакше None."""
    if not init_data or not bot_token:
        return None

    pairs = dict(parse_qsl(init_data, strict_parsing=True))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        return None

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))

    # Алгоритм Telegram: секретний ключ = HMAC_SHA256(key="WebAppData", msg=bot_token)
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        return None

    try:
        auth_date = int(pairs.get("auth_date", 0))
    except ValueError:
        return None
    if time.time() - auth_date > MAX_AUTH_AGE_SEC:
        return None

    if "user" in pairs:
        pairs["user"] = json.loads(pairs["user"])

    return pairs
