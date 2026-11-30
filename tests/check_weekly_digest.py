"""Особистий тижневий підсумок у приват (clan_bot/weekly_digest.py).

Бот пише людині в приват без її запиту в цю хвилину — тож стережемо:
- типово вимкнено; вмикає лише сама людина й лише з прив'язаним акаунтом;
- тільки понеділок 10:00–10:59 за часом клану і лише раз (позначка ДО надсилання);
- хто заблокував бота — не пробуємо;
- тиждень рахується зі щоденних знімків; історії < 6 днів — підсумку немає;
- лічильник, що зменшився (перенесення акаунта), не дає «мінус боїв»;
- найкраща колода — з ≥3 боїв, нічиї не рахуються; посилання як у застосунку;
- два акаунти — два повідомлення; відмова Telegram позначає людину недосяжною,
  наша власна помилка — ні;
- кнопка «Вимкнути», endpoint застосунку, заявка в черзі, перемикач у профілі.
"""
import io
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {}, "players": {}}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

from clan_bot import weekly_digest as wd  # noqa: E402

KYIV = timezone(timedelta(hours=3))
tz_fn = lambda name: KYIV  # noqa: E731

# Та сама база, що в бота: mark_dm_unreachable пише саме в неї.
from clan_bot.templates_db import db  # noqa: E402

db.clear()
db.update({
    "clans": {"AAA": {"name": "Клан А", "timezone": "Europe/Kyiv", "main_chat_id": -101}},
    "players": {
        "P1": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 11, "name": "Андрій"},
        "P2": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 11, "name": "Твін"},
        "P3": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 13, "name": "Блок"},
        "P4": {"in_clan": False, "clan_tag": "AAA", "telegram_user_id": 14, "name": "Вийшов"},
    },
    "dm_unreachable": {"13": {"reason": "blocked"}},
})

# --- згода --------------------------------------------------------------------------
# з 08.10.2026 — усім прив'язаним; вимикає людина сама («🔕»), і це вимикає й середовий план
assert wd.is_enabled(db, 11), "типово — увімкнено"
assert wd.set_enabled(db, 11, False) and not wd.is_enabled(db, 11)
assert not wd.set_enabled(db, 11, False), "повторне вимкнення — не зміна"
assert db["war_plan_off"].get("11"), "той самий список, що й «🔕 Не надсилати план»"
assert wd.set_enabled(db, 11, True) and wd.is_enabled(db, 11)

# Час підсумку — кінець бойового дня клану (типово 12:30) + 1,5 год = 14:00 за Києвом (27.09.2026):
# о 10:00 війна ще йде, і КВ-блок показав би позаминулий тиждень.
assert wd.post_minute(db["clans"]["AAA"]) == 14 * 60
assert wd.post_minute({"cw_day_end": "23:30"}) == 22 * 60, "не пізніше 22:00"
mon10 = datetime(2026, 9, 21, 11, 0, tzinfo=timezone.utc)     # 14:00 Київ, понеділок (назву лишили)
due = wd.due_users(db, mon10, tz_fn)
assert [u for u, _a, _k in due] == [11], due   # 13 заблокував, 14 вийшов із клану
assert [t for t, _p in due[0][1]] == ["P1", "P2"]
assert due[0][2] == "11|2026-09-21|digest"
assert wd.due_users(db, mon10 + timedelta(minutes=59), tz_fn)
assert not wd.due_users(db, mon10 + timedelta(minutes=60), tz_fn), "вікно — година"
assert not wd.due_users(db, mon10 - timedelta(minutes=1), tz_fn)
assert not wd.due_users(db, mon10 + timedelta(days=1), tz_fn), "вівторок"
db[wd.FIRED] = {"11|2026-09-21|digest": True}
assert not wd.due_users(db, mon10, tz_fn), "удруге того ж дня"
db[wd.FIRED] = {}
db["clans"]["AAA"]["paused"] = True
assert not wd.due_users(db, mon10, tz_fn), "клан на паузі — підсумку немає"
db["clans"]["AAA"].pop("paused")


# --- тиждень зі знімків ----------------------------------------------------------------
def row(day, tr, w, l, bc, three=10, cl=80, don=1000):
    return [day, tr, 9000, w, l, bc, three, cl, don, 5, 7, 1500]


hist = {"days": [row("2026-09-13", 8900, 100, 90, 300), row("2026-09-14", 8950, 105, 92, 310),
                 row("2026-09-17", 9000, 110, 95, 320), row("2026-09-21", 9050, 125, 100, 345, 14, 81, 1300)]}
st = wd.week_stats(hist)
assert st["from"] == "2026-09-14" and st["span"] == 7, st   # найближчий, що старший за 7 днів
assert (st["battles"], st["wins"], st["losses"], st["trophies_delta"]) == (35, 20, 8, 100), st
assert (st["three"], st["donations"], st["cl"], st["cl_delta"]) == (4, 300, 81, 1), st
assert wd.week_stats({"days": hist["days"][2:]}) is None, "4 дні — не тиждень"
six = {"days": [row("2026-09-15", 1, 1, 1, 10), row("2026-09-21", 1, 2, 1, 11)]}
assert wd.week_stats(six)["span"] == 6
assert wd.week_stats({"days": [row("2026-09-10", 1, 50, 1, 100), row("2026-09-21", 1, 2, 1, 11)]}) is None, \
    "лічильник зменшився — не мінус боїв"
assert wd.week_stats(None) is None and wd.week_stats({"days": []}) is None

# --- найкраща колода ---------------------------------------------------------------------
A = list(range(26000000, 26000008))
B = list(range(27000000, 27000008))
C = list(range(28000000, 28000008))


def bt(ids, res, ts, kind="ladder"):
    return {"kind": kind, "ids": ids, "evo": [[ids[0], 1]], "res": res, "ts": ts}


battles = ([bt(A, 1, i) for i in range(5)] + [bt(A, -1, 10 + i) for i in range(3)]      # 5/8
           + [bt(B, 1, 20), bt(B, 1, 21), bt(B, 0, 22), bt(B, -1, 23)]                   # 2/3 без нічиї
           + [bt(C, 1, 30), bt(C, 1, 31)])                                               # 2 бої — мало
best = wd.best_deck(battles)
assert best["ids"] == B and best["pct"] == 67 and best["n"] == 4, best
assert wd.best_deck([bt(C, 1, 1)])["ids"] == C, "без ≥3 боїв — найзіграніша"
assert wd.best_deck([]) is None
link = wd.deck_link(B, [[B[0], 1]])
assert link == ("https://link.clashroyale.com/deck/en/?deck=" + ";".join(map(str, B))
                + "&slots=1;0;0;0;0;0;0;0"), link

# --- текст ------------------------------------------------------------------------------
for lang in ("uk", "en"):
    cap = wd.caption("Андрій 🔥", st, best, lang)
    assert len(cap) <= 1024 and "🔥" not in cap.split("\n")[0][2:], cap
cap = wd.caption("Андрій", st, best, "uk")
assert "14.09–21.09" in cap and "Боїв: 35 · 71% перемог" in cap and "+100 (зараз 9 050)" in cap, cap
assert not re.search(r"[ыэъё]", cap, re.I)
idle = dict(st, battles=0, wins=0, losses=0, three=0, donations=0)
assert "боїв не було" in wd.caption("X", idle, None, "uk")

# --- кнопки ------------------------------------------------------------------------------
kb = wd.keyboard("uk", best, None, "P1")
flat = [b for r in kb.keyboard for b in r]
assert flat[0].url == link and flat[-1].callback_data == wd.CB_OFF, [b.to_dict() for b in flat]
kb = wd.keyboard("en", None, None, "P1")
assert [b.text for r in kb.keyboard for b in r] == ["🔕 Turn off"], "без колоди — без кнопки копіювання"

# --- надсилання ------------------------------------------------------------------------------
try:
    from PIL import Image
except ImportError:
    Image = None


class Bot:
    def __init__(self, fail=None):
        self.photos, self.fail = [], fail

    def send_photo(self, chat_id, photo, caption=None, reply_markup=None, **k):
        if self.fail:
            raise self.fail
        self.photos.append((chat_id, caption, reply_markup))


if Image is not None:
    idx = {"cols": 8, "w": 50, "h": 60, "index": {f"{c}:0": i for i, c in enumerate(B)}}
    buf = io.BytesIO()
    Image.new("RGBA", (400, 60), (200, 40, 40, 255)).save(buf, "PNG")
    png = wd.render("Андрій", "Клан А", st, best, "uk", buf.getvalue(), idx)
    size = Image.open(io.BytesIO(png)).size
    assert size[0] == wd.W and size[1] > 600, size
    assert Image.open(io.BytesIO(wd.render("X", None, idle, None, "en"))).size[1] == 560

    wd.PAUSE_SEC = 0
    histories = {"P1": hist, "P2": hist}
    bot = Bot()
    n = wd.send_to_user(bot, db, 11, wd.linked_accounts(db, 11), "uk", histories.get, lambda t: [])
    assert n == 2 and [c for c, _t, _k in bot.photos] == [11, 11], "два акаунти — два повідомлення"
    n = wd.send_to_user(Bot(), db, 11, wd.linked_accounts(db, 11), "uk", {"P1": hist}.get, lambda t: None)
    assert n == 1, "акаунт без історії пропускається"

    # run_due: позначка до надсилання, відмова Telegram → недосяжний, наша помилка → ні.
    from clan_bot import archive_store, clan_api

    archive_store.player_history_for = histories.get
    clan_api.player_battlelog_request = lambda tag: []
    saves = []

    class TgErr(Exception):
        error_code = 403
        description = "Forbidden: bot was blocked by the user"

    db["dm_unreachable"] = {}
    db[wd.FIRED] = {}
    bad = Bot(fail=TgErr("blocked"))
    assert wd.run_due(bad, db, lambda d: saves.append(dict(d[wd.FIRED])), mon10, tz_fn, background=False) == 2
    assert saves and "11|2026-09-21|digest" in saves[0], "позначка має бути збережена ДО надсилання"
    assert db["dm_unreachable"]["11"]["reason"] == "blocked"
    assert wd.run_due(Bot(), db, lambda d: None, mon10, tz_fn, background=False) == 0, "удруге не шлемо"

    db["dm_unreachable"] = {}
    db[wd.FIRED] = {}
    wd.set_enabled(db, 13, False)
    assert wd.run_due(Bot(fail=ValueError("наш баг")), db, lambda d: None, mon10, tz_fn, background=False) == 1
    assert "11" not in db["dm_unreachable"], "наша помилка не робить людину недосяжною"

# --- черга, застосунок, кнопка, сторінка ---------------------------------------------------------
from clan_bot import miniapp_queue  # noqa: E402
from clan_bot.templates_db import db as live_db  # noqa: E402

live_db.setdefault("players", {})["PQ1"] = {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 77}
ok, _ = miniapp_queue._HANDLERS["digest_set"]({"user_id": 77, "on": True})
assert ok and wd.is_enabled(live_db, 77)
ok, _ = miniapp_queue._HANDLERS["digest_set"]({"user_id": 78, "on": True})
assert not ok, "без прив'язаного акаунта не вмикаємо"
ok, _ = miniapp_queue._HANDLERS["digest_set"]({"user_id": 77, "on": False})
assert ok and not wd.is_enabled(live_db, 77)

sched = open(os.path.join(ROOT, "clan_bot", "scheduler.py"), encoding="utf-8").read()
assert '"weekly_digest_fired")' in sched and "weekly_digest.run_due(bot, db, save_db, now_utc)" in sched
hc = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
assert 'call.data == "wdg_off"' in hc and wd.CB_OFF == "wdg_off"
app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '@app.post("/api/profile/digest")' in app and 'enqueue("digest_set"' in app
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "if (d.own && d.digest) html += '<div class=\"card\" id=\"pfdigest\"></div>';" in page
assert page.count("pf_digest_d:") == 2 and "api('/api/profile/digest'" in page

print("тижневий підсумок у приват: згода, вікно, тиждень зі знімків, колода, два акаунти, відмови — усі перевірки пройдено")
