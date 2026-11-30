"""📋 Шаблони відповідей сорука (clan_bot/reply_templates.py, 02.10.2026).

Стережемо:
- «шаблони» від сорука → клавіатура ВИБІРКОВА (бачить лише він), з його кнопками і «Сховати»;
- кнопка у відповідь на повідомлення гравця → службове слово видалено, шаблон із живими цифрами
  відповіддю саме гравцеві; без відповіді — просто в чат;
- не сорук — бот мовчить і нічого не видаляє; звичайна розмова не чіпається;
- типові — по кнопці на клан альянсу від найсильнішого; свої — з перевіркою; заявка з черги.
"""
import json
import os
import sys
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import reply_templates as rt  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402
import clan_bot.alliance as al  # noqa: E402

LADDER = [{"tag": "ACAD", "name": "Академія"}, {"tag": "DEF", "name": "Defenders"}, {"tag": "TOP", "name": "Clash_UA"}]
al.ladder_for_clan = lambda tag: LADDER
rt.clan_of_chat = lambda db_, chat: "TOP"
db["clans"] = {"TOP": {"name": "Clash_UA", "head": {"war_trophies": 4965}},
               "DEF": {"name": "Defenders", "head": {"war_trophies": 3100}}}
db["players"] = {"P1": {"in_clan": True, "clan_tag": "DEF"}, "P2": {"in_clan": True, "clan_tag": "DEF"}}
db.pop(rt.STORE, None)

d = rt.defaults(db, "TOP")
assert [x["l"] for x in d] == ["Clash_UA", "Defenders", "Академія"], d
assert d[0]["c"] == "TOP" and "{rank}" in d[0]["t"]

vals = rt.values_for(db, ["TOP", "DEF"], ranks_fn=lambda tags: {"TOP": 7})
assert vals["TOP"]["rank"] == "#7" and vals["TOP"]["cw"] == 4965 and vals["DEF"]["members"] == "2/50", vals
assert vals["DEF"]["rank"] == "—", "немає місця — тире, а не помилка"
assert rt.render("{rank} {clan} — {cw} CW {unknown} {link}", vals["TOP"]) == \
    "#7 Clash_UA — 4965 CW {unknown} https://royaleapi.com/clan/TOP"
assert "🇺🇦" not in rt.DEFAULT_TEXT, "прапор на Windows — буквами «UA»"

for bad, why in (([{"l": "", "t": "x"}], "назва"), ([{"l": "a" * 30, "t": "x"}], "символів"),
                 ([{"l": "A", "t": "x"}, {"l": "a", "t": "y"}], "повторюється"),
                 ([{"l": "шаблони", "t": "x"}], "зайнята"), ([{"l": str(i), "t": "x"} for i in range(9)], "не більше"),
                 ("рядок", "бита")):
    try:
        rt.clean_items(bad)
        raise AssertionError(f"мало відмовити: {bad}")
    except ValueError as e:
        assert why in str(e), (why, e)
assert rt.clean_items([{"l": "  Мій   клан ", "t": " текст ", "c": "#def"}]) == [{"l": "Мій клан", "t": "текст", "c": "DEF"}]

# --- у чаті ------------------------------------------------------------------------------------------------
sent, deleted = [], []


class Bot:
    def send_message(self, chat, text, **k):
        sent.append((chat, text, k))

    def delete_message(self, chat, mid):
        deleted.append(mid)


STAFF, PLAYER, PLAYER2 = 1, 2, 3
staff = lambda uid, chat: uid == STAFF  # noqa: E731


def user(uid, bot_=False):
    return NS(id=uid, first_name=f"U{uid}", is_bot=bot_)


def msg(uid, text, mid=10, reply=None, anon=False):
    u = user(rt.ANON_ID if anon else uid)
    return NS(text=text, message_id=mid, chat=NS(id=-5), from_user=u, reply_to_message=reply,
              sender_chat=NS(id=-5) if anon else None)


bot = Bot()
assert not rt.handle(bot, db, msg(PLAYER, "шаблони"), staff), "гравцю — нічого"
assert not rt.handle(bot, db, msg(PLAYER, "Defenders"), staff)
assert not rt.handle(bot, db, msg(STAFF, "привіт усім"), staff), "звичайна розмова сорука — не наша"
assert not sent and not deleted

# Показати кнопки: відповідь на «шаблони» + ЗГАДКА сорука (тримає клавіатуру, якщо «шаблони» видалили).
assert rt.handle(bot, db, msg(STAFF, "Шаблони"), staff)
_c, t, kw = sent[-1]
kb = json.loads(kw["reply_markup"].to_json())
assert kb["selective"] is True and kw["reply_to_message_id"] == 10, kw
assert "tg://user?id=1" in t and kw["parse_mode"] == "HTML", t
labels = [b["text"] for row in kb["keyboard"] for b in row]
assert labels == ["Clash_UA", "Defenders", "Академія"], labels
assert not kb.get("is_persistent"), "інакше Telegram не покаже значок «згорнути/розгорнути»"
assert "значок клавіатури" in t
# Анонімний адмін: згадати нікого, тож попереджаємо не видаляти «шаблони».
assert rt.handle(bot, db, msg(STAFF, "шаблони", anon=True), lambda u, c: True)
assert "tg://user" not in sent[-1][1] and "не видаляй" in sent[-1][1]

# --- кому відповідати: останньому ГРАВЦЕВІ, а не боту чи сорукові ------------------------------------------
rt._recent.clear()
for m in (msg(PLAYER, "#TAG1", mid=50), msg(PLAYER2, "а я?", mid=51), msg(STAFF, "зараз", mid=52),
          NS(text="бот", message_id=53, chat=NS(id=-5), from_user=user(99, bot_=True), sender_chat=None),
          msg(0, "анонім", mid=54, anon=True)):
    rt.note(m)
assert [r[0] for r in rt._recent[-5]] == [50, 51, 52], "бота й анонімного адміна не пам'ятаємо"
bot_msg = NS(message_id=40, from_user=user(99, bot_=True), sender_chat=None)
assert rt.handle(bot, db, msg(STAFF, "Clash_UA", mid=11, reply=bot_msg), staff, ranks_fn=lambda tags: {"TOP": 7})
_c, text, kw = sent[-1]
assert deleted == [11], deleted
assert kw["reply_to_message_id"] == 51, "відповідь на повідомлення бота не рахується — останній гравець"
assert "«Clash_UA»" in text and "🏆 #7 в Україні · ⚔️ 4965 кубків КВ" in text, (text, kw)
assert "🔗 https://royaleapi.com/clan/TOP" in text and "{" not in text, text

player_msg = NS(message_id=50, from_user=user(PLAYER), sender_chat=None)
assert rt.handle(bot, db, msg(STAFF, "Defenders", mid=12, reply=player_msg), staff)
assert sent[-1][2]["reply_to_message_id"] == 50, "сорук сам відповів гравцеві — саме йому"

rt._recent.clear()
assert rt.handle(bot, db, msg(STAFF, "Defenders", mid=13), staff)
assert "reply_to_message_id" not in sent[-1][2], "нікому відповідати — просто в чат"
assert rt.pick_target(-5, STAFF, staff) is None
rt.note(msg(PLAYER, "давно", mid=60), now=1000)
assert rt.pick_target(-5, STAFF, staff, now=1000 + rt.RECENT_TTL_SEC + 1) is None, "старше 3 годин — ні"

assert rt.handle(bot, db, msg(STAFF, rt.HIDE_LABEL, mid=14), staff)
assert json.loads(sent[-1][2]["reply_markup"].to_json()).get("remove_keyboard") is True

# Свої шаблони замість типових: стара типова назва вже не спрацьовує.
db[rt.STORE] = {str(STAFF): [{"l": "Привіт", "t": "Вітаю, {clan}!", "c": "DEF"}]}
assert not rt.handle(bot, db, msg(STAFF, "Clash_UA", mid=15), staff)
assert rt.handle(bot, db, msg(STAFF, "Привіт", mid=16, reply=player_msg), staff)
assert sent[-1][1] == "Вітаю, Defenders!"

# --- заявка з застосунку ------------------------------------------------------------------------------------
from clan_bot import miniapp_queue as mq  # noqa: E402

ok, _ = mq._apply_reply_templates_set({"user_id": 9, "items": [{"l": "A", "t": "B"}]})
assert ok and db[rt.STORE]["9"] == [{"l": "A", "t": "B", "c": ""}]
ok, why = mq._apply_reply_templates_set({"user_id": 9, "items": [{"l": "", "t": "B"}]})
assert not ok and db[rt.STORE]["9"][0]["l"] == "A", "бита заявка нічого не псує"
ok, _ = mq._apply_reply_templates_set({"user_id": 9, "items": None})
assert ok and "9" not in db[rt.STORE]
assert mq._HANDLERS["reply_templates_set"] is mq._apply_reply_templates_set

src = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
i_tpl = src.index("reply_templates.handle(bot, db, message, is_admin")
assert src.index("reply_templates.note(message)") < i_tpl, "запам'ятати — до обробки шаблону"
assert i_tpl < src.index("# --- СЛОВА-ТРИГЕРИ") and i_tpl < src.index("# --- ПІДКЛЮЧЕННЯ В ГРУПІ"), "шаблони — першими"
app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '@app.get("/api/reply_templates")' in app and '@app.post("/api/reply_templates")' in app
assert app.count("_admin_ctx(request, chat") >= 2
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "card.appendChild(tplBlock());" in page and "screen.appendChild(tplCard());" in page
assert "$('tpp').textContent = fill(x.t, x.c)" in page, "попередній перегляд — лише текстом"
print("шаблони відповідей сорука: ok")

# --- приймальня: кнопки «за замовчуванням», без слова «шаблони» ---------------------------------------------
db.pop(rt.SHOWN, None)
db.pop(rt.STORE, None)
sent.clear()
saves = []
REC = {"-5"}
assert not rt.auto_show(bot, db, msg(PLAYER, "привіт"), staff, REC), "гравцю — ні"
assert rt.auto_show(bot, db, msg(STAFF, "добрий вечір", mid=70), staff, REC, save=lambda d: saves.append(1))
assert sent[-1][2]["reply_to_message_id"] == 70 and json.loads(sent[-1][2]["reply_markup"].to_json())["selective"]
assert saves, "позначку збережено"
assert not rt.auto_show(bot, db, msg(STAFF, "ще щось", mid=71), staff, REC), "один раз, а не на кожне повідомлення"
assert not rt.auto_show(bot, db, msg(STAFF, "x", mid=72), staff, {"-999"}), "не приймальня — без автопоказу"
assert rt.auto_show(bot, db, msg(STAFF, "анонімно", mid=73, anon=True), lambda u, c: True, REC)
assert "не видаляй" in sent[-1][1]
ok, _ = mq._apply_reply_templates_set({"user_id": STAFF, "items": [{"l": "Нова", "t": "T"}]})
assert ok and rt.auto_show(bot, db, msg(STAFF, "після правок", mid=74), staff, REC), "змінив шаблони — кнопки знову"
labels = [b["text"] for row in json.loads(sent[-1][2]["reply_markup"].to_json())["keyboard"] for b in row]
assert labels == ["Нова"], labels
assert "reply_templates.auto_show(bot, db, message, is_admin, reception_chat_ids(), save=save_db)" in src
print("автопоказ у приймальні: ok")

