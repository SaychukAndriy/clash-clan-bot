"""Два ігрові акаунти в однієї людини: нагадування, тег у чаті, /причина.

Три баги, які тут стережуться (знайдені 13.09.2026, у 12 людей зі 213 — два
акаунти, у чотирьох обидва в одному клані):

1. Нагадування в приват губило другий акаунт. Пауза «15 хв на людину» пускала
   перше повідомлення й мовчки з'їдала друге — у звіті твін «пропущений», а
   людина так і не дізнавалась про його борг. Тепер одне повідомлення про всі
   акаунти, а пауза стоїть на пару «людина + акаунт».
2. Тег у чаті: «@a @b @a» — той самий @ двічі, і жоден не каже, про котрий
   акаунт мова. Тепер рядок на людину: «@a — Мейн 2/4 · Твін 0/4».
3. /причина в приваті лягала на перший акаунт, а кнопки днів відмовляли
   другому «це не твій профіль». Тепер бот питає, для якого.

Функції обробника беремо СПРАВЖНІ, вирізані з файла: `handlers_commands` тягне
за собою весь бот.
"""
import ast
import io
import json
import os
import sys
import tempfile
import time
import types as pytypes

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
seed = {
    "clans": {"AAA": {"tag": "AAA", "name": "Перший", "language": "uk"},
              "BBB": {"tag": "BBB", "name": "Другий", "language": "uk"}},
    "players": {
        "MAIN1": {"name": "Мейн", "clan_tag": "AAA", "in_clan": True, "telegram_user_id": 777,
                  "tg": "@twinny"},
        "TWIN1": {"name": "Твін", "clan_tag": "AAA", "in_clan": True, "telegram_user_id": 777,
                  "tg": "twinny"},
        "FAR1": {"name": "Далекий", "clan_tag": "BBB", "in_clan": True, "telegram_user_id": 777},
        "SOLO1": {"name": "Соло", "clan_tag": "AAA", "in_clan": True, "telegram_user_id": 888,
                  "tg": "@solo_one"},
        "GONE1": {"name": "Пішов", "clan_tag": "AAA", "in_clan": False, "telegram_user_id": 777},
        "NICK1": {"name": "За ніком", "clan_tag": "AAA", "in_clan": True, "tg": "@by_name"},
    },
    "cw_deck_tracker": {"AAA": {"today_played_cache": {"MAIN1": 2, "TWIN1": 0}}},
}
json.dump(seed, open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot.templates_db import db  # noqa: E402
from clan_bot import cw_excuse, dm_reminders as dm  # noqa: E402
from clan_bot.display_names import cw_debtor_tag_lines  # noqa: E402


def user(uid, username=None):
    return pytypes.SimpleNamespace(id=uid, username=username)


# ------------------------------------------------------ Хто чиї акаунти

mine = [t for t, _p in cw_excuse.find_linked_players_for_user(user(777))]
assert sorted(mine) == ["FAR1", "MAIN1", "TWIN1"], mine   # вийшлий із клану — не рахується
assert cw_excuse.user_owns_player(user(777), "#twin1")
assert not cw_excuse.user_owns_player(user(888), "TWIN1")
assert not cw_excuse.user_owns_player(user(777), "")
# За @ніком — лише коли за id не знайшлось нічого: «схоже на мій» не змішуємо
# з «точно мій».
assert [t for t, _ in cw_excuse.find_linked_players_for_user(user(999, "by_name"))] == ["NICK1"]
assert [t for t, _ in cw_excuse.find_linked_players_for_user(user(888, "by_name"))] == ["SOLO1"]
assert cw_excuse.find_linked_player_for_user(user(123)) == (None, None)

mk = cw_excuse.build_cw_excuse_account_markup(
    cw_excuse.find_linked_players_for_user(user(777)), "uk", {"MAIN1": 2, "TWIN1": 0})
rows = [[b.to_dict() for b in row] for row in mk.keyboard]
labels = [r[0]["text"] for r in rows]
datas = [r[0]["callback_data"] for r in rows]
assert "Твін · 0/4" in labels and "Мейн · 2/4" in labels, labels
assert datas[-1] == "cw_excuse_acc_" and all(len(d.encode()) <= 64 for d in datas), datas

# ----------------------------------------------------------- Тег у чаті

debtors = [
    {"tag": "MAIN1", "name": "Мейн", "used": 2, "tg": "@twinny", "telegram_user_id": 777, "tag_in_chat": True},
    {"tag": "SOLO1", "name": "Соло <b>", "used": 1, "tg": "solo_one", "telegram_user_id": 888, "tag_in_chat": True},
    {"tag": "TWIN1", "name": "Твін", "used": 0, "tg": "TWINNY", "telegram_user_id": 777, "tag_in_chat": True},
    {"tag": "EXC1", "name": "З причиною", "used": 0, "tg": "@exc", "tag_in_chat": False},
    {"tag": "NOTG", "name": "Без ника", "used": 0, "tg": None, "tag_in_chat": True},
    {"tag": "NICK1", "name": "За ніком", "used": 3, "tg": "@by_name", "tag_in_chat": True},
]
lines = cw_debtor_tag_lines(debtors)
assert lines == [
    '<a href="https://royaleapi.com/player/MAIN1">Мейн</a> @twinny — <b>2/4</b> · '
    '<a href="https://royaleapi.com/player/TWIN1">Твін</a> <b>0/4</b>',
    '<a href="https://royaleapi.com/player/SOLO1">Соло &lt;b&gt;</a> @solo_one — <b>1/4</b>',
    '<a href="https://royaleapi.com/player/NICK1">За ніком</a> @by_name — <b>3/4</b>',
], lines
# Ніки — веб-посилання, тож без цього Telegram чіплятиме прев'ю RoyaleAPI під кожне повідомлення тегу.
_hc = io.open("clan_bot/handlers_commands.py", encoding="utf-8").read()
_i = _hc.index("def send_cw_debtor_tag_messages")
assert "disable_web_page_preview=True" in _hc[_i:_hc.index("\ndef ", _i + 10)], "прев'ю в тегу КВ"

# ------------------------------------------------ Нагадування в приват

sent = []


class FakeBot:
    def send_message(self, chat_id, text, **kw):
        sent.append((chat_id, text))


dm.bot = FakeBot()
dm.time.sleep = lambda s: None
dm.cw_is_training_now = lambda tag, conf: False
dm.format_cw_time_left = lambda conf, tag, lang: "2 год"
dm.cw_day_end_local_hm = lambda conf, tag: (12, 30)
DEBT = [
    {"tag": "MAIN1", "name": "Мейн", "used": 2, "has_excuse": False, "tg": "@twinny",
     "telegram_user_id": 777},
    {"tag": "SOLO1", "name": "Соло", "used": 0, "has_excuse": False, "tg": "@solo_one",
     "telegram_user_id": 888},
    {"tag": "TWIN1", "name": "Твін", "used": 0, "has_excuse": False, "tg": "twinny",
     "telegram_user_id": 777},
    {"tag": "EXC1", "name": "З причиною", "used": 0, "has_excuse": True, "telegram_user_id": 555},
    {"tag": "NOID", "name": "Без id", "used": 0, "has_excuse": False, "tg": "@noid"},
]
dm.get_debtors_info = lambda clan_tag: (None, None, None, None, None, None, [dict(r) for r in DEBT])

conf = seed["clans"]["AAA"]
rep = dm.send_cw_reminders("AAA", conf, "uk")
by_uid = {}
for uid, text in sent:
    by_uid.setdefault(uid, []).append(text)
assert sorted(by_uid) == [777, 888], by_uid
assert len(by_uid[777]) == 1, "людина з двома боржниками мала отримати ОДНЕ повідомлення"
assert "Мейн" in by_uid[777][0] and "Твін" in by_uid[777][0], by_uid[777][0]
assert "2/4" in by_uid[777][0] and "0/4" in by_uid[777][0]
assert "для якого акаунта" in by_uid[777][0]
assert "Соло" in by_uid[888][0] and "для якого акаунта" not in by_uid[888][0]
assert rep["sent"] == 2 and rep["skipped_excuse"] == 1 and rep["no_link"] == ["@noid"], rep

# Друге натискання за 15 хв — нікому не пишемо.
sent.clear()
rep = dm.send_cw_reminders("AAA", conf, "uk")
assert not sent and rep["skipped_recent"] == 2, (sent, rep)

# А от інший акаунт тієї ж людини (інший клан, ті самі години) — пишемо.
# Доти пауза «на людину» з'їдала саме його.
DEBT[:] = [{"tag": "FAR1", "name": "Далекий", "used": 1, "has_excuse": False,
            "telegram_user_id": 777}]
rep = dm.send_cw_reminders("BBB", seed["clans"]["BBB"], "uk")
assert rep["sent"] == 1 and len(sent) == 1 and "Далекий" in sent[0][1], (rep, sent)

# Пауза — на кожен акаунт окремо; позначки старші за 15 хв прибираються.
now = int(time.time())
db["dm_last_sent"] = {"1|OLD": now - dm.DM_MIN_RESEND_SEC - 5, "1": now - 10**6}
dm._mark_sent(1, ["A", "B"])
assert set(db["dm_last_sent"]) == {"1|A", "1|B"}, db["dm_last_sent"]
assert dm._recently_sent(1, ["A", "B"]) and dm._recently_sent(1, "A")
assert not dm._recently_sent(1, ["A", "C"]), "новий акаунт у списку — писати треба"

# ----------------------------------------------- /причина: для якого акаунта

src = io.open("clan_bot/handlers_commands.py", encoding="utf-8").read()
tree = ast.parse(src)
want = {"_resolve_prichina_target"}
nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want]
assert len(nodes) == 1
replies = []


class ReplyBot:
    def reply_to(self, message, text, **kw):
        replies.append((text, kw.get("reply_markup")))


from clan_bot.clan_api import normalize_tag  # noqa: E402
from clan_bot.i18n import tr  # noqa: E402

ns = {
    "bot": ReplyBot(), "db": db, "tr": tr, "normalize_tag": normalize_tag,
    "find_linked_players_for_user": cw_excuse.find_linked_players_for_user,
    "find_linked_player_for_user": cw_excuse.find_linked_player_for_user,
    "parse_prichina_tag_and_reason": cw_excuse.parse_prichina_tag_and_reason,
    "parse_prichina_username_and_reason": cw_excuse.parse_prichina_username_and_reason,
    "set_cw_excuse_pending": cw_excuse.set_cw_excuse_pending,
    "build_cw_excuse_account_markup": cw_excuse.build_cw_excuse_account_markup,
    "get_clan_config_by_chat": lambda chat_id: {"tag": "BBB"} if chat_id == -200 else {"tag": "AAA"},
}
exec(compile(ast.Module(nodes, []), "clan_bot/handlers_commands.py", "exec"), ns)
resolve = ns["_resolve_prichina_target"]


def msg(uid, chat_type="private", chat_id=None):
    return pytypes.SimpleNamespace(
        from_user=user(uid), chat=pytypes.SimpleNamespace(type=chat_type, id=chat_id or uid),
        reply_to_message=None)


# Один акаунт — як раніше, без питань.
assert resolve(msg(888), False, "хворію", "uk")[:3] == ("SOLO1", db["players"]["SOLO1"], "хворію")

# Кілька акаунтів у приваті — питання кнопками, причина чекає.
replies.clear()
assert resolve(msg(777), False, "у відпустці", "uk") == (False, None, None, False)
assert replies and "кілька акаунтів" in replies[0][0], replies
pend = cw_excuse.get_cw_excuse_pending(777)
assert pend["player_tag"] == "" and pend["text"] == "у відпустці", pend

# «/причина #ТЕГ текст» зі свого акаунта — без питань.
tag, p, reason, on_behalf = resolve(msg(777), False, "#twin1 у відпустці", "uk")
assert (tag, reason, on_behalf) == ("TWIN1", "у відпустці", False), (tag, reason)
# Чужий тег так не пройде — знову питання, а не причина на чужий акаунт.
replies.clear()
assert resolve(msg(777), False, "#SOLO1 текст", "uk")[0] is False and replies

# У чаті клану, де в людини рівно один акаунт, — він і є.
assert resolve(msg(777, "supergroup", -200), False, "не встиг", "uk")[0] == "FAR1"
# А в чаті, де їх два, — питаємо.
replies.clear()
assert resolve(msg(777, "supergroup", -100), False, "не встиг", "uk")[0] is False and replies

print("два акаунти: нагадування одним повідомленням, тег з назвами, /причина питає акаунт")
