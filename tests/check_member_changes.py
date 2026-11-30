"""Зміни в гравцях для соруків (clan_bot/member_changes.py, 02.10.2026).

Стережемо:
- новий нік у грі → «✏️ Старий → Новий» і що сталося з підписом (оновлено / немає права / не прив'язаний…);
- повернення → коли вийшов САМЕ з цього клану, чи збереглась прив'язка, під яким ніком грав;
- @username мовчунів перепитуємо порціями, кожного не частіше ніж раз на 2 години.
Мережу підміняємо в apihelper._make_request.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

usernames = {1: "new_one", 2: "same", 3: None}
calls, sent = [], []


def fake(token, method_name, method="get", params=None, files=None):
    params = dict(params or {})
    calls.append((method_name, params))
    if method_name == "getChatMember":
        uid = int(params["user_id"])
        if uid == 4:
            return {"status": "left", "user": {"id": 4}}
        u = {"id": uid, "is_bot": False, "first_name": "U"}
        if usernames.get(uid):
            u["username"] = usernames[uid]
        return {"status": "member", "user": u}
    if method_name == "sendMessage":
        sent.append(params)
        return {"message_id": len(sent), "date": 0, "chat": {"id": int(params["chat_id"]), "type": "supergroup"}}
    return True


apihelper._make_request = fake

from clan_bot import handlers_messages  # noqa: E402,F401 — як у боті: завантажений до першої перевірки
from clan_bot import member_changes as mc  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402
import clan_bot.templates_db as tdb  # noqa: E402

tdb.save_db = lambda d: None

# --- новий нік: рядок про підпис на кожен випадок --------------------------------------------------
rows = [("AAA", "Old<1>", "New", 10), ("BBB", "X", "Y", None), ("CCC", "P", "Q", 11)]
t = mc.rename_text("uk", rows, {10: ("set", "New"), 11: ("admin", "")})
assert "Old&lt;1&gt;" in t and "<b>New</b>" in t and "royaleapi.com/player/AAA" in t, t
assert "підпис у чаті оновлено: «New»" in t
assert "не прив'язаний" in t and "адмін групи" in t
t = mc.rename_text("uk", rows[:1], {"no_rights": True})
assert "немає права «Керувати тегами»" in t, t
assert "new in-game name" in mc.rename_text("en", rows[:1], {})

# --- повернення ------------------------------------------------------------------------------------------
DAY = 86400
evs = [{"tag": "T", "clan_tag": "CLAN", "type": "leave", "ts": 100 * DAY},
       {"tag": "T", "clan_tag": "OTHER", "type": "leave", "ts": 110 * DAY},     # з іншого клану — не рахуємо
       {"tag": "U", "clan_tag": "CLAN", "type": "leave", "ts": 111 * DAY}]
assert mc.return_info("#CLAN", "T", 112 * DAY, evs) == (12, 100 * DAY)
assert mc.return_info("CLAN", "Z", 112 * DAY, evs) is None
lines = mc.return_lines("uk", (12, 100 * DAY), {"telegram_user_id": 5, "tg": "@pl", "name": "OldNick"}, "NewNick")
assert lines[0].startswith("📅 Вийшов") and "12 дн. тому" in lines[0], lines
assert "Прив'язка збереглась: @pl" in lines[1] and "Тоді грав як OldNick" in lines[2], lines
lines = mc.return_lines("uk", (0, 100 * DAY), {"name": "Same"}, "Same")
assert "сьогодні" in lines[0] and "Без прив'язки" in lines[1] and len(lines) == 2, lines

# --- @username: порції, раз на 2 години ------------------------------------------------------------------
db["clans"] = {"CLAN": {"tag": "#CLAN", "main_chat_id": -5, "log_chat_id": -6, "name": "C"}}
db["players"] = {
    "A": {"name": "A", "telegram_user_id": 1, "tg": "@old_one", "in_clan": True, "clan_tag": "CLAN"},
    "B": {"name": "B", "telegram_user_id": 2, "tg": "@Same", "in_clan": True, "clan_tag": "CLAN"},
    "C": {"name": "C", "telegram_user_id": 3, "tg": "@gone", "in_clan": True, "clan_tag": "CLAN"},
    "D": {"name": "D", "telegram_user_id": 4, "tg": "@d", "in_clan": True, "clan_tag": "CLAN"},
    "E": {"name": "E", "telegram_user_id": 1, "tg": "@old_one", "in_clan": False, "clan_tag": "CLAN"},
}
mc._checked.clear()
T0 = 1_790_000_000
mc.SWEEP_BATCH = 3
assert mc.username_sweep(now=T0) == 2, db["players"]          # A змінив, C прибрав; B — той самий (регістр)
assert db["players"]["A"]["tg"] == "@new_one" and db["players"]["C"]["tg"] is None
assert db["players"]["D"]["tg"] == "@d", "вийшов із чату — не чіпаємо"
asked = [int(p["user_id"]) for m, p in calls if m == "getChatMember"]
assert len(asked) == 3 and len(set(asked)) == 3, asked             # порція — 3, людина з двома записами — раз
assert sent and int(sent[-1]["chat_id"]) == -6 and "@old_one → @new_one" in sent[-1]["text"], sent
calls.clear()
mc.username_sweep(now=T0 + 60)                                   # решта порції
assert [int(p["user_id"]) for m, p in calls if m == "getChatMember"] == [4], calls
calls.clear()
mc.username_sweep(now=T0 + 120)
assert not calls, "усіх уже перепитали — до двох годин тиша"
mc.username_sweep(now=T0 + mc.SWEEP_EVERY_SEC + 1)
assert len([c for c in calls if c[0] == "getChatMember"]) == 3

# --- вбудовано в синхронізацію ---------------------------------------------------------------------------
src = open(os.path.join(ROOT, "clan_bot", "sync_cw.py"), encoding="utf-8").read()
assert "member_changes.send_renames(bot, conf, renames, tag_report)" in src
assert "member_changes.username_sweep()" in src
assert "ПОВЕРНУВСЯ в" in src and "member_changes.return_info(clan_tag, tag, now_ts)" in src
assert "_PENDING_RENAMES.setdefault(" in src
print("зміни в гравцях для соруків: ok")

# --- бот сам поставив / прибрав підпис → рядок соруку (крім тих, про кого вже «✏️ новий нік») ----------
rep = {"no_rights": False, 7: ("set", "VITALIK", "★VITALIK★", ""), 8: ("removed", "Old", "OldNick"),
       9: ("same", "X"), 10: ("set", "New", "New", "Old")}
t = mc.tag_changes_text("uk", rep, skip={10})
assert "tg://user?id=7'>★VITALIK★</a> → «VITALIK»" in t and "(було" not in t, t
assert "прибрав «Old»" in t and "id=9" not in t and "id=10" not in t, t
assert mc.tag_changes_text("uk", {9: ("same", "X")}) == "" and mc.tag_changes_text("uk", {"no_rights": True}) == ""
assert "(було «Old»)" in mc.tag_changes_text("uk", rep)
assert "member_changes.send_tag_changes(bot, conf, tag_report," in src
print("підписи — соруку: ok")

# --- другий акаунт тієї ж людини: не «було», а пояснення, що акаунт змінився -----------------------------
pl = {"A": {"name": "暗影❤️lac0mbe", "telegram_user_id": 7, "in_clan": False},
      "B": {"name": "Shadow Wolf", "telegram_user_id": 7, "in_clan": True}}
t = mc.tag_changes_text("uk", {7: ("set", "Shadow Wolf", "Shadow Wolf", "暗影lac0mbe")}, players=pl)
assert "акаунт 暗影❤️lac0mbe вийшов із клану, лишився другий акаунт" in t and "(було" not in t, t
pl["A"]["telegram_user_id"] = 8
assert "(було «暗影lac0mbe»)" in mc.tag_changes_text("uk", {7: ("set", "Shadow Wolf", "Shadow Wolf", "暗影lac0mbe")},
                                                     players=pl)
print("другий акаунт: ok")

pl = {"A": {"name": "Konor", "telegram_user_id": 9, "in_clan": True},
      "B": {"name": "CUCUMBER", "telegram_user_id": 9, "in_clan": True}}
t = mc.tag_changes_text("uk", {9: ("set", "CUCUMBER", "CUCUMBER", "Konor")}, players=pl)
assert "два акаунти в клані, підпис — за сильнішим (було Konor" in t, t
print("два акаунти в клані — пояснення: ok")
