"""Цифри росту (clan_bot/growth.py), 17.09.2026.

Стережемо: журнал пишеться рядками й читається навіть з обірваним рядком; у режимі лише читання
(застосунок) не пишеться; вікна 7/30 днів; події власника не рахуються; партнери поза конверсією;
«живі» й «з командами» — за порогами; події розставлені в коді підключення.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({"clans": {}}, open(os.environ["DB_FILE"], "w"))

from clan_bot import growth as g  # noqa: E402
from clan_bot import templates_db  # noqa: E402

D = g.DAY
NOW = 100 * D
assert g.log_path().startswith(work)
assert g.record("start", 5, now=NOW - D) and g.record("connected", 5, "#abc", now=NOW - 2 * D)
assert not g.record("bogus")
open(g.log_path(), "a").write('{"ts": 1, "kind": "sta')  # обірваний рядок
ev = g.read_events()
assert len(ev) == 2 and ev[1]["tag"] == "ABC"
templates_db.set_read_only(True)
assert not g.record("start", 6)
templates_db.set_read_only(False)

events = [
    {"ts": NOW - D, "kind": "start", "uid": 1}, {"ts": NOW - D, "kind": "start", "uid": 1},
    {"ts": NOW - 2 * D, "kind": "start"},
    {"ts": NOW - 20 * D, "kind": "start", "uid": 2},
    {"ts": NOW - D, "kind": "connected", "uid": 1, "tag": "A"},
    {"ts": NOW - 20 * D, "kind": "abandoned", "uid": 2},
    {"ts": NOW - 3 * D, "kind": "removed", "uid": 9, "tag": "A"},
    {"ts": NOW - D, "kind": "start", "uid": 777},
]
db = {
    "clans": {
        "A": {"connected_ts": NOW - D, "members_sync_last_ok_ts": NOW - 60, "last_cmd_ts": NOW - D},
        "B": {"connected_ts": NOW - 40 * D, "members_sync_last_ok_ts": NOW - 5 * D},
        "P": {"connected_ts": NOW - 200 * D, "members_sync_last_ok_ts": NOW - 60, "last_cmd_ts": NOW - 8 * D},
        "C": {"connected_ts": NOW - 30 * D},
    },
}
s = g.summary(db, events, owner_id=777, now=NOW)
f7, f30 = s["funnel"]["7"], s["funnel"]["30"]
assert f7 == {"started": 2, "connected": 1, "abandoned": 0, "removed": 1, "new_clans": 1}, f7
assert f30["started"] == 3 and f30["abandoned"] == 1 and f30["new_clans"] == 2, f30
assert "tiers" not in s and "conversion" not in s, "тарифів немає"
assert s["clans"] == {"total": 4, "alive": 2, "used_7d": 1}

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
cw = src("clan_bot/connect_wizard.py")
assert 'growth.record("connected"' in cw and 'growth.record("start", uid)' in cw and 'growth.record("abandoned"' in cw
assert 'growth.record("start", uid, chat=chat_id)' in src("clan_bot/connect_group.py")
assert 'growth.record("removed"' in src("clan_bot/connect_chats.py")
assert '"last_cmd_ts"' in src("clan_bot/handlers_messages.py")
assert '"growth": _growth.summary(' in src("miniapp/app.py") and "ownerGrowthHtml(d.growth)" in src("miniapp/static/index.html")
print("growth: ok")
