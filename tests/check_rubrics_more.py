"""
Нові рубрики каналу (15.10.2026, clan_bot/channel_rubrics.py): 🧩 «Що качати» (неділя), 🛡 «Контра тижня» (вівторок,
пари архетипів — clan_bot/world_matchups.py), 🇺🇦 «Рух рейтингу України» (понеділок). Без даних — поста немає.
"""
import os
import sys
import time

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import channel_rubrics as R, world_matchups as M  # noqa: E402


def arch(base, share, wins, decided):
    return {"ids": list(range(base, base + 8)), "evo": [], "share": share, "wins": wins, "decided": decided,
            "uses": int(share * 100)}


A, B, C, D = arch(0, 5.0, 480, 1000), arch(100, 4.0, 400, 1000), arch(200, 3.0, 300, 500), arch(300, 2.0, 50, 100)
world = [A, B, C, D]

# --- пари: лише бої новіші за позначку, порядок пари не важить, свої дзеркала — мимо
m = [(100, "p1", tuple(range(100, 108)), "p2", tuple(range(0, 8)), True)] * 20 \
    + [(101, "p1", tuple(range(0, 8)), "p2", tuple(range(100, 108)), True)] * 4 \
    + [(102, "p1", tuple(range(0, 8)), "p2", tuple(range(0, 8)), True)]
st, added = M.update({}, m, world, now=1_800_000_000)
assert added == 24 and st["ts"] == 102, (added, st["ts"])
st2, added2 = M.update(st, m, world, now=1_800_000_000)
assert added2 == 0, "ті самі бої вдруге не рахуємо"
k = M.arch_key(A) + "|" + M.arch_key(B)
assert st["days"]["2027-01-15"][k] == [4, 24], st["days"]
c = M.counter(st, world, A)
assert c and c["arch"] is B and c["wins"] == 20 and c["n"] == 24 and c["wr"] == 83, c
assert M.counter(st, world, A, min_n=30) is None, "замало боїв — контри немає"
t = M.pick_target(st, world)
assert t["target"] is A, "мішень — найпопулярніша, для якої є контра"
assert M.pick_target(st, world, recent=[M.arch_key(A)]) is None or M.pick_target(st, world, recent=[M.arch_key(A)])["target"] is not A
cap = R.counter_caption(c, {})
assert "Контра тижня" in cap and "20 перемог із 24" in cap and "83%" in cap

# --- 🧩 що качати: картки з найбільшої кількості сильних колод
shared = [arch(0, 3.0, 300, 500) for _ in range(6)]
for n, a in enumerate(shared):
    a["ids"] = [1, 2, 3] + list(range(1000 + 10 * n, 1005 + 10 * n))
w = {"generated": int(time.time()), "arch": shared, "war_sets": []}
u = R.upgrade_pick(w)
assert u and sorted(c for c, _p, _n in u["cards"]) == [1, 2, 3] and u["set"] is None, u
u2 = R.upgrade_pick(w, recent=[u["key"]])
assert u2 and u2["key"] != u["key"], "ті самі три картки — не підряд"
assert R.upgrade_pick({"generated": 1, "arch": shared}) is None, "старий знімок — поста немає"
assert "Що качати цього тижня" in R.upgrade_caption(u, {"1": ["Knight", 3, "common"]})

# --- 🇺🇦 рейтинг: без тижня історії — поста немає
from clan_bot import archive_store  # noqa: E402

archive_store.rankings = lambda: {"days": [{"d": "2026-10-15", "g": [], "ua": [["X", 5000]]}], "meta": {}}
assert R.uarank_post("bot", {}) is None
archive_store.rankings = lambda: {"meta": {"X": ["Клан X", 0, 50, "UA"], "Y": ["Клан Y", 0, 50, "UA"]},
                                  "days": [{"d": "2026-10-08", "g": [], "ua": [["Y", 5000], ["X", 4990]]},
                                           {"d": "2026-10-15", "g": [], "ua": [["X", 5100], ["Y", 5050]]}]}
p = R.uarank_post("bot", {})
assert p and "🥇 Клан X" in p[1] and "▲1" in p[1] and "🚀 Злетіли" in p[1] and "#рейтинг_україни" in p[1], p[1]

# --- розклад і /channel
kinds = {r["kind"]: (r["weekday"], r["hour"]) for r in R.RUBRICS}
assert kinds == {"gem": (4, 18), "upgrade": (6, 18), "counter": (1, 18), "uarank": (0, 13)}, kinds
nc = open(os.path.join(ROOT, "clan_bot", "news_channel.py"), encoding="utf-8").read()
assert 'callback_data=f"{CB}test_counter"' in nc and 'kind in ("upgrade", "counter", "uarank")' in nc
run = open(os.path.join(ROOT, "clan_bot", "deck_meta_run.py"), encoding="utf-8").read()
assert "keep_matches=max_time is None" in run and "record_world_matchups(agg.matches, snap)" in run
print("check_rubrics_more: ok")
