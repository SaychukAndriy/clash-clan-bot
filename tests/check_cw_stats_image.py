"""Картинка «Статистика поточної КВ» (sync_cw.create_cw_stats_image), 28.09.2026.

Стережемо:
- поруч із лодкою — бонус за місце в денному рейтингу (+3000 … +400), місце за медалями дня;
- у колізеї й за завершений тиждень бонусу немає;
- колонки знизу — коротко: «1–3» і «4/4».
Малюємо справжньою функцією; тексти клітинок ловимо підміною plt.table.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
from clan_bot import sync_cw  # noqa: E402

rows = [dict(name=n, tag=n, decks_used_today=d, decks_used=d, medals=m, boat_display=b, avg=160, avg_week=165,
             cw_trophies=4800, players_played_today=40, players_total=50, players_not_finished_today=2,
             players_four_decks_today=40)
        for n, d, m, b in (("ELITE", 178, 29750, 9105), ("ClashUA", 178, 30850, 5905), ("Mathyc", 186, 29850, 5905),
                           ("Irmandade", 198, 33750, 3505), ("Azahara", 24, 3000, 1929))]

captured = []
real_table = sync_cw.plt.table


def spy(*a, **kw):
    captured.append((kw.get("cellText"), kw.get("colLabels")))
    return real_table(*a, **kw)


sync_cw.plt.table = spy
try:
    img = sync_cw.create_cw_stats_image(rows, battle_day_1based=4)
    assert img, "картинка не намалювалась"
    top, bottom = captured[0], captured[1]
    boat = {r[1]: r[5] for r in top[0]}
    assert boat == {"ELITE": "9105 +600", "ClashUA": "5905 +1800", "Mathyc": "5905 +1000",
                    "Irmandade": "3505 +3000", "Azahara": "1929 +400"}, boat
    assert bottom[1][-2:] == ["1–3", "4/4"], bottom[1]

    captured.clear()
    sync_cw.create_cw_stats_image(rows, battle_day_1based=4, is_colosseum_week=True)
    assert not any("+" in c for r in captured[0][0] for c in r), "у колізеї лодки й бонусу немає"
    captured.clear()
    sync_cw.create_cw_stats_image(rows, is_completed_week=True, max_decks_week=800)
    assert not any(" +" in r[5] for r in captured[0][0]), "завершений тиждень — без бонусу"
    assert captured[1][1][-2:] == ["1–3 ОСТ.Д.", "4/4 ОСТ.Д."]
finally:
    sync_cw.plt.table = real_table
# Фініш (лодка 10 000) — словом; свій клан (focus_tag) малюється, не падає.
captured.clear()
rows2 = [dict(r) for r in rows]
rows2[0]["boat_display"] = 10000
sync_cw.plt.table = spy
try:
    assert sync_cw.create_cw_stats_image(rows2, battle_day_1based=4, focus_tag="ClashUA")
    assert captured[0][0][0][5] == "ФІНІШ", captured[0][0][0]
finally:
    sync_cw.plt.table = real_table
print("картинка КВ: бонус лодки за місце, короткі колонки — ok")
