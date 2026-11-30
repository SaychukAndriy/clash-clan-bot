"""
Цифри росту для Панелі власника (17.09.2026).

Без них рішення «переписати гайд», «додати Stars» чи «чому не купують» ухвалюються навмання.

Дві частини:

- **Журнал подій воронки** — `archive/growth.jsonl`, по рядку на подію. Це append-only дані, тож
  у базі їм не місце (`save_db` переписує базу цілком десятки разів на день). Стан майстра
  (`connect_flow`) живе добу й зникає — без журналу «скільки почали й кинули за місяць» не
  порахувати. Події: `start` (почав майстер або бота додали в групу без клану), `connected`,
  `abandoned` (майстер кинуто, `report_abandoned`), `removed` (бота вилучили з чату клану).
  Пише лише бот (`is_read_only`).
- **Зведення** (`summary`) — з журналу плюс те, що вже лежить у базі: `connected_ts`, остання
  синхронізація складу, остання команда сорука (`last_cmd_ts`). Тарифів і конверсії «пробний → Pro» більше
  немає — тарифи скасовано (27.09.2026, код прибрано 06.10.2026).
"""
import json
import os
import time

from .config_runtime import DB_FILE
from .logging_config import module_logger

logger = module_logger(__name__)

KINDS = ("start", "connected", "abandoned", "removed")
DAY = 86400
ACTIVE_CMD_SEC = 7 * DAY
ALIVE_SYNC_SEC = 2 * DAY


def log_path():
    return os.path.join(os.path.dirname(os.path.abspath(DB_FILE)) or ".", "archive", "growth.jsonl")


def record(kind, uid=None, tag=None, now=None, path=None, chat=None):
    """Дописати подію. Ніколи не падає: цифри не варті зірваного підключення."""
    try:
        from .templates_db import is_read_only

        if is_read_only() or kind not in KINDS:
            return False
        path = path or log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        row = {"ts": int(now or time.time()), "kind": kind}
        if uid is not None:
            row["uid"] = int(uid)
        if tag:
            row["tag"] = str(tag).lstrip("#").upper()
        if chat:
            row["chat"] = int(chat)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return True
    except Exception as e:  # noqa: BLE001
        logger.info("growth: подія %s не записалась: %s", kind, e)
        return False


def read_events(path=None):
    out = []
    try:
        with open(path or log_path(), encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue  # обірваний останній рядок — пропускаємо, а не валимо панель
    except OSError:
        pass
    return out


def _window(events, kind, since):
    return [e for e in events if e.get("kind") == kind and e.get("ts", 0) >= since]


def summary(db, events, owner_id=None, now=None):
    """{"funnel": {"7": {...}, "30": {...}}, "clans": {...}}."""
    now = int(now or time.time())
    owner = int(owner_id) if owner_id is not None else None
    events = [e for e in events if owner is None or e.get("uid") != owner]
    clans = db.get("clans") or {}

    funnel = {}
    for days in (7, 30):
        since = now - days * DAY
        starts = {e.get("uid") for e in _window(events, "start", since) if e.get("uid") is not None}
        group_starts = sum(1 for e in _window(events, "start", since) if e.get("uid") is None)
        connected = _window(events, "connected", since)
        funnel[str(days)] = {
            "started": len(starts) + group_starts,
            "connected": len(connected),
            "abandoned": len(_window(events, "abandoned", since)),
            "removed": len(_window(events, "removed", since)),
            "new_clans": sum(1 for c in clans.values() if int((c or {}).get("connected_ts") or 0) >= since),
        }

    alive = sum(1 for c in clans.values() if now - int((c or {}).get("members_sync_last_ok_ts") or 0) < ALIVE_SYNC_SEC)
    used = sum(1 for c in clans.values() if now - int((c or {}).get("last_cmd_ts") or 0) < ACTIVE_CMD_SEC)
    return {
        "funnel": funnel,
        "clans": {"total": len(clans), "alive": alive, "used_7d": used},
    }
