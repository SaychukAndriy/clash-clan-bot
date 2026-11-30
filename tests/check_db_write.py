"""Читання БД не має її переписувати.

Доти `load_db()` завжди закінчувалась записом файла. Виглядало нешкідливо, поки
БД читав лише бот на старті. Але Mini App кличе `reload_db()` на КОЖЕН запит —
і кожен запит переписував 1.2 МБ: dump з відступами, копія в .bak, fsync.

Гірше за повільність було інше. Застосунок клав на диск СВІЙ знімок, зроблений
до запису. Якщо бот зберігав щось між читанням і записом, ця зміна зникала — а
на правилі «пише лише бот» тримається вся черга заявок.

І третє: запис міняв час файла, тож перевірка «читати, лише якщо файл змінився»
не спрацьовувала ніколи. Кожен запит = повне перечитування.

Перевіряємо всі три наслідки через час зміни файла — це рівно те, на що
дивиться і застосунок.
"""
import json
import os
import sys
import tempfile
import time

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
os.environ["DB_FILE"] = db_path
os.environ["DB_FILE_BAK"] = db_path + ".bak"

sys.path.insert(0, ".")
from clan_bot import templates_db as tdb  # noqa: E402


def mtime():
    return os.path.getmtime(db_path)


def touch_gap():
    """Файлові системи бувають з грубим часом — інакше тест доводив би нічого."""
    time.sleep(0.05)


# --- 1. Перше завантаження створює файл ------------------------------------
assert os.path.exists(db_path), "load_db не створила БД при першому запуску"
first = mtime()

# --- 2. Повторне читання файл НЕ чіпає --------------------------------------
touch_gap()
tdb.load_db()
assert mtime() == first, "читання переписало БД, хоча міняти було нічого"

touch_gap()
tdb.load_db()
assert mtime() == first, "друге читання теж переписало БД"

# --- 3. reload_db без змін не перечитує і не пише ---------------------------
touch_gap()
assert tdb.reload_db() is True, "перше перечитування має статись"
after_reload = mtime()
assert after_reload == first, "reload_db переписала БД"
assert tdb.reload_db() is False, "перечитала вдруге, хоча файл не мінявся"
assert tdb.reload_db(force=True) is True, "force має перечитувати завжди"
assert mtime() == first, "force-перечитування теж не має писати"

# --- 4. Зміна ззовні (бот зберіг) — перечитується ---------------------------
touch_gap()
raw = json.load(open(db_path, encoding="utf-8"))
raw["players"] = {"#AAA": {"name": "новачок"}}
json.dump(raw, open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
changed_at = mtime()
assert changed_at != first, "тест не змінив файл — далі перевіряти нічого"
assert tdb.reload_db() is True, "не помітила чужого запису"
assert tdb.db.get("players", {}).get("#AAA"), "перечитала, але дані старі"
# І одразу ж — не перечитує знову. Саме тут ловився старий баг: load_db писала
# файл, час мінявся, і наступний запит вважав дані застарілими.
assert tdb.reload_db() is False, "після перечитування час запам'ятався неправильно"

# --- 5. Коли міняти ТРЕБА — пише ---------------------------------------------
# Прибираємо обов'язковий ключ: така БД мусить дозаповнитись і лягти на диск.
touch_gap()
raw = json.load(open(db_path, encoding="utf-8"))
raw.pop("chat_admins", None)
raw["schema_version"] = 0          # ще й міграція має відпрацювати
json.dump(raw, open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
before_fix = mtime()
touch_gap()
data = tdb.load_db()
assert mtime() != before_fix, "БД потребувала міграції, а запису не сталось"
assert data["schema_version"] >= 5, data["schema_version"]
assert isinstance(data.get("chat_admins"), dict)

# І одразу після міграції — знову тиша.
fixed = mtime()
touch_gap()
tdb.load_db()
assert mtime() == fixed, "після міграції читання знову почало писати"

# --- 6. Час «нуль» — це теж час ----------------------------------------------
# Файл із os.utime(0) виглядає як «мітка 0.0», і перевірка «якщо не mtime»
# вважала його відсутнім: перечитування мовчки не відбувалось. Спіймано тестом
# черги, тож лишаємо запобіжник і тут.
os.utime(db_path, (0, 0))
assert tdb.reload_db() is True, "файл із міткою 0 сприйнято як відсутній"

# --- 7. db_mtime — те саме число, що бачить кеш застосунку ------------------
assert tdb.db_mtime() == mtime()
os.remove(db_path)
assert tdb.db_mtime() == 0.0, "без файла має бути 0, а не виняток"
assert tdb.reload_db() is False, "без файла перечитувати нічого"

print("БД: читання не пише, перечитування ловить чужі зміни, міграція зберігається")
