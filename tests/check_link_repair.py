"""Крихка прив'язка має ставати надійною сама, коли id вже відомий.

Прив'язка гравця до Telegram буває двох сортів:

- **надійна** — є `telegram_user_id`. Тільки з ним працюють `/all` (він тегає
  через text_mention по id, і @юзернейм для цього не потрібен зовсім) і
  нагадування в приват;
- **крихка** — є лише `tg` (@юзернейм). Це просто рядок: /all таку людину не
  згадає, а якщо вона змінить @юзернейм, знайти її вже не можна — Bot API не
  вміє шукати за @юзернеймом (перевірено на бойовому боті: «chat not found»).

Але бот роками складає `users_cache` (@юзернейм → id) з КОЖНОГО повідомлення,
яке бачить. Тобто id половини «крихких» лежить поруч — просто ніхто ніколи не
зіставив одне з одним. На бойовій базі це 35 із 51.

Найнебезпечніше тут — переплутати людей: зіставлення йде по рядку, а рядок
збігається легко. Тому основна частина перевірок саме про те, кого чіпати НЕ
можна.
"""
import ast
import io
import sys

src = io.open("clan_bot/scheduler.py", encoding="utf-8").read()
tree = ast.parse(src)
picked = [n for n in tree.body
          if isinstance(n, ast.FunctionDef) and n.name == "attach_known_telegram_ids"]
assert picked, "функцію не знайдено"

# Прибираємо відносний імпорт: він тягне половину пакета, а `normalize_tag`
# тут бере участь лише в рядку лога. Логіку зіставлення це не зачіпає — саме
# вона й перевіряється нижче.
picked[0].body = [n for n in picked[0].body if not isinstance(n, ast.ImportFrom)]


class Log:
    def __init__(self):
        self.info_calls = 0

    def info(self, *a, **kw):
        self.info_calls += 1

    def debug(self, *a, **kw):
        pass


DB = {
    "users_cache": {
        "petro": 111,
        "Marichka": 222,          # у кеші з великої літери
        "kolia": 333,
    },
    "players": {
        # крихкий, id у кеші є → лагодимо
        "P1": {"name": "Петро", "in_clan": True, "tg": "@petro"},
        # той самий випадок, але регістр і собачка різні
        "P2": {"name": "Марічка", "in_clan": True, "tg": "marichka"},
        # уже надійний — не чіпати, навіть якщо кеш каже інше
        "P3": {"name": "Коля", "in_clan": True, "tg": "@kolia",
               "telegram_user_id": 999},
        # крихкий, але id невідомий → лишається крихким
        "P4": {"name": "Мовчун", "in_clan": True, "tg": "@nevidomyi"},
        # вийшов зі складу — не наша справа
        "P5": {"name": "Колишній", "in_clan": False, "tg": "@petro"},
        # без @юзернейма зовсім
        "P6": {"name": "Ніякий", "in_clan": True},
        "P7": {"name": "Порожній рядок", "in_clan": True, "tg": "   "},
    },
}

saves = []
logger = Log()
ns = {"db": DB, "logger": logger, "save_db": lambda *a: saves.append(1),
      "normalize_tag": lambda t: str(t or "").replace("#", "").upper(),
      # Пошук id через Telegram (tg_resolve, 24.11.2026) тут вимкнений — перевіряємо лише кеш.
      "tg_resolve": type("R", (), {"enabled": staticmethod(lambda: False)})}
exec(compile(ast.Module(body=picked, type_ignores=[]), "<a>", "exec"), ns)
attach = ns["attach_known_telegram_ids"]

# --- 1. Лагодить рівно те, що треба ------------------------------------------
fixed = attach()
assert fixed == 2, fixed
assert DB["players"]["P1"]["telegram_user_id"] == 111
assert DB["players"]["P2"]["telegram_user_id"] == 222, "регістр/собачка мають ігноруватись"

# Кого НЕ чіпаємо — тут найлегше зіпсувати чужі дані.
assert DB["players"]["P3"]["telegram_user_id"] == 999, "перезаписали наявний id"
assert "telegram_user_id" not in DB["players"]["P4"], "вигадали id, якого не знаємо"
assert "telegram_user_id" not in DB["players"]["P5"], "чіпаємо того, кого немає в клані"
assert "telegram_user_id" not in DB["players"]["P6"]
assert "telegram_user_id" not in DB["players"]["P7"], "порожній рядок зійшов за @юзернейм"
assert len(saves) == 1, "зберігати треба один раз на весь прохід"

# --- 2. Другий прохід нічого не робить ---------------------------------------
# Задача крутиться раз на 6 годин — вона не має щоразу переписувати базу.
saves.clear()
assert attach() == 0
assert not saves, "порожній прохід усе одно зберіг базу"

# --- 3. Побиті дані в кеші не валять прохід ----------------------------------
DB["users_cache"] = {"petro": "не число", "hto": None, "": 5, "novyi": "777"}
DB["players"]["P8"] = {"name": "Новий", "in_clan": True, "tg": "@novyi"}
DB["players"]["P9"] = {"name": "Битий", "in_clan": True, "tg": "@hto"}
saves.clear()
assert attach() == 1, "id-рядок '777' мав перетворитись на число"
assert DB["players"]["P8"]["telegram_user_id"] == 777
assert "telegram_user_id" not in DB["players"]["P9"]

# --- 4. Порожній кеш — вихід без роботи --------------------------------------
DB["users_cache"] = {}
saves.clear()
assert attach() == 0
assert not saves

print("прив'язки: крихкі лагодяться з кешу, надійні й чужі не чіпаються")
