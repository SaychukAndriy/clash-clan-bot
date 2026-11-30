"""Нагадування лідеру через добу (clan_bot/setup_nudge.py), 17.09.2026.

Стережемо: вікно 24–72 год; один раз на клан; без пунктів — мовчимо, але позначку ставимо;
позначка ДО надсилання (збій не повторюється щогодини); текст з числами прив'язок; дві мови.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import setup_nudge as sn  # noqa: E402

H = 3600
NOW = 10_000_000
db = {"clans": {
    "NEW": {"name": "Новий", "connected_ts": NOW - 2 * H, "connected_by": 1, "main_chat_id": -1},
    "DAY": {"name": "Omega <x>", "connected_ts": NOW - 25 * H, "connected_by": 2, "main_chat_id": -2},
    "OK": {"name": "Готовий", "connected_ts": NOW - 30 * H, "connected_by": 3, "main_chat_id": -3},
    "OLD": {"name": "Старий", "connected_ts": NOW - 100 * H, "connected_by": 4, "main_chat_id": -4},
    "NOBY": {"name": "Без автора", "connected_ts": NOW - 25 * H},
}}
assert [t for t, _ in sn.due_clans(db, NOW)] == ["DAY", "OK"]


def status(db_, tag, conf):
    if tag == "OK":
        return {"items": []}
    return {"items": [{"id": "cw_hours"}, {"id": "linked", "n": 12, "of": 40}, {"id": "zzz"}]}


class Bot:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send_message(self, uid, text, **kw):
        if self.fail:
            raise RuntimeError("blocked")
        self.sent.append((uid, text, kw))


saves = []
b = Bot()
assert sn.run(db, saves.append, b, status, lambda uid: "uk", now=NOW) == 1
uid, text, kw = b.sent[0]
assert uid == 2 and "Omega &lt;x&gt;" in text and "12 з 40" in text and "години перевірки КВ" in text
assert db["clans"]["DAY"][sn.MARK] and db["clans"]["OK"][sn.MARK], "позначка й тому, кому нічого казати"
assert saves
assert sn.run(db, saves.append, b, status, lambda uid: "uk", now=NOW + H) == 0 and len(b.sent) == 1

db["clans"]["NEW"]["connected_ts"] = NOW - 24 * H
bf = Bot(fail=True)
assert sn.run(db, saves.append, bf, status, lambda uid: "en", now=NOW) == 0
assert db["clans"]["NEW"].get(sn.MARK), "збій — позначка вже стоїть, не повторюємо"
en = sn.message_text({"name": "X"}, [{"id": "linked", "n": 1, "of": 2}], "en")
assert "1 of 2 players" in en and "Settings" in en
for bad in "ыэъё":
    assert bad not in sn.message_text({"name": "X"}, [{"id": k} for k in sn.ITEM_TEXT], "uk")
sched = open(os.path.join(ROOT, "clan_bot", "scheduler.py"), encoding="utf-8").read()
assert "do(_setup_nudge)" in sched and "tab=settings" in sched
print("setup_nudge: ok")
