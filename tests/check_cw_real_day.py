"""Колоди за день — за справжнім кінцем дня гри (clan_bot/cw_real_day.py), 30.09.2026.

Стережемо:
- день закривається, коли гра змінила periodIndex, а не за нашим годинником;
- колоди, зіграні в останні хвилини (після нашого знімка), зараховуються;
- «застарілий» decksUsedToday у мить зміни дня не занижує результат (чекаємо SETTLE_SEC);
- новий тиждень закриває день 4 одразу за останнім побаченим;
- порожня відповідь гри нічого не закриває;
- merge_day лише піднімає числа й не додає чужих; такт синхронізації це викликає.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import cw_real_day as rd  # noqa: E402

S = rd.SETTLE_SEC


def race(pi, section=3, ptype="warDay"):
    return {"periodIndex": pi, "sectionIndex": section, "periodType": ptype}


db = {}
T = 1_000_000
# День 1 (periodIndex 24): гравець A грає 2 колоди до нашого знімка, ще 2 — в останні хвилини.
assert rd.observe(db, "C", race(24), 1, {"A": (0, 0), "B": (0, 0)}, T) is None
assert rd.observe(db, "C", race(24), 1, {"A": (2, 2), "B": (4, 4)}, T + 3600) is None
assert rd.observe(db, "C", race(24), 1, {"A": (3, 3), "B": (4, 4)}, T + 7200) is None
# Гра перемкнула день. У першому такті decksUsedToday ще вчорашній (A: 3 замість 0) — нічого не закриваємо.
assert rd.observe(db, "C", race(25), 2, {"A": (4, 3), "B": (4, 4)}, T + 7300) is None
assert "prev" in db[rd.STORE]["C"], "старий день чекає, доки новий устаткується"
# Свіжі дані: A дограв 4-ту колоду в останню хвилину дня 1, у дні 2 ще нічого.
assert rd.observe(db, "C", race(25), 2, {"A": (4, 0), "B": (4, 0)}, T + 7300 + 60) is None
closed = rd.observe(db, "C", race(25), 2, {"A": (5, 1), "B": (4, 0)}, T + 7300 + S)
assert closed and closed["day"] == 1 and closed["section"] == 3, closed
assert closed["played"] == {"A": 4, "B": 4}, closed["played"]

# День 2 → 3: B не грав зовсім, A — 2.
assert rd.observe(db, "C", race(26), 3, {"A": (6, 0), "B": (4, 0)}, T + 90000) is None
closed = rd.observe(db, "C", race(26), 3, {"A": (6, 0), "B": (4, 0)}, T + 90000 + S)
assert closed["day"] == 2 and closed["played"] == {"A": 2, "B": 0}, closed

# День 4 → новий тиждень: лічильник обнулився — закриваємо одразу за останнім побаченим.
rd.observe(db, "C", race(27), 4, {"A": (6, 0), "B": (4, 0)}, T + 200000)
rd.observe(db, "C", race(27), 4, {"A": (10, 4), "B": (7, 3)}, T + 250000)
closed = rd.observe(db, "C", race(28, section=4, ptype="training"), None, {"A": (0, 0), "B": (0, 0)}, T + 260000)
assert closed and closed["day"] == 4 and closed["played"] == {"A": 4, "B": 3}, closed
# Тренування днів не закриває.
assert rd.observe(db, "C", race(29, section=4, ptype="training"), None, {"A": (0, 0)}, T + 350000) is None

# Порожня відповідь гри — нічого не чіпаємо.
db2 = {}
rd.observe(db2, "D", race(24), 1, {"X": (1, 1)}, T)
assert rd.observe(db2, "D", race(25), 2, {}, T + S * 3) is None and "prev" not in db2[rd.STORE]["D"]

# --- merge_day: лише вгору, без чужих -----------------------------------------------------------------
day_map = {"A": 2, "B": 4}
raised = rd.merge_day(day_map, {"A": 4, "B": 3, "Z": 4}, roster_day=None, current_roster={"A", "B"})
assert day_map == {"A": 4, "B": 4} and raised == ["A"], (day_map, raised)
empty = {}
assert rd.merge_day(empty, {"A": 4, "Z": 1}, None, {"A"}) == ["A"] and empty == {"A": 4}, "знімка не було — поточний склад"
assert rd.merge_day({}, {"A": 4}, ["B"], {"A"}) == [], "склад дня важливіший за поточний"

# --- участь у реальному такті -----------------------------------------------------------------------
src = open(os.path.join(ROOT, "clan_bot", "sync_cw.py"), encoding="utf-8").read()
tick = src[src.index("def cw_snapshot_today_played_for_clan"):src.index("def _cw_cumulative_before_today_by_tag")]
assert "cw_real_day.observe(db, norm, race_data, cw_race_day_by_game_clock(race_data)" in tick
assert "_cw_apply_real_day(norm, closed)" in tick
assert "def _cw_apply_real_day(norm, closed):" in src and "archive_store.save_deck_archive(norm, target)" in src
# --- дописування в кошик поточного тижня (справжня функція, база на диск не пишеться) ------------------
from clan_bot import sync_cw  # noqa: E402

sync_cw.save_db = lambda *a, **k: None
sync_cw.db.setdefault("cw_deck_tracker", {})["TSTCLAN"] = {
    "race_key": "136_3", "daily": {"1": {"A": 2, "B": 4}}, "roster_by_day": {"1": ["A", "B"]}}
n = sync_cw._cw_apply_real_day("TSTCLAN", {"section": 3, "day": 1, "played": {"A": 4, "B": 3, "Z": 4}, "ts": 5})
t = sync_cw.db["cw_deck_tracker"]["TSTCLAN"]
assert n == 1 and t["daily"]["1"] == {"A": 4, "B": 4} and t["real_day_ts"]["1"] == 5, t
assert sync_cw._cw_apply_real_day("TSTCLAN", {"section": 2, "day": 1, "played": {"A": 4}, "ts": 6}) == 0,     "інший тиждень — не в цей кошик"
sync_cw.db["cw_deck_tracker"].pop("TSTCLAN")
print("справжній кінець дня: ok")

# --- підказка «коли гра закривала день» (Налаштування) ---------------------------------------------------
from zoneinfo import ZoneInfo  # noqa: E402

from clan_bot.cw_rollover import seen_day_ends  # noqa: E402

items = [{"createdDate": "20260928T093306.000Z"}, {"createdDate": "20260921T093216.000Z"},
         {"createdDate": "20260914T093106.000Z"}, {"createdDate": "20260907T095504.000Z"}]
got = seen_day_ends(items, ZoneInfo("Europe/Kyiv"))
assert got == {"times": ["12:33", "12:32", "12:31"], "suggest": "12:31"}, got
assert seen_day_ends([], ZoneInfo("Europe/Kyiv")) is None
app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '"day_end_seen": _day_end_seen(tag, conf),' in app
html = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "for (let i = 0; i < 60; i += 1) {" in html, "хвилини з кроком 1"
assert "id=\"dayendset\"" in html and html.count("day_end_seen:") == 2
print("підказка кінця дня: ok")
