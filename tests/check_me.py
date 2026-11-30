"""`/me`: чий акаунт показати, коли їх кілька.

Доти команда шукала збіг за @юзернеймом і брала ПЕРШИЙ-ЛІПШИЙ (`break` у
циклі). У кого один акаунт, той різниці не помічав; у кого кілька — бачив
статистику не того, і зрозуміти чому було неможливо. На бойовій базі таких
людей 13.

Тепер два правила, і обидва перевіряються тут:

- **шукаємо за `telegram_user_id`, а @юзернейм лише як запасний варіант.**
  Id у Telegram не міняється ніколи; @юзернейм людина міняє будь-коли, і
  звільнений Telegram віддає його комусь іншому — тобто одного дня показав би
  чужу статистику;
- **чат підказує, який акаунт мався на увазі.** Людина пише `/me` у чаті свого
  клану — беремо акаунт із цього клану. На бойовій базі це знімає питання для
  9 із 13, без жодного зайвого дотику. А коли й так неоднозначно — питаємо
  кнопками, а не вгадуємо.
"""
import ast
import io

src = io.open("clan_bot/handlers_commands.py", encoding="utf-8").read()
tree = ast.parse(src)

WANT = {"me_accounts_for", "_me_pick_for_chat"}
picked = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in WANT]
assert {n.name for n in picked} == WANT, [n.name for n in picked]

CHAT_A, CHAT_B, CHAT_NONE = -100111, -100222, -100999
DB = {
    "players": {
        # одна людина — два акаунти в РІЗНИХ кланах (найчастіший випадок)
        "T1": {"name": "Основний", "in_clan": True, "clan_tag": "AAA",
               "telegram_user_id": 11, "tg": "@petro"},
        "T2": {"name": "Другий", "in_clan": True, "clan_tag": "BBB",
               "telegram_user_id": 11, "tg": "@petro"},
        # два акаунти в ОДНОМУ клані — тут чат не допоможе
        "T3": {"name": "Перша гра", "in_clan": True, "clan_tag": "AAA",
               "telegram_user_id": 22},
        "T4": {"name": "Друга гра", "in_clan": True, "clan_tag": "AAA",
               "telegram_user_id": 22},
        # прив'язаний лише за @юзернеймом
        "T5": {"name": "Старенький", "in_clan": True, "clan_tag": "AAA",
               "tg": "@marichka"},
        # вийшов зі складу — не показувати взагалі
        "T6": {"name": "Колишній", "in_clan": False, "clan_tag": "AAA",
               "telegram_user_id": 33, "tg": "@kolyshnii"},
        # чужа людина
        "T7": {"name": "Інший", "in_clan": True, "clan_tag": "AAA",
               "telegram_user_id": 44, "tg": "@inshyi"},
    },
}

CONFS = {CHAT_A: {"tag": "AAA"}, CHAT_B: {"tag": "BBB"}, CHAT_NONE: None}
ns = {
    "db": DB,
    "normalize_tag": lambda t: str(t or "").replace("#", "").upper(),
    "get_clan_config_by_chat": lambda cid: CONFS.get(cid),
}
exec(compile(ast.Module(body=picked, type_ignores=[]), "<m>", "exec"), ns)
accounts = ns["me_accounts_for"]
pick = ns["_me_pick_for_chat"]


class U:
    def __init__(self, uid, username=None):
        self.id = uid
        self.username = username


# --- 1. Пошук: id головніший за @юзернейм -----------------------------------
assert sorted(accounts(U(11, "petro"))) == ["T1", "T2"]
assert sorted(accounts(U(22))) == ["T3", "T4"], "знайшли лише за id — правильно"
assert accounts(U(99, "marichka")) == ["T5"], "запасний шлях за @юзернеймом не працює"

# Найважливіше: чужий @юзернейм НЕ має переважити власний id. Так буває, коли
# людина взяла звільнений нік іншої — Telegram це дозволяє.
DB["players"]["T7"]["tg"] = "@petro"          # тепер нік збігається з чужим
assert sorted(accounts(U(11, "petro"))) == ["T1", "T2"], (
    "за @юзернеймом підтягнувся чужий акаунт, хоч у людини є власний id"
)
DB["players"]["T7"]["tg"] = "@inshyi"

# Хто вийшов зі складу — не рахується.
assert accounts(U(33, "kolyshnii")) == []
# Незнайомець — нічого.
assert accounts(U(777, "nobody")) == []
# Порожній користувач не валить пошук.
assert accounts(U(None, None)) == []

# --- 2. Вибір: чат вирішує, коли може ---------------------------------------
two = ["T1", "T2"]
assert pick(two, CHAT_A) == "T1", "у чаті клану AAA мав бути акаунт із AAA"
assert pick(two, CHAT_B) == "T2", "у чаті клану BBB мав бути акаунт із BBB"

# Один акаунт — питати нема про що, хай навіть чат чужий.
assert pick(["T1"], CHAT_B) == "T1"
assert pick(["T1"], CHAT_NONE) == "T1"

# --- 3. Коли чат НЕ вирішує — чесно кажемо «не знаю» ------------------------
# Два акаунти в одному клані: обидва підходять, вгадувати не можна.
assert pick(["T3", "T4"], CHAT_A) is None, "мовчки взяли один із двох рівних"
# Приват: клану немає взагалі.
assert pick(two, CHAT_NONE) is None
# Чат клану, у якому в людини немає жодного з цих акаунтів.
assert pick(["T3", "T4"], CHAT_B) is None

print("/me: шукає за id, чат знімає неоднозначність, інакше питає")
