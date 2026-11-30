"""Емблема й кубки біля назви клану — з бази, а не з API гри.

Екран вибору клану питав API по клану за раз: шість кланів = 3 секунди при
КОЖНОМУ відкритті. Кеш API живе 5 хвилин, а застосунок відкривають раз на
годину — тобто він майже завжди холодний. Заміряно на сервері:

    _clan_head × 6 (послідовно)   2928 мс
    те саме з кешу                   0 мс

Плюс через стелю BADGE_BUDGET_SEC останні клани лишались зовсім без емблеми.

Тепер бот кладе ці два числа в конфіг клану щоразу, коли й так питає API, а
застосунок бере готове. Перевіряємо саме межі цієї домовленості:

- бот пише В ПАМʼЯТЬ і НЕ зберігає базу (інакше вилікували б одну хворобу
  іншою: цю функцію кличуть десятки разів на хвилину);
- застосунок бере збережене й у мережу не ходить;
- прострочене ігнорує — краще зачекати, ніж показати торішню лігу;
- ліга рамки рахується з ТИХ САМИХ кубків, що показані поруч.
"""
import ast
import io
import sys
import time

sys.path.insert(0, ".")

# --- справжній `_remember_clan_head`, вирізаний із clan_api ------------------
src = io.open("clan_bot/clan_api.py", encoding="utf-8").read()
tree = ast.parse(src)
picked = [n for n in tree.body
          if (isinstance(n, ast.FunctionDef) and n.name == "_remember_clan_head")
          or (isinstance(n, ast.Assign)
              and any(getattr(t, "id", "") == "CLAN_HEAD_FRESH_SEC" for t in n.targets))]
assert len(picked) == 2, [getattr(n, "name", n) for n in picked]


class Log:
    def debug(self, *a, **kw):
        pass


DB = {"clans": {"AAA": {"tag": "AAA", "name": "Наш"}}}
saves = []
ns = {"db": DB, "time": time, "logger": Log(),
      "save_db": lambda *a: saves.append(1)}
exec(compile(ast.Module(body=picked, type_ignores=[]), "<head>", "exec"), ns)
remember = ns["_remember_clan_head"]
FRESH = ns["CLAN_HEAD_FRESH_SEC"]

remember("AAA", {"badgeId": 16000021, "clanWarTrophies": 1700, "name": "Наш"})
head = DB["clans"]["AAA"]["head"]
assert head["badge_id"] == 16000021 and head["war_trophies"] == 1700, head
assert head["ts"] > 0
# Найважливіше: диска не торкались. Інакше кожен запит до API гри переписував би
# 1.2 МБ — рівно та хвороба, від якої це й лікує.
assert not saves, "запам'ятовування емблеми зберегло всю базу"

# Клан не наш — не наша й справа. Записувати нікуди.
remember("ЧУЖИЙ", {"badgeId": 1, "clanWarTrophies": 1})
assert set(DB["clans"]) == {"AAA"}, DB["clans"]

# Побиті дані не мають валити запит до API — він потрібен не заради емблеми.
remember("AAA", {"badgeId": "не число", "clanWarTrophies": None})
remember("AAA", {})
assert DB["clans"]["AAA"].get("head") is not None

# --- справжній `_clan_head`, вирізаний із застосунку -------------------------
asrc = io.open("miniapp/app.py", encoding="utf-8").read()
atree = ast.parse(asrc)
fn = [n for n in atree.body if isinstance(n, ast.FunctionDef) and n.name == "_clan_head"]
assert fn, "функцію не знайдено"

from clan_bot.clan_badge import TIER_GLOW, tier_for  # noqa: E402

api_calls = []


def fake_clan_info_request(tag):
    api_calls.append(tag)
    return {"badgeId": 16000099, "clanWarTrophies": 5000}


ans = {"db": DB, "time": time, "logger": Log(), "tier_for": tier_for, "TIER_GLOW": TIER_GLOW,
       "clan_info_request": fake_clan_info_request,
       "normalize_tag": lambda t: str(t or "").replace("#", "").upper(),
       "CLAN_HEAD_FRESH_SEC": FRESH}
exec(compile(ast.Module(body=fn, type_ignores=[]), "<app>", "exec"), ans)
clan_head = ans["_clan_head"]

# --- 1. Свіже зі сховку — у мережу не ходимо --------------------------------
DB["clans"]["AAA"]["head"] = {"badge_id": 16000021, "war_trophies": 1700,
                              "ts": time.time()}
out = clan_head("AAA")
assert not api_calls, "узяв з бази, але все одно сходив в API"
assert out["war_trophies"] == 1700, out
# 1700 кубків — це золото (межі 0 / 600 / 1500 / 3000). Ліга рамки мусить
# рахуватись із ТИХ САМИХ кубків, що поруч на екрані, інакше в клану буде
# рамка однієї ліги й число іншої.
assert out["badge"] == "/badge/gold/16000021.png", out

for trophies, tier in [(0, "bronze"), (599, "bronze"), (600, "silver"),
                       (1499, "silver"), (1500, "gold"), (2999, "gold"),
                       (3000, "legendary"), (9999, "legendary")]:
    DB["clans"]["AAA"]["head"] = {"badge_id": 5, "war_trophies": trophies,
                                  "ts": time.time()}
    assert clan_head("AAA")["badge"] == f"/badge/{tier}/5.png", (trophies, tier)
assert not api_calls, api_calls

# --- 2. Прострочене — питаємо API ------------------------------------------
DB["clans"]["AAA"]["head"] = {"badge_id": 7, "war_trophies": 100,
                              "ts": time.time() - FRESH - 1}
out = clan_head("AAA")
assert api_calls == ["AAA"], "прострочене віддали як свіже"
assert out["war_trophies"] == 5000 and "legendary" in out["badge"], out

# --- 3. Сховку немає зовсім — теж питаємо (як було до всього) ---------------
api_calls.clear()
DB["clans"]["AAA"].pop("head", None)
assert clan_head("AAA")["war_trophies"] == 5000
assert api_calls == ["AAA"]

# --- 4. Емблеми немає — не вигадуємо адресу ---------------------------------
DB["clans"]["AAA"]["head"] = {"badge_id": 0, "war_trophies": 800,
                              "ts": time.time()}
out = clan_head("AAA")
assert out["badge"] == "" and out["war_trophies"] == 800, out

# --- 5. API мовчить — екран однаково має відкритись -------------------------
def boom(tag):
    raise RuntimeError("API гри мовчить")


ans["clan_info_request"] = boom
DB["clans"]["AAA"].pop("head", None)
assert clan_head("AAA") == {"badge": "", "war_trophies": 0, "glow": []}, "збій API — без сяйва"

# Сяйво фону вкладок клану — кольором ліги війни, як рамка емблеми.
DB["clans"]["AAA"]["head"] = {"badge_id": 7, "war_trophies": 3100, "ts": time.time()}
assert clan_head("AAA")["glow"] == list(TIER_GLOW["legendary"])
DB["clans"]["AAA"]["head"] = {"badge_id": 7, "war_trophies": 10, "ts": time.time()}
assert clan_head("AAA")["glow"] == list(TIER_GLOW["bronze"])
print("шапка клану: з бази без мережі, ліга з тих самих кубків, прострочене перепитує")
