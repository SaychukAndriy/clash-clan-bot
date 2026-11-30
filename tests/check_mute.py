"""
🔇 Мут відповіддю (clan_bot/mute.py, 19.10.2026): «мут 10хв / 1г / 1д [причина]», «анмут»; адмінів групи Telegram
мутити не дає; сорука — лише нижчого за роллю; журнал у чат соруків; кнопка «🔊 Зняти» — лише соруку.
"""
import json
import os
import sys
import tempfile
from types import SimpleNamespace as NS

work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w", encoding="utf-8"))
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import mute as M  # noqa: E402

P = M.parse
assert P("мут 10хв") == ("mute", 600, None) and P("мут 1г") == ("mute", 3600, None)
assert P("мут 1д") == ("mute", 86400, None) and P("mute 2h spam") == ("mute", 7200, "spam")
assert P("мут") == ("mute", 600, None) and P("мут 30") == ("mute", 1800, None)
assert P("мут 3 дні флуд у чаті") == ("mute", 3 * 86400, "флуд у чаті")
assert P("мут 99д") == ("mute", 7 * 86400, None), "не довше 7 днів"
assert P("анмут") == ("unmute", None, None) and P("розмут") == ("unmute", None, None)
assert P("мутний тип") is None and P("привіт") is None and P("") is None
assert M.human(600) == "10 хв" and M.human(3600) == "1 год" and M.human(86400) == "1 дн."


class Bot:
    def __init__(self, status="member"):
        self.calls, self.status = [], status

    def get_chat_member(self, chat, uid):
        return NS(status=self.status)

    def get_chat(self, chat):
        return NS(permissions=None)

    def restrict_chat_member(self, chat, uid, until_date=None, permissions=None):
        self.calls.append(("restrict", uid, until_date, permissions.can_send_messages))

    def delete_message(self, chat, mid):
        self.calls.append(("delete", mid))

    def send_message(self, chat, text, **kw):
        self.calls.append(("send", chat, text))


import clan_bot.clan_api as ca  # noqa: E402

ca.send_temp_message = lambda chat, text, **kw: None
db = {"chat_admins": {"-100": {"owner": [1], "admin": [2, 3]}}}
from clan_bot import roles  # noqa: E402

roles.clan_chats = lambda dbx, chat: ["-100"]
conf = {"language": "uk", "log_chat_id": -200, "timezone": "UTC"}


def msg(actor, target, text="мут 1г спам"):
    return NS(chat=NS(id=-100), from_user=NS(id=actor, first_name=f"u{actor}"), message_id=77,
              reply_to_message=NS(from_user=NS(id=target, first_name=f"t{target}", is_bot=False, username=None)))


b = Bot()
out = M.handle(b, msg(2, 50), P("мут 1г спам"), db, owner_id=999, conf=conf)
assert "у муті на 1 год" in out and "спам" in out, out
assert ("delete", 77) in b.calls and any(c[0] == "restrict" and c[1] == 50 and c[3] is False for c in b.calls)
assert any(c[0] == "send" and c[1] == -200 and "замутив" in c[2] for c in b.calls), "журнал у чат соруків"
assert db["mute_log"][-1]["user"] == 50 and db["mute_log"][-1]["sec"] == 3600

b = Bot(status="administrator")
out = M.handle(b, msg(2, 51), P("мут"), db, 999, conf)
assert "адмін чату" in out and not any(c[0] == "restrict" for c in b.calls)

b = Bot()
out = M.handle(b, msg(2, 3), P("мут"), db, 999, conf)                       # admin мутить admin — ні
assert "такою ж або вищою" in out and not any(c[0] == "restrict" for c in b.calls)
b = Bot()
M.handle(b, msg(1, 3), P("мут"), db, 999, conf)                              # owner мутить admin — так
assert any(c[0] == "restrict" and c[1] == 3 for c in b.calls)

b = Bot()
out = M.handle(b, msg(2, 50), P("анмут"), db, 999, conf)
assert "знову може писати" in out
assert M.mute_count(db, -100, 50) == 0, "зняли одразу — у лік не йде"

# Лічильник мутів (20.10.2026): лік на клан, «уже 2-й мут», журнал з попередніми
db["bot_instances"] = {"-100": "#AAA", "-300": "#AAA"}
db["mute_counts"] = {}
b = Bot()
out = M.handle(b, msg(2, 60), P("мут 1г спам"), db, 999, conf)
assert "1-й мут цього гравця" in out, out
db["mute_counts"]["#AAA"]["60"][-1]["ts"] -= 86400          # минула доба — це вже не «помилка»
b = Bot()
m2 = msg(2, 60, "мут 1д")
m2.chat = NS(id=-300)                                         # інший чат того самого клану — той самий лік
out = M.handle(b, m2, P("мут 1д флуд"), db, 999, conf)
assert "Уже 2-й мут цього гравця" in out and M.mute_count(db, -100, 60) == 2, out
log = [c[2] for c in b.calls if c[0] == "send" and c[1] == -200][-1]
assert "2-й мут" in log and "Попередні:" in log and "спам" in log, log
db["mute_counts"]["#AAA"]["60"][-1]["ts"] -= 86400
b = Bot()
M.handle(b, msg(2, 60), P("анмут"), db, 999, conf)
assert M.mute_count(db, -100, 60) == 2, "зняли не одразу — порушення лишається"
assert M._count_undo(db, -100, 60) is False

# «🔊 Зняти»: сам замучений (із роллю в боті) — ні; сорук не старший за замученого — ні; owner — так
answers = []


class BotCb(Bot):
    def answer_callback_query(self, cid, text=None, show_alert=False):
        answers.append(text)

    def edit_message_text(self, *a, **kw):
        pass


def call(by, uid):
    return NS(id="c", data=f"{M.CB_UN}{uid}", from_user=NS(id=by, first_name="x"),
              message=NS(chat=NS(id=-100), message_id=5, html_text="🔇"))


b = BotCb()
M.on_unmute_button(b, call(3, 3), db, 999, conf)
assert "себе" in answers[-1] and not any(c[0] == "restrict" for c in b.calls)
M.on_unmute_button(b, call(2, 3), db, 999, conf)
assert "старшою" in answers[-1] and not any(c[0] == "restrict" for c in b.calls)
M.on_unmute_button(b, call(1, 3), db, 999, conf)
assert any(c[0] == "restrict" and c[1] == 3 for c in b.calls)

hm = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
assert "_mute.parse(text)" in hm and "is_admin(message.from_user.id, message.chat.id)" in hm
hc = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
assert 'startswith("mute_un_")' in hc
# /mutinfo (20.10.2026): довідка + «хто зараз у муті» й мути за 14 днів по клану; знятий достроково — не «зараз»
assert "мут 1г" in M.info_text("uk") and "Хто в муті" in M.info_keyboard("uk").keyboard[0][0].text
import time as _t  # noqa: E402

nowt = int(_t.time())
db["mute_log"] = [
    {"ts": nowt - 600, "chat": -100, "by": 1, "user": 70, "sec": 3600, "why": "флуд", "name": "Тарас"},
    {"ts": nowt - 3 * 86400, "chat": -300, "by": 1, "user": 71, "sec": 86400, "why": "", "name": "Ігор"},
    {"ts": nowt - 120, "chat": -100, "by": 1, "user": 72, "sec": 600, "why": "", "name": "Петро", "un": nowt - 60},
    {"ts": nowt - 60, "chat": -999, "by": 1, "user": 73, "sec": 3600, "why": "", "name": "Чужий"},
]
db["players"] = {"P71": {"name": "IgorGame", "telegram_user_id": 71}}
db["mute_counts"] = {"#AAA": {"71": [{"ts": 1}, {"ts": 2}]}}
txt = M.list_text(db, -100, conf, "uk", now=nowt)
cur, _, old = txt.partition("Мути за 14 днів")
assert "Тарас" in cur and "ще 50 хв" in cur and "флуд" in cur and "Петро" not in cur, txt
assert "IgorGame" in old and "усього мутів: 2" in old and "Петро" in old and "знято достроково" in old, txt
assert "Чужий" not in txt, "чужий клан не видно"
M._mark_lifted(db, -300, 70)          # інший чат того самого клану
assert "Тарас" not in M.list_text(db, -100, conf, "uk", now=nowt).partition("Мути за")[0]
hc2 = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
hm2 = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
assert 'BotCommand("mutinfo"' in hc2 and "'/mutinfo': mutinfo_cmd" in hm2 and 'call.data == "mute_list"' in hc2
# «мут 1г @нік» без відповіді (20.10.2026): id з users_cache / прив'язки / text_mention; невідомий нік — None + нік
class BotM(Bot):
    def get_chat_member(self, chat, uid):
        return NS(status="member", user=NS(id=uid, first_name=f"m{uid}", is_bot=False, username=None))


db["users_cache"] = {"vasya_k": 80}
db["players"]["PX"] = {"name": "Linked", "tg": "@Linked_One", "telegram_user_id": 81}


def tmsg(text, entities=None):
    return NS(chat=NS(id=-100), text=text, entities=entities, from_user=NS(id=2, first_name="u2"),
              message_id=90, reply_to_message=None)


bm = BotM()
who, rest, unk = M.mention_target(bm, tmsg("мут 1г @Vasya_K флуд"), db)
assert who.id == 80 and unk is None and M.parse(rest) == ("mute", 3600, "флуд"), (who, rest)
who, rest, unk = M.mention_target(bm, tmsg("мут @linked_one 1д"), db)
assert who.id == 81 and M.parse(rest) == ("mute", 86400, None), rest
who, rest, unk = M.mention_target(bm, tmsg("мут 1г @nobody_here"), db)
assert who is None and unk == "nobody_here"
t = "мут 🔥 1г Іван Петров спам"
off = len("мут 🔥 1г ".encode("utf-16-le")) // 2
who, rest, unk = M.mention_target(bm, tmsg(t, [NS(type="text_mention", offset=off, length=len("Іван Петров"),
                                                  user=NS(id=82, first_name="Іван", is_bot=False))]), db)
assert who.id == 82 and rest == "мут 🔥 1г  спам", rest
assert M.mention_target(bm, tmsg("мут 1г"), db) == (None, "мут 1г", None)
b = Bot()
out = M.handle(b, tmsg("мут 1г @vasya_k"), ("mute", 3600, None), db, 999, conf, target=NS(id=80, first_name="m80", is_bot=False, username=None))
assert "у муті на 1 год" in out and any(c[0] == "restrict" and c[1] == 80 for c in b.calls), out
print("check_mute: ok")
