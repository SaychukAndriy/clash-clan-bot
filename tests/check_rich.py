"""
Rich-повідомлення (clan_bot/rich.py, 17.11.2026): sendRichMessage через apihelper._make_request з JSON-рядками,
запасний варіант при відмові Telegram, 403 — нагору (людина заблокувала бота), вимикач db["rich_off"];
«📬 Тиждень гравця» як rich (week_card.rich_html) — таблиці, ціль, колода, екранування ніків.
"""
import json
import os
import sys
import tempfile
from types import SimpleNamespace as NS

work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w", encoding="utf-8"))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from telebot import apihelper, types  # noqa: E402

from clan_bot import rich, week_card as wc  # noqa: E402

calls = []
mode = {"fail": None}


def fake_request(token, method_name, method="get", params=None, files=None):
    calls.append((method_name, params))
    if mode["fail"]:
        raise mode["fail"]
    return {"message_id": 5}


apihelper._make_request = fake_request
bot = NS(token="T")
kb = types.InlineKeyboardMarkup()
kb.add(types.InlineKeyboardButton("x", callback_data="y"))
fb = []

kind, res = rich.send(bot, 11, "<table><tr><td>a</td></tr></table>", reply_markup=kb,
                      fallback=lambda: fb.append(1) or "photo", db={})
assert kind == "rich" and res == {"message_id": 5} and not fb
m, p = calls[-1]
assert m == "sendRichMessage" and p["chat_id"] == 11
assert json.loads(p["rich_message"])["html"].startswith("<table") and "inline_keyboard" in p["reply_markup"]


class TgErr(Exception):
    def __init__(self, code):
        super().__init__(f"err {code}")
        self.error_code = code


mode["fail"] = TgErr(400)
assert rich.send(bot, 11, "<p>x</p>", fallback=lambda: "photo", db={}) == ("fallback", "photo")
mode["fail"] = TgErr(403)
try:
    rich.send(bot, 11, "<p>x</p>", fallback=lambda: "photo", db={})
    raise AssertionError("403 мусить іти нагору — людина заблокувала бота")
except TgErr:
    pass
mode["fail"] = None
n = len(calls)
assert rich.send(bot, 11, "<p>x</p>", fallback=lambda: "photo", db={"rich_off": True}) == ("fallback", "photo")
assert len(calls) == n, "вимкнено — rich навіть не пробуємо"

assert rich.bar(8, 16) == "▰▰▰▰▱▱▱▱" and rich.bar(0, 0) == "▱" * 8 and rich.bar(300, 225) == "▰" * 8
t = rich.table(["A"], [["1", "2"]], caption="C", align={1: "right"})
assert t.startswith("<table bordered striped compact><caption>C</caption><tr><th>A</th></tr>") and '<td align="right">2</td>' in t

data = {"name": "<Ari&>", "clan": "Family", "period": "10.11–16.11", "battles": 30, "wr": "60%", "tr_delta": 45,
        "cl": 2300, "last": [1, -1, 0],
        "cw": {"decks": 16, "fame": 3200, "per_deck": 200.0, "clan_avg": 170.0, "place": 3, "of": 49,
               "place_delta": 2, "streak": 4, "low": 150, "high": 175, "colosseum": False, "need_up": 120},
        "rating": {"place": 5, "of": 49, "analytics": 187.5, "weeks": 5, "move": 1,
                   "above": {"name": "Bil<11>", "analytics": 190.1}, "need": 205},
        "trend": {"values": [170.0, 180.0, 200.0], "verdict": "ЗРОСТАННЯ", "sub": "+20 до свого середнього"},
        "best": {"ids": list(range(26000000, 26000008)), "evo": [], "n": 8, "w": 6, "pct": 75, "war": True,
                 "elixir": 3.4},
        "goal": "16 колод по 205+ слави → місце 4"}
h = wc.rich_html(data, "uk", deck_img="https://x.test/share/wd_a.png")
assert "&lt;Ari&amp;&gt;" in h and "<Ari&>" not in h and "Bil&lt;11&gt;" in h, "ніки екрануються"
assert h.count("<table") == 4 and "16/16" in h and "<b>3</b> з 49 ▲2" in h and "треба 205+ за колоду" in h
assert '<img src="https://x.test/share/wd_a.png"/>' in h and "link.clashroyale.com/deck" in h
assert "🟩🟥⬜" in h and "<blockquote>🎯 <b>Ціль:</b> 16 колод по 205+ слави → місце 4</blockquote>" in h
h0 = wc.rich_html(dict(data, cw=None, rating=None, trend=None, best=None, battles=0), "en")
assert "No war for you last week" in h0 and "<table" not in h0
src = open(os.path.join(ROOT, "clan_bot", "weekly_digest.py"), encoding="utf-8").read()
assert "rich.send(bot, uid, wc.rich_html(data, lang, deck_url), reply_markup=kb, fallback=_photo, db=db)" in src
# Нагадування КВ і захисту (dm_reminders) — rich з tg-time, запасний текст той самий
from clan_bot import dm_reminders as dr  # noqa: E402

dr.cw_day_end_local_hm = lambda conf, tag: (12, 30)
dr.format_cw_time_left = lambda conf, tag, lang: "3 год"
import clan_bot.cw_rollover as _cr  # noqa: E402

_cr.cw_time_left_minutes = lambda conf, tag=None, now_local=None: 180
conf = {"name": "Fam<ily>", "tag": "AAA"}
h1 = dr.build_cw_reminder_rich([{"tag": "P1", "name": "Ari", "used": 1}], conf, "AAA", "uk")
assert "<b>1/4</b> ▰▱▱▱" in h1 and 'format="t">12:30</tg-time>' in h1 and "Fam&lt;ily&gt;" in h1 and "/причина" in h1
h2 = dr.build_cw_reminder_rich([{"tag": "P1", "name": "A", "used": 1}, {"tag": "P2", "name": "B", "used": 0}],
                               conf, "AAA", "uk")
assert h2.count("<tr>") == 3 and "Бот спитає, для якого акаунта" in h2
h3 = dr.build_defense_reminder_rich(3, {"name": "Ari"}, conf, "AAA", "uk")
assert "<b>№3</b>" in h3 and "Приклад захисту" in h3
dsrc = open(os.path.join(ROOT, "clan_bot", "dm_reminders.py"), encoding="utf-8").read()
assert dsrc.count("rich_html=build_") == 4, "КВ (клан і особисте) + захист (клан і особисте)"

# «Твій сезон» (season_personal) — картинка + таблиці
from clan_bot import season_personal as sp  # noqa: E402

d = {"season": 130, "name": "Ari", "clan": "Fam", "fame": 12000, "decks": 60, "full": 64, "fpd": 200,
     "median_fpd": 170, "place": 2, "of": 49, "pct": 90, "bot_n": 300, "growth": 120, "streak": 12,
     "prev_fame": 11238, "prev_weeks": 4, "diff": 912,
     "weeks": [(1, 3000, 16, False), (2, 3200, 16, False), (5, 2800, 12, True)],
     "decks_list": [{"name": "Hog <Rider>", "wins": 5, "decided": 8}], "awards": [("mvp", "MVP", "MVP")]}
h = sp.rich_html(d, "uk", "https://x.test/share/sp_a.png")
assert '<img src="https://x.test/share/sp_a.png"/>' in h and "<b>60/64</b>" in h and "🏛 колізей" in h
assert "Hog &lt;Rider&gt;" in h and "<b>MVP</b>!" in h and "<blockquote>💡" in h
assert "11 238 · 4 тиж. → +912" in h and "за тиждень" not in h, "минулий сезон — цілими числами"
h = sp.rich_html(d, "uk", None, "https://x.test/share/spd_a.png")
assert '<img src="https://x.test/share/spd_a.png"/>' in h and "Hog &lt;Rider&gt;" not in h, "колоди картинкою"
assert sp._prev_txt(dict(d, diff=None, prev_weeks=5), True) == "11 238 · 5 тиж."
print("rich: ok")
