"""
Цикл 4 тижні від підключення клану (погоджено 27.09.2026, уточнено того ж дня).

- 3-й тиждень циклу (NUDGE_DAY): тому, хто підключав клан, у приват — коротке «не забудь підтримати
  автора бота, напиши йому @…». Лише в приват; раз за цикл; удень за часом клану.
- Кінець 4-го тижня (початок кожного наступного циклу): власнику — «клан "назва" з ботом уже N тижнів».

Не пишемо тому, хто підключав: клан на паузі; той, хто підключав, сам підтримав за останній цикл
(дякувати треба, а не нагадувати).

Межа, яку не можна переходити: нагадування — прохання, не вимога. Бот нічого не вимикає через те,
що клан не підтримав, — інакше донат стає платою за роботу бота, а її забороняє Fan Content Policy
Supercell (clan_bot/support.py). Тому й повідомлення власнику — лише «скільки клан з ботом».
"""
import html
import time
from datetime import datetime, timezone

from .i18n import tr
from .logging_config import module_logger

logger = module_logger(__name__)

CYCLE_DAYS = 28
NUDGE_DAY = 21
DAY = 86400
DAY_HOURS = range(10, 21)  # пишемо вдень, не вночі
OWNER_TZ = "Europe/Kyiv"


def cycle_of(conf, now):
    """(номер циклу, день у циклі) від підключення клану. None — дата підключення невідома."""
    start = int(conf.get("connected_ts") or 0)
    if not start or now < start:
        return None
    age = now - start
    return int(age // (CYCLE_DAYS * DAY)), int((age % (CYCLE_DAYS * DAY)) // DAY)


def supported_since(db, uid, since):
    rec = (db.get("supporters") or {}).get(str(uid)) or {}
    return any((i.get("ts") or 0) >= since for i in rec.get("items") or [])


def due_nudges(db, now, local_hour_of):
    """[(тег, conf, номер циклу)] — кому з тих, хто підключав, сьогодні нагадати."""
    out = []
    for tag, conf in (db.get("clans") or {}).items():
        if not isinstance(conf, dict) or conf.get("paused") or not conf.get("connected_by"):
            continue
        cyc = cycle_of(conf, now)
        if not cyc or cyc[1] < NUDGE_DAY or conf.get("support_nudge") == cyc[0]:
            continue
        if local_hour_of(conf) not in DAY_HOURS:
            continue
        if supported_since(db, conf["connected_by"], now - CYCLE_DAYS * DAY):
            conf["support_nudge"] = cyc[0]  # цей цикл закрито подякою — і не нагадуємо
            continue
        out.append((tag, conf, cyc[0]))
    return out


def due_owner_notes(db, now, owner_hour):
    """[(тег, conf, повних циклів)] — про які клани сказати власнику «уже 4·N тижні»."""
    if owner_hour not in DAY_HOURS:
        return []
    out = []
    for tag, conf in (db.get("clans") or {}).items():
        if not isinstance(conf, dict):
            continue
        cyc = cycle_of(conf, now)
        if not cyc or cyc[0] < 1 or conf.get("owner_cycle_note") == cyc[0]:
            continue
        out.append((tag, conf, cyc[0]))
    return out


def nudge_text(conf, lang, author):
    name = html.escape(str(conf.get("name") or conf.get("tag") or ""))
    return tr(
        lang,
        f"💛 <b>Не забудь підтримати автора бота — напиши йому: {author}</b>\n\n"
        f"Бот у клані <b>{name}</b> працює вже 3 тижні. Якщо він допомагає — підтримай автора або просто "
        "напиши, що варто покращити.",
        f"💛 <b>Don't forget to support the bot's author — message them: {author}</b>\n\n"
        f"The bot has been working in <b>{name}</b> for 3 weeks. If it helps, support the author or just "
        "tell them what to improve.",
    )


def owner_text(db, conf, cycles):
    name = html.escape(str(conf.get("name") or conf.get("tag") or ""))
    since = datetime.fromtimestamp(int(conf["connected_ts"]), timezone.utc).strftime("%d.%m.%Y")
    who = ""
    uid = conf.get("connected_by")
    if uid:
        handle = next((p.get("tg") for p in (db.get("players") or {}).values()
                       if p and p.get("telegram_user_id") == uid and p.get("tg")), None)
        who = f"\nПідключав: {html.escape(str(handle))}" if handle else f'\nПідключав: <a href="tg://user?id={int(uid)}">профіль</a>'
    return (f"📅 Клан «<b>{name}</b>» (<code>#{html.escape(str(conf.get('tag') or ''))}</code>) підключений "
            f"уже <b>{cycles * 4} тижні</b> — з {since}." + who
            + ("\n⏸ Зараз на паузі." if conf.get("paused") else ""))


def run(bot, db, save_db, owner_id, now=None):
    """(скільки нагадувань пішло, скільки повідомлень власнику)."""
    from . import support
    from .clan_api import get_private_chat_ui_lang
    from .logging_config import _get_timezone

    now = now or time.time()

    def hour_in(tz_name):
        return datetime.fromtimestamp(now, timezone.utc).astimezone(_get_timezone(tz_name)).hour

    nudges = due_nudges(db, now, lambda c: hour_in(c.get("timezone", "Europe/Kyiv")))
    notes = due_owner_notes(db, now, hour_in(OWNER_TZ))
    nudged = 0
    for tag, conf, n in nudges:
        # Позначку ставимо ДО відправки: краще раз не написати, ніж писати щогодини при збої.
        conf["support_nudge"] = n
        uid = int(conf["connected_by"])
        lang = get_private_chat_ui_lang(uid, None)
        _t, kb = support.screen(lang)
        try:
            bot.send_message(uid, nudge_text(conf, lang, support.author()), parse_mode="HTML", reply_markup=kb)
            nudged += 1
            logger.info("support_cycle: %s, цикл %s — нагадано", tag, n)
        except Exception as e:  # noqa: BLE001 — не почав діалог чи заблокував: у чат не пишемо, так домовлено
            logger.info("support_cycle: %s — у приват не дійшло: %s", tag, e)

    noted = 0
    for tag, conf, n in notes:
        conf["owner_cycle_note"] = n
        try:
            bot.send_message(int(owner_id), owner_text(db, conf, n), parse_mode="HTML")
            noted += 1
        except Exception as e:  # noqa: BLE001
            logger.warning("support_cycle: власнику про %s не пішло: %s", tag, e)
    if nudges or notes:
        save_db(db)
    return nudged, noted


def job():
    """Щогодинна задача планувальника."""
    from .config_runtime import OWNER_ID, bot
    from .templates_db import db, save_db

    try:
        run(bot, db, save_db, OWNER_ID)
    except Exception as e:  # noqa: BLE001
        logger.warning("support_cycle: %s", e, exc_info=True)
