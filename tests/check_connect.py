"""Підключення клану (clan_bot/connect_clan.py + connect_wizard.py), погоджено 15.09.2026.

Стережемо те, що в проді видно лише після шкоди:
- підключає лише адмін групи в Telegram — і в майстрі, і старим тегом у групі;
- ніхто не стає глобальним супер-адміном; той, хто підключив, — власник саме цього чату;
- бот без прав адміна не «підключається мовчки», а просить права;
- клан, прив'язаний до іншого чату, не перехоплюється;
- адміни групи в Telegram отримують роль admin (боти й ті, в кого вже є роль, — ні);
- майстер повністю: чат → тег → підтвердження → чат соруків → підсумок;
- кнопка «обрати чат» просить права людини не менші, ніж права бота (вимога Telegram);
- гайд відкривається на розділі з посилання, а текст розділу не бреше про /link.
"""
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {}, "players": {}}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

from clan_bot import connect_clan as cc  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

# --- посилання і тег ------------------------------------------------------------
assert cc.decode_chat(cc.encode_chat(-1001700000001)) == -1001700000001
assert cc.start_payload(-100123) == "connect_cn100123" and cc.start_payload() == "connect"
assert cc.parse_start_payload("connect_cn100123") == (True, -100123)
assert cc.parse_start_payload("connect") == (True, None)
assert cc.parse_start_payload("cw_remind") == (False, None)
assert cc.parse_start_payload("connect_xx")[0] and cc.parse_start_payload("connect_xx")[1] is None
for raw, want in [("#qu9ucu28", "QU9UCU28"), ("QU9UCU28", "QU9UCU28"), ("  #GQ9VJUCU ", "GQ9VJUCU"),
                  ("https://link.clashroyale.com/invite/clan/en?tag=GQ9VJUCU&token=abc", "GQ9VJUCU"),
                  ("мій клан #LQCVJ899 дякую", "LQCVJ899"), ("привіт", None), ("#HELLO", None)]:
    assert cc.parse_tag(raw) == want, (raw, cc.parse_tag(raw))


# --- підставний Telegram ------------------------------------------------------------
class U:
    def __init__(self, uid, username=None, is_bot=False, first_name="X"):
        self.id, self.username, self.is_bot, self.first_name = uid, username, is_bot, first_name
        self.language_code = "uk"


class Member:
    def __init__(self, status, user=None, **rights):
        self.status, self.user = status, user
        for k, v in rights.items():
            setattr(self, k, v)


class Chat:
    def __init__(self, cid, title, type_="supergroup"):
        self.id, self.title, self.type = cid, title, type_


class Msg:
    _n = 0

    def __init__(self):
        Msg._n += 1
        self.message_id = Msg._n


BOT_ID = 999


class FakeBot:
    def __init__(self):
        self.members = {}      # (chat, uid) -> Member
        self.chats = {}
        self.sent = []         # (chat, text, markup)
        self.photos = []

    def get_me(self):
        return type("Me", (), {"id": BOT_ID, "username": "prostir_bot"})()

    def get_chat(self, cid):
        if cid not in self.chats:
            raise RuntimeError("chat not found")
        return self.chats[cid]

    def get_chat_member(self, cid, uid):
        if (cid, uid) not in self.members:
            raise RuntimeError("user not found")
        return self.members[(cid, uid)]

    def get_chat_administrators(self, cid):
        return [m for (c, _u), m in self.members.items() if c == cid and m.status in cc.TG_ADMIN]

    def send_message(self, cid, text, **kw):
        self.sent.append((cid, text, kw.get("reply_markup")))
        return Msg()

    def send_photo(self, cid, photo, caption=None, **kw):
        self.photos.append((cid, caption, kw.get("reply_markup")))
        return Msg()

    def delete_message(self, *a, **k):
        return True

    def edit_message_reply_markup(self, *a, **k):
        return True

    def set_my_commands(self, *a, **k):
        return True

    def delete_my_commands(self, *a, **k):
        return True

    def answer_callback_query(self, *a, **k):
        return True


fb = FakeBot()
MAIN, STAFF, OTHER = -1001, -1002, -1003
LEADER, MEMBER, COLEAD = 11, 12, 13
fb.chats = {MAIN: Chat(MAIN, "Family Chat"), STAFF: Chat(STAFF, "Соруки"), OTHER: Chat(OTHER, "Інший"),
            5: Chat(5, "приват", "private")}
admin_rights = dict(can_manage_chat=True, can_delete_messages=True, can_pin_messages=True)
fb.members = {
    (MAIN, LEADER): Member("creator", U(LEADER, "leader")),
    (MAIN, COLEAD): Member("administrator", U(COLEAD, "colead"), **admin_rights),
    (MAIN, MEMBER): Member("member", U(MEMBER)),
    (MAIN, BOT_ID): Member("administrator", U(BOT_ID, "prostir_bot", is_bot=True), **admin_rights),
    (STAFF, LEADER): Member("administrator", U(LEADER, "leader"), **admin_rights),
    (STAFF, BOT_ID): Member("member", U(BOT_ID, "prostir_bot", is_bot=True)),
    (OTHER, LEADER): Member("creator", U(LEADER, "leader")),
}

# --- chat_check і ролі ------------------------------------------------------------------
chk = cc.chat_check(fb, MAIN, LEADER, BOT_ID)
assert chk["ok"] and chk["title"] == "Family Chat" and not chk["bot_missing"], chk
assert not cc.chat_check(fb, MAIN, MEMBER, BOT_ID)["user_admin"]
assert cc.chat_check(fb, STAFF, LEADER, BOT_ID)["bot_admin"] is False
assert cc.chat_check(fb, 5, LEADER, BOT_ID)["error"] == "not_group"
cc.GET_CHAT_PAUSE_SEC = 0
assert cc.chat_check(fb, -777, LEADER, BOT_ID)["error"] == "no_chat"


# Щойно створена група: перші запити «chat not found», потім бот уже там.
class LateBot(FakeBot):
    def __init__(self, src, fails):
        self.__dict__.update(src.__dict__)
        self.fails = fails

    def get_chat(self, cid):
        if self.fails:
            self.fails -= 1
            raise RuntimeError("Bad Request: chat not found")
        return FakeBot.get_chat(self, cid)


late = cc.chat_check(LateBot(fb, 2), MAIN, LEADER, BOT_ID)
assert late["ok"] and late["error"] is None and late["chat_id"] == MAIN, late


# Звичайна група стала супергрупою: кнопка віддала старий id, Telegram каже новий.
class Upgraded(Exception):
    result_json = {"ok": False, "description": "Bad Request: group chat was upgraded to a supergroup chat",
                   "parameters": {"migrate_to_chat_id": MAIN}}


class MigBot(FakeBot):
    def __init__(self, src):
        self.__dict__.update(src.__dict__)

    def get_chat(self, cid):
        if cid == -5100000008:
            raise Upgraded()
        return FakeBot.get_chat(self, cid)


mig = cc.chat_check(MigBot(fb), -5100000008, LEADER, BOT_ID)
assert mig["ok"] and mig["chat_id"] == MAIN, mig
fb.members[(OTHER, BOT_ID)] = Member("administrator", U(BOT_ID, is_bot=True), can_manage_chat=True)
assert set(cc.chat_check(fb, OTHER, LEADER, BOT_ID)["bot_missing"]) == {"can_delete_messages", "can_pin_messages"}

scratch = {}
assert cc.grant(scratch, MAIN, 1, "admin") and not cc.grant(scratch, MAIN, 1, "admin")
assert cc.grant(scratch, MAIN, 1, "owner"), "підключення підвищує до власника"
assert scratch["chat_admins"][str(MAIN)] == {"owner": [1], "super": [], "admin": []}
assert not cc.grant(scratch, MAIN, 1, "admin"), "власника не понижуємо"

# --- майстер ---------------------------------------------------------------------------------
from clan_bot import connect_wizard as wz  # noqa: E402
from clan_bot import handlers_commands, sync_cw  # noqa: E402

for name in ("get_me", "get_chat", "get_chat_member", "get_chat_administrators", "send_message", "send_photo",
             "delete_message", "edit_message_reply_markup", "set_my_commands", "delete_my_commands",
             "answer_callback_query"):
    setattr(wz.bot, name, getattr(fb, name))
wz.save_db = lambda d: None
handlers_commands.sync_private_menu_button = lambda uid: None
synced = []
sync_cw.sync_and_welcome_for_clan = lambda conf, suppress_welcome=False: synced.append(conf["tag"])
INFO = {"GQ9VJUCU": {"name": "Family Ukraine", "tag": "#GQ9VJUCU", "members": 49, "clanWarTrophies": 5255,
                     "badgeId": 16000000, "location": {"name": "Ukraine"}},
        "LQCVJ899": {"name": "Clash_UA", "members": 49, "clanWarTrophies": 4965}}
wz.clan_info_request = lambda tag: INFO.get(cc._norm(tag))
import clan_bot.clan_badge as cb  # noqa: E402
cb.badge_png = lambda *a, **k: None

db.clear()
db.update({"clans": {"LQCVJ899": {"tag": "LQCVJ899", "name": "Clash_UA", "main_chat_id": -5555}},
           "bot_instances": {"-5555": "LQCVJ899"}, "players": {}, "super_admins": [42], "chat_admins": {}})


class TMsg:
    def __init__(self, uid, text, chat_type="private"):
        self.from_user = U(uid, "leader")
        self.text = text
        self.chat = type("C", (), {"type": chat_type, "id": uid})()


def texts(since=0):
    return "\n".join(t for _c, t, _m in fb.sent[since:])


leader = U(LEADER, "leader")

# 0. Старт із меню: пояснення + клавіатура з кнопкою Telegram «обрати чат»
wz.start(leader)
kb = fb.sent[-1][2]
btn = kb.keyboard[0][0]
rc = btn["request_chat"] if isinstance(btn, dict) else btn.to_dict()["request_chat"]
assert rc["request_id"] == cc.REQ_MAIN and rc["chat_is_channel"] is False
assert all(rc["user_administrator_rights"][r] for r in cc.BOT_RIGHTS), "права людини ⊇ права бота"
assert all(rc["bot_administrator_rights"][r] for r in cc.BOT_RIGHTS)
assert cc.flow_get(db, LEADER)["step"] == "chat"

# 1а. Рядовий учасник обрав чат — відмова, у базі нічого
n = len(fb.sent)
wz.on_chat(U(MEMBER), MAIN, cc.REQ_MAIN)
assert "не адміністратор" in texts(n) and str(MAIN) not in db.get("bot_instances", {})

# 1б. Бот не адмін у групі — просимо права, кнопка «перевірити ще раз»
n = len(fb.sent)
wz.on_chat(leader, STAFF, cc.REQ_MAIN)
assert "не адміністратор" in texts(n) and cc.flow_get(db, LEADER)["pending"] == STAFF

# 1в. Усе гаразд — крок тегу
n = len(fb.sent)
wz.on_chat(leader, MAIN, cc.REQ_MAIN)
f = cc.flow_get(db, LEADER)
assert f["step"] == "tag" and f["chat"] == MAIN, f
assert wz.awaiting_tag(TMsg(LEADER, "#GQ9VJUCU")) and not wz.awaiting_tag(TMsg(LEADER, "/start"))
assert not wz.awaiting_tag(TMsg(LEADER, "#GQ9VJUCU", "supergroup")), "у групі тег майстра не ловимо"

# 2. Тег: не тег / не знайдено / уже чужий / правильний
n = len(fb.sent)
wz.on_tag(TMsg(LEADER, "привіт"))
assert "не схоже" in texts(n)
wz.on_tag(TMsg(LEADER, "#2PVYGP8R"))
assert "не знайдено" in texts(n)
wz.on_tag(TMsg(LEADER, "#LQCVJ899"))
assert "уже підключений до іншого чату" in texts(n) and cc.flow_get(db, LEADER)["step"] == "tag"
wz.on_tag(TMsg(LEADER, "#gq9vjucu"))
f = cc.flow_get(db, LEADER)
assert f["step"] == "confirm" and f["tag"] == "GQ9VJUCU"
assert "Family Ukraine" in fb.sent[-1][1] and "Це твій клан" in fb.sent[-1][1]

# 3. Підтвердження → підключено
n = len(fb.sent)
wz.confirm(leader)
conf = db["clans"]["GQ9VJUCU"]
assert conf["main_chat_id"] == MAIN and conf["language"] == "uk" and db["bot_instances"][str(MAIN)] == "GQ9VJUCU"
roles = db["chat_admins"][str(MAIN)]
assert roles["owner"] == [LEADER] and roles["admin"] == [], ("адмін групи в Telegram прав у боті не отримує", roles)
assert db["super_admins"] == [42], "глобальних супер-адмінів не додаємо"
assert any(c == MAIN and "підключено до цього чату" in t for c, t, _m in fb.sent[n:]), "оголошення в групі"
assert "Клан <b>Family Ukraine</b> підключено" in texts(n) and cc.flow_get(db, LEADER)["step"] == "staff"
time.sleep(0.2)
assert synced == ["GQ9VJUCU"], "склад має синхронізуватись"

# 3б. Власник дізнався про новий клан; у клані записано, коли й ким підключено
from clan_bot.config_runtime import OWNER_ID  # noqa: E402

owner_msgs = [tx for c, tx, _m in fb.sent[n:] if c == OWNER_ID]
assert owner_msgs and "Підключено новий клан" in owner_msgs[0] and "Family Ukraine" in owner_msgs[0]     and "@leader" in owner_msgs[0], owner_msgs
assert conf["connected_by"] == LEADER and conf["connected_ts"] > 0

# 4. Чат соруків: той самий — відмова; бот не адмін — відмова; далі гаразд
n = len(fb.sent)
wz.on_chat(leader, MAIN, cc.REQ_STAFF)
assert "той самий чат" in texts(n)
wz.on_chat(leader, STAFF, cc.REQ_STAFF)
assert "адміном маєш бути і ти, і я" in texts(n)
fb.members[(STAFF, BOT_ID)] = Member("administrator", U(BOT_ID, is_bot=True), **admin_rights)
n = len(fb.sent)
wz.on_chat(leader, STAFF, cc.REQ_STAFF)
assert conf["log_chat_id"] == STAFF and db["bot_instances"][str(STAFF)] == "GQ9VJUCU"
assert any(c == STAFF and "службові звіти" in t for c, t, _m in fb.sent[n:])
assert "🎉" in texts(n) and "Чат соруків: Соруки" in texts(n) and cc.flow_get(db, LEADER) is None

# 5. Повторний майстер для вже підключеного чату — не перепідключає, одразу підсумок
n = len(fb.sent)
wz.start(leader, MAIN)
assert "уже підключений до клану" in texts(n) and db["clans"]["GQ9VJUCU"]["log_chat_id"] == STAFF

# 6. Застаріле підтвердження без кроку — не падає і нічого не підключає
cc.flow_clear(db, LEADER)
n = len(fb.sent)
wz.confirm(leader)
assert "неактуальне" in texts(n)

# --- кинуте підключення: власнику раз, про кожну людину — один раз ----------------------------
cc.flow_set(db, 88, now=1000, step="tag", started_ts=1000, who="@quitter", abandon_notified=False)
cc.flow_set(db, 89, now=1000, step="chat", started_ts=1000 + wz.ABANDON_AFTER_SEC, who="@fresh", abandon_notified=False)
n = len(fb.sent)
assert wz.report_abandoned(now=1000 + wz.ABANDON_AFTER_SEC + 5) == 1
rep = [tx for c, tx, _m in fb.sent[n:] if c == OWNER_ID]
assert rep and "@quitter" in rep[0] and "не надіслав тег" in rep[0] and "@fresh" not in rep[0], rep
assert wz.report_abandoned(now=1000 + wz.ABANDON_AFTER_SEC + 10) == 0, "удруге про ту саму людину не пишемо"
n = len(fb.sent)
wz.notify_owner_connected({"tag": "X", "name": "X"}, U(OWNER_ID), "t", [], "майстер")
assert len(fb.sent) == n, "власник сам себе не сповіщає"

# --- стан майстра старіє -------------------------------------------------------------------------
cc.flow_set(db, 77, now=1000, step="tag")
assert cc.flow_get(db, 77, now=1000 + cc.FLOW_TTL_SEC + 1) is None

# --- старий шлях у групі й код довкола ---------------------------------------------------------------
src = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
assert 'setdefault("super_admins"' not in src, "тег у групі знову робить глобального супер-адміна"
assert "connect_group.on_group_text(message, text)" in src, "тег у групі — через спільне підключення"
assert "norm = normalize_tag(m.group(0))" not in src, "стара копія підключення тегом повернулась"
assert "connect_wizard.send_group_prompt" in src
hc = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
sm_src = open(os.path.join(ROOT, "clan_bot", "start_menu.py"), encoding="utf-8").read()
assert "connect_clan.parse_start_payload(payload)" in hc and 'callback_data="cc_start"' in sm_src
# Обробники майстра й меню мусять реєструватись ДО загального текстового обробника.
assert "from . import connect_wizard  # noqa: E402,F401" in hc and "from . import start_menu  # noqa: E402,F401" in hc
assert "Лише адміністратор чату." in hc and "Підключити клан може лише адміністратор цього чату." in hc

# --- підключення прямо в групі (connect_group.py, варіант Г 16.09.2026) -----------------------------
from clan_bot import clan_api, connect_group as cg  # noqa: E402

kb = cg.prompt_markup(MAIN, "uk")
rows = [[(b.callback_data, b.url) for b in r] for r in kb.keyboard]
assert rows[0] == [("gc_lang_uk", None), ("gc_lang_en", None)], rows
assert rows[1][0][1] == "https://t.me/prostir_bot?start=connect_cn1001", rows
assert rows[2][0][1] == "https://t.me/prostir_bot?startapp=g_guide_connect"

edits, deleted = [], []
fb.reply_to = lambda m, text, **kw: fb.send_message(m.chat.id, text, **kw)
fb.edit_message_text = lambda text, cid, mid, **kw: edits.append((cid, mid, text))
fb.edit_message_caption = lambda caption=None, chat_id=None, message_id=None, **kw: edits.append(
    (chat_id, message_id, caption))
fb.delete_message = lambda cid, mid: deleted.append((cid, mid))
alerts = []
fb.answer_callback_query = lambda cid, text=None, **kw: alerts.append(text)
for name in ("reply_to", "edit_message_text", "edit_message_caption", "delete_message", "answer_callback_query"):
    setattr(cg.bot, name, getattr(fb, name))
cg.save_db = lambda d: None
clan_api.clan_info_request = lambda tag: dict(INFO, RPC2JGUG={"name": "Тест-клан", "members": 12,
                                                               "clanWarTrophies": 700}).get(cc._norm(tag))
GROUP = -1009
fb.chats[GROUP] = Chat(GROUP, "Трололо")
fb.members[(GROUP, LEADER)] = Member("creator", U(LEADER, "leader"))
fb.members[(GROUP, MEMBER)] = Member("member", U(MEMBER))
fb.members[(GROUP, BOT_ID)] = Member("administrator", U(BOT_ID, "prostir_bot", is_bot=True), **admin_rights)


class GMsg:
    def __init__(self, uid, text, mid=500, reply_to_bot=False):
        self.from_user = U(uid, "leader" if uid == LEADER else None)
        self.text, self.message_id, self.content_type = text, mid, "text"
        self.chat = type("C", (), {"type": "supergroup", "id": GROUP, "title": "Трололо"})()
        self.reply_to_message = type("R", (), {"from_user": U(BOT_ID, is_bot=True)})() if reply_to_bot else None


class Call:
    def __init__(self, uid, data, mid):
        self.id, self.data, self.from_user = "c", data, U(uid, "leader" if uid == LEADER else None)
        self.message = GMsg(uid, "", mid)


# 1. Бота додали — привітання з вибором мови
n = len(fb.sent)
prompt = cg.send_prompt(GROUP, "uk")
assert "Якою мовою" in texts(n) and cg.state_get(db, GROUP)["step"] == "lang"

# 2. Мову обирає лише адмін чату
cg.handle_callback(Call(MEMBER, "gc_lang_en", prompt.message_id))
assert alerts[-1] and "admin" in alerts[-1].lower() or "адміністратор" in (alerts[-1] or ""), alerts
assert cg.state_get(db, GROUP)["step"] == "lang"
cg.handle_callback(Call(LEADER, "gc_lang_en", prompt.message_id))
st = cg.state_get(db, GROUP)
# Бот у цій групі адмін, тож і просимо просто надіслати тег, а не відповідати (26.09.2026).
assert st["step"] == "tag" and st["lang"] == "en" and "right here in the chat" in edits[-1][2], (st, edits[-1])

# 3. Тег: від рядового — нічого; звичайне слово — не наше; не знайдено; уже чужий; правильний
n = len(fb.sent)
assert cg.on_group_text(GMsg(MEMBER, "#RPC2JGUG"), "#RPC2JGUG") is True and len(fb.sent) == n
assert cg.on_group_text(GMsg(LEADER, "GRR ok"), "GRR ok") is False, "без # і не відповіддю — не тег"
assert cg.on_group_text(GMsg(LEADER, "#2PVYGP8R", 501), "#2PVYGP8R") and "No clan" in texts(n)
assert cg.on_group_text(GMsg(LEADER, "#LQCVJ899", 502), "#LQCVJ899") and "already connected" in texts(n)
assert str(GROUP) not in db["bot_instances"]
n = len(fb.sent)
assert cg.on_group_text(GMsg(LEADER, "RPC2JGUG", 503, reply_to_bot=True), "RPC2JGUG"), "голий тег відповіддю"
st = cg.state_get(db, GROUP)
assert st["step"] == "confirm" and st["tag"] == "RPC2JGUG" and "Тест-клан" in texts(n), st
card = st["card_id"]
assert "gc_lang_uk" in str(fb.sent[-1][2].to_dict()) and "Language in the clan chat" in texts(n)

# 4. Мову можна змінити просто на картці
cg.handle_callback(Call(LEADER, "gc_lang_uk", card))
assert cg.state_get(db, GROUP)["lang"] == "uk" and "Мова в чаті клану: <b>Українська</b>" in edits[-1][2]

# 5. «Так, підключити» — підключено з обраною мовою, кроки прибрано, «Що далі»
n = len(fb.sent)
cg.handle_callback(Call(LEADER, "gc_ok", card))
conf = db["clans"]["RPC2JGUG"]
assert db["bot_instances"][str(GROUP)] == "RPC2JGUG" and conf["language"] == "uk" and conf["min_cw"]
assert db["chat_admins"][str(GROUP)]["owner"] == [LEADER]
assert cg.state_get(db, GROUP) is None
assert {(GROUP, m) for m in (prompt.message_id, 501, 503, card)} <= set(deleted), deleted
assert any(c == GROUP and "підключено до цього чату" in t for c, t, _m in fb.sent[n:]), "оголошення"
assert any(c == GROUP and "Що далі" in t for c, t, _m in fb.sent[n:]), "що далі"
assert any(c == OWNER_ID and "у групі" in t for c, t, _m in fb.sent[n:]), "власнику"
# 6. Приватний майстер: мова чату на картці, перемикач і прив'язка з нею
cap, kb = wz.clan_card(INFO["GQ9VJUCU"], "GQ9VJUCU", "uk", "uk", wz.CB)
assert "Мова в чаті клану: <b>Українська</b>" in cap and "cc_clang_en" in str(kb.to_dict())
cap, kb = wz.clan_card(INFO["GQ9VJUCU"], "GQ9VJUCU", "uk", "en", cg.CB)
assert "English" in cap and "gc_lang_uk" in str(kb.to_dict())
wz_src = open(os.path.join(ROOT, "clan_bot", "connect_wizard.py"), encoding="utf-8").read()
assert 'flow.get("chat_lang") or lang, uid' in wz_src, "майстер підключає з мовою чату"

# --- чат соруків і приймальня ПІСЛЯ підключення (connect_chats.py) ------------------------------------
from clan_bot import connect_chats as cch  # noqa: E402

# Правило: не основний, не чужий; старий чат ролі відв'язується; роль owner — лише в чаті соруків
t = {"clans": {"AAA": {"main_chat_id": -1, "log_chat_id": -1, "reception_chat_id": -1},
               "BBB": {"main_chat_id": -9}},
     "bot_instances": {"-1": "AAA", "-9": "BBB"}, "chat_admins": {}}
assert cc.assign_chat(t, "AAA", "staff", -1, 5) == (False, "main")
assert cc.assign_chat(t, "AAA", "staff", -9, 5) == (False, "other_clan")
assert cc.assign_chat(t, "ZZZ", "staff", -2, 5) == (False, "no_clan")
assert cc.assign_chat(t, "AAA", "boss", -2, 5) == (False, "bad_role")
assert cc.assign_chat(t, "AAA", "staff", -2, 5)[0] and t["clans"]["AAA"]["log_chat_id"] == -2
assert t["bot_instances"]["-2"] == "AAA" and t["chat_admins"]["-2"]["owner"] == [5]
assert cc.assign_chat(t, "AAA", "staff", -3, 5)[0] and "-2" not in t["bot_instances"], "старий чат відв'язано"
assert cc.assign_chat(t, "AAA", "reception", -4, 5)[0] and "-4" not in t["chat_admins"], "приймальня — без ролей"
assert cc.assign_chat(t, "AAA", "reception", -5, 5)[0] and t["bot_instances"]["-1"] == "AAA", "основний не чіпаємо"

assert cch.parse_start_payload(cch.start_payload("staff", GROUP)) == ("staff", GROUP)
assert cch.parse_start_payload("chatset_boss_cn1") is None and cch.parse_start_payload("connect") is None

# Основний чат — теж кнопкою з Налаштувань; соруків і приймальню можна прибрати (23.11.2026, Dnepr city)
assert cch.parse_start_payload(cch.start_payload("main", GROUP)) == ("main", GROUP)
m = {"clans": {"AAA": {"main_chat_id": -1, "log_chat_id": -2, "reception_chat_id": -3}, "BBB": {"main_chat_id": -9}},
     "bot_instances": {"-1": "AAA", "-2": "AAA", "-3": "AAA", "-9": "BBB"}, "chat_admins": {}}
assert cc.assign_main(m, "AAA", -1)[:2] == (False, "same")
assert cc.assign_main(m, "AAA", -9)[:2] == (False, "other_clan")
assert cc.assign_main(m, "ZZZ", -7)[:2] == (False, "no_clan")
ok, conf, old = cc.assign_main(m, "AAA", -3)
assert ok and old == -1 and conf["main_chat_id"] == -3 and conf["reception_chat_id"] is None, "приймальня → основний"
assert m["bot_instances"]["-1"] == "AAA", "старий основний лишається в клані (ролі, застосунок)"
ok, conf, old = cc.assign_main(m, "AAA", -8)
assert ok and old == -3 and m["bot_instances"]["-8"] == "AAA"
assert cc.clear_chat(m, "AAA", "staff") == (True, -2) and m["clans"]["AAA"]["log_chat_id"] is None
assert cc.clear_chat(m, "AAA", "staff") == (False, "empty")
assert cc.clear_chat(m, "AAA", "main") == (False, "bad_role"), "основний не прибирається"
assert m["bot_instances"]["-2"] == "AAA", "прибраний чат соруків не губить ролей"
cch.save_db = lambda d: None

# Кнопка з застосунку: чужий — відмова; сорук — вибір групи; не той чат — ще раз; добрий — призначено
STF = -1011
fb.chats[STF] = Chat(STF, "Соруки Трололо")
fb.members[(STF, LEADER)] = Member("administrator", U(LEADER, "leader"), **admin_rights)
fb.members[(STF, BOT_ID)] = Member("administrator", U(BOT_ID, "prostir_bot", is_bot=True), **admin_rights)
n = len(fb.sent)
cch.start_pick(U(MEMBER), "staff", GROUP)
assert "лише сорук" in texts(n) and cch.pick_get(MEMBER) is None
cch.start_pick(leader, "staff", GROUP)
assert cch.pick_get(LEADER)["tag"] == "RPC2JGUG"
_b = fb.sent[-2][2].keyboard[0][0]
rc = (_b if isinstance(_b, dict) else _b.to_dict())["request_chat"]
assert rc["request_id"] == cch.REQ["staff"]
n = len(fb.sent)
cch.on_pick(leader, GROUP, cch.REQ["staff"])
assert "основний чат" in texts(n) and cch.pick_get(LEADER), "основний чат соруків не стає"
# Чат дістав роль — майстер «підключимо клан тут» у ньому мусить згаснути (26.09.2026).
from clan_bot import connect_group as _cg  # noqa: E402

_cg.state_set(db, STF, step="tag", lang="uk")
assert _cg.state_get(db, STF)
cch.on_pick(leader, STF, cch.REQ["staff"])
rconf = db["clans"]["RPC2JGUG"]
from clan_bot import reception as rcp  # noqa: E402

assert rconf.get("reception_chat_id") is None, "приймальні за замовчуванням немає"
assert rconf["log_chat_id"] == STF and db["bot_instances"][str(STF)] == "RPC2JGUG" and cch.pick_get(LEADER) is None
# Оголошення в чаті соруків перелічує, що саме тут з'являтиметься (користувач 26.09.2026):
# одного рядка «сюди йтимуть звіти» було мало, і чат місяцями стояв порожній.
staff_msg = next(tx for c, tx, _m in fb.sent[n:] if c == STF and "Чат соруків" in tx)
for must in ("хто прийшов", "журнал прив'язок", "не зміг написати", "лінк", "Ось так це виглядатиме"):
    assert must in staff_msg, must
assert _cg.state_get(db, STF) is None, "майстер підключення в чаті ролі мусить згаснути"

# Команда в самому чаті: рядовий — відмова; сорук-адмін — приймальня призначена
REC = -1012
fb.chats[REC] = Chat(REC, "Приймальня Трололо")
fb.members[(REC, LEADER)] = Member("administrator", U(LEADER, "leader"), **admin_rights)
fb.members[(REC, BOT_ID)] = Member("administrator", U(BOT_ID, "prostir_bot", is_bot=True), **admin_rights)
import clan_bot.clan_api as capi  # noqa: E402

capi.send_temp_message = lambda cid, text, *a, **k: fb.send_message(cid, text)


class CMsg:
    def __init__(self, uid, text, cid):
        self.from_user, self.text = U(uid, "leader" if uid == LEADER else None), text
        self.chat = type("C", (), {"type": "supergroup", "id": cid, "title": "x"})()


n = len(fb.sent)
cch.reception_chat_cmd(CMsg(MEMBER, "/reception_chat #RPC2JGUG", REC))
assert "лише сорук" in texts(n) and rconf["reception_chat_id"] != REC
cch.reception_chat_cmd(CMsg(LEADER, "/reception_chat", REC))
assert "Формат" in texts(n)
cch.reception_chat_cmd(CMsg(LEADER, "/reception_chat #RPC2JGUG", REC))
assert rconf["reception_chat_id"] == REC and any(c == REC and "Приймальню клану" in tx for c, tx, _m in fb.sent[n:])
_ann = [tx for c, tx, _m in fb.sent[n:] if c == REC and "Приймальню клану" in tx][0]
assert "/set_reception_text" in _ann and "<blockquote>" in _ann and "PROSTIR" not in _ann, "зразок — своє привітання клану"
assert rcp.reception_chat(rconf) == REC
hm = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
assert "'/staff_chat': staff_chat_cmd" in hm and "'/reception_chat': reception_chat_cmd" in hm

# Бота вилучили: власнику завжди; лідеру — якщо вилучав не він
rconf["connected_by"] = 555
n = len(fb.sent)
cch.handle_my_chat_member(type("Upd", (), {
    "chat": fb.chats[GROUP], "from_user": U(MEMBER, "rogue"),
    "old_chat_member": Member("administrator"), "new_chat_member": Member("left")})())
to = [c for c, _t, _m in fb.sent[n:]]
assert OWNER_ID in to and 555 in to and "@rogue" in texts(n) and "основний чат" in texts(n), texts(n)
n = len(fb.sent)
cch.handle_my_chat_member(type("Upd", (), {
    "chat": fb.chats[GROUP], "from_user": U(555, "boss"),
    "old_chat_member": Member("member"), "new_chat_member": Member("kicked")})())
assert [c for c, _t, _m in fb.sent[n:]] == [OWNER_ID], "сам себе лідер не сповіщає"
n = len(fb.sent)
cch.handle_my_chat_member(type("Upd", (), {
    "chat": fb.chats[GROUP], "from_user": U(LEADER),
    "old_chat_member": Member("left"), "new_chat_member": Member("administrator")})())
assert len(fb.sent) == n, "додавання бота — не вилучення"
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "'?start=chatset_' + b.dataset.chatset" in page, "кнопка «Змінити» в Налаштуваннях"

from clan_bot.guide_content import guide_for  # noqa: E402

sec = next(s for s in guide_for("uk") if s["id"] == "connect")
body = json.dumps(sec, ensure_ascii=False)
assert "Кожен пише в чаті /link" not in body and "/setup" not in body and "Підключити клан" in body
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "let guideWant = String(params.get('sec')" in page and "guideCache.findIndex(s => s.id === sid)" in page
assert "if (!chatId && wantTab === 'guide')" in page

# --- 26.09.2026: два шляхи підключення не знали один про одного -----------------------------
# Клан підключили в ГРУПІ, а приватний майстер тієї ж людини лишився висіти на «надішли тег»:
# зробити він уже нічого не міг, зате через добу власнику пішло б «почали й зупинились».
cc.flow_set(db, 111, step="tag", chat=MAIN)
cc.flow_set(db, 222, step="staff", chat=MAIN)     # цей майстер саме доходить до кінця — не чіпати
cc.flow_set(db, 333, step="tag", chat=OTHER)      # інший чат — не наша справа
dropped = cc.drop_pending_flows(db, MAIN)
assert [u for u, _s in dropped] == [111], dropped
assert cc.flow_get(db, 222) and cc.flow_get(db, 333) and not cc.flow_get(db, 111)
assert "_drop_stale_flows(chat_id, conf)" in open(
    os.path.join(ROOT, "clan_bot", "connect_wizard.py"), encoding="utf-8").read(), "гасити з обох шляхів"

# --- крок 2 в групі: формулювання залежить від прав бота ------------------------------------
from clan_bot import connect_group as cg  # noqa: E402

for name in ("get_chat_member", "get_me"):
    setattr(cg.bot, name, getattr(fb, name))
as_admin, as_plain = cg.ask_tag_text("uk", True), cg.ask_tag_text("uk", False)
assert "просто сюди" in as_admin and "Відповідай" not in as_admin, as_admin
assert "Відповідай на це повідомлення" in as_plain and "не адміністратор" in as_plain, as_plain
fb.members[(OTHER, BOT_ID)] = Member("member", U(BOT_ID, "prostir_bot", is_bot=True))
assert cg.bot_is_admin(MAIN) and not cg.bot_is_admin(OTHER), "статус бота читаємо з Telegram"

print("підключення клану: лише адмін групи, без глобальних ролей, права бота, майстер від чату до підсумку — "
      "усі перевірки пройдено")
