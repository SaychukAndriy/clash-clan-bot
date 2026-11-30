"""Прив'язка «🎮 Це я»: картинки й пропозиція аналітики (29.09.2026).

Стережемо:
- прохання тегу йде ФОТО з тегом у рамці (tg-game-playertag.jpg); нема файла чи Telegram відмовив — текстом;
- «Це твій акаунт?» — фото картки профілю; після дотику редагується ПІДПИС фото, а не текст;
- після прив'язки — нагадування й тижнева аналітика (одна згода на понеділок і середу), кнопка «📊 Увімкнути»;
- усі три шляхи прив'язки кличуть одну функцію пропозицій.
Мережу підміняємо записувачем у apihelper._make_request — перевіряємо справжній код.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

sent = []


def fake(token, method_name, method="get", params=None, files=None):
    sent.append((method_name, dict(params or {}), bool(files)))
    if method_name == "sendPhoto" and FAIL_PHOTO[0]:
        raise apihelper.ApiTelegramException(method_name, None, {"ok": False, "error_code": 400,
                                                                  "description": "Bad Request: wrong file"})
    base = {"message_id": 5, "date": 0, "chat": {"id": 7, "type": "private"}}
    if method_name == "sendPhoto":
        base["photo"] = [{"file_id": "PHOTO_ID", "file_unique_id": "u", "width": 10, "height": 10}]
    return base if method_name.startswith("send") else True


FAIL_PHOTO = [False]
apihelper._make_request = fake

from clan_bot import link_reply_bot as lb  # noqa: E402
from clan_bot import weekly_digest  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

# --- фото з підписом, file_id запам'ятовується, запасний текст ------------------------------------------
shot = os.path.join(lb.GUIDE_DIR, lb.TAG_SHOT)
assert os.path.isfile(shot), "знімок тегу лежить у гайдах"
lb._photo_ids.clear()
lb._send_photo(7, shot, "<b>тег</b>", key=lb.TAG_SHOT)
assert sent[-1][0] == "sendPhoto" and sent[-1][1]["caption"] == "<b>тег</b>" and sent[-1][2]
assert lb._photo_ids[lb.TAG_SHOT] == "PHOTO_ID"
lb._send_photo(7, shot, "ще раз", key=lb.TAG_SHOT)
assert sent[-1][1]["photo"] == "PHOTO_ID" and not sent[-1][2], "вдруге — за file_id, без завантаження"
lb._send_photo(7, os.path.join(lb.GUIDE_DIR, "нема.jpg"), "без фото", key="x")
assert sent[-1][0] == "sendMessage" and sent[-1][1]["text"] == "без фото", "немає файла — текстом"
FAIL_PHOTO[0] = True
lb._send_photo(7, b"\x89PNG", "картка")
assert sent[-1][0] == "sendMessage", "Telegram відмовив — текстом"
FAIL_PHOTO[0] = False


# --- редагування: у фото — підпис ---------------------------------------------------------------------
class M:
    def __init__(self, photo):
        self.chat = type("C", (), {"id": 7})()
        self.message_id = 9
        self.photo = [1] if photo else None


class Call:
    def __init__(self, photo):
        self.message = M(photo)


lb._edit(Call(True), "готово")
assert sent[-1][0] == "editMessageCaption" and sent[-1][1]["caption"] == "готово"
lb._edit(Call(False), "готово")
assert sent[-1][0] == "editMessageText"

# --- пропозиція аналітики -------------------------------------------------------------------------------
db.setdefault("players", {})["TST1"] = {"name": "Тест", "in_clan": True, "clan_tag": "CT", "telegram_user_id": 77}
weekly_digest.set_enabled(db, 77, False)        # з 08.10.2026 типово увімкнено — пропозиція лише вимкнутим
n = len(sent)
lb.send_digest_offer(77, "uk")
m = sent[-1]
assert len(sent) == n + 1 and m[0] == "sendMessage" and "Понеділок" in m[1]["text"] and "Середа" in m[1]["text"]
kb = json.loads(m[1]["reply_markup"])["inline_keyboard"]
assert kb[0][0]["callback_data"] == "wdg_on"
weekly_digest.set_enabled(db, 77, True)
n = len(sent)
lb.send_digest_offer(77, "uk")
assert len(sent) == n + 1 and json.loads(sent[-1][1]["reply_markup"])["inline_keyboard"][0][0]["callback_data"] == "wdg_off", \
    "увімкнено (типово) — кажемо, що прийде, з «🔕»"
n = len(sent)
db.pop(weekly_digest.STORE, None)
lb.send_digest_offer(12345, "uk")
assert len(sent) == n, "без прив'язаного акаунта — мовчимо"

# --- джерело: усі шляхи — одна функція; прохання тегу — з фото ----------------------------------------
src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
lrb = src("clan_bot/link_reply_bot.py")
assert "_send_photo(uid, os.path.join(GUIDE_DIR, TAG_SHOT), tr(" in lrb
assert "render_for_tag(lr._norm(tag), lang)" in lrb
assert lrb.count("send_after_link_offers(uid, lang)") == 3, "два виклики + оголошення"
assert "link_reply_bot.send_after_link_offers(" in src("clan_bot/miniapp_queue.py")
hc = src("clan_bot/handlers_commands.py")
assert 'call.data == "wdg_on"' in hc and "weekly_digest.set_enabled(db, uid, True)" in hc
assert "def render_for_tag(tag, lang=" in src("clan_bot/profile_card.py")
print("прив'язка: фото тегу, картка профілю, пропозиція аналітики — ok")
