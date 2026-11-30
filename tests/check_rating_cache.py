"""Рейтинг гравців, порахований наперед: запис, свіжість, порожнє не затирає.

Застосунок показує рейтинг таблицею з файла, а бот рахує його раз на кілька
годин (гра віддає журнал 10–19 с на клан). Стережемо:
- у записі ті самі поля, що малює картинка `/del_analytics`;
- порожній результат (гра не відповіла) не затирає робочий файл;
- «застарілий» — від ~3 годин, і запис, якого немає, теж застарілий;
- видалення клану прибирає й файл рейтингу.
"""
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {}, "players": {}}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot import archive_store, rating_cache as rc  # noqa: E402

assert archive_store.RATING_DIR.startswith(work), archive_store.RATING_DIR

STATS = [
    {"tag": "AAA", "name": "Rizen", "level": 2180, "weeks_played": 5, "weeks_total": 5,
     "total_sum": 14450.0, "analytics": 212.46},
    {"tag": "BBB", "name": "Danilo", "level": 1951, "weeks_played": 1, "weeks_total": 5,
     "total_sum": 3400, "analytics": 212.5},
]
META = {"source": "riverracelog", "week_metas": [{"s": 135, "w": 1}]}

rec = rc.record_from(STATS, META, True, now=1000)
assert rec["rows"][0] == {"tag": "AAA", "name": "Rizen", "level": 2180, "weeks_played": 5,
                          "weeks_total": 5, "total_sum": 14450, "analytics": 212.5}, rec["rows"][0]
assert rec["finished_by_3"] is True and rec["period_meta"] == META and rec["generated"] == 1000

# Свіжість
assert rc.is_stale({}) and rc.is_stale(None)
assert not rc.is_stale({"generated": 1000}, now=1000 + 3600)
assert rc.is_stale({"generated": 1000}, now=1000 + 3 * 3600)

# Запис і читання; порожнє не затирає
assert archive_store.save_rating("GQ9VJUCU", rec)
assert archive_store.rating_for("gq9vjucu")["rows"][1]["name"] == "Danilo"
assert not archive_store.save_rating("GQ9VJUCU", rc.record_from([], META, False))
assert len(archive_store.rating_for("GQ9VJUCU")["rows"]) == 2, "порожній результат затер робочий файл"

# Видалення клану
assert archive_store.delete_clan("GQ9VJUCU") >= 1
assert archive_store.rating_for("GQ9VJUCU") == {}

# Картинка малюється з тих самих полів, що лежать у записі.
import ast  # noqa: E402
import io  # noqa: E402
src = io.open("clan_bot/analytics.py", encoding="utf-8").read()
fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_rating_row_cells")
used = {n.slice.value for n in ast.walk(fn) if isinstance(n, ast.Subscript)
        and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str)}
used |= {n.args[0].value for n in ast.walk(fn) if isinstance(n, ast.Call)
         and getattr(n.func, "attr", "") == "get" and n.args and isinstance(n.args[0], ast.Constant)}
missing = used - set(rec["rows"][0])
assert not missing, "картинці бракує полів у записі рейтингу: %s" % missing

print("рейтинг наперед: поля як у картинці, свіжість, порожнє не затирає, видалення клану")
