"""
Тестові команди нових тижневих повідомлень (07.10.2026) — лише власник бота, лише приват, і надсилають
ЛИШЕ йому самому: гравцям нічого не йде.

    /test_week [#ТЕГ] [en]            — «📬 Тиждень гравця» (понеділок)
    /test_plan [#ТЕГ] [bottom] [en]   — «🎯 План на війну» (середа); bottom — як для нижньої десятки

Без тегу — перший свій прив'язаний акаунт. Картинка, текст і кнопки — ті самі, що піде гравцю, включно з «🔕» (вона справжня: вимикає звіти тобі самому,
повернути — «🔔» або перемикачем у профілі).
"""
import re
import threading

from .logging_config import module_logger

logger = module_logger(__name__)

USAGE = ("Тест нових тижневих повідомлень (приходить лише тобі):\n"
         "/test_week [#ТЕГ] [en] — «📬 Тиждень гравця» (понеділок)\n"
         "/test_plan [#ТЕГ] [bottom] [en] — «🎯 План на війну» (середа); bottom — як для нижньої десятки")


def parse(text):
    """(тег або None, en, bottom) з тексту команди."""
    words = str(text or "").split()[1:]
    tag = None
    for w in words:
        m = re.fullmatch(r"#?([0289PYLQGRJCUV]{3,12})", w.strip().upper())
        if m and w.lower() not in ("en", "bottom"):
            tag = m.group(1)
    low = [w.lower() for w in words]
    return tag, "en" in low, "bottom" in low


def _sprite_img():
    import io

    from PIL import Image

    from . import weekly_digest as wd

    png, index = wd._sprite()
    if not png:
        return None, None
    return Image.open(io.BytesIO(png)).convert("RGBA"), index


def _bottom_place(db, tag):
    """(місце, всього) за тим самим рейтингом, що й «нижня десятка», або None."""
    from .week_card import rating_rows

    p = (db.get("players") or {}).get(tag) or {}
    ctag = str(p.get("clan_tag") or "").lstrip("#").upper()
    if not ctag:
        return None
    rows, _ = rating_rows(ctag)
    for i, r in enumerate(rows or [], 1):
        if str(r.get("tag") or "").lstrip("#").upper() == tag:
            return i, len(rows)
    return None


def run(bot, db, chat_id, kind, text):
    """kind: week | plan. Виконується окремим потоком — малювання й запити до гри."""
    from . import weekly_digest as wd

    tag, en, bottom = parse(text)
    lang = "en" if en else "uk"
    if not tag:
        acc = wd.linked_accounts(db, chat_id)
        if not acc:
            bot.send_message(chat_id, "Немає прив'язаного акаунта — вкажи тег.\n\n" + USAGE)
            return
        tag = acc[0][0]
    if tag not in (db.get("players") or {}):
        bot.send_message(chat_id, f"#{tag} немає серед гравців кланів бота.")
        return
    sprite, index = _sprite_img()
    try:
        if kind == "week":
            from . import week_card as wc
            from .archive_store import player_history_for
            from .clan_api import player_battlelog_request

            data = wc.collect(db, tag, player_history_for, player_battlelog_request, lang)
            if not data:
                bot.send_message(chat_id, f"#{tag}: менше 6 днів знімків профілю — тижня ще немає.")
                return
            png = wc.render(data, lang, sprite, index)
            from .handlers_commands import _bot_username

            bot.send_photo(chat_id, png, caption=wc.caption(data, lang, status=True), parse_mode="HTML",
                           reply_markup=wc.keyboard(data, lang, off_button=True, bot_username=_bot_username()))
        else:
            from . import war_plan as wp
            from .clan_api import player_api_request
            from .handlers_commands import _bot_username

            place = _bottom_place(db, tag) if bottom else None
            data = wp.collect(db, tag, player_api_request, lang, bottom=place)
            if data:
                data["off_button"] = True        # «🔕» справжня — вимикає власникові його звіти (є «🔔»)
            if not data:
                bot.send_message(chat_id, f"#{tag}: немає профілю з картками або мети — плану не скласти.")
                return
            if bottom and not place:
                bot.send_message(chat_id, f"#{tag} немає в рейтингу клану за 5 тижнів — показую звичайний план.")
            png = wp.render(data, lang, sprite, index)
            from .telegraph import page_url

            bot.send_photo(chat_id, png, caption=wp.caption(data, lang, status=True), parse_mode="HTML",
                           reply_markup=wp.keyboard(data, lang, _bot_username(), lambda k: page_url(db, k)))
            # Слідом — як налаштувати нагадування КВ під себе (так піде й гравцю в середу).
            note, kb = wp.reminders_note(lang)
            bot.send_message(chat_id, note, parse_mode="HTML", reply_markup=kb)
    except Exception as e:  # noqa: BLE001 — власнику краще побачити помилку, ніж тишу
        logger.warning("report_test %s %s: %s", kind, tag, e, exc_info=True)
        bot.send_message(chat_id, f"Тест не вдався: {e}")


def handle(bot, db, message, kind):
    threading.Thread(target=run, args=(bot, db, message.chat.id, kind, message.text),
                     name="report_test", daemon=True).start()
