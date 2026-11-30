"""Прогрес колекції в профілі (clan_bot/player_profile.collection_progress, 07.10.2026, ідея з tryazgaming).

Стережемо: % — частка золота від рівня відкриття до 16-го (ціни upgrade_cost); на максимумі; покращень
лишилось (рівнів); «можна покращити вже зараз» — копій на наступний рівень вистачає; ще не відкрито;
вежі рахуються разом із картками. Звірено на #2PVYGP8R2 з tryazgaming: 125/127, 485 625 золота, 4 не відкриті.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import upgrade_cost as uc  # noqa: E402
from clan_bot.player_profile import collection_progress  # noqa: E402

cards = [
    {"level": 16, "maxLevel": 16, "count": 0},                      # звичайна на максимумі
    {"level": 13, "maxLevel": 14, "count": 0},                      # рідкісна, ігровий 15
    {"level": 5, "maxLevel": 6, "count": 15},                       # чемпіон, ігровий 15, копій на 16-й
]
towers = [{"level": 16, "maxLevel": 16}]
p = collection_progress(cards, towers, cards_total=5)
assert p["maxed"] == 2 and p["owned"] == 4 and p["levels_left"] == 2, p
assert p["gold_left"] == 2 * uc.GOLD[16], "двом карткам по одному рівню"
assert p["ready"] == 1, "лише чемпіону вистачає копій (15 на 16-й)"
assert p["missing"] == 2, "5 у грі, 3 відкрито"
full = sum(uc.GOLD[lv] for lv in range(2, 17)) * 2 + sum(uc.GOLD[lv] for lv in range(4, 17)) \
    + sum(uc.GOLD[lv] for lv in range(12, 17))
assert p["pct"] == round((1 - p["gold_left"] / full) * 100, 2), p
assert collection_progress([], [], None)["pct"] is None and collection_progress([], [], None)["missing"] is None

src = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "function pfForm30(g)" in src and "pfHero(d, name) + pfForm30(g)" in src, "смужка 30 боїв під шапкою"
assert "b.kind !== 'boat'" in src, "човен не рахуємо"
assert 'class="card pf-prog"' in src and ".pf-cp { display: inline-flex" in src, "свій клас — не зайнятий .pf-cp"
print("прогрес колекції: ok")
# Кубки КВ по тижнях (аналітика): рівень відновлюємо від поточних кубків, які віддає /api/analytics.
assert "function cupsChart(trend, cups)" in src and "cupsChart(a.trend, a.war_trophies)" in src
app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '"war_trophies": int((_clan_head(tag) or {}).get("war_trophies") or 0),' in app
print("графік кубків КВ: ok")
# Бої 1 на 1: дві колоди поруч і рахунок посередині; 2 на 2 і дуель — рядком, як було; розгорнутий — подробиці.
assert "const vs = !mates.length && !(b.opps && b.opps.length) && dkData && dkData.sprite" in src
assert "if (vs) return pfBattleCard(b, i, res, open, opps[0], g);" in src and ".pf-bcdk .dk-grid.pf-g4" in src
print("бої з колодами поруч: ok")
