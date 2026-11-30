"""Перевірка, що підпис справді сходиться — і що порожній токен не проходить."""
import hashlib
import hmac
import json
import sys
import time
from urllib.parse import urlencode

sys.path.insert(0, ".")
from miniapp.telegram_auth import validate_init_data

TOKEN = "123456:TEST-TOKEN-not-a-real-one"


def sign(fields, token=TOKEN):
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    h = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": h})


user = json.dumps({"id": 555, "first_name": "Андрій"}, separators=(",", ":"))
base = {"auth_date": str(int(time.time())), "user": user, "chat_instance": "-99"}

ok = validate_init_data(sign(base), TOKEN)
assert ok and ok["user"]["id"] == 555, "справжній підпис має проходити"

# те, що ламалось у проді: токен порожній -> None, і симптом такий самий,
# як у підробленого підпису. Саме тому в app.py тепер окрема перевірка.
assert validate_init_data(sign(base), "") is None, "порожній токен не має проходити"
assert validate_init_data(sign(base), "інший:токен") is None, "чужий токен"

# Main App додає до initData ще й start_param — підпис має лишитись чинним.
withparam = dict(base, start_param="-1001234567890")
got = validate_init_data(sign(withparam), TOKEN)
assert got and got["start_param"] == "-1001234567890", "start_param від Main App"

# Bot API 7.10+ кладе поле signature; воно входить у рядок перевірки.
withsig = dict(withparam, signature="AbCdEf")
assert validate_init_data(sign(withsig), TOKEN), "поле signature не має ламати перевірку"

old = dict(base, auth_date=str(int(time.time()) - 48 * 3600))
assert validate_init_data(sign(old), TOKEN) is None, "прострочене має відсіюватись"

print("усі перевірки підпису пройдено")
