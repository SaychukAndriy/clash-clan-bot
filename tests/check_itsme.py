"""
«🎮 Це я» під вітанням новенького (20.10.2026): лише тому, кого бот не знає в Telegram ("link") або кому не може
писати ("dm"); посилання несе чат і тег, /start одразу показує «Це твій акаунт?».
"""
import json
import os
import sys
import tempfile
from types import SimpleNamespace as NS

work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w", encoding="utf-8"))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from clan_bot import link_reply_bot as L, sync_cw  # noqa: E402

pay = L.me_payload(-1003500000005, "#2vulcqru9")
assert pay == "me_cn1003500000005_2VULCQRU9" and len(pay) <= 64, pay
assert L.parse_me_payload(pay) == (-1003500000005, "2VULCQRU9")
assert L.parse_me_payload("join_cn1") is None and L.parse_me_payload("me_") is None

dbx = {"players": {"A": {}, "B": {"tg": "@known"}, "C": {"telegram_user_id": 5}, "D": {"telegram_user_id": 6},
                   "E": {"tg": "@ghost"}},
       "users_cache": {"known": 7}, "dm_unreachable": {"6": {"reason": "403"}}}
assert L.needs_itsme(dbx, "A") == ("link", None)
assert L.needs_itsme(dbx, "B") == (None, 7), "id знайшовся в кеші за @ніком"
assert L.needs_itsme(dbx, "C") == (None, 5)
assert L.needs_itsme(dbx, "D") == ("dm", 6)
assert L.needs_itsme(dbx, "E") == ("link", None)

sync_cw.db.clear()
sync_cw.db.update(dbx)
status = {"s": "member"}
sync_cw.bot = NS(get_me=lambda: NS(username="CRClanHelper_bot"),
                 get_chat_member=lambda chat, uid: NS(status=status["s"]))
conf = {"name": "Family Ukraine"}
# варіант 3 (21.10.2026): незнайомому — лише «тепер у клані», без кнопки
txt, kb = sync_cw._itsme_invite("A", "XiMapC", conf, -100, "uk", None)
assert txt == "👋 <b>XiMapC</b> тепер у Family Ukraine!" and kb is None, txt
txt, kb = sync_cw._itsme_invite("D", "Linked", conf, -100, "uk", "🎉 <b>Linked</b> повернувся додому!")
assert txt.startswith("🎉") and "не може писати тобі" in txt and "tg://user?id=6" in txt and kb, txt
assert kb.keyboard[0][0].url == "https://t.me/CRClanHelper_bot?start=me_cn100_D"
status["s"] = "left"
assert sync_cw._itsme_invite("D", "Linked", conf, -100, "uk", "🎉")[1] is None, "не в чаті — не кличемо"
assert sync_cw._itsme_invite("C", "Ok", conf, -100, "uk", None) == (None, None), "усе гаразд — нічого"

# /itsme: скільки не прив'язано, кнопка «Це я» з join_payload
dbx2 = {"players": {"A": {"in_clan": True, "clan_tag": "FAM"}, "B": {"in_clan": True, "clan_tag": "FAM",
                                                                    "telegram_user_id": 9},
                    "C": {"in_clan": False, "clan_tag": "FAM"}, "D": {"in_clan": True, "clan_tag": "X"}}}
assert L.unlinked_count(dbx2, "#FAM") == (1, 2)
txt, kb = L.itsme_call(dbx2, -100, "FAM", "uk", "CRClanHelper_bot")
assert "Ще не прив'язано: <b>1</b> з 2" in txt and kb.keyboard[0][0].url.endswith("start=join_cn100"), txt
assert L.itsme_call(dbx2, -100, "FAM", "uk", None)[1] is None

hc = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
assert "link_reply_bot.parse_me_payload(payload)" in hc and "start_self_link(message.from_user, _me[0], tag=_me[1])" in hc
print("«Це я» для новеньких: ok")
