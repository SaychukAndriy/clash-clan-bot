"""Колізей у /cw_stats: угорі «СЕР. СЛАВИ (ДЕНЬ)», внизу «СЕР. ЗА 4 ДНІ» (02.10.2026, як у звичайному тижні).

Гра в колізеї денних очок не дає (periodPoints = 0), тож денне середнє = приріст від знімка кінця вчорашнього дня
(race_days). Перевіряємо розрахунок на цифрах із живого колізею 02.10 і заголовки картинки.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
from clan_bot import sync_cw  # noqa: E402


def part(tag, fame, decks):
    return {"tag": tag, "name": tag, "fame": fame, "decksUsed": decks, "decksUsedToday": 0}


race = {"clans": [
    {"tag": "#GQ9VJUCU", "name": "Family Ukraine", "participants": [part("#A1", 30000, 180), part("#A2", 17650, 112)]},
    {"tag": "#CGD", "name": "CGD", "participants": [part("#B1", 55400, 296)]},
]}
store = {"GQ9VJUCU": {"days": {"1": {"GQ9VJUCU": {"f": 31550, "d": 199}, "CGD": {"f": 37250, "d": 199}}}}}
rows = [{"tag": "GQ9VJUCU", "avg": 163.2, "avg_week": 163.2}, {"tag": "CGD", "avg": 187.2, "avg_week": 187.2},
        {"tag": "NOSNAP", "avg": 150.0, "avg_week": 150.0}]

sync_cw.colosseum_day_avg(rows, "GQ9VJUCU", 2, race, store=store)
assert round(rows[0]["avg"], 1) == 173.1 and rows[0]["avg_week"] == 163.2, rows[0]   # 16100 / 93
assert round(rows[1]["avg"], 1) == 187.1, rows[1]                                      # 18150 / 97
assert rows[2]["avg"] == 150.0, "клану немає в гонці — не чіпаємо"

r1 = [{"tag": "CGD", "avg": 0, "avg_week": 187.2}]
sync_cw.colosseum_day_avg(r1, "GQ9VJUCU", 1, race, store=store)
assert round(r1[0]["avg"], 1) == 187.2, "день 1 — з початку тижня"
r3 = [{"tag": "CGD", "avg": 187.2, "avg_week": 187.2}]
sync_cw.colosseum_day_avg(r3, "GQ9VJUCU", 3, race, store=store)
assert r3[0]["avg"] == 187.2, "немає знімка вчорашнього дня — лишаємо тижневе"

# --- картинка: заголовки ----------------------------------------------------------------------------------
captured = []
real_table = sync_cw.plt.table


def spy(*a, **kw):
    captured.append(kw.get("colLabels"))
    return real_table(*a, **kw)


img_rows = [dict(name=n, tag=n, decks_used_today=93, decks_used=292, medals=47650, boat_display=47650,
                 avg=173.1, avg_week=163.2, cw_trophies=5275, players_played_today=29, players_total=49,
                 players_not_finished_today=10, players_four_decks_today=19) for n in ("A", "B", "C", "D", "E")]
sync_cw.plt.table = spy
try:
    assert sync_cw.create_cw_stats_image(img_rows, battle_day_1based=2, is_colosseum_week=True, max_decks_week=400)
finally:
    sync_cw.plt.table = real_table
top, bottom = captured[0], captured[1]
assert "СЕР. СЛАВИ (ДЕНЬ)" in top and not any("СЕР. ЗА" in c for c in top), top
assert "СЕР. ЗА 2 ДНІ" in bottom, bottom   # за днями, що минули (як у звичайному тижні)
src = open(os.path.join(ROOT, "clan_bot", "sync_cw.py"), encoding="utf-8").read()
assert "colosseum_day_avg(rows, focus_norm, cw_race_day_by_game_clock(race_data) or day_1based, race_data)" in src
print("колізей: середнє за день угорі, за 4 дні внизу — ok")
