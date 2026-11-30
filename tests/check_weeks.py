"""Знаменник у колонці «Тижні» — реальна довжина сезону, а не жорстка п'ятірка."""
import ast, io

tree = ast.parse(io.open("clan_bot/analytics.py", encoding="utf-8").read())
node = [n for n in tree.body if isinstance(n, ast.FunctionDef)
        and n.name in ("_rating_row_cells", "rating_row_per_week")]
assert len(node) == 2, [n.name for n in node]

ns = {"escape_for_matplotlib": lambda s: s}
exec(compile(ast.Module(node, []), "x", "exec"), ns)
cells = ns["_rating_row_cells"]

row5 = {"name": "s1gmch", "level": 2164, "weeks_played": 5, "weeks_total": 5,
        "total_sum": 11950, "analytics": 157.2}
# «За тижд.» = аналітика × 16 (20.10.2026): 157.2 × 16 = 2515
ns["WEEK_DECKS"] = 16
assert cells(49, row5) == ["49", "s1gmch", "2164", "5/5", "11950", "2515", "157.2"], cells(49, row5)
# Bil11: 2500 + 2750 за 28 колод → 187.5 на колоду → 3000 за тиждень
assert round(ns["rating_row_per_week"]({"weeks_played": 2, "total_sum": 5250, "analytics": 187.5})) == 3000
assert ns["rating_row_per_week"]({"weeks_played": 0, "analytics": 150}) == 0

# Сезон із чотирьох тижнів: той, хто відіграв усі, має бачити 4/4, а не 4/5.
row4 = dict(row5, weeks_played=4, weeks_total=4, total_sum=9800)
assert cells(1, row4)[3] == "4/4", cells(1, row4)
assert cells(1, row4)[5] == "2515", cells(1, row4)

# Пропущені тижні видно як і раніше.
assert cells(1, dict(row5, weeks_played=3, total_sum=7000))[3] == "3/5"

# Старий рядок без нового поля не має валити малювання таблиці.
old = {k: v for k, v in row5.items() if k != "weeks_total"}
assert cells(1, old)[3] == "5/5", cells(1, old)

print("колонка «Тижні»: усі перевірки пройдено")
