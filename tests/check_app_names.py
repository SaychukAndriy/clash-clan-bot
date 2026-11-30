"""Імена верхнього рівня в miniapp/app.py не перекривають одне одного.

15.09.2026 спіймано: функцію `_bot_username()` (посилання-запрошення в альянс)
нижче у файлі затер словник `_bot_username = {...}` для «Поділитися» — і
«Запросити клан» падав 500. Python про таке не попереджає, compileall мовчить,
а check_names бачить лише забуті імпорти. Тому стережемо окремо: одне ім'я —
одне оголошення (функція, клас або присвоєння) на весь файл.
"""
import ast
import collections
import io

for path in ("miniapp/app.py",):
    tree = ast.parse(io.open(path, encoding="utf-8").read())
    seen = collections.defaultdict(list)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            # Обробники FastAPI з однаковим ім'ям — теж погано, але маршрут живе в декораторі.
            seen[node.name].append(("def", node.lineno))
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    seen[t.id].append(("=", node.lineno))
    clash = {name: v for name, v in seen.items()
             if any(k == "def" for k, _ in v) and len(v) > 1}
    assert not clash, f"{path}: ім'я оголошено кілька разів: {clash}"

print("імена застосунку: функції не перекриті присвоєннями — усі перевірки пройдено")
