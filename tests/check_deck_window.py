"""Мета КВ мусить жити сьогоднішніми боями, а не хвостом минулого сезону.

Скарга (13.09.2026): «уже дві доби, дві КВ, а колоди в меті не міняються».
Перевірено порівнянням двох знімків із різницею у вісім днів: усі 20 архетипів
топу збіглись, майже в тому самому порядку. Причин знайшлось дві.

1. **Старий хвіст.** `battlelog` віддає ~30 останніх боїв УСІХ типів, а
   топ-гравці багато грають ладдер, тож КВ-бої в журналі тягнуться далеко
   назад: найстаріший був 16-денної давнини, ще з попереднього сезону. Збирач
   рахував усі без огляду на дату. Тепер — відсічка за часом (`min_time`), а
   після тижня нового сезону — лише бої цього сезону.

2. **Меншість зникає.** Архетип показує НАЙЧАСТІШУ комбінацію еволюцій. Ice
   Wizard геройським грали в 23 з 106 живих КВ-появ (~22%), і в кожному
   архетипі він меншість — пошук «Маг-герой» знаходив нуль колод. Тепер кожен
   архетип несе частки варіантів (`ev`), і фільтр їх бачить.

Модуль виконуємо з тексту зі стабом логера: імпорт пакета потягнув би telebot.
"""
import ast
import calendar
import io
import os
import time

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
AGG = M["Aggregator"]

ICE, KNIGHT = 26000023, 26000000
DECK = [ICE, KNIGHT, 26000001, 26000002, 28000000, 26000003, 26000004, 28000001]
OTHER = [26000006, 26000007, 26000008, 28000002, 26000010, 26000011, 26000012, 28000003]
KEY = tuple(sorted(DECK))


def stamp(ts):
    return time.strftime("%Y%m%dT%H%M%S.000Z", time.gmtime(ts))


def cards(ids, evo=None):
    evo = evo or {}
    out = []
    for i in ids:
        c = {"id": i, "name": str(i), "level": 15}
        if evo.get(i):
            c["evolutionLevel"] = evo[i]
        out.append(c)
    return out


def war(ts, tag, evo=None, crowns=(1, 0)):
    return {"type": "riverRacePvP", "battleTime": stamp(ts) if ts else None,
            "team": [{"tag": tag, "crowns": crowns[0], "cards": cards(DECK, evo)}],
            "opponent": [{"tag": "#OPP" + tag.lstrip("#"), "crowns": crowns[1],
                          "cards": cards(OTHER)}]}


NOW = time.time()
DAY = 86400

# --- 1. Час бою читається у форматі API ------------------------------------
t = calendar.timegm((2026, 9, 13, 11, 48, 44, 0, 0, 0))
assert M["battle_ts"]({"battleTime": "20260913T114844.000Z"}) == t
assert M["battle_ts"]({"battleTime": ""}) is None
assert M["battle_ts"]({"battleTime": "мотлох"}) is None
assert M["battle_ts"]({}) is None

# --- 2. Відсічка відкидає старий хвіст -------------------------------------
agg = AGG(champion_ids=set(), min_time=NOW - 7 * DAY)
agg.add_battle(war(NOW - 1 * DAY, "#A"))          # свіжий — рахуємо
agg.add_battle(war(NOW - 3 * DAY, "#B"))          # у межах тижня — рахуємо
agg.add_battle(war(NOW - 16 * DAY, "#C"))         # як той, 28.08 — геть
agg.add_battle(war(NOW - 30 * DAY, "#D"))
assert agg.uses[KEY] == 2, agg.uses
assert agg.too_old == 2, agg.too_old
assert agg.battles == 2, "старий бій не мав потрапити в лічильник боїв"

# Бій без часу не губимо мовчки: краще порахувати, ніж пропустити.
agg.add_battle(war(None, "#E"))
assert agg.uses[KEY] == 3

# Без відсічки поводимось як раніше — нічого не відкидаємо.
agg0 = AGG(champion_ids=set())
for d in (1, 3, 16, 30):
    agg0.add_battle(war(NOW - d * DAY, "#P%d" % d))
assert agg0.uses[KEY] == 4 and agg0.too_old == 0

# Знімок каже, від якого моменту рахував і скільки відкинув — щоб «мета не
# міняється» можна було перевірити, а не гадати.
snap = agg.snapshot(top=5)
assert snap["since"] == agg.min_time and snap["too_old"] == 2

# --- 3. Меншість не зникає: частки варіантів -------------------------------
# Чотири гри того самого архетипу: одна з геройським Магом, три зі звичайним.
v = AGG(champion_ids=set())
v.add_battle(war(NOW, "#H1", evo={ICE: 2}))
for i in range(3):
    v.add_battle(war(NOW - i - 1, "#N%d" % i))
arch = v.snapshot(top=5)["arch"][0]
# Найчастіша комбінація — без героя, і так і має бути.
assert not any(e[0] == ICE for e in arch["evo"]), arch["evo"]
# ... але частка героя видна.
assert arch["ev"][str(ICE)] == [25, 25], arch["ev"]
# Картка без жодної еволюції в частки не потрапляє — нема чого показувати.
assert str(KNIGHT) not in arch["ev"], arch["ev"]

# Еволюція (1) і герой (2) рахуються окремо: герой — це теж «з еволюцією».
w = AGG(champion_ids=set())
w.add_battle(war(NOW, "#E1", evo={KNIGHT: 1}))
w.add_battle(war(NOW - 1, "#E2", evo={KNIGHT: 1}))
w.add_battle(war(NOW - 2, "#E3"))
w.add_battle(war(NOW - 3, "#E4"))
arch = w.snapshot(top=5)["arch"][0]
assert arch["ev"][str(KNIGHT)] == [50, 0], arch["ev"]

# Знаменник — УСІ ігри архетипу. Баг, спійманий на живому знімку 13.09.2026:
# архетип №1 не містив Мага зовсім, але одна варіація, що підміняла дві картки
# центру геройським Магом, давала йому «Маг-герой 100%», бо частка рахувалась
# лише серед ігор, де Маг є. Тут: дев'ять ігор центру без Мага й одна варіація з
# ним — частка мусить бути 10%, а не 100%.
VAR = [ICE] + DECK[2:] + [26000040]                  # мінус Knight і одна картка, плюс Маг
VAR = VAR[:8]
assert len(set(VAR) & set(DECK)) >= 6, "варіація мусить ліпитись до того самого архетипу"
den = AGG(champion_ids=set())
for i in range(9):
    den.add_battle({"type": "riverRacePvP", "battleTime": stamp(NOW - i),
                    "team": [{"tag": "#C%d" % i, "crowns": 1,
                              "cards": cards([x for x in DECK if x != ICE] + [26000041])}],
                    "opponent": [{"tag": "#O%d" % i, "crowns": 0, "cards": cards(OTHER)}]})
den.add_battle({"type": "riverRacePvP", "battleTime": stamp(NOW - 20),
                "team": [{"tag": "#V", "crowns": 1, "cards": cards(VAR, {ICE: 2})}],
                "opponent": [{"tag": "#OV", "crowns": 0, "cards": cards(OTHER)}]})
# Суперник у всіх боях однаковий, тож найчастішим архетипом стає ВІН — беремо
# потрібний за вмістом, а не за місцем.
top = next(a for a in den.snapshot(top=5)["arch"] if KNIGHT in a["ids"])
assert ICE not in top["ids"], "центр архетипу не мав містити Мага"
assert top["ev"].get(str(ICE)) == [10, 10], top["ev"]

# Поріг ігор замість «топ-N» (для «Топ світу 500»). Архетип із 3 іграми не
# потрапляє, архетип із 10 — потрапляє, і стеля top його не обрізає.
th = AGG(champion_ids=set())
for i in range(10):
    th.add_battle(war(NOW - i, "#T%d" % i))          # 10 ігор архетипу DECK
RARE = [26000050, 26000051, 26000052, 26000053, 26000054, 26000055, 26000056, 26000057]
for i in range(3):
    th.add_battle({"type": "riverRacePvP", "battleTime": stamp(NOW - 100 - i),
                   "team": [{"tag": "#R%d" % i, "crowns": 1, "cards": cards(RARE)}],
                   "opponent": [{"tag": "#RO%d" % i, "crowns": 0, "cards": cards(OTHER)}]})
kept = th.snapshot(top=100000, min_uses=10)["arch"]
assert any(KNIGHT in a["ids"] for a in kept), "архетип із 10 іграми мусить лишитись"
assert not any(26000050 in a["ids"] for a in kept), "архетип із 3 іграми мусить відсіятись"
assert all(a["uses"] >= 10 for a in kept), [a["uses"] for a in kept]

# --- 4. Справжні КВ-сети топ-гравців світу ---------------------------------
# Функцію вирізаємо з файла: модуль тягне базу бота.
tree = ast.parse(io.open(os.path.join(ROOT, "clan_bot/deck_meta_run.py"),
                         encoding="utf-8").read())
nodes = [n for n in tree.body
         if isinstance(n, ast.FunctionDef) and n.name in ("world_war_sets", "wilson_low")]
ns = {"WORLD_WAR_SETS": 30, "WORLD_SET_MIN_DECKS": 4}
exec(compile(ast.Module(nodes, []), "deck_meta_run.py", "exec"), ns)  # noqa: S102
world_war_sets = ns["world_war_sets"]


class FakeAgg:
    def __init__(self, by_player):
        self.by_player = by_player

    def own_decks(self, only=None):
        allowed = {str(t).upper().lstrip("#") for t in only}
        return {t: d for t, d in self.by_player.items() if t in allowed}


def d(uses, wins, decided, n):
    return {"ids": [n], "uses": uses, "wins": wins, "decided": decided}


fake = FakeAgg({
    "AAA": [d(5, 4, 5, 1), d(4, 3, 4, 2), d(3, 2, 3, 3), d(2, 1, 2, 4), d(1, 1, 1, 5)],
    "BBB": [d(5, 2, 5, 1), d(4, 2, 4, 2), d(3, 1, 3, 3)],  # три колоди — з 17.09 не сет
    "CCC": [d(9, 9, 9, 1), d(9, 9, 9, 2)],                 # лише дві колоди — не сет
    "DDD": [d(1, 1, 1, 1), d(1, 1, 1, 2), d(1, 1, 1, 3), d(1, 1, 1, 4)],  # 4 з 4 — щасливчик
    "EEE": [d(10, 8, 10, 1), d(10, 8, 10, 2), d(10, 7, 10, 3), d(10, 7, 10, 4)],  # 30 з 40
})
rows = world_war_sets(fake, {"AAA": "Alpha", "BBB": "Beta", "CCC": "Gamma", "DDD": "Delta", "EEE": "Echo"})
# Порядок — надійний відсоток: 30 з 40 (0.59) вище за щасливчика 4 з 4 (0.51), а той — за 10 з 14 (0.45).
assert [r["name"] for r in rows] == ["Echo", "Delta", "Alpha"], [r["name"] for r in rows]
alpha = rows[2]
# Сет — чотири НАЙУЖИВАНІШІ: п'ята колода Alpha в нього не входить.
assert len(alpha["decks"]) == 4 and alpha["uses"] == 14, alpha
assert alpha["wins"] == 10 and alpha["decided"] == 14 and alpha["score"] > 0
# Трьох і двох колод — не сет, хоч і з добрими числами.
assert all(r["name"] not in ("Beta", "Gamma") for r in rows)

# --- 5. Рахунок колоди — СВІЙ у кожного гравця -----------------------------
# Баг, знайдений на сетах топ-гравців: троє різних людей мали однаковий рахунок
# 18-4. Лічильники колоди велись по колоді, а не по гравцю, тож кожен, хто грав
# ТІЄЮ САМОЮ точною вісімкою, отримував сумарний рахунок усіх. У наших кланах
# так 6% колод (у Family Ukraine 16 колод у 20 гравців).
own = AGG(champion_ids=set())
own.add_battle(war(NOW, "#ALI", crowns=(1, 0)))                 # Алі виграв
own.add_battle(war(NOW - 1, "#ALI", crowns=(1, 0)))             # і ще раз
own.add_battle(war(NOW - 2, "#BOB", crowns=(0, 1)))             # Боб програв
own.add_battle(war(NOW - 3, "#BOB", evo={ICE: 2}, crowns=(0, 1)))
own.add_battle(war(NOW - 4, "#BOB", evo={ICE: 2}, crowns=(0, 1)))
by = own.own_decks(only=["ALI", "BOB"])
ali, bob = by["ALI"][0], by["BOB"][0]
assert (ali["uses"], ali["wins"], ali["decided"]) == (2, 2, 2), ali
assert (bob["uses"], bob["wins"], bob["decided"]) == (3, 0, 3), bob
# Для мети колода лишається спільною — там рахують колоди, а не людей.
assert own.uses[KEY] == 5 and own.wins[KEY] == 2, (own.uses[KEY], own.wins[KEY])
# Еволюції теж свої: Боб частіше грав Мага героєм, Алі — ні.
assert not any(e[0] == ICE for e in ali["evo"]), ali["evo"]
assert [ICE, 2] in bob["evo"], bob["evo"]

print("вікно колод: старий хвіст відсікається, меншість видна, сети справжні, рахунок свій")
