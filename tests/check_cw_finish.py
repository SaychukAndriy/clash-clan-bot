"""Клан фінішував раніше за 4-й день (clan_bot/cw_finish.py), 30.09.2026.

Стережемо:
- фініш = лодка ≥10 000 у бойовий день; за скільки днів = бойовий день гри − 1; раз на тиждень;
- тренування й колізей фінішу не дають;
- до кінця тижня бот мовчить: автоперевірка, нагадування в приват, ручний /check;
- дні після фінішу не пропуски, вогник не рухається; у /cw_stats — «ФІНІШ» і свій клан підсвічено;
- привітання — лише коли фінішували раніше за 4-й день.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import cw_finish as cf  # noqa: E402

norm = lambda t: str(t or "").lstrip("#").upper()  # noqa: E731


def race(boat, ptype="warDay", pi=27, section=3):
    return {"periodType": ptype, "periodIndex": pi, "sectionIndex": section,
            "clans": [{"tag": "#FU", "fame": boat}, {"tag": "#XX", "fame": 10000}]}


db = {}
T = 2_000_000
assert cf.observe(db, "FU", race(9152), 4, norm, T) is None, "ще не фініш"
assert cf.observe(db, "FU", race(10000, "training"), None, norm, T) is None
assert cf.observe(db, "FU", race(128900, "colosseum"), 4, norm, T) is None, "у колізеї лодки немає"
rec = cf.observe(db, "FU", race(10000), 4, norm, T)
assert rec and rec["day"] == 3 and rec["section"] == 3, rec
assert cf.observe(db, "FU", race(10000), 4, norm, T + 60) is None, "раз на тиждень"
assert cf.quiet_now(db, "FU", T + 3600) and not cf.quiet_now(db, "FU", T + cf.DAY_SEC + 1)
assert cf.day_after_finish(db, "FU", 3, 4) and not cf.day_after_finish(db, "FU", 3, 3)
assert not cf.day_after_finish(db, "FU", 2, 4), "інший тиждень — не чіпаємо"
assert cf.observe(db, "FU", race(10000, pi=34, section=4), 4, norm, T + 7 * cf.DAY_SEC)["section"] == 4, \
    "новий тиждень — новий фініш"

uk = cf.congrats_text("Family <Ukraine>", 3)
assert "3 дні" in uk and "&lt;Ukraine&gt;" in uk and "не тегатиме" in uk
assert "3 days" in cf.congrats_text("X", 3, "en")

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
sc = src("clan_bot/scheduler.py")
assert sc.count("cw_finish.quiet_now(db,") == 2, "автоперевірка і приват"
sy = src("clan_bot/sync_cw.py")
assert "cw_finish.observe(db, norm, race_data, cw_race_day_by_game_clock(race_data), normalize_tag)" in sy
assert "int(fin.get(\"day\") or 4) >= 4" in sy, "привітання лише за раннього фінішу"
assert sy.count("cw_finish.day_after_finish(db, norm,") == 3, "вогник у знімку, вогник у кінці дня, звіт пропусків"
assert 'cell_text[k][5] = "ФІНІШ"' in sy and "focus_rows" in sy
assert "✓ точно — за справжнім кінцем дня гри" in sy and "⏳ за автознімком" in sy
hc = src("clan_bot/handlers_commands.py")
assert "fin = cw_finish.current(db, normalize_tag(clan_tag or \"\"))" in hc and hc.count("focus_tag=clan_tag") == 1
print("фініш клану: ok")
