"""
💤 Сплячі клани (24.11.2026): 30 днів тиші → попередження з «✋ Ми тут», ще 7 → авто-пауза; повідомлення, команда
чи «✋» знімають АВТОпаузу, паузу власника — ні; перший відлік — не раніше ніж за 3 дні після запуску.
"""
import os
import sys
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import templates_db  # noqa: E402

templates_db.set_read_only(True)
from clan_bot import clan_pause  # noqa: E402
from clan_bot import clan_sleep as S  # noqa: E402

DAY = 86400
T0 = int(__import__("time").time()) - 5 * DAY   # «✋» ставить справжній час — він має бути після попередження


class Bot:
    def __init__(self):
        self.sent, self.answers = [], []

    def send_message(self, chat, text, **kw):
        if str(chat) == "-404":
            raise Exception("chat not found")
        self.sent.append((int(chat), text))

    def answer_callback_query(self, cid, text=None, **kw):
        self.answers.append(text)

    def edit_message_reply_markup(self, *a, **k):
        pass


db = {"clans": {
    "OLD": {"name": "Old", "main_chat_id": -1, "log_chat_id": -2, "connected_by": 77, "last_cmd_ts": T0 - 60 * DAY},
    "LIVE": {"name": "Live", "main_chat_id": -3, "last_cmd_ts": T0 - 60 * DAY},
    "DEAD": {"name": "Dead", "main_chat_id": -404, "last_cmd_ts": T0 - 90 * DAY},
    "OWN": {"name": "Own", "main_chat_id": -5, "paused": {"ts": T0 - 90 * DAY, "by": 1, "reason": "abuse"}},
}}
# клани з модулем pause шукаються в templates_db.db — підмінимо його нашим
clan_pause.db = db
bot = Bot()
saves = []
save = lambda d: saves.append(1)  # noqa: E731

assert S.run(bot, db, save, 1, now=T0) == 0 and db[S.SINCE] == T0, "перший запуск лише ставить відлік"
assert S.plan(db, T0 + 2 * DAY) == [], "пільга: перші 3 дні — нікого"
S.touch(db["clans"]["LIVE"], now=T0 + DAY)          # у чаті Live пишуть
now = T0 + 3 * DAY + 60
assert sorted(S.plan(db, now)) == [("DEAD", "warn"), ("OLD", "warn")], S.plan(db, now)
S.run(bot, db, save, 1, now=now)
assert sorted(c for c, _t in bot.sent) == [-2, 77], "чат соруків і лідер; мертвий чат не валить прохід"
assert db["clans"]["OLD"]["sleep_warn_ts"] == now and "OWN" not in [t for t, _a in S.plan(db, now)]

# Old відповів «✋ Ми тут»
call = SimpleNamespace(id="1", data="slp_ok:OLD", from_user=SimpleNamespace(id=77),
                       message=SimpleNamespace(chat=SimpleNamespace(id=-2), message_id=5))
S.on_alive(bot, db, save, call)
assert "sleep_warn_ts" not in db["clans"]["OLD"] and bot.answers[-1].startswith("👍")

later = now + 7 * DAY + 60
assert S.plan(db, later) == [("DEAD", "pause")], S.plan(db, later)
bot.sent.clear()
S.run(bot, db, save, 1, now=later)
p = db["clans"]["DEAD"]["paused"]
assert p["auto"] and p["by"] == 0 and p["reason"] == "inactive" and "sleep_warn_ts" not in db["clans"]["DEAD"]
assert bot.sent and bot.sent[0][0] == 1 and "Dead" in bot.sent[0][1], "власнику — список"
assert S.plan(db, later + DAY) == [], "на паузі не попереджаємо вдруге"

# повідомлення в чаті знімає авто-паузу, а паузу власника — ні
assert S.touch(db["clans"]["DEAD"], now=later + 2 * DAY) and "paused" not in db["clans"]["DEAD"]
assert not S.touch(db["clans"]["OWN"], now=later) and db["clans"]["OWN"]["paused"]["reason"] == "abuse"
print("сплячі клани: попередження, авто-пауза, пробудження — ok")
