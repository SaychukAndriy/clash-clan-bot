"""«📣 Тегнути всіх» під звітом пропусків КВ (30.09.2026).

Стережемо:
- звіт збирає теги тих, хто пропустив БЕЗ причини; з причиною — не тегаємо;
- тегаємо по 7 емодзі-згадок (як /all), людину з кількома акаунтами — один раз;
- без id, але з @ніком — окремим рядком; хто вийшов із чату — пропускаємо.
Мережу підміняємо в apihelper._make_request.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

sent = []
LEFT = {9}


def fake(token, method_name, method="get", params=None, files=None):
    params = dict(params or {})
    sent.append((method_name, params))
    if method_name == "getChatMember":
        uid = int(params["user_id"])
        return {"status": "left" if uid in LEFT else "member",
                "user": {"id": uid, "is_bot": False, "first_name": f"U{uid}"}}
    if method_name == "sendMessage":
        return {"message_id": len(sent), "date": 0, "chat": {"id": -1, "type": "supergroup"}}
    return True


apihelper._make_request = fake

from clan_bot import handlers_commands as hc  # noqa: E402
from clan_bot import sync_cw  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

players = db.setdefault("players", {})
for i in range(1, 11):                                   # 10 людей
    players[f"T{i}"] = {"name": f"P{i}", "telegram_user_id": 100 + i}
players["T1B"] = {"name": "P1 другий акаунт", "telegram_user_id": 101}   # та сама людина, що T1
players["T9"]["telegram_user_id"] = 9                    # вийшов із чату
players["TU"] = {"name": "Без id", "tg": "@nick_only"}

tags = {f"T{i}" for i in range(1, 11)} | {"T1B", "TU"}
n = hc.tag_players_by7(-1, tags, "uk", "⚠️ Пропуски")
msgs = [p for m, p in sent if m == "sendMessage"]
mentions = [len(__import__("json").loads(p.get("entities") or "[]")) for p in msgs]
assert mentions[:2] == [7, 2], mentions                  # 9 різних людей у чаті: 7 + 2
assert "@nick_only" in msgs[-1]["text"], msgs[-1]
assert n == 10, n
ids = [e["user"]["id"] for p in msgs for e in __import__("json").loads(p.get("entities") or "[]")]
assert ids.count(101) == 1 and 9 not in ids, ids

# --- збирання тегів зі звіту: без причини — так, з причиною — ні --------------------------------------
sync_cw.format_cw_excuse_miss_suffix = lambda tag, day, conf, clan: " · причина" if tag == "T2" else ""
sync_cw._cw_player_was_in_clan_on_day = lambda *a, **k: True


def report():
    return "\n".join(sync_cw._cw_format_day_miss_entries({"T1": 2, "T2": 0, "T3": 4}, None, 1, {}, "C"))


text, got = sync_cw.collect_missed_tags(report)
assert got == {"T1"}, got
assert "P1" in text and "P2" in text, "у самому звіті — усі, як і доти"
assert sync_cw.collect_missed_tags(lambda: "x")[1] == set()
assert getattr(sync_cw._miss_collect, "tags", None) is None, "збирання не протікає в наступні звіти"

src = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
assert src.count("reply_markup=_miss_tag_markup(missed,") == 2, "минулий тиждень і поточний"
assert 'call.data or "").startswith("cw_miss_tag:")' in src
assert "Шановні гравці, напишіть причину, чому ви пропустили колоди КВ!" in src
print("тегнути всіх із пропусками: ok")
