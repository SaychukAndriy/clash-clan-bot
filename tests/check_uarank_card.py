"""
🇺🇦 «Рух рейтингу» картинкою (clan_bot/uarank_card.py, 24.11.2026) і 🔔 підписка на мету (clan_bot/meta_subs.py).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import templates_db  # noqa: E402

templates_db.set_read_only(True)
from clan_bot import uarank_card as U  # noqa: E402


def log(tag, score, change, parts, finish="19691231T235959.000Z"):
    return {"createdDate": "20261123T093205.000Z", "standings": [
        {"rank": 1, "trophyChange": change, "clan": {"tag": "#" + tag, "clanScore": score, "finishTime": finish,
                                                     "participants": parts}}]}


P = lambda n, f, d: {"name": n, "fame": f, "decksUsed": d}  # noqa: E731
logs = {
    "AAA": log("AAA", 5000, 20, [P("a1", 3600, 16), P("a2", 3000, 16)]),
    "BBB": log("BBB", 5010, -20, [P("b1", 3600, 15)], finish="20261122T093203.000Z"),   # фініш за 3 дні
    "CCC": log("CCC", 4900, 20, [P("c1", 2000, 16)], finish="20261123T080000.000Z"),    # останній день — не пишемо
}
rows = [{"r": 1, "tag": "BBB", "name": "Bee", "badge": 1, "score": 5010, "dr": 0},
        {"r": 2, "tag": "AAA", "name": "Ay ✨", "badge": 2, "score": 5000, "dr": 1},
        {"r": 3, "tag": "CCC", "name": "Cee", "badge": 3, "score": 4900, "dr": None},
        {"r": 4, "tag": "DDD", "name": "Dee", "badge": 4, "score": 4800, "dr": 0}]
data = U.collect(rows, lambda t: logs.get(t))
c = data["clans"]
assert [x["tag"] for x in c] == ["AAA", "BBB", "CCC"], "порядок — за кубками ПІСЛЯ тижня (5020 > 4990)"
assert c[0]["score"] == 5020 and c[0]["fame"] == 6600 and c[0]["decks"] == 32 and c[0]["best"][0]["name"] == "a1"
assert c[0]["move"] == 2 and c[1]["move"] == -1 and c[2]["move"] is None, [x["move"] for x in c]
assert c[1]["finish_days"] == 3 and c[2]["finish_days"] is None and c[0]["finish_days"] is None
assert [p["name"] for p in data["mvp"]] == ["b1", "a1"], "рівні за славою — менше колод вище"
assert U.collect(rows, lambda t: None) is None

png = U.render(data, "17.11–24.11", {"AAA"}, lambda b: None)
assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 5000
cap = U.caption(data, {"up": [], "down": []}, {"AAA"})
assert "🥇 <b>Ay ✨ 🤖</b>" in cap and "🥈 <b>Bee</b>" in cap and "Злетіли" not in cap and "слава" not in cap, cap

# 🔔 кнопка під постом мети і маршрут /start metaon
src = lambda p: open(os.path.join(ROOT, p), encoding="utf-8").read()  # noqa: E731
assert "start=metaon" in src("clan_bot/news_channel.py") and "meta_subs.broadcast(" in src("clan_bot/news_channel.py")
assert "meta_subs.START_ON" in src("clan_bot/handlers_commands.py")
assert 'START_ON = "metaon"' in src("clan_bot/meta_subs.py")
print("Рух рейтингу картинкою й підписка на мету — ok")
