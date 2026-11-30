"""«Топ світу 1000» (погоджено 17.09.2026): топ-1000 гравців, поріг 5 ігор, 5–9 ігор — «мало ігор» у кінці.

Пробний прохід на сервері: 274 с при 1000 запитах, 268 колод від 5 ігор, 221 від 10. Стережемо
числа, щоб їх не повернули мовчки, і те, що позначка доходить до екрана.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731

run = src("clan_bot/deck_meta_run.py")
assert "RANKED_PLAYERS = 1000" in run and "RANKED_MIN_USES = 5" in run and "RANKED_FEW_USES = 10" in run
assert 'snap["few_uses"] = RANKED_FEW_USES' in run
assert "RANKED_BUDGET_SEC = 12 * 60" in run, "бюджет має вміщати ~275 с проходу із запасом"
app = src("miniapp/app.py")
assert '"few_uses": ranked.get("few_uses") or 0' in app
ui = src("miniapp/static/index.html")
assert "'Топ світу 1000'" in ui and "'World top 1000'" in ui and "Топ світу 500'" not in ui
assert "(few(x) - few(y)) || (y.uses - x.uses)" in ui and "t('d_few')" in ui, "«мало ігор» — у кінці"
guide = src("clan_bot/guide_content.py")
assert "Топ світу 500" not in guide and "World top 500" not in guide

# Живий рейтинг поточного сезону — першим; порожній — відступ до закритих сезонів.
import json as _json  # noqa: E402
import tempfile as _tf  # noqa: E402
import time as _time  # noqa: E402

os.environ.setdefault("DB_FILE", os.path.join(_tf.mkdtemp(), "db.json"))
if not os.path.exists(os.environ["DB_FILE"]):
    _json.dump({"clans": {}}, open(os.environ["DB_FILE"], "w"))
from clan_bot import deck_meta  # noqa: E402

asked = []


def live_api(path, params=None):
    asked.append(path)
    if path == "locations/global/pathoflegend/players":
        return {"items": [{"tag": "#AAA", "name": "Живий"}, {"tag": "#BBB", "name": "Другий"}]}
    return {"items": [{"tag": "#OLD", "name": "Серпневий"}]}


season, tags, names = deck_meta.top_ranked_players(1000, live_api)
assert tags == ["#AAA", "#BBB"] and names["AAA"] == "Живий" and season == _time.strftime("%Y-%m", _time.gmtime())
assert asked == ["locations/global/pathoflegend/players"], "закриті сезони не питаємо, коли живий є"


def closed_api(path, params=None):
    if path == "locations/global/pathoflegend/players":
        return {"items": []}
    return {"items": [{"tag": "#OLD", "name": "Серпневий"}]} if "rankings/players" in path else {}


season, tags, names = deck_meta.top_ranked_players(1000, closed_api)
assert tags == ["#OLD"], "живий порожній — відступ до закритого сезону"
assert "WORLD_SET_MIN_DECKS = 4" in run and '"score": wilson_low(wins, decided)' in run
print("ranked top: ok")
