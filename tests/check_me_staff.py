"""reply + /me від сорука на гравця з КІЛЬКОМА акаунтами в одному клані (02.10.2026).

Доти бот питав «Чий показати?», а натискання сорука відкидав «⛔️ Це не твій акаунт». Тепер у кнопці id
власника акаунтів: сорук цього чату бачить картку, сторонній (кнопку могли переслати) — ні, і акаунт
мусить належати саме тому власнику. Мережу підміняємо в apihelper._make_request.
"""
import os
import sys
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

apihelper._make_request = lambda *a, **k: {"message_id": 1, "date": 0, "chat": {"id": -1, "type": "supergroup"}}

from clan_bot import handlers_commands as hc  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

CHAT, STAFF, PLAYER, STRANGER = -100, 1, 22, 99
db["clans"] = {"AAA": {"tag": "AAA", "main_chat_id": CHAT, "language": "uk"}}
db["bot_instances"] = {str(CHAT): "AAA"}
db["players"] = {"T3": {"name": "Перша гра", "in_clan": True, "clan_tag": "AAA", "telegram_user_id": PLAYER},
                 "T4": {"name": "Друга гра", "in_clan": True, "clan_tag": "AAA", "telegram_user_id": PLAYER,
                        "tg": "@gamer"},
                 "T7": {"name": "Чужий", "in_clan": True, "clan_tag": "AAA", "telegram_user_id": 44}}
hc.is_admin = lambda uid, chat=None: uid == STAFF
asked, shown, alerts = [], [], []
hc.send_temp_message = lambda chat, text, *a, **k: asked.append((text, k.get("reply_markup")))
hc._me_send_account = lambda chat, tag, lang, on_behalf=None: shown.append((tag, on_behalf))
hc._answer_callback_query_safe = lambda *a, **k: None
hc.bot.answer_callback_query = lambda cid, text=None, **k: alerts.append(text)
hc.bot.delete_message = lambda *a, **k: None


def user(uid, username=None):
    return NS(id=uid, username=username, first_name=f"U{uid}", is_bot=False)


msg = NS(chat=NS(id=CHAT, type="supergroup"), from_user=user(STAFF),
         reply_to_message=NS(from_user=user(PLAYER, "gamer")))
hc.me_cmd(msg)
text, kb = asked[-1]
assert "У @gamer кілька акаунтів (2)" in text, text
datas = [row[0]["callback_data"] for row in kb.to_dict()["inline_keyboard"]]
assert datas == [f"me_acc:T3:{PLAYER}", f"me_acc:T4:{PLAYER}"], datas


def press(uid, data):
    hc.callback_me_account(NS(id="c", data=data, from_user=user(uid), message=NS(chat=NS(id=CHAT), message_id=5)))


press(STAFF, datas[1])
assert shown[-1] == ("T4", "@gamer"), shown
press(STRANGER, datas[0])
assert alerts and "не твій" in alerts[-1] and len(shown) == 1, (alerts, shown)
press(STAFF, f"me_acc:T7:{PLAYER}")                     # підмінений тег чужої людини — ні
assert len(shown) == 1 and len(alerts) == 2, (shown, alerts)
press(PLAYER, "me_acc:T3")                              # своя стара кнопка — як і доти
assert shown[-1] == ("T3", None), shown
print("reply + /me від сорука на кілька акаунтів: ok")
