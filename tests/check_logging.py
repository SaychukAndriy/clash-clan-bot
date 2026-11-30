"""Кожен модуль має писати в той лог, який ми читаємо.

Обробник у цьому проєкті висить на логері **"cr_clan_helper"**, і саме його
записи потрапляють у `logs/bot.log`. Той файл читає і людина, і панель власника
(`error_log.py`).

Модуль, який робить звичайний `logging.getLogger(__name__)`, до цього логера НЕ
належить. Наслідок тихий і тому неприємний: `info` зникає зовсім, а `warning`
і `error` у кращому разі йдуть у journalctl, куди ми не дивимось — CLAUDE.md
прямо каже, що дивитись треба в bot.log.

Спіймано на `archive_store`: під час переселення архіву в лозі не було ЖОДНОГО
рядка — ні успіху, ні помилки, — хоч код відпрацював. Я двічі вирішив, що
міграція не запустилась.

Перевірка статична: обхід файлів. Новий модуль підпадає під неї автоматично.
"""
import ast
import io
import os

PKG = "clan_bot"
ROOT_LOGGER = "cr_clan_helper"

bad = []
checked = 0
for fn in sorted(os.listdir(PKG)):
    if not fn.endswith(".py"):
        continue
    path = os.path.join(PKG, fn)
    src = io.open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", None)
        if name != "getLogger":
            continue
        # logging.getLogger(...) — дивимось, ЩО туди передали.
        if not node.args:
            continue
        arg = node.args[0]
        checked += 1
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            if arg.value == ROOT_LOGGER or arg.value.startswith(ROOT_LOGGER + "."):
                continue
            # Чужі бібліотеки глушимо навмисно — це не наш лог.
            if arg.value in ("TeleBot",):
                continue
        if isinstance(arg, ast.Name) and arg.id == "__name__":
            bad.append(f"{fn}: logging.getLogger(__name__)")
            continue
        if isinstance(arg, ast.Constant):
            bad.append(f"{fn}: logging.getLogger({arg.value!r})")

assert checked, "жодного getLogger не знайдено — обхід зламався"
assert not bad, (
    "ці модулі пишуть повз logs/bot.log — використай module_logger(__name__):\n  "
    + "\n  ".join(bad)
)

# І сам помічник має вести саме туди, куди обіцяє.
src = io.open(os.path.join(PKG, "logging_config.py"), encoding="utf-8").read()
tree = ast.parse(src)
node = [n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "module_logger"]
assert node, "module_logger зник"
import logging  # noqa: E402

ns = {"logging": logging}
exec(compile(ast.Module(body=node, type_ignores=[]), "<l>", "exec"), ns)
lg = ns["module_logger"]("clan_bot.archive_store")
assert lg.name == "cr_clan_helper.archive_store", lg.name
assert lg.name.startswith(ROOT_LOGGER + "."), "логер не належить до нашого дерева"
# Довге ім'я з крапками теж має зводитись до останньої частини.
assert ns["module_logger"]("a.b.c.d").name == "cr_clan_helper.d"

print(f"логери: перевірено {checked} викликів, усі пишуть у logs/bot.log")
