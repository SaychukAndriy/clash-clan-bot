"""
🌍 Рейтинги кланів (clan_bot/clan_rankings.py, 15.10.2026): щоденний знімок, рух за тиждень, ліга 5K,
сусіди й висновок «чого бракує», колізей і «відпустки» не рахуються. API гри підмінено.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import clan_rankings as R  # noqa: E402


def item(tag, rank, score, cc="UA"):
    return {"tag": "#" + tag, "name": tag, "rank": rank, "clanScore": score, "members": 50, "badgeId": 16000000,
            "location": {"countryCode": cc}}


old = [item("A", 1, 6000), item("B", 2, 5500), item("US", 3, 5100), item("C", 4, 4900)]
new = [item("A", 1, 6050), item("US", 2, 5600), item("B", 3, 5400), item("C", 4, 4950)]
st = R.snapshot(old, old, {}, today="2026-10-08")
st = R.snapshot(new, new, st, today="2026-10-15")
st = R.snapshot(new, new, st, today="2026-10-15")                # той самий день — заміна, не дубль
assert [d["d"] for d in st["days"]] == ["2026-10-08", "2026-10-15"]

v = R.view(st, "g", ours=["US"])
tags = [r["tag"] for r in v["rows"]]
assert tags == ["A", "US", "B"], tags                             # C (4950) — нижче ліги 5K
us = v["rows"][1]
assert us["dr"] == 1 and us["ds"] == 500 and us["ours"], us
assert v["since"] == "2026-10-08"
mv = R.movers(v["rows"])
assert mv["up"][0]["tag"] == "US" and mv["down"][0]["tag"] == "B"
assert R.position(st, "#US")["g"] == {"r": 2, "dr": 1}
assert len(R.view(st, "ua", ours=["US"])["rows"]) == 4           # Україна — без порогу 5K

above, below, kind = R.neighbors(st, "US", side=1)
assert above == ["A"] and below == ["B"] and kind == "g"


def race(sid, sec, clans):
    return {"seasonId": sid, "sectionIndex": sec, "standings": [
        {"rank": r, "trophyChange": 20, "clan": {"tag": "#" + t, "participants": [
            {"fame": fame // 50, "decksUsed": decks // 50} for _ in range(50)]}} for t, r, fame, decks in clans]}


# журнал: два звичайні тижні, колізей сезону 100 (останній тиждень завершеного сезону) і «відпустка»
log = [race(101, 0, [("US", 1, 140000, 800), ("W", 2, 150000, 800)]),
       race(100, 3, [("US", 1, 999999, 800)]),                                 # колізей — мимо
       race(100, 2, [("US", 2, 120000, 750), ("W", 1, 160000, 800)]),
       race(100, 1, [("US", 3, 30000, 200)])]                                   # 200 колод — не грали
s = R.week_stats(log, "US")
assert s["weeks"] == 2 and s["decks"] == 775 and s["rank"] == 1.5, s
w = R.race_winners(log, "US")
assert w["weeks"] == 2 and w["fpd"] == 193.8, w

# висновок: менше колод, на колоду не слабші → «лише тому, що грають на N колод більше»
line = R.gap_line({"fame": 120000, "decks": 700, "fpd": 171.4}, {"fame": 128000, "decks": 760, "fpd": 168.4})
assert "лише тому" in line and "60 колод" in line, line
line = R.gap_line({"fame": 120000, "decks": 760, "fpd": 157.9}, {"fame": 128000, "decks": 760, "fpd": 168.4})
assert "резерв у силі" in line, line
assert "на рівні" in R.gap_line({"fame": 130000, "decks": 760, "fpd": 171}, {"fame": 128000, "decks": 760, "fpd": 168})
assert R._decks_uk(42) == "колоди" and R._decks_uk(11) == "колод" and R._decks_uk(21) == "колоду"

# знімок і сусіди з підміненим API
saved = {}
from clan_bot import archive_store  # noqa: E402

archive_store.rankings = lambda: saved.get("s", {})
archive_store.save_rankings = lambda s: saved.__setitem__("s", s) or True
calls = []
assert R.snapshot_job(lambda path, params: calls.append(path) or {"items": new})
assert len(calls) == 2 and saved["s"]["days"]
assert R.peers_job(lambda tag: log if tag == "US" else [], ["US"])
c = R.compare(saved["s"], "US")
assert c and c["us"]["weeks"] == 2 and c["winners"]["weeks"] == 2

# 16.10.2026: ліга 4K, країна клану, найближчий клан вище/нижче з назвою, картка клану за 4 тижні
st4 = R.snapshot(new, new, {}, today="2026-10-15", countries={57000218: [item("ES1", 1, 4100, "ES")]})
assert [r["tag"] for r in R.view(st4, "g4")["rows"]] == ["C"], "4K — від 4000 до 4999"
assert [r["tag"] for r in R.view(st4, "c57000218")["rows"]] == ["ES1"], "рейтинг країни клану"
assert R.position(st4, "C")["league"] == "g4" and R.position(st4, "US")["league"] == "g"
assert c["near_above"] is None or "name" in c["near_above"]
cw = R.clan_weeks(log, "US", n=4)
assert len(cw) == 4 and cw[0]["w"] == 1 and cw[1]["colo"], cw
sm = R.weeks_summary(cw)
assert sm["wins"] == 2 and sm["fpd"], sm
assert "«Клан X» набирає" in R._named("Сусіди вище набирають ~1 медалей", {"name": "Клан X"})

# підключено: розклад, API, екран
sch = open(os.path.join(ROOT, "clan_bot", "scheduler.py"), encoding="utf-8").read()
assert "schedule.every(1).hours.do(_rankings_cycle)" in sch
app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '@app.get("/api/rankings")' in app and '@app.get("/api/rank_clan")' in app
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
for s in ("async function tabRankings(tok)", "if (anMode === 'rank') return tabRankings(tok);", "function rkCompare(c)",
          "rk_c_win:"):
    assert s in page, s
print("check_clan_rankings: ok")
