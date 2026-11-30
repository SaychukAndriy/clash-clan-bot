"""Картка «Що ще налаштувати» (clan_bot/setup_status.py + Налаштування застосунку).

- без годин при ввімкненій автоперевірці/захисті — пункт; вимкнена — пункту немає;
- прив'язано менше 80% складу — пункт із числами; від 80% — зникає;
- чат соруків не обрано або він той самий, що основний — пункт;
- усе налаштовано — картки немає;
- назви чатів у Налаштуваннях — мовою людини, а не клану.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {}, "players": {}}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

from clan_bot.setup_status import setup_status  # noqa: E402


def players(n, linked):
    return {f"P{i}": {"in_clan": True, "clan_tag": "#AAA", "telegram_user_id": (i + 1 if i < linked else None)}
            for i in range(n)} | {"X": {"in_clan": True, "clan_tag": "BBB", "telegram_user_id": 1},
                                  "OLD": {"in_clan": False, "clan_tag": "AAA", "telegram_user_id": None}}


fresh = {"main_chat_id": -1, "log_chat_id": -1}
st = setup_status({"players": players(10, 3)}, "AAA", fresh)
assert [x["id"] for x in st["items"]] == ["cw_hours", "def_hours", "linked", "staff_chat"], st
assert st["items"][2] == {"id": "linked", "n": 3, "of": 10}, "лише гравці цього клану, що в складі"

done = {"main_chat_id": -1, "log_chat_id": -2, "cw_check_hours": ["19:00"], "defense_hours": ["12:00"]}
assert setup_status({"players": players(10, 8)}, "AAA", done)["items"] == [], "усе налаштовано — картки немає"
assert [x["id"] for x in setup_status({"players": players(10, 7)}, "AAA", done)["items"]] == ["linked"]

off = dict(fresh, auto_check_enabled=False, auto_defense_enabled=False, log_chat_id=-2)
assert setup_status({"players": {}}, "AAA", off)["items"] == [], "вимкнене не просимо налаштувати; порожній склад — не пункт"
assert [x["id"] for x in setup_status({"players": {}}, "AAA", {"main_chat_id": -1})["items"]] == \
    ["cw_hours", "def_hours", "staff_chat"]

app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '"setup": setup_status(db, tag, conf),' in app and '"label_en": en,' in app
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
for key in ("su_cw_hours", "su_def_hours", "su_linked", "su_staff_chat"):
    assert page.count(key + ":") == 2, key
assert "esc(chatLabel(c))" in page and "card.id = 'hours-' + field;" in page
assert "const su = setupCard(d);" in page

print("«Що ще налаштувати»: години, прив'язки, чат соруків, порожня картка — усі перевірки пройдено")
