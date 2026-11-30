"""
🏆 Топ 100 (clan_bot/deck_meta_run.py, 14.10.2026): реєстр усіх, хто будь-коли фінішував у топ-100 світу,
суворі умови для їхніх КВ-сетів, вкладка й значок «100» у застосунку. API гри підмінено.
"""
import os
import sys
import time

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import deck_meta_run as r  # noqa: E402

# сезони: від 2022-10 до минулого місяця, без поточного
oct14 = time.mktime((2026, 10, 14, 12, 0, 0, 0, 0, 0))
ss = r._closed_seasons(oct14)
assert ss[0] == "2026-09" and ss[-1] == "2022-10" and "2026-10" not in ss and len(ss) == 48, (ss[0], ss[-1], len(ss))

# реєстр: найкраще місце, скільки разів, порожній сезон — не позначаємо (спробуємо наступної ночі)
calls = []


def api(path, params=None):
    calls.append(path)
    if "2026-09" in path:
        return {"items": [{"tag": "#AAA", "name": "A", "rank": 40}, {"tag": "#BBB", "name": "B", "rank": 3}]}
    if "2026-08" in path:
        return {"items": [{"tag": "#AAA", "name": "A2", "rank": 7}]}
    return {}


reg = r.top100_registry(api, None, sleep_sec=0)
assert reg["seasons"] == ["2026-08", "2026-09"] or set(reg["seasons"]) == {"2026-08", "2026-09"}
assert reg["players"]["AAA"]["best"] == 7 and reg["players"]["AAA"]["season"] == "2026-08" and reg["players"]["AAA"]["n"] == 2
n0 = len(calls)
reg2 = r.top100_registry(api, reg, sleep_sec=0)
assert len(calls) - n0 == len(r._closed_seasons()) - 2, "відомі сезони вдруге не питаємо"


# суворі умови: 4 колоди, ≥ TOP100_MIN_DECIDED боїв, ≥ TOP100_MIN_META метових колод
def deck(n, w=2, d=3):
    return {"ids": list(range(n * 8, n * 8 + 8)), "evo": [], "uses": d, "wins": w, "decided": d}


class Agg:
    def own_decks(self, only=None):
        return {"AAA": [deck(0), deck(1), deck(2), deck(3)],                     # 12 боїв, усі метові — суворий
                "BBB": [deck(0, 1, 1), deck(1, 1, 1), deck(2, 1, 1), deck(3, 1, 1)],  # 4 бої — «мало боїв», добираємо
                "DDD": [deck(0, 1, 1), deck(1, 1, 1), deck(2, 1, 0), deck(3, 0, 0)],  # 2 бої — ні
                "CCC": [deck(10), deck(11), deck(12), deck(3)]}                    # лише 1 метова — ні


arch = [dict(deck(k), wins=10, decided=20, uses=5, share=1.0) for k in range(4)]
reg["players"]["CCC"] = {"best": 50, "season": "2025-01", "name": "C", "n": 1}
sets = r.top100_sets(Agg(), reg, arch, live_ranks={"AAA": 12})
assert [x["tag"] for x in sets] == ["AAA", "BBB"], [x["tag"] for x in sets]
assert sets[0]["best"] == 7 and sets[0]["top_rank"] == 12 and sets[0]["top100_n"] == 2
assert not sets[0]["few"] and sets[1]["few"], "добрані до 10 — з позначкою «мало боїв»"
reg["players"]["BBB"] = {"best": 3, "season": "2026-09", "name": "B", "n": 1}
# сет того самого гравця з кланів топ-50 КВ, де боїв більше, — замінює слабший
better = {"tag": "#BBB", "decks": [deck(0, 9, 10), deck(1), deck(2), deck(3)], "wins": 15, "decided": 19, "uses": 19}
sets2 = r.top100_sets(Agg(), reg, arch, extra_sets=[better])
assert next(x for x in sets2 if x["tag"] == "BBB")["few"] is False

# нічний прохід: топ-100 — після Ranked, збій не валить прохід
src = open(os.path.join(ROOT, "clan_bot", "deck_meta_run.py"), encoding="utf-8").read()
assert "collect_top100(api_get, cards, cutoff" in src and 'logger.error("топ-100: %s"' in src

# застосунок і API
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "['top100', 'd_t100', 2]" in page and ".chip.t100tab" in page and "@keyframes t100glow" in page
assert page.index("['top100', 'd_t100', 2]") < page.index("['cards', 'd_cards', 0]"), "«Картки» — у кінці ряду"
assert "function dkRenderTop100Decks(tp)" in page and "[data-t100by]" in page and ".chips.dk-tabs { flex-wrap: wrap;" in page
assert "function dkRenderTop100()" in page and "dkT100Badge(tag)" in page and "[data-tset]" in page
assert page.count("rows.filter(x => dkT100(x.tag)).concat(") == 2, "сети топ-100 — першими в мета й топ-1000"
app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '"top100": _top100_payload(),' in app
print("check_top100: ok")
