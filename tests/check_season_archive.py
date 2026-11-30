"""Архів мети по сезонах: кладеться в момент зміни сезону, живе пів року.

Навіщо: користувач хоче кнопкою глянути мету минулого сезону — і в «Меті КВ», і
в «Топ світу 500», — і обирати сезони до пів року назад. Поточний знімок щоночі
перезаписується, тож без архіву минуле зникає безслідно (так і втратили знімок
від 05.09.2026).

Стережемо межі:
- сезон КВ визначає САМА гра: лічильник днів (`season_day`) скидається —
  значить, попередній знімок був останнім у своєму сезоні. Свій календар тут
  брехав би: сезони бувають із 4 і 5 тижнів;
- архівується ПОПЕРЕДНІЙ знімок, а не новий: новий уже з нового сезону;
- ключ — не шлях: `../` не мусить вивести за теку архіву;
- старше пів року прибирається само, при наступному записі.
"""
import ast
import io
import json
import os
import sys
import tempfile
import time

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"schema_version": 5, "clans": {}, "players": {}},
          io.open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path
os.environ["DB_FILE_BAK"] = db_path + ".bak"

sys.path.insert(0, ".")
from clan_bot import archive_store as A          # noqa: E402

assert A.SEASONS_DIR.startswith(work), A.SEASONS_DIR
NOW = time.time()
DAY = 86400


def snap(gen, day=None, n=3, **extra):
    s = {"generated": int(gen), "season_day": day, "battles": 1000,
         "arch": [{"ids": [i], "uses": 10} for i in range(n)]}
    s.update(extra)
    return s


# --- 1. Запис, список, читання -------------------------------------------------
assert A.season_list("world") == [], "архів порожній, поки нічого не клали"
assert A.save_season_snapshot("world", "2026-08-03", snap(NOW - 40 * DAY, 34))
assert A.save_season_snapshot("world", "2026-09-07", snap(NOW - 5 * DAY, 6))
assert A.save_season_snapshot("ranked", "2026-08", snap(NOW - 20 * DAY))
lst = A.season_list("world")
assert [x["key"] for x in lst] == ["2026-09-07", "2026-08-03"], "найсвіжіші першими"
assert A.season_snapshot("world", "2026-08-03")["battles"] == 1000
assert [x["key"] for x in A.season_list("ranked")] == ["2026-08"]
# Список — лише опис: колод у ньому немає, вони йдуть окремим запитом.
assert "arch" not in lst[0], lst[0]

# Повторний список не розбирає файли вдруге: `season_list` іде в КОЖНУ відповідь
# `/api/decks`, і без кешу за пів року це дюжина файлів по ~130 КБ щоразу.
_real_load = A.json.load
reads = {"n": 0}


def _counting_load(*a, **k):
    reads["n"] += 1
    return _real_load(*a, **k)


A.json.load = _counting_load
try:
    A.season_list("world")
    A.season_list("ranked")
    assert reads["n"] == 0, "архів перечитано з диска, хоча файли не змінились: %d" % reads["n"]
finally:
    A.json.load = _real_load

# --- 2. Порожній знімок і погані ключі не пишуться --------------------------
assert not A.save_season_snapshot("world", "2026-10-01", {"generated": int(NOW), "arch": []})
for bad in ("../world", "2026-09-07/../../x", "", "2026_09", "мета"):
    assert not A.save_season_snapshot("world", bad, snap(NOW)), bad
    assert A.season_snapshot("world", bad) == {}, bad
assert not A.save_season_snapshot("elsewhere", "2026-09", snap(NOW)), "невідомий вид"
assert not any(n.startswith(("..", "elsewhere")) for n in os.listdir(A.SEASONS_DIR))

# --- 3. Пів року й не більше -------------------------------------------------
assert A.save_season_snapshot("world", "2026-02-01", snap(NOW - 200 * DAY, 30))
# Той, що старший за пів року, у список не йде навіть до прибирання...
assert "2026-02-01" not in [x["key"] for x in A.season_list("world")]
# ... а наступний запис прибирає його фізично.
assert A.save_season_snapshot("world", "2026-09-08", snap(NOW - 4 * DAY, 7))
assert not os.path.isfile(os.path.join(A.SEASONS_DIR, "world-2026-02-01.json")), \
    "файл старший за пів року мав зникнути"
assert os.path.isfile(os.path.join(A.SEASONS_DIR, "world-2026-08-03.json")), \
    "40-денний файл прибирати не можна"

# --- 4. Коли саме архівувати: справжня логіка з deck_meta_run -----------------
tree = ast.parse(io.open("clan_bot/deck_meta_run.py", encoding="utf-8").read())
nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)
         and n.name in ("season_key_for", "archive_if_season_changed")]
assert len(nodes) == 2, [n.name for n in nodes]


class _Log:
    def __getattr__(self, _):
        return lambda *a, **k: None


ns = {"time": time, "archive_store": A, "logger": _Log()}
exec(compile(ast.Module(nodes, []), "deck_meta_run.py", "exec"), ns)  # noqa: S102
key_for, archive = ns["season_key_for"], ns["archive_if_season_changed"]

# Ключ КВ-сезону — дата його старту, виведена з дня сезону.
g = 1788220800                                    # 2026-09-01 00:00 UTC
assert key_for("world", {"generated": g, "season_day": 0}) == "2026-09-01"
assert key_for("world", {"generated": g, "season_day": 6}) == "2026-08-26"
assert key_for("world", {"generated": g}) is None, "без дня сезону ключа немає"
assert key_for("ranked", {"generated": g}) == "2026-09"

old = snap(g, day=27)
# Сезон той самий — день зростає — нічого не архівуємо.
assert archive("world", old, snap(g + DAY, day=28)) is None
# Лічильник скинувся — новий сезон — архівуємо ПОПЕРЕДНІЙ.
k = archive("world", old, snap(g + DAY, day=0))
assert k == key_for("world", old), k
kept = A.season_snapshot("world", k)
assert kept["generated"] == g and kept["season_day"] == 27, "мав лягти саме попередній знімок"
assert kept["season_start"] == k
# Дня сезону немає з якогось боку — нічого не вгадуємо.
assert archive("world", snap(g, day=None), snap(g + DAY, day=0)) is None
assert archive("world", old, snap(g + DAY, day=None)) is None
# Без попереднього знімка архівувати нічого.
assert archive("world", {}, snap(g, day=0)) is None

# Ranked: місяць той самий — ні; інший — так, під ключем попереднього місяця.
r_old = snap(1788220800 + 20 * DAY)                    # вересень
assert archive("ranked", r_old, snap(1788220800 + 25 * DAY)) is None
k = archive("ranked", r_old, snap(1790899200))         # 2026-10-02
assert k == "2026-09", k

print("архів сезонів: пише в момент зміни сезону, ключ не шлях, живе пів року")
