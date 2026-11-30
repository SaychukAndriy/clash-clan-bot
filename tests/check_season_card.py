"""📊 Картка сезону /season (clan_bot/season_card.py, 05.10.2026).

Стережемо: «За сезон» = тижні + поточний; тижні — свіжі першими; новенький лише з поточним тижнем теж у
таблиці; по 25 на сторінку; тренування/інший сезон — без колонки «Зараз»; зламалась картка — стара таблиця.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
from clan_bot import analytics, season_card  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

db["clans"] = {"AAA": {"name": "Клан", "head": {"war_trophies": 5000}}}
db["players"] = {"P1": {"name": "Перший", "in_clan": True, "clan_tag": "AAA"},
                 "P2": {"name": "Другий", "in_clan": True, "clan_tag": "AAA"},
                 "NEW": {"name": "Новенький", "in_clan": True, "clan_tag": "AAA"},
                 "OUT": {"name": "Чужий", "in_clan": True, "clan_tag": "BBB"}}
lb = [{"tag": "P1", "name": "Перший", "total_sum": 6000, "hist": [], "wk": [(3000, 16), (3000, 16)]},
      {"tag": "P2", "name": "Другий", "total_sum": 2000, "hist": [], "wk": [None, (2000, 12)]}]
cur = {"P1": (500, 4), "P2": (2500, 12), "NEW": (1800, 8), "OUT": (900, 4)}

rows = analytics.season_card_rows(lb, 2, cur, "AAA")
assert [r["tag"] for r in rows] == ["P1", "P2", "NEW"], rows          # чужий клан — ні
assert rows[0]["total"] == 6500 and rows[1]["total"] == 4500 and rows[2]["total"] == 1800
assert rows[1]["weeks"] == [(2000, 12), None], "свіжий тиждень першим"
assert rows[2]["weeks"] == [None, None] and rows[2]["cur"] == (1800, 8)

tiles = season_card.tiles_for(rows, {"war_trophies": 5000}, cur, roster={"P1", "P2", "NEW", "GONE"})
assert tiles[0] == ("Слава за сезон", "12 800"), tiles
assert tiles[1] == ("Активність", "75%"), "лише теперішній склад: OUT не рахується, GONE не грав"
assert tiles[3] == ("Кубки КВ", "5 000")

pages = analytics.create_analytics_images(136, lb, 2, clan_tag="AAA", current=cur)
assert len(pages) == 1 and pages[0].getvalue()[:4] == b"\x89PNG"
many = [{"tag": f"X{i}", "name": f"X{i}", "total_sum": 100 * i + 1, "hist": ["1"], "wk": [(100 * i + 1, 4)]}
        for i in range(60)]
assert len(analytics.create_analytics_images(136, many, 1, clan_tag="AAA")) == 1, "одна картинка на весь склад"

# Зламалась картка — стара таблиця, а не порожньо.
real = season_card.render_pages
season_card.render_pages = lambda *a, **k: 1 / 0
try:
    old = analytics.create_analytics_images(136, [dict(p, hist=["3000", "3000"]) for p in lb], 2, clan_tag="AAA")
    assert old, "запасна таблиця"
finally:
    season_card.render_pages = real

src = open(os.path.join(ROOT, "clan_bot", "sync_cw.py"), encoding="utf-8").read()
assert "clan_tag=clan_tag, current=_cur, lang=lang" in src
print("картка сезону: ok")
assert season_card._name("<c4>ФюрерSS</c>") == "ФюрерSS" and season_card._name("<c2>Kratos") == "Kratos"
print("кольорові коди в ніках: ok")
