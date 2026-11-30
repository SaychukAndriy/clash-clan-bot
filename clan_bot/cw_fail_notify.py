"""
Сповіщення в чат соруків (log), коли немає даних КВ/колізею або /cw_stats падає.
"""

from __future__ import annotations

import html
import logging
import time
import traceback

from .clan_api import normalize_tag
from .config_runtime import bot
from .templates_db import db, save_db

logger = logging.getLogger("cr_clan_helper.cw_fail_notify")


def touch_clan_persist_field(clan_norm: str, field: str) -> bool:
    """
    Оновлює числовий timestamp у записі клану в db['clans'] (без save_db).
    Повертає True, якщо клан знайдено за ключем або за conf['tag'].
    """
    nt = normalize_tag(clan_norm or "")
    if not nt or not field:
        return False
    clans = db.setdefault("clans", {})
    for key, c in list(clans.items()):
        if not isinstance(c, dict):
            continue
        if normalize_tag(str(key)) == nt or normalize_tag(c.get("tag") or "") == nt:
            cd = dict(c)
            cd[field] = int(time.time())
            clans[key] = cd
            db["clans"] = clans
            return True
    return False


CW_FAIL_NOTIFY_THROTTLE_SEC = 45 * 60
CW_STALE_AFTER_OK_SEC = 20 * 3600
CW_STALE_REMIND_THROTTLE_SEC = 24 * 3600


def _notify_throttle_seconds_since(clan_tag_norm: str, bucket: str) -> int:
    if not clan_tag_norm:
        return 10**9
    now = int(time.time())
    root = db.get("cw_stats_notify_throttle") or {}
    st = root.get(clan_tag_norm) or {}
    last = int(st.get(bucket, 0) or 0)
    return now - last


def _notify_throttle_mark(clan_tag_norm: str, bucket: str) -> None:
    if not clan_tag_norm:
        return
    root = db.setdefault("cw_stats_notify_throttle", {})
    st = dict(root.get(clan_tag_norm) or {})
    st[bucket] = int(time.time())
    root[clan_tag_norm] = st
    db["cw_stats_notify_throttle"] = root
    save_db(db)


def notify_cw_stats_failure(conf: dict, reason_key: str, detail: str = "") -> None:
    """
    reason_key: no_api | no_data | no_image | exception | last_week_* — окремий throttle на bucket.
    """
    log_id = conf.get("log_chat_id")
    if not log_id:
        return
    tag = normalize_tag(conf.get("tag") or "")
    if not tag:
        return
    if _notify_throttle_seconds_since(tag, f"fail:{reason_key}") < CW_FAIL_NOTIFY_THROTTLE_SEC:
        return

    title = {
        "no_api": "API не повернув currentriverrace (немає відповіді або порожньо).",
        "no_data": "Немає рядків гонки / тренування — статистику КВ не зібрати.",
        "no_image": "Дані є, але не вдалося згенерувати картинку /cw_stats.",
        "exception": "Виняток під час /cw_stats (деталі нижче та в логах бота).",
        "last_week_no_api": "Не вдалося отримати riverracelog (минулий тиждень гонки).",
        "last_week_no_data": "Минулий тиждень: у відповіді API немає таблиці учасників.",
        "last_week_no_render": "Минулий тиждень: не вийшло ні картинка, ні текстовий зведений звіт.",
        "last_week_exception": "Виняток під час кнопки «минулий тиждень» (деталі нижче).",
        "cw_rivals_no_log": "/cw_rivals: немає тижнів riverracelog для розрахунку групи гонки.",
    }.get(reason_key, "Невідома причина.")

    clan_name = html.escape(str(conf.get("name") or tag))
    extra = html.escape(detail[:500]) if detail else ""
    text = (
        f"⚠️ <b>КВ / колізей — немає актуальної інформації</b>\n"
        f"Клан: <b>{clan_name}</b> <code>#{tag}</code>\n"
        f"{html.escape(title)}\n"
    )
    if extra:
        text += f"<pre>{extra}</pre>\n"

    try:
        bot.send_message(int(log_id), text, parse_mode="HTML", disable_web_page_preview=True)
        _notify_throttle_mark(tag, f"fail:{reason_key}")
    except Exception as e:
        logger.error("notify_cw_stats_failure send: %s", e)


def notify_cw_stats_exception(conf: dict, exc: BaseException) -> None:
    tb = traceback.format_exc()[-3500:]
    notify_cw_stats_failure(conf, "exception", f"{type(exc).__name__}: {exc}\n\n{tb}")


def record_cw_stats_success(conf: dict) -> None:
    """Після успішної відправки картинки /cw_stats."""
    tag = normalize_tag(conf.get("tag") or "")
    if not tag:
        return
    clans = db.setdefault("clans", {})
    c = dict(clans.get(tag) or {})
    c["cw_stats_last_ok_ts"] = int(time.time())
    clans[tag] = c
    db["clans"] = clans
    save_db(db)


def check_cw_stats_stale_reminders() -> None:
    """
    Раз на добу (throttle): якщо під час бойових днів давно не було успішного /cw_stats — нагадування в лог.
    """
    from .logging_config import is_cw_training_effective
    from .sync_cw import cw_race_state_for_auto_jobs

    now = int(time.time())
    for tag, conf in list((db.get("clans") or {}).items()):
        if not isinstance(conf, dict):
            continue
        log_id = conf.get("log_chat_id")
        if not log_id:
            continue
        nt = normalize_tag(tag)
        if not nt:
            continue
        is_tr_api, _, _, _, is_colo = cw_race_state_for_auto_jobs(clan_tag=nt)
        # Початок бойових днів (власник, 20.11.2026: «рахувати від четверга, а не від останнього використання» —
        # у тренувальні дні /cw_stats не обов'язковий). Перехід тренування → КВ бачимо самі й запам'ятовуємо.
        st = db.setdefault("cw_stale_state", {}).setdefault(nt, {})
        if is_cw_training_effective(is_tr_api, is_colo, conf):
            st["training"] = True
            continue
        if st.get("training") or not st.get("battle_since"):
            st["battle_since"], st["training"] = now, False
        last_ok = int(conf.get("cw_stats_last_ok_ts") or 0)
        if last_ok <= 0:
            continue
        since = max(last_ok, int(st["battle_since"]))
        if now - since < CW_STALE_AFTER_OK_SEC:
            continue
        if _notify_throttle_seconds_since(nt, "stale_remind") < CW_STALE_REMIND_THROTTLE_SEC:
            continue
        clan_name = html.escape(str(conf.get("name") or nt))
        hours = (now - since) // 3600
        what = (f"Від початку бойових днів (~<b>{hours}</b> год) успішного <code>/cw_stats</code> ще не було."
                if last_ok < int(st["battle_since"]) else
                f"Успішний <code>/cw_stats</code> був ~<b>{hours}</b> год тому.")
        text = (
            f"⏰ <b>Нагадування (КВ)</b>\n"
            f"Клан: <b>{clan_name}</b> <code>#{nt}</code>\n"
            f"{what} Перевірте доступ до API та зробіть тестовий виклик у чаті клану."
        )
        try:
            bot.send_message(int(log_id), text, parse_mode="HTML", disable_web_page_preview=True)
            _notify_throttle_mark(nt, "stale_remind")
        except Exception as e:
            logger.error("check_cw_stats_stale_reminders: %s", e)
