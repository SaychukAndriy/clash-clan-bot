"""
Чати клану після підключення: чат соруків і приймальня (16.09.2026) + «бота вилучили з чату».

Доти обрати чат соруків можна було лише на кроці 3 майстра, а приймальню — ніде:
старі `/set_log_chat` / `/set_reception_chat` працюють лише для глобального
супер-адміна і лише в чаті, що вже прив'язаний до клану, тобто новому лідеру недоступні.

Два шляхи, одне правило (`connect_clan.assign_chat`):
- **кнопка** «Змінити» в Налаштуваннях застосунку → приват `start=chatset_<роль>_<чат>` →
  кнопка Telegram «📌 Обрати чат» (Telegram сам додає бота адміном);
- **команда** в самому чаті: `/staff_chat #ТЕГ` або `/reception_chat #ТЕГ`.
Змінює лише сорук цього клану (роль у його основному чаті), і лише в чаті, де він адмін у Telegram.

Бота вилучили з групи — власнику бота в приват, а якщо це чат підключеного клану, то й тому,
хто клан підключав (якщо вилучав не він): інакше лідер дізнається, що бот мовчить, коли клан
уже пропустить КВ. Клан НЕ відключаємо: повторне додавання бота все повертає.
"""
import html
import time

from telebot import types

from . import connect_clan as cc
from .config_runtime import OWNER_ID, bot
from .config_runtime import is_bot_owner  # noqa: E402 — власник або співвласник бота (20.11.2026)
from .i18n import tr
from .logging_config import module_logger
from .templates_db import db, save_db

logger = module_logger(__name__)

KEY = "chat_pick"
TTL_SEC = 3600
START_PREFIX = "chatset"
REQ = {"staff": 11, "reception": 12, "main": 13}
ROLE_BY_REQ = {v: k for k, v in REQ.items()}
CB_CANCEL = "cp_cancel"
ROLE_NAMES = {"staff": ("чат соруків", "staff chat"), "reception": ("приймальня", "reception"),
              "main": ("основний чат", "main chat")}


def can_change_main(uid, main_chat):
    """Основний чат міняє лише власник чи супер-адмін клану — від нього залежить усе (23.11.2026)."""
    from . import roles

    return roles.actor_rank(db, uid, main_chat, OWNER_ID) >= roles.RANK["super"]


def role_name(role, lang):
    pair = ROLE_NAMES.get(role, ("", ""))
    return pair[1] if lang == "en" else pair[0]


def start_payload(role, main_chat):
    return f"{START_PREFIX}_{role}_{cc.encode_chat(main_chat)}"


def parse_start_payload(payload):
    """`chatset_staff_cn100…` → (роль, id основного чату) або None."""
    parts = str(payload or "").split("_", 2)
    if len(parts) != 3 or parts[0] != START_PREFIX or parts[1] not in REQ:
        return None
    chat = cc.decode_chat(parts[2])
    return (parts[1], chat) if chat else None


def _lang(user):
    from .clan_api import get_private_chat_ui_lang

    return get_private_chat_ui_lang(user.id, getattr(user, "language_code", None))


def _is_staff(uid, main_chat):
    from .clan_api import has_clan_chat_role

    return bool(main_chat) and has_clan_chat_role(uid, int(main_chat))


def pick_get(uid, now=None):
    rec = (db.get(KEY) or {}).get(str(uid))
    if not rec or (now or time.time()) - rec.get("ts", 0) > TTL_SEC:
        return None
    return rec


def pick_set(uid, tag, role, now=None):
    store = db.setdefault(KEY, {})
    cutoff = (now or time.time()) - TTL_SEC
    for k in [k for k, v in store.items() if v.get("ts", 0) < cutoff]:
        store.pop(k, None)
    store[str(uid)] = {"tag": cc._norm(tag), "role": role, "ts": int(now or time.time())}


def pick_clear(uid):
    (db.get(KEY) or {}).pop(str(uid), None)


def _keyboard(lang, role):
    from .connect_wizard import _rights

    label = tr(lang, "📌 Обрати " + {"staff": "чат соруків", "main": "основний чат"}.get(role, "приймальню"),
               "📌 Pick the " + role_name(role, "en"))
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    kb.add(types.KeyboardButton(label, request_chat=types.KeyboardButtonRequestChat(
        request_id=REQ[role], chat_is_channel=False,
        user_administrator_rights=_rights(), bot_administrator_rights=_rights(), request_title=True)))
    return kb


def _remove(uid, text, markup_after=None):
    try:
        bot.send_message(uid, text, parse_mode="HTML", reply_markup=types.ReplyKeyboardRemove())
    except Exception as e:  # noqa: BLE001
        logger.debug("chats: клавіатура: %s", e)
    if markup_after:
        bot.send_message(uid, "👇", reply_markup=markup_after)


# --- кнопка з застосунку -----------------------------------------------------------------------

def start_pick(user, role, main_chat):
    uid, lang = user.id, _lang(user)
    tag = cc.clan_of_chat(db, main_chat)
    conf = (db.get("clans") or {}).get(tag or "") or {}
    if not conf or not _is_staff(uid, conf.get("main_chat_id")):
        return bot.send_message(uid, tr(lang, "Змінювати чати клану може лише сорук цього клану.",
                                        "Only this clan's co-leaders can change its chats."))
    if role == "main" and not can_change_main(uid, conf.get("main_chat_id")):
        return bot.send_message(uid, tr(lang, "Основний чат може змінити лише власник або супер-адмін клану.",
                                        "Only the clan's owner or a super admin can change the main chat."))
    pick_set(uid, tag, role)
    save_db(db)
    name = html.escape(conf.get("name") or tag)
    if role == "main":
        old = conf.get("main_chat_id")
        try:
            old_title = bot.get_chat(old).title if old else ""
        except Exception:  # noqa: BLE001 — бота там уже може не бути
            old_title = ""
        old_txt = html.escape(old_title or str(old))
        what = tr(lang,
                  "Сюди бот писатиме все для гравців: нагадування КВ, боржників, рейтинги, вітання новачків. "
                  f"Теперішній основний чат «{old_txt}» перестане це отримувати.",
                  "The bot will post everything for players here: war reminders, missed decks, ratings, greetings. "
                  f"The current main chat “{old_txt}” will stop getting it.")
    else:
        what = tr(lang,
                  "Сюди бот слатиме службові звіти: хто прийшов і пішов, кому не вдалося написати, ротацію."
                  if role == "staff" else
                  "Тут бот зустрічатиме новачків і підкаже, як потрапити в клан.",
                  "The bot will send service reports here: who joined and left, who could not be reached, rotation."
                  if role == "staff" else
                  "The bot will greet newcomers here and tell them how to get into the clan.")
    bot.send_message(uid, tr(
        lang,
        f"📌 <b>{role_name(role, 'uk').capitalize()}</b> клану <b>{name}</b>\n\n{what}\n\n"
        "Натисни кнопку внизу й обери групу. Telegram покаже лише групи, де ти адміністратор, і сам додасть "
        "мене туди адміністратором.",
        f"📌 <b>{role_name(role, 'en').capitalize()}</b> of <b>{name}</b>\n\n{what}\n\n"
        "Tap the button below and pick the group. Telegram shows only groups where you are an admin and adds "
        "me there as an admin.",
    ), parse_mode="HTML", reply_markup=_keyboard(lang, role))
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(tr(lang, "✖️ Скасувати", "✖️ Cancel"), callback_data=CB_CANCEL))
    bot.send_message(uid, tr(lang, "Або скасуй:", "Or cancel:"), reply_markup=kb)


REASONS = {
    "main": ("Це основний чат клану — обери інший.", "That is the clan's main chat — pick another one."),
    "other_clan": ("Цей чат уже належить іншому клану.", "That chat belongs to another clan."),
    "no_clan": ("Клану вже немає в боті.", "The clan is no longer in the bot."),
    "same": ("Це вже основний чат клану.", "That is already the clan's main chat."),
}


def on_pick(user, chat_id, req_id):
    uid, lang = user.id, _lang(user)
    role = ROLE_BY_REQ.get(req_id)
    pick = pick_get(uid)
    if not pick or pick.get("role") != role:
        return _remove(uid, tr(lang, "Вибір чату вже неактуальний — почни з Налаштувань застосунку.",
                               "This chat pick is no longer pending — start from the app Settings."))
    tag = pick["tag"]
    conf = (db.get("clans") or {}).get(tag) or {}
    if not _is_staff(uid, conf.get("main_chat_id")):
        pick_clear(uid)
        save_db(db)
        return _remove(uid, tr(lang, "Змінювати чати клану може лише сорук цього клану.",
                               "Only this clan's co-leaders can change its chats."))
    from .connect_wizard import _me_id

    chk = cc.chat_check(bot, chat_id, uid, _me_id())
    chat_id = chk["chat_id"]
    if chk["error"] or not chk["user_admin"] or not chk["bot_admin"]:
        why = (tr(lang, "Не бачу цей чат. Додай мене в групу й обери її ще раз.",
                  "I cannot see that chat. Add me to the group and pick it again.") if chk["error"] else
               tr(lang, "У цьому чаті адміном маєш бути і ти, і я. Обери ще раз.",
                  "Both you and I must be admins in that chat. Pick again."))
        return bot.send_message(uid, why, reply_markup=_keyboard(lang, role))
    if role == "main":
        if not can_change_main(uid, conf.get("main_chat_id")):
            pick_clear(uid)
            save_db(db)
            return _remove(uid, tr(lang, "Основний чат може змінити лише власник або супер-адмін клану.",
                                   "Only the clan's owner or a super admin can change the main chat."))
        ok, res, _old = cc.assign_main(db, tag, chat_id)
    else:
        ok, res = cc.assign_chat(db, tag, role, chat_id, uid)
    if not ok:
        pair = REASONS.get(res, (res, res))
        return bot.send_message(uid, pair[1] if lang == "en" else pair[0], reply_markup=_keyboard(lang, role))
    pick_clear(uid)
    _drop_group_connect(chat_id)
    save_db(db)
    logger.info("chats: %s клану %s → %s (%s)", role, tag, chat_id, uid)
    _announce(chat_id, res, role)
    title = html.escape(chk["title"] or str(chat_id))
    _remove(uid, tr(lang, f"✅ {role_name(role, 'uk').capitalize()} клану <b>{html.escape(res.get('name') or tag)}</b>: "
                          f"«{title}».",
                    f"✅ {role_name(role, 'en').capitalize()} of <b>{html.escape(res.get('name') or tag)}</b>: "
                    f"“{title}”."))


def _welcome_preview(chat_id, conf, lang):
    """Привітання, яке побачить новачок: своє, якщо задане, інакше стандартне для цього клану."""
    from . import reception

    nick = tr(lang, "Гравець", "Player")
    custom = reception.custom_text(db, chat_id)
    if custom:
        return reception.fill_custom(custom, nick)
    try:
        from .alliance import DEFAULT_ALLIANCE_ID, alliance_for_clan

        if alliance_for_clan(conf.get("tag"))[0] == DEFAULT_ALLIANCE_ID:
            from .handlers_messages import reception_welcome_for_clan

            return reception_welcome_for_clan(conf.get("tag"), nick)
    except Exception as e:  # noqa: BLE001 — зразок не вартий зірваного оголошення
        logger.debug("chats: зразок привітання %s: %s", chat_id, e)
    return reception.basic_welcome(conf.get("name"), conf.get("tag"), nick, lang)


def _drop_group_connect(chat_id):
    """
    Погасити майстер «підключимо клан просто тут», якщо цей чат щойно став чатом ролі.

    Бота додають у нову групу — і він одразу пропонує підключити клан, бо клану в ній немає. Коли
    ту саму групу призначають чатом соруків або приймальнею, пропозиція лишалась висіти: людина
    бачила «надішли тег клану» вже ПІСЛЯ того, як чат прив'язали (користувач 26.09.2026).
    """
    try:
        from . import connect_group

        if connect_group.state_get(db, chat_id):
            connect_group.cleanup(chat_id)
            connect_group.state_clear(db, chat_id)
        (db.get("onboarding") or {}).pop(str(chat_id), None)
    except Exception as e:  # noqa: BLE001 — не варте зірваного призначення
        logger.info("chats: майстер у %s не погашено: %s", chat_id, e)


def _staff_text(conf, lang):
    """
    Що саме тут з'являтиметься.

    Один рядок «сюди йтимуть службові звіти» лишав людину гадати, які саме, — і чат соруків
    місяцями стояв порожній, бо ніхто не знав, навіщо він (користувач 26.09.2026).
    """
    name = html.escape(conf.get("name") or "")
    lines_uk = [
        f"📜 <b>Чат соруків клану {name}</b> — готово.",
        "",
        "Сюди бот писатиме те, що не варто сипати в загальний чат:",
        "• 🆕 хто прийшов у клан і хто пішов — із ніком, тегом і рівнем;",
        "• 🔗 журнал прив'язок, із кнопкою «↩️ Скасувати» поруч;",
        "• 🎮 заявки «Це я», коли тег уже закріплений за кимось;",
        "• ⚠️ кому з гравців бот не зміг написати в приват;",
        "• 🔄 ротацію між кланами, якщо у вас альянс.",
        "",
        "",
        "Ось так це виглядатиме:",
        "👋 <b>НОВИЙ в " + (name or "клані") + "</b>",
        "<code>Нік гравця</code> (CL 2300) (RoyaleAPI) <code>#2PVYGP8R2</code>",
        "🏆 13 500 · Всього в клані: 46",
        "",
        "🔗 <b>Прив'язати гравця</b> — у чаті клану дайте відповідь на його повідомлення одним "
        "словом <code>лінк</code>. Гравець може й сам — кнопкою «🎮 Це я».",
    ]
    lines_en = [
        f"📜 <b>{name} staff chat</b> — done.",
        "",
        "The bot will post here what should not flood the main chat:",
        "• 🆕 who joined the clan and who left — with nickname, tag and level;",
        "• 🔗 the linking log, with an “↩️ Undo” button next to it;",
        "• 🎮 “That's me” requests when a tag is already taken;",
        "• ⚠️ players the bot could not message privately;",
        "• 🔄 rotation between clans if you run an alliance.",
        "",
        "",
        "This is how it will look:",
        "👋 <b>NEW in " + (name or "the clan") + "</b>",
        "<code>Player nick</code> (CL 2300) (RoyaleAPI) <code>#2PVYGP8R2</code>",
        "🏆 13 500 · Total in clan: 46",
        "",
        "🔗 <b>To link a player</b> — in the clan chat reply to their message with one word: "
        "<code>лінк</code>. A player can also do it alone with the “🎮 That's me” button.",
    ]
    return tr(lang, "\n".join(lines_uk), "\n".join(lines_en))


def _guide_markup(lang, section="reception"):
    """Кнопки під оголошенням: розділ вбудованого гайду плюс довга сторінка, якщо вона є."""
    from . import telegraph

    try:
        from .handlers_commands import _bot_username

        username = _bot_username()
    except Exception:  # noqa: BLE001
        username = ""
    kb = types.InlineKeyboardMarkup()
    if username:
        kb.add(types.InlineKeyboardButton(tr(lang, "📖 Як це працює", "📖 How it works"),
                                          url=f"https://t.me/{username}?startapp=g_guide_{section}"))
    long_btn = telegraph.page_button(db, "staff", tr(lang, "📖 Гайд соруку", "📖 Staff guide"))
    if long_btn:
        kb.add(long_btn)
    return kb if kb.keyboard else None


def _announce(chat_id, conf, role):
    from . import reception

    lang = conf.get("language") or "uk"
    name = html.escape(conf.get("name") or "")
    try:
        if role == "main":
            bot.send_message(chat_id, tr(lang, f"✅ Цей чат тепер <b>основний</b> чат клану <b>{name}</b>: сюди йтимуть "
                                               "нагадування КВ, списки й вітання новачків.",
                                         f"✅ This is now the <b>main</b> chat of <b>{name}</b>: war reminders, "
                                         "lists and greetings will come here."), parse_mode="HTML")
            return
        if role == "staff":
            bot.send_message(chat_id, _staff_text(conf, lang), parse_mode="HTML",
                             disable_web_page_preview=True, reply_markup=_guide_markup(lang, "firstday"))
            return
        try:
            bot.send_message(chat_id, reception.assigned_text(conf, lang, _welcome_preview(chat_id, conf, lang)),
                             parse_mode="HTML", disable_web_page_preview=True, reply_markup=_guide_markup(lang))
        except Exception as e:  # noqa: BLE001 — напр. своє привітання з кривою розміткою
            logger.info("chats: повне оголошення приймальні в %s не пішло: %s", chat_id, e)
            bot.send_message(chat_id, tr(
                lang, f"🚪 Приймальню клану <b>{name}</b> підключено: тут бот вітатиме тих, хто хоче вступити.",
                f"🚪 <b>{name}</b> clan reception is connected: the bot will greet those who want to join here.",
            ), parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logger.debug("chats: оголошення в %s: %s", chat_id, e)


@bot.callback_query_handler(func=lambda call: call.data == CB_CANCEL)
def callback_cancel(call):
    pick_clear(call.from_user.id)
    save_db(db)
    try:
        bot.answer_callback_query(call.id)
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    _remove(call.from_user.id, tr(_lang(call.from_user), "Скасовано.", "Cancelled."))


# --- команда в самому чаті -------------------------------------------------------------------------

def _chat_cmd(message, role):
    from .clan_api import send_temp_message

    chat_id, uid = message.chat.id, message.from_user.id
    lang = _lang(message.from_user)
    cmd = "/staff_chat" if role == "staff" else "/reception_chat"
    if message.chat.type not in ("group", "supergroup"):
        return bot.reply_to(message, tr(lang, f"Надішли <code>{cmd} #ТЕГ</code> у тому чаті, який призначаєш.",
                                        f"Send <code>{cmd} #TAG</code> in the chat you are assigning."),
                            parse_mode="HTML")
    tag = cc.parse_tag((message.text or "").split(maxsplit=1)[1] if " " in (message.text or "") else "")
    if not tag:
        return send_temp_message(chat_id, tr(lang, f"Формат: <code>{cmd} #ТЕГ_КЛАНУ</code>",
                                             f"Format: <code>{cmd} #CLAN_TAG</code>"), parse_mode="HTML")
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return send_temp_message(chat_id, tr(lang, f"Клан <code>#{tag}</code> не підключений до бота.",
                                             f"Clan <code>#{tag}</code> is not connected to the bot."),
                                 parse_mode="HTML")
    owner = is_bot_owner(uid)
    if not owner and not _is_staff(uid, conf.get("main_chat_id")):
        return send_temp_message(chat_id, tr(lang, "Змінювати чати клану може лише сорук цього клану.",
                                             "Only this clan's co-leaders can change its chats."))
    if not owner and not cc.is_tg_admin(bot, chat_id, uid):
        return send_temp_message(chat_id, tr(lang, "Призначити цей чат може лише його адміністратор.",
                                             "Only an administrator of this chat can assign it."))
    ok, res = cc.assign_chat(db, tag, role, chat_id, uid)
    if not ok:
        pair = REASONS.get(res, (res, res))
        return send_temp_message(chat_id, pair[1] if lang == "en" else pair[0])
    save_db(db)
    logger.info("chats: %s клану %s → %s командою (%s)", role, tag, chat_id, uid)
    _announce(chat_id, res, role)
    from .connect_wizard import _me_id

    if not cc.chat_check(bot, chat_id, uid, _me_id())["bot_admin"]:
        send_temp_message(chat_id, tr(lang, "⚠️ Зроби мене адміністратором цього чату — інакше я не бачу "
                                            "повідомлень і новачків.",
                                      "⚠️ Make me an administrator of this chat — otherwise I cannot see "
                                      "messages and newcomers."))


def staff_chat_cmd(message):
    return _chat_cmd(message, "staff")


def reception_chat_cmd(message):
    return _chat_cmd(message, "reception")


# --- бота вилучили з групи ----------------------------------------------------------------------------

# Службовий акаунт Telegram, від імені якого діє адмін групи, увімкнувши «анонімно».
ANONYMOUS_ADMIN_ID = 1087968824


def _who(user, lang="uk"):
    # Анонімний адмін приходить як @GroupAnonymousBot — людям це ні про що не каже (скрін 27.09.2026).
    if getattr(user, "id", None) == ANONYMOUS_ADMIN_ID or getattr(user, "username", "") == "GroupAnonymousBot":
        return tr(lang, "Анонімний адмін групи", "An anonymous group admin")
    if getattr(user, "username", None):
        return "@" + user.username
    return html.escape(" ".join(x for x in (getattr(user, "first_name", ""), getattr(user, "last_name", "")) if x)
                       or str(getattr(user, "id", "?")))


def notify_removed(chat, remover):
    """Власнику — завжди; тому, хто підключав клан, — якщо це чат клану й вилучав не він."""
    from .clan_api import get_private_chat_ui_lang

    chat_id = chat.id
    title = html.escape(getattr(chat, "title", "") or str(chat_id))
    tag = cc.clan_of_chat(db, chat_id)
    conf = (db.get("clans") or {}).get(tag or "") or {}
    role = None
    if conf:
        for key, rname in (("main_chat_id", "main"), ("log_chat_id", "staff"), ("reception_chat_id", "reception")):
            if str(conf.get(key)) == str(chat_id):
                role = rname
                break
    if conf:
        from . import growth

        growth.record("removed", getattr(remover, "id", None), tag)
    logger.info("chats: бота вилучили з %s (%s), клан %s, хто %s", chat_id, title, tag, getattr(remover, "id", "?"))

    def text(lang):
        who = _who(remover, lang)
        if not conf:
            return tr(lang, f"🚪 {who} вилучив(ла) бота з «{title}» — чат без підключеного клану.",
                      f"🚪 {who} removed the bot from “{title}” — no clan connected there.")
        where = {"main": ("основний чат", "main chat"), "staff": ("чат соруків", "staff chat"),
                 "reception": ("приймальня", "reception")}.get(role, ("чат клану", "clan chat"))
        name = html.escape(conf.get("name") or tag)
        return tr(
            lang,
            f"🚪 {who} вилучив(ла) бота з «{title}» — {where[0]} клану <b>{name}</b>.\n"
            + ("Поки бота там немає, нагадування й списки в цей чат не приходять. Додай бота назад — "
               "усе запрацює, налаштування збережені." if role == "main" else
               "Додай бота назад, щоб туди знову приходило своє."),
            f"🚪 {who} removed the bot from “{title}” — the {where[1]} of <b>{name}</b>.\n"
            + ("Until the bot is back, reminders and lists do not reach that chat. Add the bot back — "
               "everything works again, settings are kept." if role == "main" else
               "Add the bot back so that chat gets its messages again."),
        )

    try:
        bot.send_message(int(OWNER_ID), text("uk"), parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logger.info("chats: власнику про вилучення не пішло: %s", e)
    leader = conf.get("connected_by")
    rid = getattr(remover, "id", None)
    if conf and leader and int(leader) not in (int(OWNER_ID), int(rid or 0)):
        try:
            bot.send_message(int(leader), text(get_private_chat_ui_lang(int(leader))), parse_mode="HTML")
        except Exception as e:  # noqa: BLE001
            logger.info("chats: лідеру %s про вилучення не пішло: %s", leader, e)


@bot.my_chat_member_handler()
def handle_my_chat_member(update):
    try:
        if update.chat.type not in ("group", "supergroup"):
            return
        new = getattr(update.new_chat_member, "status", "")
        old = getattr(update.old_chat_member, "status", "")
        if new in ("left", "kicked") and old not in ("left", "kicked"):
            notify_removed(update.chat, update.from_user)
    except Exception as e:  # noqa: BLE001
        logger.warning("chats: my_chat_member: %s", e, exc_info=True)
