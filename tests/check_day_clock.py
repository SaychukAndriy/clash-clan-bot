"""
⏰ Час кінця бойового дня — сам, за спостереженням гри (clan_bot/cw_day_clock.py, 08.10.2026).
"""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from clan_bot import cw_day_clock as dc  # noqa: E402

KYIV = ZoneInfo("Europe/Kyiv")


def ts(hh, mm, day=9):
    return int(datetime(2026, 10, day, hh, mm, tzinfo=KYIV).timestamp())


def race(pi):
    return {"periodIndex": pi}


db = {}
# перший такт — лише запам'ятати
assert dc.tick(db, "A", race(3), ts(12, 0)) is None
assert dc.tick(db, "A", race(3), ts(12, 40)) is None
# зміна дня: між 12:40 і 12:42 → рання межа 12:40
sw = dc.tick(db, "A", race(4), ts(12, 42))
assert sw == {"from": ts(12, 40), "to": ts(12, 42)}, sw
assert dc.recent_times(db, "A", KYIV) == ["12:40"]
assert dc.suggest(db, "A", KYIV) is None, "одного перемикання мало"

# застаріла відповідь API (номер назад) — нічого не записуємо й не ламаємо
assert dc.tick(db, "A", race(3), ts(13, 0)) is None
assert db[dc.STORE]["A"]["pi"] == 4

# наступний день, але бот не дивився 20 хв (перезапуск) — момент невідомий
assert dc.tick(db, "A", race(4), ts(12, 10, 10)) is None
assert dc.tick(db, "A", race(5), ts(12, 50, 10)) is None
assert len(db[dc.STORE]["A"]["switches"]) == 1

# ще два нормальні дні
dc.tick(db, "A", race(5), ts(12, 44, 11))
assert dc.tick(db, "A", race(6), ts(12, 46, 11))
dc.tick(db, "A", race(6), ts(12, 37, 12))
assert dc.tick(db, "A", race(7), ts(12, 39, 12))
assert dc.recent_times(db, "A", KYIV) == ["12:37", "12:44", "12:40"], dc.recent_times(db, "A", KYIV)
assert dc.suggest(db, "A", KYIV) == "12:37", "найраніший із 3"

# стрибок номера на 2 (пропущений день) — не записуємо
assert dc.tick(db, "A", race(9), ts(12, 41, 13)) is None

# новий сезон: номер падає до 0
db2 = {}
dc.tick(db2, "B", race(34), ts(12, 30))
assert dc.tick(db2, "B", race(0), ts(12, 32)), "новий сезон — теж перемикання дня"

# apply: автоматичний режим типово увімкнений
conf = {"cw_day_end": "12:50"}
assert dc.apply(db, "A", conf, KYIV) == ("12:50", "12:37")
assert conf["cw_day_end"] == "12:37"
assert dc.apply(db, "A", conf, KYIV) is None, "той самий час — без змін"
# вимкнений — не чіпаємо
conf = {"cw_day_end": "12:50", "cw_day_end_auto": False}
assert dc.apply(db, "A", conf, KYIV) is None and conf["cw_day_end"] == "12:50"
# мало даних — не чіпаємо
assert dc.apply(db2, "B", {"cw_day_end": "12:30"}, KYIV) is None

# пізніший зсув (новий сезон) підхоплюється через 3 дні
db3 = {}
day = 1
for hh, mm in ((12, 30), (12, 31), (12, 30), (12, 50), (12, 51), (12, 50)):
    dc.tick(db3, "C", race(day), ts(hh, mm - 2 if mm >= 2 else mm, day))
    dc.tick(db3, "C", race(day + 1), ts(hh, mm, day))
    day += 1
assert dc.suggest(db3, "C", KYIV) == "12:48", dc.recent_times(db3, "C", KYIV)

# перемикач у спільному словнику — його читають і застосунок, і бот
src = open(os.path.join(os.path.dirname(__file__), "..", "clan_bot", "clan_api.py"), encoding="utf-8").read()
assert '"cw_day_end_auto": True' in src
# ручний час вимикає автоматичний режим — і в боті, і в застосунку
q = open(os.path.join(os.path.dirname(__file__), "..", "clan_bot", "miniapp_queue.py"), encoding="utf-8").read()
assert 'conf["cw_day_end_auto"] = False' in q
app = open(os.path.join(os.path.dirname(__file__), "..", "miniapp", "app.py"), encoding="utf-8").read()
assert 'conf["cw_day_end_auto"] = False' in app and '"day_end_clock"' in app
sync = open(os.path.join(os.path.dirname(__file__), "..", "clan_bot", "sync_cw.py"), encoding="utf-8").read()
assert "cw_day_clock.tick(db, norm, race_data)" in sync

print("check_day_clock: ok")
