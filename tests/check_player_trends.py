"""
📈 Тренди гравців (clan_bot/player_trends.py, 15.10.2026): два окремі сигнали — колоди («грає менше») і
слава на колоду («грає слабше»), 🆕 новенькі, вийшлі з клану не показуються, колізей не рахується.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import player_trends as P  # noqa: E402


def wk(sec, players, colo=False):
    return {"season_id": 140, "section": sec, "is_colosseum": colo,
            "players": [{"t": t, "n": t, "f": f, "d": d} for t, f, d in players]}


# 8 тижнів, від старого до нового; архів віддає від свіжого — розвертаємо.
weeks = []
for i in range(8):
    late = i >= 5
    ps = [("#LAZY", 2400 if not late else 1200, 16 if not late else 8),       # колод удвічі менше
          ("#WEAK", 2900 if not late else 2200, 16),                             # колоди ті самі, слави менше
          ("#STEADY", 2700, 16),
          ("#GONE", 2500 if i < 6 else 0, 16 if i < 6 else 0)]
    if i >= 6:
        ps.append(("#NEWBIE", 2600, 16))
    weeks.append(wk(i, [p for p in ps if p[2]]))
weeks.insert(4, wk(9, [("#STEADY", 9000, 16)], colo=True))                     # колізей — мимо
rows = list(reversed(weeks))

t = P.trends(rows, roster=["LAZY", "WEAK", "STEADY", "NEWBIE"])
ps = t["players"]
assert len(t["weeks"]) == 8, "колізей не входить у тижні тренду"
assert "#GONE" not in ps, "хто вийшов — без тренду"
assert ps["#LAZY"]["status"] == "down" and ps["#LAZY"]["less"] == -1 and ps["#LAZY"]["weaker"] == 0, ps["#LAZY"]
assert ps["#WEAK"]["status"] == "down" and ps["#WEAK"]["weaker"] == -1 and ps["#WEAK"]["less"] == 0, ps["#WEAK"]
assert ps["#STEADY"]["status"] == "" and ps["#STEADY"]["decks_ch"] == 0
assert ps["#NEWBIE"]["status"] == "new" and ps["#NEWBIE"]["f"][:6] == [None] * 6, ps["#NEWBIE"]["f"]
assert ps["#LAZY"]["best"]["f"] == 2400 and ps["#LAZY"]["worst"]["f"] == 1200
assert t["median"]["fame"] > 0 and t["median"]["fpd"] > 0

# Молодий архів (половина складу «нова») — позначок 🆕 не ставимо.
young = [wk(i, [("#A%d" % k, 2000, 16) for k in range(10)] if i >= 5 else [("#OLD", 2000, 16)]) for i in range(8)]
t2 = P.trends(list(reversed(young)))
assert not any(v["status"] == "new" for v in t2["players"].values())

# Застосунок: API, фільтр і картка тренду, досьє в профілі.
app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '"trends": _safe_trends(tag),' in app and '"trend": _safe_player_trend(clan_tag, ptag),' in app
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
for s in ("function openTrendSheet(", "function trChart(", 'id="antf"', "function pfDossier(d)", "function dsRadar(",
          "function dsRing(", "let html = pfDossier(d);", "<div class=\"pfv2\">"):
    assert s in page, s
print("check_player_trends: ok")

# 20.10.2026: свайп униз закриває шторки, порівняння сезонів у досьє, вежа й CL іконками, кнопка «📍 наш клан»
for s in ("(function sheetSwipe()", "function pfSeasons(tr)", "pf-twi", "r.cl_icon", "me.className = 'totop tome'",
          "function rkTier(score)"):
    assert s in page, s
pp = open(os.path.join(ROOT, "clan_bot", "player_profile.py"), encoding="utf-8").read()
assert '"tower_icon":' in pp
ph = open(os.path.join(ROOT, "clan_bot", "player_history.py"), encoding="utf-8").read()
assert 'new["cli"] = _cli' in ph
print("check_player_trends (20.10): ok")
