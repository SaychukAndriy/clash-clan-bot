"""«🤖 Складено ботом» у «Топ світу 1000» → КВ-сети (index.html), погоджено 17.09.2026.

Функції вирізаємо зі сторінки й ганяємо в node на підставних колодах. Стережемо:
- у сет ідуть лише колоди, дозволені в КВ (еволюцій ≤2, героїв+чемпіонів ≤2, разом ≤3);
- чотири колоди без жодної спільної картки;
- колоди НЕ повторюються між сетами (23.09.2026: інакше «Сет 1» і «Сет 2» читались як один);
- не більше `cap`.
"""
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
html = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()


def grab(name):
    m = re.search(r"\nfunction " + name + r"\(.*?\n\}\n", html, re.S)
    assert m, f"функцію {name} не знайдено"
    return m.group(0)


code = grab("dkBuildSet") + grab("dkWarLegal") + grab("dkComposeBotSets")
assert "dkWarLegal(a) && !few(a)" in html and "dkRenderWorldWarSets() + dkRenderBotSets(pool)" in html

node = shutil.which("node")
if not node:
    print("bot sets: node немає — пропущено")
    sys.exit(0)


def deck(start, sl=(2, 1, 0), uses=10):
    return {"ids": list(range(start, start + 8)), "sl": list(sl), "uses": uses}


pool = [
    deck(0, uses=100), deck(4, uses=90),            # перетинається з першою
    deck(8, uses=80), deck(16, uses=70), deck(24, uses=60),
    deck(32, sl=(3, 0, 0), uses=55),                # 3 еволюції — у КВ не можна
    deck(40, sl=(1, 1, 2), uses=50),                # героїв+чемпіонів 3 — не можна
    deck(48, uses=40), deck(56, uses=30), deck(64, uses=20), deck(72, uses=10),
]
script = code + """
const pool = %s;
const legal = pool.filter(dkWarLegal);
const sets = dkComposeBotSets(legal, 5);
console.log(JSON.stringify({legalN: legal.length, sets: sets.map(s => s.map(i => legal[i].ids[0]))}));
""" % json.dumps(pool)
out = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
assert out.returncode == 0, out.stderr
res = json.loads(out.stdout)
assert res["legalN"] == 9, res
sets = res["sets"]
assert 1 <= len(sets) <= 5, sets
starts = {d["ids"][0]: d for d in pool}
seen_keys, used_before = set(), set()
for s in sets:
    assert len(s) == 4
    cards = [c for st in s for c in starts[st]["ids"]]
    assert len(cards) == len(set(cards)) == 32, ("спільні картки", s)
    assert 32 not in s and 40 not in s, "недозволена в КВ колода"
    assert not (set(s) & used_before), ("колода повторюється між сетами", s)
    key = tuple(sorted(s))
    assert key not in seen_keys
    seen_keys.add(key)
    used_before.update(s)
assert sets[0][0] == 0, "перший сет — від найпопулярнішої колоди"

# --- прапорець «Моя прокачка» мусить бути В ОБЛАСТІ ВИДИМОСТІ (26.09.2026) --------------------
# `dkGrid(..., byMine)` усередині `dkWorldSetRows`, де параметр зветься `withLvl`, дав
# ReferenceError — і вкладка «Топ світу 1000 → КВ-сети» не малювалась узагалі. Ні `node --check`,
# ні решта тестів такого не бачать: помилка вилазить лише коли виконається саме ця гілка.
FLAGS = ("byMine", "byLvl", "withLvl")
for m in re.finditer(r"\nfunction (dk\w+)\(([^)]*)\)\s*\{", html):
    fname, params = m.group(1), m.group(2)
    body = html[m.end():]
    end = body.find("\nfunction ")
    body = body[:end if end > 0 else len(body)]
    known = {x.strip() for x in params.split(",") if x.strip()}
    known |= set(re.findall(r"(?:const|let|var)\s+(\w+)", body))
    for flag in FLAGS:
        if re.search(r"\b" + flag + r"\b", body) and flag not in known:
            raise AssertionError(f"{fname}: {flag} ужито, але не оголошено ні в параметрах, ні в тілі")

print("bot sets: ok")
