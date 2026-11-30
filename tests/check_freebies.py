"""🎁 Халява Clash Royale (clan_bot/freebies.py + freebies_bot.py, 07.10.2026).

Стережемо: лише офіційні адреси, без `boost=`; статті SportsDunia — лише про халяву (є «free» і офіційне
посилання), статті про івенти — ні; ваучери й коди GamesRadar з назвами; перший прохід — засів без розсилки;
повтори не повертаються; розсилка — в основні чати з перемикачем (не на паузі, чат один раз) і в приват лише
підписаним; «✅ Розіслати» вдруге не розсилає; чужий не підтвердить; підключено в розклад, /start, /freebies.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import freebies as fb  # noqa: E402

# --- адреси ---
assert fb.clean_store_url("store.supercell.com/en/clashroyale?boost=Tryaz") == "https://store.supercell.com/clashroyale"
assert fb.clean_store_url("https://store.supercell.com/clashroyale?boost=chosen&storeCode=HEROVALKYRIE") == \
    "https://store.supercell.com/clashroyale?storeCode=HEROVALKYRIE"
assert fb.sd_reward_title("Clash Royale Ice Tower Skin and Steps to Get It for Free") == "Ice Tower Skin"
assert fb.sd_reward_title("Clash Royale Free Gold Is Out Now and Steps To Get It for Free") == "Free Gold"

# --- SportsDunia ---
V = "691d20f2-fb4c-4193-b820-d96f517ae781"


def sd_page(title, desc, body):
    return f'<html><head><title>{title}</title><meta name="description" content="{desc}"></head><body>{body}</body></html>'


a = fb.sd_parse_article("x", sd_page("Clash Royale Hero Banner and Steps to Get It for Free", "free banner",
                                     f'<a href="https://link.clashroyale.com/en/?action=voucher&amp;code={V}">QR</a>'))
assert a["kind"] == "voucher" and a["key"] == f"voucher:{V}" and a["url"].endswith(V) and a["title"] == "Hero Banner"
b = fb.sd_parse_article("free-gold", sd_page("Clash Royale Free Gold Is Out Now", "get the free 50k gold",
                                             '<a href="https://store.supercell.com/en/clashroyale?boost=x">store</a>'))
assert b["kind"] == "store" and b["url"] == fb.STORE and b["key"] == "article:free-gold"
assert fb.sd_parse_article("ev", sd_page("Clash Royale Watts of Rewards Event Guide", "free album snippets", "")) is None, \
    "немає офіційного посилання — не халява"
assert fb.sd_parse_article("t", sd_page("Clash Royale Princess Emote", "win tournaments",
                                        '<a href="https://store.supercell.com/clashroyale">s</a>')) is None, "без free"
assert fb.sd_parse_article("evil", sd_page("Free gems", "free", '<a href="https://clashroyale-free.example/">x</a>')) is None
sitemap = ("<url><loc>https://www.sportsdunia.com/gaming/clash-royale-free-gold</loc></url>"
           "<url><loc>https://www.sportsdunia.com/gaming/brawl-stars-x</loc></url>")
assert fb.sd_news_slugs(sitemap) == ["clash-royale-free-gold"]

# --- GamesRadar ---
GR = (f'<a href="https://link.clashroyale.com/en/?action=voucher&amp;code={V}"><img src="x"></a>'
      '<figcaption>(Image credit: Supercell)</figcaption><p>Scan/tap the QR code above for 250 K.H.A.O.S Tokens</p>'
      '<a href="https://link.clashroyale.com/en/?action=voucher&amp;code=0993f400-a602-41c7-a9b6-5c701777f7d7">q</a>'
      '<p>Scan/tap the QR code above for 50,000 Gold, 200 Common Wild Cards, and a Magic Lucky Chest new!</p>'
      '<h2>Clash Royale Store codes</h2><ul><li><strong>PRINCESSEVO!</strong> – Frozen &amp; Fearless banner</li>'
      '<li>HEROVALKYRIE – Hero Valkyrie emote</li></ul>')
gr = {i["key"]: i for i in fb.gr_parse(GR)}
assert gr[f"voucher:{V}"]["title"] == "250 K.H.A.O.S Tokens", gr
assert gr["voucher:0993f400-a602-41c7-a9b6-5c701777f7d7"]["title"].startswith("50,000 Gold, 200 Common")
assert gr["code:PRINCESSEVO!"]["url"] == "https://store.supercell.com/clashroyale?storeCode=PRINCESSEVO%21"
assert gr["code:HEROVALKYRIE"]["title"] == "Hero Valkyrie emote"

# --- прохід: засів, нове, повтори ---
pages = {fb.SD_NEWS: sitemap, fb.SD_ARTICLE + "clash-royale-free-gold": sd_page(
    "Clash Royale Free Gold Is Out Now", "free gold", '<a href="https://store.supercell.com/clashroyale">s</a>'),
    fb.GR_PAGE: GR}
fetch = lambda u: pages[u]  # noqa: E731
db = {}
new, seeding = fb.scan(db, fetch, now=1000)
assert seeding and new == [] and len(fb.state(db)["seen"]) >= 5, "засів: нічого не розсилаємо"
pages[fb.GR_PAGE] = GR + '<li>NEWCODE2026! – Shiny emote</li>'
new, seeding = fb.scan(db, fetch, now=2000)
assert not seeding and [i["key"] for i in new] == ["code:NEWCODE2026!"] and new[0]["status"] == "pending", new
assert fb.scan(db, fetch, now=3000)[0] == [], "повтор не повертається"
pages[fb.SD_NEWS] = sitemap.replace("free-gold", "free-gold-2")
pages[fb.SD_ARTICLE + "clash-royale-free-gold-2"] = sd_page(
    "Clash Royale Hero Banner for Free", "free", f'<a href="https://link.clashroyale.com/en/?action=voucher&code={V}">q</a>')
assert fb.scan(db, fetch, now=4000)[0] == [], "той самий ваучер з іншого джерела — повтор"
assert "sd:clash-royale-free-gold-2" in fb.state(db)["seen"], "статтю качаємо лише раз"
txt = fb.message(new[0])
assert "<code>NEWCODE2026!</code>" in txt and "Тапни код — скопіюється" in txt and '<a href="https://store.supercell.com/clashroyale?storeCode=' in txt, txt
assert "бонус від розробників" in fb.message(b) and f'<a href="{fb.STORE}">Supercell Store</a>' in fb.message(b)
assert "відкривається гра" in fb.message(a) and fb.message(a).startswith("❗️Б Е З К О Ш Т О В Н О❗️\n\n🎁 <a href="), fb.message(a)
# назви англійською → українською для типових нагород
assert fb.ua_title("50,000 Gold") == "50 000 золота" and fb.ua_title("Pop Corn Banner") == "Банер «Pop Corn»"
assert fb.ua_title("Monthly 2-Star Lucky Chest") == "Місячна 2-зіркова скриня удачі"
assert fb.ua_title("Ronin Bath Banner Set") == "Набір банерів «Ronin Bath»" and fb.ua_title("Rage Emote") == "Емодзі «Rage»"
assert fb.ua_title("Animaerian Hero Valkyrie") == "Animaerian Hero Valkyrie", "незнайоме — як є"
assert "❗️Б Е З К О Ш Т О В Н О❗️\n\n🎁 <b>Скриня удачі</b>" in fb.message(dict(b, title="Lucky Chest")) and "бонусній доріжці" in fb.message(dict(b, title="Lucky Chest"))
assert "Clash" not in fb.message(dict(b, kind="other")) and "— забрати <a href=" in fb.message(dict(b, kind="other"))
# усі шаблони — з одним заголовком; англійською — весь текст англійською
for _k in ("code", "voucher", "store", "other"):
    _x = dict(b, kind=_k, code="X1", title="Rage Emote")
    assert fb.message(_x).startswith("❗️Б Е З К О Ш Т О В Н О❗️\n\n"), (_k, fb.message(_x))
    _en = fb.message(_x, "en")
    assert _en.startswith("❗️F R E E❗️\n\n") and not re.search("[а-яіїєґА-ЯІЇЄҐ]", _en), (_k, _en)
assert "Rage Emote" in fb.message(dict(b, title="Rage Emote"), "en"), "англійською назва без перекладу"
assert "the game opens" in fb.message(a, "en") and not any(c in fb.message(b) + fb.message(a) for c in "ыэъё")

# --- tryazgaming (gifts.json, 07.10.2026) ---
import json  # noqa: E402

NOW = 1_791_500_000                                  # 2026-10-08 22:53 UTC
TZJ = json.dumps({"_comment": "x", "rewards": [
    {"id": "old", "name": "Old", "url": fb.STORE, "expired": True},
    {"id": "gone", "name": "Gone", "url": fb.STORE, "expires": "2026-10-01T00:00:00Z"},
    {"id": "later", "name": "Later", "url": fb.STORE, "starts": "2026-12-01T00:00:00Z"},
    {"id": "evil", "name": "Evil", "url": "https://clash-free.example/?boost=tryaz"},
    {"id": "50000-gold-oct-26", "name": "50,000 Gold", "image": "assets/gifts/categories/gold.png",
     "url": "https://store.supercell.com/clashroyale?boost=tryaz", "source": "store",
     "starts": "2026-10-02T12:38:00Z", "expires": "2026-10-09T09:00:00Z"},
    {"id": "valk", "name": "Valkyrie", "url": "https://store.supercell.com/en/clashroyale?boost=tryaz&storeCode=HEROVALKYRIE",
     "starts": "2026-08-06T16:23:11Z", "image": "../../etc/passwd"},
    {"id": "ghost", "name": "Royal Ghost", "url": f"https://link.clashroyale.com/en/?action=voucher&code={V}"},
    {"id": "pop", "name": "Pop Corn Banner", "url": "https://supr.cl/47a5v7g?r=qr", "starts": "2026-09-28T15:00:00Z"},
    {"id": "day", "name": "Day", "url": fb.STORE, "expires": "2026-10-09"},
]})
tz = fb.tz_parse(TZJ, NOW)
assert [x["key"] for x in tz] == ["tz:50000-gold-oct-26", "tz:pop", "code:HEROVALKYRIE", f"voucher:{V}", "tz:day"], \
    [x["key"] for x in tz]
g = tz[0]
assert g["kind"] == "store" and g["url"] == fb.STORE and g["source"] == "tryazgaming"
assert g["image"] == "https://tryazgaming.com/assets/gifts/categories/gold.png" and g["expires"] == 1791536400
assert tz[2]["url"] == "https://store.supercell.com/clashroyale?storeCode=HEROVALKYRIE" and tz[2]["image"] is None, \
    "boost прибрано; дивна адреса картинки — без картинки"
assert tz[4]["expires"] == fb._utc_ts("2026-10-09") + 86399, "дата без часу — до кінця дня"
assert "boost" not in json.dumps(tz) and "example" not in json.dumps(tz)
assert fb.until_text(g["expires"]) == "9 жовт., 12:00 (Київ)", fb.until_text(g["expires"])
assert fb.until_text(g["expires"], uk=False) == "Oct 9, 09:00 UTC"
assert "💰 <b>50 000 золота</b>" in fb.message(g) and "Діє до 9 жовт., 12:00, але золоте правило" in fb.message(g), fb.message(g)

# картинка: качаємо раз, далі з кешу; не PNG — None
import tempfile  # noqa: E402

fb.IMG_DIR = tempfile.mkdtemp()
calls = []
png = b"\x89PNG\r\n\x1a\nDATA"
assert fb.image_bytes(g, lambda u: calls.append(u) or png) == png
assert fb.image_bytes(g, lambda u: calls.append(u) or png) == png and len(calls) == 1, "удруге — з кешу"
assert fb.image_bytes(dict(g, image="https://tryazgaming.com/x.png"), lambda u: b"<html>") is None
assert fb.image_bytes(dict(g, image=None)) is None

# джерело, додане пізніше: перший його прохід — лише запам'ятати
db2 = {fb.KEY: {"seeded": 1, "seen": {}, "items": {}}}
pages2 = {fb.SD_NEWS: "", fb.GR_PAGE: "", fb.TZ_GIFTS: TZJ}
new2, _ = fb.scan(db2, lambda u: pages2[u], now=NOW)
assert new2 == [] and "tryazgaming" in fb.state(db2)["src_seeded"], "нове джерело — засів без розсилки"
pages2[fb.TZ_GIFTS] = TZJ.replace('"id": "day"', '"id": "day2"')
new2, _ = fb.scan(db2, lambda u: pages2[u], now=NOW + 60)
assert [x["key"] for x in new2] == ["tz:day2"], new2

# --- розсилка й кнопки (Telegram підмінено) ---
from clan_bot import freebies_bot as fbb  # noqa: E402

sent, answers = [], []
fbb.bot.send_message = lambda chat, text, **k: sent.append((chat, text))
fbb.bot.answer_callback_query = lambda *a, **k: answers.append(a)
fbb.bot.edit_message_reply_markup = lambda *a, **k: None
fbb.save_db = lambda d: None
fbb._bot_username = lambda: "bot"
fbb.db.clear()
fbb.db.update({"clans": {"A": {"main_chat_id": -1}, "B": {"main_chat_id": -2, "paused": True},
                         "C": {"main_chat_id": -3, "freebies_post": False, "settings": {"freebies_post": False}},
                         "D": {"main_chat_id": -1}},
               "dm_unreachable": {"7": {"reason": "blocked"}},
               fb.KEY: {"dm": {"5": True, "7": True}, "seen": {}, "items": {}, "seeded": 1}})
assert fbb.chat_targets(fbb.db) == [(-1, "uk")], "пауза, вимкнено, повтор чату — ні"
assert fbb.dm_targets(fbb.db) == [5], "заблокував бота — ні"
it = dict(new[0], status="pending")
fbb.db[fb.KEY]["items"][it["id"]] = it


class Call:
    def __init__(self, uid, data):
        self.id, self.data = "c", data
        self.from_user = type("U", (), {"id": uid})()
        self.message = type("M", (), {"chat": type("C", (), {"id": uid})(), "message_id": 1})()


import threading  # noqa: E402

_orig = threading.Thread
threading.Thread = lambda target=None, args=(), **k: type("T", (), {"start": lambda s: target(*args)})()
fbb.on_callback(Call(999, f"fb_ok_{it['id']}"))
assert not [s for s in sent if s[0] in (-1, 5)], "чужий не розсилає"
fbb.on_callback(Call(int(fbb.OWNER_ID), f"fb_ok_{it['id']}"))
assert [s[0] for s in sent if s[0] in (-1, 5)] == [-1, 5] and it["status"] == "sent", sent
n = len(sent)
fbb.on_callback(Call(int(fbb.OWNER_ID), f"fb_ok_{it['id']}"))
assert len(sent) == n, "удруге не розсилає"
threading.Thread = _orig
fbb.on_callback(Call(5, "fb_dm_off"))
assert "5" not in fbb.db[fb.KEY]["dm"]

# «📋 Що є на сайтах»: старе (засіяне) вибирають вручну → картка на підтвердження, не розсилка
_old = fb._item("voucher:0993f400-a602-41c7-a9b6-5c701777f7d7", "voucher", "50,000 Gold", fb.VOUCHER + "x", "GamesRadar")
fbb.fb.collect = lambda fetch, seen, log=None: ([_old, it, _old], [])
sent.clear()
fbb.send_offer(1)
assert list(fbb.db[fb.KEY]["offer"]) == [_old["id"], it["id"]], "без повторів"
assert "1. 50,000 Gold" in sent[-1][1] and "2. " in sent[-1][1] and "✅ уже розіслано" in sent[-1][1], sent[-1]
fbb.pick(Call(int(fbb.OWNER_ID), ""), _old["id"])
assert fbb.db[fb.KEY]["items"][_old["id"]]["status"] == "pending" and "GamesRadar → 1 чатів" in sent[-1][1], sent[-1]
assert not [s for s in sent if s[0] in (-1, 5)], "вибір — лише картка власнику"
n = len(sent)
fbb.pick(Call(int(fbb.OWNER_ID), ""), it["id"])
assert len(sent) == n, "розіслане вдруге не пропонуємо"
fbb.on_callback(Call(999, f"fb_pick_{_old['id']}"))
assert len(sent) == n, "чужий не вибирає"

# своє фото: відповідь власника фотографією на картку → картка з цим фото, і в розсилці воно ж
photos = []
fbb.bot.send_photo = lambda chat, src, **k: photos.append((chat, src)) or type("R", (), {"message_id": 77, "photo": None})()
fbb.bot.reply_to = lambda m, text, **k: sent.append(("reply", text))
fbb.bot.send_message = lambda chat, text, **k: sent.append((chat, text)) or type("R", (), {"message_id": 55})()
fbb.ask_owner(fbb.db[fb.KEY]["items"][_old["id"]])
assert fbb.db[fb.KEY]["items"][_old["id"]]["card_msg"] == 55


def _pm(uid, reply_id):
    return type("Msg", (), {"chat": type("C", (), {"type": "private"})(), "from_user": type("U", (), {"id": uid})(),
                            "reply_to_message": type("R", (), {"message_id": reply_id})(),
                            "photo": [type("P", (), {"file_id": "small"})(), type("P", (), {"file_id": "BIG"})()]})()


assert not fbb._owner_photo_reply(_pm(999, 55)), "чуже фото — не наше"
fbb.on_owner_photo(_pm(int(fbb.OWNER_ID), 12345))
assert sent[-1][0] == "reply" and "не до картки" in sent[-1][1]
fbb.on_owner_photo(_pm(int(fbb.OWNER_ID), 55))
assert fbb.db[fb.KEY]["items"][_old["id"]]["photo_id"] == "BIG" and photos[-1] == (int(fbb.OWNER_ID), "BIG")
assert fbb.db[fb.KEY]["items"][_old["id"]]["card_msg"] == 77, "нова картка — нова відповідь"
photos.clear()
threading.Thread = lambda target=None, args=(), **k: type("T", (), {"start": lambda s: target(*args)})()
fbb.on_callback(Call(int(fbb.OWNER_ID), f"fb_ok_{_old['id']}"))
threading.Thread = _orig
assert [p for p in photos if p[0] == -1] == [(-1, "BIG")], photos

# «🔁 Перевірити зараз»: нового немає → картка з найсвіжішою; вже розіслана — лише повідомлення
fbb.run_cycle = lambda: 0
_fresh = fb._item("tz:fresh", "store", "Fresh Gold", fb.STORE, "tryazgaming")
fbb.fb.collect = lambda fetch, seen, log=None: ([_fresh, _old], [])
n = len(sent)
fbb.scan_now(1)
assert fbb.db[fb.KEY]["items"][_fresh["id"]]["status"] == "pending" and "tryazgaming →" in sent[-1][1], sent[n:]
fbb.db[fb.KEY]["items"][_fresh["id"]]["status"] = "sent"
fbb.scan_now(1)
assert "уже розіслано" in sent[-1][1], sent[-1]

src = lambda f: open(os.path.join(ROOT, *f.split("/")), encoding="utf-8").read()  # noqa: E731
assert "schedule.every(10).minutes.do(_freebies_cycle)" in src("clan_bot/scheduler.py")
assert "freebies_bot.start_subscribe(message.from_user)" in src("clan_bot/handlers_commands.py")
assert 'cmd == "/freebies" and is_bot_owner(message.from_user.id)' in src("clan_bot/handlers_messages.py")
assert '"freebies_post": True' in src("clan_bot/clan_api.py")
# модуль «🎁 Безкоштовні нагороди» (07.10.2026): вимкнений — у чат не постимо, перемикача в налаштуваннях немає
_page = src("miniapp/static/index.html")
assert "['freebies_post', 'f_freebies', 'f_freebies_d']" not in _page, "перемикач — не серед автонагадувань"
assert "if (d.freebies_on) {" in _page and "field: 'freebies_post'" in _page
assert '"freebies_on": is_module_enabled(conf, "freebies")' in src("miniapp/app.py")
from clan_bot.modules_registry import OPTIONAL_MODULE_IDS  # noqa: E402

assert "freebies" in OPTIONAL_MODULE_IDS
fbb.db["clans"]["A"]["modules_enabled"] = {"freebies": False}
fbb.db["clans"]["D"]["modules_enabled"] = {"freebies": False}
assert fbb.chat_targets(fbb.db) == [], "модуль вимкнено — у чат клану не постимо"
fbb.db["clans"]["A"]["modules_enabled"] = {}
fbb.db["clans"]["D"]["modules_enabled"] = {}
assert fbb.chat_targets(fbb.db) == [(-1, "uk")]
print("халява: ok")
