"""
💎 Рубрики каналу з колодами (clan_bot/channel_rubrics.py, 13.10.2026): відбір «недооціненого сету»,
розклад п'ятниці 18:00, чернетка власнику → ✅ → канал, без повторів. Telegram підмінено записувачем.
"""
import os
import sys
import time
from datetime import datetime, timezone
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import channel_rubrics as cr  # noqa: E402
from clan_bot import news_channel as nc  # noqa: E402

nc.FULL_AUTO_DEFAULT = False      # тут перевіряємо шлях чернетки; повний автомат — у check_news_channel



class FakeBot:
    def __init__(self):
        self.sent, self.n = [], 100

    def _msg(self, chat, photo=None):
        self.n += 1
        ph = [SimpleNamespace(file_id=f"F{self.n}")] if photo is not None else None
        return SimpleNamespace(message_id=self.n, chat=SimpleNamespace(id=chat), photo=ph)

    def send_message(self, chat, text, **kw):
        self.sent.append(("msg", chat, text, kw.get("reply_markup")))
        return self._msg(chat)

    def send_photo(self, chat, photo, caption=None, **kw):
        self.sent.append(("photo", chat, caption, kw.get("reply_markup")))
        return self._msg(chat, photo)

    def edit_message_text(self, text, chat, mid, **kw):
        self.sent.append(("edit", chat, text, None))

    def answer_callback_query(self, *a, **k):
        pass


def deck(n):
    return {"ids": [1000 * n + i for i in range(8)], "evo": []}


def arch(n, wins, decided, share):
    return dict(deck(n), wins=wins, decided=decided, share=share, uses=int(share * 100))


# 20 архетипів: 0–3 популярні й середні, 4–7 сильні й рідкісні, 8–11 сильні, але популярні,
# 12 — слабка рідкісна, решта — середні рідкісні.
A = ([arch(n, 50, 100, 5.0) for n in range(4)] + [arch(n, 57, 100, 0.3) for n in range(4, 8)]
     + [arch(n, 62, 100, 3.0) for n in range(8, 12)] + [arch(12, 30, 100, 0.1)]
     + [arch(n, 50, 100, 0.2) for n in range(13, 20)])


def wset(name, nums, wins=10, decided=12):
    return {"name": name, "tag": name, "decks": [deck(n) for n in nums], "wins": wins, "decided": decided}


SETS = [wset("Top1", [8, 9, 10, 11], 40, 40), wset("Top2", [8, 9, 10, 11], 39, 40), wset("Top3", [8, 9, 10, 11], 38, 40),
        wset("Gem", [4, 5, 6, 7], 6, 12), wset("Popular", [0, 1, 2, 3], 6, 12),
        wset("WeakLink", [4, 5, 6, 12], 6, 12), wset("Plain", [13, 14, 15, 16], 6, 12)]
WORLD = {"generated": int(time.time()), "arch": A, "war_sets": SETS, "catalog": {}}

g = cr.gem_pick(WORLD)
assert g and g["set"]["name"] == "Gem", g and g["set"]["name"]
assert g["pop"] < 1 and g["pop_meta"] >= 3 and g["wr"] > g["avg"], "сильний і рідкісний"
assert cr.gem_pick(WORLD, recent=[g["key"]]) is None or cr.gem_pick(WORLD, recent=[g["key"]])["set"]["name"] != "Gem", \
    "той самий сет не повторюється"
assert cr.gem_pick(dict(WORLD, generated=int(time.time()) - 4 * 86400)) is None, "старий знімок — поста немає"

cap = cr.gem_caption(g, {})
assert "Недооцінений сет тижня" in cap and cap.count("link.clashroyale.com/deck") == 4
assert nc.visible_len(nc.with_tags(cap, cr.GEM["tag"])) < 1024
for bad in ("безкоштовн", "ы", "э", "ъ", "ё"):
    assert bad not in cap, bad

# розклад: п'ятниця 18:00–18:29 за Києвом (UTC+3 у жовтні), раз на день
from clan_bot.logging_config import _get_timezone  # noqa: E402

kyiv = _get_timezone(cr.TZ)
at = datetime(2026, 10, 16, 15, 5, tzinfo=timezone.utc).astimezone(kyiv)
assert cr.is_due(cr.GEM, at, None) and not cr.is_due(cr.GEM, at, at.date().isoformat())
assert not cr.is_due(cr.GEM, datetime(2026, 10, 16, 14, 59, tzinfo=timezone.utc).astimezone(kyiv), None)
assert not cr.is_due(cr.GEM, datetime(2026, 10, 15, 15, 5, tzinfo=timezone.utc).astimezone(kyiv), None), "четвер"

# тік: чернетка власнику з кнопкою «без питань»; ✅ — у канал і запам'ятати сет
from clan_bot import archive_store  # noqa: E402

archive_store.deck_meta = lambda: WORLD
nc._bot_username = lambda: "x"
cr_image = cr._image
cr._image = lambda *a, **k: None
db, bot = {}, FakeBot()
now = datetime(2026, 10, 16, 15, 5, tzinfo=timezone.utc)
WORLD["generated"] = int(now.timestamp()) - 3600       # знімок свіжий відносно тестової п'ятниці
assert cr.run_tick(bot, db, lambda x: None, 1, now) is True
assert cr.run_tick(bot, db, lambda x: None, 1, now) is False, "раз на п'ятницю"
assert all(s[1] == 1 for s in bot.sent), "лише власнику"
assert any("#сет_тижня" in (s[2] or "") for s in bot.sent), "хештег рубрики"
ctl = bot.sent[-1][3].to_dict()["inline_keyboard"]
labels = [b["text"] for row in ctl for b in row]
assert any("без питань" in t for t in labels), labels
did = next(b["callback_data"] for row in ctl for b in row if "pub_" in b["callback_data"])
call = SimpleNamespace(data=did, id="c", from_user=SimpleNamespace(id=1),
                       message=SimpleNamespace(chat=SimpleNamespace(id=1), message_id=5))
nc.on_callback(bot, db, lambda x: None, call, 1)
assert any(s[1] == nc.channel(db) for s in bot.sent), "після ✅ — у канал"
assert g["key"] in db["news_channel"]["rubrics"]["gem_recent"], "сет запам'ятовано — не повториться"

# «без питань»: наступна п'ятниця — одразу в канал
nc.set_auto(db, "gem")
assert nc.is_auto(db, "gem") and not nc.is_auto(db, "meta")
bot2 = FakeBot()
now2 = datetime(2026, 10, 23, 15, 5, tzinfo=timezone.utc)
WORLD["generated"] = int(now2.timestamp()) - 3600
cr.run_tick(bot2, db, lambda x: None, 1, now2)
assert not bot2.sent, "єдиний гідний сет уже був — краще без поста, ніж слабкий"
db["news_channel"]["rubrics"]["gem_recent"] = []
db["news_channel"]["rubrics"]["fired"] = {}
cr.run_tick(bot2, db, lambda x: None, 1, now2)
assert bot2.sent[0][1] == nc.channel(db) and all(s[1] in (nc.channel(db), 1) for s in bot2.sent), "автомат — одразу в канал"
assert "✅ Вийшло в канал" in bot2.sent[-1][2], "власнику — що вийшло"
cr._image = cr_image
print("check_channel_rubrics: ok")
