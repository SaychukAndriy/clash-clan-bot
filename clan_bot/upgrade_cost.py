"""
Вартість прокачки карток: скільки золота й копій до потрібного рівня (27.09.2026).

Числа гри — після оновлення економіки 24.11.2025 (Elite Wild Cards прибрали, кожен рівень —
копії + золото, золото однакове для всіх рідкостей). Звірено з двома джерелами й з підсумками:
1→16 коштує 365 625 золота на картку; копій — 23 086 звичайних, 4 787 рідкісних, 597 епічних,
68 легендарних, 42 чемпіонських (з урахуванням першої копії, що відкриває картку):
  https://timesaver.gg/blog/clash-royale-card-levels-explained-september-2026
  https://clashest.com/upgrade-calculator  (у ньому 11-й рівень — 20 000; сума 365 625 каже 15 000)
Гра змінила ціни — правимо ТУТ, застосунок бере таблиці з відповіді /api/decks.

Рівні — ігрові (одна шкала до 16), як і в застосунку (`own_cards_payload`): API віддає рівень
відносно рідкості, перевід — `рівень + 16 − maxLevel`.
"""

MAX_LEVEL = 16

# Золото за перехід НА рівень (однакове для всіх рідкостей).
GOLD = {2: 5, 3: 20, 4: 50, 5: 150, 6: 400, 7: 1000, 8: 2000, 9: 4000, 10: 8000,
        11: 15000, 12: 25000, 13: 40000, 14: 60000, 15: 90000, 16: 120000}

# Копій за перехід НА рівень, за рідкістю. Рідкість — за maxLevel із API (16/14/11/8/6).
CARDS = {
    "common": {2: 2, 3: 4, 4: 10, 5: 20, 6: 50, 7: 100, 8: 200, 9: 400, 10: 800, 11: 1000,
               12: 1500, 13: 2500, 14: 3500, 15: 5500, 16: 7500},
    "rare": {4: 2, 5: 4, 6: 10, 7: 20, 8: 50, 9: 100, 10: 200, 11: 300, 12: 400, 13: 550,
             14: 750, 15: 1000, 16: 1400},
    "epic": {7: 2, 8: 4, 9: 10, 10: 20, 11: 30, 12: 50, 13: 70, 14: 100, 15: 130, 16: 180},
    "legendary": {10: 2, 11: 4, 12: 6, 13: 9, 14: 12, 15: 14, 16: 20},
    "champion": {12: 2, 13: 5, 14: 8, 15: 11, 16: 15},
}
START_LEVEL = {"common": 1, "rare": 3, "epic": 6, "legendary": 9, "champion": 11}
RARITY_BY_MAX = {16: "common", 14: "rare", 11: "epic", 8: "legendary", 6: "champion"}


def rarity(max_level):
    return RARITY_BY_MAX.get(int(max_level or 0), "common")


def cost(rar, level, count, target):
    """
    (золото, копій бракує) — підняти картку рідкості `rar` з ігрового рівня `level` до `target`.

    `count` — копії, які вже лежать у картці (гра їх рахує на наступний рівень, надлишок переходить
    далі). Картки немає зовсім (`level` 0) — рахуємо від відкриття: перша копія + усі рівні.
    """
    table = CARDS.get(rar) or CARDS["common"]
    start = START_LEVEL.get(rar, 1)
    target = min(int(target), MAX_LEVEL)
    level = int(level or 0)
    need_cards = 0
    if level <= 0:
        need_cards, level, count = 1, start, 0
    if level >= target:
        return 0, 0
    gold = sum(GOLD[lv] for lv in range(level + 1, target + 1))
    need_cards += sum(table.get(lv, 0) for lv in range(level + 1, target + 1))
    return gold, max(0, need_cards - int(count or 0))


def tables():
    """Для застосунку: ті самі таблиці, щоб JS не тримав другу копію чисел."""
    return {"gold": GOLD, "cards": CARDS, "start": START_LEVEL, "max": MAX_LEVEL}
