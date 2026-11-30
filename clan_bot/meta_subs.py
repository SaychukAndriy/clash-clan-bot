"""
🔔 «Сповіщати мене про мету» (власник, 24.11.2026): кнопка під постом мети КВ у каналі → `/start metaon` →
щосереди разом із постом мети бот шле людині в приват ту саму картинку з сетами. З каналу людина приходить у
бота — це головний шлях росту.

- підписка — лише за згодою (тапнула кнопку), відписка — «🔕» під кожним листом;
- одразу після підписки — мета цього тижня, щоб людина побачила, що отримуватиме;
- `db["meta_subs"]` = {uid: ts}; хто заблокував бота (400/403) — виписуємо, щоб не стукати щотижня;
- розсилка — окремим потоком, картинка вантажиться раз, далі file_id.
"""
import io
import threading
import time

from telebot import types

from .config_runtime import bot
from .logging_config import module_logger
from .templates_db import db, save_db

logger = module_logger(__name__)

START_ON = "metaon"
CB = "msub:"
STORE = "meta_subs"
PAUSE_SEC = 0.06


def subs(dbx):
    return dbx.setdefault(STORE, {})


def _kb(sets_kb=None):
    kb = types.InlineKeyboardMarkup()
    for row in (sets_kb.keyboard if sets_kb else [])[:2]:      # «🃏 Сет 1–3» і «🎯 Сет під мої картки»
        kb.row(*row)
    kb.add(types.InlineKeyboardButton("🔕 Не надсилати мету", callback_data=CB + "off"))
    return kb


def _send(uid, png_or_id, text, kb):
    if png_or_id is None:
        return bot.send_message(uid, text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
    photo = io.BytesIO(png_or_id) if isinstance(png_or_id, bytes) else png_or_id
    return bot.send_photo(uid, photo, caption=text, parse_mode="HTML", reply_markup=kb)


def _current():
    from .news_channel import _bot_username, meta_post

    return meta_post(_bot_username())


def start_subscribe(user):
    """`/start metaon` — підписатись і одразу отримати мету цього тижня."""
    from .dm_reminders import clear_dm_unreachable

    subs(db)[str(user.id)] = int(time.time())
    save_db(db)
    clear_dm_unreachable(user.id)
    bot.send_message(user.id, "🔔 Готово: щосереди о 12:00 надсилатиму сюди мету КВ — топ-3 сети, тап по колоді "
                              "копіює її в гру. Ось мета цього тижня 👇")
    try:
        p = _current()
        if p:
            png, text, kb = p
            _send(user.id, png, text, _kb(kb))
    except Exception as e:  # noqa: BLE001
        logger.info("meta_subs: мета для %s не пішла: %s", user.id, e)


def broadcast(png, text, sets_kb, background=True):
    """Усім підписаним — та сама мета, що в каналі. Віддає кількість адресатів."""
    targets = [int(u) for u in subs(db)]
    if not targets:
        return 0

    def _work():
        sent, gone, file_id = 0, [], None
        kb = _kb(sets_kb)
        for uid in targets:
            try:
                m = _send(uid, file_id or png, text, kb)
                if file_id is None and png and getattr(m, "photo", None):
                    file_id = m.photo[-1].file_id
                sent += 1
            except Exception as e:  # noqa: BLE001
                if getattr(e, "error_code", None) in (400, 403):
                    gone.append(uid)
                logger.info("meta_subs: %s: %s", uid, e)
            time.sleep(PAUSE_SEC)
        for uid in gone:
            subs(db).pop(str(uid), None)
        if gone:
            save_db(db)
        logger.info("meta_subs: мета розіслана %s з %s, виписано %s", sent, len(targets), len(gone))

    if background:
        threading.Thread(target=_work, name="meta_subs", daemon=True).start()
    else:
        _work()
    return len(targets)


@bot.callback_query_handler(func=lambda c: (c.data or "").startswith(CB))
def on_callback(call):
    if call.data == CB + "off":
        subs(db).pop(str(call.from_user.id), None)
        save_db(db)
        try:
            bot.answer_callback_query(call.id, "Більше не надсилатиму мету. Повернути — кнопкою під постом у каналі.",
                                      show_alert=True)
            bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
        except Exception as e:  # noqa: BLE001
            logger.debug("meta_subs: %s", e)
