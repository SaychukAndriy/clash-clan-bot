"""Права на рівні клану (clan_bot/roles.py), 16.09.2026.

- роль у будь-якому чаті клану діє в усіх його чатах (основний, соруків, приймальня, прив'язані);
- спільний чат (одна приймальня на кілька кланів) ролей не передає ні в який бік;
- глобальних списків admins / super_admins більше немає: міграція v6→v7 кладе їх в архів;
- анонімний адмін групи — права лише в тому чаті, де пише; без чату — лише власник бота;
- роль в одному клані нічого не дає в іншому.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"schema_version": 6, "clans": {}, "players": {}, "admins": [5], "super_admins": [6, 1087968824]},
          open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

from clan_bot import roles  # noqa: E402
from clan_bot.clan_api import has_clan_chat_role, is_admin, is_chat_owner, is_super_admin  # noqa: E402
from clan_bot.config_runtime import OWNER_ID, SHARED_ACCOUNT_ID  # noqa: E402
from clan_bot.templates_db import db, load_db  # noqa: E402

loaded = load_db()
assert loaded["schema_version"] == 7 and loaded["admins"] == [] and loaded["super_admins"] == []
assert loaded["legacy_global_admins"]["admins"] == [5] and 6 in loaded["legacy_global_admins"]["super_admins"]
assert SHARED_ACCOUNT_ID not in loaded["super_admins"], "анонімного адміна більше не дописуємо в глобальні"

REC = -900
db.clear()
db.update({
    "clans": {
        "AAA": {"main_chat_id": -1, "log_chat_id": -2, "reception_chat_id": REC},
        "BBB": {"main_chat_id": -3, "log_chat_id": -4, "reception_chat_id": REC},
        "CCC": {"main_chat_id": -5, "log_chat_id": -5, "reception_chat_id": -6},
    },
    "bot_instances": {"-1": "AAA", "-2": "AAA", "-7": "AAA", str(REC): "AAA", "-3": "BBB", "-4": "BBB",
                      "-5": "CCC", "-6": "CCC"},
    "chat_admins": {
        "-1": {"owner": [10], "super": [], "admin": [11]},
        "-2": {"owner": [], "super": [12], "admin": []},
        str(REC): {"owner": [], "super": [], "admin": [20]},
        "-3": {"owner": [30], "super": [], "admin": []},
        "-6": {"owner": [], "super": [], "admin": [40]},
    },
    "admins": [], "super_admins": [],
})
assert roles.clan_chats(db, -1) == ["-1", "-2", "-7"], roles.clan_chats(db, -1)
assert roles.clan_chats(db, REC) == [str(REC)], "спільна приймальня — лише сама"
assert roles.clan_chats(db, -99) == ["-99"], "чат без клану — лише сам"

# Роль в основному — діє в чаті соруків і прив'язаному чаті того ж клану
for cid in (-1, -2, -7):
    assert is_admin(11, cid) and is_chat_owner(10, cid) and is_super_admin(12, cid) and has_clan_chat_role(11, cid)
assert not is_super_admin(11, -2), "адмін не стає супер-адміном"
# Нічого в чужому клані
assert not is_admin(10, -3) and not has_clan_chat_role(30, -1)
# Спільна приймальня: її ролі не йдуть у клан, ролі клану не йдуть у неї
assert is_admin(20, REC) and not is_admin(20, -1) and not is_admin(20, -3)
assert not is_admin(10, REC) and not is_admin(30, REC)
# Приймальня лише свого клану — ролі йдуть в обидва боки
assert is_admin(40, -5) and is_admin(40, -6)
# Без чату й глобальних списків — лише власник бота
assert not is_admin(10) and not is_super_admin(10) and is_admin(OWNER_ID) and is_super_admin(OWNER_ID)
db["super_admins"] = [77]
assert not is_admin(77, -1), "глобальні списки більше нічого не дають"
# Анонімний адмін — у групі, де пише
assert is_admin(SHARED_ACCOUNT_ID, -1) and is_super_admin(SHARED_ACCOUNT_ID, -3)
assert not has_clan_chat_role(SHARED_ACCOUNT_ID, -1), "застосунок анонімному адміну нічого не дає"

# --- «👥 Соруки клану» ---------------------------------------------------------------------------------
import copy  # noqa: E402

base = copy.deepcopy(db)
base["chat_admins"]["-2"]["admin"] = [11]          # 11 — адмін і в основному, і в соруків
base["chat_admins"]["-1"]["owner"] = [10, OWNER_ID]
st = {p["uid"]: p for p in roles.clan_staff(base, -1, OWNER_ID)}
assert st[10]["role"] == "owner" and st[12]["role"] == "super" and st[11]["role"] == "admin"
assert sorted(c["where"] for c in st[11]["chats"]) == ["main", "staff"] and st[OWNER_ID]["bot_owner"]
assert 20 not in st, "спільна приймальня — не соруки клану"
assert roles.can_manage_staff(base, 10, -2, OWNER_ID) and not roles.can_manage_staff(base, 12, -1, OWNER_ID)

t = copy.deepcopy(base)
ok, chats = roles.change_staff(t, 10, -1, 11, "remove", bot_owner_id=OWNER_ID)
assert ok and sorted(chats) == ["-1", "-2"] and not roles.has_role(t, 11, -1) and not roles.has_role(t, 11, -2)
t = copy.deepcopy(base)
ok, _ = roles.change_staff(t, 10, -2, 12, "set", "admin", OWNER_ID)
assert ok and roles.has_role(t, 12, -2, ("admin",)) and not roles.has_role(t, 12, -2, ("super",))
assert 12 in t["chat_admins"]["-1"]["admin"], "нова роль — в основному чаті клану"
for actor, target, action, role, why in [
        (12, 11, "remove", None, "супер-адмін не керує списком"),
        (10, 10, "remove", None, "себе не змінюють"),
        (10, OWNER_ID, "remove", None, "власника бота не змінюють"),
        (10, 12, "set", "owner", "власник клану не робить власників"),
        (10, 999, "remove", None, "без ролі — нема чого знімати"),
        (10, 11, "boom", None, "невідома дія")]:
    assert not roles.change_staff(copy.deepcopy(base), actor, -1, target, action, role, OWNER_ID)[0], why
t = copy.deepcopy(base)
t["chat_admins"]["-2"]["owner"] = [15]
assert not roles.change_staff(t, 10, -1, 15, "remove", bot_owner_id=OWNER_ID)[0], "власник не знімає власника"
assert roles.change_staff(t, OWNER_ID, -1, 15, "remove", bot_owner_id=OWNER_ID)[0], "власник бота — може"
assert roles.change_staff(copy.deepcopy(base), OWNER_ID, -1, 11, "set", "owner", OWNER_ID)[0]

app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
for route in ('@app.get("/api/settings/staff")', '@app.post("/api/settings/staff")'):
    i = app.index(route)
    assert "_admin_ctx(request" in app[i:i + 900], route
i = app.index('@app.get("/api/settings/staff")')
assert "roles.can_manage_staff(db, uid" in app[i:i + 900]
i = app.index('@app.post("/api/settings/staff")')
assert "roles.change_staff(probe" in app[i:i + 1500] and 'globals()["db"]' not in app
mq = open(os.path.join(ROOT, "clan_bot", "miniapp_queue.py"), encoding="utf-8").read()
i = mq.index("def _apply_staff_role_set")
assert "roles.change_staff(db, actor" in mq[i:i + 1200] and '"staff_role_set": _apply_staff_role_set' in mq
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "if (d.staff_manage) screen.appendChild(staffCard());" in page and "st_confirm_rm" in page

src = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
assert "if is_admin(message.from_user.id, message.chat.id):" in src and "if is_admin(message.from_user.id):" not in src
print("права на рівні клану: чати клану разом, спільна приймальня окремо, без глобальних списків — усі перевірки пройдено")
