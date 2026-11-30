"""Архів тижнів КВ переселяється у власні файли — і нічого не губить.

Навіщо переселення: уся база — один JSON, і `save_db` переписує його ЦІЛКОМ.
Архів тижнів був найбільшим шматком (183 КБ із 592), хоч дописується раз на
тиждень і більше не міняється. Тобто десятки збережень на день тягали за собою
місяці історії задарма.

Чому це найнебезпечніша зміна за сесію: **ці дані невідновні**. Гра віддає
лише ~10 останніх тижнів у `riverracelog`, усе старше існує тільки в нас. Тому
перевіряємо не «переселилось», а межі:

- поки файлів немає, читання бере дані З БАЗИ (інакше між оновленням коду й
  першою міграцією аналітика показувала б порожньо);
- міграція звіряє записане з тим, що було, і **прибирає ключ лише при точному
  збігу**; не збіглося — лишає базу недоторканою;
- застосунок не пише нічого навіть тут.
"""
import io
import json
import os
import shutil
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")

WEEKS_A = {"77_1": {"season_id": 77, "section": 1, "fame": 180000},
           "77_2": {"season_id": 77, "section": 2, "fame": 175000}}
WEEKS_B = {"77_1": {"season_id": 77, "section": 1, "fame": 90000}}

json.dump({"schema_version": 5, "clans": {}, "players": {},
           "cw_week_archive": {"AAA": dict(WEEKS_A), "BBB": dict(WEEKS_B)}},
          io.open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.environ["DB_FILE"] = db_path
os.environ["DB_FILE_BAK"] = db_path + ".bak"

sys.path.insert(0, ".")
from clan_bot import archive_store as A          # noqa: E402
from clan_bot import templates_db as tdb         # noqa: E402

assert A.ARCHIVE_DIR.startswith(work), f"архів має лежати біля БД, а лежить у {A.ARCHIVE_DIR}"

# --- 1. Поки файлів немає — читаємо з бази ----------------------------------
# Це вікно між оновленням коду й першою міграцією. Порожньо тут означало б, що
# аналітика на кілька секунд «втратила» рік історії.
assert A.weeks_for("AAA") == WEEKS_A, "до міграції архів має братись із бази"
assert A.weeks_for("НЕМАЄ") == {}
assert A.weeks_for("") == {}

# --- 2. Міграція переносить і прибирає ключ ---------------------------------
moved = A.migrate_from_db()
assert moved == 2, moved
assert "cw_week_archive" not in tdb.db, "ключ лишився в базі після переселення"
assert os.path.isfile(os.path.join(A.ARCHIVE_DIR, "AAA.json"))

# Дані ті самі — і саме з ДИСКА, а не з пам'яті.
A._cache.clear()
assert A.weeks_for("AAA") == WEEKS_A
assert A.weeks_for("BBB") == WEEKS_B
# І на диску теж, а не лише у відповіді функції.
on_disk = json.load(io.open(os.path.join(A.ARCHIVE_DIR, "AAA.json"), encoding="utf-8"))
assert on_disk == WEEKS_A, on_disk

# Повторна міграція нічого не робить: ключа вже немає.
assert A.migrate_from_db() == 0

# --- 3. Дописування нового тижня --------------------------------------------
new = dict(WEEKS_A)
new["77_3"] = {"season_id": 77, "section": 3, "fame": 160000}
assert A.save_weeks("AAA", new)
A._cache.clear()
assert len(A.weeks_for("AAA")) == 3
assert A.weeks_for("BBB") == WEEKS_B, "запис одного клану зачепив інший"

# --- 4. Кеш віддає свіже, коли файл змінився ззовні -------------------------
# Так виглядає життя Mini App: бот дописав тиждень, а застосунок працює далі.
assert A.weeks_for("AAA")            # наповнили кеш
import time                                              # noqa: E402
time.sleep(0.05)
outside = dict(new)
outside["77_4"] = {"season_id": 77, "section": 4, "fame": 150000}
io.open(os.path.join(A.ARCHIVE_DIR, "AAA.json"), "w", encoding="utf-8").write(
    json.dumps(outside, ensure_ascii=False))
assert len(A.weeks_for("AAA")) == 4, "кеш віддав старе після чужого запису"

# --- 5. Побитий файл не валить звіт -----------------------------------------
io.open(os.path.join(A.ARCHIVE_DIR, "BBB.json"), "w", encoding="utf-8").write("{зламано")
A._cache.clear()
assert A.weeks_for("BBB") == {}, "побитий файл має віддати порожньо, а не впасти"

# --- 6. Застосунок не пише навіть архів -------------------------------------
tdb.set_read_only(True)
before = json.load(io.open(os.path.join(A.ARCHIVE_DIR, "AAA.json"), encoding="utf-8"))
assert A.save_weeks("AAA", {"хакнуто": 1}) is False, "застосунок записав архів"
after = json.load(io.open(os.path.join(A.ARCHIVE_DIR, "AAA.json"), encoding="utf-8"))
assert after == before, "файл змінився в режимі лише читання"
assert A.migrate_from_db() == 0, "застосунок запустив міграцію"
tdb.set_read_only(False)

# --- 7. Міграція, що не змогла записати, НЕ чіпає базу ----------------------
# Найважливіша перевірка файла: краще лишити все як було, ніж прибрати ключ і
# не мати куди подітись.
tdb.db["cw_week_archive"] = {"CCC": {"77_1": {"season_id": 77}}}
real_save = A.save_weeks
A.save_weeks = lambda tag, weeks: False          # ніби диск повний
try:
    assert A.migrate_from_db() == 0
    assert "cw_week_archive" in tdb.db, "ключ прибрано, хоч файли не записались"
    assert tdb.db["cw_week_archive"]["CCC"], "дані зникли"
finally:
    A.save_weeks = real_save

# --- 8. Журнал подій і архів колод — те саме, але свої форми ---------------
EVENTS = [{"tag": "P1", "clan_tag": "AAA", "type": "join", "ts": 1},
          {"tag": "P2", "clan_tag": "BBB", "type": "leave", "ts": 2}]
DECKS = {"AAA": {"race_key": "77_1", "daily": {"1": {"P1": 4}}}}

tdb.db["member_events"] = list(EVENTS)
tdb.db["cw_deck_tracker_archive"] = {k: dict(v) for k, v in DECKS.items()}
# Поки файлів немає — читаємо з бази, як і тижні.
assert A.member_events() == EVENTS
assert A.deck_archive_for("AAA") == DECKS["AAA"]

assert A.migrate_from_db() >= 2
assert "member_events" not in tdb.db, "журнал лишився в базі"
assert "cw_deck_tracker_archive" not in tdb.db, "архів колод лишився в базі"

A._events_cache = None
A._decks_cache.clear()
assert A.member_events() == EVENTS, "журнал не читається з файла"
assert A.deck_archive_for("AAA") == DECKS["AAA"], "архів колод не читається з файла"

# Дописування події
ev = A.member_events() + [{"tag": "P3", "clan_tag": "AAA", "type": "join", "ts": 3}]
assert A.save_member_events(ev)
A._events_cache = None
assert len(A.member_events()) == 3

# --- 9. Видалення клану прибирає його файли --------------------------------
# Доти прибирання жило у списку розділів БАЗИ, який файлів не бачить, — і після
# видалення клану на диску лишались би сироти.
assert A.save_weeks("ZZZ", {"77_1": {"season_id": 77}})
assert A.save_deck_archive("ZZZ", {"race_key": "77_1"})
assert os.path.isfile(os.path.join(A.ARCHIVE_DIR, "ZZZ.json"))
assert A.delete_clan("ZZZ") == 2, "мали зникнути обидва файли"
assert not os.path.isfile(os.path.join(A.ARCHIVE_DIR, "ZZZ.json"))
assert A.weeks_for("ZZZ") == {} and A.deck_archive_for("ZZZ") == {}
assert A.delete_clan("ZZZ") == 0, "повторне видалення має бути тихим"
# Сусідів не зачепили.
assert A.deck_archive_for("AAA") == DECKS["AAA"]

# І застосунок нічого не видаляє.
tdb.set_read_only(True)
assert A.delete_clan("AAA") == 0
tdb.set_read_only(False)
assert A.deck_archive_for("AAA") == DECKS["AAA"], "застосунок таки видалив"

shutil.rmtree(work, ignore_errors=True)
print("архіви: тижні, колоди й журнал подій — у файлах, з перевіркою й прибиранням")
