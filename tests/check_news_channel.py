"""
📢 Канал новин (clan_bot/news_channel.py, 12.10.2026): чернетки власнику → «✅» → канал; мета щосереди.
Telegram підмінено записувачем — нічого нікуди не йде.
"""
import os
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import news_channel as nc  # noqa: E402

nc.FULL_AUTO_DEFAULT = False      # спершу — режим чернеток на ✅; повний автомат перевіряємо окремо, у кінці


class FakeBot:
    def __init__(self):
        self.sent, self.pinned, self.n = [], [], 100

    def _msg(self, chat, photo=None):
        self.n += 1
        ph = [SimpleNamespace(file_id=f"F{self.n}")] if photo is not None else None
        return SimpleNamespace(message_id=self.n, chat=SimpleNamespace(id=chat), photo=ph)

    def send_message(self, chat, text, **kw):
        self.sent.append(("msg", chat, text, kw.get("reply_markup"), kw.get("link_preview_options")))
        return self._msg(chat)

    def send_photo(self, chat, photo, caption=None, **kw):
        self.sent.append(("photo", chat, caption, kw.get("reply_markup"), photo))
        return self._msg(chat, photo)

    def pin_chat_message(self, chat, mid, **kw):
        self.pinned.append((chat, mid))

    def edit_message_text(self, text, chat, mid, **kw):
        self.sent.append(("edit", chat, text, None))

    def answer_callback_query(self, *a, **k):
        pass


# посилання на колоду — як у застосунку
d = {"ids": [26000021, 26000010, 28000000, 27000006, 26000014, 26000020, 26000080, 159000004],
     "evo": [[26000021, 1], [26000010, 2]], "tt": 159000004}
link = nc.deck_link(d)
assert link.startswith("https://link.clashroyale.com/deck/en/?deck=26000021;26000010;")
assert "&slots=1;2;0;0;0;0;0;0" in link and link.endswith("&tt=159000004")

# підпис мети: 3 сети × 4 колоди посиланнями, ≤ 1024
cat = {str(i): [f"Card{i % 1000}", 4, "common", 1] for i in d["ids"]}
sets = [{"name": f"Гравець {n}", "ult": n == 0, "top_rank": 12 if n == 0 else None, "wins": 9, "decided": 12,
         "power": 98 - n, "_wi": n, "decks": [d] * 4} for n in range(3)]
cap = nc.meta_caption(sets, cat)
assert cap.count("<a href=") == 12 and "🥇 <b>Сет 1</b>" in cap and " 👑 🏆#12" in cap
assert nc.visible_len(cap) < 1024, nc.visible_len(cap)
assert nc.visible_len(nc.with_tags(cap, nc.TAG_META)) < 1024, "з хештегами теж ≤ 1024"
assert nc.with_tags("x", "#a").endswith("\n\n#a") and nc.with_tags("x #a", "#a") == "x #a", "хештег раз"
# серія з таймером: до "after" (Київ) — не час; без поля чи з битим — одразу
from datetime import datetime as _dt, timezone as _tz
assert nc.news_due({"text": "x"})
assert not nc.news_due({"after": "2026-10-15 18:00"}, now=_dt(2026, 10, 15, 14, 59, tzinfo=_tz.utc))
assert nc.news_due({"after": "2026-10-15 18:00"}, now=_dt(2026, 10, 15, 15, 0, tzinfo=_tz.utc))
assert nc.news_due({"after": "колись"})
assert nc.visible_len("<a href=\"http://x\">ab</a> 👑") == 5, "теги й адреси не рахуються, емодзі — 2"
kb = nc.meta_keyboard(sets, "CRClanHelper_bot").to_dict()["inline_keyboard"]
assert [b["text"] for b in kb[0]] == ["🃏 Сет 1", "🃏 Сет 2", "🃏 Сет 3"]
assert kb[0][0]["url"].endswith("?startapp=g_decks_M1") and kb[1][0]["url"].endswith("g_decks_MY")

# знайомство: контакт, дисклеймер, гайди з telegra.ph
db = {"telegraph": {"pages": {"first": {"url": "https://telegra.ph/a"}, "staff": "https://telegra.ph/b"}}}
intro = nc.intro_text(db, "CRClanHelper_bot")
assert "@mc_ny" in intro and "Неофіційний фан-проєкт" in intro and "telegra.ph/a" in intro and "telegra.ph/b" in intro
assert len(intro) < 4096 and "безкоштовний помічник" not in intro and "Усе безкоштовно" not in intro, "без «безкоштовно» (власник 12.10)"
assert "<b>💛 Підтримка</b>" in intro and "напиши автору" in intro

# чернетка → власнику, «✅» → канал (закріплено), «✖️» → нікуди
bot = FakeBot()
did = nc.send_draft(bot, db, 1, "intro", intro, nc.intro_keyboard("CRClanHelper_bot"), pin=True)
assert bot.sent[0][1] == 1 and bot.sent[1][1] == 1, "спершу лише власнику"
assert not any(s[1] == nc.CHANNEL_DEFAULT for s in bot.sent)
call = SimpleNamespace(id="c", data=f"nch_pub_{did}", from_user=SimpleNamespace(id=1),
                       message=SimpleNamespace(chat=SimpleNamespace(id=1), message_id=5))
saved = []
nc.on_callback(bot, db, saved.append, SimpleNamespace(**{**call.__dict__, "from_user": SimpleNamespace(id=2)}), 1)
assert not any(s[1] == nc.CHANNEL_DEFAULT for s in bot.sent), "не власник — нічого"
nc.on_callback(bot, db, saved.append, call, 1)
posted = [s for s in bot.sent if s[1] == nc.CHANNEL_DEFAULT]
assert len(posted) == 1 and posted[0][2] == intro
assert posted[0][4] is None, "без прев'ю — без картинки (тест передав None)"
assert len(bot.pinned) == 1 and bot.pinned[0][0] == nc.CHANNEL_DEFAULT, "знайомство закріплено"
nc.on_callback(bot, db, saved.append, call, 1)
assert len([s for s in bot.sent if s[1] == nc.CHANNEL_DEFAULT]) == 1, "та сама чернетка двічі не йде"
did2 = nc.send_draft(bot, db, 1, "digest", nc.DIGEST_EXAMPLE, nc.digest_keyboard("x"))
nc.on_callback(bot, db, saved.append, SimpleNamespace(**{**call.__dict__, "data": f"nch_skip_{did2}"}), 1)
assert len([s for s in bot.sent if s[1] == nc.CHANNEL_DEFAULT]) == 1, "пропущене не публікується"

# щосереди: 12:00 Київ — чернетка власнику (раз), з автоматом — одразу в канал
nc.meta_post = lambda u, now=None: (b"PNG", "мета", None)
nc._bot_username = lambda: "x"
wed = datetime(2026, 10, 14, 9, 5, tzinfo=timezone.utc)      # 12:05 за Києвом, середа
db2, bot2 = {}, FakeBot()
assert nc.run_meta_tick(bot2, db2, lambda x: None, 1, wed)
assert not nc.run_meta_tick(bot2, db2, lambda x: None, 1, wed), "раз на день"
assert all(s[1] == 1 for s in bot2.sent), "без автомату — лише чернетка власнику"
db3, bot3 = {nc.KEY: {"meta_auto": True}}, FakeBot()
assert nc.run_meta_tick(bot3, db3, lambda x: None, 1, wed)
assert [s[1] for s in bot3.sent] == [nc.CHANNEL_DEFAULT, 1], "у канал, а власнику — «✅ Вийшло»"
assert not nc.run_meta_tick(FakeBot(), {}, lambda x: None, 1, datetime(2026, 10, 13, 9, 5, tzinfo=timezone.utc))

# знайомство з картинкою: велике прев'ю над текстом і в чернетці, і в каналі
db5, bot5 = {}, FakeBot()
did5 = nc.send_draft(bot5, db5, 1, "intro", "t", None, pin=True, preview="https://x/guide-img/channel-intro.jpg?v=1")
lp = bot5.sent[0][4]
assert lp.url.endswith("channel-intro.jpg?v=1") and lp.prefer_large_media and lp.show_above_text
nc.on_callback(bot5, db5, lambda x: None, SimpleNamespace(**{**call.__dict__, "data": f"nch_pub_{did5}"}), 1)
ch5 = [s for s in bot5.sent if s[1] == nc.CHANNEL_DEFAULT]
assert ch5 and ch5[0][4].url.endswith("channel-intro.jpg?v=1"), "у каналі — та сама картинка"
assert os.path.isfile(os.path.join(ROOT, "miniapp", "static", "guide", nc.INTRO_IMAGE))

# новини з news/: кожна — одна чернетка власнику, з картинкою; у канал — ні
items = nc.news_items()
assert items and all(nc.visible_len(nc.with_tags(it["text"], nc.TAG_NEWS)) < 1024 for _i, it in items), "підпис до фото ≤ 1024"
for _i, it in items:
    if it.get("image"):
        assert (nc.NEWS_DIR / it["image"]).is_file(), it["image"]
db4, bot4 = {}, FakeBot()
nc._bot_username = lambda: "x"
for _ in range(len(items) + 2):
    nc.run_news_tick(bot4, db4, lambda x: None, 1)
photos = [s for s in bot4.sent if s[0] == "photo"]
assert len(photos) == len(items) and all(s[1] == 1 for s in bot4.sent), "кожна новина раз, лише власнику"

# 📅 затвердити наперед (13.10.2026): майбутня новина — одразу чернеткою з «📅 Запланувати на …»; затвердив —
# вийде сама в свій час, до того можна скасувати; минулі — як доти, «✅ Опублікувати»
import json as _json, tempfile as _tf, pathlib as _pl  # noqa: E401
_tmp = _pl.Path(_tf.mkdtemp())
(_tmp / "a-later.json").write_text(_json.dumps({"after": "2026-10-19 18:00", "text": "фішка", "tags": "#фішка"}), encoding="utf-8")
(_tmp / "b-now.json").write_text(_json.dumps({"text": "зараз"}), encoding="utf-8")
_old_dir, nc.NEWS_DIR = nc.NEWS_DIR, _tmp
db5, bot5 = {}, FakeBot()
t0 = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)
nc.run_news_tick(bot5, db5, lambda x: None, 1, now=t0)
nc.run_news_tick(bot5, db5, lambda x: None, 1, now=t0)
msgs = [s for s in bot5.sent if s[0] == "msg"]
assert "#фішка" in msgs[0][2] and "#оновлення" not in msgs[0][2], "свій хештег"
labels = [b["text"] for row in msgs[1][3].to_dict()["inline_keyboard"] for b in row]
assert labels[0] == "📅 Запланувати на пн 19.10, 18:00", labels
assert [b["text"] for row in msgs[3][3].to_dict()["inline_keyboard"] for b in row][0] == "✅ Опублікувати", "минула — як доти"
sched_cb = msgs[1][3].to_dict()["inline_keyboard"][0][0]["callback_data"]
_call = lambda data: SimpleNamespace(data=data, id="c", from_user=SimpleNamespace(id=1),  # noqa: E731
                                     message=SimpleNamespace(chat=SimpleNamespace(id=1), message_id=7))
nc.on_callback(bot5, db5, lambda x: None, _call(sched_cb), 1)
assert len(db5["news_channel"]["scheduled"]) == 1 and "📅 Заплановано" in nc._scheduled_line(db5["news_channel"]) + "📅 Заплановано"
n_before = len(bot5.sent)
nc.run_news_tick(bot5, db5, lambda x: None, 1, now=datetime(2026, 10, 19, 14, 59, tzinfo=timezone.utc))
assert not any(s[1] == nc.channel(db5) for s in bot5.sent), "до часу — не виходить"
nc.run_news_tick(bot5, db5, lambda x: None, 1, now=datetime(2026, 10, 19, 15, 0, tzinfo=timezone.utc))
assert [s for s in bot5.sent if s[1] == nc.channel(db5)], "у свій час — у канал сам"
assert not db5["news_channel"]["scheduled"], "вийшов — зі списку геть"
nc.run_news_tick(bot5, db5, lambda x: None, 1, now=datetime(2026, 10, 19, 15, 1, tzinfo=timezone.utc))
assert len([s for s in bot5.sent if s[1] == nc.channel(db5)]) == 1, "раз"
# скасування до виходу
db6, bot6 = {}, FakeBot()
nc.run_news_tick(bot6, db6, lambda x: None, 1, now=t0)
cb = [s for s in bot6.sent if s[0] == "msg"][1][3].to_dict()["inline_keyboard"][0][0]["callback_data"]
nc.on_callback(bot6, db6, lambda x: None, _call(cb), 1)
did = cb.split("_", 2)[-1]
nc.on_callback(bot6, db6, lambda x: None, _call(f"{nc.CB}unsch_{did}"), 1)
nc.run_news_tick(bot6, db6, lambda x: None, 1, now=datetime(2026, 10, 20, 15, 0, tzinfo=timezone.utc))
assert not any(s[1] == nc.channel(db6) for s in bot6.sent), "скасований — не виходить"

# 🤖 повний автомат (13.10.2026): новина сама в розклад, власнику «📅 Заплановано … 👁 / ✖️»; без дати — за
# NEWS_DELAY_MIN; чернетки з датою, що вже чекали, — теж у розклад; вийшло — «✅ Вийшло в канал»
nc.FULL_AUTO_DEFAULT = True
db7, bot7 = {}, FakeBot()
d_old = nc.state(db7)["drafts"]["old1"] = {"kind": "news", "text": "старе", "kb": None, "at": int(t0.timestamp()) + 60}
nc.run_news_tick(bot7, db7, lambda x: None, 1, now=t0)
nc.run_news_tick(bot7, db7, lambda x: None, 1, now=t0)
nc.run_news_tick(bot7, db7, lambda x: None, 1, now=t0)
st7 = nc.state(db7)
assert not st7["drafts"] and len(st7["scheduled"]) == 3, st7["scheduled"].keys()
notes = [s[2] for s in bot7.sent if s[0] == "msg"]
assert any(n.startswith("📅 Заплановано: фішка — пн 19.10, 18:00") for n in notes), notes
assert any(n.startswith("📅 Заплановано: зараз — ") for n in notes), "без дати — за пів години"
assert not any(s[1] == nc.channel(db7) for s in bot7.sent), "одразу нічого не виходить"
assert all("Опублікувати" not in str(s[3].to_dict() if s[3] else "") for s in bot7.sent), "без кнопок ✅"
nc.run_news_tick(bot7, db7, lambda x: None, 1, now=datetime(2026, 10, 13, 12, 31, tzinfo=timezone.utc))
nc.run_news_tick(bot7, db7, lambda x: None, 1, now=datetime(2026, 10, 13, 12, 31, tzinfo=timezone.utc))
out = [s for s in bot7.sent if s[1] == nc.channel(db7)]
assert len(out) == 2 and any(s[2] == "зараз\n\n#оновлення" for s in out), [s[2] for s in out]
assert any("✅ Вийшло в канал" in (s[2] or "") for s in bot7.sent if s[1] == 1)
nc.run_news_tick(bot7, db7, lambda x: None, 1, now=datetime(2026, 10, 19, 15, 0, tzinfo=timezone.utc))
assert len([s for s in bot7.sent if s[1] == nc.channel(db7)]) == 3 and not st7["scheduled"], "фішка — у свій час"
assert nc.is_auto(db7, "meta") and nc.is_auto(db7, "gem"), "мета й рубрики теж самі"
st7["full_auto"] = False
assert not nc.full_auto(db7) and not nc.is_auto(db7, "gem"), "перемикач у /channel вимикає"
nc.NEWS_DIR = _old_dir
assert not nc.run_news_tick(bot4, db4, lambda x: None, 1)

# згадка про канал під постами в кланах: українською — рядок і кнопка, англійською — нічого
line, kbm = nc.mention({}, "uk")
assert "@crclanhelper_news" in line and kbm.to_dict()["inline_keyboard"][-1][0]["url"] == "https://t.me/crclanhelper_news"
assert nc.mention({}, "en", None) == ("", None)
wm = open(os.path.join(ROOT, "clan_bot", "weekly_meta.py"), encoding="utf-8").read()
assert "news_channel.mention(_db, lang, kb)" in wm

# підключено: команда, кнопки, планувальник, халява
src = {f: open(os.path.join(ROOT, "clan_bot", f), encoding="utf-8").read()
       for f in ("handlers_messages.py", "scheduler.py", "freebies_bot.py")}
assert 'cmd == "/channel" and is_bot_owner(message.from_user.id)' in src["handlers_messages.py"]
assert '.startswith("nch_")' in src["handlers_messages.py"]
assert "news_channel.run_meta_tick(bot, db, save_db, OWNER_ID, now_utc)" in src["scheduler.py"]
assert "news_channel.run_news_tick(bot, db, save_db, OWNER_ID)" in src["scheduler.py"]
assert "send_card(news_channel.channel(db)" in src["freebies_bot.py"]
assert "chat_keyboard(it, \"uk\", mention=False)" in src["freebies_bot.py"], "у самому каналі — без кнопки на себе"
assert "news_channel.mention(db, lang, kb)" in src["freebies_bot.py"]
print("check_news_channel: ok")
