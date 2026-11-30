"""
📈 Зріст каналу новин (Панель власника, 25.11.2026): чи працює те, що ми робимо для каналу.

Три числа:
- **підписники** — раз на добу `getChatMemberCount` каналу (заднім числом історії немає — з 25.11.2026);
- **🔔 мета в приват** — скільки людей підписано (`db["meta_subs"]`, мітка часу — коли підписались);
- **з каналу в бота** — хто натиснув у пості каналу кнопку, що веде в бота: `start=connect_ch` («🤖 Бот для
  твого клану», «🔌 Підключити клан») і `start=metaon` (🔔). Рахуємо різних людей за день.

Файл `archive/channel_stats.json` (append-only за днями, тож не в базі): {"days": {"2026-11-25": {"members": 463,
"from": {"connect": [uid…], "metaon": [uid…]}}}}. Пише лише бот (`is_read_only`). Тримаємо KEEP_DAYS.
"""
import json
import os
import threading
import time

from .config_runtime import DB_FILE
from .logging_config import module_logger

logger = module_logger(__name__)

KEEP_DAYS = 120
FROM_CHANNEL = {"connect_ch": "connect", "metaon": "metaon"}
_lock = threading.Lock()


def path():
    return os.path.join(os.path.dirname(os.path.abspath(DB_FILE)) or ".", "archive", "channel_stats.json")


def _day(ts=None):
    return time.strftime("%Y-%m-%d", time.gmtime(ts or time.time()))


def load(p=None):
    try:
        with open(p or path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {"days": {}}
    except (OSError, ValueError):
        return {"days": {}}


def _save(data, p=None):
    from .templates_db import is_read_only

    if is_read_only():
        return False
    p = p or path()
    days = data.setdefault("days", {})
    for k in sorted(days)[:-KEEP_DAYS]:
        days.pop(k, None)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, p)
    return True


def note_start(uid, payload, now=None, p=None):
    """Людина прийшла в бота кнопкою з поста каналу. Інші /start не рахуємо."""
    kind = FROM_CHANNEL.get(str(payload or ""))
    if not kind or not uid:
        return False
    try:
        with _lock:
            data = load(p)
            day = data.setdefault("days", {}).setdefault(_day(now), {})
            lst = day.setdefault("from", {}).setdefault(kind, [])
            if int(uid) not in lst:
                lst.append(int(uid))
            return _save(data, p)
    except Exception as e:  # noqa: BLE001 — лічильник не має ламати /start
        logger.info("channel_stats: %s", e)
        return False


def record_members(bot, channel, now=None, p=None):
    """Раз на добу — скільки підписників. Уже записано сьогодні — нічого не питаємо."""
    try:
        with _lock:
            data = load(p)
            day = data.setdefault("days", {}).setdefault(_day(now), {})
            if day.get("members"):
                return False
            day["members"] = int(bot.get_chat_member_count(channel))
            day["ts"] = int(now or time.time())
            return _save(data, p)
    except Exception as e:  # noqa: BLE001
        logger.info("channel_stats: підписників не дізнались: %s", e)
        return False


def summary(db, now=None, p=None):
    """Для Панелі власника: підписники зараз і приріст, 🔔, з каналу в бота за 7 / 30 днів."""
    now = now or time.time()
    days = load(p).get("days") or {}
    with_m = sorted((d, v["members"]) for d, v in days.items() if (v or {}).get("members"))
    cur = with_m[-1][1] if with_m else None

    def delta(n):
        if not with_m:
            return None
        border = _day(now - n * 86400)
        base = [m for d, m in with_m if d <= border]
        return cur - base[-1] if base else None

    def came(n, kind=None):
        border = _day(now - (n - 1) * 86400)
        who = set()
        for d, v in days.items():
            if d >= border:
                for k, uids in ((v or {}).get("from") or {}).items():
                    if kind is None or k == kind:
                        who |= set(uids or [])
        return len(who)

    subs = db.get("meta_subs") or {}
    return {
        "members": cur, "since": with_m[0][0] if with_m else None,
        "d7": delta(7), "d30": delta(30),
        "meta_subs": len(subs),
        "meta_subs_7": sum(1 for ts in subs.values() if isinstance(ts, (int, float)) and ts >= now - 7 * 86400),
        "came_7": came(7), "came_30": came(30), "connect_7": came(7, "connect"),
    }
