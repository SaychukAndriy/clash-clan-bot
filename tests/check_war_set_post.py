"""🎯 «Твій сет на війну» у середу (clan_bot/war_set_post.py), 27.09.2026.

Стережемо:
- лише ті, хто ввімкнув тижневий підсумок; не заблоковані; не клани на паузі; середа 13:00–14:00;
- удруге того ж дня — ні;
- назва колоди — як у застосунку (дві найдорожчі картки), ціна колод і найдешевшого сету;
- готова колода — «✅ уже готова», а не «💰 0»;
- кнопка веде в «Колоди → Мета КВ → 🎯 мій сет» (startapp …_decks_MY).
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w"))

from clan_bot import war_set_post as wsp  # noqa: E402
from clan_bot import weekly_digest as wd  # noqa: E402

KYIV = timezone(timedelta(hours=3))
tz_fn = lambda name: KYIV  # noqa: E731
db = {
    "clans": {"AAA": {"name": "А", "timezone": "Europe/Kyiv", "main_chat_id": -101},
              "PZZ": {"name": "Пауза", "timezone": "Europe/Kyiv", "paused": {"reason": "abuse"}}},
    "players": {"P1": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 11, "name": "Андрій"},
                "P3": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 13, "name": "Блок"},
                "P5": {"in_clan": True, "clan_tag": "PZZ", "telegram_user_id": 15, "name": "Пауза"},
                "P6": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 16, "name": "Без згоди"}},
    "dm_unreachable": {"13": {"reason": "blocked"}},
}
for uid in (11, 13, 15):
    wd.set_enabled(db, uid, True)

wed13 = datetime(2026, 9, 23, 10, 0, tzinfo=timezone.utc)   # 13:00 Київ, середа
# з 08.10.2026 — усім прив'язаним (і без підписки), крім недосяжних, клану на паузі й тих, хто вимкнув собі
assert [u for u, _a, _k in wsp.due_users(db, wed13, tz_fn)] == [11, 16], wsp.due_users(db, wed13, tz_fn)
wsp.set_off(db, 16)
assert [u for u, _a, _k in wsp.due_users(db, wed13, tz_fn)] == [11], "«🔕 Не надсилати план»"
wsp.set_off(db, 16, False)
db["clans"]["AAA"]["war_plan_post"] = False
assert not wsp.due_users(db, wed13, tz_fn), "перемикач клану вимкнено"
db["clans"]["AAA"].pop("war_plan_post")
db["dm_unreachable"]["16"] = {"reason": "never_started"}
assert [u for u, _a, _k in wsp.due_users(db, wed13, tz_fn)] == [11], "не відкривав приват — не пишемо"
assert not wsp.due_users(db, wed13 - timedelta(minutes=1), tz_fn)
assert not wsp.due_users(db, wed13 + timedelta(minutes=60), tz_fn), "вікно — година"
assert not wsp.due_users(db, wed13 + timedelta(days=1), tz_fn), "четвер — ні"
db[wsp.FIRED] = {"11|2026-09-23|warset": True}
assert not wsp.due_users(db, wed13, tz_fn), "удруге того ж дня — ні"

catalog = {"1": ["Golem", 8], "2": ["Night Witch", 4], "3": ["Zap", 2], "9": ["Mirror", None]}
assert wsp.deck_name({"ids": [3, 1, 9, 2]}, catalog) == "Golem + Night Witch", "дві найдорожчі"
arch = [{"ids": [1, 2, 3, 9]}, {"ids": [3, 9, 2, 1]}]
plan = {"target": 14, "decks": [{"i": 0, "gold": 0, "cards": 0}, {"i": 1, "gold": 45000, "cards": 1320}],
        "sets": [{"decks": [0, 1], "gold": 45000, "cards": 1320}]}
text = wsp.message("Андрій", plan, arch, catalog, "uk")
assert "🎯 <b>Твій сет на війну</b> · Андрій" in text and "до 14 рівня" in text
assert "1. <b>Golem + Night Witch</b> — ✅ уже готова" in text, text
assert "💰 45 000 · 🃏 1 320" in text and "Найдешевший сет" in text
assert wsp.message("x", {"decks": []}, arch, catalog, "uk") is None, "нічого порадити — не пишемо"
kb = wsp.keyboard("uk", -1001, "prostir_bot")
assert kb.to_dict()["inline_keyboard"][0][0]["url"].endswith("_decks_MY"), kb.to_dict()
html = open(os.path.join(ROOT, "miniapp/static/index.html"), encoding="utf-8").read()
assert "wantPlayer === 'MY'" in html and "dkMetaBy = 'mine'" in html, "посилання відкриває «мій сет»"
assert "war_set_post.run_due(bot, db, save_db, now_utc)" in open(os.path.join(ROOT, "clan_bot/scheduler.py"),
                                                                 encoding="utf-8").read()
print("сет на війну: ok")
