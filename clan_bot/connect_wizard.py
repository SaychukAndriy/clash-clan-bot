"""
Майстер підключення клану в приваті з ботом (варіант В, 15.09.2026).

Шлях людини:
  «🔌 Підключити клан» (меню /start, або кнопка в групі, куди додали бота)
  → 1️⃣ «Обрати чат клану» — кнопка Telegram показує лише групи, де людина адмін,
     і сам додає туди бота адміністратором
  → 2️⃣ тег клану → емблема й назва → «✅ Так, підключити»
  → 3️⃣ (необов'язково) чат соруків тією ж кнопкою
  → підсумок: що зроблено й що далі, кнопки «Застосунок» і «Гайд».

Правила й запис у базу — `connect_clan.py`; тут лише розмова. Кнопки «обрати
чат» (`request_chat`) бувають лише у звичайній клавіатурі під полем вводу, а не
під повідомленням — тому клавіатура щоразу окремо ставиться й прибирається.
"""
import html
import io
import threading
import time

from telebot import types
from .button_style import DANGER, PRIMARY, SUCCESS, styled

from . import connect_clan as cc
from .clan_api import clan_info_request, get_name_from_id, get_private_chat_ui_lang
from .config_runtime import MIN_CLAN_FAME_FOR_STATS, MINIAPP_URL, OWNER_ID, bot
from .config_runtime import is_bot_owner  # noqa: E402 — власник або співвласник бота (20.11.2026)
from .i18n import tr
from .logging_config import module_logger
from .templates_db import db, save_db

logger = module_logger(__name__)

CB = "cc_"


def _lang(user):
    return get_private_chat_ui_lang(user.id, getattr(user, "language_code", None))


def _me_id():
    try:
        return bot.get_me().id
    except Exception:  # noqa: BLE001
        return None


def _rights():
    kw = {k: False for k in ("is_anonymous", "can_manage_chat", "can_delete_messages",
                             "can_manage_video_chats", "can_restrict_members",
                             "can_promote_members", "can_change_info", "can_invite_users")}
    kw.update({r: True for r in cc.BOT_RIGHTS})
    return types.ChatAdministratorRights(**kw)


def _who(user):
    if getattr(user, "username", None):
        return "@" + user.username
    return (getattr(user, "first_name", "") or "") + f" (id {user.id})"


def notify_owner_connected(conf, user, chat_title, added, via):
    """
    Власнику в приват: підключено новий клан. Сам себе власник не сповіщає.

    via: «майстер» або «тег у групі» — щоб було видно, яким шляхом прийшов клан.
    """
    from . import growth

    growth.record("connected", user.id, conf.get("tag"))
    if is_bot_owner(user.id):
        return
    tag = conf.get("tag") or ""
    roster = sum(1 for p in (db.get("players") or {}).values()
                 if p and p.get("in_clan") and str(p.get("clan_tag") or "").lstrip("#").upper() == tag)
    text = (
        "🆕 <b>Підключено новий клан</b>\n\n"
        f"<b>{html.escape(conf.get('name') or tag)}</b> · <code>#{html.escape(tag)}</code>\n"
        f"Чат: {html.escape(chat_title or str(conf.get('main_chat_id')))}\n"
        f"Підключив: {html.escape(_who(user))}\n"
        f"У складі за базою: {roster or 'синхронізується'}\n"
        f"Шлях: {via}"
    )
    try:
        bot.send_message(int(OWNER_ID), text, parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logger.info("connect: сповіщення власнику не пішло: %s", e)


ABANDON_AFTER_SEC = 3600


def report_abandoned(now=None):
    """
    Раз на годину: хто почав підключення й кинув. Власнику одним повідомленням,
    кожну людину — один раз. Стан майстра й так зникає через добу.
    """
    now = now or time.time()
    rows = []
    for uid, rec in list((db.get(cc.FLOW) or {}).items()):
        if rec.get("abandon_notified") or rec.get("step") == "done" or not rec.get("started_ts"):
            continue
        if now - rec["started_ts"] < ABANDON_AFTER_SEC or is_bot_owner(uid):
            continue
        step = {"chat": "не обрав чат", "tag": "не надіслав тег", "confirm": "не підтвердив клан",
                "staff": "клан підключено, не завершив чат соруків"}.get(rec.get("step"), rec.get("step"))
        rows.append(f"• {html.escape(rec.get('who') or uid)} — {step}"
                    + (f" (тег #{html.escape(rec['tag'])})" if rec.get("tag") else ""))
        rec["abandon_notified"] = True
        from . import growth

        growth.record("abandoned", uid, rec.get("tag"), now=now)
    if not rows:
        return 0
    save_db(db)
    try:
        bot.send_message(int(OWNER_ID), "⏸ <b>Почали підключення й зупинились</b>\n\n" + "\n".join(rows),
                         parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logger.info("connect: звіт про незавершені не пішов: %s", e)
    return len(rows)


def chat_keyboard(lang, req_id):
    """Клавіатура з кнопкою Telegram «обрати групу»."""
    label = (tr(lang, "📌 Обрати чат клану", "📌 Pick the clan chat") if req_id == cc.REQ_MAIN
             else tr(lang, "📌 Обрати чат соруків", "📌 Pick the staff chat"))
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    kb.add(types.KeyboardButton(label, request_chat=types.KeyboardButtonRequestChat(
        request_id=req_id, chat_is_channel=False,
        # Права людини мусять бути не меншими, ніж права, які вона дає боту.
        user_administrator_rights=_rights(), bot_administrator_rights=_rights(),
        request_title=True)))
    return kb


def _remove_keyboard(chat_id, text):
    """
    Прибрати клавіатуру «обрати чат»: Telegram робить це лише повідомленням.

    Повідомлення ЛИШАЄТЬСЯ. Доти слали «⌛» і одразу видаляли — і десктопний Telegram
    не встигав застосувати зняття: кнопка «📌 Обрати чат соруків» висіла після
    «Пропустити» (16.09.2026). Тому це короткий, але змістовний рядок.
    """
    try:
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=types.ReplyKeyboardRemove())
    except Exception as e:  # noqa: BLE001
        logger.debug("connect: клавіатура не прибралась: %s", e)


def guide_button(lang, chat_id=None):
    if not MINIAPP_URL:
        return None
    url = f"{MINIAPP_URL}/?tab=guide&sec=connect" + (f"&chat_id={chat_id}" if chat_id else "")
    return types.InlineKeyboardButton(tr(lang, "❓ Як це працює", "❓ How it works"),
                                      web_app=types.WebAppInfo(url))


def _inline(*rows):
    kb = types.InlineKeyboardMarkup()
    for row in rows:
        row = [b for b in row if b]
        if row:
            kb.row(*row)
    return kb


def _cancel_btn(lang):
    return types.InlineKeyboardButton(tr(lang, "✖️ Скасувати", "✖️ Cancel"), callback_data=CB + "cancel")


def _say(uid, text, markup=None):
    return bot.send_message(uid, text, parse_mode="HTML", reply_markup=markup,
                            disable_web_page_preview=True)


# --- крок 0: старт ----------------------------------------------------------------

def start(user, chat_id=None):
    uid, lang = user.id, _lang(user)
    cc.flow_set(db, uid, step="chat", chat=None, tag=None, staff=None, lang=lang,
                started_ts=int(time.time()), who=_who(user), abandon_notified=False)
    save_db(db)
    from . import growth

    growth.record("start", uid)
    if chat_id:
        # Прийшов кнопкою з групи — чат уже відомий, крок 1 перевіряємо одразу.
        return on_chat(user, chat_id, cc.REQ_MAIN)
    _say(uid, tr(
        lang,
        "🔌 <b>Підключення клану</b> — три кроки, близько хвилини:\n\n"
        "1️⃣ Обери чат клану кнопкою внизу. Telegram покаже лише групи, де ти адмін, "
        "і сам додасть мене туди адміністратором.\n"
        "2️⃣ Надішли тег клану з гри.\n"
        "3️⃣ Готово — склад підтягнеться сам. Соруків додаси в застосунку: Налаштування → «👥 Соруки клану».",
        "🔌 <b>Connecting a clan</b> — three steps, about a minute:\n\n"
        "1️⃣ Pick the clan chat with the button below. Telegram shows only groups where you are "
        "an admin and adds me there as an administrator.\n"
        "2️⃣ Send the clan tag from the game.\n"
        "3️⃣ Done — the roster syncs itself and the chat admins get access to the app.",
    ), _inline([guide_button(lang)], [_cancel_btn(lang)]))
    _say(uid, tr(lang, "👇 Обери чат клану", "👇 Pick the clan chat"), chat_keyboard(lang, cc.REQ_MAIN))


# --- крок 1: чат клану -----------------------------------------------------------------

def on_chat(user, chat_id, req_id):
    uid = user.id
    flow = cc.flow_get(db, uid) or cc.flow_set(db, uid, step="chat", lang=_lang(user))
    lang = flow.get("lang") or _lang(user)
    if req_id == cc.REQ_STAFF:
        return on_staff_chat(user, chat_id, flow, lang)

    chk = cc.chat_check(bot, chat_id, uid, _me_id())
    chat_id = chk["chat_id"]
    title = html.escape(chk["title"] or str(chat_id))
    if chk["error"] == "not_group":
        return _say(uid, tr(lang, "Це не група. Обери чат клану.", "That is not a group. Pick the clan chat."),
                    chat_keyboard(lang, cc.REQ_MAIN))
    if chk["error"]:
        return _say(uid, tr(lang, "Не бачу цей чат. Додай мене в групу й обери її ще раз.",
                            "I cannot see that chat. Add me to the group and pick it again."),
                    chat_keyboard(lang, cc.REQ_MAIN))
    if not chk["user_admin"]:
        from .start_menu import share_bot_button

        _say(uid, tr(
            lang,
            f"⛔️ Ти не адміністратор у «{title}». Підключити клан може лише адмін чату.\n\n"
            "Перешли бота лідеру чи адміну свого клану — кнопкою нижче, або обери інший чат.",
            f"⛔️ You are not an admin in “{title}”. Only a chat admin can connect a clan.\n\n"
            "Forward the bot to your clan's leader or chat admin with the button below, or pick another chat.",
        ), _inline([share_bot_button(lang, uid)]))
        return _say(uid, tr(lang, "👇 Або обери інший чат", "👇 Or pick another chat"),
                    chat_keyboard(lang, cc.REQ_MAIN))
    if not chk["bot_admin"]:
        cc.flow_set(db, uid, step="chat", pending=chat_id)
        save_db(db)
        return _say(uid, tr(
            lang,
            f"Я в «{title}», але не адміністратор. Без цього я не бачу повідомлень і не можу нікого тегати.\n\n"
            "Відкрий чат → учасники → я → «Призначити адміністратором», потім натисни кнопку.",
            f"I am in “{title}” but not an administrator. Without it I cannot see messages or tag anyone.\n\n"
            "Open the chat → members → me → “Promote to admin”, then press the button.",
        ), _inline([types.InlineKeyboardButton(tr(lang, "🔁 Перевірити ще раз", "🔁 Check again"),
                                               callback_data=CB + "recheck")], [_cancel_btn(lang)]))

    warn = ""
    if chk["bot_missing"]:
        warn = tr(lang, "\n\n⚠️ Мені бракує прав видаляти й закріплювати повідомлення — службові "
                        "повідомлення лишатимуться в чаті. Можна дати пізніше.",
                  "\n\n⚠️ I lack the rights to delete and pin messages — service messages will stay "
                  "in the chat. You can grant them later.")

    already = cc.clan_of_chat(db, chat_id)
    if already:
        conf = (db.get("clans") or {}).get(already) or {}
        cc.grant(db, chat_id, uid, "owner")
        cc.flow_set(db, uid, step="done", chat=chat_id, title=chk["title"], tag=already)
        save_db(db)
        _remove_keyboard(uid, tr(lang, f"✅ «{title}» уже підключений до клану <b>{html.escape(conf.get('name') or already)}</b>. "
                                       "Доступ до застосунку в тебе є." + warn,
                                 f"✅ “{title}” is already connected to <b>{html.escape(conf.get('name') or already)}</b>. "
                                 "You have access to the app." + warn))
        return finish(user)

    cc.flow_set(db, uid, step="tag", chat=chat_id, title=chk["title"], pending=None)
    save_db(db)
    _remove_keyboard(uid, tr(lang, f"📌 Чат клану: <b>{title}</b>", f"📌 Clan chat: <b>{title}</b>"))
    _say(uid, tr(
        lang,
        f"✅ Чат «{title}» — є.{warn}\n\n2️⃣ Тепер надішли <b>тег клану</b> з гри: відкрий клан — "
        "тег під назвою, починається з #. Можна переслати й посилання-запрошення.",
        f"✅ Chat “{title}” — done.{warn}\n\n2️⃣ Now send the <b>clan tag</b> from the game: open the clan — "
        "the tag is under the name and starts with #. An invite link works too.",
    ), _inline([_cancel_btn(lang)]))


# --- крок 2: тег ---------------------------------------------------------------------------

def awaiting_tag(message):
    if message.chat.type != "private" or (message.text or "").startswith("/"):
        return False
    flow = cc.flow_get(db, message.from_user.id)
    return bool(flow and flow.get("step") == "tag")


def on_tag(message):
    uid = message.from_user.id
    flow = cc.flow_get(db, uid) or {}
    lang = flow.get("lang") or _lang(message.from_user)
    tag = cc.parse_tag(message.text)
    if not tag:
        return _say(uid, tr(lang, "Це не схоже на тег клану. Приклад: <code>#QU9UCU28</code>",
                            "That does not look like a clan tag. Example: <code>#QU9UCU28</code>"))
    info = clan_info_request(tag)
    if not info:
        return _say(uid, tr(lang, f"❌ Клан <code>#{tag}</code> у грі не знайдено. Перевір тег — там легко сплутати 0 і O.",
                            f"❌ No clan <code>#{tag}</code> in the game. Check the tag — 0 and O are easy to mix up."))
    if cc.bound_elsewhere(db, tag, flow.get("chat")):
        return _say(uid, tr(
            lang,
            f"⚠️ Клан <b>{html.escape(info.get('name') or tag)}</b> уже підключений до іншого чату. "
            f"Якщо це твій клан — напиши {get_name_from_id(OWNER_ID)}, розберемось.",
            f"⚠️ Clan <b>{html.escape(info.get('name') or tag)}</b> is already connected to another chat. "
            f"If it is yours, message {get_name_from_id(OWNER_ID)} and we will sort it out.",
        ))
    chat_lang = flow.get("chat_lang") or lang
    cc.flow_set(db, uid, step="confirm", tag=tag, chat_lang=chat_lang)
    save_db(db)
    caption, kb = clan_card(info, tag, lang, chat_lang, CB)
    png = None
    try:
        from .clan_badge import badge_png, tier_for

        png = badge_png(info.get("badgeId"), tier_for(info))
    except Exception as e:  # noqa: BLE001 — без емблеми підтвердження однаково має сенс
        logger.debug("connect: емблема %s: %s", tag, e)
    if png:
        try:
            return bot.send_photo(uid, io.BytesIO(png), caption=caption, parse_mode="HTML", reply_markup=kb)
        except Exception as e:  # noqa: BLE001
            logger.debug("connect: фото емблеми не пішло: %s", e)
    return _say(uid, caption, kb)


LANG_NAMES = {"uk": ("Українська", "Ukrainian"), "en": ("English", "English")}


def clan_card(info, tag, lang, chat_lang, prefix):
    """
    Картка «Це твій клан?» — одна для привату (`cc_`) і групи (`gc_`).

    Мова ЧАТУ окремим рядком і кнопкою: доти майстер мовчки ставив клану мову людини,
    яка підключала, і змінити її можна було лише потім у застосунку.
    """
    loc = ((info.get("location") or {}).get("name")) or ""
    name = LANG_NAMES.get(chat_lang, LANG_NAMES["uk"])[0 if lang == "uk" else 1]
    head = (f"<b>{html.escape(info.get('name') or tag)}</b> · <code>#{tag}</code>\n"
            f"👥 {info.get('members', '?')}/50 · 🏆 {info.get('clanWarTrophies', 0)}"
            + (f" · {html.escape(loc)}" if loc else ""))
    caption = head + tr(lang, f"\n💬 Мова в чаті клану: <b>{name}</b>\n\nЦе твій клан?",
                        f"\n💬 Language in the clan chat: <b>{name}</b>\n\nIs this your clan?")
    other = "en" if chat_lang == "uk" else "uk"
    toggle = ("lang_" if prefix != CB else "clang_") + other
    kb = _inline([styled(types.InlineKeyboardButton(tr(lang, "✅ Так, підключити", "✅ Yes, connect"),
                                                    callback_data=prefix + "ok"), SUCCESS)],
                 [types.InlineKeyboardButton("🇬🇧 English" if other == "en" else "🇺🇦 Українська",
                                             callback_data=prefix + toggle),
                  types.InlineKeyboardButton(tr(lang, "↩️ Інший тег", "↩️ Another tag"),
                                             callback_data=prefix + "retag")])
    return caption, kb


def edit_card(message, caption, kb):
    """Перемалювати картку: у фото — підпис, у тексті — текст."""
    try:
        if message.content_type == "photo":
            bot.edit_message_caption(caption=caption, chat_id=message.chat.id, message_id=message.message_id,
                                     parse_mode="HTML", reply_markup=kb)
        else:
            bot.edit_message_text(caption, message.chat.id, message.message_id, parse_mode="HTML", reply_markup=kb)
    except Exception as e:  # noqa: BLE001
        if "not modified" not in str(e).lower():
            logger.debug("connect: картка: %s", e)


# --- крок 2б: підключення ------------------------------------------------------------------

def confirm(user):
    uid = user.id
    flow = cc.flow_get(db, uid) or {}
    lang = flow.get("lang") or _lang(user)
    chat_id, tag = flow.get("chat"), flow.get("tag")
    if flow.get("step") != "confirm" or not chat_id or not tag:
        return _say(uid, tr(lang, "Підключення вже неактуальне — почни заново: /start",
                            "This connection is no longer pending — start again: /start"))
    # Перевіряємо все вдруге: між кроками людину могли зняти з адмінів, а клан —
    # підключити деінде.
    chk = cc.chat_check(bot, chat_id, uid, _me_id())
    if not chk["ok"]:
        cc.flow_set(db, uid, step="chat")
        save_db(db)
        return _say(uid, tr(lang, "Щось змінилось у чаті: або ти вже не адмін, або я. Обери чат ще раз.",
                            "Something changed in the chat: either you or I am no longer an admin. Pick it again."),
                    chat_keyboard(lang, cc.REQ_MAIN))
    if cc.bound_elsewhere(db, tag, chat_id):
        return _say(uid, tr(lang, "⚠️ Цей клан щойно підключили до іншого чату.",
                            "⚠️ This clan was just connected to another chat."))
    info = clan_info_request(tag) or {}
    conf = cc.attach(db, chat_id, tag, info, flow.get("chat_lang") or lang, uid, min_cw=MIN_CLAN_FAME_FOR_STATS)
    added = []
    cc.flow_set(db, uid, step="staff")
    save_db(db)
    logger.info("connect: клан %s → чат %s, підключив %s, адмінів додано %s", tag, chat_id, uid, len(added))
    _after_connect(chat_id, conf, user, added)
    notify_owner_connected(conf, user, chk["title"], added, "майстер у приваті")

    name = html.escape(conf.get("name") or tag)
    admins = tr(lang, f"Доступ до застосунку: ти + {len(added)} адмін(ів) чату."
                      if added else "Доступ до застосунку: ти.",
                f"App access: you + {len(added)} chat admin(s)." if added else "App access: you.")
    _say(uid, tr(
        lang,
        f"✅ Клан <b>{name}</b> підключено! Склад підтягується.\n{admins}\n\n"
        "3️⃣ Є окремий чат соруків? Туди бот шле службові звіти (хто пішов, кому не вдалося написати). "
        "Обери його кнопкою внизу або пропусти — тоді все йтиме в чат клану.",
        f"✅ Clan <b>{name}</b> is connected! The roster is syncing.\n{admins}\n\n"
        "3️⃣ Have a separate staff chat? The bot sends service reports there (who left, who could not be "
        "reached). Pick it below or skip — then everything goes to the clan chat.",
    ), _inline([types.InlineKeyboardButton(tr(lang, "➡️ Пропустити", "➡️ Skip"), callback_data=CB + "skip")]))
    _say(uid, tr(lang, "👇 Чат соруків", "👇 Staff chat"), chat_keyboard(lang, cc.REQ_STAFF))


def _drop_stale_flows(chat_id, conf):
    """
    Погасити приватні майстри, які вели в цей чат: клан уже підключено, іншим шляхом.

    Кличеться з обох шляхів, бо саме в цьому й була біда — приват і група не знали один про одного.
    """
    dropped = cc.drop_pending_flows(db, chat_id)
    if not dropped:
        return
    save_db(db)
    name = html.escape(conf.get("name") or conf.get("tag") or "")
    for uid, step in dropped:
        logger.info("connect: гасимо майстер uid=%s (крок %s) — клан %s уже підключено", uid, step,
                    conf.get("tag"))
        try:
            lang = get_private_chat_ui_lang(uid, None)
            _say(uid, tr(lang,
                         f"✅ Клан <b>{name}</b> уже підключено до цього чату — майстер більше не потрібен.",
                         f"✅ Clan <b>{name}</b> is already connected to that chat — the wizard is no longer needed."))
        except Exception as e:  # noqa: BLE001
            logger.debug("connect: не сказали uid=%s про підключення: %s", uid, e)


def _after_connect(chat_id, conf, user, added):
    """Меню команд, синхронізація складу й оголошення в самій групі."""
    _drop_stale_flows(chat_id, conf)
    from .handlers_commands import build_miniapp_button, sync_member_command_menu, sync_private_menu_button
    from .sync_cw import sync_and_welcome_for_clan

    for u in [user.id] + [a for a, _n in added]:
        try:
            sync_member_command_menu(chat_id, u, True)
        except Exception as e:  # noqa: BLE001
            logger.debug("connect: меню %s: %s", u, e)
    try:
        sync_private_menu_button(user.id)
    except Exception as e:  # noqa: BLE001
        logger.debug("connect: кнопка меню: %s", e)

    def _sync():
        try:
            sync_and_welcome_for_clan(conf, suppress_welcome=True)
        except Exception as e:  # noqa: BLE001
            logger.error("connect: синхронізація %s: %s", conf.get("tag"), e)

    threading.Thread(target=_sync, name="connect_sync", daemon=True).start()

    lang = conf.get("language") or "uk"
    who = ("@" + user.username) if getattr(user, "username", None) else html.escape(user.first_name or "")
    kb = None
    btn = build_miniapp_button(chat_id, lang, private=False)
    if btn:
        kb = types.InlineKeyboardMarkup()
        kb.add(btn)
    try:
        bot.send_message(chat_id, tr(
            lang,
            f"✅ Клан <b>{html.escape(conf.get('name') or '')}</b> підключено до цього чату. Налаштував(ла): {who}.\n"
            "Права в боті — лише в того, хто підключав; соруків він додає сам (/addadmin, /addsuper або "
            "«👥 Соруки клану» в застосунку). Гравцям нічого робити не треба.",
            f"✅ Clan <b>{html.escape(conf.get('name') or '')}</b> is connected to this chat. Set up by {who}.\n"
            "Only the person who connected has bot rights; they add staff themselves (/addadmin, /addsuper or "
            "“👥 Clan staff” in the app). Players do not need to do anything.",
        ), parse_mode="HTML", reply_markup=kb)
    except Exception as e:  # noqa: BLE001
        logger.info("connect: оголошення в групі %s не пішло: %s", chat_id, e)


# --- крок 3: чат соруків ---------------------------------------------------------------------

def on_staff_chat(user, chat_id, flow, lang):
    uid = user.id
    if flow.get("step") != "staff":
        return _say(uid, tr(lang, "Спершу підключи клан.", "Connect the clan first."))
    main = flow.get("chat")
    if str(chat_id) == str(main):
        return _say(uid, tr(lang, "Це той самий чат клану. Обери інший або пропусти.",
                            "That is the clan chat itself. Pick another one or skip."),
                    chat_keyboard(lang, cc.REQ_STAFF))
    other = cc.clan_of_chat(db, chat_id)
    if other and other != flow.get("tag"):
        return _say(uid, tr(lang, "Цей чат уже належить іншому клану.", "That chat belongs to another clan."),
                    chat_keyboard(lang, cc.REQ_STAFF))
    chk = cc.chat_check(bot, chat_id, uid, _me_id())
    chat_id = chk["chat_id"]
    if not chk["user_admin"] or not chk["bot_admin"]:
        return _say(uid, tr(lang, "У цьому чаті адміном маєш бути і ти, і я. Обери ще раз або пропусти.",
                            "Both you and I must be admins in that chat. Pick again or skip."),
                    chat_keyboard(lang, cc.REQ_STAFF))
    conf = cc.set_staff_chat(db, flow.get("tag"), chat_id, uid)
    cc.flow_set(db, uid, staff=chat_id, staff_title=chk["title"])
    save_db(db)
    try:
        bot.send_message(chat_id, tr(
            conf.get("language") or "uk",
            f"📜 Сюди бот слатиме службові звіти клану <b>{html.escape(conf.get('name') or '')}</b>.",
            f"📜 The bot will send service reports of <b>{html.escape(conf.get('name') or '')}</b> here.",
        ), parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logger.debug("connect: чат соруків %s: %s", chat_id, e)
    _remove_keyboard(uid, tr(lang, f"📌 Чат соруків: <b>{html.escape(chk['title'] or '')}</b>",
                             f"📌 Staff chat: <b>{html.escape(chk['title'] or '')}</b>"))
    finish(user)


# --- підсумок --------------------------------------------------------------------------------

def finish(user):
    from .dm_reminders import bot_deep_link
    from .handlers_commands import build_miniapp_button

    uid = user.id
    flow = cc.flow_get(db, uid) or {}
    lang = flow.get("lang") or _lang(user)
    chat_id, tag = flow.get("chat"), flow.get("tag")
    conf = (db.get("clans") or {}).get(tag) or {}
    cc.flow_clear(db, uid)
    save_db(db)
    staff = flow.get("staff_title")
    # Посилання для гравців несе id чату: за ним бот знає, до якого клану їх прив'язувати.
    from .link_reply_bot import join_payload

    invite = bot_deep_link(join_payload(chat_id)) if chat_id else bot_deep_link()
    invite_line = tr(lang, f"<a href='{invite}'>це посилання</a>", f"<a href='{invite}'>this link</a>") \
        if invite else "/start"
    text = tr(
        lang,
        f"🎉 <b>Готово!</b> Клан <b>{html.escape(conf.get('name') or tag or '')}</b> підключено.\n\n"
        f"✅ Чат клану: {html.escape(flow.get('title') or '')}\n"
        + (f"✅ Чат соруків: {html.escape(staff)}\n" if staff else "➖ Чат соруків: не обрано, звіти йдуть у чат клану\n")
        + "✅ Доступ до застосунку: адміни чату\n\n"
        "<b>Що далі — за бажанням:</b>\n"
        "1. Прив'яжи гравців до Telegram, щоб бот міг їх тегати: у чаті клану відповідай на повідомлення "
        "гравця командою <code>/link #ТЕГ</code>.\n"
        f"2. Або хай гравці самі натиснуть {invite_line} і надішлють свій ігровий тег — "
        "бот прив'яже їх сам.\n"
        "3. Години перевірок і нагадувань, чат соруків і приймальня — у застосунку, «Налаштування».",
        f"🎉 <b>Done!</b> Clan <b>{html.escape(conf.get('name') or tag or '')}</b> is connected.\n\n"
        f"✅ Clan chat: {html.escape(flow.get('title') or '')}\n"
        + (f"✅ Staff chat: {html.escape(staff)}\n" if staff else "➖ Staff chat: not set, reports go to the clan chat\n")
        + "✅ App access: chat admins\n\n"
        "<b>Next — optional:</b>\n"
        "1. Link players to Telegram so the bot can tag them: in the clan chat reply to a player's message "
        "with <code>/link #TAG</code>.\n"
        f"2. Or let players tap {invite_line} and send their player tag — the bot links them itself.\n"
        "3. Check and reminder hours, staff chat and reception — in the app, “Settings”.",
    )
    app = build_miniapp_button(chat_id, lang, label=tr(lang, "🚀 Відкрити застосунок", "🚀 Open the app"),
                               private=True) if chat_id else None
    # Довга сторінка — окремою кнопкою: вбудований гайд короткий, а людині, яка щойно вперше
    # підключила клан, часто треба саме «від А до Я». Немає сторінок — немає й кнопки.
    from . import telegraph

    _say(uid, text, _inline(
        [app],
        [guide_button(lang, chat_id)],
        # Клан щойно підключено — далі кроки 2–6 мінімуму, а не «з нуля» (27.09.2026).
        [telegraph.page_button(db, "staff", tr(lang, "📋 Що зробити далі: мінімум",
                                               "📋 What to do next: the minimum"))],
    ))


# --- кнопка в групі ------------------------------------------------------------------------------

def send_group_prompt(chat_id, lang="uk", uid=None):
    """Бота додали в групу без клану: підключення прямо там (`connect_group.py`). uid — хто додав (для «Росту»)."""
    from . import connect_group

    connect_group.send_prompt(chat_id, lang, uid)


# --- обробники Telegram ------------------------------------------------------------------------------

@bot.message_handler(content_types=["chat_shared"])
def handle_chat_shared(message):
    if message.chat.type != "private":
        return
    shared = message.chat_shared
    try:
        from . import connect_chats

        # Чат соруків / приймальня ПІСЛЯ підключення (кнопка з Налаштувань) — своя розмова.
        if shared.request_id in connect_chats.ROLE_BY_REQ:
            return connect_chats.on_pick(message.from_user, shared.chat_id, shared.request_id)
        on_chat(message.from_user, shared.chat_id, shared.request_id)
    except Exception as e:  # noqa: BLE001
        logger.error("connect: chat_shared: %s", e, exc_info=True)


@bot.message_handler(func=awaiting_tag, content_types=["text"])
def handle_tag(message):
    try:
        on_tag(message)
    except Exception as e:  # noqa: BLE001
        logger.error("connect: тег: %s", e, exc_info=True)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith(CB))
def handle_callback(call):
    from .handlers_commands import _answer_callback_query_safe

    action = call.data[len(CB):]
    user = call.from_user
    _answer_callback_query_safe(call.id)
    if call.message.chat.type != "private":
        return
    flow = cc.flow_get(db, user.id) or {}
    lang = flow.get("lang") or _lang(user)
    try:
        if action in ("ok", "retag", "skip", "cancel"):
            try:
                bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except Exception:  # noqa: BLE001
                pass
        if action == "start":
            start(user)
        elif action == "ok":
            confirm(user)
        elif action in ("clang_uk", "clang_en"):
            if flow.get("step") == "confirm" and flow.get("tag"):
                cc.flow_set(db, user.id, chat_lang=action[-2:])
                save_db(db)
                info = clan_info_request(flow["tag"]) or {}
                caption, kb = clan_card(info, flow["tag"], lang, action[-2:], CB)
                edit_card(call.message, caption, kb)
        elif action == "retag":
            cc.flow_set(db, user.id, step="tag")
            save_db(db)
            _say(user.id, tr(lang, "Надішли інший тег клану.", "Send another clan tag."))
        elif action == "recheck":
            chat_id = flow.get("pending") or flow.get("chat")
            if chat_id:
                on_chat(user, chat_id, cc.REQ_MAIN)
            else:
                start(user)
        elif action == "skip":
            _remove_keyboard(user.id, tr(lang, "⏭ Без чату соруків — звіти йтимуть у чат клану.",
                                         "⏭ No staff chat — reports go to the clan chat."))
            finish(user)
        elif action == "cancel":
            cc.flow_clear(db, user.id)
            save_db(db)
            _remove_keyboard(user.id, tr(lang, "Скасовано. Почати знову — /start.", "Cancelled. Start again — /start."))
    except Exception as e:  # noqa: BLE001
        logger.error("connect: кнопка %s: %s", action, e, exc_info=True)
