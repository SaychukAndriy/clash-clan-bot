"""Особиста аналітика КВ у тижневих повідомленнях (clan_bot/war_insights.py, 02.10.2026).

Стережемо: тренд за тижні (від старого до свіжого), оцінку за межами клану, пропущене й «вартість»,
рекорд, ОДНУ пораду (у середу — інша, бо сет у тому ж повідомленні), розбір своїх КВ-колод,
кнопки «Мій профіль» і «КВ-колоди» в понеділок, «Мій профіль» у середу.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import war_insights as wi  # noqa: E402

THR = (150, 175)


def row(d, f, clan=170.0, others=((16, 2600), (10, 1500))):
    pl = [{"t": "ME", "d": d, "f": f}] + [{"t": f"O{i}", "d": a, "f": b} for i, (a, b) in enumerate(others)]
    return {"players": pl, "fame_per_deck": clan}


rows = [row(12, 2350), row(16, 2600), row(16, 2500), {"players": None}, row(14, 2100), row(16, 2400)]
weeks = wi.player_weeks(rows, "ME")
assert len(weeks) == 5 and round(weeks[0][0], 1) == 195.8, weeks

t = wi.trend_lines(weeks, THR, "uk")
assert t[0].startswith("📈 Слава на колоду за 5 тиж.: 150 → 150 → 156 → 162 → 196"), t
assert t[1] == "Середнє 161.5 — 🟡 нормальний показник", t
assert "🏅" in t[2], "свіжий тиждень — найкращий із п'яти"
assert wi.trend_lines(weeks[:1], THR, "uk") == [], "з одного тижня тренду немає"

m = wi.missed_line(weeks, "uk")
assert m.startswith("🕳 Пропущено 4 колоди —") and "≈780" in m, m
assert wi.missed_line(wi.player_weeks([row(16, 3000)], "ME"), "uk") is None

assert "4/4 щодня" in wi.advice(wi.player_weeks([row(8, 1600)], "ME"), THR, "uk")
low = wi.player_weeks([row(16, 2200)], "ME")                       # 137.5 — нижче межі
assert "У середу бот підбере" in wi.advice(low, THR, "uk")
assert "нижче сет із мети" in wi.advice(low, THR, "uk", wednesday=True)
assert "тягнеш клан" in wi.advice(wi.player_weeks([row(16, 3200)], "ME"), THR, "uk")
assert "16/16" in wi.advice(weeks, THR, "uk")

lw = wi.last_week_line(rows, "ME", "uk")
assert lw == "📊 Минулий тиждень: 12/16 · 195.8 на колоду — вище за клан (170) · місце 2 з 3", lw

cat = {"1": ["Hog Rider", 4], "2": ["Fireball", 4], "3": ["Log", 2], "4": ["Golem", 8], "5": ["Night Witch", 4]}
rev = wi.deck_review_lines([{"ids": [1, 2, 3], "wins": 1, "decided": 5},
                            {"ids": [4, 5], "wins": 4, "decided": 5},
                            {"ids": [3], "wins": 0, "decided": 0}], cat, "uk")
assert rev[0] == "🃏 Твої КВ-колоди в останніх боях:", rev
assert any("Golem + Night Witch — 4 з 5 (80%) ✅ тягне" in x for x in rev), rev
assert any("Hog Rider + Fireball — 1 з 5 (20%) ⚠️ варто замінити" in x for x in rev), rev
assert len(rev) == 3, "колоду без вирішених боїв не судимо"

# --- кнопки ---------------------------------------------------------------------------------------------
from clan_bot import handlers_commands as hc  # noqa: E402

hc.MINIAPP_URL = "https://app.example"
import clan_bot.handlers_commands  # noqa: E402,F401
from clan_bot import war_set_post, weekly_digest  # noqa: E402

btn = [b["text"] for r in weekly_digest.keyboard("uk", None, -100, "ME").to_dict()["inline_keyboard"] for b in r]
assert btn == ["👤 Мій профіль", "🃏 КВ-колоди", "🔕 Вимкнути"], btn
btn = [b["text"] for r in war_set_post.keyboard("uk", -100, "bot", "ME").to_dict()["inline_keyboard"] for b in r]
assert btn == ["🎯 Відкрити мій сет", "👤 Мій профіль"], btn
print("особиста аналітика КВ: ok")
assert wi._decks_uk(1) == "1 колоду" and wi._decks_uk(5) == "5 колод" and wi._decks_uk(12) == "12 колод" and wi._decks_uk(3) == "3 колоди"
assert ", яких не дістав клан" in wi.missed_line(wi.player_weeks([row(4, 700)], "ME"), "uk")
assert "≈2 100 слави, яких" in wi.missed_line(wi.player_weeks([row(4, 700)], "ME"), "uk")
assert weekly_digest._battles_uk(3) == "3 бої" and weekly_digest._battles_uk(15) == "15 боїв" and weekly_digest._battles_uk(21) == "21 бій"
print("числа й відмінки: ok")
