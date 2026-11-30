"""
Облік доступності офіційного API Clash Royale + періодичний ping і алерти в лог-чати.
"""

from __future__ import annotations

import html
import logging
import time

from .logging_config import _get_timezone
from .config_runtime import (
    CLASH_API_HEALTH_ALARM_THROTTLE_SEC,
    CLASH_API_HEALTH_PROBE_FAIL_STREAK,
    CLASH_API_HEALTHCHECK_MINUTES,
)
from .templates_db import CLAN_TAG, bot, db, save_db

logger = logging.getLogger("cr_clan_helper.clash_api_health")

KEY = "clash_api_health"


def _h():
    return db.setdefault(KEY, {})


# Скільки останніх помилок тримаємо, щоб рахувати «за добу». Кількість запитів до API
# на день — сотні, тож 200 записів вистачає навіть коли все горить.
FAIL_LOG_MAX = 200
# Пороги «свіжості» для діагностики підсистем (секунди).
STALE_WARN_MEMBERS_SEC = 6 * 3600
STALE_WARN_TRACKER_SEC = 6 * 3600
STALE_WARN_CW_STATS_SEC = 3 * 24 * 3600
# Після цього часу без жодного успішного запиту вердикт стає «давно не було запитів».
IDLE_WARN_SEC = 2 * 3600


def _note_fail_ts(h: dict, now: int) -> None:
    """Додає позначку часу помилки в кільцевий лог (для лічильника «за добу»)."""
    log = [int(t) for t in (h.get("fail_log") or []) if t]
    log.append(int(now))
    h["fail_log"] = log[-FAIL_LOG_MAX:]


def _fails_since(h: dict, seconds: int) -> int:
    cutoff = int(time.time()) - int(seconds)
    return sum(1 for t in (h.get("fail_log") or []) if int(t or 0) >= cutoff)


def _ago_label(ts, lang: str = "uk") -> str:
    """«щойно» / «12 хв тому» / «3 год тому» / «2 дн тому»; None → «—»."""
    try:
        ts_i = int(ts or 0)
    except (TypeError, ValueError):
        return "—"
    if ts_i <= 0:
        return "—"
    d = max(0, int(time.time()) - ts_i)
    if d < 90:
        return "щойно" if lang == "uk" else "just now"
    if d < 3600:
        n = d // 60
        return f"{n} хв тому" if lang == "uk" else f"{n} min ago"
    if d < 24 * 3600:
        n = d // 3600
        return f"{n} год тому" if lang == "uk" else f"{n} h ago"
    n = d // (24 * 3600)
    return f"{n} дн тому" if lang == "uk" else f"{n} d ago"


def _freshness_mark(ts, warn_after_sec: int) -> str:
    """✅ якщо свіже, ⚠️ якщо застаріло, ❔ якщо запису немає."""
    try:
        ts_i = int(ts or 0)
    except (TypeError, ValueError):
        ts_i = 0
    if ts_i <= 0:
        return "❔"
    return "✅" if (int(time.time()) - ts_i) <= warn_after_sec else "⚠️"


def _short_path(path: str, max_len: int = 48) -> str:
    p = (path or "").strip()
    if len(p) <= max_len:
        return p
    return "…" + p[-(max_len - 1) :]


# Як часто позначку «API живий» справді класти на диск.
#
# Раніше вона писалась після КОЖНОГО вдалого запиту до API гри — а це цілий
# файл бази (1.2 МБ, ~170 мс) заради оновлення однієї мітки часу. Виходило 26
# записів за хвилину, тобто запис кожні 2.3 секунди: диск, замок бази й,
# заразом, кеш відповідей застосунку, який після кожного запису ставав
# недійсним і майже ніколи не спрацьовував.
#
# У памʼяті мітку оновлюємо ЗАВЖДИ — усе, що читає `db`, бачить свіже. На диск
# вона доїде або цим таймером, або з найближчим збереженням бота. Втратити при
# аварії можна щонайбільше пʼять хвилин діагностичної мітки: у панелі власника
# це «востаннє API відповідав о …», і пʼять хвилин там нічого не вирішують.
HEALTH_OK_FLUSH_SEC = 300
_last_ok_flush = 0.0


def record_clash_api_ok(path: str = "") -> None:
    """Після HTTP 200 і успішного JSON."""
    global _last_ok_flush
    try:
        h = dict(db.get(KEY) or {})
        now = int(time.time())
        h["last_ok_ts"] = now
        if path:
            h["last_ok_path"] = _short_path(path)
        db[KEY] = h
        if now - _last_ok_flush >= HEALTH_OK_FLUSH_SEC:
            _last_ok_flush = now
            save_db(db)
    except Exception as e:
        logger.debug("record_clash_api_ok: %s", e)


def record_clash_api_http_client_error(status_code: int, path: str = "") -> None:
    """4xx (крім 429 у циклі — але 429 зазвичай ретраїться; фінальний провал іде в exhausted)."""
    try:
        h = dict(db.get(KEY) or {})
        now = int(time.time())
        h["last_fail_ts"] = now
        h["last_fail_kind"] = f"http_{int(status_code)}"
        h["last_fail_status"] = int(status_code)
        h["last_fail_path"] = _short_path(path)
        h["last_fail_detail"] = ""
        _note_fail_ts(h, now)
        db[KEY] = h
        save_db(db)
    except Exception as e:
        logger.debug("record_clash_api_http_client_error: %s", e)


def record_clash_api_request_exhausted(
    path: str = "",
    last_status: int | None = None,
    exc: BaseException | None = None,
) -> None:
    """Усі спроби _api_get_json вичерпано (мережа, таймаут, 5xx, 429 після ретраїв)."""
    try:
        kind = "exhausted"
        detail = ""
        if last_status is not None:
            if last_status == 429:
                kind = "rate_limit"
            elif last_status >= 500:
                kind = "http_5xx"
            else:
                kind = f"http_{last_status}"
        if exc is not None:
            en = type(exc).__name__
            if "Timeout" in en or "timeout" in str(exc).lower():
                kind = "timeout"
            elif _is_conn_exc(exc):
                kind = "network"
            detail = f"{en}: {exc}"[:200]
        h = dict(db.get(KEY) or {})
        now = int(time.time())
        h["last_fail_ts"] = now
        h["last_fail_kind"] = kind
        h["last_fail_status"] = last_status
        h["last_fail_path"] = _short_path(path)
        h["last_fail_detail"] = detail
        _note_fail_ts(h, now)
        db[KEY] = h
        save_db(db)
    except Exception as e:
        logger.debug("record_clash_api_request_exhausted: %s", e)


def _is_conn_exc(e: BaseException) -> bool:
    from .clan_api import _is_connection_error

    return _is_connection_error(e)


def pick_healthcheck_clan_tag() -> str:
    """Будь-який відомий тег клану з БД для легкого GET /clans/{tag}."""
    from .clan_api import normalize_tag

    clans = db.get("clans") or {}
    for t in clans.keys():
        nt = normalize_tag(t)
        if nt:
            return nt
    return normalize_tag(CLAN_TAG) or ""


def note_scheduled_probe_success() -> None:
    h = dict(db.get(KEY) or {})
    h["probe_streak"] = 0
    h["last_probe_ok"] = True
    h["last_probe_ts"] = int(time.time())
    db[KEY] = h
    save_db(db)


def note_scheduled_probe_failure() -> None:
    h = dict(db.get(KEY) or {})
    streak = int(h.get("probe_streak") or 0) + 1
    h["probe_streak"] = streak
    h["last_probe_ok"] = False
    h["last_probe_ts"] = int(time.time())
    db[KEY] = h
    save_db(db)
    if streak >= CLASH_API_HEALTH_PROBE_FAIL_STREAK:
        maybe_send_health_alarm()


def maybe_send_health_alarm() -> None:
    """Один «залп» на throttle: унікальні log_chat_id."""
    try:
        h = dict(db.get(KEY) or {})
        now = int(time.time())
        last_alarm = int(h.get("last_alarm_ts") or 0)
        if now - last_alarm < CLASH_API_HEALTH_ALARM_THROTTLE_SEC:
            return
        h["last_alarm_ts"] = now
        db[KEY] = h
        save_db(db)
    except Exception as e:
        logger.error("maybe_send_health_alarm: %s", e)
        return

    msg_uk = (
        "⚠️ <b>Перевірка API Clash Royale</b>\n"
        f"Легкий запит не вдався <b>{CLASH_API_HEALTH_PROBE_FAIL_STREAK}</b> рази поспіль.\n"
        "Ймовірні причини: <b>IP не у whitelist</b>, прострочений <b>токен</b>, мережа.\n"
        "Перевірте кабінет на developer.clashroyale.com та лог бота."
    )
    seen = set()
    for conf in (db.get("clans") or {}).values():
        if not isinstance(conf, dict):
            continue
        lid = conf.get("log_chat_id")
        if not lid or lid in seen:
            continue
        seen.add(lid)
        try:
            bot.send_message(int(lid), msg_uk, parse_mode="HTML", disable_web_page_preview=True)
        except Exception as e:
            logger.warning("health alarm to log %s: %s", lid, e)


def run_scheduled_healthcheck() -> None:
    """Виклик з планувальника: один GET clans/{{tag}}, retries=1."""
    from .clan_api import _api_get_json

    tag = pick_healthcheck_clan_tag()
    if not tag:
        logger.debug("healthcheck: no clan tag")
        return
    path = f"clans/%23{tag}"
    try:
        data = _api_get_json(
            path=path,
            retries=1,
            backoff_sec=1,
            log_context=f"healthcheck clan={tag}",
        )
    except Exception as e:
        logger.error("healthcheck exception: %s", e)
        note_scheduled_probe_failure()
        return
    if data is not None:
        note_scheduled_probe_success()
    else:
        note_scheduled_probe_failure()


def _fmt_ts(ts: int | None, tz_id: str) -> str:
    if not ts:
        return "—"
    try:
        from datetime import datetime, timezone

        dt = datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(_get_timezone(tz_id))
        return dt.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return str(ts)


def _kind_label(kind: str, lang: str) -> str:
    m_uk = {
        "http_403": "HTTP 403 (доступ заборонено — часто IP)",
        "http_401": "HTTP 401 (невірний токен)",
        "http_404": "HTTP 404 (ресурс не знайдено)",
        "timeout": "таймаут",
        "network": "мережа / DNS / SSL",
        "rate_limit": "HTTP 429 (rate limit)",
        "http_5xx": "HTTP 5xx (сервер Supercell)",
        "exhausted": "запит не вдався після усіх спроб",
    }
    m_en = {
        "http_403": "HTTP 403 (forbidden — often IP)",
        "http_401": "HTTP 401 (invalid token)",
        "http_404": "HTTP 404 (not found)",
        "timeout": "timeout",
        "network": "network / DNS / SSL",
        "rate_limit": "HTTP 429 (rate limit)",
        "http_5xx": "HTTP 5xx (Supercell server)",
        "exhausted": "request failed after all retries",
    }
    m = m_uk if lang == "uk" else m_en
    return m.get(kind or "", kind or "—")


def _clan_subsystems_lines(conf: dict | None, lang: str) -> list:
    """
    Свіжість підсистем, які працюють на даних API. Головне доповнення до HTTP-статусу:
    запити можуть віддавати 200, а бот при цьому мовчки не оновлює склад чи трекер
    колод — по одному лише HTTP цього не видно.
    """
    if not conf:
        return []
    name = str(conf.get("name") or conf.get("tag") or "—")
    season = conf.get("last_cw_season_id")
    rows = [
        (
            "Склад клану (sync)" if lang == "uk" else "Clan roster (sync)",
            conf.get("members_sync_last_ok_ts"),
            STALE_WARN_MEMBERS_SEC,
        ),
        (
            "Трекер колод КВ" if lang == "uk" else "CW deck tracker",
            conf.get("cw_deck_tracker_last_ok_ts"),
            STALE_WARN_TRACKER_SEC,
        ),
        (
            "Останній /cw_stats" if lang == "uk" else "Last /cw_stats",
            conf.get("cw_stats_last_ok_ts"),
            STALE_WARN_CW_STATS_SEC,
        ),
    ]
    out = [
        "",
        (f"🧩 <b>Дані по клану {html.escape(name)}</b>"
         if lang == "uk" else f"🧩 <b>Data for {html.escape(name)}</b>"),
    ]
    for label, ts, warn_after in rows:
        out.append(f"{_freshness_mark(ts, warn_after)} {label}: <b>{_ago_label(ts, lang)}</b>")
    if season in (None, ""):
        out.append(
            "⚠️ Сезон КВ: <b>не визначається</b>" if lang == "uk"
            else "⚠️ CW season: <b>cannot resolve</b>"
        )
    else:
        out.append(
            f"✅ Сезон КВ: <b>{html.escape(str(season))}</b>" if lang == "uk"
            else f"✅ CW season: <b>{html.escape(str(season))}</b>"
        )
    return out


def format_api_status_html(conf: dict | None) -> str:
    """Текст для /api_status та кнопки в /setup: вердикт, деталі API, стан підсистем."""
    lang = (conf or {}).get("language", "uk")
    tz_id = (conf or {}).get("timezone", "Europe/Kyiv")
    h = db.get(KEY) or {}

    last_ok = int(h.get("last_ok_ts") or 0)
    last_fail = int(h.get("last_fail_ts") or 0)
    kind = h.get("last_fail_kind") or ""
    st = h.get("last_fail_status")
    fail_path = h.get("last_fail_path") or "—"
    detail = h.get("last_fail_detail") or ""
    probe_ts = h.get("last_probe_ts")
    probe_ok = h.get("last_probe_ok")
    streak = int(h.get("probe_streak") or 0)
    fails_24h = _fails_since(h, 24 * 3600)
    now = int(time.time())

    title = ("📡 <b>Статус API Clash Royale</b>" if lang == "uk"
             else "📡 <b>Clash Royale API status</b>")

    # Вердикт: помилка після останнього успіху — проблема; давно нічого не питали — окремий стан.
    if last_ok <= 0 and last_fail <= 0:
        verdict = ("❔ <b>Немає даних</b> — бот ще не звертався до API."
                   if lang == "uk" else "❔ <b>No data</b> — the bot hasn't called the API yet.")
    elif last_fail > last_ok:
        why = _kind_label(kind, lang)
        verdict = (
            f"⚠️ <b>Проблема</b> — останній запит невдалий ({html.escape(why)}), "
            f"востаннє працювало {_ago_label(last_ok, lang)}."
            if lang == "uk" else
            f"⚠️ <b>Problem</b> — last request failed ({html.escape(why)}), "
            f"last success {_ago_label(last_ok, lang)}."
        )
    elif now - last_ok > IDLE_WARN_SEC:
        verdict = (
            f"🕒 <b>Тиша</b> — успішних запитів не було {_ago_label(last_ok, lang)}. "
            "Якщо бот працює, це нормально вночі."
            if lang == "uk" else
            f"🕒 <b>Idle</b> — no successful requests since {_ago_label(last_ok, lang)}."
        )
    else:
        verdict = (f"✅ <b>Працює</b> — останній успішний запит {_ago_label(last_ok, lang)}."
                   if lang == "uk" else f"✅ <b>Working</b> — last success {_ago_label(last_ok, lang)}.")

    lines = [title, verdict, ""]

    if lang == "uk":
        lines.append(f"Помилок за добу: <b>{fails_24h}</b>")
        lines.append(
            f"Планова перевірка (раз на {CLASH_API_HEALTHCHECK_MINUTES} хв): "
            f"<b>{'✅ OK' if probe_ok is True else ('❌ ні' if probe_ok is False else '—')}</b>, "
            f"{_ago_label(probe_ts, lang)}"
        )
        if streak:
            lines.append(
                f"Невдач поспіль: <b>{streak}</b> "
                f"(алерт у лог після {CLASH_API_HEALTH_PROBE_FAIL_STREAK})"
            )
    else:
        lines.append(f"Errors in 24h: <b>{fails_24h}</b>")
        lines.append(
            f"Scheduled probe (every {CLASH_API_HEALTHCHECK_MINUTES} min): "
            f"<b>{'✅ OK' if probe_ok is True else ('❌ fail' if probe_ok is False else '—')}</b>, "
            f"{_ago_label(probe_ts, lang)}"
        )
        if streak:
            lines.append(
                f"Failures in a row: <b>{streak}</b> "
                f"(log alert after {CLASH_API_HEALTH_PROBE_FAIL_STREAK})"
            )

    # Деталі останньої помилки показуємо, лише поки вони актуальні: коли після неї
    # були успішні запити й вона старша за годину — досить одного рядка, інакше
    # давній таймаут лякає щоразу, хоча все давно працює.
    if last_fail > 0:
        stale_fail = last_fail < last_ok and (now - last_fail) > 3600
        if stale_fail:
            lines.append(
                f"<i>Остання помилка: {_ago_label(last_fail, lang)} "
                f"({html.escape(_kind_label(kind, lang))}), відтоді працює.</i>"
                if lang == "uk" else
                f"<i>Last error: {_ago_label(last_fail, lang)} "
                f"({html.escape(_kind_label(kind, lang))}), fine since then.</i>"
            )
        else:
            lines.append("")
            lines.append(
                f"<b>Остання помилка</b> ({_fmt_ts(last_fail, tz_id)}):" if lang == "uk"
                else f"<b>Last error</b> ({_fmt_ts(last_fail, tz_id)}):"
            )
            lines.append(
                html.escape(_kind_label(kind, lang))
                + (f" <code>({st})</code>" if st is not None else "")
            )
            lines.append(f"<code>{html.escape(str(fail_path))}</code>")
            if detail:
                lines.append(f"<pre>{html.escape(detail[:400])}</pre>")

    lines.extend(_clan_subsystems_lines(conf, lang))

    lines.append("")
    if lang == "uk":
        lines.append(
            "<i>HTTP 403 — зазвичай IP сервера не в whitelist у developer portal; "
            "401 — перевірте CLASH_API_TOKEN. «⚠️» біля підсистеми означає, що дані "
            "давно не оновлювались, навіть якщо самі запити проходять.</i>"
        )
    else:
        lines.append(
            "<i>HTTP 403 — usually server IP not whitelisted; 401 — check CLASH_API_TOKEN. "
            "A «⚠️» next to a subsystem means its data is stale even if requests succeed.</i>"
        )
    return "\n".join(lines)
