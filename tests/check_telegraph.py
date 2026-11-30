"""Сторінки в telegra.ph (clan_bot/telegraph.py + longread.py), 18.09.2026.

Стережемо:
- токен бот заводить САМ (createAccount), другого разу вже не заводить;
- текст → вузли API: лише дозволені теги, **жирний**, `код` і посилання стають вузлами;
- перша публікація — createPage, далі editPage за тим самим path (адреса не міняється);
- сторінку видалили на боці telegra.ph — створюємо заново, а не мовчимо;
- числа в тексті беруться з констант бота (очки захисту), а не переписані руками;
- команда `/telegraph` — лише власнику й лише в приваті.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({"clans": {}}, open(os.environ["DB_FILE"], "w"))

from clan_bot import telegraph as tg  # noqa: E402

# --- розбір тексту ---
assert tg.inline("просто текст") == ["просто текст"]
assert tg.inline("а **жирне** й `код`") == [
    "а ", {"tag": "b", "children": ["жирне"]}, " й ", {"tag": "code", "children": ["код"]}]
assert tg.inline("[правила](https://t.me/x) далі") == [
    {"tag": "a", "attrs": {"href": "https://t.me/x"}, "children": ["правила"]}, " далі"]
assert tg.inline("") == [""]

n = tg.nodes([("h3", "Заголовок"), ("p", "текст"), ("ul", ["раз", "два"]), ("hr", None),
              ("quote", "цитата"), ("pre", "код"), ("script", "зло"),
              ("shot", ["g-roster.png", "Підпис"]), ("img", "https://x/y.png")])
assert [x["tag"] for x in n] == ["h3", "p", "ul", "hr", "blockquote", "pre", "p", "figure", "figure"], n
fig = n[7]["children"]
src0 = fig[0]["attrs"]["src"]
assert src0.startswith(tg.IMG_BASE + "g-roster.png?v=") and len(src0.split("?v=")[1]) == 8, src0
# Замінили файл під тим самим ім'ям — адреса інша: Telegram кешує картинку за адресою (27.09.2026).
import shutil  # noqa: E402

_tmp = tempfile.mkdtemp()
shutil.copy(os.path.join(tg.GUIDE_DIR, "g-roster.png"), os.path.join(_tmp, "x.png"))
_old_dir = tg.GUIDE_DIR
tg.GUIDE_DIR = _tmp
v1 = tg.img_src("x.png")
with open(os.path.join(_tmp, "x.png"), "ab") as fh:
    fh.write(b"new")
assert tg.img_src("x.png") != v1, "новий вміст — нова адреса"
assert tg.img_src("немає.png") == tg.IMG_BASE + "немає.png", "файлу немає — адреса як є"
tg.GUIDE_DIR = _old_dir
assert fig[1] == {"tag": "figcaption", "children": ["Підпис"]}
assert n[8]["children"] == [{"tag": "img", "attrs": {"src": "https://x/y.png"}}], "повна адреса — як є"
assert n[2]["children"][0] == {"tag": "li", "children": ["раз"]}
assert all(x["tag"] in tg.ALLOWED_TAGS for x in n), "заборонений тег у дереві"

# --- публікація на підставному API ---
calls = []
state = {"pages": {}}


def fake_call(method, params):
    """Підставний API: повертає (результат, причина) — рівно як справжній `_call`."""
    calls.append((method, params))
    if method == "createAccount":
        return {"access_token": "T0KEN", "short_name": params["short_name"]}, None
    if method == "createPage":
        path = f"p{len(state['pages']) + 1}"
        state["pages"][path] = params["title"]
        return {"path": path, "url": f"https://telegra.ph/{path}"}, None
    if method == "editPage":
        if params["path"] not in state["pages"]:
            return None, "PAGE_NOT_FOUND: page not found"
        state["pages"][params["path"]] = params["title"]
        return {"path": params["path"], "url": f"https://telegra.ph/{params['path']}"}, None
    return None, "невідомий метод"


tg._call = fake_call

db = {}
url, why = tg.publish(db, "player", "Бот від А до Я", [("p", "текст")], "prostir_bot")
assert why is None and url == "https://telegra.ph/p1", (url, why)
assert db["telegraph"]["token"] == "T0KEN" and tg.page_url(db, "player") == url
assert [m for m, _p in calls] == ["createAccount", "createPage"]
assert calls[-1][1]["author_url"] == "https://t.me/prostir_bot"

calls.clear()
url2, why = tg.publish(db, "player", "Бот від А до Я", [("p", "новий текст")], "prostir_bot")
assert why is None and url2 == url, "адреса після оновлення не міняється"
assert [m for m, _p in calls] == ["editPage"], "токен уже є, сторінка вже є"

# Сторінку знесли на боці telegra.ph — створюємо заново.
state["pages"].clear()
calls.clear()
url3, why = tg.publish(db, "player", "Бот від А до Я", [("p", "ще раз")], "prostir_bot")
assert why is None and url3 and [m for m, _p in calls] == ["editPage", "createPage"], calls

# Помилка мережі не валить команду, а повертається причиною.
tg._call = lambda method, params: (None, "щось зламалось")
db2 = {}
url4, why = tg.publish(db2, "player", "Т", [("p", "x")], None)
assert url4 is None and why == "щось зламалось"

# --- тексти ---
from clan_bot import longread  # noqa: E402
from clan_bot.handlers_commands import DEFENSE_SLOT_POINTS, DEFENSE_TOP_N  # noqa: E402

def _flat(bs):
    return " ".join(b if isinstance(b, str) else " ".join(b or []) for _t, b in bs if b)


title, blocks = longread.build("player")
assert "А до Я" in title and len(blocks) > 30, len(blocks)
flat = _flat(blocks)
assert "@username" in flat and "лінк" in flat and "/start" in flat
assert not any(c in flat for c in "ыэъё"), "російські літери"

# Очки захисту живуть на сторінці про війну — і беруться з констант бота, а не з пам'яті.
war = _flat(longread.build("war")[1])
assert str(sum(DEFENSE_SLOT_POINTS)) in war and f"топ-{DEFENSE_TOP_N}" in war, "очки захисту — з констант"
assert "1 → 59" in war and "15 → 5" in war
assert "причина" in war and "/check" in war
assert "/reminders" in _flat(longread.build("remind")[1])
assert longread.build("немає") is None
tree = tg.nodes(blocks)
assert all(x["tag"] in tg.ALLOWED_TAGS for x in tree)
assert len(json.dumps(tree, ensure_ascii=False)) < 64 * 1024, "сторінка завелика для одного запиту"

hc = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
cmd = hc[hc.index('@bot.message_handler(commands=["telegraph"])'):hc.index('@bot.message_handler(commands=["export_db"])')]
assert 'message.chat.type != "private"' in cmd and "not is_bot_owner(message.from_user.id)" in cmd
assert "telegraph.publish_many(db, list(longread.PAGES), longread.build, _bot_username(), force=True)" in cmd \
    and "save_db(db)" in cmd, "команда — примусово всі сторінки"
# Усі сторінки: будуються, лише дозволені теги, без російських літер, влазять в один запит.
assert set(longread.PAGES) == {"first", "player", "war", "decks", "remind", "staff", "staff_more"}, sorted(longread.PAGES)
assert [k for k, _n in longread.NAV] == list(longread.PAGES), "NAV і PAGES розійшлись"

# Сторінка входу мусить лишатись розжованою: кроки по порядку, словник і типові затики.
first = _flat(longread.build("first")[1])
for must in ("Крок 1", "Крок 10", "Словник", "адміністратор", "тег клану", "@username", "/start"):
    assert must in first, must
assert "CL (Collection Level)" in first and "Слава (fame)" in first, "словник без ключових слів"
# Словник один: решта сторінок на нього посилаються, а не переписують.
for key in ("player", "war", "decks", "remind"):
    assert "словнику" in _flat(longread.build(key)[1]), key
for key in longread.PAGES:
    t2, b2 = longread.build(key)
    tree2 = tg.nodes(b2)
    flat2 = " ".join(x if isinstance(x, str) else " ".join(x or []) for _tg2, x in b2 if x)
    assert len(t2) < 120 and len(b2) > 15, (key, len(b2))
    assert all(x["tag"] in tg.ALLOWED_TAGS for x in tree2), key
    assert not any(c in flat2 for c in "ыэъё"), key
    assert len(json.dumps(tree2, ensure_ascii=False)) < 64 * 1024, key

# Кожен знімок у текстах мусить існувати файлом — інакше сторінка покаже порожній квадрат.
shots = [b[0] for key in longread.PAGES for t3, b in longread.build(key)[1] if t3 == "shot"]
assert len(shots) >= 25, len(shots)
for name in shots:
    assert os.path.exists(os.path.join(ROOT, "miniapp", "static", "guide", name)), name
for key in longread.PAGES:
    assert any(t4 == "shot" for t4, _b in longread.build(key)[1]), f"{key} без жодного знімка"

# Перехресні посилання: без адрес — просто назви, з адресами — посилання (другий прохід /telegraph).
_t, plain = longread.build("player")
assert "🛡 Соруку: обов'язковий мінімум" in json.dumps(tg.nodes(plain), ensure_ascii=False)
_t, linked = longread.build("player", {"staff": "https://telegra.ph/staff",
                                       "player": "https://telegra.ph/player"})
tree3 = json.dumps(tg.nodes(linked), ensure_ascii=False)
assert "https://telegra.ph/staff" in tree3, "адреса не потрапила в посилання"
assert "https://telegra.ph/player" not in tree3, "сторінка посилається сама на себе"

# Три розділи (27.09.2026): підключення / гравцю / соруку. Кожна сторінка рівно в одному.
in_sections = [k for _title, keys in longread.SECTIONS for k in keys]
assert sorted(in_sections) == sorted(longread.PAGES), "сторінка поза розділами або в двох одразу"
assert [t for t, _k in longread.SECTIONS] == ["🔌 Підключення бота", "🎮 Для гравця", "🛡 Для сорука"]
for key in longread.PAGES:
    nav = _flat(longread.build(key)[1])
    assert all(t in nav for t, _k in longread.SECTIONS), key
    assert nav.count("ви тут") == 1, key

# Нагадування: не обіцяти того, чого бот не робить (виправлено 27.09.2026).
remind = _flat(longread.build("remind")[1])
# Бот безкоштовний (27.09.2026, clan_bot/support.py): жодна сторінка не згадує Pro чи пробний період.
for _key in longread.PAGES:
    _txt = _flat(longread.build(_key)[1])
    assert "Pro" not in _txt, f"{_key}: Pro після відмови від платності"
assert "Підтримати автора" in _flat(longread.build("staff_more")[1]), "як підтримати — на сторінці сорука"
assert "нік у " in remind and "лишається" in remind, "«не тегати» не прибирає нік зі списку"
assert "ще не поставив" not in remind, "про захист бот не знає, хто поставив — пише всьому топу"
assert "/remind" in remind and "Як це бачить сорук" in remind
# Колоди: кожен фільтр і кнопка розписані.
decks = _flat(longread.build("decks")[1])
for must in ("Моя прокачка", "🔎 Картки", "заборонити", "Скласти сет", "Добрати", "лише Ultimate",
             "Складено ботом", "Що качати далі", "Проти колод", "Архів", "Копіювання в гру"):
    assert must in decks, must
# Гравець тепер може прив'язатись сам — старе «сам себе не можна» не повертається.
assert "Сам себе прив'язати не можна" not in _flat(longread.build("player")[1])
assert "перемоги в КВ" not in _flat(longread.build("staff_more")[1]), "поле прибрано з вимог приймальні"
# Сорук: перша сторінка — обов'язкове по порядку, друга — опційне (27.09.2026).
must = _flat(longread.build("staff")[1])
order = [must.index(h) for h in ("1. Підключити клан", "2. Часовий пояс", "3. Увімкнути автоперевірку",
                                 "4. Прив'язати склад", "5. @username", "6. Чат соруків")]
assert order == sorted(order), "кроки мінімуму не по порядку"
assert "Приймальня" not in must and "Альянс кількох" not in must, "опційне просочилось у мінімум"
more = _flat(longread.build("staff_more")[1])
assert "необов'язкове" in more and "Приймальня" in more and "Альянс" in more

# Команда за потреби робить другий прохід і не ходить в API двічі без потреби.
assert "publish_many" in cmd

# --- кнопки на сторінки в самому боті (26.09.2026) -------------------------------------------
# Сторінки публікує власник командою, тож у свіжій установці їх ще немає — і кнопка мусить
# просто не з'явитись, а не вести в нікуди.
empty = {}
assert tg.page_button(empty, "first", "📖") is None, "немає сторінки — немає кнопки"
btn = tg.page_button(db, "player", "📖 Гайд")
assert btn is not None and btn.url == tg.page_url(db, "player") and btn.text == "📖 Гайд"

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
assert 'telegraph.page_button(db, "staff"' in src("clan_bot/connect_wizard.py"), "підсумок майстра → мінімум"
assert 'telegraph.page_button(db, "staff"' in src("clan_bot/connect_group.py"), "«що далі» в групі → мінімум"
assert '_longread_button(lang, "first"' in src("clan_bot/start_menu.py"), "екран сорука"
assert 'telegraph.page_button(db, "player"' in src("clan_bot/handlers_commands.py"), "екран гравця"

# FLOOD_WAIT (27.09.2026): telegra.ph просить зачекати — чекаємо стільки, скільки просять, і повторюємо.
import importlib  # noqa: E402

tg = importlib.reload(tg)  # вище _call підмінено — беремо справжній
answers = iter([{"ok": False, "error": "FLOOD_WAIT_9"}, {"ok": True, "result": {"path": "p"}}])
waits = []


class _Resp:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return json.dumps(self.body).encode()


tg.urllib.request.urlopen = lambda *a, **kw: _Resp(next(answers))
res, why = tg._call("editPage", {"x": 1}, sleep=waits.append)
assert why is None and res == {"path": "p"} and waits == [10], (res, why, waits)
answers = iter([{"ok": False, "error": "FLOOD_WAIT_9"}] * 5)
waits.clear()
res, why = tg._call("editPage", {"x": 1}, sleep=waits.append)
assert res is None and "FLOOD_WAIT" in why and len(waits) == tg.FLOOD_TRIES - 1, "не безкінечно"
answers = iter([{"ok": False, "error": "FLOOD_WAIT_3600"}])
assert tg._call("editPage", {}, sleep=waits.append)[1] == "FLOOD_WAIT_3600", "година чекання — не чекаємо"
# --- publish_many: після деплою — лише змінене; нова сторінка — другий прохід для посилань ------------
tg = importlib.reload(tg)
calls = []


def _fake_call(method, params, sleep=None):
    calls.append(method)
    if method == "createAccount":
        return {"access_token": "T"}, None
    path = params.get("path") or f"p{len(calls)}"
    return {"path": path, "url": f"https://telegra.ph/{path}"}, None


tg._call = _fake_call
dbp = {}
texts = {"a": "перша", "b": "друга"}


def build(key, urls):
    others = [f"[{k}]({u})" for k, u in sorted(urls.items()) if k != key]
    return key.upper(), [("p", texts[key]), ("ul", others or ["—"])]


res = tg.publish_many(dbp, ["a", "b"], build)
assert all(v[1] and v[3] for v in res.values()), res
assert calls.count("createPage") == 2 and calls.count("editPage") == 2, f"другий прохід проставив посилання: {calls}"
calls.clear()
res = tg.publish_many(dbp, ["a", "b"], build)
assert calls == [] and not any(v[3] for v in res.values()), f"нічого не змінилось — в API не ходимо: {calls}"
texts["b"] = "друга, виправлена"
res = tg.publish_many(dbp, ["a", "b"], build)
assert calls == ["editPage"] and res["b"][3] and not res["a"][3], f"лише змінена сторінка: {calls}"
calls.clear()
tg.publish_many(dbp, ["a", "b"], build, force=True)
assert calls.count("editPage") == 2, "/telegraph — примусово всі"
# Обкладинка й знімки-«коли будуть»: немає файлу — немає блоку; є — перша картинка сторінки.
assert longread.cover_name("staff_more") == "cover-staff-more.jpg"
assert longread._opt_shot("немає-такого.jpg", "x") == []
for key in longread.PAGES:
    blocks = longread.build(key)[1]
    if longread._has(longread.cover_name(key)):
        assert blocks[0] == ("img", longread.cover_name(key)), key
hc_src = src("clan_bot/handlers_commands.py")
assert "def telegraph_autopublish(" in hc_src and "only_changed=True" in hc_src
assert "threading.Timer(60, telegraph_autopublish)" in src("clan_bot/scheduler.py"), "після кожного запуску"
# Гравцю — 3 кроки на самому верху.
player_flat = _flat(longread.build("player")[1])
assert player_flat.index("3 кроки за хвилину") < player_flat.index("Крок 1"), "короткий вхід — першим"

# Звіт /telegraph — по розділах, як мапа на сторінках.
assert "for sec_title, keys in longread.SECTIONS:" in hc_src

print("telegraph: ok")
