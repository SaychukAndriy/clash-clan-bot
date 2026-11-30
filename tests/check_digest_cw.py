"""«Твій тиждень КВ» у понеділковому підсумку (weekly_digest.cw_week_block), 27.09.2026.

Стережемо:
- колоди, слава, слава на колоду проти клану, місце серед тих, хто грав, 🔥 вогник;
- немає свіжого тижня в архіві (гра ще не віддала гонку) — блоку немає, а не минулий тиждень;
- не грав — блоку немає;
- КВ іде першою в підписі, перед боями на кубки.
"""
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w"))

from clan_bot import cw_week_archive as cwa  # noqa: E402
from clan_bot import weekly_digest as wd  # noqa: E402

NOW = 1_790_000_000
row = {"saved_ts": NOW - 3600, "fame_per_deck": 170.0, "is_colosseum": False, "players": [
    {"t": "A", "f": 3200, "d": 16}, {"t": "ME", "f": 2900, "d": 16}, {"t": "B", "f": 1000, "d": 8}]}
cwa.cw_week_archive_rows = lambda tag, limit=None: [row]
db = {"cw_streak": {"ME": {"n": 23, "best": 40}}}
p = {"clan_tag": "#AAA"}

lines = wd.cw_week_block(db, "ME", p, "uk", now=NOW)
flat = "\n".join(lines)
assert lines[0] == "⚔️ Твій тиждень КВ", lines
assert "Колоди: 16/16 · слава: 2" in flat, flat
assert "Слава на колоду: 181.2 — вище за клан (170.0)" in flat, flat
assert "Місце в клані: 2 з 3" in flat
assert "🔥 Вогник: 23 дні поспіль · рекорд 40" in flat
assert wd.cw_week_block(db, "NOPE", p, "uk", now=NOW) == [], "не грав — блоку немає"
row["saved_ts"] = NOW - 5 * 86400
assert wd.cw_week_block(db, "ME", p, "uk", now=NOW) == [], "старий тиждень замість щойно завершеного — ні"
row["saved_ts"] = NOW - 3600
row["is_colosseum"] = True
assert "(Колізей)" in wd.cw_week_block(db, "ME", p, "uk", now=NOW)[0]
assert "Your war week" in wd.cw_week_block(db, "ME", p, "en", now=NOW)[0]

stats = {"from": "2026-09-14", "to": "2026-09-21", "battles": 10, "wins": 6, "losses": 4, "trophies_delta": 30,
         "trophies": 9000}
cap = wd.caption("Нік", stats, None, "uk", ["⚔️ Твій тиждень КВ", "Колоди: 16/16"])
assert cap.index("Твій тиждень КВ") < cap.index("Боїв"), "КВ — першою"
src = open(os.path.join(ROOT, "clan_bot/weekly_digest.py"), encoding="utf-8").read()
assert "cw_week_archive_sync(ctag, force=True)" in src, "свіжа гонка — в архів до підсумку"
print("тиждень КВ у підсумку: ok")
