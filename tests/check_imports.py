"""Кожен «from .модуль import ім'я» справді існує (26.09.2026).

Навіщо окрема перевірка. `compileall` бачить лише синтаксис, `check_names.py` — лише
використання невідомих імен. А ось `from .i18n import get_private_chat_ui_lang`, де функція
насправді лежить у `clan_api`, обидва пропускають: синтаксис правильний, ім'я «оголошене».
Падає воно аж у проді й ЛИШЕ коли до того рядка дійшло виконання — імпорт усередині функції
виконується при виклику. Саме так 26.09.2026 «🎮 Це я» валив polling помилкою ImportError,
а помітили це з логів, а не з тестів.

Тому розбір статичний: нічого не імпортуємо (імпорт тягне telebot, реєстрацію обробників і
звернення до мережі), а читаємо, що кожен модуль оголошує на верхньому рівні.
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "clan_bot")


def _module_path(name):
    path = os.path.join(PKG, name.replace(".", os.sep) + ".py")
    return path if os.path.exists(path) else None


def _exports(name, _seen=None):
    """
    Імена, які модуль віддає назовні: визначення, присвоєння й те, що він сам імпортував.

    Зірку (`from .x import *`) розкриваємо рекурсивно — інакше модуль, який лише пере-експортує,
    виглядав би порожнім, і перевірка сипала б хибними скаргами.
    """
    _seen = _seen if _seen is not None else set()
    if name in _seen:
        return set()
    _seen.add(name)
    path = _module_path(name)
    if not path:
        return set()
    out = set()
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    out.add(t.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.add(node.target.id)
        elif isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.asname or a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                if a.name == "*":
                    if node.level == 1 and node.module:
                        out |= {x for x in _exports(node.module, _seen) if not x.startswith("_")}
                else:
                    out.add(a.asname or a.name)
    return out


bad = []
checked = 0
for fname in sorted(os.listdir(PKG)):
    if not fname.endswith(".py"):
        continue
    src = open(os.path.join(PKG, fname), encoding="utf-8").read()
    for node in ast.walk(ast.parse(src, filename=fname)):
        if not isinstance(node, ast.ImportFrom) or node.level != 1 or not node.module:
            continue
        if _module_path(node.module) is None:   # пакет або тека — не наша справа
            continue
        have = _exports(node.module)
        for alias in node.names:
            if alias.name == "*":
                continue
            checked += 1
            if alias.name not in have:
                bad.append(f"{fname}:{node.lineno} — {node.module}.{alias.name} не існує")

assert not bad, "биті імпорти:\n  " + "\n  ".join(bad)
print(f"імпорти: перевірено {checked} імен — усі на місці")
sys.exit(0)
