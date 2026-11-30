"""Цикл 4 тижні від підключення (clan_bot/support_cycle.py), 27.09.2026.

Стережемо (так хоче користувач):
- 3-й тиждень: тому, хто підключав, у приват «не забудь підтримати автора, напиши йому @…» — раз за
  цикл, удень, лише в приват (не дійшло — у чат НЕ пишемо), не кланам на паузі, не тим, хто вже підтримав;
- кінець 4-го тижня: власнику «клан "назва" підключений уже 4 тижні», далі 8, 12… — раз за цикл, удень;
- жодне з повідомлень не погрожує вимкненням.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w"))

from clan_bot import support_cycle as sc  # noqa: E402

DAY = sc.DAY
T0 = 1_790_000_000 - (1_790_000_000 % DAY)  # північ UTC — щоб дні циклу рахувались рівно
NOON = lambda conf: 14  # noqa: E731
NIGHT = lambda conf: 3  # noqa: E731


def fresh():
    return {"clans": {
        "AAA": {"tag": "AAA", "name": "Наш", "connected_ts": T0, "connected_by": 7, "log_chat_id": -100},
        "BBB": {"tag": "BBB", "name": "Пауза", "connected_ts": T0, "connected_by": 8, "paused": {"reason": "abuse"}},
        "OLD": {"tag": "OLD", "name": "Без дати"},
    }, "players": {"P1": {"telegram_user_id": 7, "tg": "@lead"}}}


db = fresh()
assert sc.cycle_of(db["clans"]["AAA"], T0 + 20 * DAY) == (0, 20)
assert sc.cycle_of(db["clans"]["AAA"], T0 + 30 * DAY) == (1, 2)
assert sc.cycle_of(db["clans"]["OLD"], T0) is None, "дата підключення невідома — не рахуємо"
assert sc.due_nudges(db, T0 + 20 * DAY, NOON) == [], "до 3-го тижня — тиша"
assert [t for t, _c, _n in sc.due_nudges(db, T0 + 21 * DAY, NOON)] == ["AAA"], "пауза й без дати — поза циклом"
assert sc.due_nudges(db, T0 + 21 * DAY, NIGHT) == [], "уночі не пишемо"
db["clans"]["AAA"]["support_nudge"] = 0
assert sc.due_nudges(db, T0 + 25 * DAY, NOON) == [], "удруге за цикл — ні"
assert [t for t, _c, n in sc.due_nudges(db, T0 + 50 * DAY, NOON)] == ["AAA"], "наступний цикл — знову"

db = fresh()
db["supporters"] = {"7": {"name": "@lead", "items": [{"ts": T0 + 10 * DAY, "stars": 50}]}}
assert sc.due_nudges(db, T0 + 22 * DAY, NOON) == [] and db["clans"]["AAA"]["support_nudge"] == 0, \
    "той, хто підключав, уже підтримав — не нагадуємо"

text = sc.nudge_text(fresh()["clans"]["AAA"], "uk", "@mc_ny")
assert "Не забудь підтримати автора бота — напиши йому: @mc_ny" in text and "3 тижні" in text
assert "підтримай автора або просто напиши" in text and "вимкн" not in text, "прохання, не погроза"
assert "безкоштовн" not in text, "без «безкоштовно» (власник 12.10.2026)"

# Власнику — «уже 4 тижні», раз за цикл, удень; і про клан на паузі теж.
db = fresh()
assert sc.due_owner_notes(db, T0 + 27 * DAY, 12) == [], "4 тижні ще не минули"
assert sorted(t for t, _c, _n in sc.due_owner_notes(db, T0 + 28 * DAY, 12)) == ["AAA", "BBB"]
assert sc.due_owner_notes(db, T0 + 28 * DAY, 2) == [], "уночі власника не будимо"
note = sc.owner_text(db, db["clans"]["AAA"], 1)
assert "Клан «<b>Наш</b>»" in note and "уже <b>4 тижні</b>" in note and "@lead" in note, note
assert "8 тижні" in sc.owner_text(db, db["clans"]["AAA"], 2)
assert "на паузі" in sc.owner_text(db, db["clans"]["BBB"], 1)


# --- розсилка з підставним ботом ------------------------------------------------------------------
class FakeBot:
    def __init__(self, fail_private=False):
        self.sent, self.fail_private = [], fail_private

    def send_message(self, chat, text, **kw):
        if self.fail_private and int(chat) == 7:
            raise RuntimeError("Forbidden: bot was blocked by the user")
        self.sent.append((chat, text))


from clan_bot import support  # noqa: E402
import clan_bot.logging_config as lc  # noqa: E402
from datetime import timezone as _tz  # noqa: E402

support.screen = lambda lang: ("", None)
lc._get_timezone = lambda name: _tz.utc
OWNER = 1
db = fresh()
b = FakeBot()
at = T0 + 21 * DAY + 14 * 3600
assert sc.run(b, db, lambda d: None, OWNER, now=at) == (1, 0) and b.sent[0][0] == 7
assert sc.run(b, db, lambda d: None, OWNER, now=at + 3600) == (0, 0), "удруге за цикл — ні"
db = fresh()
b = FakeBot(fail_private=True)
assert sc.run(b, db, lambda d: None, OWNER, now=at) == (0, 0) and b.sent == [], "не дійшло в приват — у чат не пишемо"
db = fresh()
b = FakeBot()
at4 = T0 + 28 * DAY + 12 * 3600
_n, noted = sc.run(b, db, lambda d: None, OWNER, now=at4)
assert noted == 2 and all(c == OWNER for c, _t in b.sent if "підключений" in _t)
assert sc.run(b, db, lambda d: None, OWNER, now=at4 + 3600)[1] == 0, "власнику — раз за цикл"

src = open(os.path.join(ROOT, "clan_bot/scheduler.py"), encoding="utf-8").read()
assert "schedule.every(1).hours.do(_support_cycle)" in src
print("цикл підтримки: ok")
