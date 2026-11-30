"""КВ-сети «Мети КВ» — гравці топ-50 кланів КВ (deck_meta_run.clan_war_sets), погоджено 17.09.2026.

Стережемо:
- надійний відсоток (нижня межа Вілсона): «70% з 40» вище за «100% з 3», нуль боїв — 0;
- у сети йдуть лише гравці з 4+ КВ-колодами й 10+ боями 1 на 1; сет — 4 найуживаніші колоди;
- порядок — за надійним відсотком; лишаємо `keep` найкращих;
- 🏆 — місце з живого рейтингу; 👑 — Ultimate зараз АБО минулого сезону; профілі — лише для тих, хто лишився;
- минув час — 👑 «невідомо» (None), а не «ні»; живий рейтинг упав — сети все одно є;
- збір запам'ятовує нік і клан кожного гравця; застосунок віддає всі сети (тарифів немає).
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({"clans": {}}, open(os.environ["DB_FILE"], "w"))

from clan_bot import deck_meta_run as R  # noqa: E402

w = R.wilson_low
assert w(0, 0) == 0.0
assert w(28, 40) > w(3, 3), (w(28, 40), w(3, 3))
assert 0 < w(3, 3) < 1 and w(40, 40) < 1


def deck(uses, wins, decided, base):
    return {"ids": list(range(base, base + 8)), "evo": [], "uses": uses, "wins": wins, "decided": decided}


class Agg:
    def __init__(self, data):
        self.data = data
        self.only = None

    def own_decks(self, only=None):
        self.only = set(only or [])
        return {t: d for t, d in self.data.items() if t in self.only}


agg = Agg({
    # сильний: 30 з 40
    "AAA": [deck(12, 9, 12, 0), deck(10, 8, 10, 8), deck(10, 7, 10, 16), deck(8, 6, 8, 24), deck(1, 0, 1, 32)],
    # везучий: 3 з 3 на одній колоді, решта без 1v1 — менше 10 боїв, не проходить
    "BBB": [deck(3, 3, 3, 0), deck(2, 0, 0, 8), deck(2, 0, 0, 16), deck(2, 0, 0, 24)],
    # три колоди — не сет
    "CCC": [deck(20, 15, 20, 0), deck(20, 15, 20, 8), deck(20, 15, 20, 16)],
    # середній: 20 з 40
    "DDD": [deck(10, 5, 10, 0), deck(10, 5, 10, 8), deck(10, 5, 10, 16), deck(10, 5, 10, 24)],
    # ultimate минулого сезону, 12 з 16
    "EEE": [deck(4, 3, 4, 0), deck(4, 3, 4, 8), deck(4, 3, 4, 16), deck(4, 3, 4, 24)],
    # чужий гравець (не з прочитаних журналів) — не рахується
    "ZZZ": [deck(50, 50, 50, 0)] * 4,
})
stat = {"scanned": {"AAA", "BBB", "CCC", "DDD", "EEE"},
        "names": {"AAA": "Альфа", "DDD": "Дельта", "EEE": "Ехо"}, "clan_of": {"AAA": "C1", "DDD": "C2", "EEE": "C1"}}
calls = []


def api(path, params=None):
    calls.append(path)
    if path == "locations/global/pathoflegend/players":
        return {"items": [{"tag": "#DDD", "rank": 7}, {"tag": "#QQQ", "rank": 1}]}
    if path == "players/%23AAA":
        return {"currentPathOfLegendSeasonResult": {"leagueNumber": 7}}
    if path == "players/%23EEE":
        return {"currentPathOfLegendSeasonResult": {"leagueNumber": 3},
                "lastPathOfLegendSeasonResult": {"leagueNumber": 7}}
    if path == "players/%23DDD":
        return {"currentPathOfLegendSeasonResult": {"leagueNumber": 5}, "lastPathOfLegendSeasonResult": {"leagueNumber": 6}}
    return {}


rows = R.clan_war_sets(agg, stat, api, sleep_sec=0)
assert [r["tag"] for r in rows] == ["AAA", "EEE", "DDD"], [r["tag"] for r in rows]
a = rows[0]
assert a["name"] == "Альфа" and a["clan"] == "C1" and len(a["decks"]) == 4
assert [d["uses"] for d in a["decks"]] == [12, 10, 10, 8], "4 найуживаніші"
assert (a["wins"], a["decided"]) == (30, 40) and a["score"] == w(30, 40)
by = {r["tag"]: r for r in rows}
assert by["DDD"]["top_rank"] == 7 and by["AAA"]["top_rank"] is None
assert by["AAA"]["ult"] is True and by["EEE"]["ult"] is True and by["DDD"]["ult"] is False
assert "players/%23ZZZ" not in calls and "players/%23BBB" not in calls

calls.clear()
rows = R.clan_war_sets(agg, stat, api, sleep_sec=0, keep=1)
assert [r["tag"] for r in rows] == ["AAA"] and sum(1 for c in calls if c.startswith("players/")) == 1, calls

rows = R.clan_war_sets(agg, stat, api, sleep_sec=0, deadline=1)
assert all(r["ult"] is None for r in rows), "не встигли — невідомо"


def broken(path, params=None):
    if "pathoflegend" in path:
        raise RuntimeError("гра мовчить")
    return {}


rows = R.clan_war_sets(agg, stat, broken, sleep_sec=0)
assert len(rows) == 3 and all(r["top_rank"] is None for r in rows)

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
dm = src("clan_bot/deck_meta.py")
assert 'names[mtag] = str(m.get("name") or "")' in dm and '"names": names, "clan_of": clan_of' in dm
run = src("clan_bot/deck_meta_run.py")
assert 'snap["war_sets"] = clan_war_sets(' in run and "if max_time is None:" in run
app = src("miniapp/app.py")
assert 'world_sets = set_rank.ranked_cached(snap.get("war_sets"), snap.get("arch"), ("world", snap.get("generated")))' in app
assert "war_sets_locked" not in app and "limit_war_sets" not in app
ui = src("miniapp/static/index.html")
assert "dkRenderClanSets()" in ui and "data-ult" in ui and "x.top_rank" in ui and "x.ult" in ui
print("clan sets: ok")
