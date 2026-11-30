"""
17.11.2026: КВ-досьє за сезонами — разом із колізеєм (player_trends.season_series); «Серія зараз» — без «−1»;
«Гонка → По днях» — найсвіжіший день угорі, попередні згорнуті.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("DB_FILE", os.path.join(ROOT, "miniapp_preview_db.json"))

from clan_bot.player_trends import season_series  # noqa: E402

rows = [  # від свіжого до старого, як cw_week_archive_rows
    {"season_id": 138, "section": 0, "players": [{"t": "#A", "f": 1900, "d": 11}]},
    {"season_id": 137, "section": 3, "is_colosseum": True, "players": [{"t": "#A", "f": 3000, "d": 16}]},
    {"season_id": 137, "section": 2, "players": [{"t": "#B", "f": 100, "d": 1}]},
    {"season_id": 137, "section": 1, "players": [{"t": "#A", "f": 3050, "d": 16}]},
    {"season_id": 137, "section": 0, "players": [{"t": "#B", "f": 1, "d": 1}]},
    {"season_id": 136, "section": 3, "players": []},
]
s = season_series(rows, "A")
assert [w["s"] for w in s["weeks"]] == [137, 137, 137, 137, 138], s["weeks"]
assert [w["c"] for w in s["weeks"]] == [False, False, False, True, False], "колізей у сезоні, позначений"
assert s["f"] == [None, 3050, 0, 3000, 1900] and s["d"] == [None, 16, 0, 16, 11], s
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "const sv = tr.all && (tr.all.weeks || []).length ? tr.all : tr;" in page and "weeks[i].c ? 'c' :" in page
assert "t('pf_st_streak_w')" in page and "(s.streak > 0 ? '+' : '−')" not in page
assert "d.days_detail.slice().sort((x, y) => y.day - x.day)" in page and "t('r_prevdays'" in page
print("досьє за сезонами, серія, дні гонки: ok")
