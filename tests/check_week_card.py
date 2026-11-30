"""📬 «Тиждень гравця» і 🎯 «План на війну» (07.10.2026, поки тестом /test_week і /test_plan).

Стережемо: місце, рух у клані й «скільки до наступного» з архіву тижня; вердикт тренду; «проти чого програєш»
замість однакових 100%; ціль у цифрах; картинки малюються (і без спрайта, і англійською); 4 кнопки «📋 Колода»
копіюють колоду в гру; нижній десятці — рядок «ти N з M» і /причина; команди лише власнику й лише собі.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import report_test as rt, war_plan as wp, week_card as wc  # noqa: E402

THR = (150.0, 175.0)


def week(players, fpd=160.0, colo=False):
    return {"players": [{"t": t, "d": d, "f": f} for t, d, f in players], "fame_per_deck": fpd, "is_colosseum": colo}


rows = [week([("A", 16, 3200), ("ME", 12, 2400), ("C", 16, 2000)]),
        week([("C", 16, 3000), ("A", 16, 2900), ("ME", 16, 2000)])]
cw = wc.cw_part(rows, "ME", THR, streak=7)
assert cw["place"] == 2 and cw["of"] == 3 and cw["place_delta"] == 1 and cw["need_up"] == 801, cw
assert cw["per_deck"] == 200 and cw["streak"] == 7
assert wc.cw_part(rows, "NOPE", THR) is None and wc.cw_part([], "ME", THR) is None

tr = wc.trend_part([(200, 12, 2400, 160, False), (170, 16, 0, 0, False), (165, 16, 0, 0, False)], THR, "uk")
assert tr["verdict"] == "ЗРОСТАННЯ" and tr["values"] == [165, 170, 200], tr
assert wc.trend_part([(120, 16, 0, 0, False), (130, 16, 0, 0, False)], THR, "uk")["verdict"] == "ЗОНА РИЗИКУ"
assert wc.trend_part([(150, 16, 0, 0, False), (190, 16, 0, 0, False)], THR, "en")["verdict"] == "DROPPING"
assert wc.trend_part([], THR, "uk") is None

# рейтинг — той самий, що /rating; приклад Aristochka 07.10.2026: 11 місце, 183.9, сусід згори 184.375
RROWS = [{"tag": f"X{i}", "name": f"P{i}", "analytics": 200 - i, "total_sum": 16000, "weeks_played": 5} for i in range(9)]
RROWS += [{"tag": "A", "name": "Misanthr8pe", "analytics": 184.375, "total_sum": 14750, "weeks_played": 5},
          {"tag": "ME", "name": "Aristochka", "analytics": 11400 / 62, "total_sum": 11400, "weeks_played": 5}]
WEEKS = [(208.3, 12, 2500, 164, True), (175, 16, 2800, 0, False), (189.3, 14, 2650, 0, False),
         (165.6, 16, 2650, 0, False), (181.25, 16, 2900, 0, False)]
rt_ = wc.rating_part(RROWS, "ME", WEEKS)
assert rt_["place"] == 11 and rt_["of"] == 11 and round(rt_["analytics"], 1) == 183.9 and rt_["need"] == 185, rt_
assert wc.rating_part(RROWS, "NOPE", WEEKS) is None
assert wc.rating_part([dict(RROWS[0], tag="ME")], "ME", WEEKS)["need"] is None, "перший — сусіда згори немає"
goal = wc.goal_part(cw, "uk", rt_)[0]
assert goal == "16 колод по 185+ слави → місце 10", goal
assert wc.goal_part(cw, "uk", dict(rt_, place=1))[0] == "Утримай 1-ше місце в клані"
assert wc.goal_part(cw, "uk", dict(rt_, analytics=140))[0] == "16 колод по 151+ слави — вихід із зони ризику"
assert wc.goal_part(cw, "uk", dict(rt_, need=None))[0].startswith("Усі 16 колод")
assert wc.goal_part(None, "uk")[0] == "Зіграй усі 16 колод КВ"
assert len(wc.goal_part(cw, "en", rt_)[0]) < 50 and "place 10" in wc.goal_part(cw, "en", rt_)[0]

# КВ-колоди за 28 днів з архіву matchups: (час, тег, наша колода, їхня, перемога)
DK = [list(range(1, 9)), list(range(9, 17)), list(range(17, 25)), list(range(30, 38))]
MREC = {"decks": DK, "b": {f"k{i}": (i, "ME", i % 2, 3, 1 if i < 5 else 0) for i in range(8)}}
MREC["b"]["x"] = (99, "OTHER", 2, 3, 1)
MREC["b"]["y"] = (98, "ME", 2, 3, 0)
war = wc.war_decks(MREC, "ME", [{"ids": list(range(8, 0, -1)), "evo": [[1, 1]]}])
assert [(d["decided"], d["wins"]) for d in war] == [(4, 3), (4, 2), (1, 0)], war
assert war[0]["evo"] == [[1, 1]], "еволюції — зі знімка «Наших» для тієї самої вісімки"
best = wc.best_war_deck(war)
assert best["war"] and best["n"] == 4 and best["pct"] == 75 and best["ids"] == DK[0], best
assert wc.best_war_deck([{"ids": DK[0], "evo": [], "decided": 2, "wins": 2}]) is None, "менше 3 боїв — не найкраща"
assert wc.best_war_deck([{"ids": DK[0], "evo": [], "decided": 5, "wins": 0}]) is None, "без перемог — не найкраща"
assert wc.war_decks({}, "ME") == [] and wc.war_decks(None, "ME") == []

CAT = {str(i): [f"Card{i}", 3, "common", 1] for i in range(1, 40)}
one = list(range(1, 9))
battles = [{"kind": "ladder", "ids": one, "res": 1, "oids": list(range(20, 28))} for _ in range(4)]
battles += [{"kind": "ladder", "ids": one, "res": -1, "oids": list(range(20, 28))}]
title, usage = wc.usage_part(battles, CAT, "uk")
assert title == "ПРОТИ ЧОГО ПРОГРАЄШ" and usage[0][2] == 100, (title, usage)
battles[0]["ids"] = list(range(10, 18))
title, usage = wc.usage_part(battles, CAT, "uk")
assert title == "ЧАСТІШЕ ЗА ВСЕ В КОЛОДАХ" and usage[0][2] == 80, usage

data = {"tag": "ME", "name": "Гравець ❤️", "clan": "Family Ukraine", "main_chat_id": None, "period": "30.09–07.10",
        "battles": 45, "wr": 71, "tr_delta": -20, "cl": 2178, "cw": cw, "trend": tr, "last": [1, -1, 0] * 5,
        "usage_title": title, "usage": usage, "best": {"ids": one, "evo": [], "n": 4, "w": 3, "d": 0, "pct": 75,
                                                       "elixir": 3.5},
        "goal": goal, "rating": rt_}
for lang in ("uk", "en"):
    assert wc.render(data, lang).startswith(b"\x89PNG")
    assert wc.render(dict(data, cw=None, trend=None, best=None, last=[]), lang).startswith(b"\x89PNG")
    assert wc.render(dict(data, rating=None), lang).startswith(b"\x89PNG")
cap = wc.caption(data, "uk")
assert "📬 <b>Тиждень гравця</b> · Гравець ❤️ · 30.09–07.10" in cap and "🎯 Ціль: 16 колод по 185+" in cap, cap
assert "200 слави за колоду" in cap and "у середньому в клані" not in cap, "дужки з середнім клану прибрано"
assert "Рейтинг клану: 11 з 11 · показник 183.9 за 5" in cap, cap
import clan_bot.handlers_commands as _hc  # noqa: E402

_hc.build_startapp_param = lambda chat, tab, extra: f"x_{tab}_{extra}"
kb = wc.keyboard(dict(data, main_chat_id=-100123), "uk", bot_username="bot").to_dict()["inline_keyboard"]
assert kb[0][0]["text"] == "🌍 Топові КВ-сети" and kb[0][0]["url"].endswith("x_decks_M1"), kb
assert not any("link.clashroyale.com" in b.get("url", "") for row in kb for b in row), "копіювання колоди прибрано"
assert kb[-1][0]["callback_data"]
assert all("callback_data" not in b for row in wc.keyboard(data, "uk", off_button=False).to_dict()["inline_keyboard"]
           for b in row), "тест — без «🔕 Вимкнути»"

# --- План на війну ---
# теперішній сет: від найсвіжішої колоди, без спільних карток (у грі КВ-колоди не діляться картками)
WAR = [{"ids": list(range(1, 9)), "last": 10, "decided": 5, "wins": 1},
       {"ids": list(range(5, 13)), "last": 50, "decided": 3, "wins": 3},       # свіжіша, ділить 5–8 з першою
       {"ids": list(range(20, 28)), "last": 40, "decided": 2, "wins": 1},
       {"ids": list(range(30, 38)), "last": 30, "decided": 0, "wins": 0},
       {"ids": list(range(40, 48)), "last": 20, "decided": 4, "wins": 0},
       {"ids": list(range(50, 58)), "last": 5, "decided": 9, "wins": 9}]
# порядок карток як у грі: еволюція → герой/чемпіон → решта
CAT2 = dict(CAT, **{"7": ["Champ", 3, "champion", 1]})
assert wc.game_order([1, 2, 3, 4, 5, 6, 7, 8], [[5, 1], [3, 2], [8, 1]], CAT2) == [5, 3, 8, 7, 1, 2, 4, 6]
assert wc.game_order([1, 2, 3], [], CAT) == [1, 2, 3]
cur = wp.current_set(WAR)
assert [d["last"] for d in cur] == [50, 40, 30, 20], cur
assert len({c for d in cur for c in d["ids"]}) == 32, "4 колоди — 32 різні картки"
own = wp.own_rows(cur, CAT, "uk")
assert own[0]["mark"][0] == "тягне" and own[3]["mark"][0] == "варто замінити" and "без боїв 1 на 1" in own[2]["line"], own
SETS = [{"title": "T", "sub": "сила 94 · OP", "decks": [{"ids": list(range(k * 8 + 1, k * 8 + 9)), "evo": [[k * 8 + 1, 1]]}
                                                    for k in range(4)], "gold": g, "cards": c} for g, c in ((0, 0), (5000, 20))]
plan = {"tag": "ME", "name": "Гравець", "clan": "Family Ukraine", "main_chat_id": -100123, "target": 15,
        "last": {"decks": 12, "score": 183.9, "weeks": 3, "place": 2, "of": 3, "low": 150, "high": 175}, "own": own,
        "mine_sets": SETS, "top_sets": SETS, "bottom": None}
for lang in ("uk", "en"):
    assert wp.render(plan, lang).startswith(b"\x89PNG")
    assert wp.render(dict(plan, own=[], last=None, top_sets=[]), lang).startswith(b"\x89PNG")
cap = wp.caption(plan, "uk")
assert "🎯 <b>План на війну</b>" in cap and "/причина" not in cap, cap
assert "<b>Уже завтра розпочинається КВ</b>" in cap and "1️⃣ Сети під твою прокачку" in cap and "2️⃣ Найсильніші" in cap
assert "Нехай щастить на полі поєдинку!" in cap
assert "<b>Уже завтра о 12:25 розпочинається КВ</b>" in wp.caption(dict(plan, war_start="12:25"), "uk")
assert "The war starts tomorrow at 12:25" in wp.caption(dict(plan, war_start="12:25"), "en")
capb = wp.caption(dict(plan, bottom=(47, 49)), "uk")
assert "⚠️ Ти 47 з 49" in capb and "/причина" in capb and "наполегливо" not in capb.lower(), capb
kb = wp.keyboard(plan, "uk", "bot", lambda k: f"https://telegra.ph/{k}").to_dict()["inline_keyboard"]
texts = [b["text"] for row in kb for b in row]
assert texts == ["🎯 Сети під мою прокачку", "🌍 Найсильніші сети", "📖 Що таке КВ-сети", "📖 Гайд по боту"], texts
assert kb[0][0]["url"].endswith("x_decks_MY") and kb[1][0]["url"] == "https://telegra.ph/decks"
assert wp.keyboard(plan, "uk").to_dict()["inline_keyboard"] == [], "без бота й гайдів — без кнопок, але не падає"
note, nkb = wp.reminders_note("uk")
assert "не тегав тебе в чаті" in note and "сповіщення від бота" in note
assert nkb.to_dict()["inline_keyboard"][0][0]["callback_data"] == "dmp_open_cw", nkb.to_dict()
assert "notifications" in wp.reminders_note("en")[0]

# --- команди ---
assert rt.parse("/test_week") == (None, False, False)
assert rt.parse("/test_plan #2pvygp8r2 bottom en") == ("2PVYGP8R2", True, True)
assert rt.parse("/test_week VR9LPLLRG") == ("VR9LPLLRG", False, False)
hm = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
assert 'if cmd in ("/test_week", "/test_plan") and is_bot_owner(message.from_user.id):' in hm
src = open(os.path.join(ROOT, "clan_bot", "report_test.py"), encoding="utf-8").read()
assert "bot.send_photo(chat_id," in src and "send_photo(int(" not in src, "лише в чат власника"
print("тиждень гравця й план на війну: ok")

# готовність колоди кольором
_cat = {"5": ["Champ", 4, "champion", 1]}
assert wp.readiness([], [], {}, {}, {1: 1}) == "ok"
assert wp.readiness([(1, 13, 14, 100, 10)], [], {}, {}, {1: 1}) == "warn", "1 картку підкачати"
assert wp.readiness([(1,), (2,)], [], {}, {}, {}) == "warn"
assert wp.readiness([(1,), (2,), (3,)], [], {}, {}, {}) == "bad", "3+ — червона"
assert wp.readiness([], [[7, 1]], {7: 0}, {}, {}) == "warn", "бракує однієї еволюції"
assert wp.readiness([(5,)], [[7, 1]], {7: 0}, _cat, {}) == "bad", "еволюції й чемпіона — забагато"
assert wp.readiness([], [[7, 1]], {7: 1}, {}, {}) == "ok", "еволюцію відкрито"

# --- реліз 08.10.2026: середа — план підписникам о 13:00, нижній десятці о 14:00 без дублю ---
from datetime import datetime, timezone  # noqa: E402

from clan_bot import war_set_post as wsp  # noqa: E402

_db = {wsp.FIRED: {"5|2026-10-14|warset": True}}
_now = datetime(2026, 10, 14, 11, 0, tzinfo=timezone.utc)
assert wsp.got_plan_today(_db, 5, _now) and not wsp.got_plan_today(_db, 6, _now), "дубль нижній десятці — ні"
_bp = open(os.path.join(ROOT, "clan_bot", "bottom_push.py"), encoding="utf-8").read()
assert "if war_set_post.got_plan_today(db, uid):" in _bp and "bottom=(place, total)" in _bp
_wd = open(os.path.join(ROOT, "clan_bot", "weekly_digest.py"), encoding="utf-8").read()
assert "wc.collect(db, tag, history_fn, battlelog_fn, lang" in _wd and "rating_fn=rating, bot_username=username" in _wd
print("реліз розсилок: ok")

# підписник із нижньої десятки — план о 13:00 одразу з «⚠️ Ти N з M»
import clan_bot.cw_excuse as _ce  # noqa: E402

_ce.get_cw_excuse = lambda t: None
_rows = [{"tag": f"T{i}", "weeks_played": 5} for i in range(1, 51)]
assert wsp.bottom_place("T44", _rows) == (44, 50) and wsp.bottom_place("T5", _rows) is None
_rows[43]["weeks_played"] = 1
assert wsp.bottom_place("T44", _rows) is None, "новачок — без «нижньої десятки»"
assert 'bottom = bottom_place(tag, (rating(ctag) or ([], None))[0])' in open(
    os.path.join(ROOT, "clan_bot", "war_set_post.py"), encoding="utf-8").read()
print("нижня десятка о 13:00: ok")

# кнопка-перемикач: червона «🔕» ↔ зелена «🔔», решта кнопок лишається
from telebot import types as _t  # noqa: E402

_kb = _t.InlineKeyboardMarkup()
_kb.row(_t.InlineKeyboardButton("🌍 Топові КВ-сети", url="https://t.me/bot?startapp=x"))
_kb.row(_t.InlineKeyboardButton("👤 Мій профіль", web_app=_t.WebAppInfo("https://app/?tab=profile")))
_kb.row(wsp.toggle_button("wdg", False, "uk"))
assert _kb.to_dict()["inline_keyboard"][2][0].get("style") == "danger", "«Вимкнути» — червона"
_off = wsp.swap_toggle(_kb, "wdg", True, "uk").to_dict()["inline_keyboard"]
assert [r[0]["text"] for r in _off] == ["🌍 Топові КВ-сети", "👤 Мій профіль", "🔔 Надсилати звіт"], _off
assert _off[2][0]["callback_data"] == "wdg_on" and _off[2][0].get("style") == "success", "«Повернути» — зелена"
assert _off[1][0]["web_app"]["url"] == "https://app/?tab=profile" and _off[0][0]["url"].endswith("x")
_on = wsp.swap_toggle(wsp.swap_toggle(_kb, "wdg", True, "uk"), "wdg", False, "uk").to_dict()["inline_keyboard"]
assert _on[2][0]["callback_data"] == "wdg_off" and _on[2][0].get("style") == "danger"
assert wsp.swap_toggle(None, "wpl", True, "uk").to_dict()["inline_keyboard"][0][0]["callback_data"] == "wpl_on"
assert wsp.toggle_button("wpl", False, "uk").text == "🔕 Не надсилати план"
print("кнопки-перемикачі: ok")
assert wsp.toggle_button("wpl", True, "uk").text == "🔔 Надсилати план"
# ✅/❌ у кінці першого рядка підпису
_cap = wp.caption(plan, "uk", status=True)
assert _cap.splitlines()[0].endswith(" · ✅") and " · ✅" not in wp.caption(plan, "uk").splitlines()[0]
assert wsp.swap_status(_cap, True).splitlines()[0].endswith(" · ❌")
assert wsp.swap_status(wsp.swap_status(_cap, True), False) == _cap
assert wsp.swap_status("без позначки\nрядок", True) is None and wsp.swap_status(None, True) is None
assert wc.caption(data, "uk", status=True).splitlines()[0].endswith(" · ✅")
print("позначка ✅/❌: ok")

# «📤 Мій тиждень» і «🤝 Порадити бота» в профілі (08.10.2026)
_app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '@app.post("/api/profile/share_week")' in _app and 'Поділитися можна лише своїм тижнем' in _app
assert '"parse_mode": "HTML"' in _app and "?start=week" in _app
_pg = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "<button id=\"pfweek\" class=\"main\">" in _pg and "<button id=\"pfbot\">" in _pg
assert "api('/api/profile/share_week'" in _pg and "pf_share_bot_text" in _pg
print("поділитися тижнем і ботом: ok")
