"""
Архів тижнів КВ — у власних файлах, а не в загальній базі.

Уся база бота — один JSON, і `save_db` переписує його ЦІЛКОМ. Архів тижнів
складав із неї найбільший шматок (183 КБ із 592), хоч за природою він
дописується раз і більше не міняється: тиждень, що минув, заднім числом не
змінюється ніколи. Тобто кожне збереження бази — а їх десятки на день —
тягало за собою місяці історії задарма.

Тепер кожен клан має свій файл `archive/cw_weeks/<ТЕГ>.json`, і пишеться він
лише тоді, коли з'явився новий тиждень: раз на тиждень на клан.

**Ці дані невідновні.** Гра віддає лише ~10 останніх тижнів у `riverracelog`;
усе, що старше, існує тільки тут. Тому переселення зроблено з перевіркою:
спершу пишемо файли, перечитуємо їх і звіряємо з тим, що було в базі, — і лише
якщо збіглося байт у байт, прибираємо ключ із бази. Не збіглося — лишаємо все
як є й пишемо помилку. Гірший можливий результат: продовжуємо працювати
по-старому.

Читати можуть обидва процеси, писати — лише бот (Mini App у режимі лише
читання, див. `templates_db.set_read_only`).
"""

import json
import os
import re
import tempfile
import time

from .logging_config import module_logger
from .config_runtime import DB_FILE
from .templates_db import db, is_read_only, save_db

logger = module_logger(__name__)

ARCHIVE_DIR = os.path.join(os.path.dirname(os.path.abspath(DB_FILE)) or ".",
                           "archive", "cw_weeks")

# Прочитане тримаємо в пам'яті: тег → (час зміни файлу, дані).
# Час зміни — щоб Mini App побачив тиждень, дописаний ботом, і не показував
# знімок, зроблений на своєму старті.
_cache = {}
_decks_cache = {}
_events_cache = None


def _path(tag):
    return os.path.join(ARCHIVE_DIR, f"{tag}.json")


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def weeks_for(tag):
    """Тижні одного клану: {ключ_тижня: {...}}. Порожньо — архіву ще немає."""
    tag = str(tag or "").strip().upper()
    if not tag:
        return {}
    path = _path(tag)
    mtime = _mtime(path)
    if not mtime:
        # Файла немає — можливо, переселення ще не відбулось. Тоді правда все
        # ще в базі, і віддати треба її: інакше після оновлення коду й до
        # першої міграції аналітика показувала б порожньо.
        return dict(((db.get("cw_week_archive") or {}).get(tag) or {}))
    hit = _cache.get(tag)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("очікували словник тижнів")
    except Exception as e:  # noqa: BLE001 — архів не має валити звіт
        logger.error("%s не читається: %s", path, e)
        return dict(((db.get("cw_week_archive") or {}).get(tag) or {}))
    _cache[tag] = (mtime, data)
    return data


def _write_json(path, data, directory, prefix):
    """
    Атомарний запис: тимчасовий файл поруч, fsync, потім заміна.

    Поруч, а не в /tmp: `os.replace` атомарний лише в межах однієї файлової
    системи. Обрив живлення посеред запису лишить старий файл цілим, а не
    половину нового.
    """
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f"{prefix}_", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
        tmp = None
    finally:
        if tmp and os.path.isfile(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def save_weeks(tag, weeks):
    """Записати тижні одного клану. Пише лише бот."""
    tag = str(tag or "").strip().upper()
    if not tag:
        return False
    if is_read_only():
        # Той самий замок, що й на базі: застосунок не пише нічого. Мовчки, бо
        # сюди він потрапляє лише через спільний код читання.
        logger.debug("режим лише читання — %s не збережено", tag)
        return False
    _write_json(_path(tag), weeks, ARCHIVE_DIR, tag)
    _cache[tag] = (_mtime(_path(tag)), weeks)
    return True


# --------------------------------------------------- архів трекера колод

DECKS_DIR = os.path.join(os.path.dirname(ARCHIVE_DIR), "cw_decks")


def _decks_path(tag):
    return os.path.join(DECKS_DIR, f"{tag}.json")


def deck_archive_for(tag):
    """
    Знімки колод по днях за ОСТАННЮ завершену гонку одного клану.

    Профіль той самий, що й у тижнів: дописується раз на тиждень, читається
    щоразу, коли будують звіт «хто пропустив минулого тижня». У базі це було
    42 КБ, які переписувались десятки разів на день.
    """
    tag = str(tag or "").strip().upper()
    if not tag:
        return {}
    path = _decks_path(tag)
    mtime = _mtime(path)
    if not mtime:
        return dict(((db.get("cw_deck_tracker_archive") or {}).get(tag) or {}))
    hit = _decks_cache.get(tag)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("очікували словник")
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", path, e)
        return dict(((db.get("cw_deck_tracker_archive") or {}).get(tag) or {}))
    _decks_cache[tag] = (mtime, data)
    return data


def save_deck_archive(tag, record):
    tag = str(tag or "").strip().upper()
    if not tag or is_read_only():
        return False
    _write_json(_decks_path(tag), record, DECKS_DIR, tag)
    _decks_cache[tag] = (_mtime(_decks_path(tag)), record)
    return True


# ------------------------------------------------ гонка по днях (завершені тижні)

RACE_DAYS_DIR = os.path.join(os.path.dirname(ARCHIVE_DIR), "race_days")
RACE_DAYS_KEEP = 12
_race_days_cache = {}


def _race_days_path(tag):
    return os.path.join(RACE_DAYS_DIR, f"{tag}.json")


def race_days_weeks(tag):
    """
    Накопичені слава й колоди всієї групи по днях за завершені тижні — список, новіші в кінці.

    Доти `race_days` у базі тримав лише поточний тиждень і стирався на початку нового, тож
    «минулий тиждень по днях» узяти було нізвідки (17.09.2026).
    """
    tag = str(tag or "").strip().upper()
    path = _race_days_path(tag)
    mtime = _mtime(path)
    if not tag or not mtime:
        return []
    hit = _race_days_cache.get(tag)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            raise ValueError("очікували список")
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", path, e)
        return []
    _race_days_cache[tag] = (mtime, data)
    return data


def save_race_days_week(tag, record):
    """Дописати завершений тиждень. Той самий ключ удруге не дублюється — замінюється."""
    tag = str(tag or "").strip().upper()
    if not tag or is_read_only():
        return False
    weeks = [w for w in race_days_weeks(tag) if w.get("race_key") != record.get("race_key")]
    weeks.append(record)
    weeks = weeks[-RACE_DAYS_KEEP:]
    _write_json(_race_days_path(tag), weeks, RACE_DAYS_DIR, tag)
    _race_days_cache[tag] = (_mtime(_race_days_path(tag)), weeks)
    return True


# ------------------------------------------------ журнал вступів і виходів

EVENTS_FILE = os.path.join(os.path.dirname(ARCHIVE_DIR), "member_events.json")


def member_events():
    """
    Плаский журнал вступів і виходів. Один файл на всі клани — так само, як
    було в базі: читають його з фільтром по клану, а не цілими шматками.

    Сам список обмежений 90 днями (див. `_record_member_event`), тож він не
    росте вічно — але 60 КБ у кожному збереженні бази це 60 КБ дарма.
    """
    mtime = _mtime(EVENTS_FILE)
    if not mtime:
        return list(db.get("member_events") or [])
    global _events_cache
    if _events_cache and _events_cache[0] == mtime:
        return _events_cache[1]
    try:
        with open(EVENTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            raise ValueError("очікували список подій")
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", EVENTS_FILE, e)
        return list(db.get("member_events") or [])
    _events_cache = (mtime, data)
    return data


def save_member_events(events):
    if is_read_only():
        return False
    events = list(events or [])
    _write_json(EVENTS_FILE, events, os.path.dirname(EVENTS_FILE), "events")
    global _events_cache
    _events_cache = (_mtime(EVENTS_FILE), events)
    return True


def migrate_from_db():
    """
    Перенести архів із бази у файли. Один раз, із перевіркою.

    Порядок навмисний: спершу записати й ПЕРЕЧИТАТИ файли, звірити з тим, що в
    базі, і лише потім прибрати ключ. Дані невідновні, тож єдиний прийнятний
    ризик — лишити все як було.
    """
    if is_read_only():
        return 0
    moved = _migrate_decks() + _migrate_events()
    store = db.get("cw_week_archive")
    if not isinstance(store, dict) or not store:
        return moved

    failed = []
    for tag, weeks in store.items():
        tag = str(tag or "").strip().upper()
        if not tag or not isinstance(weeks, dict):
            continue
        if not save_weeks(tag, weeks):
            failed.append(tag)
            continue
        # Перечитуємо з диска НАЧИСТО, повз кеш: перевіряти пам'ять проти
        # пам'яті було б перевіркою ні про що.
        try:
            with open(_path(tag), "r", encoding="utf-8") as f:
                back = json.load(f)
        except Exception as e:  # noqa: BLE001
            logger.error("%s не перечитався: %s", tag, e)
            failed.append(tag)
            continue
        if back != weeks:
            logger.error("%s записався НЕ так, як був — не чіпаю базу", tag)
            failed.append(tag)
            continue
        moved += 1

    if failed:
        logger.error(
            "archive_store: переселення неповне (%s) — ключ у базі лишається",
            ", ".join(failed),
        )
        return 0

    db.pop("cw_week_archive", None)
    save_db(db)
    _cache.clear()
    logger.info("перенесено архів %s кланів у %s", moved, ARCHIVE_DIR)
    return moved


def _reread(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _migrate_decks():
    """Архів трекера колод — по файлу на клан."""
    store = db.get("cw_deck_tracker_archive")
    if not isinstance(store, dict) or not store:
        return 0
    for tag, rec in store.items():
        tag = str(tag or "").strip().upper()
        if not tag or not isinstance(rec, dict):
            continue
        if not save_deck_archive(tag, rec):
            logger.error("архів колод %s не записався — базу не чіпаю", tag)
            return 0
        try:
            if _reread(_decks_path(tag)) != rec:
                raise ValueError("записалось не те")
        except Exception as e:  # noqa: BLE001
            logger.error("архів колод %s не звірився: %s — базу не чіпаю", tag, e)
            return 0
    db.pop("cw_deck_tracker_archive", None)
    save_db(db)
    _decks_cache.clear()
    logger.info("перенесено архів колод: %s кланів", len(store))
    return 1


def _migrate_events():
    """Журнал вступів і виходів — один файл на всі клани."""
    events = db.get("member_events")
    if not isinstance(events, list) or not events:
        return 0
    if not save_member_events(events):
        logger.error("журнал подій не записався — базу не чіпаю")
        return 0
    try:
        if _reread(EVENTS_FILE) != events:
            raise ValueError("записалось не те")
    except Exception as e:  # noqa: BLE001
        logger.error("журнал подій не звірився: %s — базу не чіпаю", e)
        return 0
    db.pop("member_events", None)
    save_db(db)
    logger.info("перенесено журнал подій: %s записів", len(events))
    return 1


# ------------------------------------------------------------ мета КВ-колод

DECK_META_DIR = os.path.join(os.path.dirname(ARCHIVE_DIR), "deck_meta")
DECK_META_FILE = os.path.join(DECK_META_DIR, "world.json")
RANKED_FILE = os.path.join(DECK_META_DIR, "ranked.json")
# 🏆 Топ 100 (14.10.2026): реєстр усіх, хто будь-коли фінішував у топ-100 світу, і їхні КВ-сети.
TOP100_FILE = os.path.join(DECK_META_DIR, "top100.json")
# Архів мети по сезонах. Файл на сезон: `world-2026-09-07.json` (КВ-сезон, ключ —
# дата його старту) і `ranked-2026-09.json` (Ranked живе місяцями). Дописується
# раз на сезон і більше не міняється — тому файли, а не база.
SEASONS_DIR = os.path.join(DECK_META_DIR, "seasons")
# Скільки тримати: пів року, як попросив користувач. Старше прибирається при
# кожному новому записі — окремої задачі на прибирання не треба.
SEASON_KEEP_DAYS = 183
SEASON_KINDS = ("world", "ranked")
_SEASON_KEY = re.compile(r"^[0-9]{4}-[0-9]{2}(-[0-9]{2})?$")
_meta_cache = None
_ranked_cache = None
_own_cache = {}


def _own_path(tag):
    return os.path.join(DECK_META_DIR, "own", f"{tag}.json")


def deck_meta():
    """
    Світова мета колод: один знімок на всіх, не по кланах.

    Він однаковий для кожного, хто відкриє вкладку, тож і файл один. Це ще й
    єдина частина проєкту, яка при оренді не множиться на орендарів: збираємо
    раз уночі — показуємо всім.

    Порожньо означає «збирач ще не відпрацював», а не помилку: перший знімок
    з'являється після першого нічного проходу, історії заднім числом немає.
    """
    global _meta_cache
    mtime = _mtime(DECK_META_FILE)
    if not mtime:
        return {}
    if _meta_cache and _meta_cache[0] == mtime:
        return _meta_cache[1]
    try:
        with open(DECK_META_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("очікували словник")
    except Exception as e:  # noqa: BLE001 — мета не має валити вкладку
        logger.error("%s не читається: %s", DECK_META_FILE, e)
        return {}
    _meta_cache = (mtime, data)
    return data


def save_deck_meta(snapshot):
    """Записати світову мету. Пише лише бот."""
    global _meta_cache
    if is_read_only():
        logger.debug("режим лише читання — мету колод не зберігаю")
        return False
    if not isinstance(snapshot, dict) or not snapshot.get("arch"):
        # Порожній знімок затер би робочий. Обірваний прохід краще викинути.
        logger.error("порожній знімок мети — старий лишаю недоторканим")
        return False
    _write_json(DECK_META_FILE, snapshot, DECK_META_DIR, "world")
    _meta_cache = (_mtime(DECK_META_FILE), snapshot)
    return True


def ranked_decks():
    """
    Колоди топ-гравців світу з Ranked. Окремий файл — і це принципово.

    Ranked і КВ — різні ігри з різними правилами: у КВ чотири колоди без
    спільних карток і три спец-слоти, у Ranked одна колода й жодних обмежень.
    Змішати їх в одному знімку означало б рахувати популярність по двох різних
    вибірках — число вийшло б красиве й беззмістовне.
    """
    global _ranked_cache
    mtime = _mtime(RANKED_FILE)
    if not mtime:
        return {}
    if _ranked_cache and _ranked_cache[0] == mtime:
        return _ranked_cache[1]
    try:
        with open(RANKED_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("очікували словник")
    except Exception as e:  # noqa: BLE001 — не має валити вкладку
        logger.error("%s не читається: %s", RANKED_FILE, e)
        return {}
    _ranked_cache = (mtime, data)
    return data


_top100_cache = None


def top100():
    """{"registry": {"seasons": [...], "players": {тег: {best, season, name}}}, "sets": [...], ...} або {}."""
    global _top100_cache
    mtime = _mtime(TOP100_FILE)
    if not mtime:
        return {}
    if _top100_cache and _top100_cache[0] == mtime:
        return _top100_cache[1]
    try:
        with open(TOP100_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("очікували словник")
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", TOP100_FILE, e)
        return {}
    _top100_cache = (mtime, data)
    return data


def save_top100(data):
    global _top100_cache
    if is_read_only():
        return False
    if not isinstance(data, dict) or not (data.get("registry") or {}).get("players"):
        logger.error("порожній реєстр топ-100 — старий лишаю")
        return False
    _write_json(TOP100_FILE, data, DECK_META_DIR, "top100")
    _top100_cache = (_mtime(TOP100_FILE), data)
    return True


def save_ranked_decks(snapshot):
    """Записати знімок Ranked. Пише лише бот."""
    global _ranked_cache
    if is_read_only():
        logger.debug("режим лише читання — Ranked не зберігаю")
        return False
    if not isinstance(snapshot, dict) or not snapshot.get("arch"):
        logger.error("порожній знімок Ranked — старий лишаю недоторканим")
        return False
    _write_json(RANKED_FILE, snapshot, DECK_META_DIR, "ranked")
    _ranked_cache = (_mtime(RANKED_FILE), snapshot)
    return True


def _season_path(kind, key):
    """Шлях до архіву сезону або None. Ключ перевіряємо: інакше це шлях у чужу теку."""
    if kind not in SEASON_KINDS or not _SEASON_KEY.match(str(key or "")):
        return None
    return os.path.join(SEASONS_DIR, "%s-%s.json" % (kind, key))


# Кеш архівів за часом зміни файла. `season_list` іде в КОЖНУ відповідь
# `/api/decks`, а без кешу розбирав би кожен архівний файл (~130 КБ) щоразу: за
# пів року це дюжина файлів на кожне відкриття вкладки. Архів сезону після запису
# не міняється, тож mtime — надійний ключ.
_season_cache = {}


def season_snapshot(kind, key):
    """Знімок мети одного минулого сезону або {}."""
    path = _season_path(kind, key)
    if not path:
        return {}
    mtime = _mtime(path)
    if not mtime:
        return {}
    hit = _season_cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data = data if isinstance(data, dict) else {}
    except Exception as e:  # noqa: BLE001 — архів не має валити вкладку
        logger.error("архів сезону %s не читається: %s", path, e)
        return {}
    _season_cache[path] = (mtime, data)
    return data


def season_list(kind, now=None):
    """
    Минулі сезони, найсвіжіші першими: [{key, generated, battles, partial}].

    Лише опис, без самих колод: список іде в кожну відповідь `/api/decks`, а
    колоди сезону вантажаться, коли людина його відкриває.
    """
    if kind not in SEASON_KINDS or not os.path.isdir(SEASONS_DIR):
        return []
    now = now or time.time()
    out = []
    for name in os.listdir(SEASONS_DIR):
        if not (name.startswith(kind + "-") and name.endswith(".json")):
            continue
        key = name[len(kind) + 1:-5]
        snap = season_snapshot(kind, key)
        gen = int(snap.get("generated") or 0)
        if not snap.get("arch") or now - gen > SEASON_KEEP_DAYS * 86400:
            continue
        out.append({"key": key, "generated": gen, "battles": snap.get("battles"),
                    "season_start": snap.get("season_start"),
                    "season_end": snap.get("season_end"),
                    "partial": bool(snap.get("partial"))})
    out.sort(key=lambda x: -x["generated"])
    return out


def save_season_snapshot(kind, key, snapshot, now=None):
    """Покласти знімок сезону в архів і прибрати старші за пів року. Пише лише бот."""
    if is_read_only():
        return False
    path = _season_path(kind, key)
    if not path or not isinstance(snapshot, dict) or not snapshot.get("arch"):
        logger.error("архів сезону %s/%s: порожній знімок або поганий ключ", kind, key)
        return False
    _write_json(path, snapshot, SEASONS_DIR, "season")
    now = now or time.time()
    for name in os.listdir(SEASONS_DIR):
        if not name.endswith(".json"):
            continue
        full = os.path.join(SEASONS_DIR, name)
        try:
            with open(full, "r", encoding="utf-8") as f:
                gen = int((json.load(f) or {}).get("generated") or 0)
        except Exception:  # noqa: BLE001 — побитий файл не рятуємо
            gen = 0
        if gen and now - gen > SEASON_KEEP_DAYS * 86400:
            try:
                os.remove(full)
                _season_cache.pop(full, None)
            except OSError:
                pass
    return True


def own_decks_for(tag):
    """КВ-колоди гравців одного клану, відновлені з журналів боїв."""
    tag = str(tag or "").strip().upper()
    if not tag:
        return {}
    path = _own_path(tag)
    mtime = _mtime(path)
    if not mtime:
        return {}
    hit = _own_cache.get(tag)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("очікували словник")
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", path, e)
        return {}
    _own_cache[tag] = (mtime, data)
    return data


def save_own_decks(tag, record):
    tag = str(tag or "").strip().upper()
    if not tag or is_read_only():
        return False
    _write_json(_own_path(tag), record, os.path.join(DECK_META_DIR, "own"), tag)
    _own_cache[tag] = (_mtime(_own_path(tag)), record)
    return True


RATING_DIR = os.path.join(os.path.dirname(ARCHIVE_DIR), "rating")
_rating_cache = {}


def _rating_path(tag):
    return os.path.join(RATING_DIR, f"{tag}.json")


def rating_for(tag):
    """Порахований наперед рейтинг гравців клану (див. `rating_cache.py`) або {}."""
    tag = str(tag or "").strip().upper()
    path = _rating_path(tag) if tag else ""
    mtime = _mtime(path) if path else 0
    if not mtime:
        return {}
    hit = _rating_cache.get(tag)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data = data if isinstance(data, dict) else {}
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", path, e)
        return {}
    _rating_cache[tag] = (mtime, data)
    return data


def save_rating(tag, record):
    tag = str(tag or "").strip().upper()
    if not tag or is_read_only() or not (record or {}).get("rows"):
        return False
    _write_json(_rating_path(tag), record, RATING_DIR, tag)
    _rating_cache[tag] = (_mtime(_rating_path(tag)), record)
    return True


MATCHUPS_DIR = os.path.join(DECK_META_DIR, "matchups")
_match_cache = {}


def _match_path(tag):
    return os.path.join(MATCHUPS_DIR, f"{tag}.json")


def matchups_for(tag):
    """Накопичені КВ-бої 1 на 1 клану (див. `matchups.py`) або {}."""
    tag = str(tag or "").strip().upper()
    path = _match_path(tag) if tag else ""
    mtime = _mtime(path) if path else 0
    if not mtime:
        return {}
    hit = _match_cache.get(tag)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data = data if isinstance(data, dict) else {}
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", path, e)
        return {}
    _match_cache[tag] = (mtime, data)
    return data


def save_matchups(tag, record):
    tag = str(tag or "").strip().upper()
    if not tag or is_read_only():
        return False
    _write_json(_match_path(tag), record, MATCHUPS_DIR, tag)
    _match_cache[tag] = (_mtime(_match_path(tag)), record)
    return True


CARD_TREND_FILE = os.path.join(DECK_META_DIR, "card_trend.json")
_trend_cache = None


def card_trend():
    """Історія часток карток по днях (див. `card_trend.py`), найстаріші першими."""
    global _trend_cache
    mtime = _mtime(CARD_TREND_FILE)
    if not mtime:
        return []
    if _trend_cache and _trend_cache[0] == mtime:
        return _trend_cache[1]
    try:
        with open(CARD_TREND_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        data = [h for h in (data.get("days") or []) if isinstance(h, dict)]
    except Exception as e:  # noqa: BLE001 — тренд не має валити вкладку
        logger.error("%s не читається: %s", CARD_TREND_FILE, e)
        return []
    _trend_cache = (mtime, data)
    return data


def save_card_trend(days):
    global _trend_cache
    if is_read_only() or not isinstance(days, list):
        return False
    _write_json(CARD_TREND_FILE, {"days": days}, DECK_META_DIR, "trend")
    _trend_cache = (_mtime(CARD_TREND_FILE), days)
    return True


FAV_DIR = os.path.join(os.path.dirname(ARCHIVE_DIR), "deck_fav")
_fav_cache = {}


def _fav_path(user_id):
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return None
    return os.path.join(FAV_DIR, f"{uid}.json") if uid > 0 else None


def deck_favorites(user_id):
    """
    Обрані колоди й набори однієї людини: {decks, sets}.

    Файл на людину, а не розділ бази: сердечко тиснуть часто, а `save_db`
    переписує базу цілком.
    """
    from .deck_favorites import normalize

    path = _fav_path(user_id)
    mtime = _mtime(path) if path else 0
    if not mtime:
        return normalize({})
    hit = _fav_cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = normalize(json.load(f))
    except Exception as e:  # noqa: BLE001 — обрані не мають валити вкладку
        logger.error("%s не читається: %s", path, e)
        return normalize({})
    _fav_cache[path] = (mtime, data)
    return data


def save_deck_favorites(user_id, state):
    path = _fav_path(user_id)
    if not path or is_read_only():
        return False
    _write_json(path, state, FAV_DIR, "fav")
    _fav_cache[path] = (_mtime(path), state)
    return True


def delete_clan(tag):
    """
    Прибрати архівні файли клану, якого більше немає.

    Доти прибирання жило в CLAN_KEYED_SECTIONS — списку розділів БАЗИ. Відколи
    архів переїхав у файли, той список його не бачить, і після видалення клану
    на диску лишались би сироти: тижні й колоди неіснуючого клану.
    """
    tag = str(tag or "").strip().upper()
    if not tag or is_read_only():
        return 0
    removed = 0
    for path in (_path(tag), _decks_path(tag), _own_path(tag), _match_path(tag),
                 _rating_path(tag)):
        try:
            if os.path.isfile(path):
                os.remove(path)
                removed += 1
        except OSError as e:
            logger.warning("не вдалось прибрати %s: %s", path, e)
    _cache.pop(tag, None)
    _decks_cache.pop(tag, None)
    _own_cache.pop(tag, None)
    _match_cache.pop(tag, None)
    _rating_cache.pop(tag, None)
    if removed:
        logger.info("прибрано архівних файлів клану %s: %s", tag, removed)
    return removed


# Історія гравців (див. `player_history.py`): файл на ігровий тег, а не на клан —
# гравець переходить між кланами альянсу, а історія лишається його.
PLAYER_HISTORY_DIR = os.path.join(os.path.dirname(ARCHIVE_DIR), "player_history")
PLAYER_RANKS_FILE = os.path.join(PLAYER_HISTORY_DIR, "_index.json")
_history_cache = {}
_ranks_cache = None
_TAG_FILE_RE = re.compile(r"^[0-9A-Z]{3,15}$")


def _history_path(tag):
    tag = str(tag or "").strip().lstrip("#").upper()
    # Тег іде в ім'я файла — лише символи тегу, жодних «..» чи слешів.
    return os.path.join(PLAYER_HISTORY_DIR, f"{tag}.json") if _TAG_FILE_RE.match(tag) else ""


def _read_json_cached(path, cache, key):
    mtime = _mtime(path) if path else 0
    if not mtime:
        return {}
    hit = cache.get(key)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data = data if isinstance(data, dict) else {}
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", path, e)
        return {}
    cache[key] = (mtime, data)
    return data


def player_history_for(tag):
    """Щоденні знімки одного гравця або {}."""
    path = _history_path(tag)
    return _read_json_cached(path, _history_cache, path) if path else {}


def save_player_history(tag, record):
    path = _history_path(tag)
    if not path or is_read_only() or not (record or {}).get("days"):
        return False
    _write_json(path, record, PLAYER_HISTORY_DIR, "h")
    _history_cache[path] = (_mtime(path), record)
    return True


def player_ranks():
    """Відсортовані значення по гравцях наших кланів (для «вищий, ніж у X%») або {}."""
    global _ranks_cache
    cache = {} if _ranks_cache is None else _ranks_cache
    out = _read_json_cached(PLAYER_RANKS_FILE, cache, "ranks")
    _ranks_cache = cache
    return out


def save_player_ranks(record):
    if is_read_only() or not (record or {}).get("players"):
        return False
    _write_json(PLAYER_RANKS_FILE, record, PLAYER_HISTORY_DIR, "_index")
    return True


RANKINGS_FILE = os.path.join(os.path.dirname(ARCHIVE_DIR), "rankings.json")
_rankings_cache = None


def rankings():
    """🌍 Знімки рейтингів кланів КВ по днях + сусіди (clan_bot/clan_rankings.py) або {}."""
    global _rankings_cache
    mtime = _mtime(RANKINGS_FILE)
    if not mtime:
        return {}
    if _rankings_cache and _rankings_cache[0] == mtime:
        return _rankings_cache[1]
    try:
        with open(RANKINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("очікували словник")
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", RANKINGS_FILE, e)
        return {}
    _rankings_cache = (mtime, data)
    return data


def save_rankings(data):
    global _rankings_cache
    if is_read_only() or not isinstance(data, dict) or not data.get("days"):
        return False
    _write_json(RANKINGS_FILE, data, os.path.dirname(RANKINGS_FILE), "rankings")
    _rankings_cache = (_mtime(RANKINGS_FILE), data)
    return True


WORLD_MU_FILE = os.path.join(DECK_META_DIR, "world_mu.json")
_world_mu_cache = None


def world_mu():
    """🛡 Пари архетипів світової мети по днях (clan_bot/world_matchups.py) або {}."""
    global _world_mu_cache
    mtime = _mtime(WORLD_MU_FILE)
    if not mtime:
        return {}
    if _world_mu_cache and _world_mu_cache[0] == mtime:
        return _world_mu_cache[1]
    try:
        with open(WORLD_MU_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("очікували словник")
    except Exception as e:  # noqa: BLE001
        logger.error("%s не читається: %s", WORLD_MU_FILE, e)
        return {}
    _world_mu_cache = (mtime, data)
    return data


def save_world_mu(data):
    global _world_mu_cache
    if is_read_only() or not isinstance(data, dict):
        return False
    _write_json(WORLD_MU_FILE, data, DECK_META_DIR, "world_mu")
    _world_mu_cache = (_mtime(WORLD_MU_FILE), data)
    return True
