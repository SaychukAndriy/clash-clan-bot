"""Проти яких колод: бої 1 на 1 з журналів → архів клану → рядки архетипів.

Стережемо:
- агрегатор тримає бої лише на вимогу (світовий прохід не роздувається), без
  нічиїх і дуелей, з правильним переможцем;
- наш бік визначається складом клану, хоч у журналі він «opponent»;
- той самий бій із двох журналів чи двох проходів рахується раз;
- старші за вікно випадають, а разом із ними й колоди з таблиці;
- суперник групується за ударною карткою в порядку списку (Lava раніше за
  Balloon); без ударної й замалі групи — «інші»;
- кожна назва зі списку є в справжньому каталозі гри;
- рядок архетипу — від 5 боїв, «краще/найважче» — від 3, і гравець не
  опиняється в обох списках.
"""
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from clan_bot import matchups as mu  # noqa: E402


class _Logger:
    def __getattr__(self, _):
        return lambda *a, **k: None


src = io.open(os.path.join(ROOT, "clan_bot/deck_meta.py"), encoding="utf-8").read()
src = "\n".join(l for l in src.split("\n") if not l.startswith("from .logging_config"))
M = {"module_logger": lambda *a, **k: _Logger(), "__name__": "m"}
exec(compile(src, "deck_meta.py", "exec"), M)   # noqa: S102
AGG = M["Aggregator"]

NOW = int(time.time())
DAY = 86400
OURS = [26000000 + i for i in range(8)]
META1 = [26000100 + i for i in range(8)]            # архетип №1 мети
META2 = [26000200 + i for i in range(8)]
RARE = [26000300 + i for i in range(8)]
NEAR1 = META1[:6] + [26000900, 26000901]            # 6 із 8 — той самий архетип


def stamp(ts):
    return time.strftime("%Y%m%dT%H%M%S.000Z", time.gmtime(ts))


def side(tag, ids, crowns):
    return {"tag": tag, "crowns": crowns, "cards": [{"id": i} for i in ids]}


def fight(ts, a, a_ids, b, b_ids, ca, cb, btype="riverRacePvP"):
    return {"type": btype, "battleTime": stamp(ts),
            "team": [side(a, a_ids, ca)], "opponent": [side(b, b_ids, cb)]}


# --- 1. Агрегатор -----------------------------------------------------------
plain = AGG(champion_ids=set())
plain.add_battle(fight(NOW, "#A", OURS, "#X", META1, 1, 0))
assert plain.matches is None, "без keep_matches бої в пам'яті не тримаємо"

agg = AGG(champion_ids=set(), keep_matches=True)
agg.add_battle(fight(NOW - 100, "#A", OURS, "#X", META1, 2, 1))       # A виграв
agg.add_battle(fight(NOW - 100, "#X", META1, "#A", OURS, 1, 2))       # той самий бій з журналу X
agg.add_battle(fight(NOW - 200, "#Y", META2, "#B", OURS, 3, 0))       # B у журналі суперником, програв
agg.add_battle(fight(NOW - 300, "#A", OURS, "#Z", RARE, 1, 1))        # нічия
agg.add_battle({"type": "riverRaceDuel", "battleTime": stamp(NOW - 400),
                "team": [side("#A", OURS + META2, 2)], "opponent": [side("#Q", META1 + RARE, 1)]})
assert len(agg.matches) == 2, agg.matches
won = {m[1]: m[5] for m in agg.matches}
assert won["A"] is True and won["Y"] is True, agg.matches

# --- 2. Архів: наш бік, дублікати, вікно ----------------------------------------
rec, added = mu.merge({}, agg.matches, {"A", "B"}, now=NOW)
assert added == 2 and len(rec["b"]) == 2
rows = sorted(rec["b"].values(), key=lambda r: r[1])
assert rows[0][1] == "A" and rows[0][4] == 1 and rec["decks"][rows[0][3]] == sorted(META1)
assert rows[1][1] == "B" and rows[1][4] == 0 and rec["decks"][rows[1][2]] == sorted(OURS), \
    "B був суперником у журналі, але він наш — його бік мусить стати нашим"

rec2, added2 = mu.merge(rec, agg.matches, {"A", "B"}, now=NOW + 60)
assert added2 == 0 and len(rec2["b"]) == 2, "повторний прохід не має дублювати бої"
assert rec2["first"] == rec["first"], "дата початку накопичення не має зсуватись"

old = [(NOW - 40 * DAY, "A", tuple(OURS), "W", tuple(RARE), True)]
rec3, _ = mu.merge(rec2, old, {"A", "B"}, now=NOW + 120)
assert len(rec3["b"]) == 2, "бій старший за вікно мав випасти одразу"
assert sorted(RARE) not in rec3["decks"], "колоди старих боїв не мають лишатись у таблиці"

both_ours = [(NOW, "A", tuple(OURS), "B", tuple(META1), True)]
assert mu.merge({}, both_ours, {"A", "B"}, now=NOW)[1] == 0, "бій між своїми — не бій проти колоди"

# --- 3. Розбір за ударною карткою ---------------------------------------------------
HOG, BALLOON, LAVA, KNIGHT = 26000021, 26000006, 26000029, 26000000
CAT = {str(HOG): ["Hog Rider", 4], str(BALLOON): ["Balloon", 5], str(LAVA): ["Lava Hound", 7],
       str(KNIGHT): ["Knight", 3]}
assert mu.win_order(CAT) == [LAVA, BALLOON, HOG], "порядок — за списком, а не за каталогом"

FILL = [26000500 + i for i in range(7)]
HOG1 = [HOG] + FILL
HOG2 = [HOG] + FILL[:6] + [26000600]
LAVALOON = [LAVA, BALLOON] + FILL[:6]
PLAIN = [KNIGHT] + FILL
matches = []
k = 0


def add(tag, opp_ids, win, n=1):
    global k
    for _ in range(n):
        k += 1
        matches.append((NOW - k, tag, tuple(OURS), "E%d" % k, tuple(opp_ids), win))


add("A", HOG1, True, 3)         # A проти Хогу: 3–0
add("B", HOG1, False, 1)
add("B", HOG2, False, 2)        # B проти Хогу (інша колода): 0–3
add("C", HOG1, True, 1)         # C: 1 бій — у списки не йде
add("A", LAVALOON, True, 4)     # Lava+Balloon — група Lava Hound, лише 4 бої
add("A", PLAIN, False, 6)       # без ударної картки — «інші», хоч боїв і багато

rec, _ = mu.merge({}, matches, {"A", "B", "C"}, now=NOW)
out = mu.summary(rec, CAT, {"A": "Альфа", "B": "Бета"}, now=NOW)
assert out["battles"] == 17 and out["wins"] == 8 and out["players"] == 3, out
assert len(out["arch"]) == 1, out["arch"]
row = out["arch"][0]
assert row["card"] == HOG and row["n"] == 7 and row["w"] == 4 and row["kinds"] == 2, row
assert row["ids"] == sorted(HOG1), "приклад — найчастіша точна колода групи"
assert [p["name"] for p in row["best"]] == ["Альфа"], row["best"]
assert [p["name"] for p in row["worst"]] == ["Бета"], row["worst"]
assert out["other"] == {"n": 10, "w": 4}, out["other"]   # 4 Lava + 6 без ударної

# Кожна назва списку є в справжньому каталозі гри — інакше група тихо зникне.
world = os.path.join(ROOT, "archive", "deck_meta", "world.json")
if os.path.exists(world):
    import json
    cat = json.load(open(world, encoding="utf-8")).get("catalog") or {}
    known = {v[0] for v in cat.values()}
    lost = [n for n in mu.WIN_CONDITIONS if n not in known]
    assert not lost, "ударних карток немає в каталозі (перейменували?): %s" % lost

print("проти колод: бої на вимогу, наш бік за складом, без дублів, вікно, ударні картки й пороги")
