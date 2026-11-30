"""🧹 Прибрати прийнятого новачка з приймальні (clan_bot/reception_clean.py, 07.10.2026).

Стережемо: «прийнятий» = акаунт у клані цієї приймальні + людина в основному чаті клану + досі в приймальні;
соруків не чіпаємо; хто вийшов — більше не перевіряємо; типово лише ПИТАЄМО соруків (кнопки), автомат —
перемикачем; «🧹 Прибрати» — бан із видаленням історії + розбан і видалення повідомлень бота; натиснути може лише
сорук; удруге не питаємо; засів бере прив'язаних гравців кланів приймальні.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import reception_clean as rc  # noqa: E402

REC, MAIN, STAFF = -1001, -2001, -3001
db = {"clans": {"FU": {"main_chat_id": MAIN, "log_chat_id": STAFF, "reception_chat_id": REC, "name": "Family"},
                "OTHER": {"main_chat_id": -9}},
      "players": {"P1": {"name": "Новачок", "in_clan": True, "clan_tag": "FU", "telegram_user_id": 11},
                  "P2": {"name": "Ще не в клані", "in_clan": False, "clan_tag": "", "telegram_user_id": 12},
                  "P3": {"name": "Чужий", "in_clan": True, "clan_tag": "OTHER", "telegram_user_id": 13}},
      "chat_admins": {}}
rc.reception_chats = lambda d: {str(REC): ["FU"]}            # вирізаємо reception.reception_chat (її стереже інший тест)

ST = {(REC, 11): "member", (MAIN, 11): "member", (REC, 12): "member", (MAIN, 12): "member", (REC, 13): "member"}
status = lambda c, u: ST.get((int(c), int(u)), "left")  # noqa: E731
rc._is_staff = lambda d, u, chats: int(u) == 99

assert rc.decide(db, 11, REC, status) == ("FU", dict(db["players"]["P1"], tag="P1"))
assert rc.decide(db, 12, REC, status) is None, "у грі не в клані — не прийнятий"
assert rc.decide(db, 13, REC, status) is None, "клан іншої приймальні"
ST[(MAIN, 11)] = "left"
assert rc.decide(db, 11, REC, status) is None, "у грі в клані, але не в чаті клану — ще не прийнятий"
ST[(MAIN, 11)] = "member"
rc.state(db)["seen"][str(REC)] = {"11": 1}
ST[(REC, 11)] = "left"
assert rc.decide(db, 11, REC, status) is None and "11" not in rc.state(db)["seen"][str(REC)], "вийшов — забули"
ST[(REC, 11)] = "member"
db["players"]["P9"] = {"name": "Сорук", "in_clan": True, "clan_tag": "FU", "telegram_user_id": 99}
ST[(REC, 99)] = ST[(MAIN, 99)] = "administrator"
assert rc.decide(db, 99, REC, status) is None, "адміна приймальні не чіпаємо"
ST[(REC, 99)] = "member"
assert rc.decide(db, 99, REC, status) is None, "сорука не чіпаємо"

# повідомлення бота — лише свіжі (48 год), не більше 10
rc.remember_msg(db, REC, 11, 500, now=1000)
rc.remember_msg(db, REC, 11, 501, now=1000 + 49 * 3600)
assert rc.state(db)["msgs"][str(REC)]["11"] == [[501, 1000 + 49 * 3600]]
rc.remember_msg(db, -555, 11, 1, now=1)
assert "-555" not in rc.state(db)["msgs"], "не приймальня — не пам'ятаємо"

# повідомлення САМОЇ людини (24.11.2026): revoke_messages їх не видаляє — бот пам'ятає номери й видаляє сам
rc.note_seen(db, REC, 11, now=10_000, msg_id=700)
rc.note_seen(db, REC, 11, now=10_000 + 49 * 3600, msg_id=701)
assert rc.state(db)["umsgs"][str(REC)]["11"] == [[701, 10_000 + 49 * 3600]], "лише свіжі"
rc.note_seen(db, REC, 11, now=10_000 + 49 * 3600, msg_id=702)
rc.note_seen(db, -555, 11, msg_id=1)
assert "-555" not in rc.state(db)["umsgs"]


class Bot:
    def __init__(self):
        self.log = []

    def get_chat_member(self, chat, uid):
        if uid == 777:
            return type("M", (), {"can_restrict_members": True, "status": "administrator"})()
        return type("M", (), {"status": ST.get((int(chat), int(uid)), "left")})()

    def get_me(self):
        return type("U", (), {"id": 777})()

    def ban_chat_member(self, chat, uid, revoke_messages=False):
        self.log.append(("ban", chat, uid, revoke_messages))

    def unban_chat_member(self, chat, uid, only_if_banned=False):
        self.log.append(("unban", chat, uid, only_if_banned))

    def delete_message(self, chat, mid):
        self.log.append(("del", chat, mid))

    def send_message(self, chat, text, **k):
        self.log.append(("send", chat, text, k.get("reply_markup")))

    def answer_callback_query(self, *a, **k):
        self.log.append(("answer",) + a)

    def edit_message_text(self, text, chat, mid, **k):
        self.log.append(("edit", chat, text))


import clan_bot.clan_api as ca  # noqa: E402

b = Bot()
assert rc.handle_one(b, db, REC, 11), "типово — питаємо"
sent = [x for x in b.log if x[0] == "send"]
assert sent and sent[0][1] == STAFF and "Прибрати з приймальні" in sent[0][2] and not any(x[0] == "ban" for x in b.log)
kb = sent[0][3].to_dict()["inline_keyboard"][0]
assert [x["callback_data"] for x in kb] == ["rcl_ok_1001_11", "rcl_no_1001_11"], kb
assert not rc.handle_one(b, db, REC, 11), "удруге не питаємо"


class Call:
    def __init__(self, uid, data):
        self.id, self.data = "c", data
        self.from_user = type("U", (), {"id": uid, "first_name": "Сорук"})()
        self.message = type("Msg", (), {"chat": type("C", (), {"id": STAFF})(), "message_id": 5,
                                        "html_text": "питання", "text": "питання"})()


saved = []
rc.on_callback(b, db, lambda d: saved.append(1), Call(5, "rcl_ok_1001_11"), lambda u, c: False)
assert not any(x[0] == "ban" for x in b.log), "не сорук — нічого"
rc.on_callback(b, db, lambda d: saved.append(1), Call(99, "rcl_ok_1001_11"), lambda u, c: True)
assert ("ban", REC, 11, True) in b.log and ("unban", REC, 11, True) in b.log, b.log
assert ("del", REC, 501) in b.log, "і повідомлення бота"
assert ("del", REC, 701) in b.log and ("del", REC, 702) in b.log, "і повідомлення самої людини"
assert "11" not in rc.state(db)["umsgs"][str(REC)]
assert rc.state(db)["asked"][f"{REC}|11"]["status"] == "done" and "Прибрано" in b.log[-1][2]
n = len(b.log)
rc.on_callback(b, db, lambda d: None, Call(99, "rcl_ok_1001_11"), lambda u, c: True)
assert not any(x[0] == "ban" for x in b.log[n:]), "удруге не банить"

# автомат — перемикачем
db["clans"]["FU"][rc.SETTING] = True
db["players"]["P4"] = {"name": "Другий", "in_clan": True, "clan_tag": "FU", "telegram_user_id": 14}
ST[(REC, 14)] = ST[(MAIN, 14)] = "member"
b2 = Bot()
assert rc.handle_one(b2, db, REC, 14)
assert ("ban", REC, 14, True) in b2.log and any(x[0] == "send" and "прибрав із приймальні" in x[2] for x in b2.log)

# засів: прив'язані гравці кланів цієї приймальні
db2 = {"clans": db["clans"], "players": {"A": {"in_clan": True, "clan_tag": "FU", "telegram_user_id": 21},
                                         "B": {"in_clan": True, "clan_tag": "OTHER", "telegram_user_id": 22}}}
rc.handle_one = lambda *a, **k: False
rc.run_cycle(Bot(), db2, lambda d: None, now=5000)
assert list(rc.state(db2)["seen"][str(REC)]) == ["21"] and rc.state(db2)["seeded"] == 5000

assert ca.SETTINGS_BOOL_DEFAULTS["reception_auto_clean"] is False, "типово — лише питати"
src = lambda f: open(os.path.join(ROOT, *f.split("/")), encoding="utf-8").read()  # noqa: E731
assert "msg_id=message.message_id" in src("clan_bot/handlers_messages.py"), "текст і медіа в приймальні — з номером"
assert "def reception_kick_line" in src("clan_bot/handlers_messages.py"), "службовий рядок «вилучає» — геть"
assert "schedule.every(30).minutes.do(_reception_clean_cycle)" in src("clan_bot/scheduler.py")
assert 'startswith("rcl_")' in src("clan_bot/handlers_messages.py")
assert "['reception_auto_clean', 'rc_clean', 'rc_clean_d']" in src("miniapp/static/index.html")
print("прибирання приймальні: ok")
