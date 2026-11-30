"""
Модуль пакета clan_bot (колишній фрагмент bot.py).
"""

import contextvars
from contextlib import contextmanager

from .templates_db import *
from .config_runtime import is_bot_owner  # власник або співвласник бота (20.11.2026)
from .clash_api_health import (
    record_clash_api_http_client_error,
    record_clash_api_ok,
    record_clash_api_request_exhausted,
)
from .config_runtime import (
    SHARED_ACCOUNT_ID,
    _api_cache,
    _cache_lock,
    _clan_info_cache,
    _last_ttl_cache_cleanup_ts,
    _player_api_cache,
    command_transport_retry,
)

# ==========================================
# 🛠 API ТА ДОПОМІЖНІ ФУНКЦІЇ
# ==========================================

def get_clan_config_by_chat(chat_id):
    """
    Повертає конфіг клану для конкретного чату.
    - Якщо чат прив'язаний у db["bot_instances"] — повертає відповідний клан.
    - Якщо чат не прив'язаний і це ГОЛОВНИЙ дефолтний чат (CHAT_ID) —
      повертає/створює конфіг для базового CLAN_TAG (зворотна сумісність).
    - Якщо чат не прив'язаний і це новий чат — повертає None (повна «чиста» конфігурація,
      поки не буде виконано /set_clan).
    """
    instances = db.get("bot_instances", {}) or {}
    clan_tag = instances.get(str(chat_id))

    # Новий чат, ще не налаштований
    if not clan_tag:
        # Залишаємо зворотну сумісність тільки для старого основного чату
        if chat_id == CHAT_ID:
            clan_tag = CLAN_TAG
        else:
            # Fallback: якщо bot_instances не прописаний, але chat_id збігається
            # з одним із main/log/reception всередині конфігу клана.
            # Щоб не було "не того клана", вибираємо детерміновано:
            # main_chat_id > log_chat_id > reception_chat_id.
            clans = db.get("clans", {}) or {}

            candidates_main = []
            candidates_log = []
            candidates_reception = []

            for _tag, c in clans.items():
                if c.get("main_chat_id") == chat_id:
                    candidates_main.append(c)
                elif c.get("log_chat_id") == chat_id:
                    candidates_log.append(c)
                elif c.get("reception_chat_id") == chat_id:
                    candidates_reception.append(c)

            chosen = None
            if candidates_main:
                chosen = sorted(candidates_main, key=lambda x: str(x.get("tag", "")))[0]
            elif candidates_log:
                chosen = sorted(candidates_log, key=lambda x: str(x.get("tag", "")))[0]
            elif candidates_reception:
                chosen = sorted(candidates_reception, key=lambda x: str(x.get("tag", "")))[0]

            if not chosen:
                return None

            # Після "вгадування" одразу зберігаємо мапінг chat_id -> clan_tag,
            # щоб далі завжди підтягувало саме цей клан.
            chosen_tag = chosen.get("tag")
            if chosen_tag:
                db.setdefault("bot_instances", {})[str(chat_id)] = chosen_tag
                save_db(db)
            return chosen

    clans = db.get("clans", {}) or {}
    conf = clans.get(clan_tag)
    if not conf:
        conf = {
            "tag": clan_tag,
            "name": CLAN_NAME,
            "main_chat_id": CHAT_ID,
            "log_chat_id": LOG_CHAT_ID,
            "reception_chat_id": RECEPTION_CHAT_ID,
            "min_cw": MIN_CLAN_FAME_FOR_STATS,
            "language": "uk",
        }
        clans[clan_tag] = conf
        db["clans"] = clans
        save_db(db)
    return conf


def get_clan_language_for_chat(chat_id):
    """Мова інтерфейсу для чату з конфігу клану (/setup); за замовчуванням uk."""
    conf = get_clan_config_by_chat(chat_id)
    if not conf:
        return "uk"
    return conf.get("language") or "uk"


def get_private_chat_ui_lang(user_id, telegram_language_code=None):
    """
    Мова інтерфейсу для приватних повідомлень (/start, гайди в ЛС).
    Пріоритет: явний вибір у БД (pm_ui_lang) → мова Telegram (en*) → uk.
    Оновлюється при виборі мови в /setup, онбордингу чату та кнопках у ЛС.
    """
    prefs = db.get("pm_ui_lang") or {}
    key = str(user_id)
    if key in prefs:
        v = prefs[key]
        if v in ("uk", "en"):
            return v
    if telegram_language_code:
        base = str(telegram_language_code).lower().split("-")[0]
        if base == "en":
            return "en"
    return "uk"


def set_private_chat_ui_lang(user_id, lang):
    """Зберігає мову ЛС для користувача (uk / en)."""
    if lang not in ("uk", "en"):
        return
    db.setdefault("pm_ui_lang", {})[str(user_id)] = lang
    save_db(db)


def get_clan_tag_for_chat(chat_id):
    """
    Повертає тег клану для чату.
    - Якщо чат прив'язаний у bot_instances — повертає відповідний тег.
    - Якщо це дефолтний основний чат (CHAT_ID) — повертає CLAN_TAG (зворотна сумісність).
    - Інакше повертає None, що означає «клан для цього чату ще не налаштований».
    """
    try:
        instances = db.get("bot_instances", {}) or {}
        tag = instances.get(str(chat_id))
        if tag:
            return tag
        if chat_id == CHAT_ID:
            return CLAN_TAG
        return None
    except Exception:
        return None

def get_defense_text_for_clan(clan_tag):
    """
    Повертає текст захисту для клану.
    - Якщо clan_tag є в defense_text_by_clan — повертає його.
    - Для CLAN_TAG (Family Ukraine) — fallback на глобальний defense_text.
    - Інакше — порожній рядок.
    """
    by_clan = db.get("defense_text_by_clan") or {}
    if clan_tag and clan_tag in by_clan:
        return by_clan[clan_tag] or ""
    if clan_tag == CLAN_TAG:
        return db.get("defense_text", DEFAULT_DEFENSE) or ""
    return ""


def _iter_exception_chain(exc):
    """Усі винятки в ланцюгу __cause__ / __context__ (Telegram, requests, urllib3)."""
    seen, stack = set(), [exc]
    while stack:
        e = stack.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        yield e
        stack.append(getattr(e, "__cause__", None))
        stack.append(getattr(e, "__context__", None))


def _transport_error_matches_single(e) -> bool:
    """Один вузол ланцюга: DNS, SSL, обрив TCP, таймаути, RemoteDisconnected тощо."""
    if e is None:
        return False
    if isinstance(e, (ConnectionError, TimeoutError, BrokenPipeError, InterruptedError)):
        return True
    try:
        import socket

        if isinstance(e, (socket.gaierror, socket.timeout)):
            return True
    except ImportError:
        pass
    try:
        import ssl

        if isinstance(e, ssl.SSLError):
            return True
    except ImportError:
        pass
    try:
        import requests

        if isinstance(
            e,
            (
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
                requests.exceptions.ChunkedEncodingError,
                requests.exceptions.SSLError,
            ),
        ):
            return True
    except ImportError:
        pass
    try:
        import urllib3.exceptions as ue

        if isinstance(
            e,
            (
                ue.ProtocolError,
                ue.MaxRetryError,
                ue.NewConnectionError,
                ue.ReadTimeoutError,
            ),
        ):
            return True
    except ImportError:
        pass
    s = str(e).lower()
    t = type(e).__name__.lower()
    keys = (
        "connection aborted",
        "remote end closed",
        "remotedisconnected",
        "max retries exceeded",
        "failed to establish",
        "read timed out",
        "connect timeout",
        "getaddrinfo failed",
        "name resolution",
        "name or service not known",
        "temporary failure in name resolution",
        "eof occurred in violation of protocol",
        "sslerror",
        "certificate verify failed",
        "broken pipe",
        "connection reset",
        "connection refused",
        "unexpected_eof",
    )
    if any(k in s for k in keys):
        return True
    if any(k in t for k in ("connection", "timeout", "ssl", "protocol", "gaierror")):
        return True
    return False


def _is_connection_error(e):
    """Чи є помилка транспортною (Telegram / Clash API) — варто ретраїти або попросити юзера повторити."""
    if e is None:
        return False
    for ex in _iter_exception_chain(e):
        if _transport_error_matches_single(ex):
            return True
    return False


def try_delete_bot_message(chat_id, message_id):
    if message_id is None:
        return
    try:
        bot.delete_message(chat_id, int(message_id))
    except Exception:
        pass


def heavy_command_busy_reply(message, busy_html: str):
    """
    Миттєве «зачекайте» reply + upload_photo action.
    Повертає message_id тимчасового повідомлення (для видалення перед результатом).
    """
    cid = message.chat.id
    try:
        bot.send_chat_action(cid, "upload_photo")
    except Exception:
        pass
    try:
        m = bot.reply_to(message, busy_html, parse_mode="HTML")
        return m.message_id
    except Exception as ex:
        if _is_connection_error(ex):
            logger.warning("heavy_command_busy_reply failed (transport): %s", ex)
        else:
            logger.debug("heavy_command_busy_reply failed: %s", ex)
        return None


def heavy_command_clear_busy(chat_id, busy_message_id):
    try_delete_bot_message(chat_id, busy_message_id)


@contextmanager
def heavy_command_feedback_ctx(message, busy_html: str):
    """Контекст: reply «зачекайте» + гарантоване видалення після блоку."""
    bid = heavy_command_busy_reply(message, busy_html)
    try:
        yield
    finally:
        heavy_command_clear_busy(message.chat.id, bid)


def reply_transport_overload_hint(message, *, log_label="", lang=None):
    try:
        bot.reply_to(message, command_transport_retry(lang), parse_mode="HTML")
    except Exception as e2:
        logger.warning("%s reply_transport_overload_hint failed: %s", log_label or "cmd", e2)

def _get_retry_after_seconds(res, default_sec=2):
    """
    Повертає Retry-After у секундах із відповіді API.
    Якщо заголовка немає або він невалідний — повертає default_sec.
    """
    try:
        raw = (res.headers or {}).get("Retry-After")
        if raw is None:
            return default_sec
        val = int(str(raw).strip())
        return max(1, val)
    except Exception:
        return default_sec

def _cleanup_ttl_caches(force=False):
    """
    Очищає протухлі записи з TTL-кешів player/clan.
    Запускається не частіше CACHE_CLEANUP_INTERVAL_SEC, якщо force=False.
    """
    global _last_ttl_cache_cleanup_ts
    now_ts = time.time()
    if not force and (now_ts - _last_ttl_cache_cleanup_ts) < CACHE_CLEANUP_INTERVAL_SEC:
        return

    with _cache_lock:
        player_expire_before = now_ts - PLAYER_API_CACHE_TTL_SEC
        clan_expire_before = now_ts - CLAN_INFO_CACHE_TTL_SEC

        for k in list(_player_api_cache.keys()):
            v = _player_api_cache.get(k)
            if not v or v[0] < player_expire_before:
                _player_api_cache.pop(k, None)

        for k in list(_clan_info_cache.keys()):
            v = _clan_info_cache.get(k)
            if not v or v[0] < clan_expire_before:
                _clan_info_cache.pop(k, None)

        api_expire_before = now_ts - _API_CACHE_MAX_AGE_SEC
        for k in list(_api_cache.keys()):
            v = _api_cache.get(k)
            if not isinstance(v, tuple) or v[0] < api_expire_before:
                _api_cache.pop(k, None)

        _last_ttl_cache_cleanup_ts = now_ts


# Кеш кланових запитів до гри має ТЕРМІН. Доти `use_cache=True` клав відповідь
# у словник назавжди — до перезапуску процесу. Так «сьогоднішні колоди» гравця в
# попередньому клані (`sync_cw`) і поточна гонка на екрані «Суперників» могли
# бути вчорашніми. Помітно не було лише тому, що бот часто деплоїться.
API_USE_CACHE_TTL_SEC = 60

# Кеш за типом запиту — для процесу, який сам його ввімкне. Застосунок вмикає
# (див. miniapp/app.py): журнал гонок змінюється раз на тиждень, а качався по
# 2–4 рази на КОЖНЕ відкриття вкладки (заміряно 14.09.2026: «Гонка» — 4 × 0.33 с).
# Бот цей словник лишає порожнім — його логіка тижнів і сезонів іде як і раніше.
ENDPOINT_TTL_SEC = {}
# Найдовший термін, після якого запис точно мертвий — для прибирання.
_API_CACHE_MAX_AGE_SEC = 900

# «Оновити» в застосунку: цей запит іде повз кеш (і кладе в нього свіже).
_ttl_bypass = contextvars.ContextVar("clan_api_ttl_bypass", default=False)


def set_ttl_bypass(value):
    """Увімкнути обхід кешу для поточного контексту. Повертає токен для reset."""
    return _ttl_bypass.set(bool(value))


def reset_ttl_bypass(token):
    _ttl_bypass.reset(token)


def invalidate_clan_caches_after_members_sync(clan_tag):
    """
    Після sync складу — лише застарілий members (і clan_info), не весь API-кеш.
    """
    tag = normalize_tag(clan_tag)
    if not tag:
        return
    members_prefix = f"{tag}:members:"
    with _cache_lock:
        for k in list(_api_cache.keys()):
            if k.startswith(members_prefix) or k == f"{tag}:members:":
                _api_cache.pop(k, None)
        _clan_info_cache.pop(tag, None)


def _api_get_json(path, params=None, retries=3, backoff_sec=2, log_context="API"):
    """
    Універсальний GET до Clash Royale API з ретраями та обробкою 429/4xx.
    path — частина URL після /v1/, наприклад:
      - "clans/%23TAG/members"
      - "players/%23TAG"
    """
    url = f"https://api.clashroyale.com/v1/{path.lstrip('/')}"
    attempt = 0
    last_sc = None
    last_exc = None
    while attempt < retries:
        try:
            res = api_session.get(url, params=params, timeout=API_TIMEOUT)
            sc = res.status_code
            last_sc = sc
            if sc == 200:
                record_clash_api_ok(path)
                return res.json()
            if sc == 429:
                retry_after = _get_retry_after_seconds(res, default_sec=backoff_sec)
                logger.warning(
                    f"{log_context}: rate limit 429, Retry-After={retry_after}s "
                    f"(try {attempt+1}/{retries}) path={path}"
                )
                attempt += 1
                if attempt < retries:
                    time.sleep(retry_after)
                continue
            if sc in (401, 403, 404) or (400 <= sc < 500):
                logger.warning(f"{log_context}: HTTP {sc}, path={path}")
                record_clash_api_http_client_error(sc, path)
                return None
            logger.warning(f"{log_context}: HTTP {sc} (try {attempt+1}/{retries}), path={path}")
        except Exception as e:
            last_exc = e
            logger.error(f"{log_context} error (try {attempt+1}/{retries}), path={path}: {e}")
            if "resolve" in str(e).lower() or _is_connection_error(e):
                time.sleep(max(backoff_sec * 2, 5))
        attempt += 1
        if attempt < retries:
            time.sleep(backoff_sec)
    record_clash_api_request_exhausted(path, last_status=last_sc, exc=last_exc)
    return None


def api_request(endpoint, use_cache=False, params=None, clan_tag=None, retries=3, backoff_sec=2):
    """
    Запит до API Clash Royale для кланових ендпоїнтів.
    За замовчуванням використовує глобальний CLAN_TAG, але може отримати свій clan_tag
    (для підтримки кількох кланів).

    Параметр endpoint — суфікс після clans/{{tag}}/ (як у документації CR API / RoyaleAPI), напр.:
    "members", "currentriverrace", "riverracelog", "currentwar", "warlog".
    Дані самого клану без суфікса — через clan_info_request().
    """
    tag = clan_tag or CLAN_TAG
    _cleanup_ttl_caches()
    params_key = ""
    if params:
        try:
            params_key = "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()))
        except Exception:
            params_key = str(params)
    cache_key = f"{tag}:{endpoint}:{params_key}"
    ttl = API_USE_CACHE_TTL_SEC if use_cache else ENDPOINT_TTL_SEC.get(endpoint, 0)
    if ttl and not _ttl_bypass.get():
        with _cache_lock:
            hit = _api_cache.get(cache_key)
        if isinstance(hit, tuple) and time.time() - hit[0] < ttl:
            return hit[1]

    data = _api_get_json(
        path=f"clans/%23{tag}/{endpoint}",
        params=params,
        retries=retries,
        backoff_sec=backoff_sec,
        log_context=f"api_request clan={tag} endpoint={endpoint}",
    )
    if data is not None and ttl:
        with _cache_lock:
            _api_cache[cache_key] = (time.time(), data)
    return data

def player_api_request(tag):
    _cleanup_ttl_caches()
    tag = normalize_tag(tag)
    if not tag:
        return None

    now_ts = time.time()
    with _cache_lock:
        cached = _player_api_cache.get(tag)
        if cached and now_ts - cached[0] <= PLAYER_API_CACHE_TTL_SEC:
            return cached[1]

    data = _api_get_json(
        path=f"players/%23{tag}",
        retries=3,
        backoff_sec=2,
        log_context=f"player_api_request tag={tag}",
    )
    if data is not None:
        with _cache_lock:
            _player_api_cache[tag] = (time.time(), data)
    return data


def player_battlelog_request(tag):
    """
    Останні ~30 боїв гравця (`players/%23TAG/battlelog`) або None.

    Кеш на хвилину (див. нижче). Обходи колод читають журнал своїм шляхом і
    цього кешу не бачать.
    """
    tag = normalize_tag(tag)
    if not tag:
        return None
    key = f"battlelog:{tag}"
    if not _ttl_bypass.get():
        with _cache_lock:
            hit = _api_cache.get(key)
        # Хвилина: профіль відкривають і перемикають вкладки в ньому, а бій
        # у грі триває 3 хвилини — новішого за хвилину журналу не буває.
        if isinstance(hit, tuple) and time.time() - hit[0] < 60:
            return hit[1]
    data = _api_get_json(
        path=f"players/%23{tag}/battlelog",
        retries=2,
        backoff_sec=1,
        log_context=f"player_battlelog_request tag={tag}",
    )
    if data is not None:
        with _cache_lock:
            _api_cache[key] = (time.time(), data)
    return data


def _collection_level_from_badges(player_data):
    """Офіційне мастерство з профілю: badges[].name == CollectionLevel → progress."""
    for badge in (player_data or {}).get("badges") or []:
        if not isinstance(badge, dict):
            continue
        if badge.get("name") == "CollectionLevel":
            val = int(badge.get("progress", 0) or 0)
            if val > 0:
                return val
    return 0


GAME_MAX_CARD_LEVEL = 16   # спільна шкала рівнів у грі


def card_game_level(card):
    """
    Рівень картки так, як його показує ГРА.

    API віддає рівень відносно рідкості: у common стеля 16, у rare 14, epic 11,
    legendary 8, champion 6 — і всі вони в грі означають той самий 16-й рівень.
    Тобто «legendary 7» сильніша за «common 11», хоч число менше. Без цього
    зведення будь-яка арифметика по рівнях порівнює несумісне.
    """
    lvl = int((card or {}).get("level", 0) or 0)
    if not lvl:
        return 0
    top = int((card or {}).get("maxLevel", 0) or 0) or GAME_MAX_CARD_LEVEL
    return lvl + GAME_MAX_CARD_LEVEL - top


def hero_cards(player_data):
    """
    Герої — це картки з ДРУГОЮ сходинкою еволюції (`evolutionLevel >= 2`).

    Окремого списку офіційний API не має, але сходинка 2 і є те, що клієнт
    показує як героя (у RoyaleAPI лічильник «12/14»). У мастерство вони входять
    як еволюції, окремо їх додавати НЕ можна — див. `_collection_level_from_cards`.
    """
    return [c for c in ((player_data or {}).get("cards") or [])
            if int((c or {}).get("evolutionLevel", 0) or 0) >= 2]


def _collection_level_from_cards(player_data):
    """
    Fallback, якщо гра не віддала мастерство прямо:

        Σ(ігрові рівні карток) + Σ(ігрові рівні веж) + 5 × (відкриті еволюції)

    Виведено заміром на семи живих акаунтах — від 22 карток до 122:

        CL 2275 = 1936 + 64 + 265 (+10)
        CL 1972 = 1760 + 47 + 160  (+5)
        CL 2159 = 1877 + 57 + 220  (+5)
        CL   97 =   87 +  5 +   5   (0)
        CL  446 =  422 +  9 +  15   (0)

    Дві помилки, які тут були раніше, і обидві мовчазні:

    1. **бралися рівні з API, а не ігрові.** Через це формула недорахововувала
       ~500 одиниць у сильного акаунта — рівно на різницю шкал рідкостей;
    2. **герої додавались окремо** (+5 кожен). Герой — це еволюція другої
       сходинки, тобто вже порахований: додавання давало перебір рівно на
       5×кількість героїв, а це до 70 одиниць.

    Лишається розбіжність 0–10 одиниць на дві тисячі (менше за пів відсотка) —
    чим саме вона набирається, гра назовні не каже. Тому це й лишається
    ЗАПАСНИМ шляхом: коли гра віддає мастерство сама, беремо її число.
    """
    cards = list((player_data or {}).get("cards") or [])
    towers = list((player_data or {}).get("supportCards") or [])

    total = sum(card_game_level(c) for c in cards)
    total += sum(card_game_level(c) for c in towers)
    total += 5 * sum(
        1 for c in cards if int(c.get("evolutionLevel", 0) or 0) > 0
    )
    return total


COLLECTION_LEVEL_SCALE_MIN = 500  # King level ~70–80; Collection Level — сотні/тисячі


def _is_collection_level(value):
    return int(value or 0) >= COLLECTION_LEVEL_SCALE_MIN


def get_player_king_level(tag, member_dict=None, p_db=None, player_data=None):
    """Рівень короля (старий expLevel, якщо < 500)."""
    tag = normalize_tag(tag)
    for src in (member_dict, p_db):
        if not src:
            continue
        lvl = int(src.get("king_level", src.get("expLevel", 0)) or 0)
        if 0 < lvl < COLLECTION_LEVEL_SCALE_MIN:
            return lvl
    pdata = player_data
    if pdata is None and tag:
        pdata = player_api_request(tag)
    if pdata:
        exp = int(pdata.get("expLevel", 0) or 0)
        if 0 < exp < COLLECTION_LEVEL_SCALE_MIN:
            return exp
    return 0


def get_player_collection_level(tag, member_dict=None, p_db=None, player_data=None):
    """
    Collection Level / мастерство колекції.

    Пріоритет:
    1) badges[].CollectionLevel.progress — збігається з грою (напр. 2226)
    2) collectionLevel у /players — заміряно, збігається з бейджем точно
    3) fallback: Σ(ігрові рівні) + вежі + 5×ево (див. `_collection_level_from_cards`)
    4) expLevel і кеш — лише як остання підпірка

    **Стеля «менше 500 — це не мастерство» діє лише на два останні джерела.**
    Раніше вона стояла на всіх, і це вибивало саме тих, заради кого команду й
    кличуть: у приймальню приходять слабкі акаунти, а в них мастерство буває
    97 або 286 (заміряно). Таке число відкидалось як «схоже на рівень короля»,
    і приймальня показувала «CL ?» або чужий рівень. Бейджу й полю
    `collectionLevel` віримо як є: там рівня короля не буває за побудовою.
    """
    tag = normalize_tag(tag)
    if not tag:
        return 0

    p_db = p_db or {}
    cached = int(p_db.get("collection_level", 0) or 0)

    pdata = player_data
    if pdata is None:
        pdata = player_api_request(tag)
    if pdata:
        from_badge = _collection_level_from_badges(pdata)
        if from_badge > 0:
            return from_badge
        for key in ("collectionLevel", "collection_level"):
            val = pdata.get(key)
            if val is not None and int(val or 0) > 0:
                return int(val)
        computed = _collection_level_from_cards(pdata)
        if computed > 0:
            return computed
        exp = int(pdata.get("expLevel", 0) or 0)
        if _is_collection_level(exp):
            return int(exp)

    if _is_collection_level(cached):
        return cached

    if member_dict:
        exp = int(member_dict.get("expLevel", 0) or 0)
        if _is_collection_level(exp):
            return int(exp)

    return 0


def format_player_mastery_label(tag, member_dict=None, p_db=None, player_data=None):
    """Текст мастерства для повідомлень бота: «CL 2226» або «CL ?»."""
    cl = get_player_collection_level(
        tag, member_dict=member_dict, p_db=p_db, player_data=player_data
    )
    if cl > 0:
        return f"CL {cl}"
    return "CL ?"


def resolve_player_level_for_analytics(tag, member_dict=None, p_db=None, player_data=None):
    """
    Мастерство (Collection Level) для аналітики, /defense, рейтингів.

    Спершу — з бази (`players[tag].collection_level`, пише синхронізація складу; збігається з грою точно, див.
    `_defense_mastery`). Доти тут щоразу йшов запит `players/{tag}`: /rating робив 77–156 запитів по черзі,
    холодний — 29 с (заміряно 24.11.2026). Гру питаємо, лише коли в базі числа немає (вийшов із клану).
    """
    tag = normalize_tag(tag)
    p_db = p_db or (db.get("players", {}).get(tag) or {})
    stored = int((p_db or {}).get("collection_level") or 0)
    if stored > 0 and player_data is None:
        return stored
    return get_player_collection_level(
        tag, member_dict=member_dict, p_db=p_db, player_data=player_data
    )


def prefetch_players(tags, workers=6):
    """Профілі гравців паралельно — у кеш `player_api_request`, щоб цикл далі брав їх миттєво."""
    from concurrent.futures import ThreadPoolExecutor

    tags = [t for t in {normalize_tag(t) for t in tags or ()} if t]
    if not tags:
        return 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(lambda t: player_api_request(t), tags))
    return len(tags)


def clan_info_request(tag):
    """
    Отримує інформацію про клан за тегом (для будь-якого клану альянсу).
    Повертає dict або None.
    """
    _cleanup_ttl_caches()
    tag = normalize_tag(tag)
    if not tag:
        return None

    now_ts = time.time()
    with _cache_lock:
        cached = _clan_info_cache.get(tag)
        if cached and now_ts - cached[0] <= CLAN_INFO_CACHE_TTL_SEC:
            return cached[1]

    data = _api_get_json(
        path=f"clans/%23{tag}",
        retries=3,
        backoff_sec=2,
        log_context=f"clan_info_request tag={tag}",
    )
    if data is not None:
        with _cache_lock:
            _clan_info_cache[tag] = (time.time(), data)
        _remember_clan_head(tag, data)
    return data


# Що з відповіді API варто памʼятати між запусками. Це не дані, а прикраса:
# емблема й кубки війни поруч із назвою клану.
CLAN_HEAD_FRESH_SEC = 6 * 3600


def _remember_clan_head(tag, info):
    """
    Кладе емблему й кубки війни в конфіг клану — В ПАМʼЯТЬ, без запису на диск.

    Навіщо: Mini App малює їх на екрані вибору клану, а шість послідовних
    запитів до API гри коштували там 3 секунди — і це при кожному відкритті,
    бо кеш API живе 5 хвилин, а застосунок відкривають раз на годину. Тепер
    застосунок бере готове з бази й не ходить у мережу взагалі.

    Саме без `save_db`: цю функцію викликають десятки разів на хвилину, і запис
    цілого файла заради двох чисел — рівно та хвороба, від якої лікуємо. Значення
    доїде на диск із найближчим збереженням бота, а до того живе в памʼяті. У
    процесі застосунку воно теж оновиться, але він БД не пише взагалі, тож там
    це просто безкоштовний кеш до наступного перечитування.
    """
    try:
        conf = (db.get("clans") or {}).get(tag)
        if conf is None:
            return
        badge_id = info.get("badgeId")
        loc = info.get("location") or {}
        conf["head"] = {
            "badge_id": int(badge_id) if badge_id is not None else 0,
            "war_trophies": int(info.get("clanWarTrophies") or 0),
            # країна клану — для рейтингу країни у «🌍 Рейтингах» (clan_bot/clan_rankings.py, 16.10.2026)
            "loc": ({"id": int(loc.get("id") or 0), "cc": loc.get("countryCode") or "", "name": loc.get("name") or ""}
                    if loc.get("isCountry") else None),
            "ts": int(time.time()),
        }
    except Exception as e:  # noqa: BLE001 — прикраса не має валити запит
        logger.debug("_remember_clan_head %s: %s", tag, e)


def is_admin(user_id, chat_id=None):
    """
    Права на команди в чаті: власник бота; будь-яка роль у будь-якому чаті ЦЬОГО клану
    (`roles.py`); анонімний адмін групи — у тому чаті, де пише.

    Глобальних списків admins / super_admins більше немає (16.09.2026): вони давали права
    в усіх чатах бота, зокрема в чужих кланах. Без чату (приват) — лише власник бота.
    """
    from . import roles

    if is_bot_owner(user_id):
        return True
    if not chat_id:
        return False
    if user_id == SHARED_ACCOUNT_ID and int(chat_id) < 0:
        return True
    return roles.has_role(db, user_id, chat_id)


# Перемикачі клану та їхній стан за замовчуванням. Живуть тут, бо їх мусять
# однаково розуміти і планувальник, і Mini App: доти застосунок показував
# «Тегати після захисту» увімкненим, а планувальник читав це поле з типовим
# False — тобто не тегав. Перемикач показував не те, що робив бот.
SETTINGS_BOOL_DEFAULTS = {
    "auto_check_enabled": True,
    "auto_defense_enabled": True,
    "auto_tag_on_cw_reminder": True,
    "auto_tag_on_defense_reminder": False,
    # Щосереди о 12:00 — пост «мета КВ оновилась» із топ-3 сетами (weekly_meta).
    # Типово увімкнений: погоджено 14.09.2026, один пост на тиждень.
    "weekly_meta_post": True,
    # 🏆 Підсумок сезону в чат клану після колізею (season_wrapped.py). Типово увімкнено: погоджено 15.10.2026;
    # перший раз іде лише власнику бота на перегляд, у клани — після його «✅ Розсилати».
    "season_wrapped_post": True,
    # Щосереди о 14:00 — особисто в приват останнім 10 за рейтингом КВ (bottom_push.py): місце, 3 сети з мети,
    # 3 під акаунт, гайд. Типово увімкнений: погоджено з користувачем 02.10.2026 (варіант 1).
    "bottom_push": True,
    # Понеділок 14:00 — табель пропусків за минулий тиждень у чат соруків (weekly_misses_post.py). Типово
    # увімкнений: погоджено з користувачем 06.10.2026 (ідея 1); лише окремий чат соруків.
    "weekly_misses_post": True,
    # 🎁 Безкоштовні нагороди (модуль `freebies`) у чат клану (freebies_bot.py). Типово увімкнено: погоджено 07.10.2026.
    "freebies_post": True,
    # Приймальня (clan_bot/reception.py, 17.09.2026): вітати, хто заходить; відповідати профілем на
    # #тег; кликати соруків, коли прийшла заявка. Останнє типово вимкнене — це пінг людям.
    "reception_greet": True,
    "reception_tag_reply": True,
    "reception_ping_staff": False,
    # 🎯 Середа 13:00 — «План на війну» в приват УСІМ прив'язаним гравцям клану (war_set_post.py). Типово
    # увімкнено: рішення власника 08.10.2026; людина може вимкнути собі кнопкою «🔕».
    "war_plan_post": True,
    # 🧹 Прийнятого новачка прибирати з приймальні САМОМУ (reception_clean.py). Типово вимкнено: спершу бот
    # питає соруків кнопкою («варіант 2», 07.10.2026), автомат — коли власник переконається.
    "reception_auto_clean": False,
    # ⏰ Кінець бойового дня визначає сам бот — за тим, коли гра справді перемикає день (cw_day_clock.py).
    # Типово увімкнено: рішення власника 08.10.2026 («для кожного клану»). Вимкнено — діє ручний час.
    "cw_day_end_auto": True,
    # 📬 Понеділок, після «Тижня гравця» — один тег у чат клану тим, кому звіт не дійшов (не відкривали бота),
    # щонайбільше 2 рази на людину (dm_invite.py). Типово увімкнено: рішення власника 12.10.2026.
    "dm_invite_post": True,
    # 🆕 Неділя 19:00 — «Що нового в боті» в чат соруків (staff_news.py): новинки тижня з каналу, порада й
    # виправлення. Типово увімкнено: рішення власника 24.11.2026; лише окремий чат соруків.
    "staff_news_post": True,
    # 📢 Кожна друга субота з 05.12.2026, 12:00 — рекомендація каналу новин в основний чат (channel_promo.py).
    # Типово увімкнено: рішення власника 24.11.2026.
    "channel_promo_post": True,
}


def setting_enabled(conf, field):
    """Стан перемикача клану з урахуванням типового значення саме цього поля."""
    return bool((conf or {}).get(field, SETTINGS_BOOL_DEFAULTS.get(field, False)))


def has_clan_chat_role(user_id, chat_id):
    """
    Доступ до ДАНИХ клану (застосунок, кнопки): роль у будь-якому чаті цього клану
    (`roles.py`). Власник бота — виняток: панель власника існує для нагляду за всіма.

    Глобальні списки тут не діяли й доти: людина з них бачила б дані всіх кланів бота.
    """
    from . import roles

    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    if is_bot_owner(uid):
        return True
    return roles.has_role(db, uid, chat_id)


def is_module_enabled(conf, module_id):
    """
    Чи працює модуль у цьому клані.

    Базова збірка увімкнена завжди: клан без перевірки КВ — це вже не цей бот.
    Для решти відсутність поля означає «увімкнено», щоб наявні клани не втратили
    нічого в день, коли модуль з'явився.
    """
    from .modules_registry import CORE_MODULE_IDS

    if module_id in CORE_MODULE_IDS:
        return True
    return bool((conf.get("modules_enabled") or {}).get(module_id, True))


def is_chat_owner(user_id, chat_id):
    """Власник клану цього чату (роль owner у будь-якому чаті клану), не плутати з OWNER_ID."""
    from . import roles

    return roles.has_role(db, user_id, chat_id, ("owner",))


def is_super_admin(user_id, chat_id=None):
    """Супер-адмін: власник бота; owner/super у будь-якому чаті клану; анонімний адмін — у своєму чаті."""
    from . import roles

    if is_bot_owner(user_id):
        return True
    if not chat_id:
        return False
    if user_id == SHARED_ACCOUNT_ID and int(chat_id) < 0:
        return True
    return roles.has_role(db, user_id, chat_id, ("owner", "super"))


def get_name_from_id(uid):
    try:
        chat = bot.get_chat(uid)
        if chat.username:
            return f"@{chat.username}"
        return f"<a href='tg://user?id={uid}'>{html.escape(chat.first_name)}</a>"
    except Exception as e:
        logger.warning(f"Error getting name for {uid}: {e}")
        return f"ID: {uid}"

def delete_msg_later(chat_id, msg_id, delay):
    time.sleep(delay)
    try:
        bot.delete_message(chat_id, msg_id)
    except Exception:
        pass

# Telegram відхиляє повідомлення довші за 4096 символів. Ріжемо з запасом:
# HTML-розмітка додає символів, які людина не бачить, а рахує їх Telegram.
TG_MESSAGE_LIMIT = 3900


def split_for_telegram(text, limit=TG_MESSAGE_LIMIT):
    """
    Розбиває довгий текст на частини ПО РЯДКАХ.

    Саме по рядках, а не за кількістю символів: у наших повідомленнях розмітка
    (<b>, <code>) не переходить із рядка в рядок, тож розрив на \n не може
    лишити незакритий тег. Різати наосліп означало б, що Telegram відхилить
    частину вже за «can't parse entities».

    Рядок, довший за межу сам собою, ріжемо жорстко: краще негарний перенос,
    ніж повідомлення, яке не надіслалось узагалі.
    """
    text = text or ""
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(line[:limit])
            line = line[limit:]
        if not cur:
            cur = line
        elif len(cur) + 1 + len(line) <= limit:
            cur += "\n" + line
        else:
            parts.append(cur)
            cur = line
    if cur:
        parts.append(cur)
    return parts


def send_temp_message(chat_id, text, delay=TEMP_MSG_DELAY, **kwargs):
    # Задовге повідомлення Telegram не надсилає ЗОВСІМ, і в чаті просто тиша, а
    # помилка лишається в лозі. Саме так /help не працював: 5917 символів
    # української довідки при ліміті 4096 — тобто команда падала завжди, і
    # дізнались ми про це від людини, а не з логів.
    parts = split_for_telegram(str(text or ""))
    if len(parts) > 1:
        last = None
        for part in parts:
            last = send_temp_message(chat_id, part, delay=delay, **kwargs)
        return last

    max_attempts = 3
    for attempt in range(max_attempts):
        try:
            msg = bot.send_message(chat_id, text, **kwargs)
            threading.Thread(
                target=delete_msg_later,
                args=(chat_id, msg.message_id, delay),
                daemon=True
            ).start()
            return msg
        except Exception as e:
            if _is_connection_error(e) and attempt < max_attempts - 1:
                backoff = (2 ** attempt)
                logger.warning(f"Temp message send failed (attempt {attempt+1}/{max_attempts}), retry in {backoff}s: {e}")
                time.sleep(backoff)
            else:
                logger.error(f"Error sending temp message: {e}")
                return None
    return None


def send_temp_photo(chat_id, photo, caption=None, delay=TEMP_MSG_DELAY, **kwargs):
    """Як send_temp_message, але send_photo (наприклад зведення /cw_rivals)."""
    max_attempts = 3
    for attempt in range(max_attempts):
        try:
            if hasattr(photo, "seek"):
                try:
                    photo.seek(0)
                except Exception:
                    pass
            msg = bot.send_photo(chat_id, photo, caption=caption, **kwargs)
            threading.Thread(
                target=delete_msg_later,
                args=(chat_id, msg.message_id, delay),
                daemon=True,
            ).start()
            return msg
        except Exception as e:
            if _is_connection_error(e) and attempt < max_attempts - 1:
                backoff = 2**attempt
                logger.warning(
                    "Temp photo send failed (attempt %s/%s), retry in %ss: %s",
                    attempt + 1,
                    max_attempts,
                    backoff,
                    e,
                )
                time.sleep(backoff)
            else:
                logger.error("Error sending temp photo: %s", e)
                return None
    return None


def send_denied_message(message):
    text = f"⛔️ <b>{html.escape(message.from_user.first_name)}</b>, ця команда доступна лише Адмінам!"
    send_temp_message(message.chat.id, text, delay=DENIED_MSG_DELAY, parse_mode='HTML')

def log_to_admins(text):
    try:
        bot.send_message(LOG_CHAT_ID, text, parse_mode='HTML', disable_web_page_preview=True)
    except Exception:
        pass

def admin_required(func):
    @wraps(func)
    def wrapper(message, *args, **kwargs):
        if not is_admin(message.from_user.id, getattr(message.chat, "id", None)):
            send_denied_message(message)
            return
        return func(message, *args, **kwargs)
    return wrapper

def normalize_tag(tag):
    """
    Нормалізує Clash-тег:
    - допускає None/не-рядок,
    - обрізає пробіли,
    - прибирає '#',
    - переводить у верхній регістр.
    """
    if tag is None:
        return ""
    try:
        return str(tag).strip().replace("#", "").upper()
    except Exception:
        return ""


def royaleapi_clan_url(clan_tag):
    """URL сторінки клану на RoyaleAPI (тег без «#»)."""
    t = normalize_tag(clan_tag)
    return f"https://royaleapi.com/clan/{t}" if t else ""


def format_clan_line_html(clan_name, clan_tag, *, label="Клан"):
    """
    Один рядок про клан для підписів під фото / повідомлень (parse_mode=HTML).
    Формат: «Клан: Назва» — посилання на RoyaleAPI вшите прямо в назву клану.
    Тег окремо не пишемо: він і так є в посиланні, а в підписі лише заважав.
    Якщо назви клану немає — показуємо тег, інакше рядок був би порожнім.
    """
    t = normalize_tag(clan_tag)
    if not t:
        unk = "unknown" if label == "Clan" else "невідомо"
        return f"{html.escape(label)}: <i>{unk}</i>"
    name = (clan_name or "").strip() or f"#{t}"
    url = royaleapi_clan_url(t)
    return f"{html.escape(label)}: <a href=\"{url}\">{html.escape(name)}</a>"

