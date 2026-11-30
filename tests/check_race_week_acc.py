"""Накопичувач тижня: хто вийшов посеред тижня (clan_bot/race_week_acc.py), 17.09.2026.

Стережемо: перший такт після старту — лише база; зниклий лягає у вибулих із найбільшими цифрами;
повернувся — прибрано; збій відповіді (пів клану зникло) — такт пропущено; новий тиждень — з нуля;
застосунок (лише читання) не пише; додаток до сум і середнього в /cw_stats і «Гонці».
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({"clans": {}}, open(os.environ["DB_FILE"], "w"))

from clan_bot import race_week_acc as A  # noqa: E402
from clan_bot import templates_db  # noqa: E402

T = 1_800_000_000
full = {f"P{i}": (i * 100, i) for i in range(1, 11)}      # 10 гравців
assert A.observe("our", 2, {"#OUR": full, "RIV": {"R1": (900, 4)}}, T) == 0, "перший такт — база"
assert A.extra("OUR", "OUR", 2, T) == (0, 0)

no9 = {k: v for k, v in full.items() if k != "P9"}
assert A.observe("OUR", 2, {"OUR": no9, "RIV": {"R1": (900, 4)}}, T + 120) == 1
assert A.extra("OUR", "OUR", 2, T + 120) == (900, 9)
assert A.extra("OUR", "RIV", 2, T + 120) == (0, 0)
assert A.extra("OUR", "OUR", 3, T + 120) == (0, 0), "інший тиждень — не наші вибулі"

# Збій відповіді: пів клану зникло за такт — не вважаємо, що вийшли.
assert A.observe("OUR", 2, {"OUR": {"P1": (100, 1)}, "RIV": {"R1": (900, 4)}}, T + 240) == 0
assert A.extra("OUR", "OUR", 2, T + 240) == (900, 9)

# Суперник: вийшов R1, потім повернувся.
A.observe("OUR", 2, {"OUR": no9, "RIV": {}}, T + 360)
assert A.extra("OUR", "RIV", 2, T + 360) == (0, 0), "зникнення єдиного — це >половини, пропуск"
A.observe("OUR", 2, {"OUR": no9, "RIV": {"R1": (900, 4), "R2": (100, 1)}}, T + 480)
A.observe("OUR", 2, {"OUR": no9, "RIV": {"R1": (1000, 5)}}, T + 600)
assert A.extra("OUR", "RIV", 2, T + 600) == (100, 1)
A.observe("OUR", 2, {"OUR": no9, "RIV": {"R1": (1000, 5), "R2": (300, 2)}}, T + 720)
assert A.extra("OUR", "RIV", 2, T + 720) == (0, 0), "повернувся — гра рахує сама"

# Перезапуск бота: пам'ять порожня, файл — ні.
A._last.clear()
A.observe("OUR", 2, {"OUR": {k: v for k, v in no9.items() if k != "P8"}, "RIV": {"R1": (1000, 5)}}, T + 840)
assert A.extra("OUR", "OUR", 2, T + 840) == (900, 9), "після перезапуску лише база, старі вибулі цілі"

# Новий тиждень.
A.observe("OUR", 3, {"OUR": full}, T + 7 * 86400)
assert A.extra("OUR", "OUR", 2, T + 7 * 86400) == (0, 0) and A.extra("OUR", "OUR", 3, T + 7 * 86400) == (0, 0)
# Та сама секція, але запис старший за 6.5 доби — теж новий тиждень.
assert A.extra("OUR", "OUR", 3, T + 15 * 86400) == (0, 0)

# Застосунок не пише.
templates_db.set_read_only(True)
before = open(A._path("OUR"), encoding="utf-8").read()
A._last.clear()
A.observe("OUR", 3, {"OUR": full}, T + 7 * 86400 + 60)
A.observe("OUR", 3, {"OUR": no9}, T + 7 * 86400 + 180)
assert open(A._path("OUR"), encoding="utf-8").read() == before
templates_db.set_read_only(False)

# Розбір відповіді гри.
race = {"clans": [{"tag": "#AAA", "name": "A", "participants": [
    {"tag": "#X1", "fame": 500, "decksUsed": 3}, {"tag": "#X2", "fame": 0, "decksUsed": 0}]}]}
assert A.clans_from_race(race) == {"AAA": {"X1": (500, 3), "X2": (0, 0)}}

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
s = src("clan_bot/sync_cw.py")
assert "race_week_acc.observe(norm" in s and "race_week_acc.extra(focus_norm, tag, section_index)" in s
assert "week_fame += _gone_f" in s
assert "race_week_acc.extra(norm, v.tag, sec_now)" in src("clan_bot/race_overview.py")
from clan_bot import race_overview as R  # noqa: E402
from clan_bot.river_race import RiverRaceClanStandingView  # noqa: E402

v = RiverRaceClanStandingView.from_api_entry(race["clans"][0])
row = R._clan_row(v, 1, "AAA", (900, 4))
assert row["fame"] == 1400 and row["decks"] == 7 and row["fame_per_deck"] == 200.0, row
print("race_week_acc: ok")
