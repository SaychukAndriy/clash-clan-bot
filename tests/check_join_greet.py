"""Вхід у Telegram-чат клану й смужка «де твій акаунт» у застосунку, 27.09.2026.

Стережемо:
- у ОСНОВНИЙ чат зайшов неприв'язаний — одне повідомлення з «🎮 Це я» (синя кнопка з join-посиланням),
  згадка за id (сповіщення дійде і без @юзернейма), повідомлення тимчасове;
- прив'язаний до будь-якого акаунта в боті (і в іншому клані), бот, інший чат клану (соруків), клан на паузі — мовчимо;
- /api/me → home: акаунт в іншому клані, ніж відкритий, — «moved» з чатом клану; немає прив'язки —
  «unlinked»; усе гаразд — нічого.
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

from clan_bot import handlers_messages as hm  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

db.clear()
db.update({
    "clans": {"AAA": {"tag": "AAA", "name": "Альфа", "main_chat_id": -100, "log_chat_id": -200, "language": "uk"},
              "BBB": {"tag": "BBB", "name": "Бета", "main_chat_id": -300, "language": "uk"}},
    "bot_instances": {"-100": "AAA", "-200": "AAA", "-300": "BBB"},
    "players": {"P1": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 1, "name": "Лінк"},
                "P2": {"in_clan": True, "clan_tag": "BBB", "telegram_user_id": 2, "name": "Почитта"}},
})
sent = []
hm.send_temp_message = lambda chat, text, delay=0, **kw: sent.append((chat, text, delay, kw.get("reply_markup")))
import clan_bot.dm_reminders as dr  # noqa: E402

dr.bot_deep_link = lambda payload=None: f"https://t.me/bot?start={payload}"


class U:
    def __init__(self, uid, first="Ім'я", username=None, is_bot=False):
        self.id, self.first_name, self.username, self.is_bot = uid, first, username, is_bot


class Msg:
    def __init__(self, chat_id, users):
        self.chat = type("C", (), {"id": chat_id, "type": "supergroup"})()
        self.new_chat_members = users


me = U(999, "Бот", is_bot=True)
hm._greet_unlinked_in_main_chat(Msg(-100, [U(1), U(5, "Оля"), U(6, "Ігор"), U(7, "бот", is_bot=True), me]), me)
assert len(sent) == 1, sent
chat, text, delay, kb = sent[0]
assert chat == -100 and delay == hm.JOIN_GREET_TTL_SEC
assert 'tg://user?id=5">Оля' in text and 'tg://user?id=6">Ігор' in text and "id=1\"" not in text, text
btn = kb.to_dict()["inline_keyboard"][0][0]
assert btn["style"] == "primary" and btn["url"].startswith("https://t.me/bot?start=join_"), btn
sent.clear()
hm._greet_unlinked_in_main_chat(Msg(-100, [U(1)]), me)
hm._greet_unlinked_in_main_chat(Msg(-200, [U(5)]), me)
assert sent == [], "прив'язаний і чат соруків — мовчимо"
hm._greet_unlinked_in_main_chat(Msg(-100, [U(2)]), me)
assert sent == [], "прив'язаний в іншому клані альянсу (ще не зайшов у клан у грі) — не новенький"
db["players"]["P3"] = {"in_clan": False, "clan_tag": "BBB", "telegram_user_id": 3, "name": "Вийшов"}
hm._greet_unlinked_in_main_chat(Msg(-100, [U(3)]), me)
assert sent == [], "прив'язка пережила вихід із клану — теж не новенький"
db["clans"]["AAA"]["paused"] = {"reason": "abuse"}
hm._greet_unlinked_in_main_chat(Msg(-100, [U(5)]), me)
assert sent == [], "клан на паузі — мовчимо"
db["clans"]["AAA"].pop("paused")
src = open(os.path.join(ROOT, "clan_bot/handlers_messages.py"), encoding="utf-8").read()
assert "_greet_unlinked_in_main_chat(message, me)" in src

# --- смужка «де твій акаунт» ------------------------------------------------------------------------
from miniapp import app as mapp  # noqa: E402

assert mapp._home_hint(2, "-100") == {"kind": "moved", "name": "Почитта", "clan_name": "Бета", "chat_id": "-300"}
assert mapp._home_hint(2, "-300") is None, "відкрито свій клан — нічого"
assert mapp._home_hint(1, "-200") is None, "чат соруків свого клану — теж свій клан"
assert mapp._home_hint(42, "-100") == {"kind": "unlinked"}
html = open(os.path.join(ROOT, "miniapp/static/index.html"), encoding="utf-8").read()
assert "showHome(me.home)" in html and 'id="homebar"' in html and html.count("home_moved:") == 2
print("вхід у чат і смужка: ok")
