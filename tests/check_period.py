"""Зріз за період: середні, використання, явка.

Головне, що тут перевіряється, — що явка й середнє не плутаються. Гравець, який
відіграв один тиждень із чотирьох на 3500, не має виглядати як той, хто грав усі
чотири по 3000: у сумі вони схожі, а це різні люди.
"""
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot.templates_db import db  # noqa: E402
from clan_bot import cw_week_archive as A  # noqa: E402


def week(section, fame, decks, played, rank, players, colo=False):
    return {
        "season_id": 135, "section": section, "rank": rank, "trophy_change": 10,
        "fame": fame, "decks": decks, "participants": played, "played": played,
        "fame_per_deck": round(fame / decks, 1), "is_colosseum": colo,
        "players": players,
    }


def p(tag, name, fame, decks):
    return {"t": tag, "n": name, "f": fame, "d": decks}


# Чотири тижні. Стабільний грає всі, Спалах — лише останній.
db["cw_week_archive"] = {"AAA": {
    "135_0": week(0, 120000, 640, 40, 2, [p("S", "Стабільний", 3000, 16), p("R", "Рядовий", 2000, 12)]),
    "135_1": week(1, 130000, 680, 42, 1, [p("S", "Стабільний", 3000, 16), p("R", "Рядовий", 2200, 14)]),
    "135_2": week(2, 125000, 660, 41, 3, [p("S", "Стабільний", 3000, 16), p("R", "Рядовий", 1800, 10)]),
    "135_3": week(3, 140000, 700, 44, 1, [p("S", "Стабільний", 3000, 16), p("R", "Рядовий", 2400, 16),
                                          p("F", "Спалах", 3500, 16)]),
    # Колізей має лишатись поза середніми — інша шкала.
    "135_4": week(4, 400000, 700, 44, 1, [p("S", "Стабільний", 9000, 16)], colo=True),
}}

d = A.cw_week_archive_period("AAA", weeks=8)
assert d, "зріз не побудувався"
assert d["weeks"] == 4, f"колізей потрапив у середні: {d['weeks']}"
assert d["avg_fame"] == round((120000 + 130000 + 125000 + 140000) / 4)
assert d["best_rank"] == 1 and d["avg_rank"] == 1.8, (d["best_rank"], d["avg_rank"])

# Використання рахуємо від тих, хто грав, а не від 50 місць.
expected = round(2680 / (167 * 16) * 100, 1)
assert d["usage_pct"] == expected, (d["usage_pct"], expected)

# Тренд читається зліва направо, від старішого до новішого, і колізей у ньому Є:
# побачити його на графіку корисно, домішувати в середні — ні.
assert [w["section"] for w in d["trend"]] == [0, 1, 2, 3, 4], [w["section"] for w in d["trend"]]
assert [w["is_colosseum"] for w in d["trend"]] == [False]*4 + [True]
assert d["weeks_total"] == 5 and d["weeks"] == 4, (d["weeks_total"], d["weeks"])

by = {r["tag"]: r for r in d["players"]}
assert set(by) == {"S", "R", "F"}, set(by)

st, fl = by["S"], by["F"]
assert st["weeks"] == 4 and st["attendance"] == 100
assert fl["weeks"] == 1 and fl["attendance"] == 25, fl
# Сума в Спалаха менша, зате середнє вище — обидва числа мають бути видні.
assert fl["avg_fame"] == 3500 and st["avg_fame"] == 3000
assert st["fame"] > fl["fame"], "сумарно стабільний має бути попереду"
assert st["usage_pct"] == 100, st["usage_pct"]

# Історія по тижнях — рівно стільки значень, скільки тижнів, з нулями за пропуски.
assert fl["hist"] == [0, 0, 0, 3500], fl["hist"]
assert st["hist"] == [3000, 3000, 3000, 3000]

rank = [r["tag"] for r in d["players"]]
assert rank[0] == "S", f"сортування за сумою зламалось: {rank}"

# Короткий період не має ламатись. Два останні тижні — це колізей і один
# звичайний, тож у середні йде один, а на графік обидва.
d2 = A.cw_week_archive_period("AAA", weeks=2)
assert d2["weeks_total"] == 2 and d2["weeks"] == 1, (d2["weeks_total"], d2["weeks"])
assert d2["players"][0]["total_weeks"] == 1

# Тижні без поіменного складу (старі записи) не мають валити зріз.
db["cw_week_archive"]["BBB"] = {"135_0": {k: v for k, v in week(0, 100000, 600, 40, 2, []).items()
                                          if k != "players"}}
d3 = A.cw_week_archive_period("BBB", weeks=8)
assert d3 and d3["players"] == [] and d3["weeks_with_players"] == 0, d3

assert A.cw_week_archive_period("НЕМАЄ", weeks=8) is None, "невідомий клан має давати None"

print("зріз за період: усі перевірки пройдено")
