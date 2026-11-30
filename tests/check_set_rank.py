"""Порядок КВ-сетів: сила колод у меті + актуальність + гравець (clan_bot/set_rank.py), 28.09.2026.

Стережемо:
- самоклепка з «6 з 6» не обганяє сет із сильних колод мети;
- колода зіставляється з архетипом за збігом ≥6 карток; поза метою — `m: None`;
- `wi` — місце в знімку (кнопки поста), `power` 0..100, рівні — у порядку знімка;
- застосунок і пост середи беруть порядок із set_rank.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import set_rank as sr  # noqa: E402


def deck(base, wins=0, decided=0):
    return {"ids": list(range(base, base + 8)), "evo": [], "uses": decided or 1, "wins": wins, "decided": decided}


# Мета: сильні архетипи 0..300 (58%), слабкий 400 (40%).
arch = [dict(deck(b), uses=500, wins=w, decided=500) for b, w in
        ((0, 290), (100, 290), (200, 290), (300, 290), (400, 200))]

lucky = {"tag": "LUCKY", "wins": 6, "decided": 6,
         "decks": [deck(1000, 2, 2), deck(1100, 2, 2), deck(1200, 1, 1), deck(1300, 1, 1)]}
meta_player = {"tag": "META", "wins": 7, "decided": 12,
               "decks": [deck(0, 2, 3), deck(100, 2, 3), deck(200, 2, 3), deck(300, 1, 3)]}
weak_meta = {"tag": "WEAK", "wins": 6, "decided": 10,
             "decks": [deck(400, 2, 3), deck(1400), deck(1500), deck(1600)]}
out = sr.rank([lucky, weak_meta, meta_player], arch)
assert out[0]["tag"] == "META", ("сильні колоди мети — перші, хоч рахунок гравця скромніший",
                                 [(s["tag"], s["power"]) for s in out])
assert out[0]["meta_n"] == 4 and out[0]["wi"] == 2
luck = next(s for s in out if s["tag"] == "LUCKY")
assert luck["meta_n"] == 0 and all(d["m"] is None for d in luck["decks"]), "самоклепка — поза метою"
assert out[0]["decks"][0]["m"] == {"wr": 58, "n": 500}
assert all(0 <= s["power"] <= 100 for s in out)

# Збіг 6 із 8 — той самий архетип; 5 — уже ні.
near = dict(deck(0), ids=[0, 1, 2, 3, 4, 5, 900, 901])
far = dict(deck(0), ids=[0, 1, 2, 3, 4, 900, 901, 902])
idx = [(set(a["ids"]), a) for a in arch]
assert sr.match(near["ids"], idx) is arch[0] and sr.match(far["ids"], idx) is None

# Без мети — не падає, рівні лишаються в порядку знімка.
same = [{"tag": t, "wins": 3, "decided": 5, "decks": [deck(0)]} for t in "ABC"]
assert [s["tag"] for s in sr.rank(same, [])] == ["A", "B", "C"]
assert sr.rank([], arch) == [] and sr.rank(None, None) == []
assert "power" not in lucky and "wi" not in lucky, "знімок не міняється — лише копії"

# Кеш: той самий ключ — той самий результат без перерахунку.
k = ("t", 1)
assert sr.ranked_cached([lucky], arch, k) is sr.ranked_cached([], [], k)

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
app = src("miniapp/app.py")
assert app.count("set_rank.ranked_cached(") == 3, "/api/decks (два списки) і /api/deck_season"
wm = src("clan_bot/weekly_meta.py")
assert "set_rank.rank(r.get(\"war_sets\"), arch)" in wm and "set_rank.rank(w.get(\"war_sets\"), w.get(\"arch\"))" in wm
assert "_wi=s[\"wi\"]" in wm, "кнопка «Сет N» веде на місце в знімку"
html = src("miniapp/static/index.html")
assert html.count("_wi: x.wi != null ? x.wi : i") == 2
assert html.count("esc(dkSetDeckRes(d))") == 2 and html.count("return dkSetPower(x);") == 3
assert html.count("d_set_offmeta:") == 2 and html.count("d_set_power:") == 2, "обидві мови"
assert "«сила»" in src("clan_bot/longread.py") and "«сила» 0–100" in src("clan_bot/guide_content.py")
print("сила сетів: ok")

# --- «Прокачка сету»: дотик по сету — 4 колоди в одному листі (28.09.2026) ---------------------------
assert "][:32]" in app and "До 32 карток" in app, "/api/deckcost рахує весь сет одним запитом"
assert "function dkOpenSetCost(title, decks)" in html and "d.rows.slice(k * 8, k * 8 + 8)" in html
assert html.count("data-setcost=\"1\"") == 3, "кнопка в КВ-сетах мети, топ-1000 і «мій сет»"
assert "querySelectorAll('[data-cset], [data-wset], [data-tset], [data-msset]')" in html
assert html.count("d_sc_btn:") == 2 and html.count("d_sc_nolink:") == 2
print("прокачка сету: ok")

# --- ⓘ у КВ-сетах і біля «👑 лише Ultimate» веде в розділ гайда про КВ-сети (28.09.2026) -------------
assert html.count("gref('decks-warsets')") == 3 and "infoSheet(x[0], x[1], x[2] || gref('decks'))" in html
assert "dkInfoBtn('ult')" in html and html.count("d_ult_info:") == 2
assert '"id": "warsets"' in src("clan_bot/guide_content.py")
print("гайд КВ-сетів: ok")
