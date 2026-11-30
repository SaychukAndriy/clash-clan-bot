"""Кошик кланів (clan_bot/clan_trash.py), 16.09.2026 — після випадкового видалення Clash_UA.

- «видалити» переносить у кошик УСЕ: конфіг, чати, гравців, службові розділи, події складу й
  архівні файли; у базі лишається короткий запис, база не важчає;
- «повернути» кладе все на місце; чужий уже чат і гравця, що перейшов у інший клан, не відбирає;
- через 7 днів кошик прибирається сам; видалення з Панелі й /owner_clans ідуть через кошик.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"schema_version": 6, "clans": {}, "players": {}}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

from clan_bot import archive_store, clan_trash  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

T = "LQCVJ899"
db.clear()
db.update({
    "clans": {T: {"tag": T, "name": "Clash_UA", "main_chat_id": -1}, "AAA": {"tag": "AAA", "main_chat_id": -9}},
    "bot_instances": {"-1": T, "-2": T, "-9": "AAA"},
    "defense_text_by_clan": {T: "захист"},
    "players": {"P1": {"clan_tag": T, "name": "a"}, "P2": {"clan_tag": "#" + T, "name": "b"},
                "Q1": {"clan_tag": "AAA", "name": "c"}},
    "defense_lock": {T: {"x": 1}, "AAA": {"y": 2}},
    "auto_check_fired": {f"{T}|2026-09-16|check|19:00": True, "AAA|2026-09-16|check|19:00": True},
    "chat_admins": {"-1": {"owner": [5], "super": [], "admin": []}},
    "subscriptions": {T: {"plan": "partner"}},
})
archive_store.save_member_events([{"clan_tag": T, "tag": "P1", "ts": 1}, {"clan_tag": "AAA", "tag": "Q1", "ts": 2}])
files = clan_trash.clan_files(T)
for kind, path in files.items():
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump({"kind": kind}, open(path, "w", encoding="utf-8"))
json.dump({"kind": "weeks"}, open(clan_trash.clan_files("AAA")["weeks"], "w", encoding="utf-8"))

# --- у кошик -----------------------------------------------------------------------------------------
st = clan_trash.move_to_trash(db, "#lqcvj899", by=7, now=1000)
assert st == {"players": 2, "events": 1, "misc": 5 + 1 + 1}, st
assert T not in db["clans"] and db["bot_instances"] == {"-9": "AAA"} and T not in db["defense_text_by_clan"]
assert set(db["players"]) == {"Q1"} and db["defense_lock"] == {"AAA": {"y": 2}}
assert list(db["auto_check_fired"]) == ["AAA|2026-09-16|check|19:00"]
assert [e["clan_tag"] for e in archive_store.member_events()] == ["AAA"]
assert not any(os.path.isfile(p) for p in files.values()), "архівні файли переїхали"
assert os.path.isfile(clan_trash.clan_files("AAA")["weeks"]), "чужий архів не чіпаємо"
assert db["chat_admins"] and db["subscriptions"][T], "ролі й тариф видалення не чіпає"
assert set(db[clan_trash.KEY][T]) == {"name", "ts", "by", "players"}, "у базі лише короткий запис"
assert os.path.isfile(os.path.join(clan_trash.trash_dir(T), "clan.json"))
assert clan_trash.move_to_trash(db, T) is None
tl = clan_trash.list_trash(db, now=1000 + 2 * 86400)
assert tl[0]["tag"] == T and tl[0]["days_left"] == 5 and tl[0]["players"] == 2, tl

# --- повернути ---------------------------------------------------------------------------------------------
db["players"]["P2"] = {"clan_tag": "AAA", "name": "b-new"}   # встиг перейти в інший клан
db["bot_instances"]["-2"] = "AAA"                            # чат зайняв інший клан
ok, note = clan_trash.restore(db, T)
assert ok, note
assert db["clans"][T]["name"] == "Clash_UA" and db["bot_instances"]["-1"] == T and db["bot_instances"]["-2"] == "AAA"
assert db["players"]["P1"]["clan_tag"] == T and db["players"]["P2"]["name"] == "b-new"
assert db["defense_text_by_clan"][T] == "захист" and db["defense_lock"][T] == {"x": 1}
assert f"{T}|2026-09-16|check|19:00" in db["auto_check_fired"]
assert sorted(e["clan_tag"] for e in archive_store.member_events()) == ["AAA", T]
assert all(json.load(open(p, encoding="utf-8"))["kind"] == k for k, p in files.items()), "архіви повернулись"
assert T not in db[clan_trash.KEY] and not os.path.isdir(clan_trash.trash_dir(T))
assert not clan_trash.restore(db, T)[0], "удруге нема чого повертати"

# Клан підключили заново, поки лежав у кошику — повернення не перезаписує
clan_trash.move_to_trash(db, T, now=1000)
db["clans"][T] = {"tag": T, "name": "новий"}
assert not clan_trash.restore(db, T)[0] and db["clans"][T]["name"] == "новий"
db["clans"].pop(T)

# --- через 7 днів — назавжди -----------------------------------------------------------------------------------
assert clan_trash.purge_expired(db, now=1000 + 6 * 86400) == 0
assert clan_trash.purge_expired(db, now=1000 + 8 * 86400) == 1
assert T not in db[clan_trash.KEY] and not os.path.isdir(clan_trash.trash_dir(T))

# --- видалення йде через кошик, є кнопка й прибирання ---------------------------------------------------------
src = lambda p: open(os.path.join(ROOT, p), encoding="utf-8").read()  # noqa: E731
hc = src("clan_bot/handlers_commands.py")
i = hc.index("def delete_clan_completely")
assert "clan_trash.move_to_trash" in hc[i:i + 900], "видалення назавжди повернулось"
assert '"clan_restore": _apply_clan_restore' in src("clan_bot/miniapp_queue.py")
assert "schedule.every(1).hours.do(_purge_clan_trash)" in src("clan_bot/scheduler.py")
app = src("miniapp/app.py")
i = app.index('@app.post("/api/owner/clan/restore")')
assert "_owner_ctx(request)" in app[i:i + 400]
page = src("miniapp/static/index.html")
assert "data-restore" in page and "'/api/owner/clan/restore'" in page and "🗑 У кошик" in page
sh = src("deploy/backup_db.sh")
assert 'tar -czf "$ARCH.tmp" -C "$REPO_DIR" archive' in sh, "архіви в погодинній копії"
# Меню: власник бота в кожному чаті кланів; людина з роллю — одразу при вході в чат
assert "eff[r] | ({OWNER_ID} if r == \"owner\" else set())" in hc
hm = src("clan_bot/handlers_messages.py")
assert "sync_member_command_menu(message.chat.id, _u.id, True)" in hm and "_roles_mod.has_role(db, _u.id, message.chat.id)" in hm

print("кошик кланів: у кошик усе, повернення без перезапису чужого, 7 днів, бекап архівів — усі перевірки пройдено")
