"""Дошка КВ /season (clan_bot/board_card.py, 05.10.2026; 06.10 — лише тижні одного сезону, зліва направо).

Стережемо: колонки — тижні сезону від 1-го, «зараз» останнім; тиждень минулого сезону не потрапляє;
тренування — без «зараз»; рядки — теперішній склад; «!» — був у клані й зіграв 0 колод; сума за сезон.
Мережу підміняємо: api_request і журнал гонок — заглушки.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import analytics, board_card  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402


def entry(season, section, parts, kind="standings"):
    clan = {"tag": "#AAA", "participants": [{"tag": t, "fame": f, "decksUsed": d} for t, f, d in parts]}
    return {"seasonId": season, "sectionIndex": section, kind: [{"clan": clan}]}


log = [entry(136, 3, [("#P1", 3200, 16), ("#P2", 0, 0)]), entry(136, 2, [("#P1", 2500, 14), ("#P2", 2000, 12)]),
       entry(136, 1, [("#P1", 3000, 16)]), entry(136, 0, [("#P1", 1000, 8)]), entry(135, 4, [("#P1", 900, 4)]),
       entry(135, 3, [("#P1", 5000, 16)])]
analytics._riverracelog_items = lambda clan_tag=None: log
db["clans"] = {"AAA": {"name": "Клан", "head": {"war_trophies": 5000}}}
db["players"] = {"P1": {"name": "Перший", "in_clan": True, "clan_tag": "AAA"},
                 "P2": {"name": "Другий", "in_clan": True, "clan_tag": "AAA"},
                 "OLD": {"name": "Пішов", "in_clan": False, "clan_tag": "AAA"}}

import clan_bot.sync_cw as sc  # noqa: E402

sc._resolve_cw_season_id = lambda race, clan_tag=None: 137
# тренування — п'ять завершених тижнів
analytics.api_request = lambda *a, **k: {"periodType": "training", "clans": []}
d = analytics.five_week_board_data("AAA")
assert [c["label"] for c in d["columns"]] == ["136-1", "136-2", "136-3", "136-4"], d["columns"]
assert d["pill"] == "Тренування"
r = {x["tag"]: x for x in d["rows"]}
assert set(r) == {"P1", "P2"}, "лише теперішній склад"
assert r["P1"]["total"] == 1000 + 3000 + 2500 + 3200 and r["P2"]["warn"] and not r["P1"]["warn"]
assert d["tiles"][1][2] == "1/2", "активність — за найсвіжішим тижнем (136-4: P2 0 колод)"
# бойовий тиждень нового сезону — лише «зараз»; 136-й у дошку не лізе
analytics.api_request = lambda *a, **k: {"periodType": "warDay", "sectionIndex": 0,
                                         "clans": [{"tag": "#AAA", "participants": [{"tag": "#P2", "fame": 900, "decksUsed": 4}]}]}
d = analytics.five_week_board_data("AAA")
assert [c["kind"] for c in d["columns"]] == ["now"], d["columns"]
assert d["columns"][0]["label"] == "137-1" and d["pill"] == "Річкова гонка"
assert d["tiles"][1][1] == "50%" and d["tiles"][1][2] == "1/2", d["tiles"]
imgs = analytics.five_week_board_image("AAA", bot_name="bot")
assert len(imgs) == 1 and imgs[0].getvalue()[:4] == b"\x89PNG", "мало гравців — одна картинка"
rows50 = [{"name": f"N{i}", "cells": [(2000, 16)] * 1, "total": 10000 - i, "warn": False} for i in range(48)]
two = board_card.render_pages("Клан", "AAA", "#AAA", d["columns"], rows50, d["tiles"], bot_name="bot")
assert len(two) == 2, "48 гравців — дві половини (інакше в Telegram дрібно)"
assert board_card._name("<c4>Нік</c>") == "Нік"
src = open(os.path.join(ROOT, "clan_bot", "sync_cw.py"), encoding="utf-8").read()
assert "five_week_board_image(clan_tag, lang, bot_name=_bot_username(), with_tags=True)" in src
print("дошка КВ сезону: ok")
