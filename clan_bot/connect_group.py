"""
Підключення клану ПРЯМО В ГРУПІ (варіант Г, 16.09.2026).

Хто сам додав бота в групу, не мусить шукати приват: розмова йде там, де бота додали.
Приватний майстер (`connect_wizard.py`) лишається для тих, хто почав із /start.
Правила спільні — `connect_clan.py` (хто може, перевірки, прив'язка):
друга копія цих правил неминуче розійшлася б із першою.

Кроки в групі:
1. бота додали → привітання з вибором мови, якою бот писатиме в цей чат;
2. «відповідай на це повідомлення тегом клану» — ВІДПОВІДДЮ, бо без прав адміна бот у
   групі бачить лише відповіді собі й команди (privacy mode);
3. картка клану з емблемою: «✅ Так, підключити» / мова / «↩️ Інший тег»;
4. підключено → оголошення (`connect_wizard._after_connect`) + «🧭 Що далі», а службові
   повідомлення кроків бот прибирає, щоб не смітити в чаті клану.

Натискати й писати тег може лише адмін групи в Telegram (або власник бота).
Стан — `db["group_connect"][chat_id]`, доба.
"""
import html
import io
import time

from telebot import types
from .button_style import DANGER, PRIMARY, SUCCESS, styled

from . import connect_clan as cc
from .config_runtime import OWNER_ID, bot
from .config_runtime import is_bot_owner  # noqa: E402 — власник або співвласник бота (20.11.2026)
from .i18n import tr
from .logging_config import module_logger
from .templates_db import db, save_db

logger = module_logger(__name__)

KEY = "group_connect"
TTL_SEC = 24 * 3600
CB = "gc_"
LANG_NAMES = {"uk": ("Українська", "Ukrainian"), "en": ("English", "English")}


# --- стан ------------------------------------------------------------------------------------------

def state_get(db_, chat_id, now=None):
    rec = (db_.get(KEY) or {}).get(str(chat_id))
    if not rec or (now or time.time()) - rec.get("ts", 0) > TTL_SEC:
        return None
    return rec


def state_set(db_, chat_id, now=None, **fields):
    store = db_.setdefault(KEY, {})
    cutoff = (now or time.time()) - TTL_SEC
    for k in [k for k, v in store.items() if v.get("ts", 0) < cutoff]:
        store.pop(k, None)
    rec = dict(store.get(str(chat_id)) or {})
    rec.update(fields)
    rec["ts"] = int(now or time.time())
    store[str(chat_id)] = rec
    return rec


def state_clear(db_, chat_id):
    (db_.get(KEY) or {}).pop(str(chat_id), None)


def track(db_, chat_id, *message_ids):
    """Службові повідомлення кроків — приберемо після підключення чи скасування."""
    rec = state_get(db_, chat_id) or {}
    ids = list(rec.get("msgs") or [])
    ids += [int(m) for m in message_ids if m]
    return state_set(db_, chat_id, msgs=ids[-30:])


def can_act(user_id, chat_id):
    return is_bot_owner(user_id) or cc.is_tg_admin(bot, chat_id, user_id)


def _bot_username():
    from .handlers_commands import _bot_username as u

    return u()


# --- крок 1: привітання й мова ---------------------------------------------------------------------

def prompt_text(lang):
    return tr(
        lang,
        "👋 Привіт! Я <b>CR Clan Helper</b>: рахую колоди КВ, нагадую тим, хто забув, і показую аналітику клану.\n\n"
        "Підключимо клан просто тут — це хвилина. Кнопки натискає <b>адміністратор чату</b>.\n\n"
        "1️⃣ Якою мовою мені писати в цей чат?",
        "👋 Hi! I am <b>CR Clan Helper</b>: I count clan war decks, remind those who forgot and show clan analytics.\n\n"
        "Let's connect the clan right here — it takes a minute. <b>A chat administrator</b> taps the buttons.\n\n"
        "1️⃣ Which language should I use in this chat?",
    )


def prompt_markup(chat_id, lang):
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("🇺🇦 Українська", callback_data=CB + "lang_uk"),
           types.InlineKeyboardButton("🇬🇧 English", callback_data=CB + "lang_en"))
    username = _bot_username()
    if username:
        kb.add(types.InlineKeyboardButton(tr(lang, "🔒 Краще в приваті", "🔒 Rather in private"),
                                          url=f"https://t.me/{username}?start={cc.start_payload(chat_id)}"))
        kb.add(types.InlineKeyboardButton(tr(lang, "❓ Як це працює", "❓ How it works"),
                                          url=f"https://t.me/{username}?startapp=g_guide_connect"))
    return kb


def send_prompt(chat_id, lang="uk", uid=None):
    m = bot.send_message(chat_id, prompt_text(lang), parse_mode="HTML", reply_markup=prompt_markup(chat_id, lang))
    state_set(db, chat_id, step="lang", lang=lang, prompt_id=m.message_id, msgs=[m.message_id])
    save_db(db)
    from . import growth

    growth.record("start", uid, chat=chat_id)
    return m


def bot_is_admin(chat_id):
    """Чи бот адміністратор цієї групи. Від цього залежить, які повідомлення він узагалі бачить."""
    try:
        me = bot.get_chat_member(chat_id, _me_id())
        return getattr(me, "status", "") in ("administrator", "creator")
    except Exception as e:  # noqa: BLE001
        logger.debug("connect_group: статус бота в %s: %s", chat_id, e)
        return False


def _me_id():
    from .connect_wizard import _me_id as wizard_me_id

    return wizard_me_id()


def ask_tag_text(lang, bot_admin=False):
    """
    Крок 2. Формулювання залежить від прав бота, і це не косметика.

    Без прав адміна Telegram (privacy mode) не показує боту звичайні повідомлення взагалі — лише
    відповіді собі й команди. Тобто «кинь тег у чат» там просто НЕ спрацює, і людина вирішить, що
    бот зламаний. Адміну ж навпаки: вимагати відповідь там зайво, і це збиває (26.09.2026).
    """
    name = LANG_NAMES[lang][0 if lang == "uk" else 1]
    how = tr(
        lang,
        "2️⃣ <b>Надішли тег клану</b> з гри просто сюди, у чат."
        if bot_admin else
        "2️⃣ <b>Відповідай на це повідомлення</b> тегом клану з гри (я ще не адміністратор чату, "
        "тому бачу лише відповіді собі).",
        "2️⃣ <b>Send the clan tag</b> from the game right here in the chat."
        if bot_admin else
        "2️⃣ <b>Reply to this message</b> with your clan tag from the game (I am not a chat admin yet, "
        "so I only see replies to myself).",
    )
    return tr(
        lang,
        f"✅ Мова чату: <b>{name}</b>.\n\n{how} Відкрий клан — тег під назвою, починається з #. "
        "Можна переслати й посилання-запрошення.",
        f"✅ Chat language: <b>{name}</b>.\n\n{how} Open the clan — the tag is under the name and starts "
        "with #. An invite link works too.",
    )


def _cancel_markup(lang):
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton(tr(lang, "🇬🇧 English", "🇺🇦 Українська"),
                                      callback_data=CB + ("lang_en" if lang == "uk" else "lang_uk")),
           types.InlineKeyboardButton(tr(lang, "✖️ Скасувати", "✖️ Cancel"), callback_data=CB + "cancel"))
    return kb


# --- крок 2: тег у групі ---------------------------------------------------------------------------

def on_group_text(message, text):
    """
    Текст у групі, де клану ще немає. True — повідомлення наше (далі не передавати).

    Тег приймаємо з «#ТЕГ» будь-де в тексті, а коли чекаємо тег — і без «#» чи посиланням.
    """
    import re

    chat_id = message.chat.id
    st = state_get(db, chat_id) or {}
    waiting = st.get("step") in ("tag", "confirm")
    has_hash = bool(re.search(r"#[A-Za-z0-9]{3,}", text or ""))
    reply = message.reply_to_message
    to_bot = bool(reply and reply.from_user and reply.from_user.is_bot)
    # «#ТЕГ» у тексті приймаємо завжди й без відповіді — але дійде він лише тоді, коли бот бачить
    # звичайні повідомлення, тобто коли він адміністратор (privacy mode).
    #
    # Без «#» тег приймаємо посиланням-запрошенням, відповіддю боту або — з 26.09.2026 — окремим
    # словом від адміна чату: користувач копіює тег із гри, і решітка не завжди доїжджає. Поріг у
    # 5 символів проти хибних спрацювань: коротке «GRR» у чаті теж складається з літер Clash.
    bare = re.fullmatch(r"#?[0-9A-Za-z]{3,12}", str(text or "").strip())
    candidate = has_hash or "TAG=" in str(text or "").upper() or (
        waiting and bare and (to_bot or len(bare.group(0).lstrip("#")) >= 5))
    tag = cc.parse_tag(text) if candidate else None
    if not tag:
        return has_hash
    if not can_act(message.from_user.id, chat_id):
        # Тег клану від рядового учасника не підключає нічого — мовчки, як і доти.
        return True

    from .clan_api import clan_info_request

    lang = st.get("lang") or _user_lang(message.from_user)
    info = clan_info_request(tag)
    if not info:
        m = bot.reply_to(message, tr(lang, f"❌ Клан <code>#{tag}</code> у грі не знайдено. Перевір тег — там легко "
                                           "сплутати 0 і O.",
                                     f"❌ No clan <code>#{tag}</code> in the game. Check the tag — 0 and O are easy "
                                     "to mix up."), parse_mode="HTML")
        track(db, chat_id, message.message_id, getattr(m, "message_id", None))
        save_db(db)
        return True
    if cc.bound_elsewhere(db, tag, chat_id):
        return _bound_elsewhere(message, tag, info, lang)

    from .connect_wizard import clan_card

    caption, kb = clan_card(info, tag, lang, lang, CB)
    sent = None
    png = _badge(info)
    try:
        if png:
            sent = bot.send_photo(chat_id, io.BytesIO(png), caption=caption, parse_mode="HTML", reply_markup=kb)
    except Exception as e:  # noqa: BLE001
        logger.debug("connect_group: фото емблеми: %s", e)
    if sent is None:
        sent = bot.send_message(chat_id, caption, parse_mode="HTML", reply_markup=kb)
    state_set(db, chat_id, step="confirm", lang=lang, tag=tag, by=int(message.from_user.id),
              card_id=sent.message_id)
    track(db, chat_id, message.message_id, sent.message_id)
    save_db(db)
    return True


def _bound_elsewhere(message, tag, info, lang):
    """Клан уже в іншому чаті. Супер-адмін може зробити ЦЕЙ чат основним (як і доти)."""
    from .clan_api import get_name_from_id, is_super_admin

    chat_id = message.chat.id
    clans = db.get("clans") or {}
    existing = clans.get(tag)
    if existing and is_super_admin(message.from_user.id, chat_id):
        existing["main_chat_id"] = chat_id
        db.setdefault("bot_instances", {})[str(chat_id)] = tag
        state_clear(db, chat_id)
        save_db(db)
        bot.send_message(chat_id, tr(
            existing.get("language") or lang,
            f"✅ Клан <b>{html.escape(existing.get('name') or tag)}</b> (<code>#{tag}</code>) підключено до цього чату.\n"
            "Цей чат встановлено як <b>основний</b>.",
            f"✅ Clan <b>{html.escape(existing.get('name') or tag)}</b> (<code>#{tag}</code>) is linked to this chat.\n"
            "This chat is now set as <b>main</b>.",
        ), parse_mode="HTML")
        return True
    m = bot.reply_to(message, tr(
        lang,
        f"⚠️ Клан <b>{html.escape(info.get('name') or tag)}</b> уже підключений до іншого чату. "
        f"Якщо це твій клан — напиши {get_name_from_id(OWNER_ID)}, розберемось.",
        f"⚠️ Clan <b>{html.escape(info.get('name') or tag)}</b> is already connected to another chat. "
        f"If it is yours, message {get_name_from_id(OWNER_ID)} and we will sort it out.",
    ), parse_mode="HTML")
    track(db, chat_id, message.message_id, getattr(m, "message_id", None))
    save_db(db)
    return True


def _badge(info):
    try:
        from .clan_badge import badge_png, tier_for

        return badge_png(info.get("badgeId"), tier_for(info))
    except Exception as e:  # noqa: BLE001 — без емблеми підтвердження однаково має сенс
        logger.debug("connect_group: емблема: %s", e)
        return None


def _user_lang(user):
    from .clan_api import get_private_chat_ui_lang

    return get_private_chat_ui_lang(user.id, getattr(user, "language_code", None))


# --- крок 3: підключення ---------------------------------------------------------------------------

def next_steps(chat_id, conf, lang):
    """«🧭 Що далі» в групі — те, що в приватному майстрі йде підсумком."""
    from .dm_reminders import bot_deep_link
    from .handlers_commands import build_miniapp_button

    text = tr(
        lang,
        "🧭 <b>Що далі</b>\n\n"
        "1️⃣ Застосунок → «Налаштування»: години перевірки КВ і нагадувань, чат соруків і приймальня.\n"
        "2️⃣ Прив'яжи гравців до Telegram: відповідай на повідомлення гравця командою <code>/link #ТЕГ</code>.\n"
        "3️⃣ Гравцям — натиснути «🎮 Це я», надіслати свій ігровий тег, і бот прив'яже їх сам.",
        "🧭 <b>What next</b>\n\n"
        "1️⃣ App → “Settings”: war check and reminder hours, staff chat and reception.\n"
        "2️⃣ Link players to Telegram: reply to a player's message with <code>/link #TAG</code>.\n"
        "3️⃣ Players tap “🎮 That's me”, send their player tag, and the bot links them itself.",
    )
    kb = types.InlineKeyboardMarkup()
    settings = build_miniapp_button(chat_id, lang, label=tr(lang, "⚙️ Налаштування", "⚙️ Settings"),
                                    private=False, tab="settings")
    if settings:
        kb.add(settings)
    from .link_reply_bot import join_payload

    invite = bot_deep_link(join_payload(chat_id))
    if invite:
        kb.add(styled(types.InlineKeyboardButton(tr(lang, "🎮 Це я — прив'язати акаунт",
                                                    "🎮 That's me — link my account"), url=invite), PRIMARY))
    username = _bot_username()
    if username:
        kb.add(types.InlineKeyboardButton(tr(lang, "📖 Перший день у гайді", "📖 First day in the guide"),
                                          url=f"https://t.me/{username}?startapp=g_guide_firstday"))
    from . import telegraph

    # Клан уже підключено — «з нуля» йому не потрібне: ведемо на мінімум, що лишився (27.09.2026).
    long_btn = telegraph.page_button(db, "staff", tr(lang, "📋 Що зробити далі: мінімум",
                                                     "📋 What to do next: the minimum"))
    if long_btn:
        kb.add(long_btn)
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)


def cleanup(chat_id, keep=()):
    rec = state_get(db, chat_id) or {}
    for mid in rec.get("msgs") or []:
        if mid in keep:
            continue
        try:
            bot.delete_message(chat_id, mid)
        except Exception as e:  # noqa: BLE001 — нема прав чи вже видалено: не страшно
            logger.debug("connect_group: не прибрав %s/%s: %s", chat_id, mid, e)


def confirm(call):
    from .clan_api import clan_info_request
    from .config_runtime import MIN_CLAN_FAME_FOR_STATS
    from .connect_wizard import _after_connect, _me_id, notify_owner_connected

    chat_id = call.message.chat.id
    st = state_get(db, chat_id) or {}
    lang = st.get("lang") or "uk"
    tag = st.get("tag")
    if st.get("step") != "confirm" or not tag:
        return _alert(call, tr(lang, "Підключення вже неактуальне — надішли тег ще раз.",
                               "This connection is no longer pending — send the tag again."))
    if cc.clan_of_chat(db, chat_id):
        return _alert(call, tr(lang, "Цей чат уже підключений.", "This chat is already connected."))
    chk = cc.chat_check(bot, chat_id, call.from_user.id, _me_id())
    if not chk["bot_admin"]:
        return _alert(call, tr(lang, "Спершу зроби мене адміністратором чату: учасники → я → «Призначити "
                                     "адміністратором». Потім натисни ще раз.",
                               "First make me a chat administrator: members → me → “Promote to admin”. "
                               "Then tap again."))
    if cc.bound_elsewhere(db, tag, chat_id):
        return _alert(call, tr(lang, "⚠️ Цей клан щойно підключили до іншого чату.",
                               "⚠️ This clan was just connected to another chat."))
    info = clan_info_request(tag) or {}
    conf = cc.attach(db, chat_id, tag, info, lang, call.from_user.id, min_cw=MIN_CLAN_FAME_FOR_STATS)
    added = []
    cleanup(chat_id)
    state_clear(db, chat_id)
    (db.get("onboarding") or {}).pop(str(chat_id), None)
    save_db(db)
    logger.info("connect_group: клан %s → чат %s, підключив %s, адмінів %s", tag, chat_id, call.from_user.id,
                len(added))
    _after_connect(chat_id, conf, call.from_user, added)
    notify_owner_connected(conf, call.from_user, chk["title"], added, "у групі")
    try:
        next_steps(chat_id, conf, lang)
    except Exception as e:  # noqa: BLE001
        logger.warning("connect_group: «що далі» в %s не пішло: %s", chat_id, e)


def _alert(call, text):
    try:
        bot.answer_callback_query(call.id, text, show_alert=True)
    except Exception:  # noqa: BLE001
        pass


def on_lang(call, lang):
    chat_id = call.message.chat.id
    st = state_get(db, chat_id) or {}
    st = state_set(db, chat_id, lang=lang, step=st.get("step") if st.get("step") == "confirm" else "tag",
                   prompt_id=st.get("prompt_id") or call.message.message_id)
    track(db, chat_id, call.message.message_id)
    save_db(db)
    if st["step"] == "confirm" and st.get("tag") and call.message.message_id == st.get("card_id"):
        from .clan_api import clan_info_request
        from .connect_wizard import clan_card, edit_card

        info = clan_info_request(st["tag"]) or {}
        caption, kb = clan_card(info, st["tag"], lang, lang, CB)
        return edit_card(call.message, caption, kb)
    try:
        bot.edit_message_text(ask_tag_text(lang, bot_is_admin(chat_id)), chat_id, call.message.message_id,
                              parse_mode="HTML",
                              reply_markup=_cancel_markup(lang))
    except Exception as e:  # noqa: BLE001
        if "not modified" not in str(e).lower():
            logger.debug("connect_group: мова: %s", e)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith(CB))
def handle_callback(call):
    action = call.data[len(CB):]
    chat_id = call.message.chat.id
    if call.message.chat.type not in ("group", "supergroup"):
        return _alert(call, "")
    if not can_act(call.from_user.id, chat_id):
        return _alert(call, tr(_user_lang(call.from_user), "Лише адміністратор чату.", "Chat admins only."))
    try:
        if action in ("lang_uk", "lang_en"):
            bot.answer_callback_query(call.id)
            on_lang(call, action[-2:])
        elif action == "ok":
            bot.answer_callback_query(call.id)
            confirm(call)
        elif action == "retag":
            bot.answer_callback_query(call.id)
            st = state_get(db, chat_id) or {}
            lang = st.get("lang") or "uk"
            m = bot.send_message(chat_id, ask_tag_text(lang, bot_is_admin(chat_id)), parse_mode="HTML",
                                 reply_markup=_cancel_markup(lang))
            state_set(db, chat_id, step="tag", tag=None)
            track(db, chat_id, m.message_id)
            save_db(db)
        elif action == "cancel":
            bot.answer_callback_query(call.id)
            st = state_get(db, chat_id) or {}
            lang = st.get("lang") or "uk"
            cleanup(chat_id)
            state_clear(db, chat_id)
            save_db(db)
            bot.send_message(chat_id, tr(lang, "Скасовано. Підключити знову — відповідай мені тегом клану або /start "
                                               "у приваті з ботом.",
                                         "Cancelled. To connect again, reply to me with the clan tag or send /start "
                                         "to the bot in private."))
    except Exception as e:  # noqa: BLE001
        logger.error("connect_group: кнопка %s у %s: %s", action, chat_id, e, exc_info=True)
