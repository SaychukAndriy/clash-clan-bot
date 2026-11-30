"""«Всього в клані: N» у повідомленнях про вхід/вихід — на ту мить, а не кінцеве (02.10.2026).

Склад бачимо раз на такт. За такт двоє вийшли й двоє зайшли — доти всі чотири повідомлення казали «49».
Тепер спершу виходи, потім входи, і лічильник іде 49→48→47→48→49: останнє число — справжнє, стелю не
перескакує. Проганяємо справжній sync_and_welcome_for_clan; мережу й важкі шматки підміняємо.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

sent = []


def fake(token, method_name, method="get", params=None, files=None):
    params = dict(params or {})
    if method_name == "sendMessage":
        sent.append(params)
        return {"message_id": len(sent), "date": 0, "chat": {"id": int(params["chat_id"]), "type": "supergroup"}}
    return True


apihelper._make_request = fake

from clan_bot import sync_cw  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

CLAN = "CLAN"
stay = [f"S{i}" for i in range(47)]
db["clans"] = {CLAN: {"tag": CLAN, "name": "Клан", "main_chat_id": -1, "log_chat_id": -2, "language": "uk"}}
db["players"] = {t: {"name": t, "in_clan": True, "clan_tag": CLAN} for t in stay + ["OUT1", "OUT2"]}
members = [{"tag": f"#{t}", "name": t, "role": "member"} for t in stay + ["IN1", "IN2"]]

sync_cw.api_request = lambda *a, **k: {"items": members}
sync_cw.player_api_request = lambda tag: None
sync_cw.format_join_welcome_cw_block = lambda *a, **k: ""
sync_cw._format_member_level = lambda *a, **k: "CL 1"
sync_cw._member_level_db_fields = lambda *a, **k: {}
sync_cw._cw_rotation_source_line = lambda *a, **k: ("", "")
sync_cw._cw_join_fields_for_new_member = lambda *a, **k: {}
sync_cw._record_member_event = lambda *a, **k: None
sync_cw.save_db = lambda d: None
sync_cw.invalidate_clan_caches_after_members_sync = lambda *a, **k: None
sync_cw.touch_clan_persist_field = lambda *a, **k: None

sync_cw.sync_and_welcome_for_clan(db["clans"][CLAN])
staff = [p["text"] for p in sent if int(p["chat_id"]) == -2]
counts = [int(re.search(r"Всього (?:в|у) клані: (\d+)", t).group(1)) for t in staff]
assert counts == [48, 47, 48, 49], (counts, json.dumps(staff, ensure_ascii=False)[:500])
assert "OUT" in staff[0] and "OUT" in staff[1] and "IN" in staff[2] and "IN" in staff[3], staff
assert not db["players"]["OUT1"]["in_clan"] and db["players"]["IN2"]["in_clan"]

# Тихий такт — жодних повідомлень і нічого не зламано.
sent.clear()
sync_cw.sync_and_welcome_for_clan(db["clans"][CLAN])
assert not sent, sent
print("лічильник «всього в клані» на ту мить: ok")
