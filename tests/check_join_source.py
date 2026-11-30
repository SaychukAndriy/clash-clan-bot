"""
Звідки прийшов гравець (sync_cw._cw_rotation_source_line, 20.10.2026): ротація — лише клан того самого альянсу
й вихід не давніше 7 днів; давніше — повернення; клан бота з іншого альянсу — не ротація. Під ніком — «👤 @tg».
"""
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w", encoding="utf-8"))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from clan_bot import alliance, member_changes, sync_cw  # noqa: E402
from clan_bot import cw_rotation  # noqa: E402

D = 86400
NOW = 1_800_000_000
ladder = [{"tag": "TOP", "name": "Top", "group": 0}, {"tag": "UA", "name": "Clash_UA", "group": 1},
          {"tag": "FAM", "name": "Family", "group": 2}]
alliance.ladder_for_clan = lambda tag: ladder if tag in ("TOP", "UA", "FAM") else []
cw_rotation.rotation_direction_arrow = lambda a, b: "⬆️"
events = []
member_changes.archive_store.member_events = lambda: events
sync_cw.db.clear()
sync_cw.db.update({"clans": {"TOP": {"name": "Top"}, "UA": {"name": "Clash_UA"}, "FAM": {"name": "Family"},
                             "UKR": {"name": "-=УКРАЇНА=-"}},
                   "players": {}})
P = sync_cw.db["players"]
f = sync_cw._cw_rotation_source_line

# перейшов просто зараз (у старому ще «в клані») — ротація
P["A"] = {"clan_tag": "UA", "in_clan": True}
kind, line = f("A", "FAM", NOW)
assert kind == "rotation" and "Ротація: з <b>Clash_UA</b> ⬆️" in line, line

# вийшов 3 дні тому — ротація з датою
P["B"] = {"clan_tag": "UA", "in_clan": False}
events.append({"type": "leave", "tag": "B", "clan_tag": "UA", "ts": NOW - 3 * D})
kind, line = f("B", "FAM", NOW)
assert kind == "rotation" and "3 дн. тому" in line, line

# вийшов 11 днів тому (Limbo) — повернення, не ротація
P["C"] = {"clan_tag": "UA", "in_clan": False}
events.append({"type": "leave", "tag": "C", "clan_tag": "UA", "ts": NOW - 11 * D})
kind, line = f("C", "FAM", NOW)
assert kind == "back" and "Раніше грав у <b>Clash_UA</b>" in line and "11 дн. тому" in line, line

# клан бота поза альянсом — не ротація
P["D"] = {"clan_tag": "UKR", "in_clan": True}
kind, line = f("D", "FAM", NOW)
assert kind == "other" and "не наш альянс" in line, line

# клан не наш / той самий — нічого
P["E"] = {"clan_tag": "XYZ", "in_clan": False}
assert f("E", "FAM", NOW) == ("", "") and f("A", "UA", NOW) == ("", "")

# 👤 Telegram під ніком
assert sync_cw._tg_line({"tg": "@alligator", "telegram_user_id": 5}) == \
    "👤 <a href='https://t.me/alligator'>@alligator</a>"
assert "tg://user?id=5" in sync_cw._tg_line({"telegram_user_id": 5}) and sync_cw._tg_line({}) == ""

src = open(os.path.join(ROOT, "clan_bot", "sync_cw.py"), encoding="utf-8").read()
assert 'if back or prev_kind == "back"' in src and "_tg_line(db[\"players\"].get(tag)" in src
print("звідки прийшов гравець: ok")
