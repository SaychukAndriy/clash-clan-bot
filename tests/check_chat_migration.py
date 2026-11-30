"""Група стала супергрупою (clan_bot/chat_migration.py), 16.09.2026.

- переносимо ВСЕ про чат: номери в конфігах кланів, прив'язку, ролі (зливаючи), розділи з чатом-ключем;
- відповідь Telegram «upgraded to a supergroup» → перенесення + повтор того самого запиту на новий номер;
- інші помилки не чіпаємо, повтор не зациклюється;
- заявку `chat_migrate` приймаємо лише від власника.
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

from clan_bot import chat_migration as cm  # noqa: E402

OLD, NEW = -5000000003, -1004436182724
db = {
    "clans": {"GRQV9VVQ": {"main_chat_id": OLD, "log_chat_id": -5300000007, "reception_chat_id": OLD},
              "AAA": {"main_chat_id": -1}},
    "bot_instances": {str(OLD): "GRQV9VVQ", "-1": "AAA"},
    "chat_admins": {str(OLD): {"owner": [1], "super": [], "admin": [2]},
                    str(NEW): {"owner": [], "super": [], "admin": [2, 3]}},
    "defense_by_chat": {str(OLD): {"x": 1}},
    "dm_prefs": {"5000000003": {"keep": True}},
}
ch = cm.migrate(db, OLD, NEW)
c = db["clans"]["GRQV9VVQ"]
assert c["main_chat_id"] == NEW and c["reception_chat_id"] == NEW and c["log_chat_id"] == -5300000007, c
assert db["bot_instances"] == {str(NEW): "GRQV9VVQ", "-1": "AAA"}
assert db["chat_admins"][str(NEW)] == {"owner": [1], "super": [], "admin": [2, 3]} and str(OLD) not in db["chat_admins"]
assert db["defense_by_chat"] == {str(NEW): {"x": 1}}
assert db["dm_prefs"] == {"5000000003": {"keep": True}}, "людину з таким самим числом без мінуса не чіпаємо"
assert "clans/GRQV9VVQ/main_chat_id" in ch and cm.migrate(db, OLD, NEW) == [], "повторно — нічого"

# --- обгортка запитів до Telegram --------------------------------------------------------------------
from telebot import apihelper  # noqa: E402


class Resp:
    status_code = 400
    text = ""
    reason = "Bad Request"


calls, reports = [], []


def fake_request(token, method_name, method="get", params=None, files=None):
    calls.append((method_name, dict(params or {})))
    cid = (params or {}).get("chat_id")
    if cid == -777:
        raise apihelper.ApiTelegramException(method_name, Resp(), {
            "ok": False, "error_code": 400, "description": "Bad Request: group chat was upgraded to a supergroup chat",
            "parameters": {"migrate_to_chat_id": -100777}})
    if cid == -888:
        raise apihelper.ApiTelegramException(method_name, Resp(), {
            "ok": False, "error_code": 403, "description": "Forbidden: bot was kicked"})
    return {"ok": True, "result": {"chat_id": cid}}


saved = apihelper._make_request
apihelper._make_request = fake_request
cm.apply_and_report = lambda bot, old, new, source: reports.append((old, new)) or ["x"]
cm.install(object())
cm.install(object())  # удруге не обгортає
res = apihelper._make_request("t", "sendMessage", "post", params={"chat_id": -777, "text": "hi"})
assert res["result"]["chat_id"] == -100777, "повтор на новий номер"
assert reports == [(-777, -100777)] and [p["chat_id"] for _m, p in calls] == [-777, -100777], calls
try:
    apihelper._make_request("t", "sendMessage", "post", params={"chat_id": -888, "text": "hi"})
    raise AssertionError("інші помилки мають пролітати далі")
except apihelper.ApiTelegramException:
    pass
assert len(reports) == 1
apihelper._make_request = saved

# --- підключено й заявка лише від власника ---------------------------------------------------------------
src = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
assert "_chat_migration.install(bot)" in src and "_chat_migration.register_handlers(bot)" in src
mq = open(os.path.join(ROOT, "clan_bot", "miniapp_queue.py"), encoding="utf-8").read()
i = mq.index("def _apply_chat_migrate")
assert "is_bot_owner(uid)" in mq[i:i + 900] and '"chat_migrate": _apply_chat_migrate' in mq

print("група → супергрупа: перенесення всього про чат, повтор запиту, лише власник — усі перевірки пройдено")
