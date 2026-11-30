"""
📬 Запрошення в приват тих, кому «Тиждень гравця» не дійшов (clan_bot/dm_invite.py, 12.10.2026).
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import dm_invite as di  # noqa: E402


class Bot:
    def __init__(self):
        self.sent = []

    def send_message(self, chat, text, **kw):
        self.sent.append((chat, text, kw.get("reply_markup")))


def fresh(n=3):
    players = {f"T{i}": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 100 + i, "name": f"Нік {i}"}
               for i in range(n)}
    players["X"] = {"in_clan": True, "clan_tag": "BBB", "telegram_user_id": 900, "name": "чужий"}
    players["Y"] = {"in_clan": False, "clan_tag": "AAA", "telegram_user_id": 901, "name": "вийшов"}
    unreach = {str(100 + i): {"reason": "no_dialog"} for i in range(n)}
    unreach["101"] = {"reason": "blocked"}          # заблокував — не чіпаємо
    unreach["900"] = unreach["901"] = {"reason": "no_dialog"}
    return {"players": players, "dm_unreachable": unreach,
            "clans": {"AAA": {"main_chat_id": -1, "timezone": "Europe/Kyiv", "cw_day_end": "12:30"}}}


db = fresh()
assert [u for u, _n in di.targets(db, "AAA")] == [100, 102], "лише свій клан, у складі, без діалогу, не заблоковані"

# понеділок, 12:30 + 90 хв звіт + 30 хв = 14:30 за Києвом
mon = datetime(2026, 10, 19, 14, 35, tzinfo=ZoneInfo("Europe/Kyiv")).astimezone(timezone.utc)
bot = Bot()
assert di.run_tick(bot, db, lambda x: None, "CRClanHelper_bot", mon) == 1
chat, text, kb = bot.sent[0]
assert chat == -1 and text.count("tg://user?id=") == 2 and "Нік 0" in text
assert kb.to_dict()["inline_keyboard"][0][0]["url"].endswith("?start=cw_remind")
assert di.run_tick(bot, db, lambda x: None, "x", mon) == 0, "раз на день"
# не той час / не понеділок — тиша
assert di.run_tick(Bot(), fresh(), lambda x: None, "x", mon.replace(hour=8)) == 0
assert di.run_tick(Bot(), fresh(), lambda x: None, "x",
                   datetime(2026, 10, 20, 14, 35, tzinfo=ZoneInfo("Europe/Kyiv")).astimezone(timezone.utc)) == 0

# щонайбільше MAX_TIMES разів на людину
for week in range(1, 4):
    d = (datetime(2026, 10, 19, 14, 35) + timedelta(days=7 * week)).replace(tzinfo=ZoneInfo("Europe/Kyiv")).astimezone(timezone.utc)
    di.run_tick(bot, db, lambda x: None, "x", d)
assert len(bot.sent) == di.MAX_TIMES, "кожного — не більше двох разів"
assert di.targets(db, "AAA") == []

# перемикач клану
db2 = fresh()
db2["clans"]["AAA"]["dm_invite_post"] = False
assert di.run_tick(Bot(), db2, lambda x: None, "x", mon) == 0

# понад MAX_MENTIONS — «і ще N»
db3 = fresh(30)
b3 = Bot()
di.run_tick(b3, db3, lambda x: None, "x", mon)
assert b3.sent[0][1].count("tg://user?id=") == di.MAX_MENTIONS and "і ще 9" in b3.sent[0][1]

# будь-який «Старт» у приваті знімає позначку «не можу написати»
src = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
i = src.index("sync_private_menu_button(message.from_user.id)\n")
assert "clear_dm_unreachable(message.from_user.id)" in src[i:i + 600]
assert '"dm_invite_post": True' in open(os.path.join(ROOT, "clan_bot", "clan_api.py"), encoding="utf-8").read()
print("check_dm_invite: ok")
