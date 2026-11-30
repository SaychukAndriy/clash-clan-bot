"""Модулі: базова збірка незнімна, додаткові — справді гаснуть.

Перевіряємо не лише прапорець, а й наслідок: які команди зникають із меню чату.
"""
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({
    "clans": {"AAA": {"tag": "AAA", "name": "Клан", "language": "uk",
                      "main_chat_id": -100111}},
    "bot_instances": {"-100111": "AAA"},
}, open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot.clan_api import is_module_enabled  # noqa: E402
from clan_bot.modules_registry import (  # noqa: E402
    CORE_MODULE_IDS, OPTIONAL_MODULE_IDS, COMMAND_MODULE, MODULES,
)
from clan_bot.templates_db import db  # noqa: E402
from clan_bot.handlers_commands import hidden_commands_for_chat  # noqa: E402

conf = db["clans"]["AAA"]

# 1. Базова збірка увімкнена завжди — навіть якщо в конфізі стоїть False.
conf["modules_enabled"] = {m: False for m in CORE_MODULE_IDS}
for m in CORE_MODULE_IDS:
    assert is_module_enabled(conf, m), f"базовий модуль {m} вдалося вимкнути"
assert hidden_commands_for_chat(-100111) == set(), "базова збірка ховає команди"

# 2. Клан без налаштувань має все — новий модуль не має нічого відбирати.
conf["modules_enabled"] = {}
for m in OPTIONAL_MODULE_IDS:
    assert is_module_enabled(conf, m), f"{m} вимкнений за замовчуванням"

# 3. Вимкнений додатковий ховає рівно свої команди й нічиї більше.
conf["modules_enabled"] = {"alliance": False}
hidden = hidden_commands_for_chat(-100111)
assert hidden == {"rotation_all", "alliance_week"}, hidden
assert not is_module_enabled(conf, "alliance")
assert is_module_enabled(conf, "dm_reminders"), "зачепили сусідній модуль"

# Скликання перевели в базову збірку — його команду вимкнути вже не можна.
conf["modules_enabled"] = {"alliance": False, "roll_call": False}
assert hidden_commands_for_chat(-100111) == {"rotation_all", "alliance_week"}
assert is_module_enabled(conf, "roll_call"), "базовий модуль вимкнувся"

# 4. Чужий чат нічого не ховає — конфігу немає, отже й модулів немає.
assert hidden_commands_for_chat(-999999) == set()

# 5. Жодна команда базової збірки не потрапила в мапу вимикання: інакше її можна
#    було б згасити через модуль, який нібито не вимикається.
core_cmds = {c for m in MODULES if m.get("core") for c in m["commands"]}
assert not (core_cmds & set(COMMAND_MODULE)), core_cmds & set(COMMAND_MODULE)

# 6. Кожен додатковий модуль або дає команди, або чесно каже, що не дає.
for m in MODULES:
    if m.get("core"):
        continue
    assert "commands" in m, m["id"]
    for c in m["commands"]:
        assert COMMAND_MODULE[c] == m["id"], (c, COMMAND_MODULE[c])

print(f"модулі: базових {len(CORE_MODULE_IDS)}, додаткових {len(OPTIONAL_MODULE_IDS)} — усі перевірки пройдено")
