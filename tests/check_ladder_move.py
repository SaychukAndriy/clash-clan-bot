"""Перенесення клану по сходинках — арифметика, на якій тримається ротація.

Тут найлегше зламати тихо: клан переїде, а «сусідня сходинка» почне означати
не те, що видно на екрані. Тому перевіряємо не лише результат, а й інваріанти
після КОЖНОЇ операції:

- порядок списку йде за зростанням `group`;
- номери щільні (0, 1, 2…) — на «найближчому більшому» тримається ротація;
- кланів рівно стільки ж, скільки було, і кожен один раз.

Функція чиста (списки на вході й виході, жодної БД), тож перевіряти її можна
просто й швидко — саме тому вона й винесена окремо.
"""
import sys

sys.path.insert(0, ".")
from clan_bot.alliance import (  # noqa: E402
    ladder_from_steps,
    move_clan_in_ladder,
    steps_from_ladder,
)


def L(*pairs):
    """Сходинки списком: L(('A',0), ('B',1), ('C',1))."""
    return [{"tag": t, "name": t, "group": g} for t, g in pairs]


def shape(tiers):
    """(тег, номер сходинки) — зручно порівнювати очима в помилці."""
    return [(t["tag"], t["group"]) for t in tiers]


def check_invariants(tiers, expect_count):
    groups = [t["group"] for t in tiers]
    assert groups == sorted(groups), f"порядок збився: {shape(tiers)}"
    uniq = sorted(set(groups))
    assert uniq == list(range(len(uniq))), f"номери не щільні: {shape(tiers)}"
    tags = [t["tag"] for t in tiers]
    assert len(tags) == len(set(tags)) == expect_count, f"клани загубились: {tags}"


BASE = L(("PROSTIR", 0), ("DEF", 2), ("EAGLE", 2), ("UA", 3), ("TEAM", 3), ("FAMILY", 4))

# --- 0. Сходинки видно правильно ------------------------------------------
steps = steps_from_ladder(BASE)
assert [[t["tag"] for t in s] for s in steps] == [
    ["PROSTIR"], ["DEF", "EAGLE"], ["UA", "TEAM"], ["FAMILY"]
], steps

# Перенумерація сама по собі: діри 0,2,3,4 стають 0,1,2,3, порядок той самий.
dense = ladder_from_steps(steps)
assert shape(dense) == [("PROSTIR", 0), ("DEF", 1), ("EAGLE", 1),
                        ("UA", 2), ("TEAM", 2), ("FAMILY", 3)], shape(dense)
check_invariants(dense, 6)

# --- 1. «Нарівні» — два клани на одній сходинці ---------------------------
out, err = move_clan_in_ladder(BASE, "EAGLE", "join", "UA")
assert not err, err
check_invariants(out, 6)
g = {t["tag"]: t["group"] for t in out}
assert g["EAGLE"] == g["UA"] == g["TEAM"], shape(out)
# Defenders лишився сам — його сходинка не зникла, але стала одинарною.
assert g["DEF"] < g["EAGLE"] and g["PROSTIR"] < g["DEF"], shape(out)

# --- 2. «Вище» — нова сходинка над опорою ---------------------------------
out, err = move_clan_in_ladder(BASE, "DEF", "above", "UA")
assert not err, err
check_invariants(out, 6)
g = {t["tag"]: t["group"] for t in out}
assert g["DEF"] > g["UA"] == g["TEAM"], shape(out)
assert g["DEF"] < g["FAMILY"], "перестрибнув найсильніший клан"
# Eagle лишився сам на своїй сходинці — і вона перенумерувалась щільно.
assert g["EAGLE"] < g["UA"], shape(out)

# --- 3. «Нижче» — нова сходинка під опорою --------------------------------
out, err = move_clan_in_ladder(BASE, "FAMILY", "below", "DEF")
assert not err, err
check_invariants(out, 6)
g = {t["tag"]: t["group"] for t in out}
assert g["PROSTIR"] < g["FAMILY"] < g["DEF"] == g["EAGLE"], shape(out)

# --- 4. Сходинка, що спорожніла, зникає ------------------------------------
out, err = move_clan_in_ladder(BASE, "FAMILY", "join", "PROSTIR")
assert not err, err
check_invariants(out, 6)
assert len(set(t["group"] for t in out)) == 3, shape(out)   # було 4 сходинки

# --- 5. Ланцюжок перенесень не накопичує сміття ----------------------------
cur = BASE
for tag, mode, anchor in [
    ("DEF", "above", "FAMILY"), ("EAGLE", "join", "DEF"),
    ("UA", "below", "PROSTIR"), ("TEAM", "join", "UA"),
    ("FAMILY", "above", "DEF"), ("PROSTIR", "below", "TEAM"),
]:
    cur, err = move_clan_in_ladder(cur, tag, mode, anchor)
    assert not err, (tag, mode, anchor, err)
    check_invariants(cur, 6)

# --- 6. Погані вхідні дані — відмова, а не зіпсований список ---------------
for tag, mode, anchor, why in [
    ("DEF", "join", "DEF", "опора сам собі"),
    ("НЕМА", "join", "UA", "невідомий клан"),
    ("DEF", "join", "НЕМА", "невідома опора"),
    ("DEF", "вбік", "UA", "невідомий спосіб"),
    ("", "join", "UA", "порожній клан"),
    (None, "join", "UA", "None замість клану"),
]:
    out, err = move_clan_in_ladder(BASE, tag, mode, anchor)
    assert out is None and err, why
# Початковий список не зачепило жодною з невдалих спроб.
assert shape(BASE) == [("PROSTIR", 0), ("DEF", 2), ("EAGLE", 2),
                       ("UA", 3), ("TEAM", 3), ("FAMILY", 4)], shape(BASE)

# --- 7. Альянс із двох кланів теж має працювати ----------------------------
two = L(("A", 0), ("B", 1))
out, err = move_clan_in_ladder(two, "B", "join", "A")
assert not err and len(set(t["group"] for t in out)) == 1, shape(out)
out, err = move_clan_in_ladder(out, "B", "above", "A")
assert not err and shape(out) == [("A", 0), ("B", 1)], shape(out)

print("сходинки: перенесення, перенумерація і запобіжники — усі перевірки пройдено")
