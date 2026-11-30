"""Альянс переїхав із коду в базу — і нічого від цього не змінилось.

Найважливіше тут не «запис створився», а що **поведінка та сама**. Сходинки
ротації й список приймальні роками жили в `alliance_config.py`; якщо після
переїзду порядок зсунеться або текст вимог поїде, це побачать люди в чаті
приймальні, а не ми.

Тому перевіряємо не структуру, а результат: сходинки збігаються з файлом
один-в-один, а приймальня — з тим, як вона будувалась зі старих констант.
"""
import json
import os
import shutil
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
# База потрібної версії з одним уже підключеним кланом: так перевіряємо
# і засів альянсу з нуля, і позначку alliance_id на наявному клані.
SEEDED_CLAN = "GRQV9VVQ"
json.dump({"schema_version": 4,
           "clans": {SEEDED_CLAN: {"tag": SEEDED_CLAN, "name": "X"}},
           "bot_instances": {}},
          open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.environ["DB_FILE"] = db_path
os.environ["DB_FILE_BAK"] = db_path + ".bak"

sys.path.insert(0, ".")
from clan_bot import alliance  # noqa: E402
from clan_bot.alliance_config import (  # noqa: E402
    ALLIANCE_DISPLAY_NAME,
    ALLIANCE_ROTATION_LADDER,
    ALLIANCE_SEED_ID,
    RECEPTION_ALLIANCE_CLANS,
    RECEPTION_CLAN_REQUIREMENTS,
    RECEPTION_FAMILY_UKRAINE_REQ,
    RECEPTION_PROSTIR_TAG,
)
from clan_bot.config_runtime import CLAN_NAME, CLAN_TAG  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

# --- 1. Міграція засіяла базу -------------------------------------------
assert db.get("schema_version") == 7, db.get("schema_version")
rec = db["alliances"][ALLIANCE_SEED_ID]
assert rec["name"] == ALLIANCE_DISPLAY_NAME
assert len(rec["clans"]) == len(ALLIANCE_ROTATION_LADDER)

# --- 2. Сходинки — один-в-один з файлом, разом із ПОРЯДКОМ ---------------
# Порядок значущий двічі: ротація шукає сусідню сходинку по індексу, а
# приймальня йде цим списком навпаки.
assert alliance.alliance_ladder() == ALLIANCE_ROTATION_LADDER, "сходинки роз'їхались"
for i, (got, want) in enumerate(zip(alliance.alliance_ladder(), ALLIANCE_ROTATION_LADDER)):
    assert got["tag"] == want["tag"], (i, got["tag"], want["tag"])
    assert got.get("group") == want.get("group"), (i, got.get("group"))

# --- 3. Приймальня — точно те саме, що будували старі константи ----------
# Старий спосіб, виписаний тут ЯВНО: саме з ним і треба збігтись.
old = [(CLAN_NAME, CLAN_TAG, RECEPTION_FAMILY_UKRAINE_REQ, True)]
for name, tag in RECEPTION_ALLIANCE_CLANS:
    old.append((name, tag, RECEPTION_CLAN_REQUIREMENTS.get(name, ""), True))
old.append(("PROSTIR | UA 🇺🇦", RECEPTION_PROSTIR_TAG,
            "Без КВ — для тих, хто хоче спочатку освоїтись", False))

new = [(e["name"], e["tag"], e["req_uk"], e["show_cw"])
       for e in alliance.reception_entries()]

assert len(new) == len(old), (len(new), len(old))
for i, (g, w) in enumerate(zip(new, old)):
    assert g[0] == w[0], f"рядок {i}: назва {g[0]!r} замість {w[0]!r}"
    assert g[1] == w[1].replace("#", "").upper(), f"рядок {i}: тег {g[1]} замість {w[1]}"
    assert g[2] == w[2], f"рядок {i}: вимоги роз'їхались\n{g[2]!r}\n{w[2]!r}"
    assert g[3] == w[3], f"рядок {i}: показ кубків {g[3]} замість {w[3]}"

# Академія — остання й без кубків КВ: вона в них не грає.
assert new[-1][3] is False and alliance.reception_entries()[-1]["show_cw"] is False

# --- 4. Пошук альянсу за кланом ------------------------------------------
for tier in ALLIANCE_ROTATION_LADDER:
    aid, _ = alliance.alliance_for_clan(tier["tag"])
    assert aid == ALLIANCE_SEED_ID, (tier["tag"], aid)
# Регістр і решітка не мають значення — теги нормалізуються.
assert alliance.alliance_for_clan("#" + ALLIANCE_ROTATION_LADDER[0]["tag"].lower())[0] == ALLIANCE_SEED_ID
# Чужий клан не належить нікому, і це не помилка.
assert alliance.alliance_for_clan("ZZZZZZZ") == (None, None)
assert alliance.alliance_for_clan("") == (None, None)
assert alliance.alliance_for_clan(None) == (None, None)
assert alliance.ladder_for_clan("ZZZZZZZ") == []

# --- 5. Позначка alliance_id на клані, який був у базі --------------------
# Від клану до альянсу треба доходити за один крок, а не перебирати склад усіх.
assert SEEDED_CLAN in {t["tag"] for t in ALLIANCE_ROTATION_LADDER}, "тестовий клан не зі сходинок"
assert db["clans"][SEEDED_CLAN].get("alliance_id") == ALLIANCE_SEED_ID, db["clans"][SEEDED_CLAN]
# Клан, якого в базі не було, позначати нічим — і це не помилка.
assert len(db["clans"]) == 1, "міграція вигадала клани, яких не було"

shutil.rmtree(work, ignore_errors=True)
print(f"альянс: {len(rec['clans'])} сходинок, приймальня {len(new)} рядків — усе збіглось")

# --- 6. ДВА альянси: кожен клан бачить свої сходинки ----------------------
# Заради цього все й робилось. Доти доступ був глобальний, і клани другого
# альянсу читали б склад першого — не з помилкою, а з неправильною порадою.
db["alliances"]["second"] = {
    "name": "Інший альянс",
    "owners": [],
    "clans": [
        {"name": "Чужий низ", "tag": "ZZZ1", "group": 0},
        {"name": "Чужий верх", "tag": "ZZZ2", "group": 1},
    ],
}
db.setdefault("clans", {})["ZZZ1"] = {"tag": "ZZZ1", "alliance_id": "second"}
db["clans"]["ZZZ2"] = {"tag": "ZZZ2", "alliance_id": "second"}

mine = alliance.ladder_for_clan(SEEDED_CLAN)
theirs = alliance.ladder_for_clan("ZZZ1")
assert len(mine) == len(ALLIANCE_ROTATION_LADDER), len(mine)
assert len(theirs) == 2, theirs
assert {t["tag"] for t in mine}.isdisjoint({t["tag"] for t in theirs}), "склади змішались"
assert alliance.alliance_for_clan("ZZZ2")[0] == "second"
assert alliance.alliance_for_clan(SEEDED_CLAN)[0] == ALLIANCE_SEED_ID

# Приймальня теж своя в кожного: новачок у чужому альянсі не має бачити наш список.
r_mine = [e["tag"] for e in alliance.reception_entries_for_clan(SEEDED_CLAN)]
r_theirs = [e["tag"] for e in alliance.reception_entries_for_clan("ZZZ1")]
assert r_theirs == ["ZZZ2", "ZZZ1"], r_theirs      # від сильнішого до слабшого
assert set(r_mine).isdisjoint(set(r_theirs)), "приймальня показує чужі клани"

# Клан поза будь-яким альянсом — порожні сходинки, а не чужі.
assert alliance.ladder_for_clan("NOBODY") == []

print(f"два альянси: {len(mine)} і {len(theirs)} сходинок, склади не змішуються")

# --- 7. Ротація бере сходинки СВОГО альянсу -------------------------------
# Найдорожча помилка тут тиха: клан другого альянсу читає склад першого, і бот
# радить переводити людей у клани, до яких вони не мають стосунку. Тому
# вирізаємо справжні функції ротації й перевіряємо наслідок.
import ast  # noqa: E402
import io  # noqa: E402

_tree = ast.parse(io.open("clan_bot/cw_rotation.py", encoding="utf-8").read())
_want = {"_ladder_index_for_tag", "_group_for_index", "_tiers_in_adjacent_group"}
_nodes = [n for n in _tree.body if isinstance(n, ast.FunctionDef) and n.name in _want]
assert len(_nodes) == len(_want), [n.name for n in _nodes]
_ns = {"normalize_tag": lambda t: str(t or "").strip().replace("#", "").upper()}
exec(compile(ast.Module(_nodes, []), "cw_rotation", "exec"), _ns)

MY_TAGS = {t["tag"] for t in ALLIANCE_ROTATION_LADDER}
THEIR_TAGS = {"ZZZ1", "ZZZ2"}

for tag, own in [(t, MY_TAGS) for t in MY_TAGS] + [(t, THEIR_TAGS) for t in THEIR_TAGS]:
    lad = alliance.ladder_for_clan(tag)
    idx = _ns["_ladder_index_for_tag"](tag, lad)
    assert idx is not None, tag
    neighbours = {
        t["tag"]
        for higher in (True, False)
        for t in _ns["_tiers_in_adjacent_group"](idx, lad, higher=higher)
    }
    assert neighbours <= own, f"{tag} бачить чужий альянс: {neighbours - own}"

# Рівні клани (однаковий group) одне в одного не ротують — саме так стоять
# Defenders і Black Eagles.
by_group = {}
for i, tier in enumerate(alliance.ladder_for_clan(SEEDED_CLAN)):
    by_group.setdefault(tier.get("group", i), []).append((i, tier["tag"]))
pairs = [v for v in by_group.values() if len(v) > 1]
assert pairs, "у сходинках немає рівних кланів — перевірка нічого не доводить"
for group in pairs:
    lad = alliance.ladder_for_clan(SEEDED_CLAN)
    for idx, tag in group:
        up = {t["tag"] for t in _ns["_tiers_in_adjacent_group"](idx, lad, higher=True)}
        down = {t["tag"] for t in _ns["_tiers_in_adjacent_group"](idx, lad, higher=False)}
        siblings = {t for _i, t in group if t != tag}
        assert not (up & siblings) and not (down & siblings), f"{tag} ротує в рівного"

print(f"ротація: {len(MY_TAGS)} + {len(THEIR_TAGS)} кланів, чужих сходинок ніхто не бачить")
