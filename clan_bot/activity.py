"""
📈 Активність — хто користується ботом (Панель власника, 24.11.2026).

Рахуємо УНІКАЛЬНИХ людей за день, окремо за видами:
- `app` — відкривали застосунок (кожен перевірений запит до API застосунку; пише процес застосунку);
- `cmd` — команди в чатах і приваті; `btn` — натискання кнопок; `msg` — повідомлення в чатах кланів (пише бот).

Кожен процес пише СВІЙ файл (`cache/activity_<proc>.json`): база належить лише боту, а два писарі в одному
файлі затирали б одне одного. Читає Панель — обидва файли разом. Тримаємо 8 днів; у пам'яті набираємо й
скидаємо на диск не частіше ніж раз на FLUSH_SEC — це лічильник, а не журнал, і втрата хвилини не страшна.

Лише ідентифікатори людей і теги кланів — без текстів повідомлень.
"""
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache")
KEEP_DAYS = 8
FLUSH_SEC = 120
KINDS = ("app", "cmd", "btn", "msg")

_lock = threading.Lock()
_state = {"proc": None, "data": None, "flushed": 0.0}


def _path(proc):
    return os.path.join(DIR, f"activity_{proc}.json")


def _day(ts=None):
    return datetime.fromtimestamp(ts or time.time(), timezone.utc).strftime("%Y-%m-%d")


def _load(proc):
    try:
        with open(_path(proc), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def start(proc):
    """Який процес пише (bot / app). Викликати раз при старті."""
    with _lock:
        _state["proc"], _state["data"] = proc, _load(proc)


def flush(force=False):
    with _lock:
        proc, data = _state["proc"], _state["data"]
        if not proc or data is None or (not force and time.time() - _state["flushed"] < FLUSH_SEC):
            return
        cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
        for k in [k for k in data if k < cutoff]:
            data.pop(k, None)
        snap = json.dumps(data, ensure_ascii=False)
        _state["flushed"] = time.time()
    try:
        os.makedirs(DIR, exist_ok=True)
        tmp = _path(proc) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(snap)
        os.replace(tmp, _path(proc))
    except OSError as e:
        logger.info("activity: не записано: %s", e)


def record(kind, uid, tag=None, now=None):
    """Людина `uid` зробила `kind` (у клані `tag`, якщо відомо). Дешево: лише множина в пам'яті."""
    if kind not in KINDS or not uid:
        return
    with _lock:
        data = _state["data"]
        if data is None:
            return
        day = data.setdefault(_day(now), {}).setdefault(kind, {})
        if not _state.get("first"):
            _state["first"] = True
            logger.info("activity: перша подія (%s)", kind)
        tags = day.setdefault(str(int(uid)), [])
        if tag and tag not in tags:
            tags.append(tag)
    flush()


def summary(now=None):
    """{"d1": {kind: людей}, "d7": {...}, "all": {"d1", "d7"}, "clans": {tag: людей за 7 днів}} з обох файлів."""
    now = now or time.time()
    days1 = {_day(now)}
    days7 = {_day(now - i * 86400) for i in range(7)}
    merged = {}
    for proc in ("bot", "app"):
        for day, kinds in _load(proc).items():
            for kind, users in (kinds or {}).items():
                merged.setdefault(day, {}).setdefault(kind, {}).update(users or {})
    out = {"d1": {}, "d7": {}, "all": {}, "clans": {}}
    for label, days in (("d1", days1), ("d7", days7)):
        every = set()
        for kind in KINDS:
            users = set()
            for day in days:
                users |= set((merged.get(day) or {}).get(kind) or {})
            out[label][kind] = len(users)
            every |= users
        out["all"][label] = len(every)
    per = {}
    for day in days7:
        for kind, users in (merged.get(day) or {}).items():
            for uid, tags in (users or {}).items():
                for t in tags or []:
                    per.setdefault(t, set()).add(uid)
    out["clans"] = {t: len(u) for t, u in per.items()}
    return out


def install(bot, db):
    """Бот: кожне оновлення від людини — у лічильник. Обгортаємо process_new_updates, обробників не чіпаємо."""
    start("bot")
    orig = bot.process_new_updates

    def tag_of(chat_id):
        t = (db.get("bot_instances") or {}).get(str(chat_id))
        return str(t).lstrip("#").upper() if t else None

    def wrapped(updates):
        for u in updates or []:
            try:
                m, c = getattr(u, "message", None), getattr(u, "callback_query", None)
                if c and c.from_user and not c.from_user.is_bot:
                    chat = getattr(getattr(c, "message", None), "chat", None)
                    record("btn", c.from_user.id, tag_of(chat.id) if chat else None)
                elif m and m.from_user and not m.from_user.is_bot:
                    tag = tag_of(m.chat.id) if m.chat.type != "private" else None
                    if (m.text or "").startswith("/"):
                        record("cmd", m.from_user.id, tag)
                    elif tag:
                        record("msg", m.from_user.id, tag)
            except Exception as e:  # noqa: BLE001 — лічильник не має ламати обробку
                logger.debug("activity: %s", e)
        return orig(updates)

    bot.process_new_updates = wrapped
    logger.info("activity: лічильник увімкнено")
