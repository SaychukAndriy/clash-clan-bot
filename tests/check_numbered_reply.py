"""🔢 Відповідь числами на /season, /rating, /list → «Успішність гравців» (clan_bot/numbered_reply.py, 06.10.2026).

Стережемо: лише числа («22», «22 1 43 12», «3, 5») — інакше це не нам; номери як на екрані; від кращої
аналітики; чужий номер — «немає в списку»; лише сорук і лише відповідь на запам'ятоване повідомлення бота;
знімок /rating важливіший за кеш рейтингу; старі записи прибираються; три команди справді запам'ятовують.
"""
import os
import sys
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import numbered_reply as nr  # noqa: E402

assert nr.parse_numbers("22") == [22] and nr.parse_numbers(" 22 1 43 12 ") == [22, 1, 43, 12]
assert nr.parse_numbers("3, 5; 3") == [3, 5]
for bad in ("22 гравці", "лінк", "", "#22", "1234"):
    assert nr.parse_numbers(bad) is None, bad

db = {"players": {"A": {"name": "Альфа", "tg": "@alpha"}, "B": {"name": "Бета"}, "C": {"name": "<Ц>", "tg": "cc"}}}
assert nr.remember(db, -100, [NS(message_id=7), None, 8], "#AAA", ["#A", "B", "C"], now=1000)
rating = [{"tag": "A", "analytics": 150.0, "total_sum": 10000, "weeks_played": 4, "level": 2000},
          {"tag": "B", "analytics": 190.5, "total_sum": 12000, "weeks_played": 5, "level": 2100}]
rows, bad = nr.player_rows(db, nr.lookup(db, -100, 8), [1, 2, 3, 9], rating)
assert [r["tag"] for r in rows] == ["B", "A", "C"] and bad == [9], (rows, bad)
assert rows[0]["per_week"] == 190.5 * 16 and rows[1]["cl"] == 2000 and rows[2]["analytics"] is None
txt = nr.message(rows, bad)
assert txt.startswith("📈 <b>Успішність гравців</b>") and "1. <a href='https://royaleapi.com/player/B'>Бета</a>" in txt
assert "2. @alpha <a href='https://royaleapi.com/player/A'>Альфа</a> · анал 150 · за тижд. 2400 · CL 2000" in txt
assert "@cc &lt;Ц&gt;" not in txt and "@cc <a" in txt and "&lt;Ц&gt;" in txt and "Немає в списку: 9" in txt
assert nr.message(rows[:1], [])[:30].startswith("📈 <b>Успішність гравця</b>")
# знімок /rating — числа саме з картинки
nr.remember(db, -100, [9], "AAA", ["A"], now=1000, stats={"A": [171.1, 2738, 2326]})
rows, _ = nr.player_rows(db, nr.lookup(db, -100, 9), [1], rating)
assert rows[0]["analytics"] == 171.1 and rows[0]["per_week"] == 2738 and rows[0]["cl"] == 2326
# старі прибираються
nr.remember(db, -1, [1], "X", ["A"], now=1000 + nr.KEEP_SEC + 5)
assert nr.lookup(db, -100, 7) is None and nr.lookup(db, -1, 1)

# handle: лише відповідь боту на запам'ятоване, лише сорук
sent = []
bot = NS(send_message=lambda *a, **k: sent.append((a, k)))
import clan_bot.archive_store as ast  # noqa: E402
ast.rating_for = lambda tag: {"rows": rating}
nr.remember(db, -5, [50], "AAA", ["A", "B"], now=2000 + nr.KEEP_SEC)


def msg(text, reply_id=50, is_bot=True, uid=1):
    rt = NS(message_id=reply_id, from_user=NS(is_bot=is_bot))
    return NS(text=text, chat=NS(id=-5), message_id=99, from_user=NS(id=uid), reply_to_message=rt)


admin = lambda uid, chat: uid == 1  # noqa: E731
assert nr.handle(bot, db, msg("2 1"), admin) and "Бета" in sent[-1][0][1]
assert not nr.handle(bot, db, msg("2", uid=2), admin), "не сорук — мовчимо"
assert not nr.handle(bot, db, msg("2", reply_id=51), admin), "не та таблиця"
assert not nr.handle(bot, db, msg("2", is_bot=False), admin)
assert not nr.handle(bot, db, msg("дякую"), admin)
assert len(sent) == 1 and "анал 190.5" in sent[0][0][1]
assert nr.handle(bot, db, msg("67"), admin) and sent[-1][0][1] == nr.JOKE_67, "67 — жарт"

src = {f: open(os.path.join(ROOT, "clan_bot", f), encoding="utf-8").read()
       for f in ("handlers_commands.py", "sync_cw.py", "handlers_messages.py")}
assert src["handlers_commands.py"].count("numbered_reply.remember(") == 2, "/rating і /list"
assert "numbered_reply.remember(db, message.chat.id, board_msgs, clan_tag, board_tags)" in src["sync_cw.py"]
assert "numbered_reply.handle(bot, db, message, is_admin" in src["handlers_messages.py"]
print("відповідь числами на таблицю: ok")
