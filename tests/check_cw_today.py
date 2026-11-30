"""«Колоди сьогодні» з тижневого лічильника, коли денний лічильник гри збився.

Випадок 14.09.2026: Sigtÿr зіграв у поточний бойовий день 3 колоди, тижневий
`decksUsed` їх мав (11 → 14), а `decksUsedToday` віддавав 0 — бот тегав людину,
що відіграла. Стережемо:
- база дня знімається в перший прохід ПІСЛЯ зміни дня грою (`periodIndex`), тож
  зігране до зміни дня в «сьогодні» не потрапляє;
- «сьогодні з тижня» = тижневий зараз − база, не більше 4;
- новий у клані посеред дня отримує базу своїм поточним значенням;
- тренувальні дні й биті поля гри — нічого не підставляємо;
- стара база (понад добу) не використовується;
- підключено скрізь, де рахується «сьогодні»: боржники, підсумок, пропуски, штрафи.
"""
import io
import sys

sys.path.insert(0, ".")
from clan_bot import cw_today as ct  # noqa: E402

T0 = 1_789_300_000


def race(period, parts):
    return {"periodIndex": period, "sectionIndex": period // 7,
            "clan": {"participants": parts}}


def p(tag, week, today=0):
    return {"tag": "#" + tag, "decksUsed": week, "decksUsedToday": today}


# Тренування й биті поля — нічого
assert ct.day_key(race(8, [])) is None, "тренувальний день"
assert ct.day_key({"periodIndex": 9, "sectionIndex": 5}) is None, "periodIndex//7 ≠ sectionIndex"
assert ct.update(None, race(8, []), [p("A", 3)]) == (None, {})

# День 3 (periodIndex 5): грав, база знімається при першому проході
base, today = ct.update(None, race(5, []), [p("SIG", 8), p("MAIN", 8)], now=T0)
assert today == {} and base["cum"] == {"SIG": 8, "MAIN": 8}
# ...протягом дня 3 зіграв ще 3
base, today = ct.update(base, race(5, []), [p("SIG", 11), p("MAIN", 12)], now=T0 + 3600)
assert today == {"SIG": 3, "MAIN": 4}

# Гра змінила день (periodIndex 6): перший прохід знімає нову базу — вчорашнє не рахується
base, today = ct.update(base, race(6, []), [p("SIG", 11), p("MAIN", 12)], now=T0 + 86400)
assert today == {}, "після зміни дня вчорашні колоди не мають потрапити в «сьогодні»"
assert base["key"] == "p6" and base["cum"]["SIG"] == 11

# Випадок Sigtÿr: гра каже 0 за сьогодні, тижневий уже 14
base, today = ct.update(base, race(6, []), [p("SIG", 14, today=0), p("MAIN", 16, today=4)],
                        now=T0 + 86400 + 5000)
assert today == {"SIG": 3, "MAIN": 4}, today

# Новенький посеред дня: те, що зіграв до приходу, не наше «сьогодні»
base, today = ct.update(base, race(6, []), [p("SIG", 14), p("NEW", 9)], now=T0 + 86400 + 6000)
assert "NEW" not in today and base["cum"]["NEW"] == 9
base, today = ct.update(base, race(6, []), [p("SIG", 14), p("NEW", 11)], now=T0 + 86400 + 7000)
assert today["NEW"] == 2

# Більше 4 не буває — навіть якщо тижневий стрибнув (ротація, збій)
base2, today2 = ct.update(base, race(6, []), [p("SIG", 30)], now=T0 + 86400 + 8000)
assert today2["SIG"] == 4

# Стара база (понад добу, той самий номер дня — інший сезон) — знімається заново
_, today3 = ct.update(base, race(6, []), [p("SIG", 20)], now=T0 + 86400 + 30 * 3600)
assert today3 == {}, "база старша за добу не має використовуватись"

# Учасники вже розібрані (river_race) — теж працює
class V:
    def __init__(self, tag, used):
        self.tag, self.decks_used = tag, used


b, _ = ct.update(None, race(4, []), [V("X", 4)], now=T0)
_, t = ct.update(b, race(4, []), [V("X", 6)], now=T0 + 60)
assert t == {"X": 2}

# Підключено там, де рахується «сьогодні»
src = io.open("clan_bot/sync_cw.py", encoding="utf-8").read()
debtors = src[src.index("def get_debtors_info"):src.index("# Максимум колод у КВ за один день")]
assert "week_today" in debtors and "max(int(p.get(\"decksUsedToday\"" in debtors, "боржники без поправки"
cache = src[src.index("def _cw_update_today_played_cache"):src.index("def _cw_today_decks_total_for_check")]
assert "_cw_week_today(" in cache, "підсумок «Відіграно колод» без поправки"
assert src.count("_cw_day_played_map_from_view(view, roster, norm, rd)") == 2, "пропуски без поправки"
assert "_cw_week_today(" in io.open("clan_bot/cw_penalties.py", encoding="utf-8").read(), "штрафи без поправки"

print("сьогодні з тижня: база після зміни дня, випадок Sigtÿr, новенькі, стеля 4, стара база, підключення")
