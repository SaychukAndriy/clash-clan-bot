"""
Кнопки під «📬 Тижнем гравця» (24.11.2026, власник): «📤 Поділитися» і «🖼 Картинкою» / «📋 Таблицею».

Поділитися — бот надсилає картку тижня окремим фото без кнопок: його легко переслати в чат клану.
Формат — той самий підсумок перемальовується в іншому вигляді (старе повідомлення прибираємо: rich-повідомлення
не можна відредагувати у фото й навпаки), а вибір бот пам'ятає на наступні тижні.

Дані беремо з картки, збереженої при надсиланні (`weekly_digest.save_card`), — щоб через кілька днів показати
ТОЙ САМИЙ тиждень. Немає (старіша за 2 тижні) — рахуємо заново.
"""
import io

from . import weekly_digest as wd
from .config_runtime import bot
from .i18n import tr
from .logging_config import module_logger
from .templates_db import db, save_db

logger = module_logger(__name__)


def _lang(user):
    from .clan_api import get_private_chat_ui_lang

    return get_private_chat_ui_lang(user.id, getattr(user, "language_code", None))


def _answer(call, text, alert=False):
    try:
        bot.answer_callback_query(call.id, text, show_alert=alert)
    except Exception as e:  # noqa: BLE001
        logger.debug("weekly_digest_bot: відповідь на кнопку: %s", e)


def _data(uid, tag, lang):
    """Дані підсумку цього акаунта — лише свого: чужий тег у кнопці нічого не дасть."""
    if tag not in {t for t, _p in wd.linked_accounts(db, uid)} and not any(
            str(p.get("telegram_user_id")) == str(uid) for t, p in (db.get("players") or {}).items()
            if str(t).lstrip("#").upper() == tag):
        return None
    data = wd.load_card(uid, tag)
    if data:
        return data
    from . import archive_store
    from . import week_card as wc
    from .clan_api import player_battlelog_request

    return wc.collect(db, tag, archive_store.player_history_for, player_battlelog_request, lang,
                      rating_fn=wc.rating_rows)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith((wd.CB_FMT, wd.CB_SHARE)))
def callback_digest_buttons(call):
    uid = call.from_user.id
    lang = _lang(call.from_user)
    share = call.data.startswith(wd.CB_SHARE)
    tag = call.data.split(":", 1)[1].lstrip("#").upper()
    data = _data(uid, tag, lang)
    if not data:
        return _answer(call, tr(lang, "Цей підсумок уже недоступний — новий прийде в понеділок.",
                                "This summary is no longer available — a new one comes on Monday."), True)
    sprite = wd._sprite()
    if share:
        _answer(call, tr(lang, "📤 Надсилаю картинку…", "📤 Sending the picture…"))
        from . import week_card as wc
        from PIL import Image

        img = Image.open(io.BytesIO(sprite[0])).convert("RGBA") if sprite and sprite[0] else None
        png = wc.render(data, lang, img, sprite[1] if img is not None else None)
        bot.send_photo(uid, io.BytesIO(png), caption=tr(
            lang, "📤 Перешли цю картинку в чат клану чи другу: затисни її → «Переслати».",
            "📤 Forward this picture to your clan chat or a friend: long-press it → “Forward”."))
        return
    new = "img" if wd.get_fmt(db, uid) == "rich" else "rich"
    if wd.set_fmt(db, uid, new):
        save_db(db)
    _answer(call, tr(lang, "🖼 Тепер картинкою — і наступні тижні теж." if new == "img" else
                     "📋 Тепер таблицею — і наступні тижні теж.",
                     "🖼 Now as a picture — and in the coming weeks too." if new == "img" else
                     "📋 Now as a table — and in the coming weeks too."))
    from .handlers_commands import _bot_username

    try:
        wd.send_card(bot, db, uid, data, lang, new, sprite, _bot_username())
    except Exception as e:  # noqa: BLE001 — старе повідомлення лишаємо, якщо нове не пішло
        logger.warning("weekly_digest_bot: перемалювати %s/%s: %s", uid, tag, e)
        return
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception as e:  # noqa: BLE001 — старше 48 год Telegram видаляти не дає; хай лишається
        logger.debug("weekly_digest_bot: старе повідомлення: %s", e)
