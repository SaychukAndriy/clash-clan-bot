"""
🎁 Халява — розмова в Telegram (правила й джерела — `freebies.py`, 07.10.2026).

Режим за замовчуванням — ПІДТВЕРДЖЕННЯ (погоджено «варіант 2, потім 1»): бот знайшов роздачу → картка
власнику з «✅ Розіслати всім / ✖️ Пропустити». Повний автомат (одразу в чати) вмикає власник у `/freebies`.

Куди: основні чати всіх кланів, де увімкнено модуль «🎁 Безкоштовні нагороди» (`freebies`, з 07.10.2026) і
його перемикач у «Налаштуваннях» (`freebies_post`, типово ON), і клан не
на паузі; у приват — лише тим, хто САМ підписався кнопкою «🔔 Отримувати в приват» під постом
(`start=fbon`); відписка — «🔕» під будь-якою карткою в приваті. Хто заблокував бота — пропускаємо.
Розсилка окремим потоком з паузами; статус картки «sending» ставиться ДО розсилки — подвійне натискання
не розішле двічі.

«📋 Що є на сайтах» (07.10.2026): засів лише запам'ятовує старе, тож роздачу, що вже висіла (50 000 золота),
власник вибирає вручну зі свіжого списку джерел → та сама картка на підтвердження. Список — у `offer`.

Своє фото (07.10.2026): власник відповідає на картку підтвердження фотографією → вона стає картинкою цієї
нагороди (`photo_id`) і в розсилці замість картинки з сайту.
"""
import threading
import time

from telebot import types

from . import freebies as fb
from .config_runtime import OWNER_ID, bot
from .config_runtime import is_bot_owner  # noqa: E402 — власник або співвласник бота (20.11.2026)
from .i18n import tr
from .logging_config import module_logger
from .templates_db import db, save_db

logger = module_logger(__name__)

CB = "fb_"
START_ON = "fbon"
PAUSE_SEC = 0.05
_scan_lock = threading.Lock()


def _bot_username():
    from .handlers_commands import _bot_username as f

    return f()


def claim_button(it, lang):
    return types.InlineKeyboardButton(tr(lang, "🎁 Забрати", "🎁 Claim"), url=it["url"])


def chat_keyboard(it, lang, mention=True):
    kb = types.InlineKeyboardMarkup()
    kb.add(claim_button(it, lang))
    u = _bot_username()
    if u:
        kb.add(types.InlineKeyboardButton(tr(lang, "🔔 Отримувати халяву в приват", "🔔 Get freebies in DM"),
                                          url=f"https://t.me/{u}?start={START_ON}"))
    # 📢 Канал новин — кнопкою під карткою (clan_bot/news_channel.py, варіант 2 власника 12.10.2026).
    try:
        from . import news_channel

        if mention:
            _line, kb = news_channel.mention(db, lang, kb)
    except Exception as e:  # noqa: BLE001
        logger.info("freebies: згадка каналу: %s", e)
    return kb


def dm_keyboard(it, lang):
    kb = types.InlineKeyboardMarkup()
    kb.add(claim_button(it, lang))
    kb.add(types.InlineKeyboardButton(tr(lang, "🔕 Не надсилати халяву", "🔕 Stop freebies"),
                                      callback_data=f"{CB}dm_off"))
    return kb


def chat_targets(dbx):
    """[(chat_id, мова)] — основні чати кланів з увімкненим перемикачем; один чат — один раз."""
    from .clan_api import is_module_enabled, setting_enabled

    out, seen = [], set()
    for conf in (dbx.get("clans") or {}).values():
        chat = (conf or {}).get("main_chat_id")
        if (not chat or conf.get("paused") or not is_module_enabled(conf, "freebies")
                or not setting_enabled(conf, "freebies_post") or str(chat) in seen):
            continue
        seen.add(str(chat))
        out.append((int(chat), conf.get("language") or "uk"))
    return out


def dm_targets(dbx):
    blocked = {k for k, v in (dbx.get("dm_unreachable") or {}).items() if (v or {}).get("reason") == "blocked"}
    return [int(u) for u, on in fb.state(dbx)["dm"].items() if on and str(u) not in blocked]


CAPTION_MAX = 1024


def send_card(chat, text, kb, it, photo=None):
    """
    Картка з картинкою нагороди (є в tryazgaming), інакше текстом. `photo` — {"id": file_id} спільний на
    розсилку: файл вантажимо в Telegram один раз, далі шлемо його id. Повертає надіслане повідомлення.
    """
    photo = photo if photo is not None else {}
    if len(text) <= CAPTION_MAX:
        src = photo.get("id") or fb.image_bytes(it)
        if src:
            try:
                msg = bot.send_photo(chat, src, caption=text, parse_mode="HTML", reply_markup=kb)
                if not photo.get("id") and getattr(msg, "photo", None):
                    photo["id"] = msg.photo[-1].file_id
                return msg
            except Exception as e:  # noqa: BLE001 — картинка не пройшла: шлемо текстом
                if getattr(e, "error_code", None) == 403:
                    raise
                logger.info("freebies: фото в %s не пройшло: %s", chat, e)
    return bot.send_message(chat, text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)


def broadcast(it):
    """Розіслати картку всім. Повертає (чатів, у приват, помилок)."""
    from .clan_api import get_private_chat_ui_lang

    chats = dms = errors = 0
    photo = {"id": it.get("photo_id")} if it.get("photo_id") else {}
    for chat, lang in chat_targets(db):
        try:
            send_card(chat, fb.message(it, lang), chat_keyboard(it, lang), it, photo)
            chats += 1
        except Exception as e:  # noqa: BLE001 — один чат не зупиняє решту
            errors += 1
            logger.info("freebies: чат %s: %s", chat, e)
        time.sleep(PAUSE_SEC)
    # 📢 Канал новин (clan_bot/news_channel.py) — та сама картка, українською.
    try:
        from . import news_channel

        send_card(news_channel.channel(db), news_channel.with_tags(fb.message(it, "uk"), news_channel.TAG_FREEBIE),
                  chat_keyboard(it, "uk", mention=False), it, photo)
        chats += 1
    except Exception as e:  # noqa: BLE001
        errors += 1
        logger.info("freebies: канал: %s", e)
    for uid in dm_targets(db):
        lang = get_private_chat_ui_lang(uid)
        try:
            send_card(uid, fb.message(it, lang), dm_keyboard(it, lang), it, photo)
            dms += 1
        except Exception as e:  # noqa: BLE001
            errors += 1
            if getattr(e, "error_code", None) in (400, 403):
                from .dm_reminders import _classify_send_error, mark_dm_unreachable

                mark_dm_unreachable(uid, _classify_send_error(e))
        time.sleep(PAUSE_SEC)
    return chats, dms, errors


def _review_keyboard(it):
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("✅ Розіслати всім", callback_data=f"{CB}ok_{it['id']}"),
           types.InlineKeyboardButton("✖️ Пропустити", callback_data=f"{CB}no_{it['id']}"))
    kb.add(claim_button(it, "uk"))
    return kb


def ask_owner(it):
    """Картка на підтвердження: рядок для власника + пост, як його побачать чати. Її id — для свого фото."""
    head = (f"🆕 <i>{it.get('source')} → {len(chat_targets(db))} чатів, {len(dm_targets(db))} у приват. "
            "Своє фото — відповідай на цю картку фотографією.</i>\n\n")
    photo = {"id": it.get("photo_id")} if it.get("photo_id") else None
    msg = send_card(int(OWNER_ID), head + fb.message(it, "uk"), _review_keyboard(it), it, photo)
    if getattr(msg, "message_id", None):
        it["card_msg"] = int(msg.message_id)
        save_db(db)


def _owner_photo_reply(message):
    r = getattr(message, "reply_to_message", None)
    return (bool(r) and getattr(message.chat, "type", "") == "private"
            and message.from_user and is_bot_owner(message.from_user.id))


@bot.message_handler(func=_owner_photo_reply, content_types=["photo"])
def on_owner_photo(message):
    """Фото у відповідь на картку підтвердження → картинка цієї нагороди; картка приходить наново з нею."""
    rid = int(message.reply_to_message.message_id)
    it = next((x for x in fb.state(db)["items"].values() if x.get("card_msg") == rid), None)
    if not it:
        bot.reply_to(message, "Це фото не до картки халяви — відповідай фотографією саме на картку з «✅ Розіслати».")
        return
    if it.get("status") != "pending":
        bot.reply_to(message, f"Ця халява вже оброблена ({it.get('status')}) — фото не змінить розіслане.")
        return
    it["photo_id"] = message.photo[-1].file_id
    save_db(db)
    ask_owner(it)


def _send_and_report(it, to_owner=True):
    chats, dms, errors = broadcast(it)
    it["status"], it["sent_ts"] = "sent", int(time.time())
    it["reach"] = {"chats": chats, "dms": dms, "errors": errors}
    save_db(db)
    logger.info("freebies: %s розіслано — чатів %s, у приват %s, помилок %s", it["key"], chats, dms, errors)
    if to_owner:
        try:
            bot.send_message(int(OWNER_ID), f"🎁 «{it.get('title')}» розіслано: {chats} чатів, {dms} у приват"
                             + (f", не дійшло {errors}" if errors else "") + ".")
        except Exception as e:  # noqa: BLE001
            logger.debug("freebies: звіт власнику: %s", e)


def run_cycle():
    """Один прохід джерел (планувальник, раз на 10 хв). Знайдене — власнику на підтвердження або одразу всім."""
    if not _scan_lock.acquire(blocking=False):
        return 0
    try:
        new, seeding = fb.scan(db, log=lambda m: logger.warning("freebies: %s", m))
        save_db(db)
        if seeding:
            n = len(fb.state(db)["seen"])
            logger.info("freebies: засів — запам'ятав %s наявних записів", n)
            try:
                bot.send_message(int(OWNER_ID), f"🎁 Халява: почав стежити (tryazgaming, SportsDunia, GamesRadar). Те, що вже "
                                 f"висить на сайтах ({n}), запам'ятав і не розсилаю. Нове прийде сюди на "
                                 "підтвердження. Керування — /freebies.")
            except Exception as e:  # noqa: BLE001
                logger.debug("freebies: засів власнику: %s", e)
            return 0
        auto = fb.state(db).get("auto")
        for it in new:
            try:
                if auto:
                    it["status"] = "sending"
                    _send_and_report(it)
                else:
                    ask_owner(it)
            except Exception as e:  # noqa: BLE001
                logger.warning("freebies: %s: %s", it.get("key"), e)
        return len(new)
    finally:
        _scan_lock.release()


def run_cycle_async():
    threading.Thread(target=run_cycle, name="freebies", daemon=True).start()


# --- кнопки -------------------------------------------------------------------------------------------------

@bot.callback_query_handler(func=lambda c: (c.data or "").startswith(CB))
def on_callback(call):
    data = call.data[len(CB):]
    uid = call.from_user.id
    if data == "dm_off":
        fb.state(db)["dm"].pop(str(uid), None)
        save_db(db)
        bot.answer_callback_query(call.id, "🔕 Більше не надсилатиму халяву в приват.")
        return
    if not is_bot_owner(uid):
        bot.answer_callback_query(call.id, "⛔️ Лише власник бота.", show_alert=True)
        return
    st = fb.state(db)
    if data in ("auto_on", "auto_off"):
        st["auto"] = data == "auto_on"
        save_db(db)
        bot.answer_callback_query(call.id, "Готово")
        _owner_status(call.message.chat.id, edit=call.message.message_id)
        return
    if data == "scan":
        bot.answer_callback_query(call.id, "Перевіряю джерела…")
        threading.Thread(target=scan_now, args=(call.message.chat.id, call.message.message_id),
                         name="freebies_scan_now", daemon=True).start()
        return
    if data == "list":
        bot.answer_callback_query(call.id, "Збираю, що зараз є на сайтах…")
        threading.Thread(target=send_offer, args=(call.message.chat.id,), name="freebies_list", daemon=True).start()
        return
    if data.startswith("pick_"):
        pick(call, data[len("pick_"):])
        return
    action, _, iid = data.partition("_")
    it = st["items"].get(iid)
    if not it:
        bot.answer_callback_query(call.id, "Цієї знахідки вже немає в пам'яті.", show_alert=True)
        return
    if it.get("status") != "pending":
        bot.answer_callback_query(call.id, f"Уже оброблено: {it.get('status')}.")
        return
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception as e:  # noqa: BLE001
        logger.debug("freebies: прибрати кнопки: %s", e)
    if action == "no":
        it["status"] = "skipped"
        save_db(db)
        bot.answer_callback_query(call.id, "Пропущено")
        return
    it["status"] = "sending"
    save_db(db)
    bot.answer_callback_query(call.id, "Розсилаю…")
    threading.Thread(target=_send_and_report, args=(it,), name="freebies_send", daemon=True).start()


OFFER_MAX = 30


def send_offer(chat_id, fetch=None):
    """Список усього, що зараз висить на сайтах (і вже бачене), з кнопками-номерами."""
    st = fb.state(db)
    try:
        found, _ = fb.collect(fetch or fb.http_get, {}, log=lambda m: logger.warning("freebies: %s", m))
    except Exception as e:  # noqa: BLE001
        bot.send_message(chat_id, f"Не вдалося зібрати список: {e}")
        return
    uniq, keys = [], set()
    for it in found:
        if it["key"] not in keys:
            keys.add(it["key"])
            uniq.append(it)
    uniq = uniq[:OFFER_MAX]
    st["offer"] = {it["id"]: it for it in uniq}
    save_db(db)
    if not uniq:
        bot.send_message(chat_id, "На сайтах зараз нічого не знайшов.")
        return
    import html as _h

    done = {x["key"]: x.get("status") for x in st["items"].values()}
    lines = ["📋 <b>Що зараз є на сайтах</b>",
             "Тапни номер — прийде картка: перевір «🎁 Забрати» і тоді «✅ Розіслати всім». "
             "Старі ваучери можуть уже не працювати — гра скаже «закінчився».", ""]
    for n, it in enumerate(uniq, 1):
        mark = " ✅ уже розіслано" if done.get(it["key"]) == "sent" else ""
        ends = fb.until_text(it.get("expires"))
        lines.append(f"{n}. {_h.escape(it['title'])} · {it['source']}" + (f" · до {ends}" if ends else "") + mark)
    kb = types.InlineKeyboardMarkup(row_width=6)
    kb.add(*[types.InlineKeyboardButton(str(n), callback_data=f"{CB}pick_{it['id']}")
             for n, it in enumerate(uniq, 1)])
    bot.send_message(chat_id, "\n".join(lines), parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)


def scan_now(chat_id, status_msg=None, fetch=None):
    """
    «🔁 Перевірити зараз» (07.10.2026, так хоче власник): звичайний прохід (нове — картками, як завжди); нового
    немає — картка з НАЙСВІЖІШОЮ чинною халявою, щоб було що розіслати зараз; потім оновлюємо статус.
    """
    new = run_cycle()
    if not new:
        try:
            found, _ = fb.collect(fetch or fb.http_get, {}, log=lambda m: logger.warning("freebies: %s", m))
        except Exception as e:  # noqa: BLE001
            found = []
            logger.warning("freebies: scan_now: %s", e)
        st = fb.state(db)
        it = found[0] if found else None
        old = st["items"].get(it["id"]) if it else None
        if not it:
            bot.send_message(chat_id, "На сайтах зараз нічого не знайшов.")
        elif old and old.get("status") in ("sent", "sending"):
            bot.send_message(chat_id, f"Нового немає. Найсвіжіше — «{it['title']}» — уже розіслано. "
                                      "Інше — «📋 Що є на сайтах».")
        else:
            _offer_item(it)
    if status_msg:
        try:
            _owner_status(chat_id, edit=status_msg)
        except Exception as e:  # noqa: BLE001 — текст не змінився: Telegram каже «not modified»
            logger.debug("freebies: статус: %s", e)


def _offer_item(it):
    """Знахідку — у «pending» і картку власнику на підтвердження."""
    st = fb.state(db)
    it = dict(it, status="pending", found_ts=int(time.time()))
    st["items"][it["id"]] = it
    st["seen"][it["key"]] = int(time.time())
    save_db(db)
    ask_owner(it)


def pick(call, iid):
    """Вибране зі списку → у знахідки зі статусом «pending» → картка власнику на підтвердження."""
    st = fb.state(db)
    it = (st.get("offer") or {}).get(iid)
    if not it:
        bot.answer_callback_query(call.id, "Список застарів — відкрий «📋 Що є на сайтах» ще раз.", show_alert=True)
        return
    old = st["items"].get(iid)
    if old and old.get("status") in ("sent", "sending"):
        bot.answer_callback_query(call.id, "Це вже розіслано.", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    _offer_item(it)


def start_subscribe(user):
    """`/start fbon` — підписка на халяву в приват."""
    from .clan_api import get_private_chat_ui_lang
    from .dm_reminders import clear_dm_unreachable

    fb.state(db)["dm"][str(user.id)] = True
    save_db(db)
    clear_dm_unreachable(user.id)
    lang = get_private_chat_ui_lang(user.id, getattr(user, "language_code", None))
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(tr(lang, "🔕 Не надсилати халяву", "🔕 Stop freebies"),
                                      callback_data=f"{CB}dm_off"))
    bot.send_message(user.id, tr(lang, "🔔 Готово: щойно з'явиться безкоштовна нагорода в Clash Royale, бот напише "
                                       "сюди з кнопкою «🎁 Забрати».",
                                 "🔔 Done: as soon as a free Clash Royale reward appears, the bot will message you here "
                                 "with a “🎁 Claim” button."), reply_markup=kb)


# --- /freebies (власник, приват) ------------------------------------------------------------------------

def _owner_status(chat_id, edit=None):
    st = fb.state(db)
    auto = st.get("auto")
    marks = {"pending": "⏳", "sent": "✅", "skipped": "✖️", "sending": "📤"}
    recent = sorted(st["items"].values(), key=lambda x: -int(x.get("found_ts") or 0))[:8]
    lines = ["🎁 <b>Безкоштовні нагороди</b>",
             f"Режим: <b>{'автоматично — одразу в чати' if auto else 'спершу мені на підтвердження'}</b>",
             f"Куди: {len(chat_targets(db))} чатів кланів · {len(dm_targets(db))} людей у приват",
             "Джерела: tryazgaming (з картинками й датою кінця), SportsDunia (статті про роздачі), "
             "GamesRadar (ваучери й коди) — раз на 10 хв.", ""]
    import html as _h

    lines += ([f"{marks.get(x.get('status'), '•')} {_h.escape(str(x.get('title')))} · {x.get('source')}" for x in recent]
              or ["Нових знахідок ще не було."])
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("🔁 Перевірити зараз", callback_data=f"{CB}scan"),
           types.InlineKeyboardButton("⏸ Режим підтвердження" if auto else "⚡️ Увімкнути автомат",
                                      callback_data=f"{CB}auto_off" if auto else f"{CB}auto_on"))
    kb.add(types.InlineKeyboardButton("📋 Що є на сайтах (вибрати вручну)", callback_data=f"{CB}list"))
    text = "\n".join(lines)
    if edit:
        bot.edit_message_text(text, chat_id, edit, parse_mode="HTML", reply_markup=kb)
    else:
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def owner_cmd(message):
    if not is_bot_owner(message.from_user.id):
        return
    _owner_status(message.chat.id)
