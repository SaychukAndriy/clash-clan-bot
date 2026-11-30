"""Вежа архетипу: береться з не-КВ боїв і не бреше на малій вибірці.

Чому взагалі так, а не «прочитати вежу КВ-колоди»: у КВ-боях API вежі НЕ
ВІДДАЄ. Заміряно 07.09.2026 на живому API — 378 сторін КВ-боїв, і у ВСІХ поле
`supportCards` порожнє; поза КВ воно заповнене завжди. Тому вежу беремо з
не-КВ боїв, де вона лежить поруч із тією самою колодою.

Головна пастка, яку тут стережемо: **рахувати гравців, а не бої**. Перший
замір по боях дав архетипи з «вежа 100%», де всі 27 боїв зробила ОДНА людина —
тобто чиясь особиста звичка, видана за властивість колоди. На 23 879 боях і
13 141 гравцеві надійним лишився рівно один випадок (Golem + Royal Chef,
33 різні гравці проти 43 на Принцесі), і поріг мусить пропускати саме такі, а
однолюдські — ні.

Модуль виконуємо з тексту зі стабом логера: імпорт пакета потягнув би telebot,
якого локально немає.
"""

import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Logger:
    def __getattr__(self, _):
        return lambda *a, **k: None


def load_module(relpath):
    src = io.open(os.path.join(ROOT, relpath), encoding="utf-8").read()
    src = "\n".join(l for l in src.split("\n")
                    if not l.startswith("from .logging_config"))
    ns = {"module_logger": lambda *a, **k: _Logger(), "__name__": "m"}
    exec(compile(src, relpath, "exec"), ns)          # noqa: S102
    return ns


M = load_module("clan_bot/deck_meta.py")
SUMMARY = M["Aggregator"].tower_summary

PRINCESS, CANNONEER, DUCHESS, CHEF = 159000000, 159000001, 159000002, 159000004
BASE = [26000000, 26000001, 26000002, 28000000, 26000003, 26000004, 26000005, 28000001]
OTHER = [26000006, 26000007, 26000008, 28000002, 26000010, 26000011, 26000012, 28000003]
KEY = tuple(sorted(BASE))
CATALOG = {i: {"elixirCost": 3} for i in BASE + OTHER}


def cards_of(ids):
    return [{"id": i, "name": str(i), "level": 15} for i in ids]


def ladder(ids, tower, ptag, t, otag="#ZZZ", oids=None, otower=None):
    """Не-КВ бій. Суперник теж дає пару «колода+вежа» — і його теж рахуємо."""
    opp = {"tag": otag, "crowns": 0, "cards": cards_of(oids or OTHER)}
    if otower:
        opp["supportCards"] = [{"id": otower, "name": "t", "level": 16}]
    return {"type": "pathOfLegend", "battleTime": t,
            "team": [{"tag": ptag, "crowns": 1, "cards": cards_of(ids),
                      "supportCards": [{"id": tower, "name": "t", "level": 16}]}],
            "opponent": [opp]}


def war(ids, ptag, t, oids=None):
    """КВ-бій. Вежі в ньому НЕМАЄ — так віддає API, і саме тому все це існує."""
    return {"type": "riverRacePvP", "battleTime": t,
            "team": [{"tag": ptag, "crowns": 1, "cards": cards_of(ids)}],
            "opponent": [{"tag": "#ZZZ", "crowns": 0,
                          "cards": cards_of(oids or OTHER)}]}


def agg_with(battles):
    a = M["Aggregator"](champion_ids=set(), catalog=CATALOG)
    for b in battles:
        a.add_battle(b)
    return a


# --- 1. КВ-бій вежі не дає, але й не ламається ------------------------------
a = agg_with([war(BASE, "#P1", "20260905T10%02d10.000Z" % i) for i in range(3)])
assert a.tower_obs == {}, "з КВ-боїв вежа взятись не може — її там немає"
assert a.uses[KEY] == 3, "КВ-колоди мусять рахуватись, як і раніше"

# --- 2. Не-КВ бій дає вежу, але НЕ дає колоди в мету ------------------------
a = agg_with([ladder(BASE, CHEF, "#P1", "20260905T101010.000Z")])
assert a.uses == {}, "не-КВ колода не має потрапляти в мету КВ"
assert a.battles == 0, "не-КВ бій не рахується боєм мети"
assert a.tower_obs[KEY][CHEF] == {"P1"}

# --- 3. Обидві сторони: у суперника теж є колода й вежа ----------------------
a = agg_with([ladder(BASE, CHEF, "#P1", "20260905T101010.000Z",
                     otag="#P2", oids=OTHER, otower=DUCHESS)])
assert a.tower_obs[KEY][CHEF] == {"P1"}
assert a.tower_obs[tuple(sorted(OTHER))][DUCHESS] == {"P2"}

# --- 4. Той самий бій із журналу суперника не рахується двічі ---------------
T = "20260905T101010.000Z"
a = agg_with([
    ladder(BASE, CHEF, "#P1", T, otag="#P2", oids=OTHER, otower=DUCHESS),
    # той самий бій, побачений з іншого боку: теги ті самі, час той самий
    ladder(OTHER, DUCHESS, "#P2", T, otag="#P1", oids=BASE, otower=CHEF),
])
assert a.tower_obs[KEY][CHEF] == {"P1"}, a.tower_obs[KEY]
assert len(a.seen_towers) == 1, "дедуплікація не спрацювала"

# КВ-бої і не-КВ бої мають ОКРЕМІ набори дедуплікації: спільний означав би, що
# бій, порахований як вежа, потім не порахується як колода.
a = agg_with([ladder(BASE, CHEF, "#P1", T), war(BASE, "#P1", T)])
assert a.uses[KEY] == 1, "КВ-бій зник, бо його час збігся з не-КВ боєм"
assert a.tower_obs[KEY][CHEF] == {"P1"}

# --- 5. ГОЛОВНЕ: одна людина не робить вежу властивістю колоди --------------
# Саме так виглядав найвпевненіший рядок першого заміру: 27 боїв, вежа «100%»,
# і всі 27 боїв однієї людини.
one_guy = [ladder(BASE, CHEF, "#SOLO", "20260905T1010%02d.000Z" % i)
           for i in range(27)]
a = agg_with(one_guy)
assert sum(len(v) for v in a.tower_obs[KEY].values()) == 1, "27 боїв — це 1 гравець"
assert SUMMARY(a.tower_obs[KEY]) == [], "одна людина не мусить давати вежу архетипу"

# --- 6. Досить різних гравців — вежа з'являється -----------------------------
many = [ladder(BASE, CHEF, "#P%d" % i, "20260905T1010%02d.000Z" % i)
        for i in range(M["TOWER_MIN_PLAYERS"])]
tw = SUMMARY(agg_with(many).tower_obs[KEY])
assert tw == [{"id": CHEF, "pl": 10, "share": 100}], tw

# Один гравець менше за поріг — і знову мовчимо. Межа має бути саме тут.
assert SUMMARY(agg_with(many[:-1]).tower_obs[KEY]) == []

# --- 7. Друга вежа: лише коли колода СПРАВДІ ділиться -----------------------
# 8 Принцес проти 4 Кухарів — 33%, реальний вибір, показуємо обидві.
split = ([ladder(BASE, PRINCESS, "#A%d" % i, "20260905T1011%02d.000Z" % i)
          for i in range(8)]
         + [ladder(BASE, CHEF, "#B%d" % i, "20260905T1012%02d.000Z" % i)
            for i in range(4)])
tw = SUMMARY(agg_with(split).tower_obs[KEY])
assert [x["id"] for x in tw] == [PRINCESS, CHEF], tw
assert [x["share"] for x in tw] == [67, 33], tw

# 19 проти 1 — це 5%, хвіст. Поруч із головною він виглядав би як рівноцінний
# вибір, тож другої вежі немає взагалі.
tail = ([ladder(BASE, PRINCESS, "#C%d" % i, "20260905T1013%02d.000Z" % i)
         for i in range(19)]
        + [ladder(BASE, DUCHESS, "#D0", "20260905T101400.000Z")])
tw = SUMMARY(agg_with(tail).tower_obs[KEY])
assert tw == [{"id": PRINCESS, "pl": 19, "share": 95}], tw

# --- 8. Хто грає двома вежами — рахується в обох ----------------------------
both = ([ladder(BASE, PRINCESS, "#E%d" % i, "20260905T1015%02d.000Z" % i)
         for i in range(9)]
        + [ladder(BASE, CHEF, "#E%d" % i, "20260905T1016%02d.000Z" % i)
           for i in range(9)])
per = agg_with(both).tower_obs[KEY]
assert len(per[PRINCESS]) == 9 and len(per[CHEF]) == 9
assert [x["share"] for x in SUMMARY(per)] == [50, 50], SUMMARY(per)

# --- 9. Вежа ліпиться до архетипу за збігом карток, а не за точною колодою ---
# Ладдерна колода відрізняється двома картками — у грі це та сама колода.
near = BASE[:6] + [26000020, 26000021]
mixed = ([war(BASE, "#W%d" % i, "20260906T1010%02d.000Z" % i) for i in range(5)]
         + [ladder(near, CHEF, "#P%d" % i, "20260906T1011%02d.000Z" % i)
            for i in range(M["TOWER_MIN_PLAYERS"])])
a = agg_with(mixed)
assert tuple(sorted(near)) not in a.uses, "ладдерна колода не в меті — так і треба"
arch = a.snapshot(top=5)["arch"][0]
assert arch["ids"] == list(KEY), arch["ids"]
assert arch["tw"] == [{"id": CHEF, "pl": 10, "share": 100}], arch["tw"]

# Колода, схожа менш ніж на 6 карток, до чужого архетипу не липне.
far = [26000030, 26000031, 26000032, 26000033, 26000034, 26000035, 26000036, 26000037]
a = agg_with([war(BASE, "#W%d" % i, "20260907T1010%02d.000Z" % i) for i in range(5)]
             + [ladder(far, DUCHESS, "#Q%d" % i, "20260907T1011%02d.000Z" % i)
                for i in range(12)])
assert a.snapshot(top=5)["arch"][0]["tw"] == [], "чужа вежа приліпилась до архетипу"

# --- 10. Знімок без жодного не-КВ бою: поле є, воно порожнє ------------------
a = agg_with([war(BASE, "#W%d" % i, "20260908T1010%02d.000Z" % i) for i in range(3)])
assert a.snapshot(top=3)["arch"][0]["tw"] == []

print("вежа архетипу: рахуються гравці, а не бої; поріг, друга вежа, склейка з архетипом")
