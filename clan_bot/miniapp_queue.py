"""
Черга змін із Mini App у бота.

Навіщо. Бот і застосунок — окремі процеси, і кожен тримає власну копію БД у
пам'яті. Поки писали обидва, той, хто зберігав останнім, затирав чужі зміни
цілим файлом: саме через це видалені в застосунку клани поверталися після
найближчого запису бота. Гірше того, застосунок міг працювати годинами й
записати свій давній знімок поверх усього, що бот устиг накопичити.

Рішення. Писати має хтось один — бот. Застосунок лише лишає тут заявку, бот її
застосовує до своєї копії й зберігає. Гонок немає за побудовою.

Черга — це тека з окремим файлом на кожну заявку. Файлова система дає нам
атомарність задарма: запис у тимчасовий файл плюс перейменування. Ніяких
блокувань, і навіть падіння посеред запису не псує чергу.
"""

import json
import os
import time
import uuid

from .config_runtime import CW_CHECK_HOUR_SLOTS, DB_FILE, DEFENSE_HOUR_SLOTS
from .logging_config import logger

QUEUE_DIR = os.path.join(os.path.dirname(os.path.abspath(DB_FILE)) or ".", "miniapp_queue")

# Заявка, яку ніхто не забрав, — це або впалий бот, або баг. Тримати її вічно
# гірше, ніж викинути: застосована через добу зміна здивує більше, ніж утрачена.
MAX_AGE_SEC = 24 * 3600

# Що саме дозволено міняти із застосунку. Білий список живе тут, у боті: саме
# він застосовує зміни, тож останнє слово має бути за ним, а не за тим, хто
# заявку надіслав.
# Перемикачі беремо зі спільного словника — другий список тут рано чи пізно
# розійшовся б із тим, що насправді читає планувальник.
from .clan_api import SETTINGS_BOOL_DEFAULTS  # noqa: E402

SETTINGS_BOOL_FIELDS = tuple(SETTINGS_BOOL_DEFAULTS)
SETTINGS_HOURS_FIELDS = ("cw_check_hours", "defense_hours")
# Поля, що не є перемикачами й не є списками годин, але міняються із застосунку.
SETTINGS_TEXT_FIELDS = ("timezone", "cw_day_end")

# Ролі чатів. Міняти їх із застосунку можна, але не на будь-що: чат, у який
# бот носитиме дані клану, мусить бути своїм. Інакше досить підставити чужий
# номер — і склад, боржники та звіти поїдуть незнайомцям.
SETTINGS_CHAT_FIELDS = ("main_chat_id", "log_chat_id", "reception_chat_id")

# Часові пояси на вибір. Список короткий і осмислений: показувати всі чотириста
# зон бази — це не вибір, а пошук. Тут ті, де реально грають наші клани, плюс
# основні світові. Живе в боті, бо саме він перевіряє, що приходить із застосунку.
TIMEZONE_CHOICES = (
    "Europe/Kyiv",
    "Europe/Warsaw",
    "Europe/Berlin",
    "Europe/London",
    "Europe/Lisbon",
    "Europe/Madrid",
    "Europe/Bucharest",
    "Europe/Riga",
    "Asia/Tbilisi",
    "Asia/Dubai",
    "Asia/Almaty",
    "America/New_York",
    "America/Chicago",
    "America/Los_Angeles",
    "America/Sao_Paulo",
    "UTC",
)


def is_known_timezone(name):
    """
    Чи існує така зона насправді.

    Питаємо саме zoneinfo, а не _get_timezone: той навмисно ніколи не падає й на
    будь-яку нісенітницю тихо віддає фіксований зсув. Для розкладу це рятівно, а
    для перевірки вводу — навпаки, пропускало б будь-що.
    """
    text = str(name or "").strip()
    if not text:
        return False
    if text in TIMEZONE_CHOICES:
        return True
    try:
        from zoneinfo import ZoneInfo

        ZoneInfo(text)
        return True
    except Exception:
        pass
    try:
        import pytz

        pytz.timezone(text)
        return True
    except Exception:
        return False
# Скільки годин можна вибрати в кожному полі.
HOURS_LIMIT = {
    "cw_check_hours": CW_CHECK_HOUR_SLOTS,
    "defense_hours": DEFENSE_HOUR_SLOTS,
}


def _ensure_dir():
    os.makedirs(QUEUE_DIR, exist_ok=True)


def enqueue(action, payload):
    """
    Лишити заявку для бота. Повертає її ідентифікатор.

    Викликає застосунок. Сам він БД не змінює — інакше ми повернемось до двох
    писарів і затирання.
    """
    _ensure_dir()
    item = {
        "id": uuid.uuid4().hex,
        "ts": time.time(),
        "action": action,
        "payload": payload,
    }
    # Ім'я з часом на початку, щоб заявки застосовувались у тому ж порядку,
    # в якому людина їх натискала.
    name = f"{item['ts']:.6f}-{item['id']}.json"
    tmp = os.path.join(QUEUE_DIR, name + ".tmp")
    final = os.path.join(QUEUE_DIR, name)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(item, f, ensure_ascii=False)
    os.replace(tmp, final)
    return item["id"]


def _pending_files():
    try:
        names = os.listdir(QUEUE_DIR)
    except OSError:
        return []
    return sorted(n for n in names if n.endswith(".json"))


def _chat_allowed_for_clan(chat_id, tag):
    """
    Чи можна віддати цьому клану цей чат під роль.

    Дозволено дві речі й нічого більше:
    1) чат уже прив'язаний до САМОГО клану — це його власний чат;
    2) чат належить іншому клану ТОГО САМОГО альянсу — так працює спільна
       приймальня на весь альянс.

    Усе інше — ні. Бот у ролевий чат носить склад, боржників і звіти, тож
    помилка тут не косметична.
    """
    from .alliance import alliance_for_clan
    from .clan_api import normalize_tag
    from .templates_db import db

    owner = normalize_tag((db.get("bot_instances") or {}).get(str(chat_id)) or "")
    if not owner:
        return False, "цей чат не прив'язаний до жодного клану"
    if owner == tag:
        return True, ""
    mine, _ = alliance_for_clan(tag)
    theirs, _ = alliance_for_clan(owner)
    if mine and mine == theirs:
        return True, ""
    return False, f"чат належить клану {owner} з іншого альянсу"


def _apply_settings_set(payload):
    from .clan_api import normalize_tag
    from .templates_db import db

    tag = normalize_tag(payload.get("clan_tag") or "")
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return False, f"клану {tag} немає"

    field = payload.get("field")
    value = payload.get("value")
    if field in SETTINGS_CHAT_FIELDS:
        try:
            cid = int(value)
        except (TypeError, ValueError):
            return False, f"{field}: {value!r} — не номер чату"
        ok, why = _chat_allowed_for_clan(cid, tag)
        if not ok:
            return False, f"{field}: {why}"
        conf[field] = cid
    elif field in SETTINGS_BOOL_FIELDS:
        conf[field] = bool(value)
    elif field == "language":
        if value not in ("uk", "en"):
            return False, f"невідома мова {value!r}"
        conf["language"] = value
    elif field == "timezone":
        # Криве значення зламало б розклад усього клану — від меж бойових днів
        # до вікна знімка колод.
        name = str(value or "").strip()
        if not is_known_timezone(name):
            return False, f"невідомий часовий пояс {value!r}"
        conf["timezone"] = name
    elif field == "cw_day_end":
        hhmm = parse_hhmm(value)
        if hhmm is None:
            return False, f"невірний час {value!r}"
        conf["cw_day_end"] = hhmm
        conf["cw_day_end_auto"] = False      # час поставили руками — бот більше не міняє його сам (cw_day_clock)
    elif field == "reception_req":
        from . import reception

        try:
            conf["reception_req"] = reception.clean_req(value)
        except ValueError as e:
            return False, f"вимоги приймальні: {e}"
    elif field == "analytics_colors":
        from .analytics import clean_analytics_colors

        try:
            colors = clean_analytics_colors(value)
        except ValueError as e:
            return False, f"межі аналітики: {e}"
        if colors:
            conf["analytics_colors"] = colors
        else:
            conf.pop("analytics_colors", None)
    elif field == "reception_text":
        from . import reception

        chat = reception.reception_chat(conf)
        if not chat:
            return False, "у клану немає приймальні"
        try:
            text = reception.clean_text(value)
        except ValueError as e:
            return False, str(e)
        texts = db.setdefault(reception.CUSTOM_KEY, {})
        if text:
            texts[str(chat)] = text
        else:
            texts.pop(str(chat), None)
    elif field in SETTINGS_HOURS_FIELDS:
        if not isinstance(value, list):
            return False, "години мають бути списком"
        limit = HOURS_LIMIT[field]
        if len(value) > limit:
            return False, f"{field}: {len(value)} годин, а можна щонайбільше {limit}"
        conf[field] = [str(v) for v in value]
    else:
        return False, f"поле {field!r} міняти звідси не можна"
    return True, f"{tag}: {field}"


def parse_hhmm(value):
    """Час у вигляді ГГ:ХХ або None, якщо це не час."""
    text = str(value or "").strip()
    if ":" not in text:
        return None
    hh, _, mm = text.partition(":")
    try:
        h, m = int(hh), int(mm)
    except ValueError:
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return f"{h:02d}:{m:02d}"


def _apply_module_toggle(payload):
    from .clan_api import normalize_tag
    from .templates_db import db

    tag = normalize_tag(payload.get("clan_tag") or "")
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return False, f"клану {tag} немає"
    from .modules_registry import OPTIONAL_MODULE_IDS

    module_id = payload.get("module_id")
    # Базову збірку вимкнути не можна — тому перевіряємо саме список додаткових.
    if module_id not in OPTIONAL_MODULE_IDS:
        return False, f"модуль {module_id!r} не перемикається"
    modules_enabled = conf.get("modules_enabled") or {}
    modules_enabled[module_id] = bool(payload.get("enabled"))
    conf["modules_enabled"] = modules_enabled

    # Меню «/» у чатах цього клану має змінитись одразу — інакше команда
    # вимкненого модуля висить у списку й на дотик відповідає відмовою.
    from .handlers_commands import sync_chat_command_menu
    from .templates_db import db as _db

    for cid, ctag in (_db.get("bot_instances") or {}).items():
        if normalize_tag(ctag) != tag:
            continue
        try:
            sync_chat_command_menu(int(cid))
        except (TypeError, ValueError):
            continue
    return True, f"{tag}: модуль {module_id}"


def _apply_clan_delete(payload):
    from .clan_api import normalize_tag
    from .handlers_commands import delete_clan_completely

    tag = normalize_tag(payload.get("clan_tag") or "")
    stats = delete_clan_completely(tag)
    if stats is None:
        return False, f"клану {tag} уже немає"
    return True, f"{tag}: у кошику"


def _apply_clan_restore(payload):
    """«↩️ Повернути» з кошика (Панель власника)."""
    from . import clan_trash
    from .clan_api import normalize_tag
    from .templates_db import db, save_db

    tag = normalize_tag(payload.get("clan_tag") or "")
    ok, note = clan_trash.restore(db, tag)
    if ok:
        save_db(db)
    return ok, f"{tag}: повернуто з кошика ({note})" if ok else note


def _apply_excuse_delete(payload):
    from .clan_api import normalize_tag
    from .cw_excuse import delete_cw_excuse

    player_tag = normalize_tag(payload.get("player_tag") or "")
    if not player_tag:
        return False, "не вказано гравця"
    rec = delete_cw_excuse(player_tag)
    if rec is None:
        return False, f"у {player_tag} причини немає"
    return True, f"{player_tag}: причину знято"


# Причина зі стороннього боку — тому межі перевіряємо ТУТ, а не лише в
# застосунку: останнє слово завжди за тим, хто застосовує.
EXCUSE_TEXT_MAX = 200


def _apply_excuse_set(payload):
    from types import SimpleNamespace

    from .clan_api import normalize_tag
    from .cw_excuse import CW_EXCUSE_DAYS_MAX, CW_EXCUSE_DAYS_MIN, save_cw_excuse

    player_tag = normalize_tag(payload.get("player_tag") or "")
    if not player_tag:
        return False, "не вказано гравця"
    text = (payload.get("text") or "").strip()
    if not text:
        return False, "порожня причина"
    text = text[:EXCUSE_TEXT_MAX]
    try:
        days = int(payload.get("days"))
    except (TypeError, ValueError):
        return False, "не вказано, на скільки днів"
    if not CW_EXCUSE_DAYS_MIN <= days <= CW_EXCUSE_DAYS_MAX:
        return False, f"{days} днів — поза межами {CW_EXCUSE_DAYS_MIN}–{CW_EXCUSE_DAYS_MAX}"

    # save_cw_excuse чекає користувача telebot, а бере з нього лише id — тут
    # цього досить, і тягнути справжній об'єкт нема звідки.
    uid = payload.get("user_id")
    user = SimpleNamespace(id=int(uid)) if uid else None
    ok = save_cw_excuse(player_tag, text, user,
                        clan_tag=payload.get("clan_tag"), ttl_days=days)
    if not ok:
        return False, f"{player_tag}: причину не збережено"
    return True, f"{player_tag}: причину поставлено на {days} д."


def _apply_chat_unbind(payload):
    """
    Прибрати прив'язку чату до клану.

    Прив'язка — це доступ: хто має роль у чаті, той бачить дані клану в
    застосунку. Тому зайві прив'язки прибирати треба, але не всі: чат, який
    служить клану роллю (основний / соруків / приймальня), відв'язати не можна
    — це зламало б сам клан, а не почистило б його.
    """
    from .clan_api import normalize_tag
    from .templates_db import db, save_db

    try:
        cid = int(payload.get("chat_id"))
    except (TypeError, ValueError):
        return False, "не вказано чат"

    instances = db.get("bot_instances") or {}
    tag = normalize_tag(instances.get(str(cid)) or "")
    if not tag:
        return False, f"чат {cid} і так ні до чого не прив'язаний"

    # Перевіряємо роль по ВСІХ кланах, а не лише по тому, до якого чат
    # прив'язаний. Спільна приймальня альянсу належить одному клану, а служить
    # усім: відв'язавши її «як зайву», ми тихо забрали б приймальню в п'ятьох.
    labels = {"main_chat_id": "основний", "log_chat_id": "соруків",
              "reception_chat_id": "приймальня"}
    for other_tag, other in (db.get("clans") or {}).items():
        for key, label in labels.items():
            role_chat = other.get(key)
            if role_chat is None:
                continue
            try:
                same = int(role_chat) == cid
            except (TypeError, ValueError):
                continue
            if same:
                return False, (f"чат {cid} — це {label} чат клану "
                               f"{normalize_tag(other_tag)}, відв'язати не можна")

    instances.pop(str(cid), None)
    db["bot_instances"] = instances
    save_db(db)
    return True, f"чат {cid} відв'язано від клану {tag}"


# Стеля на розмір альянсу. Не примха: у річковій гонці п'ять кланів, реальні
# альянси рідко більші за вісім, а десять рядків — межа, за якою екран телефона
# перестає бути оглядним.
# Стеля складу живе в alliance.py — там же, де функція, що її стереже. Тут
# лишається ім'я, бо на нього дивиться застосунок.
from .alliance import MAX_ALLIANCE_CLANS  # noqa: F401  (re-export)

ALLIANCE_NAME_MAX = 60


def _alliance_record(payload):
    """(id, запис) або (None, None) — спільний початок усіх дій над альянсом."""
    from .templates_db import db

    aid = str(payload.get("alliance_id") or "")
    rec = (db.get("alliances") or {}).get(aid)
    return (aid, rec) if rec else (None, None)


def _apply_alliance_move(payload):
    """Перенести клан на іншу сходинку — разом із перенумерацією."""
    from .alliance import move_clan_in_ladder
    from .templates_db import db, save_db

    aid, rec = _alliance_record(payload)
    if not rec:
        return False, "альянсу не знайдено"
    tiers = rec.get("clans") or []
    out, err = move_clan_in_ladder(
        tiers, payload.get("clan_tag"), payload.get("mode"), payload.get("anchor_tag")
    )
    if err:
        return False, err
    rec["clans"] = out
    db["alliances"][aid] = rec
    save_db(db)
    return True, f"{payload.get('clan_tag')}: сходинку змінено ({payload.get('mode')})"


def _apply_alliance_rename(payload):
    from .templates_db import db, save_db

    aid, rec = _alliance_record(payload)
    if not rec:
        return False, "альянсу не знайдено"
    name = str(payload.get("name") or "").strip()
    if not name:
        return False, "порожня назва"
    if len(name) > ALLIANCE_NAME_MAX:
        return False, f"назва довша за {ALLIANCE_NAME_MAX} символів"
    rec["name"] = name
    db["alliances"][aid] = rec
    save_db(db)
    return True, f"альянс {aid}: назву змінено на {name!r}"


def _apply_alliance_remove_clan(payload):
    """
    Прибрати клан з альянсу.

    Якщо після цього лишається менше двох кланів — альянс РОЗПУСКАЄТЬСЯ. Альянс
    з одного клану безглуздий: ротувати нема куди, спільного звіту немає, а
    порожня сутність далі показувалась би на екрані й вимагала пояснень.
    """
    from .clan_api import normalize_tag
    from .templates_db import db, save_db

    aid, rec = _alliance_record(payload)
    if not rec:
        return False, "альянсу не знайдено"
    tag = normalize_tag(payload.get("clan_tag") or "")
    tiers = rec.get("clans") or []
    left = [t for t in tiers if normalize_tag(t.get("tag")) != tag]
    if len(left) == len(tiers):
        return False, f"{tag} і так не в цьому альянсі"

    clans = db.get("clans") or {}
    if tag in clans:
        clans[tag].pop("alliance_id", None)

    if len(left) < 2:
        for t in left:
            other = normalize_tag(t.get("tag"))
            if other in clans:
                clans[other].pop("alliance_id", None)
        (db.get("alliances") or {}).pop(aid, None)
        db["clans"] = clans
        save_db(db)
        return True, f"{tag} прибрано; альянс {aid} розпущено — лишався один клан"

    from .alliance import ladder_from_steps, steps_from_ladder

    rec["clans"] = ladder_from_steps(steps_from_ladder(left))
    db["alliances"][aid] = rec
    db["clans"] = clans
    save_db(db)
    return True, f"{tag} прибрано з альянсу {aid}"


def _apply_alliance_add_clan(payload):
    """Власник додає СВІЙ клан із застосунку. Правила — спільні з запрошеннями."""
    from .alliance import attach_clan

    aid, rec = _alliance_record(payload)
    if not rec:
        return False, "альянсу не знайдено"
    return attach_clan(aid, payload.get("clan_tag"))


def _apply_ui_lang_set(payload):
    """
    Особиста мова людини. Те саме поле, що й для особистих повідомлень бота.

    Свідомо ОДНЕ поле, а не окреме «для застосунку»: інакше людина обирала б
    англійську в застосунку, а бот далі писав би їй у приват українською — і
    виглядало б це не як два налаштування, а як зламане одне.

    Мову клану це не чіпає: та вирішує, якою бот пише в ЧАТ, і належить клану,
    а не людині.
    """
    from .clan_api import set_private_chat_ui_lang

    lang = payload.get("lang")
    if lang not in ("uk", "en"):
        return False, f"невідома мова {lang!r}"
    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "не вказано користувача"
    set_private_chat_ui_lang(uid, lang)
    return True, f"мова {uid}: {lang}"


def _apply_digest_set(payload):
    """
    Особистий тижневий підсумок у приват — вмикає/вимикає сама людина
    (`weekly_digest.py`). Лише для того, у кого є прив'язаний акаунт: без нього
    підсумку нема з чого рахувати.
    """
    from . import weekly_digest
    from .templates_db import db

    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "не вказано користувача"
    on = bool(payload.get("on"))
    if on and not weekly_digest.linked_accounts(db, uid):
        return False, f"{uid}: немає прив'язаного акаунта"
    weekly_digest.set_enabled(db, uid, on)
    return True, f"тижневий підсумок {uid}: {'увімкнено' if on else 'вимкнено'}"


def _apply_digest_fmt_set(payload):
    """Формат «Тижня гравця»: rich (таблиці) чи img (картинка) — особисте, як і сам перемикач (24.11.2026)."""
    from . import weekly_digest
    from .templates_db import db

    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "не вказано користувача"
    fmt = str(payload.get("fmt") or "")
    if fmt not in weekly_digest.FMTS:
        return False, f"{uid}: невідомий формат {fmt!r}"
    weekly_digest.set_fmt(db, uid, fmt)
    return True, f"формат підсумку {uid}: {fmt}"


def _apply_reply_templates_set(payload):
    """📋 Шаблони відповідей сорука — особисті. items=None — повернути типові. Перевіряємо заново тут."""
    from . import reply_templates
    from .templates_db import db

    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "не вказано користувача"
    store = db.setdefault(reply_templates.STORE, {})
    if payload.get("items") is None:
        store.pop(str(uid), None)
        reply_templates.forget_shown(db, uid)
        return True, f"шаблони {uid}: типові"
    try:
        items = reply_templates.clean_items(payload.get("items"))
    except ValueError as e:
        return False, f"шаблони {uid}: {e}"
    store[str(uid)] = items
    reply_templates.forget_shown(db, uid)      # наступне повідомлення в приймальні — з оновленими кнопками
    return True, f"шаблони {uid}: {len(items)}"


def _apply_main_account(payload):
    """⭐ Основний акаунт (clan_bot/main_account.py). Власність перевіряємо заново."""
    from . import main_account
    from .templates_db import db, save_db

    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "не вказано користувача"
    ok, res = main_account.set_main(db, uid, payload.get("tag") or "")
    if not ok:
        return False, f"{uid}: {res}"
    save_db(db)
    return True, f"{uid} → {res}"


def _apply_self_unlink(payload):
    """Гравець відв'язав СВІЙ акаунт у застосунку. Власність перевіряємо заново — заявка могла полежати."""
    from . import link_reply
    from .templates_db import db

    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "не вказано користувача"
    tag = link_reply._norm(payload.get("tag"))
    p = (db.get("players") or {}).get(tag) or {}
    clan = link_reply._norm(p.get("clan_tag"))
    username = str(p.get("tg") or "").lstrip("@") or None
    ok, res = link_reply.self_unlink(db, uid, tag)
    if not ok:
        return False, f"{uid} #{tag}: {res}"
    try:
        from . import link_reply_bot

        link_reply_bot.self_unlink_notice((db.get("clans") or {}).get(clan), uid, tag, username)
    except Exception as e:  # noqa: BLE001 — журнал не вартий відкату
        logger.info("self_unlink: журнал: %s", e)
    return True, f"{uid} відв'язав #{tag}"


def _apply_self_link(payload):
    """
    «Це я» із застосунку: гравець прив'язує себе сам.

    Застосунок нічого не вирішує — він лише передбачив відповідь. Клан виводимо зі складу, а всі
    перевірки (учасник групи, тег вільний, тег саме цього клану) робить `self_link` заново: заявка
    могла полежати, а за цей час людину могли й з клану прибрати.
    """
    from . import link_reply, link_reply_bot
    from .config_runtime import bot
    from .templates_db import db

    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "не вказано користувача"
    tag = link_reply._norm(payload.get("tag"))
    player = (db.get("players") or {}).get(tag) or {}
    clan_tag = link_reply._norm(player.get("clan_tag"))
    if not player.get("in_clan") or not clan_tag:
        return False, f"#{tag}: немає в складі клану"
    # @нік питаємо в Telegram, а не беремо зі складу: у складі він може бути застарілим, а саме за
    # ним бот тегає людину в чаті. Не відповіли — прив'язка все одно робиться, вона тримається на id.
    username, first_name = None, player.get("name")
    try:
        chat = bot.get_chat(uid)
        username = getattr(chat, "username", None) or None
        first_name = getattr(chat, "first_name", None) or first_name
    except Exception as e:  # noqa: BLE001
        logger.info("self_link: @нік %s не дізнались: %s", uid, e)
    user = type("U", (), {"id": uid, "username": username, "first_name": first_name,
                          "language_code": None})()
    kind, text = link_reply_bot.self_link(user, clan_tag, tag)
    try:
        bot.send_message(uid, text, parse_mode="HTML")
    except Exception as e:  # noqa: BLE001 — людина могла не писати боту; заявку це не скасовує
        logger.info("self_link: %s не сказали (%s)", uid, e)
    else:
        if kind == "ok":
            from .clan_api import get_private_chat_ui_lang

            link_reply_bot.send_after_link_offers(uid, get_private_chat_ui_lang(uid, None))
    return kind in ("ok", "confirm", "same"), f"{uid} #{tag}: {kind}"


def _apply_chat_role_clear(payload):
    """Налаштування → «Чати клану» → «Прибрати» чат соруків чи приймальню (23.11.2026). Права — заново."""
    from . import connect_clan as cc
    from .clan_api import has_clan_chat_role
    from .templates_db import db, save_db

    try:
        actor, chat_id = int(payload.get("user_id")), int(payload.get("chat_id"))
    except (TypeError, ValueError):
        return False, "бита заявка"
    tag = cc.clan_of_chat(db, chat_id)
    if not tag or not has_clan_chat_role(actor, chat_id):
        return False, "немає прав на цей клан"
    ok, res = cc.clear_chat(db, tag, str(payload.get("role") or ""))
    if not ok:
        return False, f"не прибрано: {res}"
    save_db(db)
    return True, f"клан {tag}: {payload.get('role')} {res} прибрано ({actor})"


def _apply_owner_clan_pause(payload):
    """⏸ / ▶️ із картки клану в Панелі власника — права власника перевіряємо заново, соруків повідомляємо."""
    from . import clan_pause
    from .config_runtime import bot, is_bot_owner
    from .i18n import tr
    from .support import CONTACT
    from .templates_db import db, save_db

    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "бита заявка"
    if not is_bot_owner(uid):
        return False, "лише власник бота"
    tag = str(payload.get("tag") or "").lstrip("#").upper()
    on = bool(payload.get("on"))
    ok = clan_pause.pause(tag, uid, payload.get("reason") or "other") if on else clan_pause.resume(tag)
    if not ok:
        return False, f"{tag}: клану немає або він уже в цьому стані"
    save_db(db)
    conf = (db.get("clans") or {}).get(tag) or {}
    lang = conf.get("language") or "uk"
    note = (clan_pause.chat_notice(conf, lang, CONTACT) if on else
            tr(lang, "▶️ Бот у клані знову працює — усе, як було до паузи.",
               "▶️ The bot works in this clan again — everything as before the pause."))
    where = conf.get("log_chat_id") or conf.get("main_chat_id")
    if where:
        try:
            bot.send_message(int(where), note)
        except Exception as e:  # noqa: BLE001
            logger.info("owner_clan_pause: соруків %s не сповістили: %s", tag, e)
    return True, f"{tag}: {'пауза' if on else 'відновлено'} ({uid})"


def _apply_channel_unsched(payload):
    """✖️ Запланований пост каналу — з розкладу (Панель власника)."""
    from .templates_db import db, save_db

    did = str(payload.get("id") or "")
    d = ((db.get("news_channel") or {}).get("scheduled") or {}).pop(did, None)
    if not d:
        return False, f"пост {did} уже вийшов або скасований"
    save_db(db)
    return True, f"пост {did} знято з розкладу"


def _apply_channel_preview(payload):
    """👁 Запланований пост каналу — власнику в приват (Панель власника)."""
    from . import news_channel
    from .config_runtime import OWNER_ID, bot
    from .templates_db import db

    did = str(payload.get("id") or "")
    if int(payload.get("user_id") or 0) != int(OWNER_ID):
        return False, "лише власник"
    if not news_channel.send_preview(bot, db, int(OWNER_ID), did):
        return False, f"пост {did} уже вийшов або скасований"
    return True, f"пост {did} показано власнику"


def _apply_staff_role_set(payload):
    """
    «👥 Соруки клану»: змінити роль / зняти в усьому клані. Права перевіряємо ЗАНОВО
    (`roles.change_staff`): поки заявка йшла, роль того, хто натиснув, могли змінити.
    """
    from . import roles
    from .config_runtime import OWNER_ID
    from .templates_db import db

    try:
        actor, chat_id, target = int(payload.get("user_id")), int(payload.get("chat_id")), int(payload.get("target"))
    except (TypeError, ValueError):
        return False, "бита заявка"
    ok, res = roles.change_staff(db, actor, chat_id, target, payload.get("action"), payload.get("role"), OWNER_ID)
    if not ok:
        return False, res
    try:
        from .handlers_commands import sync_member_command_menu

        still = roles.has_role(db, target, chat_id)
        for cid in roles.clan_chats(db, chat_id):
            sync_member_command_menu(int(cid), target, still)
    except Exception as e:  # noqa: BLE001 — меню оновиться при наступному старті
        logger.info("staff_role_set: меню %s: %s", target, e)
    return True, f"соруки: {payload.get('action')} {target} ({payload.get('role') or ''}) у чатах {', '.join(res)}"


def _apply_chat_migrate(payload):
    """
    Разове перенесення чату на новий номер (група стала супергрупою). Лише від власника.

    Кладеться руками на сервері, коли перенесення треба зробити до першої невдалої
    відправки (так виправлено PROSTIR | UA 16.09.2026). Автоматично це робить
    `chat_migration.install`.
    """
    from . import chat_migration
    from .config_runtime import OWNER_ID, bot

    try:
        uid, old, new = int(payload.get("user_id")), int(payload.get("old")), int(payload.get("new"))
    except (TypeError, ValueError):
        return False, "бита заявка"
    from .config_runtime import is_bot_owner

    if not is_bot_owner(uid):
        return False, f"{uid} не власник бота"
    changes = chat_migration.apply_and_report(bot, old, new, "заявка власника")
    return bool(changes), (f"чат {old} → {new}: {', '.join(changes)}" if changes else f"чату {old} у базі немає")


def _apply_guest_tag_set(payload):
    """Гостьові акаунти людини (див. `guest.py`): публічний тег без прив'язки."""
    from . import guest
    from .templates_db import db

    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "не вказано користувача"
    ok, res = guest.apply(db, uid, payload.get("action"), payload.get("tag") or "", payload.get("old") or "")
    return ok, (f"гостьові теги {uid}: {res}" if ok else res)


def _apply_deck_fav(payload):
    """
    Сердечко на колоді й «Зберегти набір». Пише у файл людини, не в базу.

    Людина міняє лише СВОЇ обрані — тож, як і з мовою, ролі ні до чого.
    Заявку розбираємо вдруге: застосунок уже перевіряв, але останнє слово за
    тим, хто пише.
    """
    import copy

    from . import archive_store
    from .deck_favorites import apply, check_request

    try:
        uid = int(payload.get("user_id"))
    except (TypeError, ValueError):
        return False, "не вказано користувача"
    req = check_request(payload)
    if req is None:
        return False, "бита заявка"
    # Копія: кеш читання віддає той самий словник, і невдалий запис не має
    # лишити в пам'яті зміну, якої немає на диску.
    state = copy.deepcopy(archive_store.deck_favorites(uid))
    changed, detail = apply(state, req)
    if changed and not archive_store.save_deck_favorites(uid, state):
        return False, "не записалось"
    return True, f"обрані {uid}: {req['op']} {req['kind']} — {detail}"


def _apply_alliance_invite_create(payload):
    """
    Записати запрошення, код якого вигадав застосунок.

    Код приходить готовим навмисно: інакше посилання з'явилось би на екрані не
    одразу, а коли бот розбере чергу, і людина дивилась би на «Створюю…».
    Довіри до присланого коду при цьому нуль — усе перевіряє alliance_invites.
    """
    from .alliance_invites import create

    return create(
        payload.get("alliance_id"), payload.get("code"), payload.get("created_by")
    )


def _apply_alliance_invite_revoke(payload):
    from .alliance_invites import revoke

    return revoke(payload.get("code"), payload.get("by"))


def _apply_cw_remind(payload):
    """
    Розсилка нагадувань у приват на прохання з застосунку.

    Права перевіряємо ЗАНОВО, і це не формальність: заявка полежала в черзі, а
    ще раніше застосунок міг годину провисіти відкритим у кишені. Роль за цей
    час могли забрати — а тут дія незворотна, це повідомлення живим людям.

    Саму розсилку не дублюємо: кличемо ту саму `_run_dm_broadcast`, що й кнопка
    в чаті. Вона ж і відповість тому, хто натиснув, — звітом у приват, разом із
    поясненням, кого бот не дістав. Імпорт локальний навмисно: `handlers_commands`
    тягне за собою весь бот, а `miniapp_queue` імпортує застосунок
    (стереже `tests/check_imports.py`).
    """
    from .clan_api import has_clan_chat_role, normalize_tag
    from .templates_db import db

    tag = normalize_tag(payload.get("clan_tag") or "")
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return False, f"клану {tag} немає"
    try:
        user_id = int(payload.get("user_id"))
        chat_id = int(payload.get("chat_id"))
    except (TypeError, ValueError):
        return False, "не вказано, хто просив"
    # Галочки: лише ці гравці. Порожній вибір — не «усім», а промах: розіслати
    # всім через зіпсовану заявку було б саме тією помилкою, яку не відкотиш.
    only = payload.get("tags")
    if only is not None:
        if not isinstance(only, list) or not only or len(only) > 60:
            return False, "порожній або завеликий вибір гравців"
        only = [normalize_tag(t) for t in only if isinstance(t, str) and normalize_tag(t)]
        if not only:
            return False, "у виборі немає жодного тегу"
    # Той самий запобіжник, що й у застосунку: саме роль у чаті ЦЬОГО клану, а
    # не глобальний список адмінів — інакше одна роль розсилала б від імені
    # будь-якого клану бота.
    bound = (db.get("bot_instances") or {}).get(str(chat_id))
    if normalize_tag(bound or "") != tag:
        return False, f"чат {chat_id} не належить клану {tag}"
    if not has_clan_chat_role(user_id, chat_id):
        return False, f"{user_id} більше не має прав у чаті {chat_id}"

    from .handlers_commands import _run_dm_broadcast

    lang = conf.get("language") or "uk"
    # Звіт летить у ПРИВАТ тому, хто натиснув: у застосунку показати його нема
    # де — заявка застосовується вже після того, як людина закрила екран.
    _run_dm_broadcast(user_id, conf, lang, "cw", only=only)
    who = f"обраним ({len(only)})" if only is not None else "усім боржникам"
    return True, f"{tag}: розсилку нагадувань {who} запущено на прохання {user_id}"


def _apply_analytics_image(payload):
    """
    Картинка рейтингу чи сезону в приват сорукові, що натиснув у застосунку.

    Права перевіряємо заново, як і для розсилок: заявка могла полежати, а роль
    за цей час — зникнути.
    """
    from .clan_api import has_clan_chat_role, normalize_tag
    from .templates_db import db

    tag = normalize_tag(payload.get("clan_tag") or "")
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return False, f"клану {tag} немає"
    kind = payload.get("kind")
    if kind not in ("rating", "season"):
        return False, f"невідомий вид картинки {kind!r}"
    try:
        user_id = int(payload.get("user_id"))
        chat_id = int(payload.get("chat_id"))
    except (TypeError, ValueError):
        return False, "не вказано, хто просив"
    bound = (db.get("bot_instances") or {}).get(str(chat_id))
    if normalize_tag(bound or "") != tag:
        return False, f"чат {chat_id} не належить клану {tag}"
    if not has_clan_chat_role(user_id, chat_id):
        return False, f"{user_id} більше не має прав у чаті {chat_id}"

    from .handlers_commands import send_analytics_images_dm

    send_analytics_images_dm(user_id, conf, conf.get("language") or "uk", kind)
    return True, f"{tag}: картинка «{kind}» у приват {user_id}"


def _defense_ctx(payload):
    """
    Спільна перевірка для обох заявок захисту: клан, чат, права.

    Права перевіряємо ЗАНОВО, як і в нагадуваннях: заявка полежала в черзі, а
    застосунок міг годину провисіти відкритим у кишені. Дія незворотна — це
    повідомлення в чат клану.

    Повертає (clan_tag, chat_id, conf) або (None, None, причина).
    """
    from .clan_api import has_clan_chat_role, normalize_tag
    from .templates_db import db

    tag = normalize_tag(payload.get("clan_tag") or "")
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return None, None, f"клану {tag} немає"
    try:
        user_id = int(payload.get("user_id"))
        chat_id = int(payload.get("chat_id"))
    except (TypeError, ValueError):
        return None, None, "не вказано, хто просив"
    bound = (db.get("bot_instances") or {}).get(str(chat_id))
    if normalize_tag(bound or "") != tag:
        return None, None, f"чат {chat_id} не належить клану {tag}"
    if not has_clan_chat_role(user_id, chat_id):
        return None, None, f"{user_id} більше не має прав у чаті {chat_id}"
    return tag, chat_id, conf


def _apply_defense_send(payload):
    """Надіслати список захисту в чат клану — те саме, що команда /defense."""
    tag, chat_id, why = _defense_ctx(payload)
    if not tag:
        return False, why

    from .handlers_commands import post_defense_full

    post_defense_full(chat_id, tag)
    return True, f"{tag}: список захисту надіслано в чат {chat_id}"


def _apply_defense_tag(payload):
    """
    Тегнути обраних зі списку захисту.

    Номери місць беремо з заявки, але САМ список — залочений на тиждень, той
    самий, що в чаті. Тобто застосунок вирішує «кого», а не «хто це».
    """
    tag, chat_id, why = _defense_ctx(payload)
    if not tag:
        return False, why
    idx = payload.get("idx") or []
    if not isinstance(idx, list) or not idx:
        return False, "не вказано, кого тегати"

    from .handlers_commands import send_defense_tag_messages

    send_defense_tag_messages(chat_id, tag, only_idx=idx)
    return True, f"{tag}: тег захисту на {len(idx)} місць у чат {chat_id}"


def _apply_banner_set(payload):
    """
    Банер угорі застосунку (див. `app_banner.py`). `clear` — прибрати.

    Заявку кладе лише обробник власника в застосунку; перевірку тексту й терміну
    повторюємо тут — останнє слово за тим, хто застосовує.
    """
    from . import app_banner
    from .templates_db import db

    if payload.get("clear"):
        had = db.pop("app_banner", None)
        return True, "банер прибрано" if had else "банера й не було"
    rec, err = app_banner.validate(payload)
    if err:
        return False, err
    db["app_banner"] = rec
    return True, f"банер до {rec['until_ts']}: {rec['text_uk'][:60]}"


def _apply_announce_send(payload):
    """
    Оголошення власника (див. `announce.py`). Розсилка — окремим потоком, щоб
    черга заявок не стояла, звіт приходить власнику в приват.

    Заявку кладе лише обробник власника в застосунку. Той самий id удруге не
    розсилаємо: подвійне натискання не має стати подвійним оголошенням у 12 чатах.
    """
    from . import announce
    from .config_runtime import OWNER_ID, bot
    from .templates_db import db, save_db

    req, err = announce.validate(payload)
    if err:
        return False, err
    if announce.already_sent(db, req["id"]):
        return False, f"оголошення {req['id']} уже розсилалось"
    announce.remember(db, req)
    announce.send_in_background(bot, db, req, OWNER_ID, save_db)
    return True, f"оголошення {req['id']} → {','.join(req['targets'])}"


_HANDLERS = {
    "settings_set": _apply_settings_set,
    "cw_remind": _apply_cw_remind,
    "defense_send": _apply_defense_send,
    "defense_tag": _apply_defense_tag,
    "module_toggle": _apply_module_toggle,
    "clan_delete": _apply_clan_delete,
    "clan_restore": _apply_clan_restore,
    "excuse_delete": _apply_excuse_delete,
    "excuse_set": _apply_excuse_set,
    "chat_unbind": _apply_chat_unbind,
    "alliance_move": _apply_alliance_move,
    "alliance_rename": _apply_alliance_rename,
    "alliance_remove_clan": _apply_alliance_remove_clan,
    "alliance_add_clan": _apply_alliance_add_clan,
    "alliance_invite_create": _apply_alliance_invite_create,
    "alliance_invite_revoke": _apply_alliance_invite_revoke,
    "ui_lang_set": _apply_ui_lang_set,
    "digest_set": _apply_digest_set,
    "digest_fmt_set": _apply_digest_fmt_set,
    "reply_templates_set": _apply_reply_templates_set,
    "self_unlink": _apply_self_unlink,
    "main_account_set": _apply_main_account,
    "self_link": _apply_self_link,
    "guest_tag_set": _apply_guest_tag_set,
    "chat_migrate": _apply_chat_migrate,
    "staff_role_set": _apply_staff_role_set,
    "owner_clan_pause": _apply_owner_clan_pause,
    "channel_unsched": _apply_channel_unsched,
    "channel_preview": _apply_channel_preview,
    "chat_role_clear": _apply_chat_role_clear,
    "deck_fav": _apply_deck_fav,
    "analytics_image": _apply_analytics_image,
    "banner_set": _apply_banner_set,
    "announce_send": _apply_announce_send,
}


def drain():
    """
    Застосувати всі заявки. Викликає ТІЛЬКИ бот.

    Повертає, скільки застосовано. Файл заявки прибираємо в будь-якому разі:
    та, що не застосувалась, не застосується й з другої спроби, а нескінченні
    повтори лише засмітили б лог.
    """
    files = _pending_files()
    if not files:
        return 0

    from .templates_db import db, save_db

    applied = 0
    changed = False
    for name in files:
        path = os.path.join(QUEUE_DIR, name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                item = json.load(f)
        except Exception as e:
            logger.warning("miniapp_queue: заявку %s не прочитати: %s", name, e)
            _drop(path)
            continue

        if time.time() - float(item.get("ts") or 0) > MAX_AGE_SEC:
            logger.warning("miniapp_queue: заявка %s протухла, викидаю", item.get("action"))
            _drop(path)
            continue

        handler = _HANDLERS.get(item.get("action"))
        if handler is None:
            logger.warning("miniapp_queue: невідома дія %r", item.get("action"))
            _drop(path)
            continue

        try:
            ok, detail = handler(item.get("payload") or {})
        except Exception as e:
            logger.error("miniapp_queue: %s впала: %s", item.get("action"), e, exc_info=True)
            _drop(path)
            continue

        if ok:
            applied += 1
            changed = True
            logger.info("miniapp_queue: %s — %s", item.get("action"), detail)
        else:
            logger.warning("miniapp_queue: %s відхилено — %s", item.get("action"), detail)
        _drop(path)

    if changed:
        # Один запис на всю пачку: зберігати після кожної заявки — марна робота.
        save_db(db)
    return applied


def normalize_hour_limits():
    """
    Обрізає розклади, що були налаштовані до появи лімітів.

    Без цього клан із трьома годинами захисту й далі нагадував би тричі: ліміт
    діє на запис, а старий конфіг ніхто не переписував. Разова робота на старті,
    з записом у лог — щоб зміна розкладу не виглядала як загадка.
    """
    from .templates_db import db, save_db

    changed = []
    for tag, conf in (db.get("clans") or {}).items():
        for field, limit in HOURS_LIMIT.items():
            hours = conf.get(field) or []
            if len(hours) > limit:
                conf[field] = hours[:limit]
                changed.append(f"{conf.get('name') or tag}: {field} {len(hours)}->{limit}")
    if changed:
        save_db(db)
        logger.info("Розклади обрізано до лімітів — %s", "; ".join(changed))
    return changed


def _drop(path):
    try:
        os.remove(path)
    except OSError:
        pass
