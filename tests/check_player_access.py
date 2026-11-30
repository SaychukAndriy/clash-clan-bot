"""Гравець дивиться, але нічого не міняє — і не бачить соручого.

У застосунок тепер заходять двоє різних людей: сорук і звичайний гравець свого
клану. Обидва ходять в ОДНІ Й ТІ САМІ екрани, тож межа між ними тримається не
на різних сторінках, а на двох речах — і обидві легко втратити мовчки.

**1. Жоден POST не сміє пускати гравця.** `_view_ctx` пускає обох; `_admin_ctx`
— лише соруків. Досить одному обробнику зміни переїхати з другого на перший, і
гравець зможе перемикати налаштування клану. Помилки при цьому не буде — буде
тиша, і дізнаємось ми про неї від людей.

**2. Чужа причина пропуску — приватна.** Це текст, який людина написала боту
особисто («лежу в лікарні»). Він лежить у тій самій відповіді, що й склад, і
зрізати його треба на СЕРВЕРІ: сховане у верстці видно кожному, хто відкриє
devtools.

Перевіряємо статично — обходом самого файла. Тест не знає, які саме ендпойнти
існують, тому нові підпадають під нього автоматично.
"""
import ast
import io

SRC = "miniapp/app.py"
src = io.open(SRC, encoding="utf-8").read()
tree = ast.parse(src)

VIEW = "_view_ctx"
STRICT = {"_admin_ctx", "_alliance_ctx", "_owner_ctx"}


def route_of(node):
    """('get'|'post', шлях) або None."""
    for d in node.decorator_list:
        if not isinstance(d, ast.Call):
            continue
        attr = getattr(d.func, "attr", "")
        if attr in ("get", "post") and d.args:
            path = getattr(d.args[0], "value", None)
            if isinstance(path, str):
                return attr, path
    return None


def guards_in(node):
    names = set()
    for c in ast.walk(node):
        if isinstance(c, ast.Call):
            n = getattr(c.func, "id", None) or getattr(c.func, "attr", None)
            if n:
                names.add(n)
    return names


endpoints = []
for n in ast.walk(tree):
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
        r = route_of(n)
        if r:
            endpoints.append((r[0], r[1], n.name, guards_in(n)))

assert len(endpoints) > 20, f"знайдено лише {len(endpoints)} ендпойнтів — обхід зламався"

# --- 1. Жодного POST через м'яку перевірку ----------------------------------
leaky = [(p, fn) for meth, p, fn, g in endpoints if meth == "post" and VIEW in g]
assert not leaky, (
    "POST пускає звичайного гравця — він зможе МІНЯТИ дані клану: "
    + ", ".join(f"{p} ({fn})" for p, fn in leaky)
)

# --- 2. Кожен POST таки під суворою перевіркою ------------------------------
# Інакше «не через _view_ctx» задовольнив би й обробник узагалі без перевірок.
# Свою мову й свої обрані колоди людина міняє собі; ролі в чаті ні до чого.
# «Поділитися» — лише СВОЇМ профілем (перевірка за telegram_user_id усередині),
# і нічого в даних клану не міняє.
# «Відв'язати акаунт» — лише СВІЙ (тег мусить бути серед прив'язаних до підпису Telegram, і бот
# перевіряє це ще раз, застосовуючи заявку); людина лише втрачає власні нагадування.
# «Це я» (link) — заявка на СВІЙ акаунт: ролі в чаті тут не буває взагалі, бо неприв'язана людина
# в застосунку гість. Вирішує бот: він перевіряє склад клану, вільність тега й те, що людина
# справді учасник групи цього клану, а спірне віддає сорукам.
# «Поділитися сетом» — лише колоди з самої заявки; у даних клану нічого не міняє.
OPEN_POSTS = {"/api/ui_lang", "/api/deck_fav", "/api/profile/share", "/api/profile/share_week", "/api/profile/digest", "/api/guest/tags",
              # формат «Тижня гравця» (24.11.2026) — особисте, як і сам перемикач підсумку
              "/api/profile/digest_fmt",
              "/api/decks/share_set", "/api/profile/main",
              "/api/profile/unlink", "/api/profile/link"}
unguarded = [
    (p, fn) for meth, p, fn, g in endpoints
    if meth == "post" and p not in OPEN_POSTS and not (g & STRICT)
]
assert not unguarded, (
    "POST без перевірки прав узагалі: "
    + ", ".join(f"{p} ({fn})" for p, fn in unguarded)
)

# --- 3. Читальні екрани гравця справді пускають гравця -----------------------
# Якщо котрийсь із них тихо повернеться на _admin_ctx, гравець побачить 403 —
# і виглядатиме це як «застосунок зламався», а не як зміна прав.
FOR_PLAYERS = {"/api/roster", "/api/analytics", "/api/race"}
for meth, path, fn, g in endpoints:
    if path in FOR_PLAYERS:
        assert VIEW in g, f"{path} більше не пускає гравця ({fn})"
        FOR_PLAYERS = FOR_PLAYERS - {path}
assert not FOR_PLAYERS, f"ендпойнти зникли: {FOR_PLAYERS}"

# --- 4. Соручі екрани лишились соручими --------------------------------------
STAFF_ONLY = {"/api/settings", "/api/constructor", "/api/reports/debtors",
              "/api/reports/history"}
for meth, path, fn, g in endpoints:
    if path in STAFF_ONLY and meth == "get":
        assert VIEW not in g, f"{path} відкрився гравцю ({fn})"

# --- 5. Зрізання полів працює саме так, як обіцяно ---------------------------
picked = [n for n in tree.body
          if isinstance(n, ast.FunctionDef) and n.name == "strip_for_player"]
assert picked, "strip_for_player зник"
# Список полів беремо СПРАВЖНІЙ із того ж файла: інакше тест перевіряв би
# власну вигадку, і додане завтра поле «чому людину не тегати» лишилось би
# незакритим, а тест і далі зеленим.
fields = [n for n in tree.body
          if isinstance(n, ast.Assign)
          and any(getattr(t, "id", "") == "STAFF_ONLY_ROSTER_FIELDS" for t in n.targets)]
assert fields, "STAFF_ONLY_ROSTER_FIELDS зник"
ns = {}
exec(compile(ast.Module(body=fields, type_ignores=[]), "<f>", "exec"), ns)
assert "excuse" in ns["STAFF_ONLY_ROSTER_FIELDS"], "причину прибрали зі списку соручих полів"
exec(compile(ast.Module(body=picked, type_ignores=[]), "<s>", "exec"), ns)
strip = ns["strip_for_player"]

row = {"tag": "AAA", "name": "Петро", "decks_today": 2,
       "tg": "@petro", "dm": "ok", "dm_cw": True,
       "excuse": {"text": "лежу в лікарні", "days_left": 3}}

same = strip([dict(row)], True)
assert same[0].get("excuse"), "соруку причину зрізали — він її й має бачити"

only = strip([dict(row)], False)[0]
for field in ("tg", "dm", "dm_cw", "excuse"):
    assert field not in only, f"гравцю протекло поле {field}: {only}"
assert "лікарні" not in str(only), "текст чужої причини протік"
# Але сам ФАКТ причини лишається: він пояснює нулі в колодах і не є таємницею.
assert only["has_excuse"] is True, only
assert only["name"] == "Петро" and only["decks_today"] == 2, "зрізали зайве"

no_excuse = strip([{"tag": "B", "name": "Іван"}], False)[0]
assert no_excuse["has_excuse"] is False, no_excuse

print(f"доступ гравця: {len(endpoints)} ендпойнтів перевірено, POST закриті, чужі причини не течуть")
