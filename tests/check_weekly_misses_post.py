"""🗓 Щотижневий табель пропусків у чат соруків (clan_bot/weekly_misses_post.py, 06.10.2026).

Стережемо: лише понеділок 14:00–14:30 за часом клану; лише окремий чат соруків (не основний); перемикач (тарифів немає);
раз на день; журнал гонок старший за 30 год — не шлемо (був би позаминулий тиждень); пост запам'ятовує номери
для відповіді числами; підключено в планувальник і в Налаштування.
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import weekly_misses_post as wm  # noqa: E402

UTC = timezone.utc
tz = lambda name: timezone(timedelta(hours=3))  # noqa: E731 — Київ улітку/восени
MON_14 = datetime(2026, 10, 5, 11, 10, tzinfo=UTC)      # понеділок 14:10 за Києвом

db = {"clans": {
    "AAA": {"main_chat_id": -1, "log_chat_id": -2},
    "SAME": {"main_chat_id": -1, "log_chat_id": -1},
    "NOLOG": {"main_chat_id": -1},
    "OFF": {"main_chat_id": -1, "log_chat_id": -3, "settings": {"weekly_misses_post": False},
            "weekly_misses_post": False},
    "FREE": {"main_chat_id": -1, "log_chat_id": -4},
}}
due = wm.due_clans(db, MON_14, tz)
assert [d[0] for d in due] == ["AAA", "FREE"], due
assert not wm.due_clans(db, MON_14 + timedelta(hours=1), tz), "поза вікном"
assert not wm.due_clans(db, MON_14 + timedelta(days=1), tz), "не понеділок"
db[wm.FIRED] = {k: True for _t, _c, k in due}
assert not wm.due_clans(db, MON_14, tz), "раз на день"
db.pop(wm.FIRED)

created = lambda dt: dt.strftime("%Y%m%dT%H%M%S.000Z")  # noqa: E731
now = MON_14.timestamp()
assert wm.log_is_fresh([{"createdDate": created(MON_14 - timedelta(hours=2))}], now)
assert not wm.log_is_fresh([{"createdDate": created(MON_14 - timedelta(days=7))}], now)
assert not wm.log_is_fresh([], now)

# send_clan: шле в чат соруків, запам'ятовує номери
import clan_bot.analytics as an  # noqa: E402
import clan_bot.sync_cw as sc  # noqa: E402

an._riverracelog_items = lambda clan_tag=None: [{"createdDate": created(MON_14 - timedelta(hours=2))}]
sc.collect_ordered_misses = lambda fn, tag: ("⚠️ звіт", ["P1", "P2"])
sent = []
bot = NS(send_message=lambda chat, text, **k: sent.append((chat, text)) or NS(message_id=77))
assert wm.send_clan(bot, db, lambda d: None, "AAA", db["clans"]["AAA"], now)
assert sent[0][0] == -2 and "Щотижневий табель" in sent[0][1] and "номерами" in sent[0][1]
assert db["numbered_lists"]["-2:77"]["tags"] == ["P1", "P2"]
an._riverracelog_items = lambda clan_tag=None: [{"createdDate": created(MON_14 - timedelta(days=7))}]
assert not wm.send_clan(bot, db, lambda d: None, "AAA", db["clans"]["AAA"], now), "старий журнал — мовчимо"
assert not wm.send_clan(bot, db, lambda d: None, "SAME", db["clans"]["SAME"], now)

src = lambda f: open(os.path.join(ROOT, *f.split("/")), encoding="utf-8").read()  # noqa: E731
assert "weekly_misses_post.run_due(bot, db, save_db, now_utc)" in src("clan_bot/scheduler.py")
assert "['weekly_misses_post', 'f_weekly_misses', 'f_weekly_misses_d']" in src("miniapp/static/index.html")
assert '"weekly_misses_post": True' in src("clan_bot/clan_api.py")
assert "plan." not in src("clan_bot/weekly_misses_post.py"), "тарифів немає — не перевіряємо"
assert "_ordered.extend(e[4] for e in entries)" in src("clan_bot/sync_cw.py")
print("табель пропусків у чат соруків: ok")
