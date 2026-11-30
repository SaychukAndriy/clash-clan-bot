"""
💤 Сплячі клани (24.11.2026, власник: «якщо місяць бота не використовують — щоб він сам…»; обрано варіант 1 —
пауза з попередженням).

Активність клану — найсвіжіше з: команда в чаті клану (`last_cmd_ts`), повідомлення людини в будь-якому чаті
клану (`last_msg_ts` — живий чат означає, що й автоперевірки бота там читають), «✋ Ми тут», підключення.
Лише команд мало: спільна приймальня (PROSTIR | UA) живе без команд.

- 30 днів тиші → попередження лідеру клану в приват і в чат соруків (або основний): «бот зупиниться через 7 днів»
  з кнопкою «✋ Ми тут».
- Ще 7 днів без жодної активності → пауза (`clan_pause`, by=0, auto=True): бот лишається в чатах, але не
  синхронізує склад і не постить. Власнику — «💤 клан на паузі».
- Будь-яка команда, повідомлення людини в чаті клану чи «✋» знімають АВТОпаузу самі. Паузу власника — ні.
- Видаляти клан бот не стане ніколи: у Панелі власника авто-пауза довше 60 днів підсвічена — рішення за власником.

Старт: історії повідомлень до цієї функції немає, тож перший відлік — не раніше ніж за GRACE_DAYS після запуску
(`SINCE` у базі): живі чати встигнуть себе показати.
"""
import time

from .logging_config import module_logger

logger = module_logger(__name__)

INACTIVE_DAYS = 30
WARN_DAYS = 7
DELETE_HINT_DAYS = 60
GRACE_DAYS = 3
SINCE = "clan_sleep_since"
CB_ALIVE = "slp_ok:"
MSG_TOUCH_SEC = 600        # повідомлення в чаті оновлюють мітку не частіше (лише пам'ять)


def activity_ts(db, conf):
    since = int(db.get(SINCE) or 0)
    floor = since - (INACTIVE_DAYS - GRACE_DAYS) * 86400 if since else 0
    return max(int(conf.get("last_cmd_ts") or 0), int(conf.get("last_msg_ts") or 0),
               int(conf.get("sleep_ack_ts") or 0), int(conf.get("connected_ts") or 0), floor)


def is_auto_paused(conf):
    p = (conf or {}).get("paused") or {}
    return bool(p.get("auto"))


def touch(conf, now=None):
    """Людина написала в чаті клану. True — якщо це зняло авто-паузу чи попередження (тоді варто зберегти)."""
    now = int(now or time.time())
    if now - int(conf.get("last_msg_ts") or 0) >= MSG_TOUCH_SEC:
        conf["last_msg_ts"] = now
    return wake(conf)


def wake(conf):
    """Зняти попередження й АВТОпаузу (паузу власника не чіпаємо). True — якщо щось змінилось."""
    changed = bool(conf.pop("sleep_warn_ts", None))
    if is_auto_paused(conf):
        conf.pop("paused", None)
        changed = True
        logger.info("clan_sleep: %s прокинувся — авто-паузу знято", conf.get("tag") or conf.get("name"))
    return changed


def plan(db, now=None):
    """[(тег, дія)] — «warn» або «pause» для кланів, яким час."""
    now = int(now or time.time())
    out = []
    for tag, conf in (db.get("clans") or {}).items():
        if not conf or conf.get("paused"):
            continue
        idle = now - activity_ts(db, conf)
        warned = int(conf.get("sleep_warn_ts") or 0)
        if warned:
            if now - warned >= WARN_DAYS * 86400 and activity_ts(db, conf) <= warned:
                out.append((tag, "pause"))
        elif idle >= INACTIVE_DAYS * 86400:
            out.append((tag, "warn"))
    return out


def _staff_chat(conf):
    log, main = conf.get("log_chat_id"), conf.get("main_chat_id")
    return log if log and str(log) != str(main) else main


def _warn_text(conf, days, lang):
    from html import escape

    name = escape(conf.get("name") or "")
    if lang == "en":
        return (f"💤 <b>{name}</b>: the bot has seen no activity for {days} days — no commands, no messages in the "
                f"clan chats.\n\nIn {WARN_DAYS} days it will pause here to save resources: no roster sync, no "
                "posts or reminders. Nothing is deleted, and any command brings it back.\n\n"
                "Still using the bot? Tap “✋ We're here”.")
    return (f"💤 <b>{name}</b>: бот не бачить активності вже {days} днів — ні команд, ні повідомлень у чатах "
            f"клану.\n\nЧерез {WARN_DAYS} днів він стане тут на паузу, щоб не витрачати ресурси: без синхронізації "
            "складу, постів і нагадувань. Нічого не видаляється, а будь-яка команда все поверне.\n\n"
            "Користуєтесь ботом? Тисніть «✋ Ми тут».")


def _kb(tag, lang):
    from telebot import types

    return types.InlineKeyboardMarkup().add(types.InlineKeyboardButton(
        "✋ We're here" if lang == "en" else "✋ Ми тут", callback_data=f"{CB_ALIVE}{tag}"))


def run(bot, db, save_db, owner_id, now=None):
    """Для планувальника (раз на кілька годин). Повертає кількість дій."""
    from . import clan_pause

    now = int(now or time.time())
    if not db.get(SINCE):
        db[SINCE] = now
        save_db(db)
        return 0
    todo = plan(db, now)
    if not todo:
        return 0
    paused_names = []
    for tag, action in todo:
        conf = db["clans"][tag]
        lang = conf.get("language") or "uk"
        if action == "warn":
            conf["sleep_warn_ts"] = now
            days = (now - activity_ts(db, conf)) // 86400
            text, kb = _warn_text(conf, days, lang), _kb(tag, lang)
            targets = [c for c in (_staff_chat(conf), conf.get("connected_by")) if c]
            for chat in dict.fromkeys(str(c) for c in targets):
                try:
                    bot.send_message(int(chat), text, parse_mode="HTML", reply_markup=kb)
                except Exception as e:  # noqa: BLE001 — мертвий чат саме тут і очікуваний
                    logger.info("clan_sleep: попередження %s → %s: %s", tag, chat, e)
            logger.info("clan_sleep: %s — попереджено (%s дн. тиші)", tag, days)
        else:
            clan_pause.pause(tag, 0, "inactive", now)
            conf["paused"]["auto"] = True
            conf.pop("sleep_warn_ts", None)
            paused_names.append(f"{conf.get('name') or tag} #{tag}")
            logger.info("clan_sleep: %s — на паузі", tag)
    save_db(db)
    if paused_names:
        try:
            bot.send_message(int(owner_id), "💤 <b>Авто-пауза</b> (37+ днів без активності):\n"
                             + "\n".join("• " + x for x in paused_names)
                             + "\n\nБудь-яка команда чи повідомлення в чаті клану знімуть її самі. Видалити — "
                               "/owner_clans.", parse_mode="HTML")
        except Exception as e:  # noqa: BLE001
            logger.info("clan_sleep: власнику: %s", e)
    return len(todo)


def on_alive(bot, db, save_db, call):
    """«✋ Ми тут» — будь-хто з чату клану або лідер у приваті."""
    tag = str(call.data[len(CB_ALIVE):]).lstrip("#").upper()
    conf = (db.get("clans") or {}).get(tag)
    lang = (conf or {}).get("language") or "uk"
    if not conf:
        return bot.answer_callback_query(call.id, "—")
    conf["sleep_ack_ts"] = int(time.time())
    wake(conf)
    save_db(db)
    bot.answer_callback_query(call.id, "👍 Thanks, the bot keeps working." if lang == "en" else
                              "👍 Дякуємо, бот працює далі.")
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    logger.info("clan_sleep: %s — «✋ Ми тут» від %s", tag, call.from_user.id)
