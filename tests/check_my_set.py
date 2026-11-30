"""🎯 «Мій сет» і вартість прокачки (clan_bot/my_set.py, clan_bot/upgrade_cost.py), 27.09.2026.

Стережемо:
- таблиці гри: 1→16 = 365 625 золота на картку; копії за рідкостями сходяться з джерелами;
- ціна рахує копії, що вже лежать у картці, і невідкриті картки (від відкриття);
- рівень у профілі API — відносно рідкості; ми переводимо в ігровий (до 16);
- «класична мета» — лише повні архетипи, що є в топі кожного минулого сезону;
- сет — чотири колоди без жодної спільної картки, найдешевші першими;
- застосунок бере все з /api/myset (одна логіка з повідомленням у середу).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import my_set as ms  # noqa: E402
from clan_bot import upgrade_cost as uc  # noqa: E402

# --- таблиці ---------------------------------------------------------------------------------------
assert sum(uc.GOLD.values()) == 365625
assert {r: sum(t.values()) for r, t in uc.CARDS.items()} == {
    "common": 23086, "rare": 4786, "epic": 596, "legendary": 67, "champion": 41}
assert uc.rarity(14) == "rare" and uc.rarity(6) == "champion"

# --- ціна однієї картки --------------------------------------------------------------------------------
assert uc.cost("legendary", 14, 5, 16) == (90000 + 120000, 14 + 20 - 5)
assert uc.cost("common", 16, 0, 16) == (0, 0), "уже на максимумі"
assert uc.cost("epic", 15, 999, 14) == (0, 0), "вище за ціль — нічого"
assert uc.cost("champion", 0, 0, 12) == (25000, 1 + 2), "невідкрита: перша копія + рівні від відкриття"
assert uc.cost("rare", 13, 800, 14) == (60000, 0), "копій уже досить — лишилось золото"

# --- профіль гри → ігрові рівні ----------------------------------------------------------------------
own = ms.own_from_profile({"cards": [
    {"id": 1, "level": 8, "maxLevel": 8, "count": 3},      # легендарка на максимумі API = 16
    {"id": 2, "level": 12, "maxLevel": 14, "count": 100},  # рідкісна 12/14 = 14
    {"id": "x"},
]})
assert own == {1: (16, 3, "legendary"), 2: (14, 100, "rare")}, own
levels = {i: (lv, 0, "common") for i, lv in enumerate([16, 16, 15, 15, 15, 14, 14, 13, 9, 8])}
assert ms.default_target(levels) == 13, "восьма найкраща картка"
assert ms.default_target({1: (9, 0, "common")}) == 11, "межа знизу"

# --- стабільна мета й сети ----------------------------------------------------------------------------
def deck(base, full=True):
    return {"ids": list(range(base, base + 8)), "full": full}


arch = [deck(0), deck(100), deck(200), deck(300), deck(400), deck(2, full=True), deck(500, full=False)]
past = [[deck(0), deck(100), deck(200), deck(300), deck(400), deck(2)]]
assert ms.stable_indices(arch, past) == [0, 1, 2, 3, 4, 5], "неповна (6) не входить"
assert ms.stable_indices(arch, [[deck(0)]]) == [0, 5], "5 ділить 6 карток із 0 — той самий архетип"
assert ms.stable_indices(arch, []) == [0, 1, 2, 3, 4, 5], "архіву немає — просто повні"

own = {i: (16, 0, "common") for i in range(0, 8)}           # колода 0 готова
own.update({i: (15, 0, "common") for i in range(100, 108)})  # колода 100 — по рівню
plan = ms.plan(arch, past, own, target=16)
assert plan["target"] == 16 and plan["decks"][0]["i"] == 0 and plan["decks"][0]["gold"] == 0
golds = [d["gold"] for d in plan["decks"]]
assert golds == sorted(golds), "найшвидші — першими"
cost_of = {i: g for i, g, _c in plan["gold_by_arch"]}
assert cost_of[1] == 8 * 120000, "усі вісім з 15 до 16"
assert cost_of[5] == 2 * 365625, "дві невідкриті звичайні — від відкриття до 16"
assert plan["decks"][1]["i"] == 5, "дві невідкриті картки дешевші за вісім на рівень вище"
for st in plan["sets"]:
    ids = [c for i in st["decks"] for c in arch[i]["ids"]]
    assert len(ids) == 32 and len(set(ids)) == 32, "32 різні картки"
    assert st["gold"] == sum(next(g for i2, g, _c in plan["gold_by_arch"] if i2 == i) for i in st["decks"])
assert [s["gold"] for s in plan["sets"]] == sorted(s["gold"] for s in plan["sets"]), "найдешевші першими"
assert all(0 not in s["decks"] or 5 not in s["decks"] for s in plan["sets"]), "0 і 5 мають спільні картки"
assert {i for i, _g, _c in plan["gold_by_arch"]} == {0, 1, 2, 3, 4, 5}, "ціна для кожної повної колоди"
assert ms.plan(arch, past, own, target=99)["target"] == 16 and ms.plan(arch, past, own, target=3)["target"] == 11

# --- застосунок бере з /api/myset -------------------------------------------------------------------
src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
app = src("miniapp/app.py")
assert '@app.get("/api/myset")' in app and "my_set.plan(arch, past" in app
assert "(snap.get(\"arch\") or [])[:DECKS_ON_SCREEN]" in app, "індекси — у тому ж списку, що й /api/decks"
html = src("miniapp/static/index.html")
assert "api('/api/myset?'" in html and "function dkRenderMySet(src)" in html
assert html.count("['mine', 'd_meta_mine']") == 2, "«мій сет» і в Меті КВ, і в Топі світу 1000"
assert "dkRenderMySet('ranked')" in html and "dkRenderMySet('world')" in html
assert "html += dkPickBar() + '</div>'" in html, "«🔎 Картки» в рядку рівнів, праворуч"
assert "list.slice(0, DK_MINE_TOP).sort(dkCmpMine)" in html and "rows.slice(0, DK_MINE_SETS)" in html,     "«Моя прокачка» переставляє лише верх за якістю"
assert "const DK_COIN" in html and "💰" not in html[html.index("function dkCost("):html.index("function dkRenderMySet(")],     "монетка своя, не емодзі"
assert 'kind = "ranked" if src == "ranked" else "world"' in app and "inc = _picks_param(cards)" in app
assert "(byLvl ? dkGoldTag(a._i) : '')" in html, "золото в рядках «⬆ Моя прокачка»"
assert html.count("d_meta_mine:") == 2, "обидві мови"
# --- якість понад ціну і фільтр карток (27.09.2026) -------------------------------------------------
arch2 = [dict(deck(i * 100), share=s) for i, s in enumerate([5.0, 4.0, 3.0, 0.1, 0.05])]
own2 = {c: (16, 0, "common") for c in range(300, 308)} | {c: (16, 0, "common") for c in range(400, 408)}
ms.QUALITY_TOP = 3
p2 = ms.plan(arch2, [], own2, target=16)
assert p2["pool"] == 3 and all(d["i"] in (0, 1, 2) for d in p2["decks"]), "дешеві, але рідкісні (3, 4) — поза порадами"
p3 = ms.plan(arch2, [], own2, target=16, include={301})
assert p3["matches"] == 1 and p3["decks"][0]["i"] == 3, "обрана картка: основа — колода з нею, навіть рідкісна"
assert all(3 in s["decks"] for s in p3["sets"]), "сет будується від колоди з обраною карткою"
assert ms.plan(arch2, [], own2, target=16, include={99999})["matches"] == 0
p4 = ms.plan(arch2, [], own2, target=16, ban={1})
assert all(0 not in s["decks"] for s in p4["sets"]) and all(d["i"] != 0 for d in p4["decks"]), "заборонена картка"
p5 = ms.plan(arch2, [], own2, target=16, include={301, 99999})
assert p5["matches"] == 0 and p5["partial"] == {"have": 1, "of": 2}, p5["partial"]
assert p5["decks"] and p5["decks"][0]["i"] == 3, "найближча колода — з однією з двох обраних"
assert ms.plan(arch2, [], own2, target=16, include={99998, 99999})["partial"] is None, "нічого спільного — порожньо"
# --- обрані картки — на весь СЕТ (28.09.2026) --------------------------------------------------------
p6 = ms.plan(arch2, [], own2, target=16, include={1, 301})
assert p6["matches"] >= 1 and p6["sets"][0]["covered"] == 2 and p6["picked"] == 2, \
    "картки з різних колод — один сет (доти шукалась ОДНА колода з обома, і не було нічого)"
assert {0, 3} <= set(p6["sets"][0]["decks"])
arch3 = [dict(a) for a in arch2]
arch3[1]["evo"] = [[101, 1]]
arch3[2]["evo"] = [[201, 2]]
assert ms.has_pick(arch3[1], 101, 1) and not ms.has_pick(arch3[1], 101, 2), "ево — не герой"
assert ms.has_pick(arch3[2], 201, 1) and ms.has_pick(arch3[2], 201, 2), "герой — друга сходинка ево"
assert not ms.has_pick(arch3[0], 1, 1) and ms.has_pick(arch3[0], 1, 0)
assert ms.has_pick(dict(arch3[0], ev={"1": [20, 0]}), 1, 1), "варіант, яким грають ≥15%"
ms.QUALITY_TOP = 4  # четверта колода сету — із добору
p7 = ms.plan(arch3, [], own2, target=16, include={(101, 1), (201, 2), (1, 1)})
assert p7["partial"] == {"have": 2, "of": 3} and p7["sets"][0]["covered"] == 2
assert ms.picks_of({5, (6, 2)}) == {(5, 0), (6, 2)}
ms.QUALITY_TOP = 20
assert "def _picks_param(raw):" in app
_ns = {}
exec(app[app.index("def _picks_param(raw):"):app.index("def _ids_param(raw):")], _ns)
assert _ns["_picks_param"]("26000001:1, 28000004,x:1,5:7") == {(26000001, 1), (28000004, 0)}
html = src("miniapp/static/index.html")
assert "function dkPickIsSet()" in html and "if (x.evo > 8) return t('d_slot_set_evo');" in html
assert html.count("d_slot_set_all:") == 2 and html.count("d_ms_cov:") == 2
assert ".filter(x => !dkIsTower(dkKeyParts(x).id)).map(String)" in html, "обрані — зі сходинкою (id:1)"
assert "haptic(); bg.remove(); dkPaint(); if (onDone) onDone(); });" in html, "«Готово» у виборі карток перемальовує екран"
_ranked = html[html.index("function dkRenderRankedList("):html.index("function dkRenderWorldWarSets(")]
assert "list.slice(0, DK_MINE_TOP).sort(dkCmpMine)" in _ranked and "dkLoadGold('ranked')" in _ranked, \
    "топ-1000: «Моя прокачка» лише серед найпопулярніших"
assert "(x.missing || []).map(" in html, "усі картки, яких бракує, а не 4"
assert "data-msother" in html and "gref('decks-howsearch')" in html and "d_ms_weak" in html
assert "dkSheetCost(bg, a.ids, 0)" in html and '@app.get("/api/deckcost")' in src("miniapp/app.py")
print("мій сет: ok")

# --- «Скинути · N» у вікні «🔎 Картки», праворуч від заборони (29.09.2026) ------------------------------
html = src("miniapp/static/index.html")
assert 'id="dkpickclear" style="margin-left:auto" hidden' in html
assert "clr.hidden = !n;" in html and "dkPick.clear();\n    dkPickOut.clear();\n    draw();\n    dkPaint();" in html.replace("\r\n", "\n")
assert "«Скинути · 3»" in src("clan_bot/longread.py")
print("скинути в картках: ok")
