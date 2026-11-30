"""
▲▼ Рух у рейтингу за тиждень (clan_bot/rating_moves.py, 12.10.2026).
"""
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import rating_moves as rm  # noqa: E402

rm.DIR = tempfile.mkdtemp(prefix="rmoves_")


def meta(season, section):
    return {"week_metas": [{"season_id": season, "section_index": section}]}


def rows(*tags):
    return [{"tag": "#" + t, "name": t, "analytics": 200 - i} for i, t in enumerate(tags)]


assert rm.week_key(meta(137, 0)) == "137_0" and rm.week_key({}) is None
assert rm.label(3) == "▲3" and rm.label(-2) == "▼2" and rm.label(0) == "=" and rm.label(None) == "нов."

# перший тиждень — порівнювати нема з чим
assert rm.remember("AAA", rows("A", "B", "C", "D"), meta(137, 0), now=100)
assert rm.moves("AAA", rows("A", "B", "C", "D"), meta(137, 0)) == {}
# той самий тиждень перераховано (хтось вийшов) — знімок оновлено, рух усе ще порожній
assert rm.remember("AAA", rows("B", "A", "C", "D"), meta(137, 0), now=200)
assert rm.moves("AAA", rows("B", "A", "C", "D"), meta(137, 0)) == {}

# новий тиждень (було B, A, C, D): C піднявся на 2, B, A й D опустились на 1, E новенький
now = rows("C", "B", "A", "E", "D")
m = rm.moves("AAA", now, meta(137, 1))
assert m == {"C": 2, "B": -1, "A": -1, "E": None, "D": -1}, m
rm.attach("AAA", now, meta(137, 1))
assert [r.get("move") for r in now] == [2, -1, -1, None, -1]
# порівнюється з ОСТАННІМ знімком попереднього тижня (B був 1-м, A — 2-м)
assert rm.moves("AAA", rows("A", "B"), meta(137, 1)) == {"A": 1, "B": -1}

# старі тижні прибираються
for k in range(15):
    rm.remember("BBB", rows("A"), meta(140, k), now=1000 + k)
assert len(rm.load("BBB")["weeks"]) == rm.KEEP

# картинка /rating з колонкою «±» малюється (і без неї — як доти)
from clan_bot.analytics import create_rating_images  # noqa: E402

base = [{"tag": f"#T{i}", "name": f"Гравець {i}", "level": 2000, "weeks_played": 5, "weeks_total": 5,
         "total_sum": 14000 - i * 100, "analytics": 190 - i} for i in range(30)]
assert create_rating_images([dict(r) for r in base], clan_label="X")
with_moves = [dict(r, move=[3, -2, 0, None][i % 4]) for i, r in enumerate(base)]
imgs = create_rating_images(with_moves, clan_label="X")
assert imgs and len(imgs[0].getvalue()) > 10000

# «Тиждень гравця»: стрілка в підписі
from clan_bot import week_card as wc  # noqa: E402

assert wc.move_label(4) == "▲4"
src = open(os.path.join(ROOT, "clan_bot", "week_card.py"), encoding="utf-8").read()
assert "за тиждень)" in src and "rating_moves.moves(ctag, rr[0], rr[1])" in src
assert "return rows, rec.get(\"period_meta\")" in src, "rating_rows віддає й період — без нього тижня не визначити"
rc = open(os.path.join(ROOT, "clan_bot", "rating_cache.py"), encoding="utf-8").read()
assert "rating_moves.remember(tag, stats, meta)" in rc
print("check_rating_moves: ok")
