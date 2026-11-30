"""Задовге повідомлення має дійти частинами, а не зникнути.

Telegram відхиляє повідомлення довші за 4096 символів — і не надсилає його
ЗОВСІМ. У чаті тиша, помилка лише в лозі:

    Error sending temp message: Bad Request: message is too long

Саме так `/help` не працював **ніколи**: українська довідка це 5917 символів.
Тобто команда падала при кожному виклику з першого дня, а дізнались ми про це
від людини, а не з логів.

Ріжемо ПО РЯДКАХ, і це не дрібниця: у наших повідомленнях розмітка (<b>,
<code>) не переходить із рядка в рядок, тож розрив на \\n не може лишити
незакритий тег. Різати наосліп означало б замінити одну помилку іншою —
«can't parse entities».
"""
import ast
import io

src = io.open("clan_bot/clan_api.py", encoding="utf-8").read()
tree = ast.parse(src)

picked = [n for n in tree.body
          if (isinstance(n, ast.FunctionDef) and n.name == "split_for_telegram")
          or (isinstance(n, ast.Assign)
              and any(getattr(t, "id", "") == "TG_MESSAGE_LIMIT" for t in n.targets))]
assert len(picked) == 2, [getattr(n, "name", n) for n in picked]

ns = {}
exec(compile(ast.Module(body=picked, type_ignores=[]), "<s>", "exec"), ns)
split = ns["split_for_telegram"]
LIMIT = ns["TG_MESSAGE_LIMIT"]

assert LIMIT <= 4096, "межа має бути НИЖЧОЮ за ліміт Telegram, із запасом"

# --- 1. Коротке лишається одним шматком -------------------------------------
assert split("привіт") == ["привіт"]
assert split("") == [""]
assert split(None) == [""]

# --- 2. Довге ріжеться, і жодна частина не перевищує межу -------------------
lines = [f"• рядок номер {i} з якимось текстом усередині" for i in range(400)]
text = "\n".join(lines)
parts = split(text)
assert len(parts) > 1, "довгий текст не розбився"
for p in parts:
    assert len(p) <= LIMIT, f"частина завдовжки {len(p)} перевищує межу {LIMIT}"

# --- 3. Нічого не загубилось і не подвоїлось --------------------------------
# Найважливіша перевірка: склеївши назад, маємо отримати те саме.
assert "\n".join(parts) == text, "після склеювання текст не збігається з вихідним"

# --- 4. Розрив тільки між рядками -------------------------------------------
# Інакше розмітка поїде: незакритий <b> ламає весь HTML частини.
for p in parts[:-1]:
    assert not p.endswith("\n"), "частина закінчується порожнім рядком"
for p in parts:
    assert p.count("<b>") == p.count("</b>"), "розрив залишив незакритий тег"

# --- 5. Один нескінченний рядок ріжеться жорстко ----------------------------
# Некрасиво, але краще негарний перенос, ніж повідомлення, якого не буде.
one = "х" * (LIMIT * 2 + 5)
parts = split(one)
assert all(len(p) <= LIMIT for p in parts), [len(p) for p in parts]
assert "".join(parts) == one, "жорсткий розріз загубив символи"

# --- 6. Довгий рядок посеред звичайних --------------------------------------
mixed = "початок\n" + "у" * (LIMIT + 50) + "\nкінець"
parts = split(mixed)
assert all(len(p) <= LIMIT for p in parts), [len(p) for p in parts]
joined = "".join(parts)
assert "початок" in joined and "кінець" in joined, "загубили сусідні рядки"
assert joined.count("у") == LIMIT + 50, "загубили символи довгого рядка"

# --- 7. Рівно на межі — без зайвого розбиття --------------------------------
exact = "я" * LIMIT
assert split(exact) == [exact], "текст рівно на межу розбили дарма"
assert len(split("я" * (LIMIT + 1))) == 2

# --- 8. Справжня довідка тепер проходить ------------------------------------
help_uk = "\n".join(f"• <code>/команда{i}</code> — опис команди номер {i}"
                    for i in range(120))
assert len(help_uk) > 4096, "приклад замалий, перевірка була б порожньою"
for p in split(help_uk):
    assert len(p) <= LIMIT
assert "\n".join(split(help_uk)) == help_uk

print(f"довгі повідомлення: ріжуться по рядках, межа {LIMIT}, нічого не губиться")
