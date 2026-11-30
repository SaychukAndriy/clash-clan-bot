"""Стеля медалей і бойовий день за годинником гри.

Дві правки одного кореня, обидві знайдені зі скарги «медалі макс погано працюють».

1. Колонка «МЕДАЛІ МАКС» рахувалась як «середнє × 800», тобто «якби клан
   відіграв усі колоди тижня». Колоди, не відіграні в МИНУЛІ дні, не
   повертаються — і число обіцяло недосяжне.
2. Кошик дня підписувався НАШИМ кінцем дня, а він відстає від ігрового (у
   Clash Team на 26 хвилин). Через це день показував 203 колоди там, де гра не
   дає більше за 200.

Числа нижче — з живого скріна (колізей, день 4/4) і з журналу гонок; саме на
них і сперечались, тому вони тут і стоять.

Функції беремо СПРАВЖНІ, вирізані з файла: `sync_cw` тягне за собою пів бота.
"""
import ast
import io

ns = {}
tree = ast.parse(io.open("clan_bot/sync_cw.py", encoding="utf-8").read())
WANT_FN = {"cw_medals_ceiling", "cw_race_day_by_game_clock"}
WANT_VAR = {"MAX_CW_DECKS", "CW_BATTLE_DAYS"}
nodes = [n for n in tree.body
         if (isinstance(n, ast.FunctionDef) and n.name in WANT_FN)
         or (isinstance(n, ast.Assign)
             and any(getattr(t, "id", "") in WANT_VAR for t in n.targets))]
assert len(nodes) == len(WANT_FN) + len(WANT_VAR), [getattr(n, "name", n) for n in nodes]
exec(compile(ast.Module(nodes, []), "clan_bot/sync_cw.py", "exec"), ns)

ceiling = ns["cw_medals_ceiling"]
game_day = ns["cw_race_day_by_game_clock"]
assert ns["MAX_CW_DECKS"] == 200 and ns["CW_BATTLE_DAYS"] == 4

# --- стеля: живий приклад, колізей, останній бойовий день --------------------
# (медалі, середнє, колоди сьогодні) -> скільки ще досяжно, і що показувалось доти
LIVE = [
    # клан            медалі   середнє  сьогодні  досяжно   старе (сер.×800)
    ("LTU Top",       131550,  168.65,  180,      134923,   134920),
    ("Clash UA",      126050,  173.38,  154,      134025,   138704),
    ("Dark Humor",    125800,  173.04,  140,      136182,   138432),
    ("El comienzo",   120150,  159.14,  157,      126993,   127312),
    ("los mercenarios", 113200, 176.05,  89,      132741,   140840),
]
for name, medals, avg, today, want, old in LIVE:
    got = ceiling(medals, avg, today, 4, True)
    assert abs(got - want) <= 1, (name, got, want)
    # Стеля не може бути нижчою за вже набите.
    assert got >= medals, (name, got, medals)
    # Вище за стару вона теж не буває — хіба на округлення: стара припускала,
    # що вже відіграні колоди дали рівно середнє, а нова бере фактичні медалі.
    assert got <= old + 10, (name, got, old)

# Клани, які втратили колоди в минулі дні, мусять втратити й у стелі — інакше
# правка нічого не полагодила.
assert 138704 - ceiling(126050, 173.38, 154, 4, True) > 4000, "Clash UA"
assert 140840 - ceiling(113200, 176.05, 89, 4, True) > 8000, "los mercenarios"

# Клан, який грав ідеально, не має нічого втратити від правки — саме тому
# помилку й не помічали: у LTU Top різниця три медалі.
assert abs(ceiling(131550, 168.65, 180, 4, True) - 134920) <= 5

# --- стеля: одиниці виміру не змішуються ------------------------------------
# Колізей на другому дні: попереду ще два повні дні по 200 колод.
assert ceiling(50000, 100.0, 150, 2, True) == 50000 + (50 + 400) * 100
# Звичайна гонка: колонка денна, тож майбутні дні не додаються.
assert ceiling(50000, 100.0, 150, 2, False) == 50000 + 50 * 100

# --- стеля: межі ------------------------------------------------------------
# Усі колоди дня відіграно — додавати нічого.
assert ceiling(40000, 150.0, 200, 4, False) == 40000
# Колоди «понад ліміт» (наслідок старого кошика) не мають давати від'ємне.
assert ceiling(40000, 150.0, 250, 4, False) == 40000
# Сміття не має валити малювання таблиці.
assert ceiling(None, None, None, None, False) == 0
assert ceiling("х", "у", "з", "и", True) == 0
# День поза 1–4 підтягується в межі, а не множить стелю на щось дике.
assert ceiling(0, 100.0, 0, 99, True) == 200 * 100
assert ceiling(0, 100.0, 0, 0, True) == 200 * 4 * 100

# --- бойовий день за годинником гри -----------------------------------------
# Живий приклад: periodIndex 33 при sectionIndex 4 — це третій бойовий день,
# і саме третій день лежав тоді в наших записах.
assert game_day({"periodIndex": 33, "sectionIndex": 4}) == 3
# Тренувальні дні тижня — бойового номера ще немає.
for p in (0, 1, 2):
    assert game_day({"periodIndex": p, "sectionIndex": 0}) is None, p
# Чотири бойові дні поспіль.
assert [game_day({"periodIndex": p, "sectionIndex": 0}) for p in (3, 4, 5, 6)] == [1, 2, 3, 4]
# Наступний тиждень починається з нового відліку.
assert game_day({"periodIndex": 7, "sectionIndex": 1}) is None
assert game_day({"periodIndex": 10, "sectionIndex": 1}) == 1

# Головний запобіжник: гра каже номер тижня двічі, і якщо два її ж поля не
# сходяться — краще віддати None, ніж вигадати день.
assert game_day({"periodIndex": 33, "sectionIndex": 0}) is None
assert game_day({"periodIndex": -5, "sectionIndex": 0}) is None
assert game_day({}) is None
assert game_day(None) is None
assert game_day({"periodIndex": "чотири", "sectionIndex": 0}) is None

print("стеля медалей і бойовий день за грою — усі перевірки пройдено")
