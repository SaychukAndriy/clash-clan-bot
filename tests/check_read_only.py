"""Застосунок не пише БД — тепер це замок, а не домовленість.

Домовленість була з першого дня: пише лише бот, а Mini App кладе заявку в
чергу. І вона протікала. `get_debtors_info` — з погляду застосунку звичайне
читання, «покажи боржників» — усередині кличе `_cw_race_update_tracker`, а той
зберігає весь файл. Тобто КОЖНЕ відкриття вкладки «Звіти» писало базу з чужого
процесу. Якби бот зберіг щось між читанням застосунку й цим записом, його зміна
зникла б — рівно та хвороба, від якої черга й рятує.

Знайти всі такі шляхи перебором не можна: «читання», яке всередині пише,
виглядає як читання. Тому не шукаємо, а забороняємо.

Перевіряємо і сам замок, і те, що він не робить гірше: правки в пам'яті мусять
лишатись (той, хто рахує, спирається на них у межах свого виклику), а лічильник
відхилених — рости, щоб наступне протікання не було мовчазним.
"""
import json
import os
import shutil
import sys
import tempfile
import time

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"schema_version": 5, "clans": {}, "players": {}},
          open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.environ["DB_FILE"] = db_path
os.environ["DB_FILE_BAK"] = db_path + ".bak"

sys.path.insert(0, ".")
from clan_bot import templates_db as tdb  # noqa: E402


def mtime():
    return os.path.getmtime(db_path)


def gap():
    time.sleep(0.05)


# --- 1. Звичайний режим (бот) — пише, як і писав ---------------------------
assert tdb.is_read_only() is False, "типово має бути дозволено: це ж бот"
before = mtime()
gap()
tdb.db["players"]["#AAA"] = {"name": "бот записав"}
tdb.save_db(tdb.db)
assert mtime() != before, "бот не зміг записати БД"
assert json.load(open(db_path, encoding="utf-8"))["players"]["#AAA"]

# --- 2. Режим лише читання — запису немає ----------------------------------
tdb.set_read_only(True)
assert tdb.is_read_only() is True
blocked_before = tdb.read_only_blocked_count()
after_bot = mtime()
gap()

tdb.db["players"]["#BBB"] = {"name": "застосунок порахував"}
tdb.save_db(tdb.db)
assert mtime() == after_bot, "застосунок усе одно записав файл"
assert tdb.read_only_blocked_count() == blocked_before + 1, "спробу не порахували"

# Найважливіше: у пам'яті зміна ЛИШИЛАСЬ. Замок боронить диск, а не обчислення —
# інакше «читання», яке всередині щось рахує й кладе в db, почало б віддавати
# неповний результат у межах свого ж виклику.
assert tdb.db["players"]["#BBB"]["name"] == "застосунок порахував"
# А на диску її немає.
assert "#BBB" not in json.load(open(db_path, encoding="utf-8"))["players"]

# Лічильник росте на кожній спробі — за ним видно протікання в /api/ping.
for _ in range(3):
    tdb.save_db(tdb.db)
assert tdb.read_only_blocked_count() == blocked_before + 4, tdb.read_only_blocked_count()

# --- 3. Перечитування скидає локальні правки, а не зберігає їх --------------
# Так виглядає нормальне життя застосунку: порахував, віддав відповідь, забув.
gap()
raw = json.load(open(db_path, encoding="utf-8"))
raw["players"]["#CCC"] = {"name": "бот дописав ззовні"}
json.dump(raw, open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
assert tdb.reload_db() is True
assert "#CCC" in tdb.db["players"], "не побачив чужий запис"
assert "#BBB" not in tdb.db["players"], "локальна правка пережила перечитування"

# --- 4. Міграція теж не пишеться з застосунку -------------------------------
# Схему піднімає бот. Якби це робив застосунок, він поклав би на диск свій
# знімок — тобто рівно те, чого замок і не допускає.
gap()
raw = json.load(open(db_path, encoding="utf-8"))
raw["schema_version"] = 0
json.dump(raw, open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
before_mig = mtime()
gap()
data = tdb.load_db()
assert mtime() == before_mig, "застосунок записав міграцію"
# Але сама структура в пам'яті полагоджена — відповідь віддати він може.
assert data["schema_version"] >= 5, data["schema_version"]

# --- 5. Замок знімається — і бот знову пише ---------------------------------
tdb.set_read_only(False)
gap()
before_back = mtime()
gap()
tdb.save_db(tdb.db)
assert mtime() != before_back, "після зняття замка запис не відновився"

shutil.rmtree(work, ignore_errors=True)
print("замок: застосунок не пише ні даних, ні міграції; пам'ять і лічильник працюють")
