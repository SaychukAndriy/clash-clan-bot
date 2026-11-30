"""Персональне меню: у звичайній групі пробуємо РАЗ, а не на кожного.

Telegram не вміє `BotCommandScopeChatMember` у звичайних групах — лише в
супергрупах, — і каже про це оманливо: «group chat was upgraded to a supergroup
chat», хоча жодного переїзду не було. Через це в лозі роками накопичувались
десятки попереджень на кожен перезапуск, і виглядало це як мертві чати.
Перевірено дослідом на бойовому боті: у супергрупі та сама область працює.

Тут стережемо саме наслідок: після першої такої відповіді бот більше не ходить
у цей чат, а справжні збої й далі видно.

Функцію беремо СПРАВЖНЮ — вирізаємо з файла, а не переписуємо.
"""
import ast
import hashlib
import io
import sys

src = io.open("clan_bot/handlers_commands.py", encoding="utf-8").read()
tree = ast.parse(src)

nodes = [n for n in tree.body
         if isinstance(n, ast.FunctionDef) and n.name == "sync_member_command_menu"]
assert nodes, "функцію не знайдено"

# Константи поруч із нею — теж справжні.
consts = [n for n in tree.body
          if isinstance(n, ast.Assign)
          and any(getattr(t, "id", "") in ("_NO_MEMBER_SCOPE_CHATS", "_MEMBER_SCOPE_IMPOSSIBLE")
                  for t in n.targets)]
assert len(consts) == 2, [ast.dump(c) for c in consts]


class FakeBot:
    def __init__(self, error=None):
        self.error = error
        self.calls = 0

    def _do(self, *a, **kw):
        self.calls += 1
        if self.error:
            raise Exception(self.error)

    set_my_commands = _do
    delete_my_commands = _do


class FakeLog:
    def __init__(self):
        self.warnings = []
        self.debugs = []

    def warning(self, *a, **kw):
        self.warnings.append(a[0] if a else "")

    def debug(self, *a, **kw):
        self.debugs.append(a[0] if a else "")


class FakeScope:
    def __init__(self, **kw):
        pass


def build(error):
    ns = {
        "types": type("T", (), {"BotCommandScopeChatMember": FakeScope}),
        "bot": FakeBot(error),
        "logger": FakeLog(),
        "COMMANDS_ADMIN_UK": [],
        "COMMANDS_ADMIN_EN": [],
        "reception_chat_ids": lambda: set(),   # приймалень немає — поведінка як доти
    }
    exec(compile(ast.Module(consts + nodes, []), "x", "exec"), ns)
    return ns


# --- 1. Звичайна група: пробуємо один раз на чат, не на кожного учасника ---
ns = build("A request ... Bad Request: group chat was upgraded to a supergroup chat")
fn = ns["sync_member_command_menu"]
for uid in (1, 2, 3, 4, 5):
    fn(-5000000003, uid, True)
assert ns["bot"].calls == 1, f"звернень до Telegram: {ns['bot'].calls}, мало бути 1"
assert not ns["logger"].warnings, ns["logger"].warnings
assert len(ns["logger"].debugs) == 1, ns["logger"].debugs

# Інший чат — свій окремий шанс: пропуск не має розповзатись на всіх.
fn(-1002400000004, 1, True)
assert ns["bot"].calls == 2, ns["bot"].calls

# --- 2. Бота в чаті немає — так само один раз ------------------------------
ns = build("A request ... Bad Request: chat not found")
fn = ns["sync_member_command_menu"]
for uid in (1, 2, 3):
    fn(-1003690692019, uid, True)
assert ns["bot"].calls == 1, ns["bot"].calls
assert not ns["logger"].warnings, ns["logger"].warnings

# --- 2b. Бота вигнали або групу видалено — теж один раз --------------------
# Ці дві причини я спершу проґавив: після першого фіксу лог став тихішим, але
# не тихим, і лишились саме вони.
for err in ("Forbidden: bot was kicked from the group chat",
            "Forbidden: the group chat was deleted"):
    ns = build(err)
    fn = ns["sync_member_command_menu"]
    for uid in (1, 2, 3, 4):
        fn(-5200000010, uid, True)
    assert ns["bot"].calls == 1, (err, ns["bot"].calls)
    assert not ns["logger"].warnings, (err, ns["logger"].warnings)

# --- 3. Справжній збій і далі видно, і далі повторюється -------------------
# Інакше «тихіше в лозі» перетворилось би на «нічого не видно».
ns = build("A request ... Error code: 429. Description: Too Many Requests")
fn = ns["sync_member_command_menu"]
for uid in (1, 2, 3):
    fn(-1002400000004, uid, True)
assert ns["bot"].calls == 3, f"збій проковтнули: звернень {ns['bot'].calls}"
assert len(ns["logger"].warnings) == 3, ns["logger"].warnings

# --- 4. Коли все добре — жодних скарг --------------------------------------
ns = build(None)
fn = ns["sync_member_command_menu"]
fn(-1002400000004, 1, True)
fn(-1002400000004, 2, False)
assert ns["bot"].calls == 4, ns["bot"].calls   # по два виклики на кожного (uk + en)
assert not ns["logger"].warnings and not ns["logger"].debugs

# --- 5. Відбиток: зайвий прохід по 110 меню на кожен старт -----------------
# Кожен деплой бот слав у Telegram 220 запитів (110 меню × дві мови) і тримав
# мережу зайнятою 6–10 секунд. Деплоїв буває десяток на день, тож у ці вікна
# бот відповідав людям помітно повільніше. Відбиток лишає прохід тільки тоді,
# коли він справді щось змінить.
fp_nodes = [n for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "_member_menu_fingerprint"]
assert fp_nodes, "функцію відбитка не знайдено"


class Cmd:
    def __init__(self, command, description):
        self.command, self.description = command, description


def fingerprint(chat_admins, commands):
    ns = {"hashlib": hashlib, "logger": FakeLog(), "reception_chat_ids": lambda: set(),
          "COMMANDS_ADMIN_UK": commands, "COMMANDS_ADMIN_EN": commands}
    exec(compile(ast.Module(body=fp_nodes, type_ignores=[]), "<fp>", "exec"), ns)
    return ns["_member_menu_fingerprint"](chat_admins)


CMDS = [Cmd("cw", "статистика"), Cmd("rotation", "ротація")]
ROLES = {"-100500": {"owner": [1], "admin": [2, 3]}}

base = fingerprint(ROLES, CMDS)
assert base, "відбиток порожній — прохід ніколи не пропускався б"

# Ті самі дані, інший порядок ключів — той самий відбиток. Інакше пропуск не
# спрацьовував би ніколи, бо порядок у JSON не гарантований.
assert fingerprint({"-100500": {"admin": [3, 2], "owner": [1]}}, CMDS) == base

# Нова роль — прохід потрібен.
assert fingerprint({"-100500": {"owner": [1], "admin": [2, 3, 4]}}, CMDS) != base

# Новий чат — теж.
assert fingerprint({**ROLES, "-100600": {"owner": [9]}}, CMDS) != base

# І найважливіше: змінився САМ список команд. Без цього нова команда не доїхала
# б до тих, у кого меню вже виставлене, — а це рівно та хвороба, яку прохід
# лікує, і мовчазний пропуск був би гіршим за зайві 220 запитів.
assert fingerprint(ROLES, CMDS + [Cmd("alliance_week", "звіт альянсу")]) != base
assert fingerprint(ROLES, [Cmd("cw", "інший опис"), CMDS[1]]) != base

print("персональне меню: у звичайній групі один раз, справжні збої видно, зайвий прохід пропускається")
