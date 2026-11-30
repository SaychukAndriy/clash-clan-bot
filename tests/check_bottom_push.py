"""⚠️ «Нижня десятка КВ» у приват (clan_bot/bottom_push.py, 02.10.2026, варіант 1).

Стережемо:
- беремо останні 10 місць рейтингу; з причиною, новачків (<2 тижнів), неприв'язаних і тих, хто заблокував
  бота, пропускаємо — і місця іншими НЕ добираємо («48 з 50» мусить бути правдою);
- у тексті місце, слава на колоду проти клану, 3 сети мети, 3 під акаунт, гайд; кнопки;
- середа 14:00–15:00 за часом клану, перемикач клану, раз на день.
"""
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

apihelper._make_request = lambda *a, **k: {"message_id": 1, "date": 0, "chat": {"id": 1, "type": "private"}}

from clan_bot import bottom_push as bp  # noqa: E402
from clan_bot import handlers_commands as hc  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

hc.MINIAPP_URL = "https://app.example"

rows = [{"tag": f"T{i}", "name": f"P{i}", "weeks_played": 5, "analytics": 220 - i * 2, "total_sum": 1}
        for i in range(1, 51)]
rows[47]["weeks_played"] = 1                    # T48 — новачок
excused = {"T45"}
got = bp.pick_bottom(rows, excused=lambda t: t in excused)
assert [r["tag"] for _p, _t, r in got] == ["T41", "T42", "T43", "T44", "T46", "T47", "T49", "T50"], got
assert got[-1][:2] == (50, 50) and got[0][:2] == (41, 50)
assert bp.pick_bottom(rows[:5]) and len(bp.pick_bottom(rows[:5])) == 5, "менший клан — усі в «нижній десятці»"
assert bp.clan_average([{"analytics": 100, "weeks_played": 1}, {"analytics": 200, "weeks_played": 2},
                        {"analytics": 0, "weeks_played": 0}]) == 150.0

cat = {str(i): [f"C{i}", i % 9] for i in range(1, 40)}
arch = [{"ids": list(range(k * 8 + 1, k * 8 + 9))} for k in range(4)]
meta = [{"decks": [{"ids": a["ids"]} for a in arch], "power": 98 - n} for n in range(3)]
plan = {"target": 15, "sets": [{"decks": [0, 1, 2, 3], "gold": 0, "cards": 0},
                               {"decks": [0, 1, 2, 3], "gold": 120000, "cards": 300}]}
t = bp.message("Нік<x>", 48, 50, 120.5, 172.3, meta, plan, arch, cat, "uk")
assert "Твоє місце в КВ: 48 з 50</b> · Нік&lt;x&gt;" in t, t
assert "слава на колоду <b>120.5</b>, а в середньому по клану — 172.3" in t
assert "Наполегливо просимо переглянути свої колоди КВ" in t
assert t.count("— сила 9") == 3 and "3 сети під твій акаунт" in t and "✅ уже готовий" in t and "💰 120 000" in t
assert "Як цим користуватися" in t and "/причина" in t
assert len(t) < 4096
kb = [b["text"] for r in bp.keyboard("uk", -100123, "bot", "T50").to_dict()["inline_keyboard"] for b in r]
assert kb == ["🎯 Мій сет", "🌍 Мета КВ", "📖 Гайд: КВ-сети", "👤 Мій профіль"], kb
urls = [b.get("url") for r in bp.keyboard("uk", -100123, "bot", "T50").to_dict()["inline_keyboard"] for b in r]
assert urls[2] == "https://t.me/bot?startapp=g_guide_decks-warsets", urls

# --- коли й кому -------------------------------------------------------------------------------------------
from zoneinfo import ZoneInfo  # noqa: E402

db["clans"] = {"AAA": {"tag": "AAA", "timezone": "Europe/Kyiv", "main_chat_id": -100123}}
tz = lambda name: ZoneInfo(name)  # noqa: E731
wed_14 = datetime(2026, 10, 7, 11, 30, tzinfo=timezone.utc)      # 14:30 Київ, середа
assert [c[0] for c in bp.due_clans(db, wed_14, tz)] == ["AAA"]
assert not bp.due_clans(db, datetime(2026, 10, 7, 9, 30, tzinfo=timezone.utc), tz), "12:30 — ще рано"
assert not bp.due_clans(db, datetime(2026, 10, 8, 11, 30, tzinfo=timezone.utc), tz), "четвер — ні"
db["clans"]["AAA"]["settings"] = {"bottom_push": False}
db["clans"]["AAA"]["bottom_push"] = False
assert not bp.due_clans(db, wed_14, tz), "перемикач вимкнено"
db["clans"]["AAA"].pop("settings")
db["clans"]["AAA"].pop("bottom_push")

# --- розсилка: кому пішло -----------------------------------------------------------------------------------
db["players"] = {f"T{i}": {"name": f"P{i}", "telegram_user_id": 1000 + i} for i in range(41, 51)}
db["players"]["T49"]["telegram_user_id"] = None                   # не прив'язаний
db["dm_unreachable"] = {"1046": {"reason": "blocked"}}            # T46 заблокував бота
sent = []


class Bot:
    def send_message(self, uid, text, **k):
        sent.append((uid, text))


import clan_bot.cw_excuse as ce  # noqa: E402

ce.get_cw_excuse = lambda t: {"r": 1} if t in excused else None
n = bp.send_clan(Bot(), db, "AAA", db["clans"]["AAA"], lambda c: (rows, {}), lambda t: None, "bot",
                 meta=(meta, arch, [], cat))
assert sorted(u for u, _ in sent) == [1041, 1042, 1043, 1044, 1047, 1050], sent
assert n == 6 and "41 з 50" in dict(sent)[1041]
assert "3 сети під твій акаунт" not in dict(sent)[1041], "профілю немає — блоку під акаунт теж"

saves = []
db[bp.FIRED] = {}
bp.send_clan = lambda *a, **k: 0
assert bp.run_due(Bot(), db, lambda d: saves.append(1), now_utc=wed_14, tz_fn=tz, background=False) == 1
assert bp.run_due(Bot(), db, lambda d: saves.append(1), now_utc=wed_14, tz_fn=tz, background=False) == 0, "раз на день"
src = open(os.path.join(ROOT, "clan_bot", "scheduler.py"), encoding="utf-8").read()
assert "bottom_push.run_due(bot, db, save_db, now_utc)" in src
print("нижня десятка КВ: ok")
