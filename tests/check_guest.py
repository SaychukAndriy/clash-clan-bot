"""Гостьовий режим (clan_bot/guest.py + застосунок), етап 2, 15.09.2026.

- гостьовий тег: до 3, перший — поточний, без повторів; replace/remove/select;
- ліміт на людину для пошуку й профілю: це запити до API гри з нашим токеном;
- картка «Це ти?» — лише публічні поля гри;
- запис — лише бот із черги (`guest_tag_set`); POST застосунку не пише в базу;
- гість: профіль за гостьовим тегом, колоди без клану, «Наші» сховані, кланові
  вкладки пояснюють, чому порожньо; «немає кланів» → гостьовий режим, не глухий кут;
- гостьовий тег НЕ дає нічого кланового (профіль без `ours`, без причини/нагадувань).
"""
import ast
import io
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {}, "players": {}}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

from clan_bot import guest  # noqa: E402

db = {}
assert guest.apply(db, 5, "add", "#qycjypr8y") == (True, ["QYCJYPR8Y"])
assert guest.apply(db, 5, "add", "2PVYGP8R2")[1] == ["2PVYGP8R2", "QYCJYPR8Y"], "новий — поточний"
assert guest.apply(db, 5, "add", "QYCJYPR8Y")[1] == ["QYCJYPR8Y", "2PVYGP8R2"], "без повторів"
guest.apply(db, 5, "add", "RPC2JGUG")
ok, why = guest.apply(db, 5, "add", "G9PRQYLV")
assert not ok and "3" in why, "не більше трьох"
assert guest.apply(db, 5, "replace", "G9PRQYLV", old="2PVYGP8R2")[1] == ["RPC2JGUG", "QYCJYPR8Y", "G9PRQYLV"]
assert guest.apply(db, 5, "select", "G9PRQYLV")[1][0] == "G9PRQYLV"
assert not guest.apply(db, 5, "select", "ZZZ")[0]
assert not guest.apply(db, 5, "add", "HELLO")[0], "літери поза алфавітом тегів гри"
for t in ("RPC2JGUG", "QYCJYPR8Y", "G9PRQYLV"):
    guest.apply(db, 5, "remove", t)
assert guest.get_tags(db, 5) == [] and "5" not in db[guest.KEY], "порожній список прибирається"
assert not guest.apply(db, 5, "drop", "RPC2JGUG")[0]

rl = guest.RateLimit(3, 100)
assert all(rl.allow(1, now=10 + i) for i in range(3)) and not rl.allow(1, now=20)
assert rl.allow(2, now=20), "ліміт — на людину"
assert rl.allow(1, now=111), "вікно ковзне"

c = guest.card({"tag": "#2PVYGP8R2", "name": "A", "collectionLevel": 2284, "trophies": 9000,
                "clan": {"name": "Family", "tag": "#GQ9VJUCU"}, "cards": [1, 2], "currentDeck": [1],
                "currentPathOfLegendSeasonResult": {"leagueNumber": 7}})
assert c == {"tag": "2PVYGP8R2", "name": "A", "cl": 2284, "trophies": 9000, "best": None, "clan": "Family",
             "clan_tag": "GQ9VJUCU", "league": 7, "arena": ""}, c

from clan_bot import miniapp_queue  # noqa: E402
from clan_bot.templates_db import db as live  # noqa: E402

ok, _ = miniapp_queue._HANDLERS["guest_tag_set"]({"user_id": 9, "action": "add", "tag": "RPC2JGUG"})
assert ok and guest.get_tags(live, 9) == ["RPC2JGUG"]
assert not miniapp_queue._HANDLERS["guest_tag_set"]({"user_id": "x", "action": "add", "tag": "RPC2JGUG"})[0]

# --- застосунок: статично --------------------------------------------------------
src = io.open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
tree = ast.parse(src)
fns = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
body = ast.get_source_segment(src, fns["guest_tags_set"])
assert "miniapp_queue.enqueue(\"guest_tag_set\"" in body and "save_db" not in body, "пише лише бот"
assert "allow(int(uid))" in ast.get_source_segment(src, fns["guest_lookup"]), "пошук тегу — з лімітом"
prof = ast.get_source_segment(src, fns["get_profile"])
assert "prof_limit.allow(int(uid))" in prof and "own, guest_view = False, True" in prof
assert "if own:\n        ours = _profile_ours" in prof, "клановий контекст — лише своєму прив'язаному"
for name in ("get_decks", "get_deck_season", "get_my_cards"):
    assert "_view_or_guest(" in ast.get_source_segment(src, fns[name]), name
for name in ("get_matchups", "get_roster" if "get_roster" in fns else "get_matchups"):
    assert "_view_or_guest(" not in ast.get_source_segment(src, fns[name]), f"{name}: кланове гостю не відкривати"

page = io.open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "if (typeof enterGuest === 'function') return enterGuest();" in page, "«немає кланів» → гостьовий режим"
for tab in ("roster", "race", "analytics"):
    assert f"if (guestMode && !chatId) return guestLocked('{tab}');" in page, tab
assert ".filter(x => x[0] !== 'ours' || chatId)" in page, "«Наші» гостю сховані"
for key in ("gs_locked_roster", "gs_locked_analytics", "gs_locked_race", "gs_note", "ob_guest", "ob_player", "ob_staff"):
    assert page.count(key + ":") == 2, key
assert not any("2PVYGP8R2" in p for p in re.findall(r'placeholder="([^"]*)"', page)), "у підказці поля — не чийсь справжній тег"
assert not re.search(r"[ыэъё]", "".join(re.findall(r"gs_[a-z_]+: '([^']*)'", page)))

# Куди відкривається застосунок без цілі (16.09.2026): гравцю — профіль, сорукам — склад;
# роль з'ясувалась пізніше — перевести, якщо людина ще нікуди не пішла; явна ціль важливіша.
_page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "function defaultTab() { return openedFromChat && isStaff ? 'analytics' : 'profile'; }" in _page
assert "const want = wantTab || (wantPlayer ? 'roster' : (hashTab || defaultTab()));" in _page
assert "go(autoTab && currentTab() === autoTab ? defaultTab() : currentTab(), !(autoTab" in _page

# --- вийшов із клану, але прив'язка жива (варіант В, 26.09.2026) ------------------------------
# Доти така людина ставала гостем БЕЗ нічого: акаунти рахуються лише зі складу, а гостьового тега
# вона не заводила. Профіль, історія й «⬆ Моя прокачка» зникали разом із виходом із клану.
os.environ.setdefault("BOT_TOKEN", "test")
from miniapp.app import _ex_linked_tags  # noqa: E402
from clan_bot.templates_db import db as live_db  # noqa: E402

live_db.setdefault("players", {}).update({
    "AAA1": {"telegram_user_id": 77, "in_clan": False, "clan_tag": "#C1"},
    "BBB2": {"telegram_user_id": 77, "in_clan": True, "clan_tag": "#C1"},
    "CCC3": {"telegram_user_id": 78, "in_clan": False, "clan_tag": "#C1"},
})
assert _ex_linked_tags(77) == ["AAA1"], "лише свої й лише поза складом"
assert _ex_linked_tags(78) == ["CCC3"]
assert _ex_linked_tags("ні") == [] and _ex_linked_tags(None) == []

_app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert "_ex_linked_tags(uid) if not accounts else []" in _app, "відступ лише коли акаунтів немає"
assert "or next(iter(_ex_linked_tags(user_id)), None)" in _app, "«Мої картки» теж мусять відступати"

print("гостьовий режим: теги, ліміти, картка, черга, профіль і колоди без клану, кланове закрите — усі перевірки пройдено")
