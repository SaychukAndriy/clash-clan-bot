"""
🔁 Заміни в архетипі (clan_bot/deck_meta.py `swap_pairs`, 13.10.2026): лише колоди, що відрізняються від
центру рівно однією карткою; пороги відсікають шум; відсоток перемог — від SWAP_MIN_WR_N боїв.
Плюс у застосунку — підбір під прокачку з замінами (dkPersonal, dkLvlScore) і «⬆ Моя прокачка» за рівнями.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import deck_meta as dm  # noqa: E402

agg = dm.Aggregator.__new__(dm.Aggregator)
C = tuple(range(1, 9))
one = tuple(sorted(set(C) - {8} | {9}))          # 8 → 9
two = tuple(sorted(set(C) - {7, 8} | {10, 11}))  # дві заміни — не видно, що чим
rare = tuple(sorted(set(C) - {6} | {12}))        # рідкісна — нижче порогу
agg.uses = {C: 100, one: 30, two: 20, rare: 1}
agg.wins = {C: 50, one: 12, two: 10, rare: 1}
agg.decided = {C: 90, one: 20, two: 18, rare: 1}
sw = agg.swap_pairs(C, [C, one, two, rare], 151)
assert sw == {"8": [[9, round(30 / 151 * 100, 1), 60]]}, sw

page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
for frag in ("function dkPersonal(a)", "function dkLvlScore(ids, evo, top, rising)", "const p = dkPersonal(a);",
             "const sa = dkLvlScore(x.ids, x.evo), sb = dkLvlScore(y.ids, y.evo);", "_lv: dkSetLvl(x.decks)",
             "d_now_swap:", "champ(e) !== champ(m)"):
    assert frag in page, frag
assert page.count("_lv: dkSetLvl(x.decks)") == 3, "КВ-сети мети, топ-1000 і топ-100"
print("check_swap_pairs: ok")
