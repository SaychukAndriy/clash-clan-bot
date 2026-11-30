"""Прив'язка відповіддю «лінк» / «анлінк» (clan_bot/link_reply.py, link_reply_bot.py), 17.09.2026.

Стережемо:
- слово — лише ВСЕ повідомлення; тег — з #ТЕГ, посилання-запрошення або єдиного голого тега з цифрою;
- лише склад клану цього чату; «вже прив'язано» не чіпає нічого;
- звичайна прив'язка — одразу, «Скасувати» повертає ПОПЕРЕДНІЙ стан і лише 10 хв, лише сорук;
- чужа прив'язка й другий акаунт — лише з підтвердженням; підтвердити може гравець або сорук, стороння
  людина — ні; до підтвердження нічого не змінено;
- «анлінк»: один акаунт — одразу, кілька — кнопками; журнал у чат соруків;
- гравець відв'язує лише СВІЙ акаунт (заявка self_unlink);
- /link у відповідь іде тим самим шляхом.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({"clans": {}, "players": {}}, open(os.environ["DB_FILE"], "w"))

from clan_bot import link_reply as lr  # noqa: E402

assert lr.word_kind(" Лінк! ") == "link" and lr.word_kind("link") == "link" and lr.word_kind("анлінк") == "unlink"
assert lr.word_kind("дай лінк") is None and lr.word_kind("") is None
assert lr.tag_from_text("мій тег #2pvygp8r2 дякую") == "2PVYGP8R2"
assert lr.tag_from_text("https://link.clashroyale.com/invite/friend/uk?tag=2PVYGP8R2&token=x") == "2PVYGP8R2"
assert lr.tag_from_text("2PVYGP8R2") == "2PVYGP8R2"
assert lr.tag_from_text("привіт PLAYER") is None and lr.tag_from_text("") is None
assert lr.tag_from_text("2PVYGP8R2 або 9LQ8UYRC") is None, "два голих — не вгадуємо"

from clan_bot.templates_db import db  # noqa: E402

LEADER, PLAYER, OTHER, STRANGER = 100, 200, 300, 400
MAIN, LOG = -1001, -1002


def reset():
    db.clear()
    db.update({
        "clans": {"AAA": {"tag": "AAA", "name": "Наш", "main_chat_id": MAIN, "log_chat_id": LOG, "language": "uk"},
                  "BBB": {"tag": "BBB", "name": "Чужий", "main_chat_id": -9}},
        "bot_instances": {str(MAIN): "AAA", str(LOG): "AAA", "-9": "BBB"},
        "chat_admins": {str(MAIN): {"owner": [LEADER], "super": [], "admin": []}},
        "players": {
            "2PVYGP8R2": {"name": "Петро", "in_clan": True, "clan_tag": "AAA"},
            "9LQ8UYRC": {"name": "Оля", "in_clan": True, "clan_tag": "AAA", "telegram_user_id": OTHER, "tg": "@olya"},
            "Y0000002": {"name": "Друг", "in_clan": True, "clan_tag": "AAA", "telegram_user_id": PLAYER},
            "PQRL2222": {"name": "Чужинець", "in_clan": True, "clan_tag": "BBB"},
        },
    })


reset()
assert lr.plan_link(db, "AAA", "PQRL2222", PLAYER)[0] == "not_roster"
assert lr.plan_link(db, "AAA", "Y0000002", PLAYER)[0] == "same"
assert lr.plan_link(db, "AAA", "9LQ8UYRC", PLAYER) == ("conflict", {"old_uid": OTHER, "old_tg": "@olya"})
assert lr.plan_link(db, "AAA", "2PVYGP8R2", PLAYER) == ("extra", {"others": ["Y0000002"]})
assert lr.plan_link(db, "AAA", "2PVYGP8R2", 555)[0] == "ok"
assert lr.may_confirm({"uid": PLAYER}, PLAYER, False) and lr.may_confirm({"uid": PLAYER}, LEADER, True)
assert not lr.may_confirm({"uid": PLAYER}, STRANGER, False)
assert lr.self_unlink(db, STRANGER, "9LQ8UYRC")[0] is False
ok, prev = lr.self_unlink(db, OTHER, "9LQ8UYRC")
assert ok and "telegram_user_id" not in db["players"]["9LQ8UYRC"] and prev == {"uid": OTHER, "tg": "@olya"}

# --- Telegram-шар із підставним ботом ---
from clan_bot import link_reply_bot as lb  # noqa: E402


class U:
    def __init__(self, uid, username=None, first_name="X", is_bot=False):
        self.id, self.username, self.first_name, self.is_bot = uid, username, first_name, is_bot


class Chat:
    type, id = "supergroup", MAIN


class Msg:
    def __init__(self, uid, text, reply=None, reply_text=""):
        self.from_user, self.text, self.chat = U(uid, "leader" if uid == LEADER else None), text, Chat()
        self.reply_to_message = None
        if reply is not None:
            r = type("R", (), {})()
            r.from_user, r.text, r.caption = reply, reply_text, None
            self.reply_to_message = r


sent, edits, answers = [], [], []


class FakeBot:
    def send_message(self, chat, text, **kw):
        sent.append((chat, text, kw.get("reply_markup")))
        return type("M", (), {"message_id": len(sent)})()

    def edit_message_text(self, text, chat, mid, **kw):
        edits.append(text)

    # Прохання тегу й картка акаунта тепер фото з підписом (29.09.2026) — рахуємо їх як повідомлення.
    def send_photo(self, chat, photo, caption=None, **kw):
        sent.append((chat, caption, kw.get("reply_markup")))
        return type("M", (), {"message_id": len(sent), "photo": None})()

    def edit_message_caption(self, text, chat, mid, **kw):
        edits.append(text)

    def answer_callback_query(self, cid, text=None, show_alert=False):
        answers.append(text)


lb.bot = FakeBot()
from clan_bot import profile_card  # noqa: E402

profile_card.render_for_tag = lambda tag, lang="uk": None   # без походу в API гри
lb._conf_lang = lambda chat_id: (db["clans"]["AAA"], "uk")
lb._is_staff = lambda uid, chat_id: uid == LEADER
lb._temp = lambda chat_id, text: sent.append((chat_id, text, None))
lb.save_db = lambda d: None


def buttons(markup):
    d = markup.to_dict() if markup else {"inline_keyboard": []}
    return [b["callback_data"] for row in d["inline_keyboard"] for b in row]


def last_in(chat):
    return [s for s in sent if s[0] == chat][-1]


def press(uid, data):
    call = type("C", (), {"id": "1", "data": data, "from_user": U(uid),
                          "message": type("M", (), {"chat": Chat(), "message_id": 1})()})()
    lb.callback(call)


reset()
player = U(555, "petro", "Петро")
# Звичайна: одразу + «Скасувати» + журнал у чат соруків
lb.handle(Msg(LEADER, "лінк", player, "мій тег #2PVYGP8R2"), "link")
assert db["players"]["2PVYGP8R2"]["telegram_user_id"] == 555 and db["players"]["2PVYGP8R2"]["tg"] == "@petro"
undo = buttons(last_in(MAIN)[2])[0]
assert undo.startswith("lk_undo_")
assert any(c == LOG and "прив'язав" in t for c, t, _m in sent), "журнал у чат соруків"
press(STRANGER, undo)
assert db["players"]["2PVYGP8R2"].get("telegram_user_id") == 555 and "Лише для соруків" in answers[-1]
press(LEADER, undo)
assert "telegram_user_id" not in db["players"]["2PVYGP8R2"] and db["players"]["2PVYGP8R2"].get("tg") is None
press(LEADER, undo)
assert "10 хв" in answers[-1], "повторне скасування"

# Чужа прив'язка: без підтвердження нічого не змінено; стороння людина — відмова; гравець — так
reset()
lb.handle(Msg(LEADER, "лінк", player, "#9LQ8UYRC"), "link")
assert db["players"]["9LQ8UYRC"]["telegram_user_id"] == OTHER
ok_btn, no_btn = buttons(last_in(MAIN)[2])
assert ok_btn.startswith("lk_ok_") and "уже прив'язаний" in last_in(MAIN)[1]
press(STRANGER, ok_btn)
assert db["players"]["9LQ8UYRC"]["telegram_user_id"] == OTHER and "Підтвердити може" in answers[-1]
press(555, ok_btn)
assert db["players"]["9LQ8UYRC"]["telegram_user_id"] == 555 and "підтвердив" in edits[-1]
press(LEADER, ok_btn)
assert "неактуальна" in answers[-1]

# Другий акаунт: «Ні» нічого не міняє; сорук підтверджує сам
reset()
friend = U(PLAYER, None, "Друг")
lb.handle(Msg(LEADER, "лінк", friend, "ще мій 2PVYGP8R2"), "link")
ok_btn, no_btn = buttons(last_in(MAIN)[2])
press(LEADER, no_btn)
assert "telegram_user_id" not in db["players"]["2PVYGP8R2"] and "Не прив'язано" in edits[-1]
lb.handle(Msg(LEADER, "лінк", friend, "ще мій 2PVYGP8R2"), "link")
press(LEADER, buttons(last_in(MAIN)[2])[0])
assert db["players"]["2PVYGP8R2"]["telegram_user_id"] == PLAYER

# Не зі складу, без тега, бот
lb.handle(Msg(LEADER, "лінк", player, "#PQRL2222"), "link")
assert "немає в складі" in sent[-1][1]
lb.handle(Msg(LEADER, "лінк", player, "просто текст"), "link")
assert "Не бачу тега" in sent[-1][1]
lb.handle(Msg(LEADER, "лінк", U(1, is_bot=True), "#2PVYGP8R2"), "link")
assert "бота" in sent[-1][1]

# «анлінк»: кілька акаунтів — кнопки; «Усі»
lb.handle(Msg(LEADER, "анлінк", friend, "будь-що"), "unlink")
btns = buttons(last_in(MAIN)[2])
assert len(btns) == 3 and btns[-1].endswith("_ALL"), btns
press(LEADER, btns[-1])
assert not lr.accounts_of(db, PLAYER, "AAA") and "Відв'язано" in edits[-1]
# один акаунт — одразу, зі «Скасувати»
lb.handle(Msg(LEADER, "анлінк", U(OTHER, "olya"), "x"), "unlink")
assert "telegram_user_id" not in db["players"]["9LQ8UYRC"]
press(LEADER, buttons(last_in(MAIN)[2])[0])
assert db["players"]["9LQ8UYRC"]["telegram_user_id"] == OTHER, "скасування відв'язки повертає прив'язку"

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
hm = src("clan_bot/handlers_messages.py")
assert "link_reply.word_kind(text)" in hm and "is_admin(message.from_user.id, message.chat.id)" in hm
hc = src("clan_bot/handlers_commands.py")
assert 'link_reply_bot.handle(message, "link", tag=tag)' in hc and "from . import link_reply_bot  # noqa" in hc
assert '"self_unlink": _apply_self_unlink' in src("clan_bot/miniapp_queue.py")
assert '@app.post("/api/profile/unlink")' in src("miniapp/app.py")
assert "/api/profile/unlink" in src("miniapp/static/index.html")
# --- «Це я»: гравець прив'язує себе сам (варіант В, 26.09.2026) ------------------------------
# Спірну заявку, подану САМИМ гравцем, підтверджує лише сорук: інакше чужий тег можна було б
# просто забрати двома дотиками, і вся перевірка нічого не варта.
assert lr.may_confirm({"uid": 7}, 7, False) is True, "звичайну заявку гравець підтверджує сам"
assert lr.may_confirm({"uid": 7, "self": True}, 7, False) is False, "свою ж заявку — не сам"
assert lr.may_confirm({"uid": 7, "self": True}, 9, True) is True, "сорук вирішує"

from clan_bot import link_reply_bot as lrb  # noqa: E402

assert lrb.parse_join_payload(lrb.join_payload(-1001700000001)) == -1001700000001
assert lrb.parse_join_payload("cw_remind") is None and lrb.parse_join_payload("") is None

# Три рамки самоприв'язки мусять лишитись у коді, бо кожна знімає окремий спосіб зловживання.
lb = src("clan_bot/link_reply_bot.py")
assert "def is_member(" in lb and "lr.plan_link(db" in lb, "склад і членство перевіряємо"
assert '"self": True' in lb, "спірну самозаявку позначаємо"
assert "_notify_staff(conf" in lb, "журнал самоприв'язки"
assert '"self_link": _apply_self_link' in src("clan_bot/miniapp_queue.py")
assert '@app.post("/api/profile/link")' in src("miniapp/app.py")
assert "/api/profile/link" in src("miniapp/static/index.html")

# --- «Це я» у приваті: спершу картка «Це твій акаунт?», потім прив'язка, потім нагадування (27.09.2026)
reset()
sent.clear()
edits.clear()
lrb.is_member = lambda chat_id, uid: True


class PChat:
    type = "private"

    def __init__(self, uid):
        self.id = uid


def pmsg(uid, text):
    m = Msg(uid, text)
    m.chat = PChat(uid)
    m.from_user = U(uid, "petro", "Петро")
    return m


def spress(uid, data):
    call = type("C", (), {"id": "1", "data": data, "from_user": U(uid, "petro", "Петро"),
                          "message": type("M", (), {"chat": PChat(uid), "message_id": 1})()})()
    lrb.self_link_callback(call)


lrb.flow_set(555, MAIN)
lrb.on_self_tag(pmsg(555, "#2PVYGP8R2"))
card = last_in(555)
assert "Це твій акаунт?" in card[1] and buttons(card[2]) == ["sl_yes", "sl_no"], card
assert "telegram_user_id" not in db["players"]["2PVYGP8R2"], "до «Так, це я» нічого не прив'язано"
spress(555, "sl_no")
assert "telegram_user_id" not in db["players"]["2PVYGP8R2"] and "Надішли свій ігровий тег" in edits[-1]
lrb.on_self_tag(pmsg(555, "#2PVYGP8R2"))
spress(555, "sl_yes")
assert db["players"]["2PVYGP8R2"]["telegram_user_id"] == 555
assert "прив'язано до твого Telegram" in edits[-1] and "нагадуватиме" not in edits[-1], "не обіцяти вимкненого"
offer = next(s for s in reversed(sent) if s[0] == 555 and "Останній крок" in (s[1] or ""))
assert "dmp_en_cw_1" in buttons(offer[2]), "одразу — нагадування про КВ"
assert "wdg_off" in buttons(last_in(555)[2]), "а слідом — що прийде в понеділок і середу, з «🔕»"
assert lrb.flow_get(555) is None, "флоу закрито"
spress(555, "sl_yes")
assert "Час вийшов" in (answers[-1] or ""), "повторний дотик по старій картці нічого не робить"

# Спірний тег: картка чесно каже, що вирішує сорук; сорук підтвердив — гравцеві кажемо й пропонуємо нагадування.
lrb.flow_set(556, MAIN)
lrb.on_self_tag(pmsg(556, "#9LQ8UYRC"))
assert "рішення прийме сорук" in last_in(556)[1]
spress(556, "sl_yes")
assert db["players"]["9LQ8UYRC"]["telegram_user_id"] == OTHER, "до рішення сорука нічого не змінено"
ok_btn = [b for b in buttons(last_in(LOG)[2]) if b.startswith("lk_ok_")][0]
lrb.callback(type("C", (), {"id": "1", "data": ok_btn, "from_user": U(LEADER),
                            "message": type("M", (), {"chat": Chat(), "message_id": 1})()})())
assert db["players"]["9LQ8UYRC"]["telegram_user_id"] == 556
assert any(c == 556 and "Сорук підтвердив" in t for c, t, _m in sent), "гравець дізнається про рішення"
assert any(s[0] == 556 and "Останній крок" in (s[1] or "") for s in sent[-3:])

# Запрошення в чаті не обіцяє, що бот «прив'яже» сам: спершу тег і «Так, це я».
from clan_bot.dm_reminders import build_invite_messages  # noqa: E402

inv = build_invite_messages(["@a"], [], "uk")[0][0]
assert "Так, це я" in inv and "прив'яже" not in inv, inv

print("link_reply: ok")
