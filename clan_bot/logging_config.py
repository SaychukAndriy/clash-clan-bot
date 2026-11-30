"""
Модуль пакета clan_bot (колишній фрагмент bot.py).
"""

import os
import shutil
import tempfile
# Часовий пояс Києва для розкладу (сервер у Нідерландах — розклад по Києву)
os.environ.setdefault("TZ", "Europe/Kyiv")

import telebot
from telebot import types
from types import SimpleNamespace
import requests
import json
import schedule
import time
from datetime import datetime, timezone, date, timedelta
try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

def _get_timezone(tz_id):
    """Повертає timezone для tz_id (напр. Europe/Kyiv). На Windows без tzdata ZoneInfo падає — використовуємо pytz."""
    if ZoneInfo is not None:
        try:
            return ZoneInfo(tz_id)
        except Exception:
            pass
    try:
        import pytz
        # pytz може мати Europe/Kiev замість Europe/Kyiv
        if tz_id == "Europe/Kyiv":
            try:
                return pytz.timezone("Europe/Kyiv")
            except Exception:
                return pytz.timezone("Europe/Kiev")
        return pytz.timezone(tz_id)
    except Exception:
        # Останній fallback: UTC+2 зимою, UTC+3 влітку (груба оцінка за місяцем)
        m = datetime.now(timezone.utc).month
        utc_offset = 3 if 4 <= m <= 10 else 2
        return timezone(timedelta(hours=utc_offset))


def is_cw_training_by_schedule(conf):
    """
    Календарний «тренувальний» період (нагадування КВ НЕ надсилаються):
      - Пн з rollover (кінець тижня гонки) до опівночі
      - Вт та Ср — весь день
      - Чт до rollover (гонка ще не стартувала)
    Час кінця дня: conf.cw_day_end (типово 12:30) у TZ клану; знімок о 12:20–12:25.
    """
    try:
        from .clan_api import normalize_tag
        from .cw_rollover import cw_day_end_local_hm

        tz_id = (conf or {}).get("timezone", "Europe/Kyiv")
        tz = _get_timezone(tz_id)
        now_local = datetime.now(timezone.utc).astimezone(tz)
        wd = now_local.weekday()
        mins = now_local.hour * 60 + now_local.minute
        clan_tag = normalize_tag((conf or {}).get("tag"))
        rh, rm = cw_day_end_local_hm(conf, clan_tag)
        roll_mins = rh * 60 + rm
        if wd == 0:
            return mins >= roll_mins
        if wd in (1, 2):
            return True
        if wd == 3:
            return mins < roll_mins
        return False
    except Exception:
        return True


def is_cw_training_effective(is_training_api, is_colosseum_week, conf):
    """
    Чи вважати зараз «тренування» для /check і авто-нагадувань.

    Якщо API каже, що гонки немає (is_training_api) — завжди тренування.

    Якщо API каже, що гонка є, але за календарем ще пн 12:40+ / вт / ср / чт до 13:00 —
    для звичайного тижня довіряємо календарю (API інколи показує «фантомні» колоди).

    У тиждень колізею календар пн–ср НЕ застосовуємо: гонка реально йде кілька днів
    до четверового «тижневого» старту, інакше /check усе одно показував би таймер до чт 13:00.
    """
    if is_training_api:
        return True
    if is_colosseum_week:
        return False
    return is_cw_training_by_schedule(conf)


def format_clan_db_last_persist_line_html(conf=None) -> str:
    """
    Рядок HTML під назвою клану: коли востаннє щось релевантне збереглося в БД
    (макс. з: синк складу /sync, успішний /cw_stats, оновлення трекера колод КВ).
    Час показується в TZ клану з /setup.
    """
    import html as html_lib

    tz_id = (conf or {}).get("timezone") or "Europe/Kyiv"
    lang = (conf or {}).get("language") or "uk"
    keys = (
        "members_sync_last_ok_ts",
        "cw_stats_last_ok_ts",
        "cw_deck_tracker_last_ok_ts",
    )
    last_ts = 0
    if conf:
        for k in keys:
            try:
                t = int(conf.get(k) or 0)
                if t > last_ts:
                    last_ts = t
            except (TypeError, ValueError):
                pass
    if last_ts <= 0:
        if lang == "en":
            return "<i>Last DB update: no record yet (run /sync)</i>"
        return "<i>Останнє оновлення: немає запису (зробіть /sync)</i>"
    try:
        tz = _get_timezone(tz_id)
        dt = datetime.fromtimestamp(last_ts, tz=timezone.utc).astimezone(tz)
        stamp = dt.strftime("%d.%m.%Y %H:%M")
    except Exception:
        dt = datetime.fromtimestamp(last_ts, tz=timezone.utc)
        stamp = dt.strftime("%d.%m.%Y %H:%M")
        tz_id = "UTC"
    tz_safe = html_lib.escape(str(tz_id))
    if lang == "en":
        return f"<i>Last DB update: {stamp} ({tz_safe})</i>"
    return f"<i>Останнє оновлення: {stamp} ({tz_safe})</i>"


if hasattr(time, "tzset"):
    time.tzset()
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import html
import random
import io
import re
import logging
from collections import defaultdict
from dataclasses import dataclass
from functools import wraps
from typing import Any, Dict, List, Optional, Tuple
from requests.exceptions import ReadTimeout, ConnectionError

# matplotlib свідомо НЕ тут. Цей модуль через ланцюжок `import *` доїжджає до
# всього, включно з Mini App, який не малює нічого — і той вантажив бібліотеку
# графіків задарма (0.72 с і 55 МБ, заміряно на сервері). Хто малює, бере її
# явно: `from .plotting import plt`.

# ==========================================
# ⚙️ НАЛАШТУВАННЯ ТА КОНФІГУРАЦІЯ
# ==========================================

from logging.handlers import TimedRotatingFileHandler

# Базова конфігурація логування:
# - у файл logs/bot.log (ротація щодня, 7 днів); без виводу в консоль
# - якщо файл не відкрити — fallback на stderr (один StreamHandler)
LOG_LEVEL = logging.INFO  # Детальні логи /cw_stats у INFO: увімкни CW_STATS_DEBUG нижче
LOG_FORMAT = '%(asctime)s - %(levelname)s - %(name)s - %(message)s'

logger = logging.getLogger("cr_clan_helper")
logger.setLevel(LOG_LEVEL)

_formatter = logging.Formatter(LOG_FORMAT)

_file_handler_ok = False
try:
    os.makedirs("logs", exist_ok=True)
    if not any(isinstance(h, TimedRotatingFileHandler) for h in logger.handlers):
        _file = TimedRotatingFileHandler(
            filename=os.path.join("logs", "bot.log"),
            when="midnight",
            backupCount=7,
            encoding="utf-8",
        )
        _file.setFormatter(_formatter)
        logger.addHandler(_file)
    _file_handler_ok = any(isinstance(h, TimedRotatingFileHandler) for h in logger.handlers)
except Exception:
    pass

if not _file_handler_ok and not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
    _console = logging.StreamHandler()
    _console.setFormatter(_formatter)
    logger.addHandler(_console)

# import telebot уже додає StreamHandler на logger "TeleBot" — прибираємо spam traceback у термінал
def module_logger(module_name):
    """
    Логер модуля, підключений до файлу логів.

    Звичайний `logging.getLogger(__name__)` тут НЕ годиться: обробник висить на
    логері "cr_clan_helper", а власний логер модуля до нього не належить — його
    записи не потрапляють ні в logs/bot.log, ні в панель власника, яка той файл
    читає. `info` зникає зовсім, `warning` і `error` у кращому разі йдуть у
    journalctl, куди ми не дивимось.

    Спіймано на archive_store: під час переселення архіву в лозі не було
    ЖОДНОГО рядка — ні успіху, ні помилки, — хоч код виконався.
    """
    return logging.getLogger("cr_clan_helper." + str(module_name).rsplit(".", 1)[-1])


_telebot_log = logging.getLogger("TeleBot")
_telebot_log.propagate = False
for _h in list(_telebot_log.handlers):
    _telebot_log.removeHandler(_h)
_telebot_log.addHandler(logging.NullHandler())

from .i18n import tr as _t

