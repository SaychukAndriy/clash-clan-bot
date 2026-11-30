"""
🏆 Підсумок сезону клану (clan_bot/season_wrapped.py) і «Твій сезон» у приват (clan_bot/season_personal.py),
15.10.2026: номінації, кубки старт → фініш, коли постити (щойно збережено колізей), перший раз — лише власнику,
у клани — після «✅», вимикач клану, «🔕» людини. Telegram підмінено записувачем.
"""
import json
import os
import sys
import tempfile
import time

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from clan_bot.templates_db import db  # noqa: E402
from clan_bot import cw_week_archive, season_personal as SP, season_wrapped as S  # noqa: E402


def wk(sid, sec, rank, tc, players, colo=False, saved=None):
    return {"season_id": sid, "section": sec, "rank": rank, "trophy_change": tc, "is_colosseum": colo,
            "fame": sum(p[1] for p in players), "decks": sum(p[2] for p in players),
            "saved_ts": saved or int(time.time()),
            "players": [{"t": "#" + t, "n": t, "f": f, "d": d} for t, f, d in players]}


now = int(time.time())
prev = [wk(99, i, 2, 10, [("IRON", 2500, 16), ("GROW", 1500, 12)]) for i in range(4)]
cur = [wk(100, 0, 1, 20, [("IRON", 2800, 16), ("GROW", 2600, 16), ("SNIP", 3000, 14), ("NEWB", 2000, 16)]),
       wk(100, 1, 2, 10, [("IRON", 2900, 16), ("GROW", 2700, 16), ("SNIP", 3100, 14), ("NEWB", 2100, 16)]),
       wk(100, 2, 3, -5, [("IRON", 3000, 16), ("GROW", 2800, 16), ("SNIP", 3200, 14), ("NEWB", 2200, 16)]),
       wk(100, 3, 4, -50, [("IRON", 3100, 16), ("GROW", 2900, 12), ("SNIP", 2000, 10)], colo=True, saved=now - 3600)]
rows = list(reversed(prev + cur))

assert S.finished_season(rows, now) == 100, "щойно збережений колізей — сезон закінчився"
assert S.finished_season(rows, now + 5 * 86400) is None, "за вікном — уже не постимо"
assert S.finished_season(rows[1:], now) is None, "найсвіжіший тиждень не колізей — ще йде"

s = S.compute(rows, 100, war_trophies=5000)
aw = s["awards"]
assert aw["mvp"]["tag"] == "IRON" and aw["mvp"]["value"] == 11800, aw["mvp"]
assert aw["iron"]["tags"] == ["IRON"], aw["iron"]                          # GROW у колізеї 12 — не залізний
assert aw["sniper"]["tag"] == "SNIP", aw["sniper"]                          # 9300/42 у звичайних тижнях — найкраще
assert aw["record"]["tag"] == "SNIP" and aw["record"]["value"] == 3200      # колізей у рекорд не йде
assert aw["growth"]["tag"] == "GROW", aw.get("growth")
assert aw["rookie"]["tag"] == "SNIP", aw["rookie"]                            # новенькі SNIP і NEWB — більше слави в SNIP
assert s["end"] == 5000 and s["start"] == 5000 - s["tc"] and s["tc"] == -25, (s["start"], s["end"], s["tc"])
assert s["wins"] == 1 and len(s["weeks"]) == 4 and s["weeks"][-1]["colo"]
cap = S.caption(s, "Клан <Тест>")
assert "Клан &lt;Тест&gt;" in cap and "MVP сезону" in cap and "5 025 → <b>5 000</b>" in cap, cap
png = S.render(s, "Клан", "TAG", None, "uk", "bot").getvalue()
assert png[:4] == b"\x89PNG" and len(png) > 20000

# --- розклад: перший раз лише власнику, у клани — після «✅»
cw_week_archive.cw_week_archive_rows = lambda tag: rows
db.clear()
db.update({"clans": {"TAG": {"tag": "TAG", "name": "Клан", "main_chat_id": -100, "language": "uk",
                             "timezone": "UTC"}},
           "players": {"IRON": {"in_clan": True, "clan_tag": "TAG", "telegram_user_id": 11},
                       "GROW": {"in_clan": True, "clan_tag": "TAG", "telegram_user_id": 22},
                       "SNIP": {"in_clan": True, "clan_tag": "TAG", "telegram_user_id": 33}},
           "dm_unreachable": {"33": 1}})


class Bot:
    def __init__(self):
        self.sent = []

    def send_photo(self, chat, photo, caption=None, parse_mode=None, reply_markup=None):
        self.sent.append(("photo", chat, caption))

    def send_message(self, chat, text, **kw):
        self.sent.append(("msg", chat, text))


noon = time.mktime(time.strptime(time.strftime("%Y-%m-%d 13:00:00", time.gmtime(now)), "%Y-%m-%d %H:%M:%S")) \
    - time.timezone
personal = []
SP.send_clan = lambda bot, dbx, save, tag, sid, bot_name=None, background=True: personal.append((tag, sid))
bot = Bot()
S.run_tick(bot, db, lambda d: None, owner_id=999, now=noon)
assert all(x[1] == 999 for x in bot.sent) and bot.sent, bot.sent
assert not personal and not (db.get("season_wrapped") or {}).get("sent"), "до «✅» у клани нічого"
S.run_tick(bot, db, lambda d: None, owner_id=999, now=noon)
assert len([x for x in bot.sent if x[0] == "photo"]) == 1, "перегляд — один раз на сезон"

db["season_wrapped"]["approved"] = True
bot = Bot()
S.run_tick(bot, db, lambda d: None, owner_id=999, now=noon)
assert [x[1] for x in bot.sent] == [-100] and personal == [("TAG", 100)], (bot.sent, personal)
S.run_tick(bot, db, lambda d: None, owner_id=999, now=noon)
assert len(bot.sent) == 1, "той самий сезон удруге не постимо"

db["season_wrapped"]["sent"] = {}
db["clans"]["TAG"]["season_wrapped_post"] = False
bot = Bot()
S.run_tick(bot, db, lambda d: None, owner_id=999, now=noon)
assert not bot.sent, "вимикач клану"
db["clans"]["TAG"]["season_wrapped_post"] = True

# --- «Твій сезон»: кому, що в ньому, «🔕»
rec = SP.recipients(db, "TAG", 100)
assert sorted(rec) == [(11, "IRON"), (22, "GROW")], rec                     # 33 заблокував бота
db["season_dm_off"] = {"22": 1}
assert SP.recipients(db, "TAG", 100) == [(11, "IRON")]
d = SP.build(db, "IRON", 100, {}, bot_vals=[150.0] * 30 + [190.0] * 10)
assert d["place"] == 1 and d["decks"] == 64 and d["full"] == 64 and d["pct"] == 75, d
assert ("mvp", "MVP сезону", "Season MVP") in d["awards"] and d["growth"] == 450
c = SP.caption(d)   # місце серед ТЕПЕРІШНЬОГО складу (17.11.2026): у клані троє, четвертий уже пішов
assert "#1</b> з 3" in c and "краще за <b>75%</b>" in c and "64/64" in c, c
assert SP.render(d, "uk").getvalue()[:4] == b"\x89PNG"

# --- підключено
sch = open(os.path.join(ROOT, "clan_bot", "scheduler.py"), encoding="utf-8").read()
assert "schedule.every(1).hours.do(_season_wrapped_cycle)" in sch
hc = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
assert 'startswith("swr_")' in hc and 'call.data == "sdm_off"' in hc
api = open(os.path.join(ROOT, "clan_bot", "clan_api.py"), encoding="utf-8").read()
assert '"season_wrapped_post": True,' in api
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "['season_wrapped_post', 'f_season_wr', 'f_season_wr_d']" in page
print("check_season_wrapped: ok")
