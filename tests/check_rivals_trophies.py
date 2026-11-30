"""Кубки суперника по тижнях: у журналі гонок їх немає там, де очікуєш.

Колонка показувала самі нулі. Причина: `_trophies_cell_from_standing` шукає
`clanWarTrophies`, а в `riverracelog` такого поля НЕМАЄ ЗОВСІМ — кубки лежать у
`clan.clanScore`, і це значення ДО тижня. Заміряно на живому журналі Clan Royal:

    секція 4 | clanScore 4938 | trophyChange +100  -> після тижня 5038
    секція 3 | clanScore 4943 | trophyChange   -5  -> після тижня 4938
    секція 2 | clanScore 4953 | trophyChange  -10  -> після тижня 4943

Саме ці числа показує таблиця в чаті, тож застосунок мусить давати ті самі.

Перевіряємо СПРАВЖНЮ функцію, вирізану з файла: `cw_rivals` тягне за собою
matplotlib і половину бота.
"""
import ast
import io
import sys

sys.path.insert(0, ".")

# --- справжня collect_clan_rival_week_rows, зі стабами замість сусідів --------
tree = ast.parse(io.open("clan_bot/cw_rivals.py", encoding="utf-8").read())
node = next((n for n in tree.body
             if isinstance(n, ast.FunctionDef) and n.name == "collect_clan_rival_week_rows"), None)
assert node is not None, "collect_clan_rival_week_rows не знайдено"


class Row:
    """Заміна dataclass'у: перевіряємо арифметику, а не оголошення полів."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


def _snapshot(race):
    # (name, rank, decks, medals, success) — рівно те, що чекає функція.
    out = {}
    for st in race.get("standings") or []:
        c = st.get("clan") or {}
        tag = str(c.get("tag") or "").lstrip("#")
        out[tag] = (c.get("name"), st.get("rank"), 700, 30000, True)
    return out


def _standing(race, tag):
    for st in race.get("standings") or []:
        c = st.get("clan") or {}
        if str(c.get("tag") or "").lstrip("#") == tag:
            return st
    return None


ns = {
    "_week_snapshot_from_race": _snapshot,
    "_find_standing_dict_for_tag": _standing,
    # Комірка з кубками нас тут не цікавить — саме вона й була зіпсована.
    "_trophies_cell_from_standing": lambda st: "0+0",
    "_cw_rivals_boat_points_from_standing": lambda st: None,
    "_cw_rivals_week_medals_for_tag": lambda race, tag, colo: None,
    "_safe_int": lambda v, d=0: int(v) if str(v or "").lstrip("-").isdigit() else d,
    "ClanRivalWeekRow": Row,
    # Анотації обчислюються під час exec, тож потрібні справжні типи.
    "List": __import__('typing').List,
    "Optional": __import__('typing').Optional,
    "Dict": __import__('typing').Dict,
    # Ключ сезону — справжня функція з river_race: модуль легкий, стаба не треба.
    "river_race_season_id_key": __import__('clan_bot.river_race', fromlist=['x']).river_race_season_id_key,
    "Tuple": __import__('typing').Tuple,
    "Any": __import__('typing').Any,
}
exec(compile(ast.Module([node], []), "clan_bot/cw_rivals.py", "exec"), ns)
collect = ns["collect_clan_rival_week_rows"]

TAG = "R0JQJCU"


def race(section, score, change):
    return {
        "seasonId": 135,
        "sectionIndex": section,
        "standings": [
            {"rank": 1, "trophyChange": change,
             "clan": {"tag": "#" + TAG, "name": "Clan Royal", "clanScore": score}},
        ],
    }


# --- живі числа -------------------------------------------------------------
rows = collect([race(4, 4938, 100), race(3, 4943, -5), race(2, 4953, -10)], TAG)
assert [r.trophies_after for r in rows] == [5038, 4938, 4943], [r.trophies_after for r in rows]
assert [r.trophy_change for r in rows] == [100, -5, -10]
# Тиждень N показує те саме, з чим клан прийшов у тиждень N+1 — інакше числа не
# складаються в ланцюг, і графік кубків стрибав би.
assert rows[0].trophies_after - rows[0].trophy_change == rows[1].trophies_after
assert rows[1].trophies_after - rows[1].trophy_change == rows[2].trophies_after

# --- межі -------------------------------------------------------------------
# Немає clanScore — краще порожньо, ніж нуль: нуль виглядає як справжнє число
# і саме ним колонка й була зіпсована.
none_rows = collect([{"seasonId": 135, "sectionIndex": 0, "standings": [
    {"rank": 2, "trophyChange": 20, "clan": {"tag": "#" + TAG, "name": "Clan Royal"}}]}], TAG)
assert none_rows[0].trophies_after is None, none_rows[0].trophies_after

# Клан не грав цього тижня — рядка немає взагалі.
assert collect([race(4, 4938, 100)], "QQQQ") == []

print("кубки суперника: беруться з clanScore, ланцюг по тижнях сходиться")
