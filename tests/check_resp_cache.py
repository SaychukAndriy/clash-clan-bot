"""Кеш відповідей застосунку не має віддавати застаріле.

Кеш у застосунку, який показує адмінські дані, небезпечний двома способами:
віддати ЧУЖІ дані й віддати СТАРІ. Від першого боронить `initData` у ключі — у
ньому підписаний користувач. Від другого — три виходи, і кожен тут перевірено:

- POST скидає весь кеш. Зміни з застосунку йдуть у бота ЧЕРЕЗ ЧЕРГУ й
  застосовуються за дві секунди; без цього людина натиснула б перемикач і
  побачила старий стан ще пів хвилини;
- заголовок `x-fresh` пропускає кеш повз — його шле кнопка «оновити»;
- TTL на решту.

Спершу ключ містив ЧАС ЗМІНИ БД замість TTL — правильніше в теорії. Виміряли:
бот пише базу 26 разів на хвилину, тож кеш не спрацьовував майже ніколи.

Функції беремо справжні — вирізаємо з `miniapp/app.py`, бо `fastapi.testclient`
локально немає (httpx не встановлений), а переписана копія доводила б лише те,
що я вмію писати кеш.
"""
import ast
import asyncio
import io
import sys

src = io.open("miniapp/app.py", encoding="utf-8").read()
tree = ast.parse(src)

WANT_FUNCS = {"_cache_key", "_cache_drop_all", "cache_get_responses"}
WANT_CONSTS = {"RESP_CACHE_TTL_SEC", "RESP_CACHE_MAX", "_resp_cache", "_last_api_ts", "SLOW_API_SEC"}

picked = []
for n in tree.body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in WANT_FUNCS:
        n.decorator_list = []          # @app.middleware — застосунок нам не потрібен
        picked.append(n)
    elif isinstance(n, ast.Assign) and any(getattr(t, "id", "") in WANT_CONSTS for t in n.targets):
        picked.append(n)

got = {getattr(n, "name", None) or n.targets[0].id for n in picked}
assert WANT_FUNCS | WANT_CONSTS <= got, f"не знайдено: {(WANT_FUNCS | WANT_CONSTS) - got}"


class FakeResponse:
    """
    Стоїть за двох: і за те, що повертає обробник, і за `Response`, яким
    середній шар віддає відповідь. Тому приймає і `body`, і `content`.

    Тіло приходить потоком і читається РАЗ — саме на цьому ловиться помилка
    «віддали й тіло, і кеш із того самого генератора».
    """

    def __init__(self, body=b"", status_code=200, media_type="application/json",
                 content=None, headers=None):
        self.body = body if content is None else content
        self.status_code = status_code
        self.media_type = media_type
        self.headers = headers or {}
        self._read = False

    @property
    def body_iterator(self):
        async def gen():
            assert not self._read, "тіло відповіді прочитано двічі"
            self._read = True
            yield self.body
        return gen()


class FakeURL:
    def __init__(self, path, query=""):
        self.path = path
        self.query = query


class FakeRequest:
    def __init__(self, path, query="", method="GET", init="user-A", fresh=False):
        self.method = method
        self.url = FakeURL(path, query)
        self.headers = {"x-telegram-init-data": init}
        if fresh:
            self.headers["x-fresh"] = "1"


NOW = [1000.0]
CALLS = []


class FakeTime:
    @staticmethod
    def time():
        return NOW[0]

    @staticmethod
    def monotonic():
        # Замір «повільно» йде тим самим модулем часу; хай іде за тим самим фальшивим годинником.
        return NOW[0]


def make_body(text):
    async def call_next(request):
        CALLS.append(request.url.path)
        return FakeResponse(text.encode("utf-8"))
    return call_next


# `Request` в анотаціях — FastAPI-івський тип, який тут ні на що не впливає.
# «Оновити» ще й вмикає обхід кешу запитів до гри — справжній clan_api, щоб
# перевірити, що обхід справді діє на час обробки й знімається після неї.
import json as _json, os as _os, tempfile as _tf  # noqa: E401,E402
_db = _os.path.join(_tf.mkdtemp(), "db.json")
_json.dump({}, open(_db, "w", encoding="utf-8"))
_os.environ.setdefault("DB_FILE", _db)
sys.path.insert(0, ".")
from clan_bot import clan_api as _clan_api  # noqa: E402

ns = {"time": FakeTime, "Response": FakeResponse, "Request": FakeRequest, "_clan_api": _clan_api}
mod = ast.Module(body=picked, type_ignores=[])
exec(compile(ast.fix_missing_locations(mod), "<cache>", "exec"), ns)
mw = ns["cache_get_responses"]


def run(req, body="дані"):
    return asyncio.run(mw(req, make_body(body)))


def hits():
    return len(CALLS)


# --- 1. Друге таке саме звернення не доходить до обробника -------------------
r1 = run(FakeRequest("/api/roster"), "перше")
assert hits() == 1 and r1.body == "перше".encode("utf-8")
r2 = run(FakeRequest("/api/roster"), "друге")
assert hits() == 1, "обробник викликався вдруге — кеш не спрацював"
assert r2.body == "перше".encode("utf-8"), "віддало не збережене тіло"

# --- 2. Інша людина — інші дані ---------------------------------------------
run(FakeRequest("/api/roster", init="user-B"), "чуже")
assert hits() == 2, "кеш віддав одному користувачу відповідь, зроблену для іншого"

# --- 3. Інші параметри — інша відповідь -------------------------------------
run(FakeRequest("/api/roster", query="chat_id=-100500"), "інший чат")
assert hits() == 3, "кеш злив два різні чати в один запис"

# --- 4. Кнопка «оновити» бере свіже -----------------------------------------
# Її тиснуть саме тоді, коли не вірять показаному: віддати збережене було б
# знущанням. І нове теж має лягти в кеш, а не лишити там старе.
before = hits()
SEEN_BYPASS = []
_orig_make = make_body


def make_body(text):  # noqa: F811 — перевіряємо стан обходу під час обробки
    inner = _orig_make(text)

    async def call_next(request):
        SEEN_BYPASS.append(_clan_api._ttl_bypass.get())
        return await inner(request)
    return call_next


r = run(FakeRequest("/api/roster", fresh=True), "після оновлення")
assert SEEN_BYPASS == [True], "«оновити» не ввімкнуло обхід кешу запитів до гри"
assert _clan_api._ttl_bypass.get() is False, "обхід лишився ввімкненим після запиту"
make_body = _orig_make
assert hits() == before + 1, "«оновити» віддало з кешу"
assert r.body == "після оновлення".encode("utf-8")
r = run(FakeRequest("/api/roster"), "не має знадобитись")
assert hits() == before + 1, "після «оновити» кеш не перезаписався"
assert r.body == "після оновлення".encode("utf-8"), "у кеші лишилось старе тіло"

# --- 5. Час вийшов — теж перепитуємо ----------------------------------------
NOW[0] += ns["RESP_CACHE_TTL_SEC"] + 1
run(FakeRequest("/api/roster"), "свіже")
assert hits() == 5, "протухлу відповідь віддано як живу"

# --- 6. POST не кешується і скидає весь кеш ---------------------------------
run(FakeRequest("/api/roster"), "у кеші")          # 6
before = hits()
run(FakeRequest("/api/settings/set", method="POST"), "ok")
assert hits() == before + 1, "POST віддано з кешу — заявка не дійшла б до бота"
run(FakeRequest("/api/roster"), "перемальовано")
assert hits() == before + 2, "після заявки на зміну екран малювався б зі старого кешу"

# --- 7. Що НЕ кешуємо --------------------------------------------------------
before = hits()
run(FakeRequest("/api/ping"))
run(FakeRequest("/api/ping"))
assert hits() == before + 2, "/api/ping кешувати не можна: по ньому дивляться, чи живий деплой"

before = hits()
run(FakeRequest("/badge/gold/16000000.png"))
run(FakeRequest("/badge/gold/16000000.png"))
assert hits() == before + 2, "картинки йдуть повз кеш — у них свій Cache-Control"

# --- 8. Помилку не запам'ятовуємо -------------------------------------------
async def failing(request):
    CALLS.append(request.url.path)
    return FakeResponse(b"boom", status_code=500)

before = hits()
asyncio.run(mw(FakeRequest("/api/analytics"), failing))
asyncio.run(mw(FakeRequest("/api/analytics"), failing))
assert hits() == before + 2, "збій сервера застряг у кеші на пів хвилини"

# --- 9. Кеш не росте безмежно ------------------------------------------------
for i in range(ns["RESP_CACHE_MAX"] + 20):
    run(FakeRequest("/api/roster", query=f"n={i}"), "x")
assert len(ns["_resp_cache"]) <= ns["RESP_CACHE_MAX"], len(ns["_resp_cache"])

print("кеш: свій користувач, свіжі дані, POST скидає, помилки не липнуть")
