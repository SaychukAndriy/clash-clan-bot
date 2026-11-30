"""Приймальня без меню соруків; «👤 Профіль» першою кнопкою в повідомленнях про прив'язку (02.10.2026)."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

calls = []


def fake(token, method_name, method="get", params=None, files=None):
    calls.append((method_name, dict(params or {})))
    return True


apihelper._make_request = fake

from clan_bot import handlers_commands as hc  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

REC, MAIN = -100777, -100555
db["clans"] = {"AAA": {"tag": "AAA", "main_chat_id": MAIN, "reception_chat_id": REC},
               "BBB": {"tag": "BBB", "main_chat_id": -100999, "reception_chat_id": -100999}}  # = основний — не приймальня
ids = hc.reception_chat_ids()
assert str(REC) in ids and "-100999" not in ids and str(hc.RECEPTION_CHAT_ID) in ids, ids

hc._NO_MEMBER_SCOPE_CHATS.discard(REC)
calls.clear()
hc.sync_member_command_menu(REC, 42, True)
assert [c[0] for c in calls] == ["deleteMyCommands", "deleteMyCommands"], calls
calls.clear()
hc.sync_member_command_menu(MAIN, 42, True)
assert [c[0] for c in calls] == ["setMyCommands", "setMyCommands"], "у чаті клану меню соруків лишається"

calls.clear()
hc.sync_reception_menus()
scoped = [json.loads(p["scope"]) for m, p in calls if m == "setMyCommands"]
assert {s["chat_id"] for s in scoped} >= {REC} and all(s["type"] == "chat_administrators" for s in scoped), scoped
cmds = [json.loads(p["commands"]) for m, p in calls if m == "setMyCommands"][0]
assert [c["command"] for c in cmds] == [c.command for c in hc.COMMANDS_USER_UK], cmds

a = hc._member_menu_fingerprint({})
db["clans"]["AAA"]["reception_chat_id"] = -100888
assert hc._member_menu_fingerprint({}) != a, "змінилась приймальня — меню перевиставляються"

# --- «👤 Профіль» першою кнопкою ----------------------------------------------------------------------------
from clan_bot import link_reply_bot as lrb  # noqa: E402

hc.MINIAPP_URL = "https://app.example"
hc._bot_username = lambda: "bot"
row = lrb._profile_row({"main_chat_id": MAIN}, "TAG1", "uk", "UNDO")
assert row[-1] == "UNDO" and row[0].text == "👤 Профіль" and "_profile_TAG1" in row[0].url, row[0].url
assert lrb._profile_row({}, "TAG1", "uk", "UNDO") == ["UNDO"], "без чату клану — лише «Скасувати»"
src = open(os.path.join(ROOT, "clan_bot", "link_reply_bot.py"), encoding="utf-8").read()
assert src.count("_kb(_profile_row(conf,") == 2, "і самоприв'язка, і «лінк» сорука"
print("приймальня без меню соруків; профіль у прив'язці: ok")
