"""📝 Чернетка тексту ротації (clan_bot/cw_rotation.py, переписано 06.10.2026 за ручними дописами соруків).

Стережемо: технічний перевхід (вийшов і зайшов за добу) — не «прийшов»; повернення після доби — «↩️»,
уперше — «прийшов»; «турист» (пробув < доби) — не в «пішли»; пропуски — за нормою цілих бойових днів у клані
(прийшов посеред тижня — менша норма, а не «0/16»); відмінки «колода/колоди/колод»; розділ підвищення
верхньої сходинки не друкується; «✍️ …» лише в чотирьох місцях.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import cw_rotation as cr  # noqa: E402

D = 86400
NOW = 1_000_000_000
CUT = NOW - 7 * D


def ev(typ, ts, clan="AAA", tag="P"):
    return {"type": typ, "ts": ts, "clan_tag": clan, "tag": tag}


# Rizen: вийшов і повернувся за 8 хв — технічний перевхід
assert cr.arrival_kind([ev("leave", NOW - 1000), ev("return", NOW - 520)], CUT)[0] == "tech"
# Sergo: не було 2 дні — повернувся
k = cr.arrival_kind([ev("join", NOW - 30 * D), ev("leave", NOW - 8 * D), ev("join", NOW - 6 * D)], CUT)
assert k[0] == "back" and k[2] == 2, k
# Струм: уперше
assert cr.arrival_kind([ev("join", NOW - D)], CUT)[0] == "new"
# новий, що за тиждень ще й перезайшов технічно, — однаково «прийшов»
assert cr.arrival_kind([ev("join", NOW - 3 * D), ev("leave", NOW - D), ev("return", NOW - D + 600)], CUT)[0] == "new"
# «return» без виходу в журналі — пішов ще до початку журналу, тобто давно
assert cr.arrival_kind([ev("return", NOW - D)], CUT) == ("back", NOW - D, None)
# скільки пробув перед виходом
evs = [ev("join", NOW - 5 * 3600), ev("leave", NOW)]
assert cr.stint_before_leave(evs, NOW) == 5 * 3600
assert cr.stint_before_leave([ev("leave", NOW)], NOW) is None, "прийшов раніше за журнал"

assert [cr._uk_plural(n, "колода", "колоди", "колод") for n in (1, 2, 4, 5, 11, 12, 21, 24, 29, 114)] == \
    ["колода", "колоди", "колоди", "колод", "колод", "колод", "колода", "колоди", "колод", "колод"]

# пропуски за нормою цілих днів: Pekhnyk прийшов у 4-й день (0/0 — не пропуск), ЦАП посеред 2-го
END = NOW
members = {"items": [{"tag": "#KONOR", "name": "Konor"}, {"tag": "#PEKH", "name": "Pekhnyk"},
                     {"tag": "#TSAP", "name": "ЦАП"}, {"tag": "#NEW", "name": "Не грав у гонці"}]}
last_week = {"created_ts": END, "decks_by_tag": {"KONOR": 8, "PEKH": 0, "TSAP": 11}}
events = [{"type": "join", "ts": END - int(0.5 * D), "clan_tag": "AAA", "tag": "PEKH"},
          {"type": "join", "ts": END - int(2.85 * D), "clan_tag": "AAA", "tag": "TSAP"}]
rows = cr.draft_misses(members, last_week, events, "AAA")
assert rows == [(8, 16, "Konor", "KONOR")], rows

src = open(os.path.join(ROOT, "clan_bot", "cw_rotation.py"), encoding="utf-8").read()
body = src[src.index("def format_rotation_draft_text("):src.index("def rotation_direction_arrow(")]
assert body.count("_draft_blank()") == 4, "«✍️ …» — гонка, пішли, пропуски, ключове"
assert "if next_tier:" in body, "верхня сходинка — без розділу підвищення"
assert "👥 {count}/50" in body and "На разі" not in src, "склад — у заголовку поруч із назвою (13.10.2026)"
# місце за кубками: однакові кубки — спільне місце (два клани фінішували в ту саму секунду, обидва +15)
assert "place = 1 + sum(1 for tc, _n, _t, _f in tcs if tc > ours_tc)" in src and "спільне з" in body
assert "draft_day_misses(norm, last_week)" in body and "draft_misses_summary(by_day, misses" in body, \
    "усі пропуски підсумком на гравця + решта з тижневого підсумку гри"
m = cr._DAY_ROW.match("2. Анастасия | @GOOOD2121 | відіграно <b>2/4</b>")
assert m and m.group(1) == "Анастасия" and m.group(3) == "2"
# Пропуски підсумком на гравця (20.10.2026): вēрли 2/4 у день 2 і 3/4 у день 4 → 13/16
days = [(1, [("MB", "- MB (@MrMBW) — 0/4"), ("Ярослав", "- Ярослав (@avtor_8) — 0/4 · 💬 бан")]),
        (2, [("вēрли", "- вēрли (@verly_spit) — 2/4")]),
        (4, [("вēрли", "- вēрли (@verly_spit) — 3/4")])]
total, n, ls = cr.draft_misses_summary((11, days, 4), [(6, 16, "Ghost", "G")])
assert ls[0] == "- Ghost — 10/16" and "- вēрли (@verly_spit) — 13/16" in ls, ls
assert "- Ярослав (@avtor_8) — 12/16 · 💬 бан" in ls and total == 6 + 4 + 4 + 3 and n == 4, (total, n, ls)
total, n, ls = cr.draft_misses_summary((3, days[2:], 3), [(5, 12, "вēрли", "V")])
assert ls == ["- вēрли (@verly_spit) — 7/12"] and total == 5, ls   # гра бачить більше — беремо її число
print("чернетка ротації: ok")
