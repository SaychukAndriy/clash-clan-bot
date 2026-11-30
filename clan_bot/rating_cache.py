"""
Рейтинг гравців АКТУАЛЬНОГО складу (логіка `/del_analytics_curr`) — порахований наперед.

Саме актуального: 14.09.2026 картинка в приват показала 60 людей, з них десяток
давно вийшли з клану (так рахує `/del_analytics` — «усі, хто грав ці 5 тижнів»),
і таблиця розповзлась на дві картинки. Потрібен склад на момент оновлення.

Навіщо. Застосунок показує рейтинг живою таблицею, а рахується він із журналу
гонок гри: заміряно 14.09.2026 — 10–19 с на клан (Family Ukraine 19.3 с). Під
пальцем людини це неприйнятно, а рахувати ТАК САМО, як картинка, треба: інакше
«у боті одне число, у застосунку інше».

Тому бот раз на кілька годин кладе готовий результат у
`archive/rating/<ТЕГ>.json`, а застосунок його лише читає. Порожній результат
(гра не віддала журнал) робочий файл не затирає.
"""
import threading
import time

from . import archive_store
from .logging_config import module_logger
from .templates_db import db

logger = module_logger(__name__)

RATING_FRESH_H = 3
_busy = threading.Lock()


def record_from(stats, period_meta, finished_by_3, now=None):
    """Стиснути результат `get_historical_score_data` до того, що потрібно екрану."""
    rows = []
    for r in stats or []:
        rows.append({
            "tag": r.get("tag"),
            "name": r.get("name") or r.get("tag"),
            "level": int(r.get("level") or 0),
            "weeks_played": int(r.get("weeks_played") or 0),
            "weeks_total": int(r.get("weeks_total") or 5),
            "total_sum": int(round(float(r.get("total_sum") or 0))),
            "analytics": round(float(r.get("analytics") or 0), 1),
        })
    return {"generated": int(now or time.time()),
            "source": (period_meta or {}).get("source"),
            # Підпис періоду для картинки в приват — той самий, що в команді.
            "period_meta": period_meta or {},
            "finished_by_3": bool(finished_by_3),
            "rows": rows}


def is_stale(rec, now=None, hours=RATING_FRESH_H):
    gen = int((rec or {}).get("generated") or 0)
    # Пів години допуску: планувальник перевіряє раз на 20 хвилин, і без нього
    # рейтинг оновлювався б то за 3 години, то за 3 години 20 хвилин.
    return not gen or (now or time.time()) - gen >= hours * 3600 - 1800


def refresh_clan(tag):
    from .analytics import cw_finished_by_3_days_for_analytics, get_del_analytics_curr_stats

    started = time.time()
    stats, meta = get_del_analytics_curr_stats(tag)
    if not stats:
        logger.info("рейтинг %s: гра не віддала даних — лишаю попередній", tag)
        return False
    try:
        finished = bool(cw_finished_by_3_days_for_analytics(tag)[0])
    except Exception:  # noqa: BLE001 — підказка, а не дані
        finished = False
    archive_store.save_rating(tag, record_from(stats, meta, finished))
    # ▲▼ рух за тиждень (clan_bot/rating_moves.py): місця цього тижня — для порівняння наступного.
    try:
        from . import rating_moves

        rating_moves.remember(tag, stats, meta)
    except Exception as e:  # noqa: BLE001 — стрілки не важливіші за сам рейтинг
        logger.info("рейтинг %s: рух не збережено: %s", tag, e)
    logger.info("рейтинг %s: %s гравців за %.1f с", tag, len(stats), time.time() - started)
    return True


def refresh_job(force=False):
    """
    Стартувати перерахунок окремим потоком і одразу повернутись.

    Планувальник однопотоковий: хвилина на всі клани зупинила б синхронізацію й
    нагадування.
    """
    from .clan_api import is_module_enabled

    if not _busy.acquire(blocking=False):
        return False

    def _work():
        try:
            for tag, conf in list((db.get("clans") or {}).items()):
                if not is_module_enabled(conf or {}, "analytics"):
                    continue
                if not force and not is_stale(archive_store.rating_for(tag)):
                    continue
                try:
                    refresh_clan(tag)
                except Exception as e:  # noqa: BLE001 — один клан не валить решту
                    logger.error("рейтинг %s не порахувався: %s", tag, e, exc_info=True)
        finally:
            _busy.release()

    threading.Thread(target=_work, name="rating-cache", daemon=True).start()
    return True
