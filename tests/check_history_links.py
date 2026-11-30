"""/history і вітання новачка (02.10.2026).

- /history: ніки — посилання на RoyaleAPI, під списком кнопка «📊 Рух складу в застосунку» (у групі — startapp);
- новий НЕприв'язаний гравець: в ОСНОВНИЙ чат нічого, у чат соруків — картка + підказка, як прив'язати;
  прив'язаний, що повернувся, — коротке «повернувся додому» в основний чат, як і доти.
"""
import os
import re
import sys
import time
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

sent = []


def fake(token, method_name, method="get", params=None, files=None):
    params = dict(params or {})
    if method_name == "sendMessage":
        sent.append(params)
        return {"message_id": len(sent), "date": 0, "chat": {"id": int(params["chat_id"]), "type": "supergroup"}}
    return {"id": 1, "is_bot": True, "first_name": "B", "username": "bot"} if method_name == "getMe" else True


apihelper._make_request = fake

from clan_bot import archive_store, sync_cw  # noqa: E402
from clan_bot import handlers_commands as hc  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

CLAN = "CLAN"
db["clans"] = {CLAN: {"tag": CLAN, "name": "Клан", "main_chat_id": -1, "log_chat_id": -2, "language": "uk"}}
db["bot_instances"] = {"-2": CLAN, "-1": CLAN}

# --- /history ---------------------------------------------------------------------------------------------
now = int(time.time())
archive_store.member_events = lambda: [
    {"tag": "AAA", "name": "Новий", "clan_tag": CLAN, "type": "join", "ts": now - 3600 * 5},
    {"tag": "BBB", "name": "Пішов", "clan_tag": CLAN, "type": "leave", "ts": now - 3600 * 30},
]
db["players"] = {"AAA": {"name": "Новий", "in_clan": True, "clan_tag": CLAN, "tg": "@novyi", "telegram_user_id": 3},
                 "BBB": {"name": "Пішов", "in_clan": False, "clan_tag": CLAN, "telegram_user_id": 4}}
hc.MINIAPP_URL = "https://app.example"
hc._bot_username = lambda: "bot"
temp = []
hc.send_temp_message = lambda chat, text, *a, **k: temp.append((text, k))
hc.member_history_cmd.__wrapped__(NS(chat=NS(id=-2, type="supergroup"), from_user=NS(id=7)))
text, kw = temp[-1]
assert "<a href='https://royaleapi.com/player/AAA'>Новий</a>" in text, text
assert "<a href='https://royaleapi.com/player/BBB'>Пішов</a>" in text, text
assert "Новий</a> · 👤 <code>@novyi</code>" in text, text
assert "Пішов</a> · 👤 TG" in text and "tg://user" not in text, "без пінгу людей"
assert kw.get("disable_web_page_preview") is True
btn = kw["reply_markup"].to_dict()["inline_keyboard"][0][0]
assert btn["text"] == "📊 Рух складу в застосунку" and "startapp=" in btn["url"] and "_reports_MOVES" in btn["url"], btn
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "want === 'reports' && wantPlayer === 'MOVES'" in page and 'id="repmoves"' in page
assert "dkOpenPlayer(n.dataset.mvtag, n.dataset.mvname)" in page, "ніки руху складу клікабельні"

# --- новачок без прив'язки: основний чат мовчить, сорукам — картка й підказка ----------------------------------
members = [{"tag": "#NEW1", "name": "LouBlue", "role": "member"}, {"tag": "#BACK", "name": "Свій", "role": "member"}]
db["players"] = {"BACK": {"name": "Свій", "in_clan": False, "clan_tag": CLAN, "tg": "@svii", "telegram_user_id": 5}}
sync_cw.api_request = lambda *a, **k: {"items": members}
sync_cw.player_api_request = lambda tag: {"trophies": 9000}
sync_cw.format_join_welcome_cw_block = lambda *a, **k: "Вітаємо в нашій родині <b>X</b>!"
sync_cw._format_member_level = lambda *a, **k: "CL 1566"
sync_cw._member_level_db_fields = lambda *a, **k: {}
sync_cw._cw_rotation_source_line = lambda *a, **k: ("", "")
sync_cw._cw_join_fields_for_new_member = lambda *a, **k: {}
sync_cw._record_member_event = lambda *a, **k: None
sync_cw.save_db = lambda d: None
sync_cw.invalidate_clan_caches_after_members_sync = lambda *a, **k: None
sync_cw.touch_clan_persist_field = lambda *a, **k: None
sync_cw.member_changes.return_info = lambda *a, **k: None
sent.clear()
sync_cw.sync_and_welcome_for_clan(db["clans"][CLAN])
main = [p["text"] for p in sent if int(p["chat_id"]) == -1]
staff = [p["text"] for p in sent if int(p["chat_id"]) == -2]
# Картка з тегом і CL — лише сорукам; в основний чат — тільки «👋 Нік тепер у клані!» (21.10.2026)
assert [t for t in main if "LouBlue" in t] == ["👋 <b>LouBlue</b> тепер у Клан!"], main
assert not any("/link #" in t or "Ласкаво просимо" in t for t in main), main
assert any("повернувся додому" in t and "Свій" in t for t in main), main
card = next(t for t in staff if "LouBlue" in t)
assert "✍️ Прив'язати" in card and "лінк" in card, card
assert not any("✍️ Прив'язати" in t for t in staff if "Свій" in t), "прив'язаному підказка не потрібна"
assert not re.search(r"clan_msg \+=", open(os.path.join(ROOT, "clan_bot", "sync_cw.py"), encoding="utf-8").read())
print("/history посилання й кнопка; новачок — лише сорукам: ok")
