"""
Mini App: налаштування, аналітика, звіти, конструктор.

Джерело правди — той самий бот: та сама БД і ті самі функції. Доступ до
даних клану дає роль у чаті цього клану (has_clan_chat_role), а не глобальні
списки адмінів — інакше одна роль відкривала б статистику всіх кланів.
Нічого не дублюємо: щойно «хто боржник» порахується тут окремо, дві відповіді
рано чи пізно розійдуться.
"""

import html
import json
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from .telegram_auth import validate_init_data

load_dotenv()

# Локальна розробка без Telegram: якщо змінна задана, підпис не перевіряється і
# користувачем вважається цей id. У проді її просто немає — і обхід не існує.
DEV_USER_ID = os.environ.get("MINIAPP_DEV_USER_ID")

# Реюзаємо реальний код бота: та сама БД (шлях бере з .env DB_FILE),
# та сама перевірка прав — жодного дублювання логіки.
from clan_bot.templates_db import (  # noqa: E402
    db,
    read_only_blocked_count,
    reload_db,
    set_read_only,
)

# Застосунок у БД не пише — і тепер це замок, а не домовленість. Виявилось, що
# домовленість протікала: `get_debtors_info` (вкладка «Звіти») усередині кличе
# `_cw_race_update_tracker`, а той зберігає весь файл. Кожне відкриття звітів
# писало базу з чужого процесу, і зміна бота, зроблена в цю щілину, зникала б.
set_read_only(True)
from clan_bot.clan_api import (  # noqa: E402
    CLAN_HEAD_FRESH_SEC,
    clan_info_request,
    has_clan_chat_role,
    is_module_enabled,
    normalize_tag,
    player_api_request,
    setting_enabled,
)
from clan_bot.config_runtime import BOT_TOKEN, DB_FILE, OWNER_ID  # noqa: E402
from clan_bot.config_runtime import is_bot_owner  # noqa: E402
from clan_bot import clan_api as _clan_api  # noqa: E402

# Кеш запитів до гри лише в процесі застосунку (бот його не вмикає).
# Журнал гонок змінюється раз на тиждень, а качався по 2–4 рази на кожне
# відкриття вкладки: «Гонка» 1.5 с, «Звіти» 1.0 с, «Суперники» 1–4 с (заміряно
# 14.09.2026). Поточна гонка й склад живі, тож їм — 20 с: досить, щоб зняти
# повтори в межах одного екрана, і не видно на цифрах, які бот оновлює раз на
# 2 хвилини. «Оновити» в застосунку йде повз кеш (x-fresh, див. middleware).
_clan_api.ENDPOINT_TTL_SEC.update({"riverracelog": 300, "currentriverrace": 20, "members": 20})
from clan_bot.modules_registry import (  # noqa: E402
    MODULES,
    MODULE_IDS,
    OPTIONAL_MODULE_IDS,
    VISIBLE_MODULES,
)
from clan_bot import archive_store  # noqa: E402
from clan_bot import miniapp_queue  # noqa: E402
from clan_bot.guide_content import guide_for  # noqa: E402
from clan_bot.clan_badge import TIER_GLOW, TIER_NAMES, badge_png, tier_for  # noqa: E402
from clan_bot.alliance import (  # noqa: E402
    MAX_ALLIANCE_CLANS,
    alliance_for_clan,
    ladder_for_alliance,
)
from clan_bot import alliance_invites  # noqa: E402
from clan_bot import clan_trash  # noqa: E402
from clan_bot.cw_excuse import CW_EXCUSE_DAYS_MAX, CW_EXCUSE_DAYS_MIN  # noqa: E402
from clan_bot.logging_config import module_logger  # noqa: E402
from clan_bot import cw_streak as _cw_streak  # noqa: E402
from clan_bot import season_cards as _season_cards  # noqa: E402


def _top100_payload():
    """🏆 Топ 100 для вкладки: сети, правило, і {тег: найкраще місце} для значка «100» біля ніків."""
    t = archive_store.top100() or {}
    reg = t.get("registry") or {}
    return {"sets": t.get("sets") or [], "arch": t.get("arch") or [], "players": len(reg.get("players") or {}),
            "seasons": len(reg.get("seasons") or []), "rule": t.get("rule") or {},
            "generated": t.get("generated"),
            "tags": {k: v.get("best") for k, v in (reg.get("players") or {}).items() if v.get("best")}}


def _news_channel_link():
    try:
        from clan_bot import news_channel

        return news_channel.channel_link(db)
    except Exception:  # noqa: BLE001
        return ""

# Саме `module_logger`, а не `getLogger(__name__)`: обробник файлу висить на логері
# "cr_clan_helper", і власний логер модуля до нього не належить — його записи не потрапляють ні в
# logs/bot.log, ні в Панель власника, ні в `/log`. Спіймано 26.09.2026: щойно доданий лічильник
# повільних запитів писав у нікуди, і в надісланому лозі його рядків просто не було.
logger = module_logger(__name__)

app = FastAPI()
STATIC_DIR = Path(__file__).parent / "static"

# ------------------------------------------------------------------ Кеш GET

# Скільки живе відповідь, поки БД не мінялась. Тридцяти секунд вистачає, щоб
# ходіння між вкладками було миттєвим; довше немає сенсу — люди стільки й
# дивляться на одну вкладку.
RESP_CACHE_TTL_SEC = 30.0
RESP_CACHE_MAX = 400
# Межа, після якої запит потрапляє в лог як повільний. Півтори секунди — це вже помітно оком,
# а все, що швидше, у нас і так вимірювалось десятками мілісекунд.
SLOW_API_SEC = 1.5

# key -> (коли_протухне, статус, тіло, тип)
_resp_cache = {}


def _cache_key(request: Request):
    """
    Шлях + параметри + initData.

    initData обов'язково: у ньому підписаний користувач, і без нього кеш віддав
    би дані одного клану іншому. Воно стале в межах одного відкриття
    застосунку — саме того випадку, заради якого кеш і робиться.
    """
    return (
        request.url.path,
        request.url.query,
        request.headers.get("x-telegram-init-data", ""),
    )


def _cache_drop_all():
    """Забути все. Дешевше й надійніше, ніж вгадувати, чий рядок зачепила зміна."""
    _resp_cache.clear()


@app.middleware("http")
async def cache_get_responses(request: Request, call_next):
    """
    Кеш готових відповідей на GET /api/*.

    Спершу ключ містив час зміни БД — здавалось найнадійнішим: бот зберіг файл,
    і кеш недійсний сам собою. Виміряли: **бот пише базу 26 разів на хвилину**,
    тобто кожні 2.3 секунди. Кеш був бездоганно правильний і майже ніколи не
    спрацьовував — будь-яке перемикання вкладок далі ніж за дві секунди
    поверталось до повного перерахунку.

    Тому чесний TTL і три способи його оминути, кожен на свою потребу:

    - **POST скидає все.** Людина натиснула перемикач — наступний екран
      малюється з нуля. Це головна причина, чому кеш узагалі був небезпечний
      («перемкнув, а не змінилось»), і вона закрита точно, а не таймером;
    - **`x-fresh` пропускає кеш.** Кнопку «оновити» людина тисне саме тоді,
      коли не вірить показаному. Віддати їй збережене було б знущанням;
    - **тридцять секунд.** Стільки застаріває фонова зміна від самого бота —
      прийшов новий учасник, порахувались колоди. Дані, які він оновлює,
      і так рахуються раз на дві хвилини.
    """
    path = request.url.path
    if path.startswith("/api/") and path != "/api/ping":
        _last_api_ts[0] = time.time()   # для прогріву журналу гонок
    if request.method != "GET" or not path.startswith("/api/") or path == "/api/ping":
        response = await call_next(request)
        # Будь-яка заявка на зміну знецінює кеш одразу, не чекаючи бота: інакше
        # екран після натискання перемальовується з того ж таки кешу.
        if request.method == "POST":
            _cache_drop_all()
        return response

    now = time.time()
    key = _cache_key(request)
    wants_fresh = request.headers.get("x-fresh") == "1"
    hit = _resp_cache.get(key)
    if hit and not wants_fresh and hit[0] > now:
        return Response(content=hit[2], status_code=hit[1], media_type=hit[3],
                        headers={"x-cache": "hit"})

    # «Оновити» — повз кеш відповідей І повз кеш запитів до гри.
    bypass = _clan_api.set_ttl_bypass(True) if wants_fresh else None
    started = time.monotonic()
    try:
        response = await call_next(request)
    finally:
        if bypass is not None:
            _clan_api.reset_ttl_bypass(bypass)
    # Скарги «застосунок гальмує» без цифри не розібрати: локально все швидко, а повільно буває
    # рівно там, де живі дані. У лог іде лише те, що вийшло за межу, тож у звичайний день тихо.
    spent = time.monotonic() - started
    if spent >= SLOW_API_SEC:
        logger.info("повільно: %s — %.1f с%s", path, spent, " (оновити)" if wants_fresh else "")
    if response.status_code != 200:
        return response
    body = b"".join([chunk async for chunk in response.body_iterator])
    if len(_resp_cache) >= RESP_CACHE_MAX:
        _cache_drop_all()
    _resp_cache[key] = (
        now + RESP_CACHE_TTL_SEC, response.status_code, body,
        response.media_type or "application/json",
    )
    return Response(content=body, status_code=response.status_code,
                    media_type=response.media_type or "application/json",
                    headers={"x-cache": "miss"})

# Знімки екрана для гайда. Єдине, що застосунок віддає файлами: сама сторінка
# йде через свій обробник (їй потрібен no-store), а картинки навпаки хай
# кешуються — вони змінюються лише разом із новим знімком.
GUIDE_DIR = STATIC_DIR / "guide"
GUIDE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/guide-img", StaticFiles(directory=GUIDE_DIR), name="guide-img")

# Значки самого застосунку (кубок Кланової війни). Лежать у репозиторії, а не
# качаються: це кілька кілобайт, які не змінюються ніколи, і залежати через них
# від чужого сервера на кожне відкриття шапки нема сенсу.
IMG_DIR = STATIC_DIR / "img"
IMG_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/img", StaticFiles(directory=IMG_DIR), name="img")

# Коли процес стартував і на якому коміті. Сторінка читається з диска щоразу,
# тож свіжий вигляд застосунку ще не означає, що перезапустився сам сервіс —
# а правки в Python доїжджають лише з перезапуском. Без цих двох полів
# перевірити деплой ззовні неможливо.
STARTED_AT = time.time()


def _running_revision():
    """Коміт, на якому запустився процес. Порожньо — якщо це не git-копія."""
    try:
        git = Path(__file__).resolve().parent.parent / ".git"
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref: "):
            head = (git / head[5:]).read_text(encoding="utf-8").strip()
        return head[:12]
    except Exception:  # noqa: BLE001 — діагностика не має валити застосунок
        return ""


REVISION = _running_revision()


# --- Прогрів журналу гонок (3А, 17.09.2026) -------------------------------------------------
# Заміряно на сервері: холодна «Гонка» — ~1 с на двох запитах до гри (currentriverrace 0.5 с,
# riverracelog 0.5 с), тепла — 0.03 с. Журнал гонок живе в кеші 5 хв, тож перше відкриття після
# паузи чекало на гру. Фоновий потік раз на 4.5 хв оновлює журнал кожного клану — але лише поки
# застосунком користувались останні 30 хв: вночі тягнути API гри нікому. currentriverrace не
# гріємо: у нього кеш 20 с, і прогрів означав би десятки запитів на хвилину.
WARM_EVERY_SEC = 270
WARM_IDLE_STOP_SEC = 1800
_last_api_ts = [0.0]


def _warm_race_logs_once(now=None):
    """Один прохід прогріву. Кількість оновлених кланів (0 — застосунком ніхто не користувався)."""
    now = now or time.time()
    if now - _last_api_ts[0] > WARM_IDLE_STOP_SEC:
        return 0
    done = 0
    token = _clan_api.set_ttl_bypass(True)
    try:
        for tag in list((db.get("clans") or {}).keys()):
            try:
                if _clan_api.api_request("riverracelog", params={"limit": 25}, clan_tag=tag) is not None:
                    done += 1
            except Exception as e:  # noqa: BLE001 — прогрів не вартий жодного збою
                logger.debug(f"warm riverracelog {tag}: {e}")
            try:
                _warm_training(tag)
            except Exception as e:  # noqa: BLE001
                logger.debug(f"warm training {tag}: {e}")
            try:
                _warm_rivals(tag)
            except Exception as e:  # noqa: BLE001
                logger.debug(f"warm rivals {tag}: {e}")
    finally:
        _clan_api.reset_ttl_bypass(token)
    return done


def _warm_training(tag):
    """«Чи зараз тренування» наперед (08.10.2026) — щоб «Профіль», «Гонка» й «Звіти» не рахували його ~1 с."""
    from clan_bot.dm_reminders import cw_is_training_now

    conf = (db.get("clans") or {}).get(tag)
    if not conf or conf.get("paused"):
        return
    value = cw_is_training_now(tag, conf)
    if value is not None:
        _training_cache[tag] = (time.monotonic() + TRAINING_TTL_SEC, value)


def _warm_rivals(tag):
    """
    Журнали чужих кланів групи гонки (08.10.2026: «Суперники» вперше ~0,9 с). Кеш суперників у cw_rivals живе
    годину, тож запит до гри тут — раз на годину на клан, решту проходів відповідає пам'ять.
    """
    from clan_bot.cw_rivals import _CW_RIVALS_HISTORY_LOG_LIMIT, _fetch_rival_log_items

    race = _clan_api.api_request("currentriverrace", clan_tag=tag) or {}
    for entry in race.get("clans") or []:
        other = normalize_tag((entry or {}).get("tag") or "")
        if other:                       # і свій клан: «Суперники» беруть журнали всієї п'ятірки
            _fetch_rival_log_items(other, _CW_RIVALS_HISTORY_LOG_LIMIT)


def _warm_loop():
    # Після старту (деплою) кеш порожній: «тренування чи ні» для всіх кланів рахуємо одразу, у фоні, — інакше
    # перший «Профіль» / «Гонка» кожного клану чекали б ~2 с (24.11.2026).
    for _tag, _conf in list((db.get("clans") or {}).items()):
        try:
            if _conf and not _conf.get("paused"):
                _is_training_cached(normalize_tag(_tag), _conf)
        except Exception as e:  # noqa: BLE001
            logger.debug(f"прогрів тренування {_tag}: {e}")
    while True:
        time.sleep(WARM_EVERY_SEC)
        try:
            n = _warm_race_logs_once()
            if n:
                logger.debug(f"прогрів журналу гонок: {n} кланів")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"прогрів журналу гонок: {e}")


# 📈 Активність (clan_bot/activity.py): застосунок пише свій файл, бот — свій.
try:
    from clan_bot import activity as _activity_boot

    _activity_boot.start("app")
except Exception as _e:  # noqa: BLE001
    logger.info(f"activity: {_e}")


# Локально API гри відповідає 403 (токен прив'язаний до IP сервера) — там не гріємо.
if not DEV_USER_ID:
    import threading as _threading

    _threading.Thread(target=_warm_loop, name="warm-race-logs", daemon=True).start()


def _verified_user_id(request: Request, init_data: str):
    # Кожен запит починається з перечитування БД: пише її бот, окремий процес,
    # і без цього застосунок до кінця свого життя показував би знімок, зроблений
    # на старті. Виклик дешевий — reload_db дивиться на час зміни файлу.
    reload_db()
    if DEV_USER_ID:
        return int(DEV_USER_ID)
    if not BOT_TOKEN:
        # Окреме повідомлення, бо це не зламаний підпис, а незаданий токен —
        # і симптом у застосунку однаковий. На цьому вже втратили вечір.
        raise HTTPException(status_code=500, detail="На сервері не заданий токен бота")
    if not init_data:
        raise HTTPException(status_code=401, detail="Немає initData")
    data = validate_init_data(init_data, BOT_TOKEN)
    if data is None:
        raise HTTPException(status_code=401, detail="Підпис Telegram не пройшов перевірку")
    user = data.get("user") or {}
    uid = user.get("id")
    if not uid:
        raise HTTPException(status_code=401, detail="Немає user у initData")
    try:
        from clan_bot import activity as _activity

        _activity.record("app", uid)
    except Exception:  # noqa: BLE001 — лічильник не має ламати вхід
        pass
    return uid


def _clan_conf_for_chat(chat_id: str):
    tag = (db.get("bot_instances") or {}).get(str(chat_id))
    if not tag:
        raise HTTPException(status_code=404, detail="Для цього чату не знайдено клану")
    conf = (db.get("clans") or {}).get(normalize_tag(tag))
    if not conf:
        raise HTTPException(status_code=404, detail="Конфіг клану не знайдено")
    return normalize_tag(tag), conf


def _admin_ctx(request: Request, chat_id: str):
    """Спільна перевірка: хто це і чи має він права в цьому чаті."""
    user_id = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    tag, conf = _clan_conf_for_chat(chat_id)
    # Права перевіряємо на боці API, а не лише ховаємо вкладки в інтерфейсі:
    # сховану вкладку видно будь-кому, хто відкриє devtools.
    #
    # Саме has_clan_chat_role, а не is_admin: другий наприкінці дивиться в
    # глобальні списки адмінів, і людина з них бачила дані всіх кланів бота,
    # навіть тих, де ніколи не була.
    if not has_clan_chat_role(user_id, int(chat_id)):
        raise HTTPException(status_code=403, detail="Немає прав адміна для цього чату")
    return user_id, tag, conf


def player_tag_in_clan(user_id, clan_tag):
    """
    Ігровий тег цієї людини в ЦЬОМУ клані, або None.

    Тільки за `telegram_user_id`. Не за @юзернеймом: його людина міняє
    будь-коли, а звільнений нік Telegram віддає комусь іншому — тобто на ньому
    не можна будувати доступ до даних, лише підпис.

    І тільки поки людина у складі (`in_clan`). Склад бот звіряє з грою кожні
    дві хвилини, тож вийшов із клану — доступ зникає сам, найпізніше за ці дві
    хвилини. Нічого відкликати руками не треба.
    """
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return None
    norm = normalize_tag(clan_tag)
    for ptag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan"):
            continue
        if p.get("telegram_user_id") != uid:
            continue
        if normalize_tag(p.get("clan_tag") or "") == norm:
            return normalize_tag(ptag)
    return None


def _view_ctx(request: Request, chat_id: str):
    """
    Хто дивиться: сорук чи звичайний гравець свого клану.

    Повертає (user_id, тег клану, конфіг, is_staff).

    Пускаємо двох різних людей в одні й ті самі екрани, і саме тому `is_staff`
    повертається ЗВІДСИ, а не вгадується деінде: від нього залежить, які поля
    зрізати з відповіді. Забути зрізати — означає віддати гравцю чужі причини
    пропуску, а це те, що людина писала боту особисто.

    Використовувати ЛИШЕ для читання. Кожен POST далі ходить через
    `_admin_ctx`; що жоден із них не переїхав сюди, стереже
    `tests/check_player_access.py`.
    """
    user_id = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    tag, conf = _clan_conf_for_chat(chat_id)
    if has_clan_chat_role(user_id, int(chat_id)):
        return user_id, tag, conf, True
    if player_tag_in_clan(user_id, tag):
        return user_id, tag, conf, False
    raise HTTPException(
        status_code=403,
        detail="Цей клан вам недоступний: ви не в його складі й не маєте ролі в чаті",
    )


def _view_or_guest(request: Request, chat_id: str):
    """
    Як `_view_ctx`, але без клану (`chat_id` порожній) пускає ГОСТЯ.

    Лише для екранів, де немає нічого кланового: світова мета колод, архів
    сезонів, свої картки. Гість — будь-який справжній користувач Telegram;
    повертає (user_id, "", {}, False).
    """
    if not str(chat_id or "").strip():
        uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
        return uid, "", {}, False
    return _view_ctx(request, chat_id)


_GUEST_LOOKUP = None
_GUEST_PROFILE = None


def _guest_limits():
    global _GUEST_LOOKUP, _GUEST_PROFILE
    if _GUEST_LOOKUP is None:
        from clan_bot import guest

        _GUEST_LOOKUP = guest.RateLimit(*guest.LOOKUP_LIMIT)
        _GUEST_PROFILE = guest.RateLimit(*guest.PROFILE_LIMIT)
    return _GUEST_LOOKUP, _GUEST_PROFILE


# Поля рядка складу, які бачить ЛИШЕ сорук.
#
# `excuse` — найважливіше: це текст, який людина написала боту особисто
# («лежу в лікарні»), і клану його знати не треба. Решта — службове:
# @юзернейм, чи бот може достукатись у приват, і чужі налаштування нагадувань.
STAFF_ONLY_ROSTER_FIELDS = ("tg", "dm", "dm_cw", "excuse")


def strip_for_player(rows, is_staff):
    """
    Зрізає соручі поля, коли дивиться гравець.

    Робимо це на СЕРВЕРІ, а не ховаємо у верстці: сховане у верстці видно
    кожному, хто відкриє devtools. На цьому в проєкті вже обпікались, коли
    вкладки ховались, а API віддавало все.

    Замість тексту причини лишаємо сам факт, що вона є: «у людини є причина» —
    не таємниця й пояснює нулі в колодах, а от що саме там написано — таємниця.
    """
    if is_staff:
        return rows
    out = []
    for r in rows:
        clean = {k: v for k, v in r.items() if k not in STAFF_ONLY_ROSTER_FIELDS}
        clean["has_excuse"] = bool(r.get("excuse"))
        out.append(clean)
    return out


# Сторінка і її відбиток — перечитуються, лише коли файл змінився (деплой).
_index_cache = {"mtime": None, "body": b"", "etag": ""}


def _index_page():
    import hashlib

    path = STATIC_DIR / "index.html"
    mtime = path.stat().st_mtime
    if _index_cache["mtime"] != mtime:
        raw = path.read_bytes()
        ver = hashlib.sha1(raw).hexdigest()[:20]
        # Сторінка знає свою версію (PAGE_VER) і звіряє з сервером (/api/ping → page): відкритий у
        # Telegram застосунок після деплою інакше жив зі старою сторінкою годинами (28.09.2026).
        body = raw.replace(b"__PAGE_VER__", ver.encode())
        _index_cache.update(mtime=mtime, body=body, etag='"' + ver + '"', ver=ver)
    return _index_cache["body"], _index_cache["etag"]


def _page_ver():
    try:
        _index_page()
    except OSError:
        return ""
    return _index_cache.get("ver") or ""


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    """
    Сторінка з ОБОВ'ЯЗКОВОЮ перевіркою версії (no-cache + ETag), а не no-store.

    Доти стояло no-store: Telegram і браузер тримали стару версію після
    оновлень, і це виглядало як «зміни не застосувались». Але no-store змушував
    качати всю сторінку (456 КБ, 115 КБ стиснено) при КОЖНОМУ відкритті. no-cache
    з відбитком так само питає сервер щоразу — стару версію показати не можна, —
    тільки відповідь «не змінилась» важить кілька байтів (304).

    nginx при стисненні робить відбиток «слабким» (W/"…"), тому порівнюємо без W/.
    """
    body, etag = _index_page()
    headers = {"Cache-Control": "no-cache, must-revalidate", "ETag": etag}
    sent = [x.strip().removeprefix("W/") for x in (request.headers.get("if-none-match") or "").split(",")]
    if etag in sent:
        return Response(status_code=304, headers=headers)
    return HTMLResponse(body, headers=headers)


@app.get("/favicon.ico")
def favicon():
    """Значка немає, а браузер питає щоразу — 404 лише засмічували лог nginx."""
    return Response(status_code=204, headers={"Cache-Control": "public, max-age=604800"})


from clan_bot import offsite as _offsite  # noqa: E402


@app.get("/api/ping")
def ping():
    return {
        "status": "ok",
        "dev_mode": bool(DEV_USER_ID),
        "revision": REVISION,
        "uptime_sec": int(time.time() - STARTED_AT),
        "token_configured": bool(BOT_TOKEN),
        # Скільки спроб запису в БД відхилив замок. Не нуль — означає, що якийсь
        # «читальний» шлях усередині пише; шкоди вже немає, але знати треба.
        "db_writes_blocked": read_only_blocked_count(),
        # Скільки секунд тому планувальник бота «дихав» (clan_bot/offsite.py). Стежить
        # за ним GitHub Actions: бот і застосунок — різні процеси, живий застосунок
        # ще не означає живого бота.
        "bot_heartbeat_age_sec": _offsite.heartbeat_age(),
        # Версія сторінки: застосунок, відкритий до деплою, бачить різницю й перезавантажується.
        "page": _page_ver(),
    }


@app.get("/api/me")
def whoami(request: Request):
    """
    Хто відкрив застосунок. Вкладку власника фронтенд показує лише за цим.

    І особиста мова — саме звідси, а не з памʼяті браузера. Доти вибір мови
    жив у localStorage, тобто був прив'язаний до ПРИСТРОЮ: та сама людина з
    телефона й з компʼютера бачила різне, а після чистки браузера — заново
    українську. Тепер він прив'язаний до людини й переживає і пристрій, і
    перевстановлення Telegram.
    """
    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    saved = (db.get("pm_ui_lang") or {}).get(str(uid))

    # Чи сорук у ТОМУ клані, з яким зараз відкритий застосунок. Питаємо саме
    # тут, бо `chat_id` застосунок додає до кожного запиту, а екран вибору
    # клану при поверненні не показується взагалі — клан пам'ятається. Без
    # цього гравець, який відкрив застосунок удруге, бачив би соручі вкладки
    # (а натиснувши, отримав би 403 — тобто «зламалось»).
    chat_id = request.query_params.get("chat_id")
    is_staff = None
    if chat_id:
        try:
            is_staff = bool(has_clan_chat_role(uid, int(chat_id)))
        except (TypeError, ValueError):
            is_staff = None

    from clan_bot.app_banner import active as _active_banner

    from clan_bot import guest as _guest

    return {
        "user_id": uid,
        # Гостьові акаунти (без прив'язки) і ім'я бота — для гостьового режиму.
        "guest_tags": _guest.get_tags(db, uid),
        "bot_username": _bot_username(),
        # Оголошення власника угорі застосунку (якщо є й не минуло).
        "banner": _active_banner(db.get("app_banner")),
        "is_owner": is_bot_owner(uid),
        "is_staff": is_staff,
        # Порожньо — людина ще не обирала; тоді застосунок іде за мовою клану,
        # як і раніше. Перший же дотик до перемикача це «залочує» за нею.
        "ui_lang": saved if saved in ("uk", "en") else "",
        # Де акаунт людини відносно відкритого клану (_home_hint) — смужка вгорі застосунку.
        "home": _home_hint(uid, chat_id, _acc_pref(request, uid)),
    }


def _home_hint(uid, chat_id, acc=""):
    """
    Смужка вгорі застосунку (27.09.2026). Застосунок пам'ятає останній клан, і після переходу гравця
    в інший клан відкривався на старому — «профіль бачить Clash Team, а склад — Glory».

    - `moved`  — прив'язаний акаунт зараз в іншому клані бота, ніж відкритий: запропонувати перейти;
    - `unlinked` — прив'язаного акаунта немає зовсім: запропонувати «🎮 Це я». Тег у Telegram для цього
      не потрібен — бот прив'язує за id людини, тож пропонуємо всім.
    None — усе гаразд або клану не видно.
    """
    accounts = _linked_accounts(uid)
    if not accounts:
        return {"kind": "unlinked"}
    instances = db.get("bot_instances") or {}
    current = normalize_tag(instances.get(str(chat_id)) or "") if chat_id else ""
    chosen = next((a for a in accounts if a["tag"] == acc), None)
    if not current or (chosen["clan_tag"] == current if chosen else any(a["clan_tag"] == current for a in accounts)):
        return None
    a = chosen or accounts[0]
    conf = (db.get("clans") or {}).get(a["clan_tag"]) or {}
    target = conf.get("main_chat_id") or next(
        (cid for cid, t in instances.items() if normalize_tag(t) == a["clan_tag"]), None)
    if not target:
        return None
    return {"kind": "moved", "name": a["name"], "clan_name": a["clan_name"], "chat_id": str(target)}


@app.post("/api/ui_lang")
async def set_ui_lang(request: Request):
    """
    Особиста мова. Пише бот із черги — застосунок у БД не пише.

    Прав тут не питаємо, окрім самого підпису Telegram: людина міняє мову СОБІ,
    і ролі в чаті до цього стосунку не мають. Саме тому окремо від `_admin_ctx`
    — вкладка налаштувань відкрита не всім, а мова потрібна кожному.
    """
    body = await request.json()
    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    lang = body.get("lang")
    if lang not in ("uk", "en"):
        raise HTTPException(status_code=400, detail="Невідома мова")
    miniapp_queue.enqueue("ui_lang_set", {"user_id": int(uid), "lang": lang})
    return {"ok": True, "queued": True}


@app.post("/api/deck_fav")
async def set_deck_fav(request: Request):
    """
    Обрані колоди й набори. Пише бот із черги — застосунок у файли не пише.

    Як і мова, це особисте: людина міняє СВОЇ обрані, тож перевіряємо лише
    підпис Telegram. Розмір обмежений стелею на людину (60 колод, 20 наборів).
    """
    from clan_bot.deck_favorites import check_request

    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 8000:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    req = check_request(body)
    if req is None:
        raise HTTPException(status_code=400, detail="Бита заявка")
    miniapp_queue.enqueue("deck_fav", dict(req, user_id=int(uid)))
    return {"ok": True, "queued": True}


@app.get("/api/clan_badge")
def clan_badge(chat_id: str, request: Request):
    """
    Готова адреса емблеми клану — разом із рамкою.

    Лігу вибирає сервер, а не сторінка: межі ліг (0 / 600 / 1500 / 3000
    трофеїв війни) — це знання про гру, і жити воно має там само, де решта
    такого знання. Сторінці лишається намалювати те, що прийшло.

    Розділено надвоє навмисно: тег клану — дані клану, їх питає лише той, хто
    має роль у чаті. А от картинка за номером нічого про клан не каже — і
    добре, бо `<img>` заголовка Telegram із підписом не носить.
    """
    _uid, tag, _conf = _admin_ctx(request, chat_id)
    head = _clan_head(tag)
    return {"url": head["badge"], "war_trophies": head["war_trophies"], "glow": head.get("glow") or []}


@app.get("/badge/{tier}/{badge_id}.png")
def badge_image_tier(tier: str, badge_id: int):
    """Емблема в рамці своєї ліги війни."""
    if tier not in TIER_NAMES:
        raise HTTPException(status_code=404, detail="Невідома ліга")
    return _badge_response(badge_id, tier)


@app.get("/badge/{badge_id}.png")
def badge_image(badge_id: int):
    """Емблема без вказаної ліги — золота рамка, як у грі за замовчуванням."""
    return _badge_response(badge_id, "gold")


def _badge_response(badge_id: int, tier: str):
    data = badge_png(badge_id, tier=tier)
    if not data:
        raise HTTPException(status_code=404, detail="Емблему не знайдено")
    # Емблема клану не змінюється місяцями, а сторінку відкривають десятки
    # разів на день — хай лежить у браузері тиждень.
    return Response(
        content=data,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=604800"},
    )


@app.get("/api/guide")
def guide(request: Request, lang: str = "uk"):
    """
    Гайд «від А до Я».

    Єдиний екран, який не питає про клан: його читають саме тоді, коли клану ще
    немає — людина щойно поставила бота й не знає, з чого почати. Тому перевірка
    тут лише одна, що це справді користувач Telegram, а не роль у чаті.
    """
    _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    return {"sections": guide_for(lang)}


# Скільки всього часу згодні витратити на герби у списку кланів. Кожен герб —
# це запит до API гри (відповідь кешується на п'ять хвилин), і поки він швидкий,
# бюджету вистачає на всі. А коли API пригальмує, кланів вісім і кожен із
# трьома спробами — екран вибору перетворився б на хвилину очікування. Герб
# цього не вартий: без нього рядок лишається рядком.
BADGE_BUDGET_SEC = 2.5


def _clan_head(tag):
    """
    Те, що показуємо поруч із назвою клану: герб і трофеї війни.

    **Спершу дивимось у базу.** Бот кладе туди емблему й кубки щоразу, коли й
    так питає API гри (`_remember_clan_head`), — а питає він регулярно. Доти
    застосунок ходив у API сам, по клану за раз: шість кланів = 3 секунди на
    кожне відкриття екрана вибору, бо кеш API живе 5 хвилин, а застосунок
    відкривають раз на годину. Через це ж частина кланів лишалась без емблеми:
    спрацьовувала стеля BADGE_BUDGET_SEC.

    Свіжість тут не критична: емблему міняють раз на роки, кубки — раз на
    тиждень. Прострочене за півдня — питаємо API, як і раніше.
    """
    conf = (db.get("clans") or {}).get(normalize_tag(tag)) or {}
    head = conf.get("head") or {}
    if head.get("ts") and time.time() - float(head["ts"]) < CLAN_HEAD_FRESH_SEC:
        badge_id = int(head.get("badge_id") or 0)
        trophies = int(head.get("war_trophies") or 0)
        return {
            "badge": f"/badge/{tier_for({'clanWarTrophies': trophies})}/{badge_id}.png"
                     if badge_id else "",
            "war_trophies": trophies,
            "glow": list(TIER_GLOW[tier_for({"clanWarTrophies": trophies})]),
        }
    try:
        info = clan_info_request(tag) or {}
    except Exception as e:  # noqa: BLE001 — не варте того, щоб валити екран
        logger.debug(f"_clan_head {tag}: {e}")
        return {"badge": "", "war_trophies": 0, "glow": []}
    badge_id = info.get("badgeId")
    try:
        trophies = int(info.get("clanWarTrophies") or 0)
    except (TypeError, ValueError):
        trophies = 0
    return {
        "badge": f"/badge/{tier_for(info)}/{int(badge_id)}.png" if badge_id else "",
        "war_trophies": trophies,
        "glow": list(TIER_GLOW[tier_for(info)]),
    }


def _is_alliance_owner(uid, rec):
    """
    Хто може міняти альянс: його власники й власник бота.

    НЕ глобальні адміни: саме на них уже обпеклись, коли одна роль відкривала
    дані всіх кланів. Права на альянс — явний список у самому альянсі.
    """
    try:
        if is_bot_owner(uid):
            return True
    except (TypeError, ValueError):
        pass
    owners = (rec or {}).get("owners") or []
    return any(str(uid) == str(o) for o in owners)


def _my_clan_tags(uid):
    """Клани, у чиїх чатах у цієї людини є роль."""
    instances = db.get("bot_instances") or {}
    out = set()
    for cid, t in instances.items():
        try:
            if has_clan_chat_role(uid, int(cid)):
                out.add(normalize_tag(t))
        except (TypeError, ValueError):
            continue
    return out


def _addable_clans(uid):
    """Свої клани, які ще ні в якому альянсі."""
    out = []
    for tag in sorted(_my_clan_tags(uid)):
        conf = (db.get("clans") or {}).get(tag)
        if not conf:
            continue
        aid, _ = alliance_for_clan(tag)
        if aid:
            continue
        out.append({"tag": tag, "name": conf.get("name") or tag})
    return out


def _alliance_ctx(request: Request, body):
    """Хто це, який альянс, і чи має він право його міняти."""
    uid, tag, _conf = _admin_ctx(request, body.get("chat_id"))
    aid, rec = alliance_for_clan(tag)
    if not aid:
        raise HTTPException(status_code=404, detail="Цей клан не в альянсі")
    if not _is_alliance_owner(uid, rec):
        raise HTTPException(status_code=403, detail="Міняти альянс може лише його власник")
    return uid, aid, rec


@app.post("/api/alliance/move")
async def alliance_move(request: Request):
    """Перенести клан на іншу сходинку: нарівні / вище / нижче за опорний клан."""
    body = await request.json()
    _uid, aid, _rec = _alliance_ctx(request, body)
    mode = body.get("mode")
    if mode not in ("join", "above", "below"):
        raise HTTPException(status_code=400, detail="Невідомий спосіб перенесення")
    miniapp_queue.enqueue("alliance_move", {
        "alliance_id": aid,
        "clan_tag": normalize_tag(body.get("clan_tag") or ""),
        "anchor_tag": normalize_tag(body.get("anchor_tag") or ""),
        "mode": mode,
    })
    return {"ok": True, "queued": True}


@app.post("/api/alliance/rename")
async def alliance_rename(request: Request):
    body = await request.json()
    _uid, aid, _rec = _alliance_ctx(request, body)
    name = str(body.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Назва порожня")
    if len(name) > miniapp_queue.ALLIANCE_NAME_MAX:
        raise HTTPException(
            status_code=400,
            detail=f"Назва довша за {miniapp_queue.ALLIANCE_NAME_MAX} символів",
        )
    miniapp_queue.enqueue("alliance_rename", {"alliance_id": aid, "name": name})
    return {"ok": True, "queued": True}


@app.post("/api/alliance/remove")
async def alliance_remove(request: Request):
    """Прибрати клан з альянсу. Лишиться менше двох — альянс розпуститься."""
    body = await request.json()
    _uid, aid, _rec = _alliance_ctx(request, body)
    miniapp_queue.enqueue("alliance_remove_clan", {
        "alliance_id": aid,
        "clan_tag": normalize_tag(body.get("clan_tag") or ""),
    })
    return {"ok": True, "queued": True}


@app.post("/api/alliance/add")
async def alliance_add(request: Request):
    """
    Додати СВІЙ клан в альянс.

    Саме свій: додати чужий по тегу не можна навіть власнику альянсу. Тег
    клану публічний, і згоду за його керівника ніхто дати не може — для чужих
    кланів буде запрошення.
    """
    body = await request.json()
    uid, aid, _rec = _alliance_ctx(request, body)
    tag = normalize_tag(body.get("clan_tag") or "")
    if tag not in _my_clan_tags(uid):
        raise HTTPException(status_code=403, detail="У вас немає ролі в чаті цього клану")
    miniapp_queue.enqueue("alliance_add_clan", {"alliance_id": aid, "clan_tag": tag})
    return {"ok": True, "queued": True}


# ------------------------------------------------- Запрошення в альянс

_BOT_USERNAME = {"value": "", "at": 0.0}
BOT_USERNAME_TTL_SEC = 3600.0


def _bot_username():
    """
    Ім'я бота для посилання-запрошення (і гостьового режиму).

    Питаємо в Telegram, а не тримаємо в налаштуваннях: ім'я міняють у BotFather,
    і зашите в конфіг воно одного дня почало б вести в нікуди — а помітили б це
    тільки з боку того, кого запросили. Кешуємо на годину.
    """
    now = time.time()
    if _BOT_USERNAME["value"] and now - _BOT_USERNAME["at"] < BOT_USERNAME_TTL_SEC:
        return _BOT_USERNAME["value"]
    if not BOT_TOKEN:
        return ""
    try:
        r = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=5)
        name = ((r.json() or {}).get("result") or {}).get("username") or ""
    except Exception as e:  # noqa: BLE001 — без імені просто не буде посилання
        logger.warning("getMe для посилання-запрошення: %s", e)
        return _BOT_USERNAME["value"]
    if name:
        _BOT_USERNAME.update(value=name, at=now)
    return name


def _invite_link(code):
    user = _bot_username()
    return f"https://t.me/{user}?start={alliance_invites.START_PREFIX}{code}" if user else ""


@app.post("/api/alliance/invite")
async def alliance_invite_create(request: Request):
    """
    Створити запрошення й ОДРАЗУ віддати посилання.

    Код вигадуємо тут, на сервері застосунку (secrets, не випадкове число з
    браузера), і кладемо в чергу разом із заявкою. Так посилання є на екрані
    миттєво, а не за дві секунди, коли бот розбере чергу. Записує його все одно
    бот — правило «пише лише бот» не порушується, — і він же має право
    відмовити: усі перевірки повторюються в alliance_invites.create.
    """
    body = await request.json()
    uid, aid, rec = _alliance_ctx(request, body)

    # Стелю дивимось і тут: інакше людина отримала б красиве посилання, яке за
    # дві секунди тихо не спрацює.
    active = alliance_invites.active_for_alliance(aid)
    if len(active) >= alliance_invites.MAX_ACTIVE_INVITES:
        raise HTTPException(
            status_code=400,
            detail=f"Уже {alliance_invites.MAX_ACTIVE_INVITES} чинних запрошень — "
                   "спершу відклич зайві",
        )
    if len(ladder_for_alliance(aid)) >= MAX_ALLIANCE_CLANS:
        raise HTTPException(
            status_code=400,
            detail=f"В альянсі вже {MAX_ALLIANCE_CLANS} кланів — це стеля",
        )
    if not _bot_username():
        raise HTTPException(status_code=503,
                            detail="Не вдалось дізнатись ім'я бота — спробуй ще раз")

    code = alliance_invites.new_code()
    miniapp_queue.enqueue("alliance_invite_create", {
        "alliance_id": aid, "code": code, "created_by": int(uid),
    })
    return {
        "ok": True,
        "code": code,
        "link": _invite_link(code),
        "expires_at": time.time() + alliance_invites.INVITE_TTL_SEC,
    }


@app.post("/api/alliance/invite/revoke")
async def alliance_invite_revoke(request: Request):
    body = await request.json()
    uid, _aid, _rec = _alliance_ctx(request, body)
    code = str(body.get("code") or "").strip()
    if not code:
        raise HTTPException(status_code=400, detail="Не вказано запрошення")
    miniapp_queue.enqueue("alliance_invite_revoke", {"code": code, "by": int(uid)})
    return {"ok": True, "queued": True}


def _roster_size(tag):
    return sum(
        1 for p in (db.get("players") or {}).values()
        if p and p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") == tag
    )


@app.get("/api/alliance")
def get_alliance(chat_id: str, request: Request):
    """
    Альянс очима цього клану: сходинки згори вниз, рівні клани разом.

    Показуємо від найсильнішого до найслабшого — так люди про сходинки й
    думають. Усередині зберігається зворотний порядок (від слабшого), бо на
    ньому тримається ротація; перевертаємо саме тут, у показі.

    Рівні клани (однаковий `group`) віддаються ОДНІЄЮ групою, а не сусідніми
    рядками. Інакше «рівні» на екрані виглядають як «один над одним», а це
    зовсім різні речі: між рівними ротації немає.
    """
    _uid, tag, conf = _admin_ctx(request, chat_id)
    aid, rec = alliance_for_clan(tag)
    if not aid:
        return {"exists": False, "my_clan": tag,
                "module_on": is_module_enabled(conf, "alliance")}

    deadline = time.monotonic() + BADGE_BUDGET_SEC
    tiers = ladder_for_alliance(aid)
    groups = []
    for tier in reversed(tiers):
        clan_tag = normalize_tag(tier.get("tag"))
        clan_conf = (db.get("clans") or {}).get(clan_tag) or {}
        head = (_clan_head(clan_tag) if time.monotonic() < deadline
                else {"badge": "", "war_trophies": 0})
        row = {
            "tag": clan_tag,
            "name": clan_conf.get("name") or tier.get("name") or f"#{clan_tag}",
            "roster": _roster_size(clan_tag),
            "skip_cw": bool(tier.get("skip_cw")),
            "is_mine": clan_tag == tag,
            "connected": clan_tag in (db.get("clans") or {}),
            "badge": head["badge"],
            "war_trophies": head["war_trophies"],
        }
        step = tier.get("group", 0)
        if groups and groups[-1]["step"] == step:
            groups[-1]["clans"].append(row)
        else:
            groups.append({"step": step, "clans": [row]})

    return {
        "exists": True,
        "id": aid,
        "name": rec.get("name") or aid,
        "my_clan": tag,
        "clans_total": len(tiers),
        "groups": groups,
        "module_on": is_module_enabled(conf, "alliance"),
        "lang": conf.get("language") or "uk",
        "can_edit": _is_alliance_owner(_uid, rec),
        # Клани, які ця людина може додати: свої (є роль у чаті) і ще ні в
        # якому альянсі. Чужий клан сюди не потрапляє — для нього буде
        # запрошення, і згоду дасть його ж керівник.
        "can_add": _addable_clans(_uid),
        # Чинні запрошення бачить лише власник: це ключі від його альянсу, і
        # список "скільки їх зараз гуляє" — половина сенсу відкликання.
        "invites": ([
            dict(i, link=_invite_link(i["code"]))
            for i in alliance_invites.active_for_alliance(aid)
        ] if _is_alliance_owner(_uid, rec) else []),
    }


@app.get("/api/my_clans")
def my_clans(request: Request):
    """
    Клани, доступні цьому користувачеві.

    Потрібно, коли застосунок відкривають кнопкою меню або з приватного чату:
    там немає chat_id, і без вибору клану застосунок упирався б у глухий кут.
    Права перевіряємо по КОЖНОМУ прив'язаному чату клану — сорук може мати їх
    у чаті соруків, але не в основному.
    """
    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    is_owner = is_bot_owner(uid)
    instances = db.get("bot_instances") or {}
    deadline = time.monotonic() + BADGE_BUDGET_SEC
    out = []
    for tag, conf in (db.get("clans") or {}).items():
        tag = normalize_tag(tag)
        chats = [cid for cid, t in instances.items() if normalize_tag(t) == tag]
        # Порядок важливий: віддаємо той чат, у якому в людини реально є права,
        # бо саме від нього залежать перевірки в решті ендпоїнтів.
        allowed = None
        for cid in chats:
            try:
                if has_clan_chat_role(uid, int(cid)):
                    allowed = cid
                    break
            except (TypeError, ValueError):
                continue
        is_staff = allowed is not None
        if not allowed:
            # Ролі в чаті немає — але, можливо, людина просто грає в цьому
            # клані. Тоді її теж пускаємо, лише на читання (див. `_view_ctx`).
            # Чат беремо будь-який прив'язаний: він тут потрібен не для прав, а
            # щоб решта запитів знала, про який клан ідеться.
            if chats and player_tag_in_clan(uid, tag):
                allowed = chats[0]
        if not allowed:
            continue
        roster = sum(
            1 for p in (db.get("players") or {}).values()
            if p and p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") == tag
        )
        out.append({
            "tag": tag,
            "name": conf.get("name") or tag,
            "chat_id": allowed,
            "roster": roster,
            # Від цього залежить, які вкладки малювати. Ховання вкладок — це
            # зручність, а не захист: сам доступ стереже API, яке відмовить
            # гравцю на будь-якому налаштуванні.
            "is_staff": is_staff,
            # Герб і трофеї роблять список упізнаваним з першого погляду —
            # але не ціною того, щоб екран не відкрився зовсім.
            **(_clan_head(tag) if time.monotonic() < deadline
               else {"badge": "", "war_trophies": 0}),
        })
    out.sort(key=lambda c: -c["roster"])
    return {"is_owner": is_owner, "clans": out, "groups": _group_by_alliance(out)}


def _group_by_alliance(clans):
    """
    Розкладає доступні клани по альянсах — у тому ж порядку, що й екран альянсу.

    Екран вибору клану — перше, що бачить людина, і плаский список за кількістю
    в складі не каже про структуру нічого. Тут вона видна одразу: альянс своїм
    блоком, сходинки згори вниз, рівні клани разом.

    Показуємо ЛИШЕ доступні клани: це екран «куди зайти», і клан, у який людина
    зайти не може, тут лише плутав би. Тому блок альянсу може бути неповним.
    """
    by_tag = {c["tag"]: c for c in clans}
    used = set()
    groups = []

    # Спершу альянси — кожен своїм блоком, у порядку сходинок згори вниз.
    seen_alliances = []
    for c in clans:
        aid, rec = alliance_for_clan(c["tag"])
        if aid and aid not in [a for a, _ in seen_alliances]:
            seen_alliances.append((aid, rec))

    for aid, rec in seen_alliances:
        steps = []
        for tier in reversed(ladder_for_alliance(aid)):
            tag = normalize_tag(tier.get("tag"))
            row = by_tag.get(tag)
            if not row:
                continue          # цей клан людині недоступний
            used.add(tag)
            step = tier.get("group", 0)
            if steps and steps[-1]["step"] == step:
                steps[-1]["clans"].append(row)
            else:
                steps.append({"step": step, "clans": [row]})
        if steps:
            groups.append({
                "alliance_id": aid,
                "name": (rec or {}).get("name") or aid,
                "steps": steps,
            })

    # Далі — клани поза будь-яким альянсом, одним блоком без сходинок.
    loners = [c for c in clans if c["tag"] not in used]
    if loners:
        groups.append({
            "alliance_id": None,
            "name": "",
            "steps": [{"step": 0, "clans": loners}],
        })
    return groups


# ------------------------------------------------------------ панель власника


def _owner_ctx(request: Request):
    """
    Тільки власник бота. Перевірка на боці API обов'язкова: сховати вкладку в
    інтерфейсі недостатньо — її видно кожному, хто відкриє devtools.
    """
    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    if not is_bot_owner(uid):
        raise HTTPException(status_code=403, detail="Лише власник бота")
    return uid


def _dm_coverage(clan_tag):
    """Скільки гравців клану бот реально дістає в особисті."""
    unre = db.get("dm_unreachable") or {}
    out = {"roster": 0, "linked": 0, "reachable": 0, "no_dialog": 0, "blocked": 0, "none": 0}
    for p in (db.get("players") or {}).values():
        if not p or not p.get("in_clan"):
            continue
        if normalize_tag(p.get("clan_tag") or "") != clan_tag:
            continue
        out["roster"] += 1
        uid = p.get("telegram_user_id")
        if not uid:
            out["none"] += 1
            continue
        out["linked"] += 1
        reason = (unre.get(str(uid)) or {}).get("reason")
        if reason == "blocked":
            out["blocked"] += 1
        elif reason:
            out["no_dialog"] += 1
        else:
            out["reachable"] += 1
    return out


@app.post("/api/owner/banner")
async def owner_banner(request: Request):
    """
    Банер угорі застосунку. Лише власник; пише бот із черги.

    Перевірку тексту й терміну робимо й тут: людина має одразу побачити «надто
    довго», а не дізнатись згодом, що бот мовчки відхилив заявку.
    """
    _owner_ctx(request)
    from clan_bot.app_banner import validate

    raw = await request.body()
    if len(raw) > 4000:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    if body.get("clear"):
        miniapp_queue.enqueue("banner_set", {"clear": True})
        return {"ok": True, "queued": True}
    rec, err = validate(body)
    if err:
        raise HTTPException(status_code=400, detail=err)
    miniapp_queue.enqueue("banner_set", rec)
    return {"ok": True, "queued": True, "banner": rec}


@app.post("/api/owner/announce")
async def owner_announce(request: Request):
    """
    Оголошення від імені бота. Лише власник; розсилає бот із черги.

    Попередній перегляд і підтвердження — у застосунку; тут та сама перевірка
    тексту й цілей, щоб одразу сказати «порожньо», а не дізнатись згодом, що бот
    мовчки відхилив.
    """
    _owner_ctx(request)
    from clan_bot.announce import validate

    raw = await request.body()
    if len(raw) > 12000:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    req, err = validate(body)
    if err:
        raise HTTPException(status_code=400, detail=err)
    miniapp_queue.enqueue("announce_send", req)
    return {"ok": True, "queued": True}


@app.post("/api/owner/announce/photo")
async def owner_announce_photo(request: Request):
    """Картинка для оголошення: тіло запиту — сам файл. Повертає токен."""
    _owner_ctx(request)
    from clan_bot.announce import PHOTO_MAX_BYTES, save_photo

    raw = await request.body()
    if len(raw) > PHOTO_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Картинка більша за 8 МБ")
    token, err = save_photo(raw)
    if err:
        raise HTTPException(status_code=400, detail=err)
    return {"ok": True, "photo": token}


@app.get("/api/owner/announce/audience")
def owner_announce_audience(request: Request, clans: str = ""):
    """Скільки адресатів у кожної цілі для обраних кланів (порожньо — усі)."""
    _owner_ctx(request)
    from clan_bot.announce import audience

    tags = [t for t in clans.split(",") if t.strip()]
    return audience(db, tags)


@app.get("/api/owner/overview")
def owner_overview(request: Request):
    """Усе про бота одним запитом: клани, охоплення, здоров'я, розмір даних."""
    _owner_ctx(request)
    from clan_bot.app_banner import active as _active_banner
    from clan_bot.announce import audience as _announce_audience
    from clan_bot.cw_week_archive import cw_week_archive_rows, cw_week_archive_stats

    clans_cfg = db.get("clans") or {}
    instances = db.get("bot_instances") or {}
    prefs = db.get("dm_prefs") or {}
    prefs_uids = set(prefs.keys())

    clans = []
    for tag, conf in clans_cfg.items():
        tag = normalize_tag(tag)
        cov = _dm_coverage(tag)
        with_prefs = sum(
            1
            for p in (db.get("players") or {}).values()
            if p
            and p.get("in_clan")
            and normalize_tag(p.get("clan_tag") or "") == tag
            and str(p.get("telegram_user_id") or "") in prefs_uids
        )
        clans.append(
            {
                "tag": tag,
                "name": conf.get("name") or tag,
                "chats": sum(1 for t in instances.values() if normalize_tag(t) == tag),
                "coverage": cov,
                "with_prefs": with_prefs,
                "members_sync_ts": conf.get("members_sync_last_ok_ts"),
                "cw_stats_ts": conf.get("cw_stats_last_ok_ts"),
                # 💤 сплячі клани (clan_bot/clan_sleep.py): пауза (своя чи авто) і попередження
                "paused": conf.get("paused"),
                "sleep_warn_ts": conf.get("sleep_warn_ts"),
                "modules_off": [
                    m["id"] for m in MODULES if not is_module_enabled(conf, m["id"])
                ],
                "weeks": len(cw_week_archive_rows(tag)),
                "stats4": cw_week_archive_stats(tag, weeks=4),
                "connected_ts": conf.get("connected_ts"),
            }
        )
    clans.sort(key=lambda c: -c["coverage"]["roster"])

    players = db.get("players") or {}
    known = {normalize_tag(t) for t in clans_cfg}
    orphans = sum(
        1 for p in players.values()
        if p and normalize_tag(p.get("clan_tag") or "") not in known
    )
    try:
        size = os.path.getsize(DB_FILE)
    except OSError:
        size = 0

    from clan_bot import growth as _growth

    return {
        "clans": clans,
        "attention": _owner_attention(clans_cfg),
        "activity": _owner_activity(),
        "channel": _owner_channel(),
        "channel_stats": _owner_channel_stats(),
        "roles": _owner_roles(),
        # Воронка й живі клани (clan_bot/growth.py).
        "growth": _growth.summary(db, _growth.read_events(), OWNER_ID),
        "health": db.get("clash_api_health") or {},
        "banner": _active_banner(db.get("app_banner")),
        # Видалені клани, які ще можна повернути (7 днів).
        "trash": clan_trash.list_trash(db),
        # Скільки адресатів у кожної цілі оголошення й останні розсилки.
        "announce": {"audience": _announce_audience(db),
                     "log": list(reversed((db.get("announce_log") or [])[-5:]))},
        "data": {
            "players": len(players),
            "in_clan": sum(1 for p in players.values() if p and p.get("in_clan")),
            "orphans": orphans,
            "events": len(archive_store.member_events()),
            "chats": len(instances),
            "db_bytes": size,
            "prefs": len(prefs),
        },
    }


# --- Панель власника 2.0 (24.11.2026): «Потребує уваги», активність, ролі, розклад каналу -----------------

ROLES_CROWD = 15        # стільки ролей в одному чаті — майже напевно імпорт усіх адмінів Telegram-групи


def _owner_attention(clans_cfg):
    """Що зламано просто зараз — по кланах, найгірше вгорі. Кожен пункт веде в картку клану."""
    import time as _t

    from clan_bot import clan_sleep

    now = _t.time()
    out = []
    deadline = _t.monotonic() + CHAT_INFO_BUDGET_SEC
    stale_cw = db.get("cw_stale_state") or {}
    admins = db.get("chat_admins") or {}
    for tag, conf in clans_cfg.items():
        if not conf:
            continue
        norm, name = normalize_tag(tag), conf.get("name") or tag

        def add(sev, text):
            out.append({"sev": sev, "tag": norm, "name": name, "text": text})

        p = conf.get("paused") or {}
        if p:
            add(1, ("💤 авто-пауза" if p.get("auto") else "⏸ на паузі") + f" {int((now - p.get('ts', now)) // 86400)} дн.")
        elif conf.get("sleep_warn_ts"):
            add(1, "⚠️ попереджено про паузу — 30+ днів без активності")
        for key, label in (("main_chat_id", "в основному чаті"), ("log_chat_id", "у чаті соруків"),
                           ("reception_chat_id", "у приймальні")):
            cid = conf.get(key)
            if not cid or (key != "main_chat_id" and str(cid) == str(conf.get("main_chat_id"))):
                continue
            info = _chat_info(cid) if _t.monotonic() < deadline else None
            if info and info.get("status") in ("gone", "kicked"):
                add(3 if key == "main_chat_id" else 2,
                    f"🚫 бота немає {label} — " + ("вигнали" if info["status"] == "kicked" else "чат зник"))
        if not p:
            sync = int(conf.get("members_sync_last_ok_ts") or 0)
            if sync and now - sync > 86400:
                add(2, f"🔄 склад не синхронізувався {int((now - sync) // 3600)} год")
            st = stale_cw.get(norm) or {}
            ok = int(conf.get("cw_stats_last_ok_ts") or 0)
            if st.get("battle_since") and not st.get("training") and ok < st["battle_since"] \
                    and now - st["battle_since"] > 20 * 3600:
                add(2, "📊 /cw_stats не вдавався з початку КВ")
        crowd = max((len((admins.get(str(conf.get(k))) or {}).get("admin") or [])
                     for k in ("main_chat_id", "log_chat_id") if conf.get(k)), default=0)
        if crowd > ROLES_CROWD:
            add(1, f"👥 {crowd} адмінів в одному чаті — схоже на старий імпорт адмінів Telegram")
    return sorted(out, key=lambda x: (-x["sev"], x["name"]))


def _owner_activity():
    try:
        from clan_bot import activity

        return activity.summary()
    except Exception as e:  # noqa: BLE001
        logger.info(f"owner activity: {e}")
        return None


def _owner_channel():
    """Заплановані пости каналу — що й коли вийде."""
    from clan_bot import news_channel as nc

    sch = ((db.get("news_channel") or {}).get("scheduled") or {})
    return [{"id": did, "title": nc._title(d.get("text") or ""), "at": int(d.get("at") or 0),
             "when": nc.when_text(d.get("at") or 0), "kind": d.get("kind") or ""}
            for did, d in sorted(sch.items(), key=lambda kv: kv[1].get("at", 0))]


def _owner_channel_stats():
    try:
        from clan_bot import channel_stats

        return channel_stats.summary(db)
    except Exception as e:  # noqa: BLE001
        logger.info(f"owner channel stats: {e}")
        return None


def _owner_roles():
    """Скільки людей має ролі в боті: усього, власники+супер, і скільки з «натовпів» (імпорт адмінів групи)."""
    admins = db.get("chat_admins") or {}
    every, top, crowd = set(), set(), set()
    for _cid, r in admins.items():
        users = {int(u) for k in ("owner", "super", "admin") for u in (r.get(k) or [])}
        every |= users
        top |= {int(u) for k in ("owner", "super") for u in (r.get(k) or [])}
        if len(r.get("admin") or []) > ROLES_CROWD:
            crowd |= {int(u) for u in (r.get("admin") or [])}
    return {"all": len(every), "top": len(top), "crowd": len(crowd - top)}


@app.post("/api/owner/clan/pause")
async def owner_clan_pause(request: Request):
    """⏸ / ▶️ клан із картки клану. Пише бот (`owner_clan_pause`) і повідомляє соруків, як і з /owner_clans."""
    uid = _owner_ctx(request)
    from clan_bot import clan_pause

    body = await request.json()
    norm = normalize_tag(body.get("tag") or "")
    if norm not in (db.get("clans") or {}):
        raise HTTPException(status_code=404, detail="Клан не знайдено")
    on = bool(body.get("on"))
    reason = str(body.get("reason") or "other")
    if on and reason not in clan_pause.REASONS:
        raise HTTPException(status_code=400, detail="Невідома причина")
    miniapp_queue.enqueue("owner_clan_pause", {"user_id": int(uid), "tag": norm, "on": on, "reason": reason})
    return {"ok": True, "queued": True}


@app.post("/api/owner/channel/preview")
async def owner_channel_preview(request: Request):
    """👁 Запланований пост — у приват власнику таким, яким вийде (шле бот: `channel_preview`)."""
    uid = _owner_ctx(request)
    body = await request.json()
    did = str(body.get("id") or "")
    if did not in ((db.get("news_channel") or {}).get("scheduled") or {}):
        raise HTTPException(status_code=404, detail="Цей пост уже вийшов або скасований")
    miniapp_queue.enqueue("channel_preview", {"id": did, "user_id": int(uid)})
    return {"ok": True, "queued": True}


@app.post("/api/owner/channel/unsched")
async def owner_channel_unsched(request: Request):
    """✖️ Скасувати запланований пост каналу. Пише бот (`channel_unsched`)."""
    _owner_ctx(request)
    body = await request.json()
    did = str(body.get("id") or "")
    if did not in ((db.get("news_channel") or {}).get("scheduled") or {}):
        raise HTTPException(status_code=404, detail="Цей пост уже вийшов або скасований")
    miniapp_queue.enqueue("channel_unsched", {"id": did})
    return {"ok": True, "queued": True}


# --- Люди в Панелі власника (24.11.2026) ------------------------------------------------------------------
# «💬 Написати» посиланням tg://user?id= у вебв'ю Telegram не відкривається — тому ім'я й @нік беремо в
# Telegram (getChat за id людини працює, бо людина писала боту), з ніком ведемо на t.me/<нік>, без ніка —
# бот кидає власнику в приват згадку людини, і вже з неї Telegram відкриває чат.

def _tg_person(uid):
    info = _chat_info(uid) or {}
    try:
        uid = int(uid)
    except (TypeError, ValueError):
        return None
    name = info.get("title") or ""
    if not name:
        rev = {v: k for k, v in (db.get("users_cache") or {}).items() if isinstance(v, int)}
        name = ("@" + rev[uid]) if uid in rev else f"id {uid}"
    return {"uid": uid, "name": name, "username": info.get("username") or ""}


GROWTH_KINDS = {"started": "start", "connected": "connected", "abandoned": "abandoned", "removed": "removed"}
PEOPLE_BUDGET_SEC = 5.0


@app.get("/api/owner/growth/list")
def owner_growth_list(kind: str, request: Request, days: int = 30):
    """Хто стоїть за цифрою «Росту»: люди, клан, коли — найновіші вгорі."""
    _owner_ctx(request)
    from clan_bot import growth as _growth

    days = max(1, min(int(days or 30), 90))
    since = int(time.time()) - days * 86400
    clans = db.get("clans") or {}
    rows = []
    if kind == "new_clans":
        for tag, conf in clans.items():
            ts = int((conf or {}).get("connected_ts") or 0)
            if ts >= since:
                rows.append({"ts": ts, "uid": conf.get("connected_by"), "tag": normalize_tag(tag)})
    elif kind in GROWTH_KINDS:
        for e in _growth.read_events():
            if e.get("kind") == GROWTH_KINDS[kind] and e.get("ts", 0) >= since and e.get("uid") != OWNER_ID:
                rows.append({"ts": e.get("ts"), "uid": e.get("uid"), "tag": e.get("tag"), "chat": e.get("chat")})
    else:
        raise HTTPException(status_code=400, detail="Невідомий рядок")
    return {"kind": kind, "days": days, "items": _growth_people(rows, clans)}


GROWTH_PAIR_SEC = 15 * 60   # «бота додали в групу» без людини і подія людини в ці хвилини — те саме підключення


def _growth_people(rows, clans):
    """Одна людина — один рядок (усі її часи, найновіший перший); групова подія без людини — окремо, лише
    якщо поруч немає події людини (тоді це те саме підключення, а не ще одне)."""
    rows = sorted(rows, key=lambda r: -int(r["ts"] or 0))
    person_ts = [int(r["ts"] or 0) for r in rows if r.get("uid")]
    deadline = time.monotonic() + PEOPLE_BUDGET_SEC
    by_uid, out = {}, []
    for r in rows:
        ts, uid, tag = int(r["ts"] or 0), r.get("uid"), r.get("tag") or ""
        if not uid:
            if any(abs(ts - t) <= GROWTH_PAIR_SEC for t in person_ts):
                continue
            chat_title = (_chat_info(r["chat"]) or {}).get("title") or "" if r.get("chat") and \
                time.monotonic() < deadline else ""
            out.append({"ts": ts, "times": [ts], "person": None, "tag": "", "clan": "", "chat": chat_title})
            continue
        item = by_uid.get(uid)
        if item is None:
            p = _tg_person(uid) if time.monotonic() < deadline else {"uid": int(uid), "name": f"id {uid}",
                                                                        "username": ""}
            item = by_uid[uid] = {"ts": ts, "times": [], "person": p, "tag": tag, "chat": "",
                                  "clan": ((clans.get(tag) or {}).get("name") or "") if tag else ""}
            out.append(item)
        item["times"].append(ts)
        if tag and not item["tag"]:
            item["tag"], item["clan"] = tag, (clans.get(tag) or {}).get("name") or ""
    out.sort(key=lambda x: -x["ts"])
    return out[:100]


@app.post("/api/owner/contact")
async def owner_contact(request: Request):
    """Людина без @ніка: бот кидає власнику в приват згадку — тап по ній відкриває чат із цією людиною."""
    uid = _owner_ctx(request)
    body = await request.json()
    try:
        target = int(body.get("uid"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Немає людини")
    p = _tg_person(target) or {"name": f"id {target}"}
    note = str(body.get("note") or "")[:120]
    text = (f'👤 <a href="tg://user?id={target}">{html.escape(p["name"])}</a>'
            + (f" — {html.escape(note)}" if note else "")
            + "\nТапни ім'я, щоб відкрити чат.")
    try:
        r = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", timeout=6, json={
            "chat_id": int(uid), "text": text, "parse_mode": "HTML"}).json()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Telegram не відповів: {e}")
    if not r.get("ok"):
        raise HTTPException(status_code=502, detail=str(r.get("description") or "Telegram відмовив"))
    return {"ok": True}


@app.get("/api/owner/clan")
def owner_clan_detail(tag: str, request: Request):
    """Усе про один клан: налаштування, склад, охоплення, тижні, наслідки видалення."""
    _owner_ctx(request)
    from clan_bot.cw_week_archive import cw_week_archive_rows, cw_week_archive_stats
    from clan_bot.handlers_commands import purge_clan_leftovers

    norm = normalize_tag(tag)
    conf = (db.get("clans") or {}).get(norm)
    if not conf:
        raise HTTPException(status_code=404, detail="Клан не знайдено")

    players = db.get("players") or {}
    roster = [
        p for p in players.values()
        if p and p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") == norm
    ]
    roles = {}
    for p in roster:
        r = str(p.get("role") or "member").lower()
        roles[r] = roles.get(r, 0) + 1
    cls = [int(p.get("collection_level") or 0) for p in roster if p.get("collection_level")]
    excuses = db.get("cw_excuses") or {}
    with_excuse = sum(
        1 for t, p in players.items()
        if p and p.get("in_clan")
        and normalize_tag(p.get("clan_tag") or "") == norm
        and normalize_tag(t) in excuses
    )

    return {
        "tag": norm,
        "name": conf.get("name") or norm,
        "language": conf.get("language") or "uk",
        "timezone": conf.get("timezone") or "Europe/Kyiv",
        "cw_day_end": conf.get("cw_day_end") or "12:30",
        "chats": {
            # Назва, стан і посилання — ті самі рядки, що в Налаштуваннях.
            "rows": _clan_chat_rows(conf, "uk"),
            "main": conf.get("main_chat_id"),
            "log": conf.get("log_chat_id"),
            "reception": conf.get("reception_chat_id"),
            "bound": [
                cid for cid, t in (db.get("bot_instances") or {}).items()
                if normalize_tag(t) == norm
            ],
        },
        # Як у Конструкторі: базова збірка — ОДИН рядок (не вимикається), далі додаткові.
        # Доти тут ішли всі дев'ять складників окремими «модулями».
        "modules": dict(
            [("core", {"label": "🧩 Базовий модуль", "enabled": True,
                       "desc": ", ".join(m["label_uk"].split(" ", 1)[-1] for m in VISIBLE_MODULES if m.get("core"))})]
            + [(m["id"], {"label": m["label_uk"], "enabled": is_module_enabled(conf, m["id"]), "desc": ""})
               for m in VISIBLE_MODULES if not m.get("core")]
        ),
        "roster": {
            "count": len(roster),
            "roles": roles,
            "avg_cl": round(sum(cls) / len(cls)) if cls else 0,
            "max_cl": max(cls) if cls else 0,
            "min_cl": min(cls) if cls else 0,
            "with_excuse": with_excuse,
        },
        "coverage": _dm_coverage(norm),
        "sync": {
            "members": conf.get("members_sync_last_ok_ts"),
            "cw_stats": conf.get("cw_stats_last_ok_ts"),
            "deck_tracker": conf.get("cw_deck_tracker_last_ok_ts"),
        },
        "weeks": cw_week_archive_rows(norm, limit=10),
        "stats4": cw_week_archive_stats(norm, weeks=4),
        # 24.11.2026: пауза, остання активність, лідер (написати) і соруки з ролями — керувати з картки.
        "paused": conf.get("paused"),
        "sleep_warn_ts": conf.get("sleep_warn_ts"),
        "activity_ts": _clan_activity_ts(conf),
        "leader": conf.get("connected_by"),
        "leader_info": _tg_person(conf.get("connected_by")) if conf.get("connected_by") else None,
        "staff": _staff_payload(OWNER_ID, conf.get("main_chat_id"))["rows"] if conf.get("main_chat_id") else [],
        "crowd_chats": [str(conf.get(k)) for k in ("main_chat_id", "log_chat_id") if conf.get(k) and len(
            ((db.get("chat_admins") or {}).get(str(conf.get(k))) or {}).get("admin") or []) > ROLES_CROWD],
        # Наслідки видалення рахує та сама функція, що потім і видаляє —
        # окремий лічильник рано чи пізно розійшовся б із дією.
        "purge_preview": purge_clan_leftovers(norm, dry_run=True),
    }


def _clan_activity_ts(conf):
    try:
        from clan_bot import clan_sleep

        return clan_sleep.activity_ts(db, conf)
    except Exception:  # noqa: BLE001
        return None


@app.post("/api/owner/clan/restore")
async def owner_clan_restore(request: Request):
    """«↩️ Повернути» клан із кошика. Лише власник; повертає бот із заявки."""
    _owner_ctx(request)
    body = await request.json()
    norm = normalize_tag(body.get("tag") or "")
    if norm not in (db.get("clan_trash") or {}):
        raise HTTPException(status_code=404, detail="Цього клану в кошику немає")
    if norm in (db.get("clans") or {}):
        raise HTTPException(status_code=400, detail="Клан уже підключено заново")
    miniapp_queue.enqueue("clan_restore", {"clan_tag": norm})
    return {"ok": True, "tag": norm, "queued": True}


@app.post("/api/owner/clan/delete")
async def owner_clan_delete(request: Request):
    """
    Видалення клану з бота — у КОШИК на 7 днів (`clan_trash.py`). Однаково вимагає точного
    тега в полі confirm: клан одразу перестає працювати.
    """
    _owner_ctx(request)
    from clan_bot.handlers_commands import purge_clan_leftovers

    body = await request.json()
    norm = normalize_tag(body.get("tag") or "")
    confirm = normalize_tag(body.get("confirm") or "")
    if not norm:
        raise HTTPException(status_code=400, detail="Не вказано клан")
    if confirm != norm:
        raise HTTPException(status_code=400, detail="Підтвердження не збігається з тегом клану")
    if norm not in (db.get("clans") or {}):
        raise HTTPException(status_code=404, detail="Клан не знайдено")
    # Скільки саме зникне — рахуємо тією ж функцією, що потім і видалятиме,
    # у режимі прогнозу. Саме видалення робить бот: він єдиний пише БД, і поки
    # писали обидва, видалені тут клани поверталися з наступним записом бота.
    stats = purge_clan_leftovers(norm, dry_run=True)
    miniapp_queue.enqueue("clan_delete", {"clan_tag": norm})
    return {"ok": True, "tag": norm, "removed": stats, "queued": True}


@app.get("/api/owner/errors")
def owner_errors(request: Request, level: str = "", limit: int = 40):
    """
    Останні збої бота. Тільки власник — у повідомленнях трапляються id чатів.

    Читаємо той самий logs/bot.log, що й бот: тримати окрему копію в пам'яті
    застосунок не може, він інший процес.
    """
    _owner_ctx(request)
    from clan_bot.error_log import LOG_PATH, error_counts, recent_errors

    lvl = level.upper() if level.upper() in ("WARNING", "ERROR") else None
    rows = recent_errors(limit=max(1, min(limit, 200)), level=lvl)
    return {
        "counts": error_counts(),
        "level": lvl or "",
        "log_path": LOG_PATH,
        "rows": [
            {
                "level": r["level"],
                "logger": r["logger"],
                "message": r["message"],
                "trace": r["trace"],
                "count": r["count"],
                "first_ts": r["first_ts"],
                "last_ts": r["last_ts"],
            }
            for r in rows
        ],
    }


@app.get("/api/owner/weeks")
def owner_weeks(request: Request):
    """Тижні КВ по всіх кланах — таблиця альянсу й тренд."""
    _owner_ctx(request)
    from clan_bot.cw_week_archive import cw_week_archive_rows

    out = []
    for tag, conf in (db.get("clans") or {}).items():
        tag = normalize_tag(tag)
        rows = cw_week_archive_rows(tag, limit=10)
        if not rows:
            continue
        out.append({"tag": tag, "name": conf.get("name") or tag, "weeks": rows})
    return {"clans": out}


def _player_of_clan(player_tag, tag):
    """Гравець цього клану — або 404. Спільне для всіх дій над гравцем."""
    player_tag = normalize_tag(player_tag or "")
    if not player_tag:
        raise HTTPException(status_code=400, detail="Не вказано гравця")
    player = (db.get("players") or {}).get(player_tag)
    # Гравець мусить бути саме з цього клану: інакше сорук одного клану діяв
    # би в чужому, знаючи лише тег.
    if not player or normalize_tag(player.get("clan_tag") or "") != tag:
        raise HTTPException(status_code=404, detail="Гравця немає в цьому клані")
    return player_tag


@app.post("/api/excuse/set")
async def excuse_set(request: Request):
    """
    Поставити причину пропуску. Тільки соруки цього клану.

    Доти причину можна було лише ЗНЯТИ в застосунку, а поставити — командою в
    чаті. Пів дії тут, пів там: сорук відкривав картку гравця, бачив кнопку
    зняття й не мав чим скористатись у зворотний бік.
    """
    body = await request.json()
    _uid, tag, _conf = _admin_ctx(request, body.get("chat_id"))
    player_tag = _player_of_clan(body.get("player_tag"), tag)

    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Причина порожня")
    if len(text) > miniapp_queue.EXCUSE_TEXT_MAX:
        raise HTTPException(
            status_code=400,
            detail=f"Причина довша за {miniapp_queue.EXCUSE_TEXT_MAX} символів",
        )
    try:
        days = int(body.get("days"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Не вказано, на скільки днів")
    if not CW_EXCUSE_DAYS_MIN <= days <= CW_EXCUSE_DAYS_MAX:
        raise HTTPException(
            status_code=400,
            detail=f"Днів має бути від {CW_EXCUSE_DAYS_MIN} до {CW_EXCUSE_DAYS_MAX}",
        )

    miniapp_queue.enqueue("excuse_set", {
        "clan_tag": tag,
        "player_tag": player_tag,
        "text": text,
        "days": days,
        "user_id": _uid,
    })
    return {"ok": True, "player_tag": player_tag, "days": days, "queued": True}


@app.get("/api/defense")
def get_defense(chat_id: str, request: Request):
    """
    Список на захист корабля: топ-15 за мастерством, залочений на тиждень.

    Той САМИЙ список, що бот шле в чат, — береться `_get_locked_defense_roster`,
    а не рахується тут наново. Інакше номер у застосунку означав би одну людину,
    а в чаті іншу, і «тегни дев'ятого» перестало б працювати.

    Очки за місце зашиті в боті (`DEFENSE_SLOT_POINTS`): офіційний API про захист
    не віддає нічого взагалі.
    """
    _uid, tag, conf = _admin_ctx(request, chat_id)
    clan_name = conf.get("name") or tag
    try:
        from clan_bot.handlers_commands import (
            _get_locked_defense_roster,
            defense_slot_points,
        )

        roster, _week = _get_locked_defense_roster(tag)
    except Exception as e:  # noqa: BLE001
        return _api_unavailable(str(e), clan_name)
    if roster is None:
        return _api_unavailable("Офіційний API не віддав склад клану", clan_name)

    return {
        "available": True,
        "clan_name": clan_name,
        "lang": conf.get("language") or "uk",
        "rows": [
            {
                "idx": i,
                "points": defense_slot_points(i),
                "name": p.get("name") or "?",
                "tg": p.get("tg_handle") or "",
                "mastery": int(p.get("mastery") or p.get("collection_level") or 0),
            }
            for i, p in enumerate(roster, 1)
        ],
    }


@app.post("/api/analytics/image")
async def analytics_image(request: Request):
    """
    Рейтинг або сезон картинкою — у приват тому, хто натиснув. Тільки соруки.

    Та сама картинка, що й у командах бота: її пересилають у чат. Малює бот —
    застосунок кладе заявку.
    """
    body = await request.json()
    chat_id = body.get("chat_id")
    user_id, tag, _conf = _admin_ctx(request, chat_id)
    kind = body.get("kind")
    if kind not in ("rating", "season"):
        raise HTTPException(status_code=400, detail="Невідомий вид картинки")
    miniapp_queue.enqueue("analytics_image", {
        "clan_tag": tag, "user_id": user_id, "chat_id": int(chat_id), "kind": kind,
    })
    return {"ok": True, "queued": True}


@app.post("/api/defense/send")
async def defense_send(request: Request):
    """Надіслати список захисту в чат клану. Тільки соруки цього клану."""
    body = await request.json()
    chat_id = body.get("chat_id")
    user_id, tag, _conf = _admin_ctx(request, chat_id)
    miniapp_queue.enqueue("defense_send", {
        "clan_tag": tag, "user_id": user_id, "chat_id": int(chat_id),
    })
    return {"ok": True, "queued": True}


@app.post("/api/defense/tag")
async def defense_tag(request: Request):
    """
    Тегнути обраних зі списку захисту.

    Застосунок шле НОМЕРИ МІСЦЬ, а не імена й не теги: список залочений на
    тиждень і живе в боті, тож нехай він і вирішує, хто саме стоїть на дев'ятому
    місці. Прислані імена довелося б звіряти, а прислані теги — довіряти.
    """
    body = await request.json()
    chat_id = body.get("chat_id")
    user_id, tag, _conf = _admin_ctx(request, chat_id)
    # Стелю місць питаємо в бота, щоб перевірка меж не розійшлась зі списком.
    # Імпорт ЛОКАЛЬНИЙ: `handlers_commands` тягне за собою весь бот, а застосунок
    # має лишатись легким (стереже tests/check_imports.py).
    from clan_bot.handlers_commands import DEFENSE_TOP_N

    raw = body.get("idx")
    if not isinstance(raw, list) or not raw:
        raise HTTPException(status_code=400, detail="Не обрано жодного місця")
    try:
        idx = sorted({int(v) for v in raw})
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Місця мають бути числами")
    if not idx or idx[0] < 1 or idx[-1] > DEFENSE_TOP_N:
        raise HTTPException(status_code=400, detail="Місця поза списком захисту")
    miniapp_queue.enqueue("defense_tag", {
        "clan_tag": tag, "user_id": user_id, "chat_id": int(chat_id), "idx": idx,
    })
    return {"ok": True, "queued": True, "n": len(idx)}


@app.post("/api/reports/remind")
async def reports_remind(request: Request):
    """
    Написати в приват тим, хто ще не відіграв КВ. Тільки соруки цього клану.

    Самої розсилки тут немає — вона живе в боті (`dm_reminders.send_cw_reminders`),
    та сама, що й за командою `/remind` у чаті. Другої копії не заводимо
    навмисно: розсилка знає про тренувальні дні, пропускає тих, хто подав
    причину, і не пише повторно тому, кому писали останні 15 хвилин. Копія
    рано чи пізно розійшлася б з оригіналом саме в цих правилах, а помітили б
    ми це по зайвих повідомленнях живим людям.

    Застосунок у БД не пише, тож це заявка в чергу. Звіт — кому пішло, кого не
    дістали й чому — бот надішле в приват тому, хто натиснув.
    """
    body = await request.json()
    chat_id = body.get("chat_id")
    user_id, tag, _conf = _admin_ctx(request, chat_id)
    payload = {"clan_tag": tag, "user_id": user_id, "chat_id": int(chat_id)}
    # Галочки в застосунку: лише обраним. Кожен тег мусить бути гравцем САМЕ
    # цього клану — інакше через цей клан можна було б писати чужим людям.
    if body.get("tags") is not None:
        raw = body.get("tags")
        if not isinstance(raw, list) or not raw or len(raw) > 60:
            raise HTTPException(status_code=400, detail="Оберіть від 1 до 60 гравців")
        payload["tags"] = [_player_of_clan(t, tag) for t in raw]
    miniapp_queue.enqueue("cw_remind", payload)
    return {"ok": True, "queued": True, "n": len(payload.get("tags") or [])}


@app.post("/api/excuse/delete")
async def excuse_delete(request: Request):
    """Зняти причину з гравця достроково. Тільки соруки цього клану."""
    body = await request.json()
    chat_id = body.get("chat_id")
    _uid, tag, _conf = _admin_ctx(request, chat_id)
    player_tag = _player_of_clan(body.get("player_tag"), tag)
    if not (db.get("cw_excuses") or {}).get(player_tag):
        raise HTTPException(status_code=404, detail="У гравця немає причини")
    miniapp_queue.enqueue("excuse_delete", {"clan_tag": tag, "player_tag": player_tag})
    return {"ok": True, "player_tag": player_tag, "queued": True}


# ---------------------------------------------------------------- конструктор


@app.get("/api/constructor")
def get_constructor(chat_id: str, request: Request):
    _uid, tag, conf = _admin_ctx(request, chat_id)
    lang = conf.get("language") or "uk"

    def row(m):
        return {
            "id": m["id"],
            "core": bool(m.get("core")),
            "label": m[f"label_{lang}"],
            "desc": m[f"desc_{lang}"],
            "help": m[f"help_{lang}"],
            "commands": list(m.get("commands") or []),
            "enabled": is_module_enabled(conf, m["id"]),
        }

    return {
        "clan_tag": tag,
        "clan_name": conf.get("name") or tag,
        "lang": lang,
        # Базова збірка й додаткові — окремо: перше не перемикається, і змішувати
        # їх в один список означало б обіцяти вимикач там, де його нема.
        "core": [row(m) for m in VISIBLE_MODULES if m.get("core")],
        "optional": [row(m) for m in VISIBLE_MODULES if not m.get("core")],
    }


@app.post("/api/constructor/toggle")
async def toggle_constructor_module(request: Request):
    body = await request.json()
    chat_id = body.get("chat_id")
    module_id = body.get("module_id")
    enabled = bool(body.get("enabled"))
    _uid, _tag, conf = _admin_ctx(request, chat_id)
    if module_id not in OPTIONAL_MODULE_IDS:
        raise HTTPException(
            status_code=400,
            detail="Базова збірка не вимикається"
            if module_id in MODULE_IDS
            else "Невідомий модуль",
        )
    # Не пишемо БД самі: єдиний писар — бот (див. clan_bot/miniapp_queue).
    # Він застосує заявку за секунду-дві, і зміна одразу діє в /setup.
    miniapp_queue.enqueue(
        "module_toggle",
        {"clan_tag": _tag, "module_id": module_id, "enabled": enabled},
    )
    # Відповідаємо очікуваним станом, щоб перемикач не смикався туди-сюди,
    # поки бот забирає заявку.
    return {"ok": True, "module_id": module_id, "enabled": enabled, "queued": True}


# --------------------------------------------------------------- налаштування

# Що саме можна міняти з Mini App. Білий список, а не «усе, що прийшло»:
# конфіг клану містить і технічні поля, які фронтенд не має права чіпати.
SETTINGS_BOOL_FIELDS = miniapp_queue.SETTINGS_BOOL_FIELDS
SETTINGS_HOURS_FIELDS = miniapp_queue.SETTINGS_HOURS_FIELDS


# Часові пояси на вибір. Список короткий і осмислений: показувати людині всі
# 400 зон бази — це не вибір, а пошук. Тут ті, де реально грають наші клани,
# плюс основні світові — і поруч поточний час, щоб не гадати, який твій.
def _timezone_options(current):
    """Пояси з поточним часом у кожному. Незнаний пояс клану теж лишаємо."""
    from datetime import datetime, timezone as _tz

    from clan_bot.logging_config import _get_timezone

    names = list(miniapp_queue.TIMEZONE_CHOICES)
    if current and current not in names:
        names.insert(0, current)
    now = datetime.now(_tz.utc)
    out = []
    for name in names:
        try:
            local = now.astimezone(_get_timezone(name))
            clock = local.strftime("%H:%M")
        except Exception:  # noqa: BLE001 — крива зона не має валити налаштування
            clock = "—"
        out.append({"id": name, "now": clock})
    return out


# Підписи чатів двома мовами: фронтенд їх лише показує, тож перекладати їх
# мусить той, хто віддає.
CHAT_ROLE_LABELS = {
    "main_chat_id": ("Основний чат", "Main chat"),
    "log_chat_id": ("Чат соруків", "Staff chat"),
    "reception_chat_id": ("Приймальня", "Reception"),
}


# Що Telegram каже про чат. Кешуємо: назва чату міняється раз на ніколи, а
# вкладку налаштувань відкривають десятки разів.
_CHAT_INFO_CACHE = {}
CHAT_INFO_TTL_SEC = 600


def _chat_info(chat_id):
    """
    Назва чату, його тип і чи він узагалі живий.

    Доти в налаштуваннях стояв голий номер (`-1001569923524`), який людині не
    каже нічого — ні що це за чат, ні чи він ще існує. Саме через це втрачену
    приймальню одного з кланів помітили лише переписом, а не з екрана.
    """
    try:
        cid = int(chat_id)
    except (TypeError, ValueError):
        return None
    now = time.time()
    hit = _CHAT_INFO_CACHE.get(cid)
    if hit and now - hit[0] < CHAT_INFO_TTL_SEC:
        return hit[1]
    info = {"title": "", "type": "", "username": "", "status": "unknown"}
    if BOT_TOKEN:
        try:
            r = requests.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getChat",
                params={"chat_id": cid}, timeout=4,
            )
            data = r.json()
            if data.get("ok"):
                chat = data.get("result") or {}
                info = {
                    "title": chat.get("title") or chat.get("first_name") or "",
                    "type": chat.get("type") or "",
                    "username": chat.get("username") or "",
                    "status": "ok",
                }
            else:
                desc = str(data.get("description") or "")
                # «kicked» — бота вигнали (23.11.2026: Dnepr city, основний чат мовчав добу, а екран казав лише
                # «назву дізнатись не вдалось»).
                info["status"] = ("gone" if "chat not found" in desc else
                                  "kicked" if ("kicked" in desc or "not a member" in desc) else "unknown")
                info["reason"] = desc[:120]
        except Exception as e:  # noqa: BLE001 — назва чату не варта падіння екрана
            logger.debug(f"_chat_info {cid}: {e}")
    _CHAT_INFO_CACHE[cid] = (now, info)
    return info


def _chat_open_url(chat_id, info):
    """
    Посилання, яким можна відкрити цей чат.

    Публічний — за іменем. Приватна супергрупа — через `t.me/c/<id без -100>`,
    і це працює для тих, хто в ній уже є. Для ЗВИЧАЙНОЇ групи Telegram таких
    посилань не має взагалі, тож там кнопки не буде — і краще її не показати,
    ніж дати ту, що нікуди не веде.
    """
    if not info or info.get("status") != "ok":
        return ""
    if info.get("username"):
        return f"https://t.me/{info['username']}"
    text = str(chat_id)
    if text.startswith("-100"):
        return f"https://t.me/c/{text[4:]}"
    return ""


# Скільки всього часу згодні витратити на назви трьох чатів. Кожна — запит до
# Telegram (відповідь лежить у кеші десять хвилин). Поки він швидкий, вистачає
# на всі; коли ні — краще показати номер без назви, ніж тримати людину перед
# порожнім екраном налаштувань.
CHAT_INFO_BUDGET_SEC = 4.0


def _chat_role_row(conf, key, lang, deadline=None):
    uk, en = CHAT_ROLE_LABELS[key]
    cid = conf.get(key)
    if key == "reception_chat_id" and str(cid) == str(conf.get("main_chat_id")):
        # Так підключались клани до 17.09.2026; основний чат приймальнею не вважається.
        cid = None
    over_budget = deadline is not None and time.monotonic() >= deadline
    info = _chat_info(cid) if (cid and not over_budget) else None
    return {
        "key": key,
        "label": en if lang == "en" else uk,
        # Мовою ЛЮДИНИ, а не клану: клан пише в чат українською, а сорук дивиться
        # застосунок англійською — назви рядків мають бути його мовою.
        "label_uk": uk,
        "label_en": en,
        "chat_id": cid,
        "title": (info or {}).get("title") or "",
        "status": (info or {}).get("status") or "",
        "url": _chat_open_url(cid, info),
    }


def _clan_chat_rows(conf, lang):
    deadline = time.monotonic() + CHAT_INFO_BUDGET_SEC
    return [_chat_role_row(conf, key, lang, deadline)
            for key in ("main_chat_id", "log_chat_id", "reception_chat_id")]


from clan_bot.setup_status import setup_status  # noqa: E402


def _person_label(uid, data=None):
    """«@нік · ігровий нік» людини з ролями — з того, що бот уже знає, без запитів у Telegram."""
    data = data if data is not None else db
    uid = int(uid)
    at = next((u for u, i in (data.get("users_cache") or {}).items() if i == uid), "")
    games = [p.get("name") for p in (data.get("players") or {}).values()
             if p and p.get("telegram_user_id") == uid and p.get("name")]
    parts = (["@" + at] if at else []) + games[:2]
    return " · ".join(parts) or f"id {uid}"


def _staff_payload(actor, chat_id, data=None):
    from clan_bot import roles

    data = data if data is not None else db
    mine = roles.actor_rank(data, actor, chat_id, OWNER_ID)
    rows = []
    for p in roles.clan_staff(data, chat_id, OWNER_ID):
        editable = (not p["bot_owner"] and p["uid"] != int(actor) and roles.RANK[p["role"]] < mine)
        rows.append(dict(p, name=_person_label(p["uid"], data), editable=editable,
                         roles_allowed=[r for r in ("owner", "super", "admin") if roles.RANK[r] < mine]))
    return {"rows": rows, "my_rank": mine}


@app.get("/api/settings/staff")
def get_settings_staff(chat_id: str, request: Request):
    """«👥 Соруки клану»: усі люди з роллю в чатах клану. Лише власник бота й власники клану."""
    from clan_bot import roles

    uid, _tag, _conf = _admin_ctx(request, chat_id)
    if not roles.can_manage_staff(db, uid, int(chat_id), OWNER_ID):
        raise HTTPException(status_code=403, detail="Список соруків бачать лише власники клану")
    return _staff_payload(uid, int(chat_id))


@app.post("/api/settings/staff")
async def set_settings_staff(request: Request):
    """
    Змінити роль / зняти людину в УСЬОМУ клані. Правила — `roles.change_staff`: лише тих, чия
    роль нижча за твою. Рахуємо на копії (відповідь одразу з новим списком), пише бот із заявки.
    """
    import copy

    from clan_bot import roles

    body = await request.json()
    chat_id = body.get("chat_id")
    uid, _tag, _conf = _admin_ctx(request, chat_id)
    probe = {k: db.get(k) for k in ("clans", "bot_instances", "players", "users_cache")}
    probe["chat_admins"] = copy.deepcopy(db.get("chat_admins") or {})
    ok, res = roles.change_staff(probe, uid, int(chat_id), body.get("target"), str(body.get("action") or ""),
                                 body.get("role"), OWNER_ID)
    if not ok:
        raise HTTPException(status_code=400, detail=res)
    miniapp_queue.enqueue("staff_role_set", {"user_id": int(uid), "chat_id": int(chat_id),
                                             "target": int(body.get("target")), "action": body.get("action"),
                                             "role": body.get("role")})
    return {"ok": True, **_staff_payload(uid, int(chat_id), probe)}


@app.post("/api/settings/chat_clear")
async def clear_settings_chat(request: Request):
    """«Прибрати» чат соруків чи приймальню. Основний чат не прибирається — лише змінюється (23.11.2026)."""
    body = await request.json()
    chat_id = body.get("chat_id")
    role = str(body.get("role") or "")
    if role not in ("staff", "reception"):
        raise HTTPException(status_code=400, detail="Прибрати можна лише чат соруків чи приймальню")
    uid, _tag, _conf = _admin_ctx(request, chat_id)
    miniapp_queue.enqueue("chat_role_clear", {"user_id": int(uid), "chat_id": int(chat_id), "role": role})
    _CHAT_INFO_CACHE.clear()
    return {"ok": True}


def _whatsnew():
    """🆕 «Що нового» для соруків — той самий тиждень, що й пост у чат соруків (clan_bot/staff_news.py)."""
    try:
        from clan_bot import staff_news

        return staff_news.week_payload()
    except Exception as e:  # noqa: BLE001 — картка не варта зламаних Налаштувань
        logger.info("whatsnew: %s", e)
        return None


def _reception_settings(tag, conf):
    """Картка «🚪 Приймальня» в Налаштуваннях: чи є чат, вимоги, своє й стандартне привітання."""
    from clan_bot import alliance as _alliance
    from clan_bot import reception as _rec

    chat = _rec.reception_chat(conf)
    lang = conf.get("language") or "uk"
    ours = _alliance.alliance_for_clan(tag)[0] == _alliance.DEFAULT_ALLIANCE_ID
    return {
        "chat": chat,
        "req": dict(conf.get("reception_req") or {}),
        "text": _rec.custom_text(db, chat) if chat else "",
        # Альянсу PROSTIR стандартне привітання будує бот із живих даних гри — тут лише підпис.
        "default_text": "" if ours else _rec.plain(_rec.basic_welcome(conf.get("name"), tag, "{name}", lang)),
        "alliance_default": ours,
        "text_max": _rec.TEXT_MAX,
        "req_max": dict(_rec.REQ_MAX),
    }


def _analytics_colors_settings(tag, conf):
    """
    Картка «📊 Межі аналітики»: межі клану й типові. Для клану в альянсі — ще й пороги
    ротації: вона рахує за своїми, і без цього рядка сорук вважав би, що змінив і її.
    """
    from clan_bot import alliance as _alliance
    from clan_bot import analytics as _an

    low, high = _an.analytics_thresholds(conf)
    out = {"low": low, "high": high, "custom": bool(conf.get("analytics_colors")),
           "default_low": _an.ANALYTICS_COLOR_LOW_MAX, "default_high": _an.ANALYTICS_COLOR_HIGH_MIN,
           "max": _an.ANALYTICS_MAX_FAME_PER_DECK, "rotation": None}
    if _alliance.alliance_for_clan(tag)[0]:
        from clan_bot import cw_rotation as _rot

        out["rotation"] = {"up": _rot.PROMOTE_MIN_ANALYTICS, "down": _rot.DEMOTE_PRIMARY_MAX}
    return out


def _day_end_seen(tag, conf):
    """Журнал гонок гри (кеш 5 хв) → {"times": [...], "suggest": "ГГ:ХХ"} або None. Збій — просто без підказки."""
    try:
        from clan_bot.analytics import _riverracelog_items
        from clan_bot.cw_rollover import _clan_tz, seen_day_ends

        return seen_day_ends(_riverracelog_items(clan_tag=tag), _clan_tz(conf))
    except Exception as e:  # noqa: BLE001
        logger.debug(f"day_end_seen {tag}: {e}")
        return None


def _day_end_clock(tag, conf):
    """Останні перемикання дня гри «ГГ:ХХ» (найсвіжіші першими); збій — порожньо."""
    try:
        from clan_bot import cw_day_clock
        from clan_bot.cw_rollover import _clan_tz

        return cw_day_clock.recent_times(db, normalize_tag(tag), _clan_tz(conf))
    except Exception as e:  # noqa: BLE001
        logger.debug(f"day_end_clock {tag}: {e}")
        return []


@app.get("/api/reply_templates")
def get_reply_templates(chat_id: str, request: Request):
    """
    📋 Шаблони відповідей сорука (clan_bot/reply_templates.py) — ЙОГО, не клану. Лише сорук цього чату.
    Разом із ними — клани альянсу (вибір у шаблоні) і живі цифри для попереднього перегляду.
    """
    from clan_bot import reply_templates as rt
    from clan_bot.alliance import ladder_for_clan
    from clan_bot.alliance_weekly_report import ukraine_cw_trophy_ranks_cached

    uid, tag, conf = _admin_ctx(request, chat_id)
    lang = (conf or {}).get("language") or "uk"
    items, is_default = rt.items_for(db, uid, tag, lang)
    tiers = list(reversed(ladder_for_clan(tag) or [])) or [{"tag": tag, "name": (conf or {}).get("name")}]
    clans = [{"tag": normalize_tag(x.get("tag")), "name": x.get("name") or f"#{normalize_tag(x.get('tag'))}"}
             for x in tiers if x.get("tag")]
    return {
        "items": items,
        "default": is_default,
        "clans": clans,
        "values": rt.values_for(db, [c["tag"] for c in clans], ukraine_cw_trophy_ranks_cached),
        "placeholders": list(rt.PLACEHOLDERS),
        "max_items": rt.MAX_ITEMS,
        "label_max": rt.LABEL_MAX,
        "text_max": rt.TEXT_MAX,
    }


@app.post("/api/reply_templates")
async def set_reply_templates(request: Request):
    """Зберегти свої шаблони ({chat_id, items}) або повернути типові ({chat_id, reset: true}). Пише бот із черги."""
    from clan_bot import reply_templates as rt

    raw = await request.body()
    if len(raw) > 30000:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Бита заявка")
    chat = str(body.get("chat_id") or "")
    if not re.fullmatch(r"-?\d+", chat):
        raise HTTPException(status_code=400, detail="Бита заявка")
    uid, _tag, _conf = _admin_ctx(request, chat)
    if body.get("reset") is True:
        miniapp_queue.enqueue("reply_templates_set", {"user_id": int(uid), "items": None})
        return {"ok": True, "queued": True}
    try:
        items = rt.clean_items(body.get("items"))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    miniapp_queue.enqueue("reply_templates_set", {"user_id": int(uid), "items": items})
    return {"ok": True, "queued": True, "items": items}


@app.get("/api/settings")
def get_settings(chat_id: str, request: Request):
    _uid, tag, conf = _admin_ctx(request, chat_id)
    lang = conf.get("language") or "uk"
    from clan_bot import roles as _roles

    return {
        # Картка «👥 Соруки клану» — лише власнику бота й власникам клану.
        "staff_manage": _roles.can_manage_staff(db, _uid, int(chat_id), OWNER_ID),
        "clan_tag": tag,
        "clan_name": conf.get("name") or tag,
        "lang": conf.get("language") or "uk",
        "language": conf.get("language") or "uk",
        "timezone": conf.get("timezone") or "Europe/Kyiv",
        "cw_day_end": conf.get("cw_day_end") or "12:30",
        # Коли гра насправді закривала останні тижні — підказка під «Кінець бойового дня».
        "day_end_seen": _day_end_seen(tag, conf),
        # Коли гра справді перемикала день останні дні (cw_day_clock, 08.10.2026) — з них бот ставить час сам.
        "day_end_clock": _day_end_clock(tag, conf),
        "chats": _clan_chat_rows(conf, lang),
        # Рядок «Альянс» показуємо лише коли модуль увімкнено — тими самими
        # воротами, що ховають команди альянсу з меню чату.
        "alliance_on": is_module_enabled(conf, "alliance"),
        # Перемикач «🎁 Безкоштовні нагороди» внизу — лише коли модуль увімкнено (07.10.2026).
        "freebies_on": is_module_enabled(conf, "freebies"),
        # Кожне поле з власним типовим значенням: показувати все увімкненим було
        # неправдою для тих перемикачів, які бот типово тримає вимкненими.
        "flags": {f: setting_enabled(conf, f) for f in SETTINGS_BOOL_FIELDS},
        "hours": {f: list(conf.get(f) or []) for f in SETTINGS_HOURS_FIELDS},
        "hours_limit": dict(miniapp_queue.HOURS_LIMIT),
        "timezones": _timezone_options(conf.get("timezone") or "Europe/Kyiv"),
        "setup": setup_status(db, tag, conf),
        "whatsnew": _whatsnew(),
        "reception": _reception_settings(tag, conf),
        "analytics_colors": _analytics_colors_settings(tag, conf),
    }


@app.post("/api/settings")
async def set_settings(request: Request):
    body = await request.json()
    chat_id = body.get("chat_id")
    _uid, _tag, conf = _admin_ctx(request, chat_id)

    field = body.get("field")
    value = body.get("value")
    if field in SETTINGS_BOOL_FIELDS:
        conf[field] = bool(value)
    elif field == "language":
        if value not in ("uk", "en"):
            raise HTTPException(status_code=400, detail="Мова лише uk або en")
        conf["language"] = value
    elif field == "timezone":
        # Перевіряємо тією ж функцією, що й бот при застосуванні: два різні
        # уявлення про «правильний пояс» рано чи пізно розійдуться, і застосунок
        # почав би приймати те, що бот мовчки відкидає.
        if not miniapp_queue.is_known_timezone(value):
            raise HTTPException(status_code=400, detail="Невідомий часовий пояс")
        conf["timezone"] = str(value).strip()
    elif field == "cw_day_end":
        hhmm = miniapp_queue.parse_hhmm(value)
        if hhmm is None:
            raise HTTPException(status_code=400, detail="Невірний час: очікується ГГ:ХХ")
        conf["cw_day_end"] = hhmm
        conf["cw_day_end_auto"] = False
    elif field == "reception_req":
        from clan_bot import reception as _rec

        try:
            conf["reception_req"] = _rec.clean_req(value)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Вимоги: {e}")
    elif field == "analytics_colors":
        from clan_bot.analytics import clean_analytics_colors

        try:
            conf["analytics_colors"] = clean_analytics_colors(value)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Межі аналітики: {e}")
    elif field == "reception_text":
        from clan_bot import reception as _rec

        if not _rec.reception_chat(conf):
            raise HTTPException(status_code=400, detail="Спершу оберіть приймальню")
        try:
            conf["reception_text"] = _rec.clean_text(value)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    elif field in SETTINGS_HOURS_FIELDS:
        if not isinstance(value, list):
            raise HTTPException(status_code=400, detail="Години мають бути списком")
        slots = []
        for v in value:
            s = str(v).strip()
            if not s:
                continue
            try:
                hh, mm = s.split(":")
                slots.append(f"{int(hh):02d}:{int(mm):02d}")
            except Exception:
                raise HTTPException(status_code=400, detail=f"Невірний час: {s}")
        conf[field] = slots
    else:
        raise HTTPException(status_code=400, detail="Це поле не можна міняти звідси")

    # conf вище змінено лише в нашій копії — щоб перевірити значення і показати
    # його назад. У файл це запише бот, застосувавши заявку.
    miniapp_queue.enqueue(
        "settings_set",
        {"clan_tag": _tag, "field": field, "value": conf.get(field)},
    )
    return {"ok": True, "field": field, "value": conf.get(field), "queued": True}


# -------------------------------------------------------- аналітика та звіти


def _api_unavailable(detail, clan_name=""):
    """
    Дані з офіційного API недоступні. Це НЕ помилка застосунку: локально IP не в
    whitelist токена, і на сервері API теж інколи мовчить. Фронтенд має показати
    це як стан, а не як поламаний екран.
    """
    return {"available": False, "reason": detail, "rows": [], "clan_name": clan_name}


# Скільки тижнів показувати. «0» — увесь архів.
ANALYTICS_PERIODS = (4, 8, 12, 0)


def _rating_payload(tag):
    from clan_bot import archive_store
    from clan_bot.analytics import analytics_thresholds

    from clan_bot.display_names import normalize_player_display_name

    rec = archive_store.rating_for(tag) or {}
    # Нік — без кольорової розмітки гри (<c4>…</c>), як і на картинці бота.
    rows = [dict(r, name=normalize_player_display_name(r.get("name") or r.get("tag") or "?"))
            for r in (rec.get("rows") or [])]
    low, high = analytics_thresholds((db.get("clans") or {}).get(tag))
    return {"generated": rec.get("generated"), "finished_by_3": bool(rec.get("finished_by_3")),
            "low": low, "high": high, "rows": rows}


@app.get("/api/analytics")
def get_analytics(chat_id: str, request: Request, weeks: int = 8):
    """
    Аналітика будується з ВЛАСНОГО архіву тижнів, а не з живого API.

    Так вкладка працює й тоді, коли Supercell мовчить — а мовчить він регулярно.
    Заразом видно більше: офіційний лог тримає лише ~10 останніх тижнів, наш
    архів — усі, відколи бот стоїть.

    Рейтинг сезону з живого API лишаємо додатковим блоком: він показує поточний
    тиждень, якого в архіві ще немає. Якщо API мовчить — просто без нього.
    """
    _uid, tag, conf, is_staff = _view_ctx(request, chat_id)
    clan_name = conf.get("name") or tag
    if weeks not in ANALYTICS_PERIODS:
        weeks = 8

    from clan_bot.cw_week_archive import cw_week_archive_period

    archive = cw_week_archive_period(tag, weeks=weeks or None)

    season = {"available": False, "reason": "", "rows": []}
    try:
        from clan_bot.analytics import get_analytics_leaderboard
        from clan_bot.display_names import normalize_player_display_name

        # Поточний сезон, лише актуальний склад — як у картинці сезону з бота.
        season_id, leaderboard, total_weeks = get_analytics_leaderboard(clan_tag=tag)
        if season_id is None:
            season["reason"] = "Офіційний API не віддав лог гонок"
        else:
            season = {
                "available": True,
                "reason": "",
                "season_id": season_id,
                "total_weeks": total_weeks,
                "rows": [
                    {"tag": r.get("tag"), "name": normalize_player_display_name(r["name"]),
                     "total": int(r["total_sum"]),
                     "hist": r["hist"]}
                    for r in leaderboard
                ],
            }
    except Exception as e:  # noqa: BLE001 — блок додатковий, падати через нього нема сенсу
        season["reason"] = str(e)

    return {
        # available кажемо про вкладку в цілому: показати є що, щойно в архіві
        # з'явився бодай один тиждень.
        "available": bool(archive),
        "reason": "" if archive else "Архів тижнів ще порожній",
        "clan_name": clan_name,
        "lang": conf.get("language") or "uk",
        "weeks": weeks,
        "periods": list(ANALYTICS_PERIODS),
        "archive": archive,
        # Поточні кубки КВ — для графіка «Кубки КВ» (рівень після кожного тижня відновлюємо назад від них).
        "war_trophies": int((_clan_head(tag) or {}).get("war_trophies") or 0),
        "season": season,
        # Рейтинг гравців — той самий, що на картинці /del_analytics, порахований
        # ботом наперед (гра віддає його 10–19 с). Пороги кольору — з ротації.
        "rating": _rating_payload(tag),
        # 📈 Тренди гравців (clan_bot/player_trends.py): 📉/📈/🆕, ряди по тижнях для картки гравця.
        "trends": _safe_trends(tag),
        "rows": [],
    }


def _safe_trends(tag):
    try:
        from clan_bot import player_trends

        return player_trends.for_clan(tag)
    except Exception as e:  # noqa: BLE001 — без трендів аналітика однаково корисна
        logger.warning("тренди %s: %s", tag, e)
        return None


@app.get("/api/rankings")
def get_rankings(chat_id: str, request: Request, kind: str = ""):
    """
    🌍 Рейтинги кланів КВ (clan_bot/clan_rankings.py): «Світ 5K» або «🇺🇦 Україна» з рухом за тиждень, де ми,
    хто злетів і впав, і порівняння з сусідами по рейтингу. Усе — зі знімків бота, без звернень до гри.
    """
    from clan_bot import clan_rankings as R

    _uid, tag, conf, _is_staff = _view_ctx(request, chat_id)
    store = archive_store.rankings() or {}
    # Країна клану (з гри): Україна — свій список «ua», інша — «c<id>»; невідома — Україна.
    loc = ((conf.get("head") or {}).get("loc")) or {"id": R.UA_LOCATION, "cc": "UA", "name": "Ukraine"}
    ckind = "ua" if int(loc.get("id") or 0) == R.UA_LOCATION else f"c{loc['id']}"
    pos = R.position(store, tag, country=ckind)
    # Вкладки (16.10.2026, власник): «Світ 5K» завжди, «Світ 4K» — якщо клан у 4K, країна клану з прапором.
    tabs = [{"k": "g", "label": "5K"}]
    if pos.get("league") == "g4":
        tabs.append({"k": "g4", "label": "4K"})
    tabs.append({"k": "c", "cc": loc.get("cc") or "", "name": loc.get("name") or ""})
    # Без вибору — вкладка ліги клану (5K чи 4K), а поза світовою тисячею — країна.
    kind = kind if kind in ("g", "g4", "c") else (pos.get("league") or "c")
    vk = ckind if kind == "c" else kind
    ours = [t for t, c in (db.get("clans") or {}).items() if c]
    v = R.view(store, vk, ours=ours, limit=100 if kind == "c" else None)
    lang = conf.get("language") or "uk"
    return {
        "available": bool(v["rows"]),
        "kind": kind,
        "tabs": tabs,
        "country": loc,
        "day": v["day"],
        "since": v["since"],
        "me": normalize_tag(tag),
        "rows": v["rows"],
        "movers": R.movers(v["rows"]),
        "position": pos,
        "league": R.LEAGUE_5K,
        "compare": R.compare(store, tag, lang, scope="c" if kind == "c" else "g"),
        "my_badge": int(((conf.get("head") or {}).get("badge_id")) or 0),
    }


@app.get("/api/rank_clan")
def get_rank_clan(chat_id: str, request: Request, tag: str):
    """
    Картка клану з рейтингу (16.10.2026, власник: «тикати на клан — успішність за 4 тижні, інфографіка»):
    останні 4 тижні з журналу гонок — місце, медалі, колоди, слава на колоду, кубки. Журнал гонок застосунок
    кешує (ENDPOINT_TTL_SEC), тож повторне відкриття того самого клану — без звернення до гри.
    """
    from clan_bot import clan_rankings as R
    from clan_bot.clan_api import api_request

    _view_ctx(request, chat_id)
    t = normalize_tag(tag)
    if not t:
        raise HTTPException(status_code=400, detail="Немає тега")
    items = (api_request("riverracelog", clan_tag=t, params={"limit": 25}) or {}).get("items") or []
    weeks = R.clan_weeks(items, t, n=4)
    meta = ((archive_store.rankings() or {}).get("meta") or {}).get(t) or [t, 0, 0, ""]
    return {"tag": t, "name": meta[0], "badge": meta[1], "members": meta[2], "cc": meta[3],
            "weeks": weeks, "summary": R.weeks_summary(weeks)}


@app.get("/api/race")
def get_race(chat_id: str, request: Request, section: int = -1):
    """
    Гонка: хто веде, чому веде і як іде сезон.

    Дані по ВСІХ п'яти кланах групи — офіційний API віддає учасників кожного,
    тож для суперника рахується те саме, що для себе.
    """
    _uid, tag, conf, is_staff = _view_ctx(request, chat_id)
    clan_name = conf.get("name") or tag
    lang = conf.get("language") or "uk"
    try:
        from clan_bot.race_overview import MAX_FAME_PER_DECK, race_overview

        # section=-1 — поточний тиждень; інакше завершений із лога.
        data = race_overview(tag, section=None if section < 0 else section)
    except Exception as e:  # noqa: BLE001 — показуємо причину, а не падаємо
        return _api_unavailable(str(e), clan_name)
    if not data:
        return _api_unavailable("Офіційний API не віддав дані гонки", clan_name)
    return {
        "available": True,
        "clan_name": clan_name,
        "lang": lang,
        "max_fame_per_deck": MAX_FAME_PER_DECK,
        **data,
    }


@app.get("/api/rivals")
def get_rivals(chat_id: str, request: Request):
    """
    Суперники по групі: скільки вони НАБИВАЮТЬ і як грали останні тижні.

    Те саме, що команда `/cw_rivals` малює картинкою в чаті, але даними — щоб
    застосунок міг показати список і розкрити клан. Рахунок не дублюємо:
    кличемо ті самі функції з `clan_bot.cw_rivals`, бо метрика медалей там
    узгоджена з `/cw_stats` (гонка — сер. × 200 за бойовий день, колізей —
    сер. × 800 за тиждень), і друга копія неминуче розійшлася б саме тут.

    Окремим запитом, а не всередині `/api/race`: на холодному кеші це до
    десятка звернень до API гри. Вкладка гонки має відкриватись як раніше, а
    суперники підвантажитись за мить.

    Тижні, де клан відіграв менше 600 колод із 800, у середні не входять — він
    тоді просто не грав, і таке середнє описувало б не клан, а його відпустку.
    """
    _uid, tag, conf, _is_staff = _view_ctx(request, chat_id)
    clan_name = conf.get("name") or tag
    out = _rivals_payload(tag, clan_name)
    if out.get("available"):
        out["lang"] = conf.get("language") or "uk"
    return out


@app.get("/api/rank_clan/rivals")
def get_rank_clan_rivals(chat_id: str, request: Request, tag: str):
    """Суперники БУДЬ-ЯКОГО клану з рейтингу (картка клану, 24.11.2026) — та сама розкладка, що «Суперники» гонки."""
    _view_ctx(request, chat_id)
    t = normalize_tag(tag)
    if not t:
        raise HTTPException(status_code=400, detail="Немає тега")
    return _rivals_payload(t, t)


def _rivals_payload(tag, clan_name):
    """Група гонки клану `tag`: скільки набивають (гонка/день, колізей/тиждень), кубки, тижні по кожному."""
    try:
        from clan_bot.cw_rivals import (
            _CW_RIVALS_HISTORY_LOG_LIMIT,
            _CW_RIVALS_MIN_WEEK_DECKS,
            _cw_rivals_current_season_num,
            _cw_rivals_fetch_war_trophies_by_tag,
            _fetch_rival_log_items,
            build_rivals_history,
            collect_clan_rival_week_rows,
        )
        from clan_bot.sync_cw import cw_colosseum_sections_from_log

        from clan_bot.clan_api import api_request

        race = api_request("currentriverrace", clan_tag=tag)
        group = []
        for entry in (race or {}).get("clans") or []:
            ctag = normalize_tag((entry or {}).get("tag") or "")
            if ctag:
                group.append((ctag, (entry or {}).get("name") or f"#{ctag}"))
        if not group:
            return _api_unavailable("Офіційний API не віддав групу гонки", clan_name)

        tags = [t for t, _ in group]
        names = dict(group)
        season = _cw_rivals_current_season_num(tag)
        history = build_rivals_history(tags, names, current_season=season)
        trophies = _cw_rivals_fetch_war_trophies_by_tag(tags) or {}
    except Exception as e:  # noqa: BLE001 — показуємо причину, а не падаємо
        return _api_unavailable(str(e), clan_name)

    by_tag = {normalize_tag(h.tag): h for h in history}
    rows = []
    for ctag in tags:
        h = by_tag.get(ctag)
        rows.append({
            "tag": ctag,
            "name": names.get(ctag) or f"#{ctag}",
            "is_us": ctag == normalize_tag(tag),
            "race": h.race_avg() if h else None,
            "colo": h.colo_avg() if h else None,
            "weeks_race": len(h.race_medals) if h else 0,
            "weeks_colo": len(h.colo_medals) if h else 0,
            "skipped": h.skipped_weeks if h else 0,
            "trophies": trophies.get(ctag),
        })

    # Тижні по кожному клану — для розкриття. Журнали вже завантажені вище й
    # лежать у кеші модуля на годину, тож це не нові запити.
    weeks = {}
    for ctag in tags:
        try:
            items = _fetch_rival_log_items(ctag, limit=_CW_RIVALS_HISTORY_LOG_LIMIT)
            colo = cw_colosseum_sections_from_log(items, season)
            weeks[ctag] = [
                {
                    "season": w.season_id,
                    "week": w.week_1based,
                    # Кубки ПІСЛЯ цього тижня плюс зміна. Беремо готове поле:
                    # у журналі гонок немає `clanWarTrophies`, кубки лежать у
                    # `clanScore` і означають значення ДО тижня.
                    "trophies": w.trophies_after,
                    "trophy_change": w.trophy_change,
                    "rank": w.rank,
                    "decks": w.decks,
                    "medals": w.medals_scaled if w.medals_scaled is not None else w.medals,
                    "colosseum": bool(colo and w.week_1based - 1 in colo),
                }
                for w in collect_clan_rival_week_rows(items, ctag, colo)
            ]
        except Exception as e:  # noqa: BLE001 — без деталей список усе одно корисний
            logger.debug("rivals weeks for %s: %s", ctag, e)
            weeks[ctag] = []

    return {
        "available": True,
        "clan_name": clan_name,
        "min_week_decks": _CW_RIVALS_MIN_WEEK_DECKS,
        "clans": rows,
        "weeks": weeks,
    }


# Чи зараз тренувальні дні — на клан, ненадовго.
#
# Відповідь на це питання коштує 0.5-2 секунди: щоб дізнатись один булевий
# факт, `cw_is_training_now` рахує ВЕСЬ звіт статистики гонки. А сам факт
# міняється двічі на тиждень, на межі періоду. Хвилина застарівання тут не
# коштує нічого: список боржників поруч однаково береться живий.
# 08.10.2026: 60 → 300 с і прогрів у _warm_loop — перевірка рахує звіт гонки (~1 с), а «Профіль», «Гонка» й
# «Звіти» чекали її майже щоразу. Тренування міняється двічі на тиждень: 5 хв затримки на межі днів не шкодять.
TRAINING_TTL_SEC = 300
_training_cache = {}


TRAINING_STALE_SEC = 6 * 3600
_training_refreshing = set()


def _is_training_cached(tag, conf):
    """
    None — API не відповів; його НЕ кешуємо, бо це не відповідь, а збій.

    24.11.2026: застаріле (до TRAINING_STALE_SEC) віддаємо ОДРАЗУ, а свіже рахуємо у фоні. Після простою
    застосунку прогрів не йде, і перший «Профіль» чекав 2.3 с із 2.4 саме на цю перевірку (заміряно).
    Чекаємо синхронно лише коли значення немає зовсім.
    """
    from clan_bot.dm_reminders import cw_is_training_now

    now = time.monotonic()
    hit = _training_cache.get(tag)
    if hit and hit[0] > now:
        return hit[1]
    if hit and hit[0] + TRAINING_STALE_SEC > now:
        if tag not in _training_refreshing:
            _training_refreshing.add(tag)

            def _refresh():
                try:
                    v = cw_is_training_now(tag, conf)
                    if v is not None:
                        _training_cache[tag] = (time.monotonic() + TRAINING_TTL_SEC, v)
                finally:
                    _training_refreshing.discard(tag)

            threading.Thread(target=_refresh, name="training-refresh", daemon=True).start()
        return hit[1]
    value = cw_is_training_now(tag, conf)
    if value is not None:
        _training_cache[tag] = (now + TRAINING_TTL_SEC, value)
    return value


@app.get("/api/reports/debtors")
def get_debtors_report(chat_id: str, request: Request):
    _uid, tag, conf = _admin_ctx(request, chat_id)
    clan_name = conf.get("name") or tag
    try:
        from clan_bot.sync_cw import get_debtors_info

        # Два звернення до API гри йдуть ПАРАЛЕЛЬНО, хоч друге й потрібне не
        # завжди. Послідовно це коштувало 2.0 + 1.4 секунди, і всі вони були
        # видні як «Звіти довго відкриваються». У тренувальні дні (два дні на
        # тиждень) другий запит виявиться зайвим — але не довшим: він і так
        # рахувався в ті самі секунди.
        pool = ThreadPoolExecutor(max_workers=2)
        try:
            f_training = pool.submit(_is_training_cached, tag, conf)
            f_debtors = pool.submit(get_debtors_info, clan_tag=tag)
            training = f_training.result()
            debtors = f_debtors.result()
        finally:
            pool.shutdown(wait=False)

        # У тренувальні дні decksUsedToday нульові У ВСІХ, тож без цієї перевірки
        # боржниками виглядає весь клан. Та сама пастка вже спрацьовувала на
        # розсилці /remind — тому перевірка тут, а не «десь у виклику».
        if training is None:
            # None — це «API не відповів», а не «тренування». Плутати їх не можна:
            # інакше під час збою Supercell бот бадьоро повідомляв би, що зараз
            # тренувальні дні, і сорук чекав би гонки, яка вже йде.
            # Але новий клан (1 гравець, щойно підключений) гонки не має ЗОВСІМ: гра про клан
            # відповідає, а гонку не віддає. Це не збій — так само, як «Гонка ще не почалась»
            # у вкладці «Гонка» (скрін користувача 27.09.2026: «Звіти» лякали «API не відповів»).
            from clan_bot.clan_api import clan_info_request

            if clan_info_request(tag):
                return {"available": True, "training": True, "no_race": True, "clan_name": clan_name,
                        "lang": conf.get("language") or "uk", "total_decks": 0, "active": 0, "rows": []}
            return _api_unavailable("Офіційний API не відповів", clan_name)
        if training:
            return {
                "available": True,
                "training": True,
                "clan_name": clan_name,
                "lang": conf.get("language") or "uk",
                "total_decks": 0,
                "active": 0,
                "rows": [],
            }
        _text, _tg, total_decks, _p3, active, _rd, rows = debtors
        if rows is None:
            return _api_unavailable("Офіційний API не відповів", clan_name)
    except Exception as e:  # noqa: BLE001
        return _api_unavailable(str(e), clan_name)
    return {
        "available": True,
        "training": False,
        "clan_name": clan_name,
        "lang": conf.get("language") or "uk",
        "total_decks": total_decks,
        "active": active,
        "rows": [
            {
                "name": r["name"],
                "tag": r["tag"],
                "used": r["used"],
                "has_excuse": r["has_excuse"],
                "tg": r.get("tg"),
                "reachable": bool(r.get("telegram_user_id")),
            }
            for r in rows
        ],
    }


# --------------------------------------------------------------------- склад


def _dm_status(player):
    """
    Стан особистих повідомлень: linked / no_dialog / blocked / none.

    Три різні речі, які легко злити в одну: «не прив'язаний» лагодить сорук через
    /link, «не починав діалог» — сам гравець одним дотиком, «заблокував» — ніхто.
    """
    uid = player.get("telegram_user_id")
    if not uid:
        return "none"
    reason = ((db.get("dm_unreachable") or {}).get(str(uid)) or {}).get("reason")
    if reason == "blocked":
        return "blocked"
    if reason:
        return "no_dialog"
    return "linked"


def _joined_ts(tag, clan_tag):
    """Коли гравець зайшов у клан — з журналу подій бота."""
    best = 0
    for e in archive_store.member_events():
        if normalize_tag(e.get("clan_tag") or "") != clan_tag:
            continue
        if normalize_tag(e.get("tag") or "") != tag:
            continue
        if e.get("type") in ("join", "return"):
            best = max(best, int(e.get("ts") or 0))
    return best or int(((db.get("players") or {}).get(tag) or {}).get("cw_joined_ts") or 0)


def _dm_pref_cw(player):
    """
    Особисте автонагадування про КВ, яке гравець налаштував собі сам.

    Захист свідомо не показуємо: соручку потрібно знати, кого бот сам штовхне
    щодо колод, а нагадування про захист до цього питання не стосується.

    Розрізняємо «увімкнено» і «працює»: бот шле, лише коли обрано щонайменше дві
    години, тож людина може думати, що налаштувала, а розсилки не буде.
    """
    uid = player.get("telegram_user_id")
    if not uid:
        return None
    from clan_bot.dm_reminders import DM_KIND_CW, dm_pref_is_active, get_dm_prefs

    prefs = get_dm_prefs(uid)
    part = prefs.get(DM_KIND_CW) or {}
    hours = list(part.get("hours") or [])
    if not part.get("enabled") and not hours:
        return None
    return {
        "enabled": bool(part.get("enabled")),
        "active": bool(dm_pref_is_active(prefs, DM_KIND_CW)),
        "hours": hours,
    }



@app.get("/api/roster")
def get_roster(chat_id: str, request: Request):
    """
    Склад клану — усе з БД, без звернень до API гри.

    Саме тому вкладка працює й тоді, коли Supercell мовчить: живі дані потрібні
    лише для слави за тиждень, а решта вже лежить у боті.
    """
    from clan_bot.cw_excuse import cw_excuse_days_remaining, excuse_ttl_sec

    _uid, tag, conf, is_staff = _view_ctx(request, chat_id)
    try:
        my_uid = int(_uid)
    except (TypeError, ValueError):
        my_uid = None
    players = db.get("players") or {}
    tracker = (db.get("cw_deck_tracker") or {}).get(tag) or {}
    today = tracker.get("today_played_cache") or {}
    cum = tracker.get("cum") or {}
    excuses = db.get("cw_excuses") or {}

    def _excuse(ptag):
        """
        Причина з терміном. Скільки лишилось — рахує сам бот тими самими
        функціями: власна формула тут неминуче розійшлася б із тією, за якою
        причина насправді згасає.
        """
        rec = excuses.get(ptag)
        if not rec:
            return None
        text = str(rec.get("text") or "").strip()
        if not text:
            return None
        ts = int(rec.get("ts") or 0)
        return {
            "text": text,
            "days_left": cw_excuse_days_remaining(rec),
            "until_ts": ts + excuse_ttl_sec(rec),
            "since_ts": ts,
        }

    rows = []
    for ptag, p in players.items():
        if not p or not p.get("in_clan"):
            continue
        if normalize_tag(p.get("clan_tag") or "") != tag:
            continue
        ptag = normalize_tag(ptag)
        rows.append(
            {
                "tag": ptag,
                "name": p.get("name") or ptag,
                "role": str(p.get("role") or "member").lower(),
                "cl": int(p.get("collection_level") or 0),
                # значок CL — бейдж колекції гравця з щоденного знімка (player_history, 20.10.2026)
                "cl_icon": (lambda k: f"/pbadge/{k}.png" if k else "")(
                    (archive_store.player_history_for(ptag) or {}).get("cli")),
                "king": int(p.get("king_level") or 0),
                "trophies": int(p.get("trophies") or 0),
                # 🔥 бойові дні КВ поспіль із 4/4 (clan_bot/cw_streak.py)
                "streak": _cw_streak.get(db, ptag),
                "tg": p.get("tg"),
                "dm": _dm_status(p),
                "dm_cw": _dm_pref_cw(p),
                "decks_today": int(today.get(ptag, 0) or 0),
                "decks_race": int(cum.get(ptag, 0) or 0),
                "excuse": _excuse(ptag),
                "joined_ts": _joined_ts(ptag, tag),
                "from_clan": (
                    (db.get("clans") or {}).get(normalize_tag(p.get("prev_clan_tag") or "")) or {}
                ).get("name"),
                # Свій акаунт (усі свої в цьому клані) — у «Складі» підсвічується (власник, 13.10.2026).
                "me": my_uid is not None and p.get("telegram_user_id") == my_uid,
            }
        )
    rows.sort(key=lambda r: (-r["cl"], r["name"].lower()))
    return {
        "clan_tag": tag,
        "clan_name": conf.get("name") or tag,
        "lang": conf.get("language") or "uk",
        "race_day": tracker.get("d") or 0,
        # Скільки днів можна дати причині — вирішує бот, а не верстка: інакше
        # межа жила б у двох місцях і колись розійшлась би.
        "excuse_days": list(range(CW_EXCUSE_DAYS_MIN, CW_EXCUSE_DAYS_MAX + 1)),
        "excuse_text_max": miniapp_queue.EXCUSE_TEXT_MAX,
        # Гравцю зрізаємо соручі поля — зокрема ЧУЖІ причини пропуску.
        "rows": strip_for_player(rows, is_staff),
        "is_staff": is_staff,
    }


@app.get("/api/reports/history")
def get_history_report(chat_id: str, request: Request):
    """Рух складу за 7 днів — читається з журналу бота, без звернень до API гри."""
    _uid, tag, conf = _admin_ctx(request, chat_id)
    import time

    from clan_bot.handlers_commands import _member_history_group_by_player

    cutoff = int(time.time()) - 7 * 24 * 3600
    events = [
        e
        for e in (archive_store.member_events())
        if normalize_tag(e.get("clan_tag")) == tag and int(e.get("ts") or 0) >= cutoff
    ]
    events.sort(key=lambda e: int(e.get("ts") or 0))
    buckets, short_stint = _member_history_group_by_player(events, tag)
    clans = db.get("clans") or {}

    def _rows(key):
        out = []
        for ts, name, cycles, ptag, dest in buckets[key]:
            out.append(
                {
                    "ts": ts,
                    "name": name,
                    "cycles": cycles,
                    "tag": ptag,
                    "dest": dest,
                    "dest_name": (clans.get(dest) or {}).get("name") if dest else None,
                }
            )
        return out

    return {
        "available": True,
        "short_stint": short_stint,
        "new": _rows("new"),
        "returned": _rows("returned"),
        "left": _rows("left"),
        "rotated": _rows("rotated"),
    }


# ------------------------------------------------------------- КВ-колоди

# Скільки архетипів віддаємо на екран. У знімку їх 120 — це запас для
# складача наборів; списку вистачає меншого, а зайві 60 їдуть у кожен запит.
DECKS_ON_SCREEN = 60
# У Ranked показуємо все, що набрало поріг ігор (знімок уже відсіяв решту,
# див. RANKED_MIN_USES). Стеля лише запобіжник від роздутого знімка: 268
# архетипів на 1000 гравцях від 5 ігор (заміряно 17.09.2026) поміщаються з запасом.
RANKED_ON_SCREEN = 400


@app.get("/cards/{fp}.png")
def cards_sprite(fp: str):
    """
    Спрайт із картинками карток: усі варіанти арту в одному PNG.

    Ім'я містить відбиток набору карток, тож вміст за цією адресою НІКОЛИ не
    змінюється — новий набір дає нову адресу. Тому кешувати можна надовго, і
    саме через це сторінку віддають із `no-store`, а картинки навпаки.
    """
    # Відбиток — шістнадцятковий хеш, у неповної збірки з суфіксом через дефіс
    # (див. `card_catalog._partial_fp`). Перевіряємо, бо інакше це шлях у чужу теку.
    if not fp or len(fp) > 32 or any(c not in "0123456789abcdef-" for c in fp):
        raise HTTPException(status_code=404, detail="Невідомий набір карток")
    from clan_bot.card_catalog import sprite_path

    path = sprite_path(fp)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Спрайт ще не зібрано")
    return _immutable_file(path, "image/png")


# Той самий спрайт у WebP: 2.1 МБ PNG → ~0.4 МБ (заміряно на бойовому спрайті,
# 1176×1414). Робимо один раз і кладемо поруч; сторінка бере WebP лише там, де
# браузер уміє (image-set), решта — PNG як і раніше.
SPRITE_WEBP_QUALITY = 88
_webp_lock = __import__("threading").Lock()


@app.get("/cards/{fp}.webp")
def cards_sprite_webp(fp: str):
    if not fp or len(fp) > 32 or any(c not in "0123456789abcdef-" for c in fp):
        raise HTTPException(status_code=404, detail="Невідомий набір карток")
    from clan_bot.card_catalog import sprite_path

    png = sprite_path(fp)
    if not os.path.isfile(png):
        raise HTTPException(status_code=404, detail="Спрайт ще не зібрано")
    webp = png[:-4] + ".webp"
    if not os.path.isfile(webp) or os.path.getmtime(webp) < os.path.getmtime(png):
        with _webp_lock:
            if not os.path.isfile(webp) or os.path.getmtime(webp) < os.path.getmtime(png):
                try:
                    from PIL import Image

                    tmp = webp + ".tmp"
                    Image.open(png).save(tmp, "WEBP", quality=SPRITE_WEBP_QUALITY, method=4)
                    os.replace(tmp, webp)
                except Exception as e:  # noqa: BLE001 — сторінка візьме PNG
                    logger.warning(f"sprite webp {fp}: {e}")
                    raise HTTPException(status_code=404, detail="WebP недоступний")
    return _immutable_file(webp, "image/webp")


def _immutable_file(path, media_type):
    with open(path, "rb") as f:
        data = f.read()
    return Response(
        content=data,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


@app.get("/api/deck_season")
def get_deck_season(chat_id: str, kind: str, key: str, request: Request):
    """
    Мета одного минулого сезону з архіву.

    Права ті самі, що й на поточну мету (`_view_ctx`): це ті самі колоди, лише
    старші. Ключ і вид перевіряє `archive_store` — інакше це шлях у чужу теку.
    """
    _uid, _tag, _conf, _is_staff = _view_or_guest(request, chat_id)
    from clan_bot import archive_store
    snap = archive_store.season_snapshot(kind, key)
    if not snap or not snap.get("arch"):
        raise HTTPException(status_code=404, detail="Такого сезону в архіві немає")
    cap = RANKED_ON_SCREEN if kind == "ranked" else DECKS_ON_SCREEN
    # Сила колод — за архетипами КВ-мети: свого сезону для «Мети КВ», поточної для топ-1000 (у Ranked інша гра).
    from clan_bot import set_rank
    meta_arch = snap.get("arch") if kind != "ranked" else (archive_store.deck_meta() or {}).get("arch")
    _sets = set_rank.ranked_cached(snap.get("war_sets"), meta_arch, ("season", kind, key, snap.get("generated")))
    return {"kind": kind, "key": key,
            "generated": snap.get("generated"), "since": snap.get("since"),
            "season_day": snap.get("season_day"), "season_start": snap.get("season_start"),
            "season_end": snap.get("season_end"), "partial": bool(snap.get("partial")),
            "battles": snap.get("battles"), "full_share": snap.get("full_share"),
            "players": snap.get("players"), "season": snap.get("season"),
            "min_uses": snap.get("min_uses"),
            "arch": (snap.get("arch") or [])[:cap],
            "war_sets": _sets}


def _arch_with_moves(arch):
    """▲/▼ біля колод (24.11.2026): зсув популярності архетипу за тиждень (card_trend.arch_moves)."""
    try:
        from clan_bot import card_trend

        mv = card_trend.arch_moves(archive_store.card_trend(), arch)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"arch moves: {e}")
        mv = {}
    if not mv:
        return arch
    from clan_bot.card_trend import arch_key

    return [dict(a, mv=mv.get(arch_key(a))) if mv.get(arch_key(a)) else a for a in arch]


@app.get("/api/decks")
def get_decks(chat_id: str, request: Request):
    """
    Мета КВ-колод і колоди своїх гравців.

    Читає ГОТОВИЙ знімок, зібраний уночі, і нічого не рахує на запиті: прохід
    по топ-кланах це тисячі звернень до API гри й хвилини часу.

    Порожньо тут — не збій, а «збирач ще не відпрацював»: історії заднім
    числом немає, перший знімок з'являється після першого проходу. Тому
    відповідь чесно каже `available: false`, а вкладка в такому разі просто
    не показується.

    Колоди гравців НЕ ховаємо від звичайного гравця: у самій грі склад чужої
    колоди видно кожному, хто відкриє профіль однокланівця. Зрізати тут нічого
    — на відміну від причин пропуску, які людина писала боту особисто.
    """
    uid, tag, conf, _is_staff = _view_or_guest(request, chat_id)
    clan_name = conf.get("name") or tag
    lang = conf.get("language") or (db.get("pm_ui_lang") or {}).get(str(uid)) or "uk"
    from clan_bot import archive_store, card_trend
    from clan_bot.card_catalog import load_index
    from clan_bot.deck_meta import MIN_WINRATE_SAMPLE

    snap = archive_store.deck_meta()
    if not snap or not snap.get("arch"):
        return {"available": False, "clan_name": clan_name, "lang": lang,
                "reason": "Мета колод ще не зібрана"}

    sprite = load_index(snap.get("cards_fp") or "") or {}
    if not sprite.get("index"):
        # Знімок є, а картинок немає — показувати колоди самими номерами нема
        # сенсу. Краще чесно сказати, ніж малювати порожні клітинки.
        return {"available": False, "clan_name": clan_name, "lang": lang,
                "reason": "Картинки карток ще не зібрані"}

    own = (archive_store.own_decks_for(tag) or {}) if tag else {}
    ranked = archive_store.ranked_decks() or {}
    # Порядок сетів — сила колод у КВ-меті + актуальність + гравець (clan_bot/set_rank.py, 28.09.2026).
    from clan_bot import set_rank
    war_sets = set_rank.ranked_cached(
        ranked.get("war_sets"), snap.get("arch"), ("ranked", ranked.get("generated"), snap.get("generated")))
    world_sets = set_rank.ranked_cached(snap.get("war_sets"), snap.get("arch"), ("world", snap.get("generated")))
    players = []
    names = db.get("players") or {}
    # Порядок «Наших» — від кращої аналітики КВ до гіршої (власник, 20.10.2026), як у /rating.
    from clan_bot.analytics import analytics_thresholds as _own_th
    _own_thr = _own_th((db.get("clans") or {}).get(tag)) if tag else (150, 175)
    an = {normalize_tag(r.get("tag") or ""): r.get("analytics")
          for r in ((archive_store.rating_for(tag) or {}).get("rows") or []) if tag}
    for ptag, decks in (own.get("players") or {}).items():
        norm = normalize_tag(ptag)
        players.append({
            "tag": norm,
            "name": (names.get(norm) or {}).get("name") or norm,
            "decks": decks,
            "an": an.get(norm),
        })
    players.sort(key=lambda p: (p["an"] is None, -(p["an"] or 0), -sum(d.get("uses", 0) for d in p["decks"])))

    return {
        "available": True,
        "clan_name": clan_name,
        "lang": lang,
        "generated": snap.get("generated"),
        "clans": snap.get("clans"),
        "battles": snap.get("battles"),
        "obs": snap.get("obs"),
        "unique": snap.get("unique"),
        "full_share": snap.get("full_share"),
        # Від якого моменту рахувались бої й котрий день сезону. Без цього
        # «мета не міняється» не перевірити — лише гадати.
        "since": snap.get("since"),
        "season_day": snap.get("season_day"),
        "min_sample": MIN_WINRATE_SAMPLE,
        "sprite": {
            "url": f"/cards/{snap.get('cards_fp')}.png",
            "w": sprite.get("w"), "h": sprite.get("h"),
            "cols": sprite.get("cols"), "index": sprite.get("index"),
            # Рядки потрібні верстці, щоб різати спрайт відсотками, а не
            # пікселями: інакше вісім карток колоди не влазять у вузький екран.
            "rows": sprite.get("rows"),
        },
        "catalog": snap.get("catalog") or {},
        "support": snap.get("support") or [],
        # 🔥 Підсилені картки сезону й офіційні бафи / нерфи (clan_bot/season_cards.py) — для підбору під прокачку.
        "season_cards": _season_cards.current(db),
        "top100": _top100_payload(),
        "channel": _news_channel_link(),
        "arch": _arch_with_moves((snap.get("arch") or [])[:DECKS_ON_SCREEN]),
        # «за сезон з …» під заголовком (24.11.2026): знімок накопичує весь сезон — рух видно в ▲/▼
        "meta_since": snap.get("since"), "meta_generated": snap.get("generated"),
        # Справжні КВ-сети гравців топ-50 кланів КВ (deck_meta_run.clan_war_sets), за надійним %.
        "war_sets": world_sets,
        "war_sets_rule": snap.get("war_sets_rule") or {},
        "cardstat": snap.get("cards") or [],
        "evo": snap.get("evo") or [],
        "sig": snap.get("sig") or [],
        # Ranked — ОКРЕМИЙ знімок, а не частина мети КВ. Спрайт і каталог у
        # них спільні (той самий нічний прохід), тож тут лише самі колоди.
        "ranked": {"generated": ranked.get("generated"),
                   "season": ranked.get("season"),
                   "players": ranked.get("players"),
                   "battles": ranked.get("battles"),
                   "obs": ranked.get("obs"),
                   "arch": (ranked.get("arch") or [])[:RANKED_ON_SCREEN],
                   # Справжні КВ-сети тих самих топ-гравців — чим вони воюють.
                   "war_sets": war_sets,
                   "season_day": ranked.get("season_day"),
                   "min_uses": ranked.get("min_uses"),
                   # Нижче цього — «мало ігор» (deck_meta_run.RANKED_FEW_USES); у старих знімках поля немає.
                   "few_uses": ranked.get("few_uses") or 0},
        # Минулі сезони — лише опис; колоди сезону вантажаться окремо, коли
        # людина його відкриває (`/api/deck_season`).
        "seasons": {"world": archive_store.season_list("world"),
                    "ranked": archive_store.season_list("ranked")},
        "own": {"generated": own.get("generated"), "players": players,
                # межі кольору аналітики клану — для значка біля гравця (20.10.2026)
                "low": _own_thr[0], "high": _own_thr[1],
                # Скільки складу прочитали проти скількох показуємо:
                # різницю видно на екрані, інакше відсутні гравці
                # виглядають як загублені нами.
                "scanned": own.get("scanned")},
        # Рух карток за тиждень — з історії, яку щоночі дописує збирач.
        "trend": card_trend.payload(archive_store.card_trend()),
        # Обрані — СВОЇ, за перевіреним id. Кеш відповідей тримає initData у
        # ключі, тож чужі обрані сюди не потраплять.
        "fav": archive_store.deck_favorites(uid),
    }


# Розбір рахується, лише коли змінився архів клану або мета: інакше кожне
# відкриття розбирало б тисячі боїв заново.
_matchups_memo = {}


@app.get("/api/matchups")
def get_matchups(chat_id: str, request: Request):
    """
    Проти яких колод клан виграє й програє — з накопичених КВ-боїв 1 на 1.

    Окремим запитом, а не в `/api/decks`: вкладка колод відкривається часто, а
    цей розбір потрібен лише на своєму підфільтрі. Як і «Наші», відкрито й
    звичайному гравцю: рахунок проти колод — не особисте.
    """
    _uid, tag, _conf, _is_staff = _view_ctx(request, chat_id)
    from clan_bot import archive_store, matchups

    snap = archive_store.deck_meta() or {}
    names = {normalize_tag(t): (p or {}).get("name")
             for t, p in (db.get("players") or {}).items()}
    rec = archive_store.matchups_for(tag)
    stamp = (rec.get("generated"), snap.get("generated"), len(names))
    hit = _matchups_memo.get(tag)
    if hit and hit[0] == stamp:
        return hit[1]
    out = matchups.summary(rec, snap.get("catalog") or {}, names)
    _matchups_memo[tag] = (stamp, out)
    return out


# Стеля рівня картки в грі. API рахує рівні від рідкості (common 16, rare 14,
# epic 11, legendary 8, champion 6), гра показує всіх на одній шкалі до 16.
GAME_MAX_CARD_LEVEL = 16


def own_cards_payload(profile):
    """
    Стиснути профіль гравця до трьох списків: картки, еволюції, вежі.

    Профіль віддає ЛИШЕ ВІДКРИТІ картки — заміряно на живих акаунтах:
    847 кубків → 22 картки зі 122 і жодного чемпіона, 1779 → 41, 2221 → 58,
    наші гравці → усі 122 і вісім чемпіонів. Тобто відсутність картки в списку
    і означає «в акаунті її ще немає». Саме через це копіювання мета-колоди
    мовчки давало порожній слот: гра вставляє тільки доступне, а сказати про це
    було нікому.

    `evolutionLevel` тут — сходинка, яку людина ВІДКРИЛА (скільки їх у картки
    буває взагалі, каже `maxEvolutionLevel`). Просити в посиланні більше за неї
    немає сенсу.

    Повертаємо номери, а не назви: назви в застосунку вже є в каталозі колод,
    а другий їх список довелось би тримати однаковим.

    **Рівень переводимо в ігровий.** API віддає його ВІДНОСНО РІДКОСТІ, і межі
    різні: common 16, rare 14, epic 11, legendary 8, champion 6 (заміряно на
    живому `/cards`). У грі ж усі картки на одній шкалі до 16. Тому
    `рівень + 16 − maxLevel`: без цього легендарка 8 рівня (тобто максимальна)
    виглядала б слабшою за звичайну картку 10 рівня.
    """
    cards, evo, lvl_out = [], [], []
    for card in (profile or {}).get("cards") or []:
        try:
            cid = int(card.get("id"))
        except (TypeError, ValueError):
            continue
        cards.append(cid)
        lvl = int(card.get("evolutionLevel", 0) or 0)
        if lvl > 0:
            evo.append([cid, lvl])
        level = int(card.get("level", 0) or 0)
        top = int(card.get("maxLevel", 0) or 0)
        if level > 0:
            # Немає maxLevel — беремо як є: помилитись на рідкості краще, ніж
            # викинути картку зі шкали зовсім.
            lvl_out.append([cid, level + (GAME_MAX_CARD_LEVEL - top) if top else level])
    towers = []
    for card in (profile or {}).get("supportCards") or []:
        try:
            towers.append(int(card.get("id")))
        except (TypeError, ValueError):
            continue
    return {"cards": cards, "evo": evo, "tt": towers, "lvl": lvl_out}


def _acc_pref(request, user_id):
    """
    Акаунт, який людина обрала в застосунку (`?acc=`, перемикач «Мої акаунти»; 28.09.2026) — лише
    якщо він справді її: серед прив'язаних у складі або прив'язаних, що зараз поза кланами бота.
    Доти «Колоди» брали акаунт у відкритому клані, а без нього — перший за абеткою, і в людини з
    двома акаунтами показувались картки не того, який вона обрала.
    """
    want = normalize_tag((request.query_params.get("acc") or "") if request is not None else "")
    if not want:
        return ""
    mine = {a["tag"] for a in _linked_accounts(user_id)} | set(_ex_linked_tags(user_id))
    return want if want in mine else ""


# 👤 «Для кого» у «Колодах» (08.10.2026): картки іншого гравця за тегом (`?for=`) — тімейта чи друга. Картки в
# грі публічні, тож дозволено будь-кому; ліміт — на РІЗНІ теги за годину (повторні запити того самого тега
# йдуть із кешу профілю, PLAYER_API_CACHE_TTL_SEC), щоб бот не став безкоштовним посередником до API гри.
FOR_TAGS_PER_HOUR = 30
_FOR_SEEN = {}
_FOR_LOCK = threading.Lock()


def _for_tag(request, user_id):
    """Тег із `?for=` або ''. Забагато різних тегів за годину — 429."""
    from clan_bot import guest as _guest

    want = _guest.norm((request.query_params.get("for") or "") if request is not None else "")
    if not want or not _guest.TAG_RE.match(want):
        return ""
    now = time.time()
    with _FOR_LOCK:
        seen = {t: ts for t, ts in (_FOR_SEEN.get(int(user_id)) or {}).items() if now - ts < 3600}
        if want not in seen and len(seen) >= FOR_TAGS_PER_HOUR:
            raise HTTPException(status_code=429, detail="Забагато різних гравців за годину — спробуй пізніше")
        seen.setdefault(want, now)
        _FOR_SEEN[int(user_id)] = seen
        if len(_FOR_SEEN) > 5000:
            for k in [k for k, v in _FOR_SEEN.items() if not v or now - max(v.values()) >= 3600]:
                _FOR_SEEN.pop(k, None)
    return want


def _own_player_tag(user_id, clan_tag, request=None):
    """
    Чий склад карток показувати: «для кого» (`?for=`) → обраний → акаунт у ЦЬОМУ клані → будь-який свій →
    гостьовий → останній відомий.
    """
    from clan_bot import guest as _guest

    return (_for_tag(request, user_id)
            or _acc_pref(request, user_id)
            or (player_tag_in_clan(user_id, clan_tag) if clan_tag else None)
            or next((a["tag"] for a in _linked_accounts(user_id)), None)
            or next(iter(_guest.get_tags(db, user_id)), None)
            or next(iter(_ex_linked_tags(user_id)), None))


def _picks_param(raw):
    """«26000001:1,28000004» → {(26000001, 1), (28000004, 0)} — картка й сходинка (ево 1, герой 2)."""
    out = set()
    for part in str(raw or "").split(","):
        cid, _, art = part.strip().partition(":")
        if cid.isdigit() and len(cid) <= 9 and (not art or art in ("0", "1", "2")):
            out.add((int(cid), int(art or 0)))
    return out


def _ids_param(raw):
    """«26000001,28000004» → {26000001, 28000004}; сміття мовчки відкидаємо (це лише фільтр)."""
    out = set()
    for part in str(raw or "").split(","):
        part = part.strip()
        if part.isdigit() and len(part) <= 9:
            out.add(int(part))
    return out


@app.get("/api/myset")
def get_my_set(chat_id: str, request: Request, target: int = 0, src: str = "world", cards: str = "",
               ban: str = ""):
    """
    🎯 «Мій сет» (clan_bot/my_set.py): найдешевші тобі колоди й сети класичної мети — золото й копії до
    цільового рівня. Рахує сервер, одна логіка з середовим повідомленням «Твій сет на війну».

    Індекси колод — у ТОМУ Ж списку `arch`, що віддає `/api/decks` (перші DECKS_ON_SCREEN).
    """
    from clan_bot import my_set, upgrade_cost

    user_id, tag, _conf, _is_staff = _view_or_guest(request, chat_id)
    player_tag = _own_player_tag(user_id, tag, request)
    if not player_tag:
        return {"known": False, "reason": "no_link"}
    profile = player_api_request(player_tag)
    if not profile or not profile.get("cards"):
        return {"known": False, "reason": "api"}
    # Джерело — «Мета КВ» (світ, топ-50 кланів) або «Топ світу 1000» (Ranked). Індекси — у тому ж
    # списку, що бачить застосунок: перші DECKS_ON_SCREEN / RANKED_ON_SCREEN, як у /api/decks.
    kind = "ranked" if src == "ranked" else "world"
    snap = (archive_store.ranked_decks() if kind == "ranked" else archive_store.deck_meta()) or {}
    arch = (snap.get("arch") or [])[:RANKED_ON_SCREEN if kind == "ranked" else DECKS_ON_SCREEN]
    if not arch:
        return {"known": False, "reason": "no_meta"}
    past = [archive_store.season_snapshot(kind, s["key"]).get("arch") or []
            for s in archive_store.season_list(kind)]
    catalog = (archive_store.deck_meta() or {}).get("catalog") or snap.get("catalog") or {}
    own = my_set.own_from_profile(profile)
    rarity_of = lambda cid: str((catalog.get(str(cid)) or [None, None, "common"])[2] or "common")  # noqa: E731
    inc = _picks_param(cards)
    out = my_set.plan(arch, past, own, target or None, rarity_of=rarity_of, include=inc, ban=_ids_param(ban))
    out["src"] = kind
    if inc and not out.get("matches"):
        # У цій вкладці сету з усіма обраними немає — підказати, чи є він в іншій (мета ↔ топ-1000).
        other = "world" if kind == "ranked" else "ranked"
        osnap = (archive_store.ranked_decks() if other == "ranked" else archive_store.deck_meta()) or {}
        oarch = (osnap.get("arch") or [])[:RANKED_ON_SCREEN if other == "ranked" else DECKS_ON_SCREEN]
        opast = [archive_store.season_snapshot(other, s["key"]).get("arch") or []
                 for s in archive_store.season_list(other)]
        out["other_src"] = other
        out["other_matches"] = my_set.plan(oarch, opast, own, out["target"], rarity_of=rarity_of,
                                           include=inc, ban=_ids_param(ban))["matches"] if oarch else 0
    out.update(known=True, seasons=len(past) + 1, max=upgrade_cost.MAX_LEVEL, min=my_set.MIN_TARGET)
    return out


@app.get("/api/deckcost")
def get_deck_cost(chat_id: str, request: Request, ids: str = "", target: int = 0):
    """
    Картка колоди (27.09.2026): скільки золота й копій бракує на кожну з восьми карток до рівня
    `target` (типово — як у «мій сет»). Своя картка — з профілю гри, як і в /api/myset.
    """
    from clan_bot import my_set

    user_id, tag, _conf, _is_staff = _view_or_guest(request, chat_id)
    player_tag = _own_player_tag(user_id, tag, request)
    if not player_tag:
        return {"known": False, "reason": "no_link"}
    profile = player_api_request(player_tag)
    if not profile or not profile.get("cards"):
        return {"known": False, "reason": "api"}
    # До 32 карток: картка СЕТУ (чотири колоди) рахує все одним запитом (28.09.2026).
    want = [i for i in (int(x) for x in str(ids or "").split(",") if x.strip().isdigit())][:32]
    own = my_set.own_from_profile(profile)
    tgt = max(my_set.MIN_TARGET, min(my_set.MAX_TARGET, int(target))) if target else my_set.default_target(own)
    catalog = (archive_store.deck_meta() or {}).get("catalog") or {}
    rar = lambda cid: str((catalog.get(str(cid)) or [None, None, "common"])[2] or "common")  # noqa: E731
    from clan_bot import upgrade_cost as uc

    rows = []
    for cid in want:
        lvl, cnt, r = own.get(cid, (0, 0, rar(cid)))
        g, c = uc.cost(r, lvl, cnt, tgt)
        rows.append([cid, lvl, tgt, g, c])
    return {"known": True, "target": tgt, "min": my_set.MIN_TARGET, "max": my_set.MAX_TARGET,
            "gold": sum(r[3] for r in rows), "cards": sum(r[4] for r in rows), "rows": rows}


@app.get("/api/my_cards")
def get_my_cards(chat_id: str, request: Request):
    """
    Що з колоди людина справді збере: її власні картки й еволюції.

    Окремим запитом, а не всередині `/api/decks`: та вкладка малюється з
    готового нічного знімка й до API гри не ходить ЗОВСІМ, а профіль гравця —
    це 0.3–1 с мережі. Тому вкладка відкривається як раніше, а позначки
    з'являються за мить після неї.

    Свій профіль і тільки свій: тег беремо з прив'язки за `telegram_user_id`,
    а не з адреси запиту. Чужий склад карток нікого не стосується, та й
    показувати його нема де.

    Немає прив'язаного ігрового акаунта (або API гри мовчить) — відповідь чесно
    каже `known: false`, і застосунок просто нічого не позначає. Вигадати, чого
    в людини немає, гірше за мовчання.
    """
    user_id, tag, _conf, _is_staff = _view_or_guest(request, chat_id)
    # Порядок відступу: акаунт у ЦЬОМУ клані → будь-який свій у складі (сорук дивиться чужий клан)
    # → гостьовий тег → останній відомий свій (_own_player_tag). Картки публічні, а «Моя прокачка» без них зникає.
    player_tag = _own_player_tag(user_id, tag, request)
    if not player_tag:
        return {"known": False, "reason": "no_link"}
    profile = player_api_request(player_tag)
    if not profile or not profile.get("cards"):
        return {"known": False, "reason": "api"}
    out = own_cards_payload(profile)
    out["tag"], out["name"] = normalize_tag(player_tag), profile.get("name") or ""   # для плашки «для кого»
    out["king"] = int(profile.get("kingTowerLevel") or 0)   # 🔥 підсилені картки грають на рівні вежі
    out["cl"] = int(profile.get("collectionLevel") or 0)     # від DK_FULL_CL — сет без «затички»
    out["known"] = True
    return out


# ------------------------------------------------------------- Мій профіль

# Для локального прев'ю: API гри звідси відповідає 403 (токен прив'язаний до IP
# сервера), тож профіль і журнал беремо з файла. У проді змінної немає.
DEV_PLAYER_JSON = os.environ.get("MINIAPP_DEV_PLAYER_JSON") if DEV_USER_ID else None


def _ex_linked_tags(user_id):
    """
    Теги, прив'язані до ЦІЄЇ людини, власник яких зараз не в складі жодного клану бота.

    Прив'язка переживає вихід із клану, а «мої акаунти» рахуються лише зі складу — тож людина, що
    вийшла з клану (або чий клан відключили), миттєво ставала в застосунку гостем без нічого:
    ні профілю, ні історії, ні «Моєї прокачки» (користувач 26.09.2026). Кланового контексту їй і
    справді більше не належить, а свій профіль — цілком: бот однаково знає, чий це акаунт.

    Нічого не записуємо: це лише запасний тег для показу. Повернеться в клан — профіль стане
    звичайним сам, бо акаунт знову буде у складі.
    """
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return []
    return [normalize_tag(ptag) for ptag, p in (db.get("players") or {}).items()
            if p and not p.get("in_clan") and p.get("telegram_user_id") == uid]


def _linked_accounts(user_id):
    """
    Ігрові акаунти цієї людини в кланах бота — за `telegram_user_id`.

    Двоє в одної людини — не рідкість (12 людей зі 213, заміряно 13.09.2026),
    звідси й перемикач у шапці профілю. Лише ті, хто зараз у складі: вийшов із
    клану — бот його більше не звіряє, і дані про нього застаріли б мовчки.
    """
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return []
    clans = db.get("clans") or {}
    out = []
    for ptag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan") or p.get("telegram_user_id") != uid:
            continue
        ctag = normalize_tag(p.get("clan_tag") or "")
        conf = clans.get(ctag) or {}
        out.append({
            "tag": normalize_tag(ptag),
            "name": p.get("name") or normalize_tag(ptag),
            "clan_tag": ctag,
            "clan_name": conf.get("name") or ctag,
            # Куди перемкнути застосунок, коли людина обирає цей акаунт (клан іде за акаунтом).
            "chat_id": str(conf.get("main_chat_id") or "") or None,
        })
    out.sort(key=lambda a: a["name"].lower())
    return out


def _dev_player(tag):
    try:
        raw = json.loads(Path(DEV_PLAYER_JSON).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None, None
    return raw.get("profile"), raw.get("battlelog")


def _profile_ours(ptag, clan_tag, uid, training=None, lang="uk"):
    """
    Наше, чого в грі немає: КВ сьогодні, причина, місце в аналітиці, свої
    КВ-колоди, особисто «проти колод», обрані.

    Тільки для СВОГО акаунта: причина пропуску — текст, який людина писала
    боту особисто, і показуємо його лише їй самій.
    """
    from clan_bot import matchups, player_profile
    from clan_bot.analytics import analytics_thresholds
    from clan_bot.cw_excuse import cw_excuse_days_remaining, excuse_ttl_sec

    tracker = (db.get("cw_deck_tracker") or {}).get(clan_tag) or {}
    today = tracker.get("today_played_cache") or {}
    cum = tracker.get("cum") or {}
    rec = (db.get("cw_excuses") or {}).get(ptag) or {}
    excuse = None
    if str(rec.get("text") or "").strip():
        ts = int(rec.get("ts") or 0)
        excuse = {"text": str(rec["text"]).strip(),
                  "days_left": cw_excuse_days_remaining(rec),
                  "until_ts": ts + excuse_ttl_sec(rec)}

    rating = archive_store.rating_for(clan_tag) or {}
    place = player_profile.rating_place(rating.get("rows"), ptag)
    try:                    # ▲▼ на скільки місць змінився за тиждень (clan_bot/rating_moves.py)
        from clan_bot import rating_moves

        _mv = rating_moves.moves(clan_tag, rating.get("rows") or [], rating.get("period_meta"))
        move = _mv.get(ptag) if _mv else None
    except Exception:  # noqa: BLE001
        move = None

    own = archive_store.own_decks_for(clan_tag) or {}
    my_cw = None
    cw_src = "log"
    for t, decks in (own.get("players") or {}).items():
        if normalize_tag(t) == ptag:
            my_cw = decks
            break
    if not my_cw:      # у журналі КВ-боїв уже немає — з архіву боїв 1 на 1 за 28 днів (16.10.2026)
        my_cw = matchups.player_decks(archive_store.matchups_for(clan_tag), ptag) or None
        cw_src = "battles"

    snap = archive_store.deck_meta() or {}
    vs = matchups.personal(archive_store.matchups_for(clan_tag), snap.get("catalog") or {}, ptag)
    fav = archive_store.deck_favorites(uid) or {}

    return {
        "clan_tag": clan_tag,
        "clan_name": ((db.get("clans") or {}).get(clan_tag) or {}).get("name") or clan_tag,
        # Тренувальні дні: колоди КВ не рахуються, і «0/4 сьогодні» лише лякало б.
        # None — API не відповів; тоді показуємо колоди, як і раніше.
        "training": training,
        "joke": _training_joke(lang, uid) if training else None,
        "race_day": tracker.get("d") or 0,
        "decks_today": int(today.get(ptag, 0) or 0),
        "decks_race": int(cum.get(ptag, 0) or 0),
        "excuse": excuse,
        "rating": {
            "generated": rating.get("generated"),
            "place": place["place"] if place else None,
            "of": place["of"] if place else len(rating.get("rows") or []),
            "row": place["row"] if place else None,
            "move": move,
            **dict(zip(("low", "high"), analytics_thresholds((db.get("clans") or {}).get(clan_tag)))),
        },
        "cw_decks": my_cw,
        "cw_decks_src": cw_src,
        "cw_decks_generated": own.get("generated"),
        "vs": vs,
        "fav": {"decks": len(fav.get("decks") or []), "sets": len(fav.get("sets") or [])},
        "trend": _safe_player_trend(clan_tag, ptag),
    }


def _safe_player_trend(clan_tag, ptag):
    try:
        from clan_bot import player_trends

        return player_trends.for_player(clan_tag, ptag)
    except Exception as e:  # noqa: BLE001
        logger.warning("тренд гравця %s: %s", ptag, e)
        return None


def _training_joke(lang, uid):
    from clan_bot.cr_jokes import joke_of_day

    return joke_of_day(lang, time.strftime("%Y-%m-%d"), str(uid))


@app.get("/api/profile")
def get_profile(chat_id: str, request: Request, tag: str = "", lang: str = "uk"):
    """
    «Мій профіль»: дані гри про гравця плюс наш КВ-контекст.

    Свій — будь-який із прив'язаних акаунтів людини (перемикач у шапці), і
    тоді з нашим контекстом. Чужий — лише те, що і так видно в грі, і лише
    тому, хто сам має доступ до цього клану: інакше це був би відкритий
    посередник до API гри з нашим токеном.

    Два звернення до гри (профіль і журнал боїв) ідуть паралельно. Журнал не
    відповів — профіль однаково показуємо, без боїв.
    """
    from clan_bot import player_profile
    from clan_bot.clan_api import player_battlelog_request
    from clan_bot.display_names import normalize_player_display_name

    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    accounts = _linked_accounts(uid)
    own_tags = {a["tag"] for a in accounts}
    want = normalize_tag(tag) if tag else ""
    # Прив'язані, що зараз поза складом кланів бота (перейшов між кланами, а новий ще не синхронізовано;
    # вийшов з клану). Раніше вони просто зникали з «Моїх акаунтів» (28.09.2026) — тепер лишаються в
    # перемикачі з позначкою, а профіль показує дані гри.
    out_tags = [t for t in _ex_linked_tags(uid) if t not in own_tags] if accounts else []
    names = db.get("players") or {}
    accounts_out = [{"tag": t, "name": (names.get(t) or {}).get("name") or t, "out": True} for t in out_tags]
    if not want and accounts:
        want = _acc_pref(request, uid)

    from clan_bot import guest as _guest

    # Своїх гостьових тегів немає, але людина колись була прив'язана — показуємо її акаунт,
    # а не порожнечу: див. `_ex_linked_tags`.
    guest_tags = _guest.get_tags(db, uid) or (_ex_linked_tags(uid) if not accounts else [])
    guest_view = False
    if not accounts and guest_tags and (not want or want in guest_tags):
        # Гість: лише ігрові дані свого гостьового акаунта, нічого кланового.
        want = want or guest_tags[0]
        _l, prof_limit = _guest_limits()
        if not prof_limit.allow(int(uid)):
            raise HTTPException(status_code=429, detail="Забагато запитів — спробуй трохи згодом")
        own, guest_view = False, True
    elif want and want in out_tags:
        own = False          # свій, але зараз поза кланами: лише дані гри, без кланового контексту
    elif want and want not in own_tags:
        if not player_profile.TAG_RE.match(want):
            raise HTTPException(status_code=400, detail="Невірний тег гравця")
        _view_ctx(request, chat_id)
        own = False
    else:
        if not accounts:
            return {"linked": False, "accounts": [], "guest_tags": guest_tags}
        if not want:
            # Спершу акаунт у клані, з яким відкритий застосунок.
            try:
                here, _conf = _clan_conf_for_chat(chat_id)
            except HTTPException:
                here = ""
            want = next((a["tag"] for a in accounts if a["clan_tag"] == here), accounts[0]["tag"])
        own = True

    acc = next((a for a in accounts if a["tag"] == want), None) if own else None
    acc_conf = (db.get("clans") or {}).get(acc["clan_tag"]) if acc else None
    training = None
    if DEV_PLAYER_JSON:
        profile, battlelog = _dev_player(want)
    else:
        pool = ThreadPoolExecutor(max_workers=3)
        try:
            f_profile = pool.submit(player_api_request, want)
            f_log = pool.submit(player_battlelog_request, want)
            # Чи зараз тренування — третім паралельним запитом і з кешем на 60 с.
            f_train = pool.submit(_is_training_cached, acc["clan_tag"], acc_conf) if acc_conf else None
            profile = f_profile.result()
            try:
                battlelog = f_log.result()
            except Exception as e:  # noqa: BLE001 — без боїв профіль однаково корисний
                logger.debug(f"profile battlelog {want}: {e}")
                battlelog = None
            try:
                training = f_train.result() if f_train else None
            except Exception as e:  # noqa: BLE001
                logger.debug(f"profile training {want}: {e}")
                training = None
        finally:
            pool.shutdown(wait=False)

    game = None
    if profile and profile.get("tag"):
        snap = archive_store.deck_meta() or {}
        game = player_profile.game_payload(
            profile, battlelog if isinstance(battlelog, list) else None,
            player_profile.catalog_card_count(snap.get("catalog")),
            normalize_player_display_name)

    ours = None
    if own:
        ours = _profile_ours(want, acc["clan_tag"], uid, training, "en" if lang == "en" else "uk")

    # Історія — лише для гравців наших кланів: знімає її бот раз на добу.
    from clan_bot import player_history

    hist_rec = archive_store.player_history_for(want)
    digest = None
    if own:
        from clan_bot import weekly_digest

        digest = {"on": weekly_digest.is_enabled(db, uid), "fmt": weekly_digest.get_fmt(db, uid),
                  "dm": ((db.get("dm_unreachable") or {}).get(str(uid)) or {}).get("reason")}
    return {
        "guest": guest_view,
        "guest_tags": guest_tags,
        "link_offer": _link_offer(uid, want),
        "digest": digest,
        "linked": bool(accounts),
        "own": own,
        "tag": want,
        "accounts": accounts,
        # ⭐ Основний акаунт (clan_bot/main_account.py) — лише коли акаунтів кілька.
        "main_account": __import__("clan_bot.main_account", fromlist=["get"]).get(db, uid) if len(accounts) > 1 else None,
        "accounts_out": accounts_out,
        "out": want in out_tags,
        "game": game,
        "game_error": None if game else "api",
        "ours": ours,
        "history": player_history.history_payload(hist_rec),
        "ranks": player_history.ranks_payload(archive_store.player_ranks(), hist_rec),
        # 🔥 бойові дні КВ поспіль із 4/4 і рекорд (clan_bot/cw_streak.py).
        "streak": {"n": _cw_streak.get(db, want), "best": _cw_streak.best(db, want)} if want else None,
    }


@app.get("/api/guest/lookup")
def guest_lookup(request: Request, tag: str = ""):
    """«Це ти?» — коротка картка акаунта за тегом. Ліміт на людину: це запит до гри."""
    from clan_bot import guest

    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    want = guest.norm(tag)
    if not guest.TAG_RE.match(want):
        raise HTTPException(status_code=400, detail="Це не схоже на ігровий тег")
    lookup, _p = _guest_limits()
    if not lookup.allow(int(uid)):
        raise HTTPException(status_code=429, detail="Забагато пошуків — спробуй за годину")
    profile = _dev_player(want)[0] if DEV_PLAYER_JSON else player_api_request(want)
    if not profile or not profile.get("tag"):
        raise HTTPException(status_code=404, detail="Такого гравця немає")
    return {"card": guest.card(profile)}


@app.post("/api/guest/tags")
async def guest_tags_set(request: Request):
    """
    Гостьові акаунти людини: add / select / remove / replace. Пише бот із черги.

    Особисте, як мова й обрані: лише підпис Telegram. Нічого кланового не дає.
    """
    from clan_bot import guest

    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 300:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    action = str(body.get("action") or "")
    # Той самий розрахунок, що зробить бот, — на копії: відповідь одразу каже, як
    # виглядатиме список, а помилку («не більше 3») людина бачить тут, а не мовчки.
    probe = {guest.KEY: {str(uid): guest.get_tags(db, uid)}}
    ok, res = guest.apply(probe, uid, action, body.get("tag") or "", body.get("old") or "")
    if not ok:
        raise HTTPException(status_code=400, detail=res)
    miniapp_queue.enqueue("guest_tag_set", {"user_id": int(uid), "action": action,
                                            "tag": guest.norm(body.get("tag")), "old": guest.norm(body.get("old"))})
    return {"ok": True, "tags": res}


@app.get("/league/{n}.png")
def league_icon(n: int):
    """Оригінальний значок ліги Path of Legends (1–10) з нашого кешу."""
    from clan_bot.player_profile import league_icon_png

    data = league_icon_png(n)
    if not data:
        raise HTTPException(status_code=404, detail="Значок ліги не знайдено")
    return Response(content=data, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=604800"})


@app.get("/pbadge/{key}.png")
def player_badge_icon(key: str):
    """Бейдж гравця, зменшений до 96 px (гра віддає лише 512 px)."""
    from clan_bot.player_profile import pbadge_png

    data = pbadge_png(key)
    if not data:
        raise HTTPException(status_code=404, detail="Бейдж не знайдено")
    return Response(content=data, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=604800"})


# ------------------------------------------------------ Поділитися профілем

SHARE_DIR = Path(__file__).resolve().parent.parent / "cache" / "share"
SHARE_KEEP_SEC = 3 * 24 * 3600
_SHARE_BOT_USERNAME = {"v": None}


def _bot_username_cached():
    """@ бота для посилання під картинкою. Питаємо Telegram один раз на процес."""
    if _SHARE_BOT_USERNAME["v"] is None:
        try:
            r = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=8).json()
            _SHARE_BOT_USERNAME["v"] = ((r or {}).get("result") or {}).get("username") or ""
        except Exception as e:  # noqa: BLE001
            logger.debug(f"getMe: {e}")
            return ""
    return _SHARE_BOT_USERNAME["v"]


# 📤 «Поділитися сетом» (08.10.2026, власник): сет лежить файлом під коротким токеном — посилання
# `startapp=g_decks_X<токен>` відкриває його в конструкторі отримувача. Не в базі: це не стан бота,
# а одноразова передача, як картинки «Поділитися» (пише застосунок, бот про них не знає).
SETS_DIR = SHARE_DIR.parent / "shared_sets"
SETS_KEEP_SEC = 90 * 24 * 3600
SET_TOKEN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # без 0/O, 1/I — токен і так великими (startapp)
SET_TOKEN_LEN = 10
_SET_SHARE_LIMIT = None


def clean_shared_decks(raw):
    """
    Колоди з заявки → [{ids: 8 int, evo: [[id, 1..3]], tt: int, name: str}] або ValueError.
    Перевіряємо форму, а не «чи існує картка»: колода піде лише в посилання гри, а гра сама відкине криве.
    """
    if not isinstance(raw, list) or not 1 <= len(raw) <= 4:
        raise ValueError("від 1 до 4 колод")
    out, seen = [], set()
    for d in raw:
        if not isinstance(d, dict):
            raise ValueError("колода — не об'єкт")
        ids = d.get("ids")
        if not isinstance(ids, list) or len(ids) != 8:
            raise ValueError("у колоді має бути 8 карток")
        try:
            ids = [int(x) for x in ids]
        except (TypeError, ValueError):
            raise ValueError("номер картки — не число")
        if len(set(ids)) != 8 or not all(0 < x < 10 ** 9 for x in ids):
            raise ValueError("картки колоди мають бути різні")
        key = tuple(sorted(ids))
        if key in seen:
            raise ValueError("одна колода двічі")
        seen.add(key)
        evo = []
        for e in (d.get("evo") or [])[:8]:
            try:
                cid, lvl = int(e[0]), int(e[1])
            except (TypeError, ValueError, IndexError, KeyError):
                raise ValueError("кривий запис еволюції")
            if cid in ids and 1 <= lvl <= 3:
                evo.append([cid, lvl])
        try:
            tt = max(0, int(d.get("tt") or 0))
        except (TypeError, ValueError):
            tt = 0
        name = " ".join(str(d.get("name") or "").split())[:60]
        out.append({"ids": ids, "evo": evo, "tt": tt if tt < 10 ** 9 else 0, "name": name})
    return out


def clean_shared_levels(raw, decks):
    """{картка: рівень 1..16} лише для карток цих колод; сміття мовчки відкидаємо (це лише підписи)."""
    if not isinstance(raw, dict):
        return {}
    ids = {i for d in decks for i in d["ids"]}
    out = {}
    for k, v in list(raw.items())[:64]:
        try:
            cid, lvl = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if cid in ids and 1 <= lvl <= 16:
            out[cid] = lvl
    return out


def clean_shared_miss(raw, decks):
    """{картка: 1|2} — лише картки цього сету (1 — немає картки, 2 — еволюції/героя не відкрито)."""
    ids = {i for d in decks for i in d["ids"]}
    out = {}
    for k, v in (raw or {}).items() if isinstance(raw, dict) else ():
        try:
            cid, m = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if cid in ids and m in (1, 2):
            out[cid] = m
    return out


def shared_deck_link(d):
    """Посилання «скопіювати в гру» — той самий формат, що dkLink на сторінці (без обрізання еволюцій)."""
    lvl = {cid: lvl for cid, lvl in d.get("evo") or []}
    u = ("https://link.clashroyale.com/deck/en/?deck=" + ";".join(str(i) for i in d["ids"])
         + "&slots=" + ";".join(str(lvl.get(i, 0)) for i in d["ids"]))
    return u + (f"&tt={d['tt']}" if d.get("tt") else "")


def shared_set_text(decks, lang):
    """Текст повідомлення з сетом: назви колод і що роблять кнопки."""
    from html import escape

    uk = lang != "en"
    n = len(decks)
    head = (f"🧩 <b>КВ-сет</b> · {n} {'колоди' if 2 <= n <= 4 else 'колода'}" if uk else
            f"🧩 <b>CW set</b> · {n} deck{'s' if n > 1 else ''}")
    if n == 4:
        head += " · 32 різні картки" if uk else " · 32 different cards"
    lines = [head, ""]
    for i, d in enumerate(decks, 1):
        lines.append(f"{i}. {escape(d['name'] or ('Колода' if uk else 'Deck') + f' {i}')}")
    lines += ["", ("📋 Кнопки нижче копіюють колоду в гру — по одній.\n"
                   "🧩 «Відкрити в боті» — прибрати колоду й добрати свою під твої картки." if uk else
                   "📋 The buttons below copy a deck into the game, one at a time.\n"
                   "🧩 “Open in the bot” — drop a deck and pick your own to fit your cards.")]
    return "\n".join(lines)


def shared_set_caption(lang, sender=None, for_name=None):
    """
    Підпис під фото сету — ОДИН рядок (08.10.2026, варіант 3): назви колод уже на картинці, а кнопки
    «📋 N» мають ті самі номери. Ім'я того, хто поділився, — щоб сет читався як порада знайомого.
    """
    from html import escape

    who = escape(" ".join(str(sender or "").split())[:32])
    fn = escape(" ".join(str(for_name or "").split())[:32])
    if lang == "en":
        return ("🧩 CW set" + (f" from <b>{who}</b>" if who else "") + (f" · for <b>{fn}</b>'s cards" if fn else "")
                + " · copy a deck with the button of its number")
    return ("🧩 КВ-сет" + (f" від <b>{who}</b>" if who else "") + (f" · під прокачку <b>{fn}</b>" if fn else "")
            + " · копіюй колоду кнопкою з її номером")


def _shared_set_photo(decks, lang, token, levels=None, miss=None, for_name=None):
    """Намалювати сет у cache/share/<токен>.png → публічна адреса або None (немає спрайта / MINIAPP_URL / збій)."""
    try:
        from clan_bot import set_card
        from clan_bot.card_catalog import load_index, sprite_path
        from clan_bot.config_runtime import MINIAPP_URL

        if not MINIAPP_URL:
            return None
        snap = archive_store.deck_meta() or {}
        fp = snap.get("cards_fp") or ""
        index = load_index(fp) if fp else None
        if not index or not os.path.isfile(sprite_path(fp)):
            return None
        from PIL import Image

        sprite = Image.open(sprite_path(fp)).convert("RGBA")
        SHARE_DIR.mkdir(parents=True, exist_ok=True)
        _prune_share_files()
        (SHARE_DIR / f"set_{token}.png").write_bytes(set_card.render(decks, lang, sprite, index, snap.get("catalog") or {},
                                                                     levels, miss=miss, for_name=for_name))
        return f"{MINIAPP_URL}/share/set_{token}.png"
    except Exception as e:  # noqa: BLE001
        logger.warning(f"share_set: картинка сету не вийшла: {e}")
        return None


def _prune_shared_sets(now=None):
    now = now or time.time()
    try:
        for f in SETS_DIR.glob("*.json"):
            if now - f.stat().st_mtime > SETS_KEEP_SEC:
                f.unlink()
    except OSError:
        pass


def _prune_share_files(now=None):
    now = now or time.time()
    try:
        for f in SHARE_DIR.glob("*.png"):
            if now - f.stat().st_mtime > SHARE_KEEP_SEC:
                f.unlink()
    except OSError:
        pass


@app.post("/api/profile/digest")
async def set_profile_digest(request: Request):
    """
    Особистий тижневий підсумок у приват: увімкнути/вимкнути СОБІ.

    Як мова й обрані — особисте, тож лише підпис Telegram і прив'язаний акаунт.
    Пише бот із черги (`digest_set`).
    """
    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 200:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    if not isinstance(body, dict) or not isinstance(body.get("on"), bool):
        raise HTTPException(status_code=400, detail="Бита заявка")
    if body["on"] and not _linked_accounts(uid):
        raise HTTPException(status_code=403, detail="Ігровий акаунт не прив'язаний")
    miniapp_queue.enqueue("digest_set", {"user_id": int(uid), "on": body["on"]})
    return {"ok": True, "queued": True}


@app.post("/api/profile/digest_fmt")
async def set_profile_digest_fmt(request: Request):
    """Формат «Тижня гравця» собі: таблицею (rich) чи картинкою (img). Пише бот (`digest_fmt_set`)."""
    from clan_bot import weekly_digest

    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 200:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    if not isinstance(body, dict) or body.get("fmt") not in weekly_digest.FMTS:
        raise HTTPException(status_code=400, detail="Бита заявка")
    miniapp_queue.enqueue("digest_fmt_set", {"user_id": int(uid), "fmt": body["fmt"]})
    return {"ok": True, "queued": True}


@app.post("/api/profile/main")
async def profile_main(request: Request):
    """
    ⭐ «Зробити основним» — свій акаунт, по якому бот нагадує й шле звіт; про решту мовчить (main_account.py).
    Порожній тег — скинути. Пише бот (`main_account_set`), власність перевіряє заново.
    """
    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 200:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    tag = normalize_tag((body or {}).get("tag") if isinstance(body, dict) else "")
    if tag and not any(normalize_tag(a.get("tag")) == tag for a in _linked_accounts(uid)):
        raise HTTPException(status_code=403, detail="Це не твій акаунт у складі клану")
    miniapp_queue.enqueue("main_account_set", {"user_id": int(uid), "tag": tag})
    return {"ok": True, "queued": True, "main_account": tag or None}


@app.post("/api/profile/unlink")
async def profile_unlink(request: Request):
    """
    Гравець відв'язує СВІЙ акаунт (clan_bot/link_reply.py). Безпечно: людина втрачає лише
    нагадування й профіль, прив'язати знову може сорук. Пише бот (`self_unlink`).
    """
    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 200:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    tag = normalize_tag((body or {}).get("tag") if isinstance(body, dict) else "")
    if not tag or not any(normalize_tag(a.get("tag")) == tag for a in _linked_accounts(uid)):
        raise HTTPException(status_code=403, detail="Це не твій прив'язаний акаунт")
    miniapp_queue.enqueue("self_unlink", {"user_id": int(uid), "tag": tag})
    return {"ok": True, "queued": True}


def _link_offer(uid, tag):
    """
    Чи можна цей тег прив'язати до себе — щоб застосунок показав «🎮 Це я» саме там, де це має сенс.

    Головний випадок: людина ще не прив'язана, тобто в застосунку вона ГІСТЬ і клану не має взагалі.
    Клан виводимо з тега: якщо він у складі підключеного клану й ні за ким не закріплений — пропонуємо.
    Останнє слово однаково за ботом, тут лише підказка для екрана.
    """
    from clan_bot import link_reply

    tag = normalize_tag(tag or "")
    player = (db.get("players") or {}).get(tag) or {}
    clan_tag = normalize_tag(player.get("clan_tag") or "")
    conf = (db.get("clans") or {}).get(clan_tag) or {}
    if not tag or not player.get("in_clan") or not conf:
        return None
    kind, _det = link_reply.plan_link(db, clan_tag, tag, uid)
    if kind in ("same", "not_roster"):
        return None
    return {"tag": tag, "name": player.get("name") or "", "clan": conf.get("name") or f"#{clan_tag}",
            "kind": kind}


@app.post("/api/profile/link")
async def profile_link(request: Request):
    """
    «Це я» — гравець прив'язує СВІЙ акаунт сам (варіант В, 26.09.2026).

    Клан беремо не з чату, а зі складу: неприв'язана людина в застосунку — гість, і чату вона не
    має взагалі. Далі рішення приймає бот (`self_link`), який заново перевіряє і склад, і те, що
    людина справді учасник групи цього клану. Тут лише передбачаємо відповідь, щоб застосунок
    сказав правду одразу: «прив'язуємо» чи «пішло сорукам».
    """
    from clan_bot import link_reply

    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 200:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    tag = normalize_tag((body or {}).get("tag") if isinstance(body, dict) else "")
    player = (db.get("players") or {}).get(tag) or {}
    clan_tag = normalize_tag(player.get("clan_tag") or "")
    conf = (db.get("clans") or {}).get(clan_tag) or {}
    if not tag or not player.get("in_clan") or not conf:
        raise HTTPException(status_code=404, detail="Цього тега немає в складі клану, підключеного до бота")
    kind, _det = link_reply.plan_link(db, clan_tag, tag, uid)
    if kind == "same":
        return {"ok": True, "status": "same"}
    if kind == "not_roster":
        raise HTTPException(status_code=404, detail="Цього тега немає в складі клану")
    miniapp_queue.enqueue("self_link", {"user_id": int(uid), "tag": tag})
    return {"ok": True, "queued": True, "status": kind, "clan": conf.get("name") or f"#{clan_tag}"}


@app.post("/api/profile/share")
async def share_profile(request: Request):
    """
    «Поділитися» профілем: картинка + підготовлене повідомлення Telegram.

    Бот НІКОМУ нічого не шле. `savePreparedInlineMessage` лише кладе повідомлення
    «на полицю» для цієї людини, а застосунок викликає `shareMessage` — і вже
    Telegram показує їй вибір чату. Так само робить конкурент (@royale_buddy_bot).

    Лише СВОЇ акаунти: ділитися чужим профілем від свого імені — не те, що
    людина мала на увазі, та й картинку малюємо на сервері, це не безкоштовно.
    """
    import secrets

    from clan_bot import player_profile, profile_card
    from clan_bot.card_catalog import load_index, sprite_path
    from clan_bot.config_runtime import MINIAPP_URL
    from clan_bot.display_names import normalize_player_display_name

    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 2000:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    accounts = _linked_accounts(uid)
    if not accounts:
        raise HTTPException(status_code=403, detail="Ігровий акаунт не прив'язаний")
    tag = normalize_tag(str(body.get("tag") or "")) or accounts[0]["tag"]
    if tag not in {a["tag"] for a in accounts}:
        raise HTTPException(status_code=403, detail="Поділитися можна лише своїм профілем")
    lang = "en" if body.get("lang") == "en" else "uk"

    profile = _dev_player(tag)[0] if DEV_PLAYER_JSON else player_api_request(tag)
    if not profile or not profile.get("tag"):
        raise HTTPException(status_code=503, detail="Гра зараз не відповідає")
    game = player_profile.game_payload(profile, None, 0, normalize_player_display_name)

    snap = archive_store.deck_meta() or {}
    fp = snap.get("cards_fp") or ""
    index = load_index(fp) if fp else None
    sprite = None
    if index and os.path.isfile(sprite_path(fp)):
        with open(sprite_path(fp), "rb") as f:
            sprite = f.read()
    username = _bot_username_cached()
    png = profile_card.render(
        game, lang, player_profile.league_icon_png(game["league"].get("icon")),
        sprite, index, f"@{username} · Clan Helper" if username else "Clan Helper",
        player_profile.pbadge_png(game["card"].get("cl_icon", "")[len("/pbadge/"):-len(".png")] or None))

    SHARE_DIR.mkdir(parents=True, exist_ok=True)
    _prune_share_files()
    token = secrets.token_urlsafe(18)
    (SHARE_DIR / f"{token}.png").write_bytes(png)
    if not MINIAPP_URL:
        raise HTTPException(status_code=500, detail="На сервері не задано MINIAPP_URL")
    url = f"{MINIAPP_URL}/share/{token}.png"

    name = game["card"]["name"]
    caption = (f"{name} · {game['league'].get('name') or ''}".rstrip(" ·")
               + (f"\n🏆 {game['card'].get('trophies')}" if game["card"].get("trophies") else ""))
    result = {"type": "photo", "id": token[:32], "photo_url": url, "thumbnail_url": url,
              "photo_width": 1000, "caption": caption[:900]}
    if username:
        # Посилання відкриває застосунок одразу на цьому профілі. Чату в ньому
        # немає навмисно: хто відкриє, той побачить його у своєму клані.
        result["reply_markup"] = {"inline_keyboard": [[{
            "text": ("👤 Профіль " if lang == "uk" else "👤 Profile ") + name[:40],
            "url": f"https://t.me/{username}?startapp=x_profile_{tag}",
        }]]}
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/savePreparedInlineMessage",
            json={"user_id": int(uid), "result": result, "allow_user_chats": True,
                  "allow_bot_chats": True, "allow_group_chats": True, "allow_channel_chats": True},
            timeout=15,
        ).json()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Telegram не відповів: {e}")
    if not r.get("ok"):
        raise HTTPException(status_code=502, detail=str(r.get("description") or "Telegram відмовив"))
    return {"id": r["result"]["id"], "image": f"/share/{token}.png"}


@app.post("/api/profile/share_week")
async def share_week(request: Request):
    """
    «📤 Мій тиждень» (08.10.2026, варіант 2): картинка «📬 Тиждень гравця» + підготовлене повідомлення Telegram —
    так само, як «Поділитися» профілем: бот нікому не пише, чат обирає сама людина (`shareMessage`). Під картинкою —
    «📬 Хочу свій звіт» на бота: кожне пересилання — живий приклад того, що бот дає. Лише свої акаунти.
    """
    import secrets

    from clan_bot import week_card as wc
    from clan_bot.card_catalog import load_index, sprite_path
    from clan_bot.clan_api import player_battlelog_request
    from clan_bot.config_runtime import MINIAPP_URL

    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 2000:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Бита заявка")
    accounts = _linked_accounts(uid)
    if not accounts:
        raise HTTPException(status_code=403, detail="Ігровий акаунт не прив'язаний")
    tag = normalize_tag(str(body.get("tag") or "")) or accounts[0]["tag"]
    if tag not in {a["tag"] for a in accounts}:
        raise HTTPException(status_code=403, detail="Поділитися можна лише своїм тижнем")
    lang = "en" if body.get("lang") == "en" else "uk"
    log_fn = (lambda t: _dev_player(t)[1]) if DEV_PLAYER_JSON else player_battlelog_request
    data = wc.collect(db, tag, archive_store.player_history_for, log_fn, lang)     # рейтинг — готовий, як у /rating
    if not data:
        raise HTTPException(status_code=409, detail="Тижня ще немає: бот знімає профіль раз на добу, потрібно 6 днів")
    snap = archive_store.deck_meta() or {}
    fp = snap.get("cards_fp") or ""
    index = load_index(fp) if fp else None
    sprite = None
    if index and os.path.isfile(sprite_path(fp)):
        from PIL import Image

        sprite = Image.open(sprite_path(fp)).convert("RGBA")
    png = wc.render(data, lang, sprite, index if sprite is not None else None)

    SHARE_DIR.mkdir(parents=True, exist_ok=True)
    _prune_share_files()
    token = secrets.token_urlsafe(18)
    (SHARE_DIR / f"{token}.png").write_bytes(png)
    if not MINIAPP_URL:
        raise HTTPException(status_code=500, detail="На сервері не задано MINIAPP_URL")
    url = f"{MINIAPP_URL}/share/{token}.png"
    username = _bot_username_cached()
    caption = wc.caption(data, lang)
    if username:
        caption += ("\n\n📬 Такий звіт щотижня — у @" if lang == "uk" else "\n\n📬 A report like this every week — @") + username
    result = {"type": "photo", "id": token[:32], "photo_url": url, "thumbnail_url": url,
              "photo_width": wc.W, "photo_height": wc.H, "caption": caption[:1000], "parse_mode": "HTML"}
    if username:
        result["reply_markup"] = {"inline_keyboard": [[{
            "text": "📬 Хочу свій звіт" if lang == "uk" else "📬 I want my report",
            "url": f"https://t.me/{username}?start=week",
        }]]}
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/savePreparedInlineMessage",
            json={"user_id": int(uid), "result": result, "allow_user_chats": True,
                  "allow_bot_chats": True, "allow_group_chats": True, "allow_channel_chats": True},
            timeout=15,
        ).json()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Telegram не відповів: {e}")
    if not r.get("ok"):
        raise HTTPException(status_code=502, detail=str(r.get("description") or "Telegram відмовив"))
    return {"id": r["result"]["id"], "image": f"/share/{token}.png"}


@app.post("/api/decks/share_set")
async def share_set(request: Request):
    """
    📤 «Поділитися сетом» (08.10.2026): сет → файл під токеном + підготовлене повідомлення Telegram
    (`savePreparedInlineMessage`, чат обирає сама людина — `tg.shareMessage`). У повідомленні кнопки
    «📋 N · назва» копіюють кожну колоду в гру, «🧩 Відкрити в боті» відкриває сет у конструкторі.
    Нічого в даних клану не міняє, тож ролі не потрібні — лише підпис Telegram.
    """
    import secrets

    uid = _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    raw = await request.body()
    if len(raw) > 8000:
        raise HTTPException(status_code=413, detail="Завелика заявка")
    try:
        body = json.loads(raw or b"{}")
        decks = clean_shared_decks(body.get("decks"))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Сет: {e}")
    lang = "en" if body.get("lang") == "en" else "uk"
    levels = clean_shared_levels(body.get("levels"), decks)
    # Під чию прокачку складали і чого в того гравця немає (21.10.2026) — лише разом із рівнями, тобто коли
    # сет складали під конкретного гравця.
    miss = clean_shared_miss(body.get("miss"), decks) if levels else {}
    for_name = " ".join(str(body.get("for_name") or "").split())[:32] if levels else ""
    global _SET_SHARE_LIMIT
    if _SET_SHARE_LIMIT is None:
        from clan_bot.guest import RateLimit

        _SET_SHARE_LIMIT = RateLimit(30, 3600)        # 30 сетів на годину на людину — файли не мають рости без меж
    if not _SET_SHARE_LIMIT.allow(int(uid)):
        raise HTTPException(status_code=429, detail="Забагато сетів за годину — спробуй пізніше")
    SETS_DIR.mkdir(parents=True, exist_ok=True)
    _prune_shared_sets()
    token = "".join(secrets.choice(SET_TOKEN_ALPHABET) for _ in range(SET_TOKEN_LEN))
    (SETS_DIR / f"{token}.json").write_text(json.dumps({"decks": decks, "by": int(uid), "ts": int(time.time())},
                                                       ensure_ascii=False), encoding="utf-8")
    username = _bot_username_cached()
    kb = [[{"text": f"📋 {i} · {(d['name'] or '')[:40]}".rstrip(" ·"), "url": shared_deck_link(d)}]
          for i, d in enumerate(decks, 1)]
    if username:
        kb.append([{"text": "🧩 Відкрити в боті" if lang == "uk" else "🧩 Open in the bot",
                    "url": f"https://t.me/{username}?startapp=g_decks_X{token}"}])
    # Фото сету (clan_bot/set_card.py): колоди видно одразу, ще до відкриття бота. Немає спрайта карток чи
    # адреси застосунку — шлемо текстом, як доти: сет важливіший за картинку.
    photo_url = _shared_set_photo(decks, lang, token, levels, miss, for_name)
    if photo_url:
        from clan_bot import set_card

        # Під фото — компактно: номери колод одним рядком (1️⃣ … 4️⃣), бо назви вже на картинці.
        accs = _linked_accounts(uid)
        kb = [[{"text": ("1️⃣", "2️⃣", "3️⃣", "4️⃣")[i - 1], "url": shared_deck_link(d)} for i, d in enumerate(decks, 1)]] + kb[len(decks):]
        result = {"type": "photo", "id": token, "photo_url": photo_url, "thumbnail_url": photo_url,
                  "photo_width": set_card.W,
                  "caption": shared_set_caption(lang, accs[0]["name"] if accs else None, for_name),
                  "parse_mode": "HTML",
                  "reply_markup": {"inline_keyboard": kb}}
    else:
        result = {"type": "article", "id": token, "title": "КВ-сет" if lang == "uk" else "CW set",
                  "input_message_content": {"message_text": shared_set_text(decks, lang), "parse_mode": "HTML",
                                            "link_preview_options": {"is_disabled": True}},
                  "reply_markup": {"inline_keyboard": kb}}
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/savePreparedInlineMessage",
            json={"user_id": int(uid), "result": result, "allow_user_chats": True,
                  "allow_bot_chats": True, "allow_group_chats": True, "allow_channel_chats": True},
            timeout=15,
        ).json()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Telegram не відповів: {e}")
    if not r.get("ok"):
        raise HTTPException(status_code=502, detail=str(r.get("description") or "Telegram відмовив"))
    return {"id": r["result"]["id"], "token": token}


@app.get("/api/decks/shared_set")
def get_shared_set(t: str, request: Request):
    """Сет за токеном із посилання «🧩 Відкрити в боті» — будь-якому користувачу Telegram (сет не секрет)."""
    _verified_user_id(request, request.headers.get("x-telegram-init-data", ""))
    token = str(t or "").strip().upper()
    if len(token) != SET_TOKEN_LEN or any(c not in SET_TOKEN_ALPHABET for c in token):
        raise HTTPException(status_code=404, detail="Сет не знайдено")
    f = SETS_DIR / f"{token}.json"
    if not f.is_file():
        raise HTTPException(status_code=404, detail="Сет не знайдено або посилання застаріло")
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(status_code=404, detail="Сет не знайдено")
    return {"decks": data.get("decks") or []}


@app.get("/share/{token}.png")
def share_image(token: str):
    """Картинка для «Поділитися». Токен випадковий: перебором чужу не знайти."""
    if not token or len(token) > 40 or any(not (c.isalnum() or c in "-_") for c in token):
        raise HTTPException(status_code=404, detail="Немає")
    path = SHARE_DIR / f"{token}.png"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Немає")
    return Response(content=path.read_bytes(), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"})
