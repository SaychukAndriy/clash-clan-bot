"""
Час кінця бойового дня КВ — локальний HH:MM у TZ клану (/setup).
За замовчуванням 12:30; можна задати в конфігу клану cw_day_end.
Знімок колод — за 5–10 хв до кінця (12:20–12:25 при 12:30).
"""

import re
import time
from datetime import datetime, timedelta, timezone

from .clan_api import api_request, normalize_tag
from .logging_config import _get_timezone
from .templates_db import db, save_db

_CR_TS_RE = re.compile(
    r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(?:\.\d+)?Z$"
)
_HM_RE = re.compile(r"^(\d{1,2}):(\d{2})$")

CW_DAY_END_DEFAULT_LOCAL = (12, 30)
CW_DAY_END_LEARN_CACHE_TTL_SEC = 7 * 24 * 3600
CW_SNAPSHOT_MINUTES_BEFORE_START = 10  # 12:20 при кінці 12:30
CW_SNAPSHOT_MINUTES_BEFORE_END = 5     # …до 12:25


def parse_cr_api_timestamp_utc(value):
    """20260629T093106.000Z → aware datetime UTC."""
    if not value:
        return None
    m = _CR_TS_RE.match(str(value).strip())
    if not m:
        return None
    try:
        y, mo, d, h, mi, s = (int(x) for x in m.groups())
        return datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc)
    except ValueError:
        return None


def _parse_hm_string(raw):
    if not raw:
        return None
    m = _HM_RE.match(str(raw).strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if 0 <= h <= 23 and 0 <= mi <= 59:
        return h, mi
    return None


def _clan_tz(conf):
    return _get_timezone((conf or {}).get("timezone", "Europe/Kyiv"))


def _learn_day_end_local_from_newest_log(clan_tag, conf, *, force=False):
    """
    Останній riverracelog.createdDate → локальний час кінця дня (підказка з API).
    Беремо лише найсвіжіший запис — старі сезони дають хибну медіану.
    """
    norm = normalize_tag(clan_tag)
    if not norm:
        return None

    cache_root = db.setdefault("cw_day_end_learned", {})
    rec = cache_root.get(norm) or {}
    now = int(time.time())
    if (
        not force
        and rec.get("h") is not None
        and now - int(rec.get("learned_at") or 0) < CW_DAY_END_LEARN_CACHE_TTL_SEC
    ):
        return int(rec["h"]), int(rec["m"])

    log_data = api_request("riverracelog", params={"limit": 1}, clan_tag=norm)
    items = (log_data or {}).get("items") or []
    if not items:
        return None
    dt_utc = parse_cr_api_timestamp_utc((items[0] or {}).get("createdDate"))
    if not dt_utc:
        return None

    local = dt_utc.astimezone(_clan_tz(conf))
    triple = (local.hour, local.minute)
    cache_root[norm] = {
        "h": triple[0],
        "m": triple[1],
        "learned_at": now,
        "source": "riverracelog_newest",
    }
    db["cw_day_end_learned"] = cache_root
    save_db(db)
    return triple


def seen_day_ends(log_items, tz, n=3):
    """
    Коли гра насправді закривала останні `n` тижнів — локальні «ГГ:ХХ», найсвіжіші першими, і порада
    (30.09.2026). Порада — НАЙРАНІШИЙ із них: нагадування «лишилось N хв» краще трохи поквапити, ніж
    пообіцяти хвилини, яких уже немає. Заміряно за 6 тижнів: момент гуляє на кілька хвилин, а раз на
    кілька тижнів стрибає на 20–25 хв, тож одне число «назавжди» вгадати неможливо.
    """
    times = []
    for it in (log_items or [])[:n]:
        dt = parse_cr_api_timestamp_utc((it or {}).get("createdDate"))
        if dt:
            local = dt.astimezone(tz)
            times.append((local.hour * 60 + local.minute, f"{local.hour:02d}:{local.minute:02d}"))
    if not times:
        return None
    return {"times": [t for _m, t in times], "suggest": min(times)[1]}


def cw_day_end_local_hm(conf, clan_tag=None):
    """
    Локальний час кінця бойового дня (HH, MM) у TZ клану.
    Пріоритет: conf.cw_day_end → 12:30 за замовчуванням.
    """
    conf = conf or {}
    manual = _parse_hm_string(conf.get("cw_day_end"))
    if manual:
        return manual
    return CW_DAY_END_DEFAULT_LOCAL


def cw_rollover_local_hm(conf, clan_tag):
    """Сумісний аліас."""
    return cw_day_end_local_hm(conf, clan_tag)


def format_cw_rollover_local_label(conf, clan_tag):
    h, m = cw_day_end_local_hm(conf, clan_tag)
    return f"{h:02d}:{m:02d}"


def cw_time_left_minutes(conf, clan_tag=None, now_local=None):
    """
    Скільки хвилин лишилось до кінця бойового дня. Ніколи не від'ємне.

    Час кінця («о 12:30») людині доводиться перераховувати в голові, ще й
    памʼятаючи часовий пояс клану. «Лишилось 3 год 20 хв» не потребує нічого —
    саме через це нагадування й пишуться: щоб людина відіграла, а не звірялась
    із годинником.

    Рахуємо в часовому поясі КЛАНУ, а не сервера: бойовий день закінчується за
    ним, і різниця в кілька годин зробила б підказку шкідливою.
    """
    tz = _clan_tz(conf)
    now_local = now_local or datetime.now(timezone.utc).astimezone(tz)
    h, m = cw_day_end_local_hm(conf, clan_tag)
    end = now_local.replace(hour=h, minute=m, second=0, microsecond=0)
    if end <= now_local:
        # Момент уже минув сьогодні — отже наступна межа завтра.
        end += timedelta(days=1)
    return max(0, int((end - now_local).total_seconds() // 60))


def format_cw_time_left(conf, clan_tag=None, lang="uk", now_local=None):
    """«3 год 20 хв» / «45 хв». Порожньо не буває: межа завжди попереду."""
    left = cw_time_left_minutes(conf, clan_tag, now_local)
    hours, mins = divmod(left, 60)
    if not hours:
        return f"{mins} хв" if lang != "en" else f"{mins} min"
    if lang == "en":
        return f"{hours} h {mins} min" if mins else f"{hours} h"
    return f"{hours} год {mins} хв" if mins else f"{hours} год"


def format_cw_snapshot_local_label(conf, clan_tag):
    """Середина вікна знімка (між 12:20 і 12:25 при кінці 12:30)."""
    h, m = cw_day_end_local_hm(conf, clan_tag)
    mid = h * 60 + m - (CW_SNAPSHOT_MINUTES_BEFORE_START + CW_SNAPSHOT_MINUTES_BEFORE_END) // 2
    if mid < 0:
        mid += 24 * 60
    return f"{mid // 60:02d}:{mid % 60:02d}"


def learn_cw_rollover_utc_hms(clan_tag, *, force=False):
    """Сумісність: оновлює кеш навчання (локальний час з API)."""
    conf = {"tag": clan_tag, "timezone": "Europe/Kyiv"}
    clans = db.get("clans") or {}
    for _k, c in clans.items():
        if normalize_tag(c.get("tag") or _k) == normalize_tag(clan_tag):
            conf = c
            break
    _learn_day_end_local_from_newest_log(clan_tag, conf, force=force)
    h, m = cw_day_end_local_hm(conf, clan_tag)
    tz = _clan_tz(conf)
    now = datetime.now(timezone.utc)
    local = now.astimezone(tz).replace(hour=h, minute=m, second=0, microsecond=0)
    utc = local.astimezone(timezone.utc)
    return utc.hour, utc.minute, utc.second


def cw_current_battle_week_start_local(conf, clan_tag, at_local=None):
    """Початок бойового тижня: останній четвер о cw_day_end локально."""
    tz = _clan_tz(conf)
    at_local = at_local or datetime.now(timezone.utc).astimezone(tz)
    if at_local.tzinfo is None:
        at_local = at_local.replace(tzinfo=tz)

    h, m = cw_day_end_local_hm(conf, clan_tag)
    thu = 3
    wd = at_local.weekday()
    days_back = (wd - thu) % 7
    thu_date = (at_local - timedelta(days=days_back)).date()
    start = datetime(thu_date.year, thu_date.month, thu_date.day, h, m, 0, tzinfo=tz)
    if at_local < start:
        start -= timedelta(days=7)
    return start


def cw_battle_day_at(conf, clan_tag, at_ts=None, at_local=None):
    """Бойовий день 1–4 у момент часу, або None поза гонкою."""
    norm = normalize_tag(clan_tag or (conf or {}).get("tag"))
    if not norm or not conf:
        return None

    tz = _clan_tz(conf)
    if at_local is None:
        if at_ts is not None:
            at_local = datetime.fromtimestamp(int(at_ts), tz=timezone.utc).astimezone(tz)
        else:
            at_local = datetime.now(timezone.utc).astimezone(tz)

    start = cw_current_battle_week_start_local(conf, norm, at_local)
    if at_local < start:
        return None
    hours = (at_local - start).total_seconds() / 3600.0
    day = int(hours // 24) + 1
    if day < 1 or day > 4:
        return None
    return day


def cw_battle_day_at_utc(clan_tag, at_utc=None):
    """Сумісність для викликів без conf — шукає клан у БД."""
    norm = normalize_tag(clan_tag)
    conf = {"tag": norm, "timezone": "Europe/Kyiv"}
    for _k, c in (db.get("clans") or {}).items():
        if normalize_tag(c.get("tag") or _k) == norm:
            conf = c
            break
    if at_utc is not None:
        ts = int(at_utc.timestamp()) if hasattr(at_utc, "timestamp") else None
        return cw_battle_day_at(conf, norm, at_ts=ts)
    return cw_battle_day_at(conf, norm)


def cw_minutes_until_battle_day_end(clan_tag, conf=None, day_1based=None):
    """Хвилини до кінця поточного бойового дня."""
    conf = conf or {}
    norm = normalize_tag(clan_tag or conf.get("tag"))
    if not norm:
        return None

    tz = _clan_tz(conf)
    now = datetime.now(timezone.utc).astimezone(tz)
    start = cw_current_battle_week_start_local(conf, norm, now)
    if day_1based is None:
        day_1based = cw_battle_day_at(conf, norm, at_local=now)
    if not day_1based:
        return None
    end = start + timedelta(days=int(day_1based))
    return (end - now).total_seconds() / 60.0


def cw_snapshot_local_window(conf, clan_tag):
    """
    Локальний інтервал [start, end) у хвилинах від півночі для автознімка.
    При кінці 12:30 → 12:20–12:25 (10 і 5 хв до кінця).
    """
    rh, rm = cw_day_end_local_hm(conf, clan_tag)
    roll_mins = rh * 60 + rm
    start = roll_mins - CW_SNAPSHOT_MINUTES_BEFORE_START
    end = roll_mins - CW_SNAPSHOT_MINUTES_BEFORE_END
    if start < 0:
        start += 24 * 60
    if end < 0:
        end += 24 * 60
    return start, end


def cw_is_in_snapshot_window(conf, clan_tag, now_local):
    start_m, end_m = cw_snapshot_local_window(conf, clan_tag)
    mins = now_local.hour * 60 + now_local.minute
    if start_m <= end_m:
        return start_m <= mins <= end_m
    return mins >= start_m or mins <= end_m


# КВ стартує в четвер о rollover-час клану.
CW_START_WEEKDAY = 3  # Thu


def cw_time_until_start(conf, clan_tag):
    """
    Скільки лишилось до старту КВ: (години, хвилини, момент старту у TZ клану).

    Спільна для /check і для кнопки нагадувань: два однакові розрахунки часу
    неминуче розійшлися б, а тут це «через скільки бити» — помилка помітна одразу.
    """
    tz = _get_timezone((conf or {}).get("timezone", "Europe/Kyiv"))
    now_local = datetime.now(timezone.utc).astimezone(tz)

    learn_cw_rollover_utc_hms(clan_tag)
    rh, rm = cw_day_end_local_hm(conf, clan_tag)

    war_start = now_local.replace(hour=rh, minute=rm, second=0, microsecond=0)
    if now_local.weekday() != CW_START_WEEKDAY:
        days_ahead = (CW_START_WEEKDAY - now_local.weekday()) % 7
        war_start = (now_local + timedelta(days=days_ahead)).replace(
            hour=rh, minute=rm, second=0, microsecond=0
        )
    elif now_local >= war_start:
        war_start = war_start + timedelta(days=7)

    remaining_sec = max(0, int((war_start - now_local).total_seconds()))
    return remaining_sec // 3600, (remaining_sec % 3600) // 60, war_start
