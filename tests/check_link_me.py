"""
/link #ТЕГ @нік без id (24.11.2026): пошук id через Telegram (tg_resolve) і кнопка «🎮 Це я».

Кнопку може завершити лише власник того самого @юзернейму; чужий дотик нічого не змінює.
Пошук: без ключів вимкнений; стеля на добу; невдача кешується; FloodWait ставить паузу.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
from telebot import apihelper, types  # noqa: E402

from clan_bot import handlers_commands as hc  # noqa: E402
from clan_bot import tg_resolve as R  # noqa: E402
from clan_bot import templates_db  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

# Тест міняє players у пам'яті — на диск не пишемо (24.11.2026 перший варіант затер локальну копію бази).
templates_db.set_read_only(True)

calls = []


def fake(token, method_name, method="get", params=None, files=None):
    calls.append((method_name, params or {}))
    if method_name == "editMessageText":
        return {"message_id": 5, "chat": {"id": -100, "type": "supergroup"}, "date": 0, "text": "x"}
    return True


orig = apihelper._make_request
apihelper._make_request = fake
saved = {k: db.get(k) for k in ("players", "users_cache")}
try:
    db["players"] = {"ABC": {"name": "Nick", "tg": "@Yellow44444", "in_clan": True, "clan_tag": "X"}}
    db["users_cache"] = {}

    def press(uid, username):
        calls.clear()
        call = types.CallbackQuery.de_json(json.dumps({
            "id": "1", "chat_instance": "1", "data": "lnkme:ABC",
            "from": {"id": uid, "is_bot": False, "first_name": "A", "username": username},
            "message": {"message_id": 5, "date": 0, "chat": {"id": -100, "type": "supergroup"}, "text": "x"},
        }))
        hc.callback_link_me(call)
        return calls

    c = press(7, "someone")
    assert "telegram_user_id" not in db["players"]["ABC"], "чужий дотик не прив'язує"
    assert any(m == "answerCallbackQuery" and "@yellow44444" in str(p.get("text")) for m, p in c)

    c = press(42, "Yellow44444")
    assert db["players"]["ABC"]["telegram_user_id"] == 42
    assert db["users_cache"]["yellow44444"] == 42
    assert any(m == "editMessageText" and "Прив'язано повністю" in str(p.get("text")) for m, p in c)
finally:
    apihelper._make_request = orig
    for k, v in saved.items():
        db[k] = v

# --- tg_resolve без справжнього Telegram ---
os.environ.pop("TG_API_ID", None)
assert R.resolve("x") is None and not R.enabled(), "без ключів — вимкнено"

answers = {}


async def fake_resolve(uname):
    a = answers[uname]
    if isinstance(a, Exception):
        raise a
    return a


R.enabled = lambda: True
R._resolve = fake_resolve


class FloodWaitError(Exception):
    seconds = 30


class UsernameNotOccupiedError(Exception):
    pass


answers.update({"ok": 555, "none": UsernameNotOccupiedError("x"), "flood": FloodWaitError("x"), "botx": "bot"})
assert R.resolve("@OK", now=1000) == 555
assert R.resolve("none", now=1000) is None and "none" in R._state["neg"]
answers["none"] = 777
assert R.resolve("none", now=1000 + 60) is None, "невдача кешується на добу"
assert R.resolve("none", now=1000 + R.NEG_TTL_SEC + 1) == 777
assert R.resolve("botx", now=1000) == "bot"
assert R.resolve("flood", now=1000) is None and R._state["pause_until"] > 1000
assert R.resolve("ok", now=1010) is None, "під час паузи не питаємо"
R._state.update({"pause_until": 0, "day": "", "used": 0})
R._state["used"] = R.DAILY_CAP
R._state["day"] = "1970-01-01"
assert R.resolve("ok", now=2000) is None, "денна стеля"
d = {}
R.remember(d, "@Ab", 9)
R.remember(d, "x", "bot")
assert d == {"users_cache": {"ab": 9}}
print("«Це я» під /link @нік і пошук id через Telegram: ok")
