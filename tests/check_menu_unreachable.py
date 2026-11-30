"""Кнопка меню: недосяжну людину пакетний обхід не смикає щоразу.

Знайдено 13.09.2026 у лозі: один користувач давав «Bad Request: user not found»
~8 разів на день, щодня. Він утратив роль, бот пробував прибрати йому кнопку
застосунку, Telegram відповідав помилкою (людина ніколи не писала боту або
заблокувала його), кеш через помилку не оновлювався — і наступний обхід пробував
знову. Попередження засмічували лог, який читає панель власника.

Стережемо:
- після постійної помилки пакетний обхід людину пропускає тиждень;
- але якщо вона САМА напише боту, виклик іде як завжди — вона досяжна;
- тимчасова помилка (мережа) нічого не позначає — повтор там доречний;
- успіх знімає позначку.

Функції вирізаємо з файла: модуль тягне весь бот.
"""
import ast
import io
import time

tree = ast.parse(io.open("clan_bot/handlers_commands.py", encoding="utf-8").read())
want = {"sync_private_menu_button", "refresh_staff_menu_buttons"}
nodes = [n for n in tree.body
         if (isinstance(n, ast.FunctionDef) and n.name in want)
         or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in
             ("_PERMANENT_TG_ERRORS", "PRIVATE_MENU_RETRY_SEC") for t in n.targets))]
assert len(nodes) == 4, [getattr(n, "name", None) or n.targets[0].id for n in nodes]


class Log:
    def __init__(self):
        self.warn = []

    def warning(self, *a):
        self.warn.append(a)

    def info(self, *a):
        pass


class Types:
    @staticmethod
    def MenuButtonWebApp(**k):
        return ("webapp", k)

    @staticmethod
    def MenuButtonCommands(**k):
        return ("commands", k)

    @staticmethod
    def WebAppInfo(url):
        return url


class Bot:
    def __init__(self):
        self.calls = []
        self.fail = None

    def set_chat_menu_button(self, chat_id, menu_button):
        self.calls.append(chat_id)
        if self.fail:
            raise Exception(self.fail)


db = {}
bot = Bot()
log = Log()
access = {"ok": False}
saves = {"n": 0}
ns = {"MINIAPP_URL": "https://app", "db": db, "bot": bot, "types": Types,
      "logger": log, "time": time,
      "user_has_clan_access": lambda uid: access["ok"],
      "save_db": lambda data: saves.__setitem__("n", saves["n"] + 1)}
exec(compile(ast.Module(nodes, []), "handlers_commands.py", "exec"), ns)  # noqa: S102
sync, refresh = ns["sync_private_menu_button"], ns["refresh_staff_menu_buttons"]

UID = 7200000009
# Стан, що давав нескінченні повтори: у кеші «кнопка є», прав уже немає.
db["private_menu_button"] = {str(UID): True}

# --- 1. Постійна помилка — позначка, без попередження -----------------------
bot.fail = "A request to the Telegram API was unsuccessful. Error code: 400. " \
           "Description: Bad Request: user not found"
refresh()
assert bot.calls == [UID]
assert str(UID) in db.get("private_menu_unreachable", {}), "недосяжного не позначено"
assert not log.warn, "постійна помилка не мусить засмічувати лог попередженнями"

# --- 2. Наступні пакетні обходи його не смикають ----------------------------
for _ in range(5):
    refresh()
assert bot.calls == [UID], "пакетний обхід знову смикнув недосяжного: %s" % bot.calls

# --- 3. Минув тиждень — пробуємо знову ----------------------------------------
db["private_menu_unreachable"][str(UID)] = int(time.time()) - ns["PRIVATE_MENU_RETRY_SEC"] - 60
refresh()
assert bot.calls == [UID, UID], bot.calls

# --- 4. Людина сама написала боту — виклик іде, успіх знімає позначку -------
bot.fail = None
sync(UID)                                     # шлях обробника повідомлень
assert bot.calls[-1] == UID and len(bot.calls) == 3
assert str(UID) not in db["private_menu_unreachable"], "успіх мав зняти позначку"
assert db["private_menu_button"][str(UID)] is False, "кеш мав оновитись"

# --- 5. Тимчасова помилка — не позначаємо, лишаємо попередження -------------
db["private_menu_button"][str(UID)] = True
bot.fail = "Read timed out"
sync(UID)
assert str(UID) not in db["private_menu_unreachable"], "мережеву помилку не можна вважати постійною"
assert log.warn, "тимчасова помилка мусить лишатись видимою в лозі"

print("кнопка меню: недосяжних не смикаємо щогодини, але людина, що пише боту, досяжна")
