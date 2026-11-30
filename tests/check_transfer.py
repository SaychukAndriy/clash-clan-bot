"""Перехід гравця між кланами бота за будь-якого порядку звірки складу (sync_cw), 27.09.2026.

Баг: гравець у клані A перейшов у клан B, і склад B звірився ПЕРШИМ — запис мовчки міняв клан:
ні вітання в B, ні «➡️ перейшов» в A, ні записів у журналі. Ловився перехід лише тоді, коли першим
звірявся A (він ставив in_clan=False).

Стережемо:
- B звіряється першим: у B — «🔄 РОТАЦІЯ» сорукам і вітання в чат (для прив'язаного — «тепер у нас»,
  а не «повернувся додому»); в A — «➡️ перейшов у B»; у журналі — вихід з A і вступ у B;
- потім звіряється A — нічого вдруге не пише;
- звичайний гравець, що лишається в B, повідомлень не породжує.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w"))

from clan_bot import sync_cw as sc  # noqa: E402

db = sc.db
db.clear()
db.update({
    "clans": {"AAA": {"tag": "AAA", "name": "Альфа", "main_chat_id": -1, "log_chat_id": -11, "language": "uk"},
              "BBB": {"tag": "BBB", "name": "Бета", "main_chat_id": -2, "log_chat_id": -22, "language": "uk"}},
    "players": {
        "MOVER": {"name": "Почитта", "in_clan": True, "clan_tag": "AAA", "tg": "@girl", "telegram_user_id": 7},
        "STAY": {"name": "Стоїк", "in_clan": True, "clan_tag": "BBB"},
    },
})
sent, events = [], []


class FakeBot:
    def send_message(self, chat, text, **kw):
        sent.append((chat, text))


sc.bot = FakeBot()
sc.save_db = lambda d: None
sc.player_api_request = lambda tag: None
sc.format_join_welcome_cw_block = lambda tag, clan: ""
sc.touch_clan_persist_field = lambda *a, **k: None
sc._member_level_db_fields = lambda *a, **k: {}
sc._cw_join_fields_for_new_member = lambda clan: {}
sc._format_member_level = lambda *a, **k: "CL 1313"
sc.archive_store.member_events = lambda: list(events)
sc.archive_store.save_member_events = lambda ev: (events.clear(), events.extend(ev))
import clan_bot.cw_rotation as rot  # noqa: E402

rot.rotation_direction_arrow = lambda a, b: "⬆️"
# ротація — лише всередині одного альянсу (20.10.2026): обидва клани на сходинках того самого
import clan_bot.alliance as _al  # noqa: E402

_al.ladder_for_clan = lambda tag: [{"tag": "AAA", "group": 0}, {"tag": "BBB", "group": 1}]
rosters = {"AAA": [], "BBB": [{"tag": "#MOVER", "name": "Почитта", "role": "member"},
                               {"tag": "#STAY", "name": "Стоїк", "role": "member"}]}
sc.api_request = lambda kind, clan_tag=None: {"items": rosters[clan_tag]}

# --- B звіряється першим ----------------------------------------------------------------------------
sc.sync_and_welcome_for_clan(db["clans"]["BBB"])
assert db["players"]["MOVER"]["clan_tag"] == "BBB" and db["players"]["MOVER"]["in_clan"]
to = {c: t for c, t in sent}
assert "🔄 <b>РОТАЦІЯ в Бета" in to.get(-22, ""), sent
assert "з <b>Альфа</b>" in to[-22], "звідки прийшов"
assert "тепер у нас" in to.get(-2, "") and "повернувся додому" not in to[-2], "прив'язаний — «тепер у нас»"
assert "перейшов у <b>Бета</b>" in to.get(-11, ""), "старий клан дізнався"
assert [(e["clan_tag"], e["type"]) for e in events] == [("BBB", "join"), ("AAA", "leave")], events
assert not any("Стоїк" in t for _c, t in sent), "той, хто лишився, — тихо"

# --- потім звіряється A — удруге нічого ------------------------------------------------------------
n = len(sent)
sc.sync_and_welcome_for_clan(db["clans"]["AAA"])
assert len(sent) == n and len(events) == 2, "перехід оголошено один раз"

# --- звичайний порядок (A першим) як і доти ---------------------------------------------------------
db["players"]["MOVER"].update(clan_tag="AAA", in_clan=True)
rosters["BBB"] = [{"tag": "#STAY", "name": "Стоїк", "role": "member"}]
rosters["AAA"] = []
sent.clear()
sc.sync_and_welcome_for_clan(db["clans"]["AAA"])
assert db["players"]["MOVER"]["in_clan"] is False and any(c == -11 for c, _t in sent), "вихід з A, як доти"
print("перехід між кланами: ok")
