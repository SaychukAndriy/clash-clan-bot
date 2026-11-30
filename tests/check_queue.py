"""Черга Mini App → бот: заявка доходить, БД оновлюється, файл пишеться.

Працюємо на тимчасовій копії БД (змінна DB_FILE), щоб не чіпати справжню.
"""
import json
import os
import shutil
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
seed = {
    "clans": {
        "AAA": {"tag": "AAA", "name": "Перший", "language": "uk", "cw_check_hours": ["10:00"]},
        "BBB": {"tag": "BBB", "name": "Тестовий", "language": "uk"},
    },
    "bot_instances": {"-100111": "AAA", "-100222": "BBB"},
    "players": {
        "P1": {"name": "Хтось", "clan_tag": "BBB", "in_clan": True},
        "P2": {"name": "Інший", "clan_tag": "AAA", "in_clan": True},
    },
}
json.dump(seed, open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot import miniapp_queue as q          # noqa: E402
from clan_bot.templates_db import db, reload_db  # noqa: E402

assert q.QUEUE_DIR.startswith(work), f"черга має лежати біля БД, а лежить у {q.QUEUE_DIR}"
assert "AAA" in db["clans"], "тимчасова БД не підхопилась"

# --- 1. Налаштування: заявка від застосунку -> бот застосував -------------
q.enqueue("settings_set", {"clan_tag": "AAA", "field": "cw_check_hours", "value": ["09:00", "21:00"]})
q.enqueue("settings_set", {"clan_tag": "AAA", "field": "auto_check_enabled", "value": False})
assert q.drain() == 2, "обидві заявки мали застосуватись"
assert db["clans"]["AAA"]["cw_check_hours"] == ["09:00", "21:00"]
assert db["clans"]["AAA"]["auto_check_enabled"] is False
on_disk = json.load(open(db_path, encoding="utf-8"))
assert on_disk["clans"]["AAA"]["cw_check_hours"] == ["09:00", "21:00"], "зміна не дійшла у файл"

# --- 2. Модуль ------------------------------------------------------------
q.enqueue("module_toggle", {"clan_tag": "AAA", "module_id": "alliance", "enabled": False})
assert q.drain() == 1
assert db["clans"]["AAA"]["modules_enabled"]["alliance"] is False
# Базову збірку через чергу теж не вимкнути — перевірка стоїть у застосовувача,
# а не лише в застосунку, інакше її можна було б обійти повз інтерфейс.
for core_id in ("rotation", "roll_call", "dm_reminders"):
    q.enqueue("module_toggle", {"clan_tag": "AAA", "module_id": core_id, "enabled": False})
    assert q.drain() == 0, f"базовий модуль {core_id} вимкнувся через чергу"
    assert core_id not in db["clans"]["AAA"]["modules_enabled"]

# --- 3. Сміття не має нічого ламати ---------------------------------------
q.enqueue("settings_set", {"clan_tag": "AAA", "field": "name", "value": "Зламати"})
q.enqueue("settings_set", {"clan_tag": "НЕМАЄ", "field": "language", "value": "en"})
q.enqueue("module_toggle", {"clan_tag": "AAA", "module_id": "вигаданий", "enabled": True})
q.enqueue("хтозна", {})
assert q.drain() == 0, "жодна з цих заявок не мала застосуватись"
assert db["clans"]["AAA"]["name"] == "Перший", "поле поза білим списком таки змінили"

# --- 3b. Ліміти нагадувань ------------------------------------------------
q.enqueue('settings_set', {'clan_tag': 'AAA', 'field': 'cw_check_hours',
                           'value': ['01:00','02:00','03:00','04:00','05:00','06:00']})
assert q.drain() == 0, 'шість годин КВ мали відхилитись'
assert db['clans']['AAA']['cw_check_hours'] == ['09:00','21:00'], 'старий розклад мав лишитись'
q.enqueue('settings_set', {'clan_tag': 'AAA', 'field': 'defense_hours',
                           'value': ['10:00','20:00','22:00']})
assert q.drain() == 0, 'три години захисту мали відхилитись'
q.enqueue('settings_set', {'clan_tag': 'AAA', 'field': 'defense_hours', 'value': ['10:00','20:00']})
assert q.drain() == 1, 'дві години захисту мали пройти'

# --- 3c. Дострокове зняття причини ----------------------------------------
db['cw_excuses'] = {'P2': {'text': 'відпустка', 'ts': 1, 'ttl_days': 5}}
q.enqueue('excuse_delete', {'clan_tag': 'AAA', 'player_tag': 'P2'})
assert q.drain() == 1, 'причину не знято'
assert 'P2' not in db['cw_excuses'], 'причина лишилась у пам ятi'
q.enqueue('excuse_delete', {'clan_tag': 'AAA', 'player_tag': 'P2'})
assert q.drain() == 0, 'повторне зняття не має вважатись зміною'

# --- 4. Черга завжди прибирається -----------------------------------------
assert not q._pending_files(), "заявки лишились у черзі"
assert q.drain() == 0, "порожня черга має бути дешевою й тихою"

# --- 5. Те, через що все й затівалось: видалення клану ---------------------
q.enqueue("clan_delete", {"clan_tag": "BBB"})
assert q.drain() == 1, "видалення не застосувалось"
assert "BBB" not in db["clans"], "клан лишився в пам'яті"
on_disk = json.load(open(db_path, encoding="utf-8"))
assert "BBB" not in on_disk["clans"], "клан лишився у файлі"
assert "-100222" not in on_disk["bot_instances"], "прив'язка чату лишилась"
assert "AAA" in on_disk["clans"], "заодно знесли чужий клан"

# --- 5b. Причина: поставити з застосунку -----------------------------------
# Зняти причину апка вміла давно, а поставити — ні; це та сама черга, тож і
# межі мусять стерегтись у застосовувачі, а не лише у формі.
q.enqueue("excuse_set", {"clan_tag": "AAA", "player_tag": "P2",
                         "text": "  Лікарняний  ", "days": 3, "user_id": 42})
assert q.drain() == 1, "причина не застосувалась"
rec = db["cw_excuses"]["P2"]
assert rec["text"] == "Лікарняний", rec           # пробіли обрізано
assert rec["ttl_days"] == 3, rec
assert rec["telegram_user_id"] == 42, rec

# Межі днів і порожній текст ловить сам бот — інакше повз форму можна було б
# поставити причину на рік або взагалі без тексту.
for bad in (
    {"clan_tag": "AAA", "player_tag": "P2", "text": "х", "days": 99},
    {"clan_tag": "AAA", "player_tag": "P2", "text": "х", "days": 0},
    {"clan_tag": "AAA", "player_tag": "P2", "text": "   ", "days": 2},
    {"clan_tag": "AAA", "player_tag": "", "text": "х", "days": 2},
    {"clan_tag": "AAA", "player_tag": "P2", "text": "х"},
):
    q.enqueue("excuse_set", dict(bad))
    assert q.drain() == 0, f"погана заявка застосувалась: {bad}"
assert db["cw_excuses"]["P2"]["ttl_days"] == 3, "погана заявка зіпсувала запис"

# Задовгий текст не відкидаємо, а вкорочуємо: причина — не команда, і губити
# її цілком через зайвий абзац шкідливіше, ніж обрізати.
q.enqueue("excuse_set", {"clan_tag": "AAA", "player_tag": "P2",
                         "text": "я" * (q.EXCUSE_TEXT_MAX + 50), "days": 1})
assert q.drain() == 1
assert len(db["cw_excuses"]["P2"]["text"]) == q.EXCUSE_TEXT_MAX

# --- 5c. Ролі чатів: свій — можна, чужий — ні ------------------------------
# Бот носить у ролевий чат склад, боржників і звіти. Тому підставити туди
# будь-який номер не можна: перевірка стоїть у застосовувачі, повз форму.
db.setdefault("alliances", {})["main"] = {
    "name": "Тестовий альянс",
    "clans": [{"tag": "AAA", "group": 1}, {"tag": "BBB", "group": 2}],
}
db["clans"]["AAA"]["alliance_id"] = "main"
db["clans"]["BBB"] = {"tag": "BBB", "name": "Другий", "language": "uk",
                      "alliance_id": "main"}
db["bot_instances"]["-100333"] = "AAA"    # свій чат
db["bot_instances"]["-100444"] = "BBB"    # чат сусіда по альянсу
db["bot_instances"]["-100555"] = "CCC"    # чужий клан поза альянсом

q.enqueue("settings_set", {"clan_tag": "AAA", "field": "reception_chat_id", "value": -100333})
assert q.drain() == 1, "власний чат мали прийняти"
assert db["clans"]["AAA"]["reception_chat_id"] == -100333

# Спільна приймальня на альянс — саме те, заради чого сусідський чат дозволено.
q.enqueue("settings_set", {"clan_tag": "AAA", "field": "reception_chat_id", "value": -100444})
assert q.drain() == 1, "чат сусіда по альянсу мали прийняти"
assert db["clans"]["AAA"]["reception_chat_id"] == -100444

for bad, why in (
    (-100555, "клан поза альянсом"),
    (-100999, "чат нікому не належить"),
    ("не число", "сміття замість номера"),
    (None, "порожньо"),
):
    q.enqueue("settings_set", {"clan_tag": "AAA", "field": "reception_chat_id", "value": bad})
    assert q.drain() == 0, f"прийняли те, що не мали: {why}"
assert db["clans"]["AAA"]["reception_chat_id"] == -100444, "погана заявка зіпсувала налаштування"

# --- 5d. Відв'язати зайвий чат — можна, рольовий — ні ----------------------
# Прив'язка це доступ, тож зайві прибирати треба. Але рольовий чат клану
# відв'язати не можна: це зламало б клан, а не почистило б його.
db["clans"]["AAA"]["main_chat_id"] = -100111
db["clans"]["AAA"]["log_chat_id"] = -100333
db["clans"]["AAA"]["reception_chat_id"] = -100444
db["bot_instances"]["-100777"] = "AAA"     # зайвий, тестовий

q.enqueue("chat_unbind", {"chat_id": -100777})
assert q.drain() == 1, "зайвий чат мали відв'язати"
assert "-100777" not in db["bot_instances"]

for role_chat, what in ((-100111, "основний"), (-100333, "соруків"), (-100444, "приймальня")):
    q.enqueue("chat_unbind", {"chat_id": role_chat})
    assert q.drain() == 0, f"відв'язали {what} чат — так не можна"
    assert str(role_chat) in db["bot_instances"], what

# І найтонше: -100444 прив'язаний до BBB, але СЛУЖИТЬ приймальнею клану AAA —
# саме так влаштована спільна приймальня альянсу. Перевірка мусить дивитись на
# всі клани, інакше «зайвий» чат забрав би приймальню в сусідів.

# Сміття й неприв'язане — тиха відмова, не падіння.
for bad in (None, "не число", -100999):
    q.enqueue("chat_unbind", {"chat_id": bad})
    assert q.drain() == 0, bad

# --- 5e. Альянс: зміни складу через чергу ----------------------------------
db["alliances"]["main"] = {
    "name": "Тест-альянс",
    "owners": [1],
    "clans": [{"tag": "AAA", "name": "A", "group": 0},
              {"tag": "BBB", "name": "B", "group": 1}],
}
db["clans"]["AAA"]["alliance_id"] = "main"
db["clans"]["BBB"]["alliance_id"] = "main"
db["clans"]["CCC"] = {"tag": "CCC", "name": "Третій", "language": "uk"}

# Перейменування
q.enqueue("alliance_rename", {"alliance_id": "main", "name": "  Новий  "})
assert q.drain() == 1
assert db["alliances"]["main"]["name"] == "Новий", db["alliances"]["main"]["name"]
for bad in ("", "   ", "я" * 200):
    q.enqueue("alliance_rename", {"alliance_id": "main", "name": bad})
    assert q.drain() == 0, f"прийняли погану назву: {bad[:20]!r}"

# Додавання: новачок стає окремою сходинкою ВНИЗУ, а не рівним комусь
q.enqueue("alliance_add_clan", {"alliance_id": "main", "clan_tag": "CCC"})
assert q.drain() == 1
g = {t["tag"]: t["group"] for t in db["alliances"]["main"]["clans"]}
assert g == {"CCC": 0, "AAA": 1, "BBB": 2}, g
assert db["clans"]["CCC"]["alliance_id"] == "main"

# Двічі той самий клан — ні. Неіснуючий — теж ні.
for bad in ({"clan_tag": "CCC"}, {"clan_tag": "НЕМА"}, {"clan_tag": ""}):
    q.enqueue("alliance_add_clan", dict(bad, alliance_id="main"))
    assert q.drain() == 0, bad

# Перенесення: «нарівні» робить двох рівними
q.enqueue("alliance_move", {"alliance_id": "main", "clan_tag": "CCC",
                            "mode": "join", "anchor_tag": "BBB"})
assert q.drain() == 1
g = {t["tag"]: t["group"] for t in db["alliances"]["main"]["clans"]}
assert g["CCC"] == g["BBB"] and g["AAA"] < g["BBB"], g

# Погане перенесення нічого не міняє
before = list(db["alliances"]["main"]["clans"])
q.enqueue("alliance_move", {"alliance_id": "main", "clan_tag": "CCC",
                            "mode": "join", "anchor_tag": "CCC"})
assert q.drain() == 0
assert db["alliances"]["main"]["clans"] == before, "невдале перенесення зіпсувало склад"

# Прибирання: поки лишається двоє — альянс живий
q.enqueue("alliance_remove_clan", {"alliance_id": "main", "clan_tag": "CCC"})
assert q.drain() == 1
assert "main" in db["alliances"], "альянс зник передчасно"
assert "alliance_id" not in db["clans"]["CCC"], db["clans"]["CCC"]
assert len(db["alliances"]["main"]["clans"]) == 2

# А коли лишився б один — альянс РОЗПУСКАЄТЬСЯ, і позначки знімаються з усіх.
q.enqueue("alliance_remove_clan", {"alliance_id": "main", "clan_tag": "BBB"})
assert q.drain() == 1
assert "main" not in db["alliances"], "альянс з одного клану лишився жити"
assert "alliance_id" not in db["clans"]["AAA"], db["clans"]["AAA"]

# --- 5б. Особиста мова: прив'язана до людини, а не до пристрою -------------
# Доти вибір мови жив лише в localStorage браузера: та сама людина з телефона й
# з комп'ютера бачила різне, а після чистки браузера — знову українську.
# Тепер це те саме поле, яким бот користується для особистих повідомлень, — щоб
# не вийшло, що в застосунку англійська, а бот пише в приват українською.
q.enqueue("ui_lang_set", {"user_id": 777, "lang": "en"})
assert q.drain() == 1
assert db["pm_ui_lang"]["777"] == "en", db.get("pm_ui_lang")

# Мова клану — окрема річ: вона про те, якою бот пише в ЧАТ, і особистого
# вибору не чіпає. Найлегше зламати саме тут.
q.enqueue("settings_set", {"clan_tag": "AAA", "field": "language", "value": "uk"})
assert q.drain() == 1
assert db["pm_ui_lang"]["777"] == "en", "мова клану затерла особистий вибір"

# Кожен сам по собі.
q.enqueue("ui_lang_set", {"user_id": 888, "lang": "uk"})
assert q.drain() == 1
assert db["pm_ui_lang"] == {"777": "en", "888": "uk"}, db["pm_ui_lang"]

# Передумав — перезаписується, а не додається другим записом.
q.enqueue("ui_lang_set", {"user_id": 777, "lang": "uk"})
assert q.drain() == 1
assert db["pm_ui_lang"]["777"] == "uk"

# Сміття не проходить, і чужих записів не псує.
before = dict(db["pm_ui_lang"])
for bad in [{"user_id": 777, "lang": "de"}, {"user_id": 777, "lang": ""},
            {"user_id": 777}, {"lang": "en"}, {"user_id": "не число", "lang": "en"}]:
    q.enqueue("ui_lang_set", bad)
    assert q.drain() == 0, bad
assert db["pm_ui_lang"] == before, db["pm_ui_lang"]

# І доїхало до файла, а не лишилось у пам'яті.
assert json.load(open(db_path, encoding="utf-8"))["pm_ui_lang"]["888"] == "uk"

# --- 6. reload_db мусить оновлювати ТУ САМУ структуру ----------------------
# Половина модулів робить `from .templates_db import db`. Якби reload_db
# присвоював новий словник, до них зміни не дійшли б — і ми отримали б рівно ту
# саму розбіжність, яку лікуємо.
before = id(db)
data = json.load(open(db_path, encoding="utf-8"))
data["clans"]["AAA"]["name"] = "Перейменований ззовні"
json.dump(data, open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.utime(db_path, (0, 0))  # гарантуємо іншу мітку часу
assert reload_db() is True, "зміну файлу ззовні не помічено"
assert id(db) == before, "reload_db підмінив словник замість оновити"
assert db["clans"]["AAA"]["name"] == "Перейменований ззовні"

# --- 7. Нагадування в приват: заявка з застосунку -------------------------
# Тут дія незворотна — це повідомлення живим людям, — тож обробник мусить
# відмовити САМ, а не покладатись на те, що застосунок уже перевірив права.
# Заявка лежить у черзі, а до того застосунок міг годину провисіти в кишені:
# роль за цей час могли забрати.
#
# Перевіряємо лише відмови: успішний шлях кличе розсилку з `handlers_commands`,
# а той модуль тягне за собою весь бот — локально його не імпортувати, та й
# слати повідомлення з тесту не можна.
for bad, why in [
    ({"clan_tag": "ZZZ", "user_id": 5, "chat_id": -100111}, "клану немає"),
    ({"clan_tag": "AAA", "user_id": 5, "chat_id": -100222}, "чат чужого клану"),
    ({"clan_tag": "AAA", "user_id": 5}, "немає чату"),
    ({"clan_tag": "AAA", "chat_id": -100111}, "немає користувача"),
    ({"clan_tag": "AAA", "user_id": "не число", "chat_id": -100111}, "нечисловий id"),
    # Чат правильний, але ролі в ньому людина не має.
    ({"clan_tag": "AAA", "user_id": 5, "chat_id": -100111}, "немає ролі в чаті"),
]:
    q.enqueue("cw_remind", bad)
    assert q.drain() == 0, why

# Вибір галочками: порожній чи зіпсований список — відмова, а НЕ «усім».
for tags, why in [([], "порожній вибір"), ("AAA1", "не список"), ([1, None], "без тегів"),
                  (["T%d" % i for i in range(61)], "завеликий вибір")]:
    q.enqueue("cw_remind", {"clan_tag": "AAA", "user_id": 5, "chat_id": -100111, "tags": tags})
    assert q.drain() == 0, why

# Картинка аналітики в приват: ті самі відмови, плюс невідомий вид.
for bad, why in [
    ({"clan_tag": "ZZZ", "user_id": 5, "chat_id": -100111, "kind": "rating"}, "клану немає"),
    ({"clan_tag": "AAA", "user_id": 5, "chat_id": -100222, "kind": "rating"}, "чат чужого клану"),
    ({"clan_tag": "AAA", "user_id": 5, "chat_id": -100111, "kind": "boom"}, "невідомий вид"),
    ({"clan_tag": "AAA", "user_id": 5, "chat_id": -100111, "kind": "season"}, "немає ролі в чаті"),
]:
    q.enqueue("analytics_image", bad)
    assert q.drain() == 0, why

# --- 8. Захист: обидві заявки із застосунку --------------------------------
# Те саме, що з нагадуваннями: дія незворотна (повідомлення в чат клану), тож
# обробник перевіряє права САМ. Успішний шлях кличе бота, якого локально не
# імпортувати, тому перевіряємо відмови — вони й є запобіжником.
for action in ("defense_send", "defense_tag"):
    for bad, why in [
        ({"clan_tag": "ZZZ", "user_id": 5, "chat_id": -100111}, "клану немає"),
        ({"clan_tag": "AAA", "user_id": 5, "chat_id": -100222}, "чат чужого клану"),
        ({"clan_tag": "AAA", "user_id": 5}, "немає чату"),
        ({"clan_tag": "AAA", "chat_id": -100111}, "немає користувача"),
        ({"clan_tag": "AAA", "user_id": 5, "chat_id": -100111}, "немає ролі в чаті"),
    ]:
        q.enqueue(action, dict(bad, idx=[1, 2]))
        assert q.drain() == 0, (action, why)

# Тег без номерів не має нічого робити навіть із правами: «тегнути нікого» —
# це або промах пальцем, або зіпсована заявка.
q.enqueue("defense_tag", {"clan_tag": "AAA", "user_id": 5, "chat_id": -100111, "idx": []})
assert q.drain() == 0, "порожній список місць"

shutil.rmtree(work, ignore_errors=True)
print("черга Mini App: усі перевірки пройдено")
