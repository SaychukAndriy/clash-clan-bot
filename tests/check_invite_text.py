"""Запрошення в чат має покликати ВСІХ, кого воно стосується.

Це повідомлення шле сорук тим, кому бот не може написати в приват (Telegram не
дозволяє боту писати першим). Сенс його рівно один: щоб кожен @юзернейм у
тексті став справжньою згадкою й людина отримала сповіщення — Telegram робить
це сам, навіть якщо бот не знає її числового id.

Тому список тут НЕ можна обрізати. Було «@a, @b, …, ще 14» — і ті 14 нічого не
бачили. З 26.09.2026 запрошення ріжеться на повідомлення по INVITE_CHUNK (7)
людей, кожне зі своїм закликом і кнопкою, — але загубитись не має ніхто.

Друга річ, яку легко проґавити: у списку недосяжних лежать не лише @юзернейми.
У кого його немає — стоїть ІГРОВЕ імʼя, і воно нікого не сповістить. Змішати
їх із тегованими означає пообіцяти, що покликано всіх.

Третя: тим, хто заблокував бота, потрібен інший заклик — розблокувати, а не
«почати діалог».
"""
import ast
import io

src = io.open("clan_bot/dm_reminders.py", encoding="utf-8").read()
tree = ast.parse(src)

WANT = {"_names_line", "build_invite_messages"}
picked = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in WANT]
picked += [n for n in tree.body if isinstance(n, ast.Assign)
           and any(getattr(t, "id", None) == "INVITE_CHUNK" for t in n.targets)]
assert {getattr(n, "name", "INVITE_CHUNK") for n in picked} == WANT | {"INVITE_CHUNK"}, picked

ns = {"html": __import__("html"), "tr": lambda lang, uk, en: uk,
      "DM_REPORT_NAMES_LIMIT": 8}
exec(compile(ast.Module(body=picked, type_ignores=[]), "<i>", "exec"), ns)
names_line = ns["_names_line"]
invite = ns["build_invite_messages"]
CHUNK = ns["INVITE_CHUNK"]
assert CHUNK == 7, "по 7 людей на повідомлення — так хоче користувач"


def mentions(text):
    return [w.strip(",.") for w in text.split() if w.startswith("@")]


MANY = ["@u%02d" % i for i in range(22)]

# --- 1. Звіт соруку далі обрізає -------------------------------------------
line = names_line(MANY, "uk")
assert "@u07" in line and "@u08" not in line, line
assert "ще 14" in line, line

# --- 2. Запрошення НЕ губить нікого й ріже по 7 -----------------------------
msgs = invite(MANY, [], "uk")
assert len(msgs) == 4, [m[0] for m in msgs]   # 7 + 7 + 7 + 1
got = [m for text, _ in msgs for m in mentions(text)]
assert got == MANY, f"загубили або переставили: {set(MANY) - set(got)}"
assert all(len(mentions(t)) <= CHUNK for t, _ in msgs)
assert all(btn for _, btn in msgs), "під кожним повідомленням із тегами — кнопка «Це я»"
assert all("ще " not in t for t, _ in msgs), "запрошення все ще скорочує список"
assert all("Напишіть боту" in t for t, _ in msgs), "у кожному повідомленні свій заклик"

# --- 3. Ті, кого не сповістити, — окремо, наприкінці й без кнопки -------------
msgs = invite(["@petro", "Крисаня", "@maria", "(_~Tem.4ik~_)"], [], "uk")
assert [b for _, b in msgs] == [True, False], msgs
tagged_text, plain_text = msgs[0][0], msgs[1][0]
assert "@petro" in tagged_text and "@maria" in tagged_text
assert "Крисаня" not in tagged_text, "нетегабельні потрапили в повідомлення з тегами"
assert "вручну" in plain_text and "Крисаня" in plain_text and "Tem.4ik" in plain_text
assert "@petro" not in plain_text and "@maria" not in plain_text, "тегабельні потрапили в рядок «покликати нічим»"

# --- 4. Заблокованим — свій заклик ------------------------------------------
msgs = invite(["@a"], ["@blocked1", "@blocked2", "Безнік"], "uk")
texts = [t for t, _ in msgs]
assert "Напишіть боту" in texts[0] and "@a" in texts[0] and "@blocked1" not in texts[0]
assert "заблокували" in texts[1] and "@blocked1" in texts[1] and "@blocked2" in texts[1]
assert "Безнік" in texts[2] and "вручну" in texts[2]

# --- 5. Крайні випадки -------------------------------------------------------
assert invite([], [], "uk") == [], "нікого кликати — жодного повідомлення"
only_plain = invite(["Хтось"], [], "uk")
assert len(only_plain) == 1 and only_plain[0][1] is False and "вручну" in only_plain[0][0]

# --- 6. Розмітка в імені не ламає HTML ---------------------------------------
evil = invite(["<b>злий</b>"], [], "uk")[0][0]
assert "<b>злий</b>" not in evil and "&lt;b&gt;" in evil, evil

# --- 7. Кожне повідомлення влазить у ліміт Telegram --------------------------
big = invite(["@nickname_long_%02d" % i for i in range(50)], ["@blk%02d" % i for i in range(50)], "uk")
assert all(len(t) < 4096 for t, _ in big)

print("запрошення: кличе всіх по 7, заблокованим свій заклик, нетегабельних окремо, у ліміт влазить")
