"""
📢 Рекомендація каналу новин у чатах кланів (власник, 24.11.2026: «із грудня що 2 тижні рекомендувати наш канал»).

Кожну другу суботу о 12:00 за часом клану, починаючи з 05.12.2026, — одне коротке повідомлення в основний чат
клану з кнопкою «📢 Підписатись». Перемикач клану `channel_promo_post`, типово увімкнений; клан на паузі —
пропускаємо. Позначка ставиться ДО надсилання.
"""
import threading
from datetime import date, datetime, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

SETTING = "channel_promo_post"
FIRED = "channel_promo_fired"
START = date(2026, 12, 5)          # субота; далі кожні 14 днів
EVERY_DAYS = 14
POST_HOUR = 12
POST_WINDOW_MIN = 30
CHANNEL = "crclanhelper_news"


def is_promo_day(d):
    return d >= START and (d - START).days % EVERY_DAYS == 0


def text(lang):
    if lang == "en":
        return ("📢 <b>The bot has a news channel</b> — @crclanhelper_news\n\n"
                "• 🆕 what's new in the bot and how to use it;\n"
                "• 💡 a tip of the week every Monday;\n"
                "• ⚔️ the war meta every Wednesday — the strongest sets, copy straight into the game;\n"
                "• 💎 an underrated set every Friday.\n\n"
                "Subscribe so you don't miss what helps your clan win.")
    return ("📢 <b>У бота є канал новин</b> — @crclanhelper_news\n\n"
            "• 🆕 що нового в боті й як цим користуватись;\n"
            "• 💡 фішка тижня щопонеділка;\n"
            "• ⚔️ мета КВ щосереди — найсильніші сети, копіюються просто в гру;\n"
            "• 💎 недооцінений сет щоп'ятниці.\n\n"
            "Підпишись, щоб не пропустити те, що допомагає клану вигравати.")


def keyboard(lang):
    from telebot import types

    return types.InlineKeyboardMarkup().add(types.InlineKeyboardButton(
        "📢 Subscribe" if lang == "en" else "📢 Підписатись", url=f"https://t.me/{CHANNEL}"))


def due_clans(db, now_utc, tz_fn):
    from .clan_api import setting_enabled

    fired = db.get(FIRED) or {}
    out = []
    for ctag, conf in (db.get("clans") or {}).items():
        if not conf or conf.get("paused") or not conf.get("main_chat_id") or not setting_enabled(conf, SETTING):
            continue
        local = now_utc.astimezone(tz_fn(conf.get("timezone") or "Europe/Kyiv"))
        mins = local.hour * 60 + local.minute
        if not is_promo_day(local.date()) or not (POST_HOUR * 60 <= mins < POST_HOUR * 60 + POST_WINDOW_MIN):
            continue
        key = f"{ctag}|{local.date().isoformat()}"
        if key not in fired:
            out.append((ctag, conf, key))
    return out


def run_due(bot, db, save_db, now_utc=None, tz_fn=None, background=True):
    from .logging_config import _get_timezone

    now_utc = now_utc or datetime.now(timezone.utc)
    due = due_clans(db, now_utc, tz_fn or _get_timezone)
    if not due:
        return 0
    fired = db.setdefault(FIRED, {})
    cutoff = date.fromordinal(now_utc.date().toordinal() - 60).isoformat()
    for k in [k for k in fired if k.split("|")[-1] < cutoff]:
        fired.pop(k, None)
    for _t, _c, key in due:
        fired[key] = True
    save_db(db)

    def _work():
        for ctag, conf, _key in due:
            lang = conf.get("language") or "uk"
            try:
                bot.send_message(int(conf["main_chat_id"]), text(lang), parse_mode="HTML",
                                 reply_markup=keyboard(lang), disable_web_page_preview=True)
                logger.info("channel_promo: клан %s", ctag)
            except Exception as e:  # noqa: BLE001
                logger.warning("channel_promo: клан %s: %s", ctag, e)

    if background:
        threading.Thread(target=_work, name="channel_promo", daemon=True).start()
    else:
        _work()
    return len(due)
