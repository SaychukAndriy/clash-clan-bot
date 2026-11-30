"""
Модуль пакета clan_bot (колишній фрагмент bot.py).
"""

from .config_runtime import *

# ==========================================
# 🚪 ШАБЛОНИ
# ==========================================
LEAVE_TEMPLATES = [
    "🚪 <b>{name}</b> пішов шукати той самий борщ, що готувала бабуся! 🍲\nЛегенда каже, що він повернеться.",
    "🚪 <b>{name}</b> вирушив у вільне плавання! ⛵\nПобачимось у наступній локації, легендо! 🗺️",
    "🚪 ТЕРМІНОВЕ ПОВІДОМЛЕННЯ! <b>{name}</b> втік на свободу! 🦅",
    "🚪 <b>{name}</b> активував режим 'Вовк-одинак' 🐺",
    "🚪 <b>{name}</b> пішов за молоком... у 2019-му 😅",
    "🚪 <b>{name}</b> просто вийшов подихати свіжим повітрям. 🌳☀️"
]

JOIN_TEMPLATES = [
    "🎉 <b>{name}</b> повернувся після важкого фарму в 2v2! 💎⚔️",
    "🎉 <b>{name}</b> нарешті виграв ту саму битву! 🏆😅",
    "🎉 <b>{name}</b> повернувся з Арени 15! 😱👑",
    "🎉 <b>{name}</b> закінчив дивитися реплеї поразок! 📹🔥",
    "🎉 <b>{name}</b> повернувся після апдейту балансу! ⚖️✨",
    "🎉 <b>{name}</b> знайшов Wi-Fi і нарешті може грати! 📶✨"
]

# ==========================================
# 📂 РОБОТА З ДАНИМИ
# ==========================================
def load_jokes():
    if not os.path.exists(JOKES_FILE):
        return ["Жартів поки немає 🤷‍♂️"]
    try:
        with open(JOKES_FILE, 'r', encoding='utf-8') as f:
            content = f.read()
        jokes = [j.strip() for j in content.split('---') if j.strip()]
        return jokes if jokes else ["Файл з жартами порожній 🤷‍♂️"]
    except Exception as e:
        logger.error(f"Error loading jokes: {e}")
        return ["Помилка читання жартів."]

JOKES_LIST = load_jokes()


def _normalize_chat_admins_dict(ca):
    """
    Приводить chat_admins до вигляду { \"-100...\": {owner, super, admin} }.
    Якщо в JSON були дубль-ключі або зламані записи — відкидаємо сміття, об’єднуємо списки id.
    """
    if not isinstance(ca, dict):
        return {}
    merged = {}
    for k, v in ca.items():
        sk = str(k).strip()
        if not sk or not isinstance(v, dict):
            continue
        base = merged.setdefault(sk, {"owner": [], "super": [], "admin": []})
        for role in ("owner", "super", "admin"):
            lst = v.get(role)
            if not isinstance(lst, list):
                continue
            for uid in lst:
                try:
                    uid_i = int(uid)
                except (TypeError, ValueError):
                    continue
                if uid_i not in base[role]:
                    base[role].append(uid_i)
    return merged


_read_only = False
_read_only_blocked = 0


def _atomic_json_write(path, bak_path, obj):
    """
    Пише JSON атомарно: спочатку у тимчасовий файл у тій самій теці, fsync,
    копіює старий path у bak_path, потім os.replace — щоб при обриві живлення
    не залишився наполовину записаний clan_members.json.
    """
    abs_path = os.path.abspath(path)
    dir_name = os.path.dirname(abs_path) or os.getcwd()
    fd, tmp_path = tempfile.mkstemp(prefix="clan_members_", suffix=".tmp", dir=dir_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=4)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        if os.path.isfile(abs_path):
            try:
                shutil.copy2(abs_path, bak_path)
            except OSError as e:
                logger.warning(f"Не вдалося оновити резервну копію БД ({bak_path}): {e}")
        os.replace(tmp_path, abs_path)
        tmp_path = None
    finally:
        if tmp_path and os.path.isfile(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def load_db():
    """
    Завантажує локальну БД з JSON і гарантує наявність усіх потрібних полів.
    Також виконує просту «міграцію» схеми (schema_version), щоб при оновленні коду
    старі дані не ламались.

    Записує файл назад **лише якщо справді щось змінила** — міграція, нормалізація
    чи дозаповнення пропущених ключів. Доти запис був безумовний, і кожне читання
    переписувало весь файл: 1.2 МБ dump + копія в .bak + fsync на КОЖЕН запит
    Mini App. Гірше за повільність було інше — застосунок віддавав на диск свій
    знімок, і зміна, яку бот зберіг між читанням і записом, тихо зникала. Правило
    «пише лише бот» трималось на тому, що ніхто не дивився в цю функцію.
    """
    default_data = {
        "players": {},
        "admins": [],
        "super_admins": [],
        "chat_admins": {},          # локальні ролі для кожного чату: owner/super/admin
        "defense_text": DEFAULT_DEFENSE,
        "defense_text_by_clan": {},  # per-clan defense lists
        "onboarding": {},            # стани онбордингу чатів
        "reception_texts_by_chat": {},  # кастомні тексти привітань у приймальних чатах
        "reception_texts_by_chat": {},  # кастомні тексти для приймалень (по chat_id)
        # Нові поля для багатоклановості
        "schema_version": 0,
        "clans": {},
        "bot_instances": {},
        "pending_defense_guide": {},  # очікувані гіди захисту для користувачів (по user_id)
        "pending_staff_guide": {},  # гайд для соруків з /setup — доставка після /start у ЛС
        "pm_ui_lang": {},             # мова інтерфейсу ЛС: { "user_id": "uk"|"en" }
        "subscriptions": {},          # підписки по чатах: {chat_id: {...}}
        "cw_deck_tracker": {},        # знімки decksUsed по днях river race (по клану)
        "cw_excuses": {},             # /причина: {player_tag: {text, ts, ttl_days?, clan_tag, telegram_user_id}}
        "cw_excuse_pending": {},      # очікування вибору днів: {user_id: {player_tag, text, clan_tag, ts}}
        "member_events": [],          # історія вступів/виходів: [{tag, name, clan_tag, type, ts}]
    }

    data = default_data
    # Чи довелось правити те, що лежало на диску. Тільки тоді пишемо назад.
    changed = False
    loaded = None
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
        except Exception as e:
            logger.error(f"Помилка читання {DB_FILE} (можливо обірваний запис після збою): {e}")
    if loaded is None and os.path.exists(DB_FILE_BAK):
        try:
            with open(DB_FILE_BAK, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                logger.warning(
                    "Відновлено БД з %s — основний файл був пошкоджений або порожній.",
                    DB_FILE_BAK,
                )
        except Exception as e:
            logger.error(f"Не вдалося прочитати резервну копію {DB_FILE_BAK}: {e}")
    if isinstance(loaded, dict):
        data.update(loaded)
    else:
        # Файла не було або він побитий — щойно зібрану БД треба покласти на диск.
        changed = True

    # Нормалізація chat_admins: ключі лише str(chat_id); злиття дублікатів (рідко після ручного редагування / копій).
    _ca_before = data.get("chat_admins")
    data["chat_admins"] = _normalize_chat_admins_dict(_ca_before)
    if data["chat_admins"] != _ca_before:
        changed = True

    # Гарантуємо наявність базових ключів
    for key, value in default_data.items():
        if key not in data:
            data[key] = value
            changed = True

    # Доти тут SHARED_ACCOUNT_ID (анонімний адмін групи) щоразу дописувався в глобальні
    # супер-адміни. Тепер права лише на рівні клану (roles.py), а анонімному адміну
    # їх дає is_admin у тому чаті, де він пише.

    # --- МІГРАЦІЯ СХЕМИ ---
    schema_version = data.get("schema_version", 0)

    # v0 -> v1: додаємо опис кланів та прив'язку чатів, якщо їх ще немає
    if schema_version == 0:
        clans = data.get("clans") or {}
        bot_instances = data.get("bot_instances") or {}
        # Створюємо дефолтний запис для поточного основного клану, якщо його немає
        tag = CLAN_TAG
        if tag not in clans:
            clans[tag] = {
                "tag": tag,
                "name": CLAN_NAME,
                "main_chat_id": CHAT_ID,
                "log_chat_id": LOG_CHAT_ID,
                "reception_chat_id": RECEPTION_CHAT_ID,
                "min_cw": MIN_CLAN_FAME_FOR_STATS,
                "language": "uk",
            }
        # Прив'язуємо основний чат до цього клану, якщо ще не прив'язаний
        if str(CHAT_ID) not in bot_instances:
            bot_instances[str(CHAT_ID)] = tag
        data["clans"] = clans
        data["bot_instances"] = bot_instances
        schema_version = 1

    # v1 -> v2: defense per clan (defense_text_by_clan)
    if schema_version == 1:
        defense_text_by_clan = data.get("defense_text_by_clan") or {}
        if CLAN_TAG not in defense_text_by_clan:
            defense_text = data.get("defense_text", DEFAULT_DEFENSE) or ""
            if defense_text.strip() and defense_text.strip() != DEFAULT_DEFENSE.strip():
                defense_text_by_clan[CLAN_TAG] = defense_text
        data["defense_text_by_clan"] = defense_text_by_clan
        schema_version = 2

    # v2 -> v3: поле subscriptions для підписок
    if schema_version == 2:
        subs = data.get("subscriptions")
        if not isinstance(subs, dict):
            subs = {}
        data["subscriptions"] = subs
        schema_version = 3

    # v3 -> v4: знімки колод КВ по днях тижня (для звіту «хто пропустив»)
    if schema_version == 3:
        if not isinstance(data.get("cw_deck_tracker"), dict):
            data["cw_deck_tracker"] = {}
        schema_version = 4

    # v4 -> v5: альянс переїжджає з коду в базу.
    #
    # Доти склад альянсу й сходинки ротації лежали в alliance_config.py, і
    # додати клан означало правку коду з деплоєм. Засіваємо базу тим самим
    # списком — поведінка не міняється жодним рядком, — а далі правда живе тут.
    if schema_version == 4:
        from .alliance_config import ALLIANCE_SEED_ID, seed_alliance_record

        alliances = data.get("alliances")
        if not isinstance(alliances, dict):
            alliances = {}
        if not alliances:
            alliances[ALLIANCE_SEED_ID] = seed_alliance_record(OWNER_ID)
        data["alliances"] = alliances
        # Позначка на клані — щоб від клану дійти до альянсу за один крок, а не
        # перебирати склад усіх.
        clans = data.get("clans") or {}
        for tier in alliances[ALLIANCE_SEED_ID].get("clans") or []:
            tag = str(tier.get("tag") or "").strip().replace("#", "").upper()
            if tag and tag in clans and not clans[tag].get("alliance_id"):
                clans[tag]["alliance_id"] = ALLIANCE_SEED_ID
        data["clans"] = clans
        schema_version = 5

    # v5 -> v6: колись переносила підписки (тарифи); тарифи скасовано 27.09.2026, код прибрано 06.10.2026.
    # Записи `subscriptions` у базі лишаються як є — крок лише піднімає версію.
    if schema_version == 5:
        schema_version = 6

    # v6 -> v7: права на рівні клану; глобальні admins / super_admins — в архів
    # legacy_global_admins (погоджено 16.09.2026).
    if schema_version == 6:
        from .roles import migrate_v7

        migrate_v7(data)
        schema_version = 7

    if data.get("schema_version") != schema_version:
        changed = True
    data["schema_version"] = schema_version

    # Пишемо лише те, що справді змінили. Читання — це читання.
    # `_read_only` тут теж діє: міграцію робить бот, а не застосунок.
    if changed and not _read_only:
        try:
            _atomic_json_write(DB_FILE, DB_FILE_BAK, data)
        except Exception as e:
            logger.error(f"DB Save Error (during load/migration): {e}")

    return data

# Процес, якому писати БД заборонено (Mini App). Не «домовленість», а замок.
#
# Домовленість була: «пише лише бот, застосунок кладе заявку в чергу». І вона
# протікала. `get_debtors_info` — звичайне читання з точки зору застосунку —
# усередині кличе `_cw_race_update_tracker`, а той зберігає БД. Тобто кожне
# відкриття вкладки «Звіти» писало цілий файл із чужого процесу: якби бот
# зберіг щось між читанням і цим записом, його зміна зникла б.
#
# Знайти всі такі шляхи перебором неможливо — «читання», яке всередині пише,
# виглядає як читання. Тому не шукаємо, а забороняємо: у застосунку save_db
# нічого не робить. Правки в пам'яті лишаються (вони й потрібні тому, хто
# рахує), але на диск не потрапляють, а найближчий reload_db їх відкине.
def set_read_only(value=True):
    """Викликає Mini App при старті. Бот — ніколи."""
    global _read_only
    _read_only = bool(value)
    if _read_only:
        logger.info("БД у режимі лише читання: цей процес у файл не пише")


def is_read_only():
    return _read_only


def read_only_blocked_count():
    """Скільки записів відхилено — видно в /api/ping, щоб протікання не мовчали."""
    return _read_only_blocked


def save_db(data):
    global _read_only_blocked
    if _read_only:
        _read_only_blocked += 1
        # Перший раз — гучно: означає, що якийсь «читальний» шлях усередині
        # пише, і про це варто знати, навіть якщо шкоди вже й немає.
        (logger.warning if _read_only_blocked == 1 else logger.debug)(
            "save_db у режимі лише читання — запис пропущено (разів: %s)",
            _read_only_blocked,
        )
        return
    with db_lock:
        try:
            _atomic_json_write(DB_FILE, DB_FILE_BAK, data)
        except Exception as e:
            logger.error(f"DB Save Error: {e}")

db = load_db()

_last_reload_mtime = None


def db_mtime():
    """
    Час останньої зміни файлу БД, 0 — файлу немає.

    Єдиний дешевий спосіб для стороннього процесу дізнатись «чи бот щось писав».
    На ньому тримається і перечитування, і кеш відповідей застосунку: поки час
    той самий, дані ті самі, і жоден кеш не може віддати застаріле.
    """
    try:
        return os.path.getmtime(DB_FILE)
    except OSError:
        return 0.0


def reload_db(force=False):
    """
    Перечитати БД з диска в ТУ САМУ структуру.

    Саме в ту саму, а не в нову: пів проєкту робить `from .templates_db import
    db`, тож присвоєння нового словника до тих модулів не дійшло б — вони й далі
    дивились би на стару копію.

    Потрібно процесу, який БД не пише (Mini App): інакше він до кінця свого
    життя показує знімок, зроблений на старті. Бот цього не викликає — він
    єдиний, хто пише, і його копія завжди свіжа.

    Повертає True, якщо дані справді перечитались.
    """
    global _last_reload_mtime
    # Саме перевірка існування, а не «db_mtime() порожній»: нуль — це теж час (так
    # виглядає файл із os.utime(0), і саме на цьому спіткнувся тест черги).
    if not os.path.exists(DB_FILE):
        return False
    mtime = db_mtime()
    if not force and mtime == _last_reload_mtime:
        return False
    try:
        fresh = load_db()
    except Exception as e:
        logger.error("Не вдалося перечитати БД: %s", e)
        return False
    with db_lock:
        db.clear()
        db.update(fresh)
    # Час зчитуємо ЗАНОВО: load_db міг дописати файл (міграція), і тоді запам'ятати
    # старий час означало б перечитувати БД на кожен наступний запит без причини.
    # Саме так воно й працювало, поки load_db писала завжди.
    _last_reload_mtime = db_mtime()
    return True

try:
    _n_ca = len(db.get("chat_admins") or {})
    logger.debug("БД %s: завантажено, чатів з локальними ролями (chat_admins): %s", DB_FILE, _n_ca)
except Exception:
    pass

