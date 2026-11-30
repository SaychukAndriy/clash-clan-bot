"""
🗓 Щотижневий табель пропусків у чат соруків (06.10.2026, ідея 1 — погоджено з користувачем).

Що: той самий звіт «⚠️ Пропуски колод за минулий тиждень гонки» (`format_cw_last_week_misses_report`), що й
кнопка під /cw_stats, — але сам, без команди. Норма — за цілі бойові дні в клані (week_presence), хто пішов —
окремо. На повідомлення можна відповісти номерами — «📈 Успішність гравців» (numbered_reply).

Коли: понеділок 14:00–14:30 за часом клану. Тиждень гри закінчується в понеділок ~09:30 UTC (12:30 Києва), тож
о 14:00 журнал гонок уже має завершений тиждень; додатково звіряємо, що найсвіжіший запис журналу не старший
за 30 год — інакше звіт був би про позаминулий тиждень, і ми його не шлемо.

Куди: лише окремий чат соруків (`log_chat_id`, не основний) — у чат клану список пропусків не йде.
Перемикач клану `weekly_misses_post` (Налаштування), типово увімкнений. Тарифів немає (support.py: Pro вимкнено
27.09.2026) — нічого не перевіряємо.
Позначка на клан і дату ставиться ДО надсилання — збій не повторює пост кожні 30 с.
"""
import threading
from datetime import datetime, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

SETTING = "weekly_misses_post"
FIRED = "weekly_misses_post_fired"
POST_WEEKDAY = 0
POST_HOUR = 14
POST_WINDOW_MIN = 30
FRESH_SEC = 30 * 3600


def staff_chat(conf):
    """Окремий чат соруків або None (немає або той самий, що основний)."""
    log, main = (conf or {}).get("log_chat_id"), (conf or {}).get("main_chat_id")
    if not log or str(log) == str(main):
        return None
    return log


def due_clans(db, now_utc, tz_fn):
    """[(тег, конфіг, ключ позначки)] — де зараз понеділок 14:00–14:30 і поста ще не було."""
    from .clan_api import setting_enabled

    fired = db.get(FIRED) or {}
    out = []
    for ctag, conf in (db.get("clans") or {}).items():
        if not conf or conf.get("paused") or not setting_enabled(conf, SETTING) or not staff_chat(conf):
            continue
        local = now_utc.astimezone(tz_fn(conf.get("timezone") or "Europe/Kyiv"))
        mins = local.hour * 60 + local.minute
        if local.weekday() != POST_WEEKDAY or not (POST_HOUR * 60 <= mins < POST_HOUR * 60 + POST_WINDOW_MIN):
            continue
        key = f"{ctag}|{local.date().isoformat()}"
        if key not in fired:
            out.append((ctag, conf, key))
    return out


def log_is_fresh(items, now_ts):
    """Найсвіжіший запис журналу гонок завершився не раніше FRESH_SEC тому."""
    try:
        raw = str((items or [{}])[0].get("createdDate") or "")[:15]
        ts = datetime.strptime(raw, "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp()
    except (ValueError, TypeError, IndexError, AttributeError):
        return False
    return 0 <= now_ts - ts <= FRESH_SEC


def send_clan(bot, db, save_db, ctag, conf, now_ts=None):
    """Надіслати табель одного клану. True — надіслали."""
    import time

    from . import numbered_reply
    from .analytics import _riverracelog_items
    from .clan_api import split_for_telegram
    from .sync_cw import collect_ordered_misses, format_cw_last_week_misses_report

    chat = staff_chat(conf)
    if not chat:
        return False
    if not log_is_fresh(_riverracelog_items(clan_tag=ctag), now_ts or time.time()):
        logger.info("weekly_misses_post: %s — журнал гонок ще без минулого тижня, пропускаємо", ctag)
        return False
    text, ordered = collect_ordered_misses(format_cw_last_week_misses_report, ctag)
    if not text:
        return False
    uk = (conf.get("language") or "uk") != "en"
    head = ("🗓 <b>Щотижневий табель</b> — бот надсилає сам щопонеділка (вимкнути: Налаштування)" if uk else
            "🗓 <b>Weekly report</b> — sent by the bot every Monday (turn off in Settings)")
    tail = ("\n\n<i>💡 Відповідай на це повідомлення номерами («1 3») — бот покаже успішність гравців.</i>"
            if ordered and uk else
            "\n\n<i>💡 Reply to this message with numbers («1 3») to see the players' performance.</i>"
            if ordered else "")
    sent = []
    for part in split_for_telegram(head + "\n\n" + text + tail):
        sent.append(bot.send_message(chat, part, parse_mode="HTML", disable_web_page_preview=True))
    if ordered and numbered_reply.remember(db, chat, sent, ctag, ordered):
        save_db(db)
    return True


def run_due(bot, db, save_db, now_utc=None, tz_fn=None, background=True):
    """Для планувальника (кожні 30 с)."""
    from .logging_config import _get_timezone

    now_utc = now_utc or datetime.now(timezone.utc)
    due = due_clans(db, now_utc, tz_fn or _get_timezone)
    if not due:
        return 0
    fired = db.setdefault(FIRED, {})
    cutoff = now_utc.date().toordinal() - 21
    for k in [k for k in fired if _ord(k.split("|")[-1]) < cutoff]:
        fired.pop(k, None)
    for _t, _c, key in due:
        fired[key] = True
    save_db(db)

    def _work():
        for ctag, conf, _key in due:
            try:
                send_clan(bot, db, save_db, ctag, conf)
            except Exception as e:  # noqa: BLE001
                logger.warning("weekly_misses_post: клан %s: %s", ctag, e)

    if background:
        threading.Thread(target=_work, name="weekly_misses_post", daemon=True).start()
    else:
        _work()
    return len(due)


def _ord(iso_date):
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").date().toordinal()
    except ValueError:
        return 0
