"""Підпис у чаті = нік у грі (clan_bot/member_tags.py, 02.10.2026).

Стережемо погоджене з користувачем (варіант 2 + уточнення):
- без права «Керувати тегами» бот нічого не чіпає;
- підпису немає — ставить нік; ручний — не чіпає, ДОКИ гравець не змінить нік у грі;
- нік той самий — жодного запиту до Telegram;
- відв'язали / вийшов — прибирає лише свій підпис; адмінів пропускає;
- нік чиститься від емодзі, як це робили соруки.
Мережу підміняємо в apihelper._make_request — sync_clan іде справжнім шляхом.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

BOT = 999
CHAT = -100
members = {}          # uid → {"status", "tag"}
calls = []
rights = {"ok": True}


def fake(token, method_name, method="get", params=None, files=None):
    params = dict(params or {})
    calls.append((method_name, params))
    uid = int(params.get("user_id") or 0)
    if method_name == "getMe":
        return {"id": BOT, "is_bot": True, "first_name": "B", "username": "b"}
    if method_name == "getChatMember":
        if uid == BOT:
            return {"status": "administrator", "can_manage_tags": rights["ok"], "user": {"id": BOT}}
        m = members.get(uid) or {"status": "left"}
        return dict(m, user={"id": uid})
    if method_name == "setChatMemberTag":
        members[uid]["tag"] = params["tag"]
        return True
    return True


apihelper._make_request = fake

from clan_bot import member_tags as mt  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

assert mt.clean("❤️☢️Sergo☢️❤️") == "Sergo", mt.clean("❤️☢️Sergo☢️❤️")
assert mt.clean("  Арі  сточка ") == "Арі сточка"
assert len(mt.clean("x" * 40)) == mt.MAX_LEN

db["players"] = {
    "A": {"name": "Alpha", "telegram_user_id": 1, "in_clan": True, "clan_tag": "CLAN"},
    "B": {"name": "Bravo", "telegram_user_id": 2, "in_clan": True, "clan_tag": "CLAN"},
    "C": {"name": "Boss", "telegram_user_id": 3, "in_clan": True, "clan_tag": "CLAN"},
    "D": {"name": "Other", "telegram_user_id": 4, "in_clan": True, "clan_tag": "ELSE"},
}
members.update({1: {"status": "member"}, 2: {"status": "member", "tag": "Брат"},
                3: {"status": "administrator"}, 4: {"status": "member"}})
conf = {"tag": "#CLAN", "main_chat_id": CHAT}
db.pop(mt.STORE, None)
import clan_bot.templates_db as tdb  # noqa: E402
tdb_saves = []
mt_save = lambda d: tdb_saves.append(1)  # noqa: E731
tdb.save_db = mt_save


def sets():
    return [(p["user_id"], p["tag"]) for m, p in calls if m == "setChatMemberTag"]


# --- без права — нічого ---------------------------------------------------------------------------
rights["ok"] = False
assert mt.sync_clan(conf) == 0 and not sets()
mt._rights.clear()
rights["ok"] = True

# --- перший прохід: порожньому ставимо, ручний і адміна не чіпаємо, чужий клан поза грою ------------
assert mt.sync_clan(conf) == 1, sets()
assert sets() == [(1, "Alpha")], sets()
assert members[2]["tag"] == "Брат" and "tag" not in members[3]
assert "4" not in db[mt.STORE][str(CHAT)]
assert tdb_saves, "стан змінився — базу збережено"

# --- той самий нік — жодного запиту про учасників ---------------------------------------------------
calls.clear()
tdb_saves.clear()
assert mt.sync_clan(conf) == 0
assert not [c for c in calls if c[0] != "getMe" and int(c[1].get("user_id") or 0) != BOT], calls
assert not tdb_saves, "нічого не змінилось — базу не переписуємо"

# --- гравець змінив нік: ручний підпис оновлюємо теж --------------------------------------------------
db["players"]["B"]["name"] = "Bravo2"
db["players"]["A"]["name"] = "Alpha2"
calls.clear()
assert mt.sync_clan(conf) == 2
assert members[2]["tag"] == "Bravo2" and members[1]["tag"] == "Alpha2"

# --- відв'язали обох: прибираємо лише свої підписи ---------------------------------------------------
members[2]["tag"] = "Ручний"               # сорук знову поставив свій — уже не наш
db["players"]["A"]["telegram_user_id"] = None
db["players"]["B"]["in_clan"] = False
calls.clear()
assert mt.sync_clan(conf) == 1
assert members[1]["tag"] == "" and members[2]["tag"] == "Ручний"
assert set(db[mt.STORE][str(CHAT)]) == {"3"}

# --- підпис, що вже збігався з ніком (поставив сорук), при відв'язці лишається --------------------------
db["players"]["E"] = {"name": "Echo", "telegram_user_id": 5, "in_clan": True, "clan_tag": "CLAN"}
members[5] = {"status": "member", "tag": "Echo"}
calls.clear()
assert mt.sync_clan(conf) == 0 and not sets()
db["players"]["E"]["in_clan"] = False
assert mt.sync_clan(conf) == 0 and members[5]["tag"] == "Echo"

# --- задовгий підпис Telegram відкинув — пробуємо коротшим --------------------------------------------
tries = []


def picky(method, params):
    if method == "setChatMemberTag":
        tries.append(params["tag"])
        if len(params["tag"]) > 12:
            raise RuntimeError("TAG_TOO_LONG")
    return True


assert mt._set(picky, CHAT, 7, "Abcdefghijklmnop") == "Abcdefghijkl" and len(tries) == 2

src = open(os.path.join(ROOT, "clan_bot", "sync_cw.py"), encoding="utf-8").read()
assert "member_tags.sync_clan(conf, report=tag_report)" in src
print("підписи в чаті = нік у грі: ok")

# --- звіт по кожному: поставлено (з ніком) і прибрано ------------------------------------------------
db["players"]["F"] = {"name": "Fox", "telegram_user_id": 6, "in_clan": True, "clan_tag": "CLAN"}
members[6] = {"status": "member"}
rep = {}
mt.sync_clan(conf, report=rep)
assert rep[6] == ("set", "Fox", "Fox", ""), rep
db["players"]["F"]["in_clan"] = False
rep = {}
mt.sync_clan(conf, report=rep)
assert rep[6] == ("removed", "Fox", "Fox"), rep
print("звіт підписів: ok")

# --- два акаунти в одному клані: підпис за найсильнішим (CL, далі кубки), а не за першим тегом ---------
twin_db = {"players": {
    "A1": {"name": "Слабкий", "telegram_user_id": 50, "in_clan": True, "clan_tag": "CLAN", "collection_level": 900},
    "B2": {"name": "Основний", "telegram_user_id": 50, "in_clan": True, "clan_tag": "CLAN", "collection_level": 2300},
    "C3": {"name": "Рівний", "telegram_user_id": 51, "in_clan": True, "clan_tag": "CLAN", "collection_level": 100,
           "trophies": 5},
    "D4": {"name": "Кубки", "telegram_user_id": 51, "in_clan": True, "clan_tag": "CLAN", "collection_level": 100,
           "trophies": 9},
}}
w = mt.wanted_for_clan(twin_db, "#CLAN")
assert {u: v["nick"] for u, v in w.items()} == {50: "Основний", 51: "Кубки"}, w
assert w[50]["acc"] == "B2" and w[50]["here"] == {"A1", "B2"} and w[50]["names"]["A1"] == "Слабкий", w
print("два акаунти — найсильніший: ok")

# --- ІНШИЙ акаунт ≠ зміна ніку (02.10.2026, KARAYA/танкист у Clash_UA) --------------------------------------
CH2 = -200
mt._rights.clear()
members.clear()
members[60] = {"status": "member", "tag": "танкист"}           # ручний підпис сорука
tdb_saves.clear()


def run(players):
    rep = {}
    mt.reconcile(db, lambda m, p: fake("t", m, params=p), CH2, BOT, mt.wanted_for_clan({"players": players}, "CLAN"),
                 report=rep)
    return rep


pl = {"TANK": {"name": "танкист", "telegram_user_id": 60, "in_clan": True, "clan_tag": "CLAN", "collection_level": 1876}}
run(pl)
assert members[60]["tag"] == "танкист"
pl["KAR"] = {"name": "KARAYA", "telegram_user_id": 60, "in_clan": True, "clan_tag": "CLAN", "collection_level": 2066}
rep = run(pl)                                                   # повернувся сильніший акаунт тієї ж людини
assert members[60]["tag"] == "танкист" and rep[60][0] == "manual", (members[60], rep)
pl["KAR"]["name"] = "KARAYA2"                                   # а тепер САМ KARAYA змінив нік — оновлюємо
rep = run(pl)
assert members[60]["tag"] == "KARAYA2" and rep[60][0] == "set", (members[60], rep)

# Свій підпис за акаунтом, що ПІШОВ із клану, — переходить на той, що лишився; ручний — ні.
members[61] = {"status": "member"}
pl2 = {"OLD": {"name": "Старий", "telegram_user_id": 61, "in_clan": True, "clan_tag": "CLAN", "collection_level": 3000},
       "NEW": {"name": "Новий", "telegram_user_id": 61, "in_clan": True, "clan_tag": "CLAN", "collection_level": 100}}
run(pl2)
assert members[61]["tag"] == "Старий"                          # поставив бот (підпису не було)
pl2["OLD"]["in_clan"] = False
run(pl2)
assert members[61]["tag"] == "Новий", members[61]
members[62] = {"status": "member", "tag": "Ручний"}
pl3 = {"O": {"name": "Ручний", "telegram_user_id": 62, "in_clan": True, "clan_tag": "CLAN", "collection_level": 3000},
       "N": {"name": "Інший", "telegram_user_id": 62, "in_clan": True, "clan_tag": "CLAN", "collection_level": 100}}
run(pl3)
pl3["O"]["in_clan"] = False
run(pl3)
assert members[62]["tag"] == "Ручний", "ручний підпис другий акаунт не переписує"

# Старий запис без тегу акаунта (до цієї правки): нік той самий — лише дописуємо тег, без запиту.
run(pl)
db[mt.STORE][str(CH2)]["60"].pop("acc", None)
calls.clear()
run(pl)
assert db[mt.STORE][str(CH2)]["60"]["acc"] == "KAR" and not [c for c in calls if c[0] == "setChatMemberTag"]
print("інший акаунт — не зміна ніку: ok")

# --- приймальня: хто сам кинув свій тег — мовчки підпис = нік (05.10.2026) ----------------------------------
REC = -300
mt._rights.clear()
rights["ok"] = True
members[80] = {"status": "member"}
assert mt.tag_from_tag_post(db, lambda m, p: fake("t", m, params=p), REC, BOT, 80, "❤️Новачок❤️", "N1") == "Новачок"
assert members[80]["tag"] == "Новачок" and db[mt.STORE][str(REC)]["80"]["bot"] == "Новачок"
# кинув інший тег — свій підпис оновлюємо
assert mt.tag_from_tag_post(db, lambda m, p: fake("t", m, params=p), REC, BOT, 80, "Інший", "N2") == "Інший"
# ручний — не чіпаємо
members[81] = {"status": "member", "tag": "Ручний"}
assert mt.tag_from_tag_post(db, lambda m, p: fake("t", m, params=p), REC, BOT, 81, "Нік", "N3") is None
assert members[81]["tag"] == "Ручний"
# адмін — пропускаємо
members[82] = {"status": "administrator"}
assert mt.tag_from_tag_post(db, lambda m, p: fake("t", m, params=p), REC, BOT, 82, "Нік", "N4") is None
# без права «Керувати тегами» — нічого
mt._rights.clear()
rights["ok"] = False
members[83] = {"status": "member"}
assert mt.tag_from_tag_post(db, lambda m, p: fake("t", m, params=p), REC, BOT, 83, "Нік", "N5") is None
assert "tag" not in members[83]
rights["ok"] = True
mt._rights.clear()
hm_src = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
i = hm_src.index("member_tags.reception_tag(message, pdata[\"name\"], player_tag)")
guard = hm_src[i - 600:i]
assert "not is_admin(_u.id, message.chat.id)" in guard and "sender_chat" in guard, "лише автор тега, не сорук і не анонім"
print("приймальня: підпис за кинутим тегом — ok")
