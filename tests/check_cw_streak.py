"""🔥 Вогник — бойові дні КВ поспіль із 4/4 (clan_bot/cw_streak.py), 27.09.2026.

Стережемо:
- 4/4 → +1; менше → згас; /причина на цей день — заморозка (не росте й не гасне);
- той самий день удруге (два знімки, два клани альянсу) — не +2, а перерахунок від вогника ДО дня,
  з більшим «відіграно»;
- стартове значення з архіву: 4 × повні тижні 16/16 підряд від найсвіжішого + минулі дні поточного тижня;
- хто не мав грати — день пропускаємо;
- вогник доїжджає туди, де мотивує: нагадування, склад, профіль, /me.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w"))

from clan_bot import cw_streak as cs  # noqa: E402

# --- архів ------------------------------------------------------------------------------------------
assert cs.seed_from_archive([16, 16, 16, 12, 16]) == 12, "три повні тижні підряд → 12, далі розрив"
assert cs.seed_from_archive([12, 16]) == 0, "найсвіжіший неповний — з нуля"
assert cs.seed_from_archive([]) == 0

# --- один день ----------------------------------------------------------------------------------------
db = {}
assert cs.apply_day(db, "#aaa", "R1:1", 4, seed=lambda: 8) == 9, "зі стартових 8 → 9"
assert cs.apply_day(db, "AAA", "R1:2", 4) == 10
assert cs.apply_day(db, "AAA", "R1:2", 3) == 10, "той самий день удруге — береться більше «відіграно»"
assert cs.apply_day(db, "AAA", "R1:3", 2, excused=True) == 10, "причина — заморозка"
assert cs.apply_day(db, "AAA", "R1:4", 1) == 0, "пропуск без причини — згас"
assert cs.best(db, "AAA") == 10 and cs.get(db, "aaa") == 0
assert cs.apply_day(db, "AAA", "R1:4", 4) == 11, "другий знімок того ж дня виправив «1» на «4»: 10 + 1"

# --- кінець дня клану: хто мав грати, стартове з архіву й минулих днів тижня ---------------------------
db = {"clans": {"C1": {"tag": "C1"}}}
cs._archive_seed = lambda clans, tag, exclude_key=None: {"P1": 8, "P2": 0}.get(tag, 0)
import clan_bot.cw_excuse as ex  # noqa: E402

ex.get_cw_excuse = lambda tag: {"x": 1} if tag == "P3" else None
ex.cw_excuse_applies_to_battle_day = lambda rec, day, conf, clan: bool(rec)
prior = {"1": {"P1": 4, "P2": 4}, "2": {"P1": 4, "P2": 2}}
n = cs.record_day(db, "C1", {}, "R9", 3, {"P1": 4, "P2": 4, "P3": 0, "LATE": 0},
                  eligible=lambda t: t != "LATE", prior_daily=prior)
assert n == 3, n
assert cs.get(db, "P1") == 11, "8 з архіву + дні 1,2 тижня + сьогодні"
assert cs.get(db, "P2") == 1, "день 2 неповний — з нуля, сьогодні +1"
assert cs.get(db, "P3") == 0, "новий гравець із причиною — просто нуль, не мінус"
assert "LATE" not in db[cs.STORE], "не мав грати — не чіпаємо"
assert cs.label(0) == "" and cs.label(23) == "🔥 23"
assert [cs.days_uk(n) for n in (1, 2, 5, 11, 21, 23, 112)] == ["1 день", "2 дні", "5 днів", "11 днів", "21 день", "23 дні", "112 днів"]
assert cs.days_uk(23, battle=True) == "23 бойові дні" and cs.days_uk(25, battle=True) == "25 бойових днів"

# --- заповнення при старті: лише ті, кого ще немає; повторний запуск нічого не міняє ------------------
import clan_bot.sync_cw as sc  # noqa: E402

sc._cw_player_eligible_for_battle_day = lambda tag, d, p, rk, dbt, day_cur=4: True
db = {"clans": {"C1": {"tag": "C1"}},
      "players": {"P1": {"in_clan": True, "clan_tag": "C1"}, "P2": {"in_clan": True, "clan_tag": "C1"},
                  "OUT": {"in_clan": False, "clan_tag": "C1"}},
      "cw_deck_tracker": {"C1": {"race_key": "R5", "daily": {"1": {"P1": 4, "P2": 3}, "2": {"P1": 4, "P2": 4}}}},
      cs.STORE: {"P2": {"n": 50, "best": 50}}}
assert cs.backfill(db) == 1
assert cs.get(db, "P1") == 8 + 2, "архів 8 + два повні дні тижня"
assert cs.get(db, "P2") == 50, "уже був — не чіпаємо"
assert "OUT" not in db[cs.STORE]
assert cs.backfill(db) == 0 and cs.get(db, "P1") == 10, "удруге — без змін"
assert cs.apply_day(db, "P1", cs.day_key("R5", 2), 4) == 10, "знімок кінця вже врахованого дня не додає вдруге"
assert "threading.Timer(120, _cw_streak_backfill)" in open(os.path.join(ROOT, "clan_bot/scheduler.py"), encoding="utf-8").read()
assert "schedule.every(1).hours.do(_cw_streak_backfill)" in open(os.path.join(ROOT, "clan_bot/scheduler.py"),
                                                                encoding="utf-8").read(), "новий гравець — за годину"

# --- де вогник видно ---------------------------------------------------------------------------------
src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
sync = src("clan_bot/sync_cw.py")
cap = sync[sync.index("def capture_cw_end_of_day_decks("):sync.index("def _cw_format_day_miss_entries(")]
assert "cw_streak.record_day(" in cap and cap.index("cw_streak.record_day(") < cap.index("save_db(db)"), \
    "рахуємо на знімку кінця дня, до збереження"
dm = src("clan_bot/dm_reminders.py")
assert "_streak_line(row.get(\"tag\"), left, lang)" in dm, "нагадування: «не дай згаснути»"
app = src("miniapp/app.py")
assert '"streak": _cw_streak.get(db, ptag)' in app and '"streak": {"n": _cw_streak.get(db, want)' in app
html = src("miniapp/static/index.html")
assert "function pfFire(st, own)" in html and "pf_fire_zero" in html and "plr-fire" in html and ".fire-n" in html, "профіль і склад"
assert "pf_fire:" in html and html.count("pf_fire:") == 2, "обидві мови"
assert "cw_streak.get(db, found_tag)" in src("clan_bot/handlers_commands.py"), "/me"

print("вогник: ok")
