"""Позначки «це вже спрацювало» не мають жити вічно.

`auto_check_fired` та її сусіди — це робочий стан «сьогодні о 16:20 ми вже
нагадували», а не історія. Але прибирати їх ніхто не прибирав, і в базі лежали
записи піврічної давнини: **78 КБ із 592**, тобто 13% бази, які переписувались
на кожному збереженні задарма.

Чистити безпечно за побудовою: у ключі стоїть ДАТА
(`GQ9VJUCU|2026-03-15|check|16:20`), і ключ за минулий день удруге не
збереться — сьогодні інша дата. Тобто прибрана позначка не може спричинити
повторне нагадування.

Найнебезпечніше тут — надто жадібне прибирання: викинути СВІЖУ позначку
означає нагадати людям удруге за годину. Тому більшість перевірок нижче саме
про те, чого чіпати НЕ можна.
"""
import ast
import io
from datetime import date, timedelta

src = io.open("clan_bot/scheduler.py", encoding="utf-8").read()
tree = ast.parse(src)

WANT_FN = "prune_fired_flags"
WANT_CONST = {"FIRED_FLAGS_KEEP_DAYS", "FIRED_FLAG_SECTIONS"}
picked = [n for n in tree.body
          if (isinstance(n, ast.FunctionDef) and n.name == WANT_FN)
          or (isinstance(n, ast.Assign)
              and any(getattr(t, "id", "") in WANT_CONST for t in n.targets))]
got = {getattr(n, "name", None) or n.targets[0].id for n in picked}
assert {WANT_FN} | WANT_CONST <= got, got


class Log:
    def info(self, *a, **kw):
        pass


def day(delta):
    return (date.today() + timedelta(days=delta)).isoformat()


DB = {
    "auto_check_fired": {
        f"AAA|{day(0)}|check|16:20": True,        # сьогодні — святе
        f"AAA|{day(-1)}|check|16:20": True,       # вчора
        f"AAA|{day(-13)}|check|16:20": True,      # на межі, лишається
        f"AAA|{day(-14)}|check|16:20": True,      # рівно межа — теж лишається
        f"AAA|{day(-15)}|check|16:20": True,      # за межею
        f"AAA|{day(-180)}|check|16:20": True,     # піврічної давнини
    },
    "auto_defense_fired": {
        f"BBB|{day(-200)}|def|12:00": True,
        f"BBB|{day(0)}|def|12:00": True,
    },
    "cw_end_snapshot_fired": {
        f"CCC|{day(-90)}|cw_end_snap": True,
    },
    # Не наша секція — чіпати не можна взагалі.
    "players": {"P1": {"name": "Петро"}},
}

saves = []
ns = {"db": DB, "logger": Log(), "save_db": lambda *a: saves.append(1)}
exec(compile(ast.Module(body=picked, type_ignores=[]), "<p>", "exec"), ns)
prune = ns["prune_fired_flags"]

removed = prune()
assert removed == 4, f"прибрано {removed}, а мало 4"

left = DB["auto_check_fired"]
assert f"AAA|{day(0)}|check|16:20" in left, "викинули СЬОГОДНІШНЮ позначку"
assert f"AAA|{day(-1)}|check|16:20" in left, "викинули вчорашню"
assert f"AAA|{day(-13)}|check|16:20" in left
assert f"AAA|{day(-14)}|check|16:20" in left, "межа має лишатись"
assert f"AAA|{day(-15)}|check|16:20" not in left
assert f"AAA|{day(-180)}|check|16:20" not in left

assert DB["auto_defense_fired"] == {f"BBB|{day(0)}|def|12:00": True}
assert DB["cw_end_snapshot_fired"] == {}
assert DB["players"] == {"P1": {"name": "Петро"}}, "зачепили чужу секцію"
assert len(saves) == 1, "зберігати треба один раз на весь прохід"

# --- Другий прохід нічого не робить ------------------------------------------
# Задача крутиться двічі на добу; вона не має щоразу переписувати базу.
saves.clear()
assert prune() == 0
assert not saves, "порожній прохід усе одно зберіг базу"

# --- Ключі незвичної форми лишаємо -------------------------------------------
# Краще зайвий запис, ніж загублений стан: формат міг змінитись, а ми б тихо
# викидали робочі позначки.
DB["auto_check_fired"] = {
    "без_роздільників": True,
    "AAA|не-дата|check": True,
    "AAA|2026-13-99|check": True,      # схоже на дату, але не вона
    "": True,
}
saves.clear()
assert prune() == 0, "викинули ключ, форму якого не розпізнали"
assert len(DB["auto_check_fired"]) == 4

# --- Порожня чи побита база не валить прохід ---------------------------------
DB["auto_check_fired"] = None
DB.pop("auto_defense_fired")
assert prune() == 0

# --- Ширше вікно прибирає менше, вужче — більше ------------------------------
DB["auto_check_fired"] = {f"AAA|{day(-d)}|check|10:00": True for d in (1, 10, 30, 100)}
assert prune(keep_days=365) == 0, "з річним вікном не мало прибратись нічого"
assert prune(keep_days=5) == 3, "з пʼятиденним вікном мали лишитись лише свіжі"
assert list(DB["auto_check_fired"]) == [f"AAA|{day(-1)}|check|10:00"]

print("позначки: старе прибирається, свіже й нерозпізнане — ні")
