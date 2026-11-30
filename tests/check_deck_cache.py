"""Кеш «колод за сьогодні»: не забуває тих, хто вийшов, і не морозить четвірки.

Відтворюємо збій, який побачив користувач: у списку всі з 0/4, а підсумок
показує 200/200. Причина була в max() — значення, раз потрапивши в кеш, уже не
могло зменшитись, тож вчорашні четвірки жили весь наступний день.
"""
import ast
import io
import sys

SRC = "clan_bot/sync_cw.py"
FUNCS = {"_cw_update_today_played_cache", "_cw_today_decks_total_for_check"}

tree = ast.parse(io.open(SRC, encoding="utf-8").read())
nodes = [n for n in tree.body
         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in FUNCS]
assert {n.name for n in nodes} == FUNCS, {n.name for n in nodes}

db = {}
calls = {"persist": 0, "save": 0}

ns = {
    "db": db,
    "MAX_CW_DECKS": 200,
    "normalize_tag": lambda t: str(t or "").upper().lstrip("#"),
    "_resolve_cw_season_id": lambda rd, clan_tag=None: rd.get("seasonId"),
    "_cw_race_day_1based_from_race_data": lambda rd, clan_tag=None: rd.get("_day"),
    "_cw_race_tracker_key": lambda sid, si: f"{sid if sid is not None else 'unk'}_{int(si or 0)}",
    "_cw_tracker_matches_race": lambda dbt, rk: str(dbt.get("race_key") or "") == rk,
    "touch_clan_persist_field": lambda *a, **k: calls.__setitem__("persist", calls["persist"] + 1),
    "save_db": lambda *a, **k: calls.__setitem__("save", calls["save"] + 1),
    # Поправка з тижневого лічильника (cw_today.py) перевіряється окремо, у
    # check_cw_today.py; тут у даних гонки немає periodIndex, тож вона й так порожня.
    "_cw_week_today": lambda *a, **k: {},
    "_cw_log_today_mismatch": lambda *a, **k: None,
}
exec(compile(ast.Module(nodes, []), "extracted", "exec"), ns)
update = ns["_cw_update_today_played_cache"]
total = ns["_cw_today_decks_total_for_check"]

TAG = "AAA"


def race(day, players, season=135, section=3):
    """players: {тег: колод сьогодні}"""
    rd = {"seasonId": season, "sectionIndex": section, "_day": day}
    clan = {"tag": TAG, "participants": [
        {"tag": t, "decksUsedToday": v} for t, v in players.items()
    ]}
    return rd, clan


roster = {f"P{i}": 4 for i in range(50)}

# --- День 2: усі відіграли по 4. Підсумок повний і це правда. --------------
rd, clan = race(2, roster)
assert total(TAG, rd, clan) == 200, total(TAG, rd, clan)

# --- Той самий день, гра вже обнулила лічильник (наш день ще не змінився) --
# Саме тут ламалось: max() лишав учорашні четвірки, і клан бачив 200/200 при
# всіх нулях у списку.
rd, clan = race(2, {t: 0 for t in roster})
got = total(TAG, rd, clan)
assert got == 0, f"кеш заморозив учорашні колоди: {got}/200"

# --- День 3: свіжий день, троє встигли відіграти ---------------------------
rd, clan = race(3, {**{t: 0 for t in roster}, "P0": 4, "P1": 4, "P2": 2})
assert total(TAG, rd, clan) == 10, total(TAG, rd, clan)

# --- Той, хто відіграв і ВИЙШОВ, не має зникати з підсумку ----------------
# Це та сама причина, заради якої кеш і заводили: «196/200» замість 200.
gone = {t: v for t, v in {"P0": 4, "P1": 4, "P2": 2}.items() if t != "P0"}
rd, clan = race(3, {**{t: 0 for t in roster if t != "P0"}, **gone})
got = total(TAG, rd, clan)
assert got == 10, f"колоди гравця, що вийшов, загубились: {got}"

# --- Новий день чистить кеш разом із тими, хто вийшов ---------------------
rd, clan = race(4, {t: 0 for t in roster if t != "P0"})
assert total(TAG, rd, clan) == 0, total(TAG, rd, clan)

# --- Інша гонка теж чистить -----------------------------------------------
rd, clan = race(1, {"P0": 4}, section=4)
assert total(TAG, rd, clan) == 4

# --- Підсумок не перевищує стелі, навіть якщо в гонці півтори сотні тегів --
many = {f"X{i}": 4 for i in range(150)}
rd, clan = race(2, many)
assert total(TAG, rd, clan) == 200, total(TAG, rd, clan)

print("кеш колод: усі перевірки пройдено")
