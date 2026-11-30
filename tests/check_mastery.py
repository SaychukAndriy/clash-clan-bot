"""Мастерство колекції (CL): формула й те, кого вона раніше вибивала.

Число показує приймальня на кожну заявку («CL 1972»), тож помилка тут не
косметична: за ним вирішують, брати людину чи ні.

Дві помилки, які тут були, обидві мовчазні — число виглядало правдоподібно:

1. рівні бралися з API як є, а вони відносні до рідкості (common 16, rare 14,
   epic 11, legendary 8, champion 6 — і всі це той самий ігровий 16). Формула
   недорахововувала ~500 одиниць;
2. герої додавались окремо (+5), хоча герой — це еволюція другої сходинки й уже
   порахований. Перебір на 5×кількість героїв, до 70 одиниць.

І третя, найгірша: стеля «менше 500 — це не мастерство» відкидала слабкі
акаунти, тобто рівно тих, хто приходить у приймальню.

Числа нижче — з живих акаунтів (замір 05.09.2026, від 22 карток до 122).
Функції беремо СПРАВЖНІ, вирізані з файла.
"""
import ast
import io

ns = {}
tree = ast.parse(io.open("clan_bot/clan_api.py", encoding="utf-8").read())
WANT = {"card_game_level", "hero_cards", "_collection_level_from_cards",
        "_is_collection_level", "_collection_level_from_badges"}
nodes = [n for n in tree.body
         if (isinstance(n, ast.FunctionDef) and n.name in WANT)
         or (isinstance(n, ast.Assign)
             and any(getattr(t, "id", "") in
                     ("GAME_MAX_CARD_LEVEL", "COLLECTION_LEVEL_SCALE_MIN")
                     for t in n.targets))]
assert len(nodes) == len(WANT) + 2, [getattr(n, "name", n) for n in nodes]
exec(compile(ast.Module(nodes, []), "clan_bot/clan_api.py", "exec"), ns)

game_level = ns["card_game_level"]
from_cards = ns["_collection_level_from_cards"]
heroes = ns["hero_cards"]

# --- рівні різних рідкостей зводяться до однієї шкали ------------------------
assert game_level({"level": 16, "maxLevel": 16}) == 16, "common на максимумі"
assert game_level({"level": 14, "maxLevel": 14}) == 16, "rare на максимумі — теж 16"
assert game_level({"level": 11, "maxLevel": 11}) == 16, "epic на максимумі — теж 16"
assert game_level({"level": 8, "maxLevel": 8}) == 16, "legendary на максимумі — теж 16"
assert game_level({"level": 6, "maxLevel": 6}) == 16, "champion на максимумі — теж 16"
# Головне порівняння, заради якого все: легендарка 7 сильніша за common 11.
assert game_level({"level": 7, "maxLevel": 8}) == 15
assert game_level({"level": 11, "maxLevel": 16}) == 11
assert game_level({"level": 7, "maxLevel": 8}) > game_level({"level": 11, "maxLevel": 16})
# Немає рівня — немає й числа, а не «16 мінус стеля».
assert game_level({"level": 0, "maxLevel": 8}) == 0
assert game_level({}) == 0
assert game_level(None) == 0


def profile(cards, towers):
    return {"cards": cards, "supportCards": towers}


# --- формула на зібраному прикладі ------------------------------------------
# Три картки: common 16 (=16), rare 14 (=16), legendary 7 (=15) -> 47.
# Дві з них з еволюцією, одна з них геройська -> +10, а не +15.
CARDS = [
    {"id": 1, "level": 16, "maxLevel": 16, "evolutionLevel": 1},
    {"id": 2, "level": 14, "maxLevel": 14, "evolutionLevel": 2},
    {"id": 3, "level": 7, "maxLevel": 8},
]
TOWERS = [{"id": 9, "level": 15, "maxLevel": 16}]
assert from_cards(profile(CARDS, TOWERS)) == 47 + 15 + 10, from_cards(profile(CARDS, TOWERS))

# Герой — це еволюція другої сходинки, і рахується один раз.
assert [c["id"] for c in heroes(profile(CARDS, TOWERS))] == [2]
# Якби героїв додавали ще раз, вийшло б на 5 більше — саме так і було.
assert from_cards(profile(CARDS, TOWERS)) != 47 + 15 + 15

# Порожнє не має падати: API мовчить регулярно.
assert from_cards(None) == 0
assert from_cards({}) == 0

# --- стеля шкали: слабкі акаунти більше не вибиваються ------------------------
is_cl = ns["_is_collection_level"]
# Заміряні мастерства слабких акаунтів. Стеля їх відкидає — і саме тому вона
# більше НЕ стоїть на дорозі бейджа, поля collectionLevel і власного підрахунку.
for weak in (97, 286, 446):
    assert not is_cl(weak), f"{weak} нижче за стелю — на цьому й ламалась приймальня"
# А рівень короля вона й далі мусить відсіювати: саме заради нього стеля є.
assert not is_cl(70) and not is_cl(0)
assert is_cl(1972) and is_cl(2275)

print("мастерство: шкала рідкостей, герої без подвійного рахунку, слабкі акаунти")
