"""
Telegram-частина прив'язки відповіддю (правила — `link_reply.py`, опис там же).

Кнопки: `lk_ok_<id>` / `lk_no_<id>` — підтвердити / відхилити підозрілу прив'язку (гравець або
сорук); `lk_undo_<id>` — скасувати щойно зроблене (сорук, 10 хв); `lk_ul_<id>_<ТЕГ|ALL>` — який
акаунт відв'язати, коли їх кілька (сорук).
"""
import html
import io
import os

from telebot import types

from . import link_reply as lr
from .config_runtime import bot
from .i18n import tr
from .logging_config import module_logger
from .templates_db import db, save_db
from .button_style import DANGER, PRIMARY, SUCCESS, styled

logger = module_logger(__name__)


def _conf_lang(chat_id):
    from .clan_api import get_clan_config_by_chat

    conf = get_clan_config_by_chat(chat_id) or {}
    return conf, conf.get("language") or "uk"


def _is_staff(uid, chat_id):
    from .clan_api import is_admin

    return bool(is_admin(uid, chat_id))


def _temp(chat_id, text):
    from .clan_api import send_temp_message
    from .config_runtime import SYS_MSG_DELAY

    send_temp_message(chat_id, text, delay=SYS_MSG_DELAY, parse_mode="HTML")


def _audit(conf, chat_id, text):
    """Рядок у чат соруків — якщо він є й це не той самий чат."""
    log = (conf or {}).get("log_chat_id")
    if not log or str(log) == str(chat_id):
        return
    try:
        bot.send_message(int(log), text, parse_mode="HTML", disable_web_page_preview=True)
    except Exception as e:  # noqa: BLE001
        logger.info("link_reply: журнал у %s не пішов: %s", log, e)


def _kb(*rows):
    kb = types.InlineKeyboardMarkup()
    for row in rows:
        kb.row(*row)
    return kb


def _btn(text, data, style=None):
    return styled(types.InlineKeyboardButton(text, callback_data=data), style)


def _profile_row(conf, tag, lang, *rest):
    """Ряд кнопок: «👤 Профіль» гравця в застосунку ПЕРШОЮ (02.10.2026), далі — решта (напр. «↩️ Скасувати»)."""
    from .handlers_commands import build_miniapp_button

    chat = (conf or {}).get("main_chat_id")
    prof = build_miniapp_button(chat, lang, label=tr(lang, "👤 Профіль", "👤 Profile"), private=False,
                                tab="profile", player=tag) if chat and tag else None
    return ([prof] if prof else []) + list(rest)


def _user_who(u):
    return lr.who(u.id, getattr(u, "username", None), getattr(u, "first_name", None))


# --- слово в чаті ------------------------------------------------------------------------------------

def handle(message, kind, tag=None):
    """«лінк» / «анлінк» у відповідь (або `/link #ТЕГ` у відповідь — `tag` уже відомий)."""
    chat_id = message.chat.id
    conf, lang = _conf_lang(chat_id)
    reply = message.reply_to_message
    target = getattr(reply, "from_user", None) if reply else None
    if not conf or not target:
        return _temp(chat_id, tr(lang, "Відповідай цим словом на повідомлення гравця.",
                                 "Reply with this word to the player's message."))
    if getattr(target, "is_bot", False):
        return _temp(chat_id, tr(lang, "❌ Не можна прив'язати бота.", "❌ Cannot link a bot."))
    if kind == "unlink":
        return _unlink(message, conf, lang, target)
    tag = lr._norm(tag) if tag else lr.tag_from_text((reply.text or reply.caption or ""))
    if not tag:
        return _temp(chat_id, tr(
            lang, "Не бачу тега в тому повідомленні. Попроси гравця надіслати тег (#…) або відповідай "
                  "<code>/link #ТЕГ</code>.",
            "I see no tag in that message. Ask the player to send their tag (#…) or reply with "
            "<code>/link #TAG</code>."))
    return _link(message, conf, lang, target, tag)


def _link(message, conf, lang, target, tag):
    chat_id, by = message.chat.id, message.from_user
    kind, det = lr.plan_link(db, conf.get("tag"), tag, target.id)
    name = html.escape(conf.get("name") or "")
    label = lr.player_label(db, tag)
    if kind == "not_roster":
        return _temp(chat_id, tr(lang, f"❌ <code>#{tag}</code> немає в складі клану <b>{name}</b>.",
                                 f"❌ <code>#{tag}</code> is not on the <b>{name}</b> roster."))
    if kind == "same":
        return _temp(chat_id, tr(lang, f"ℹ️ {label} уже прив'язаний до {_user_who(target)}.",
                                 f"ℹ️ {label} is already linked to {_user_who(target)}."))
    if kind == "ok":
        prev = lr.apply_link(db, tag, target.id, getattr(target, "username", None))
        pid = lr.pending_put(db, {"kind": "undo", "tag": tag, "prev": prev, "chat": chat_id, "by": by.id})
        save_db(db)
        logger.info("link_reply: %s → %s (сорук %s)", tag, target.id, by.id)
        bot.send_message(chat_id, tr(lang, f"✅ Прив'язано: {label} → {_user_who(target)}",
                                     f"✅ Linked: {label} → {_user_who(target)}"),
                         parse_mode="HTML",
                         reply_markup=_kb(_profile_row(conf, tag, lang,
                                                       _btn(tr(lang, "↩️ Скасувати", "↩️ Undo"), f"lk_undo_{pid}"))))
        _audit(conf, chat_id, tr(lang, f"🔗 {_user_who(by)} прив'язав(ла) {label} → {_user_who(target)}",
                                 f"🔗 {_user_who(by)} linked {label} → {_user_who(target)}"))
        return None
    # Підозріле — лише з підтвердженням.
    if kind == "conflict":
        old = lr.who(det["old_uid"], (det.get("old_tg") or "").lstrip("@") or None)
        why = tr(lang, f"⚠️ {label} уже прив'язаний до {old}. Замінити на {_user_who(target)}?",
                 f"⚠️ {label} is already linked to {old}. Replace with {_user_who(target)}?")
    else:
        others = ", ".join(f"<code>#{t}</code>" for t in det["others"])
        why = tr(lang, f"⚠️ У {_user_who(target)} уже є акаунт {others}. Додати ще {label}?",
                 f"⚠️ {_user_who(target)} already has {others}. Add {label} too?")
    pid = lr.pending_put(db, {"kind": "confirm", "tag": tag, "uid": target.id,
                              "username": getattr(target, "username", None),
                              "name": getattr(target, "first_name", None), "chat": chat_id, "by": by.id})
    save_db(db)
    bot.send_message(chat_id, why + "\n" + tr(lang, "Підтвердити може сам гравець або сорук.",
                                              "The player or a co-leader can confirm."),
                     parse_mode="HTML",
                     reply_markup=_kb([_btn(tr(lang, "✅ Підтвердити", "✅ Confirm"), f"lk_ok_{pid}", SUCCESS),
                                       _btn(tr(lang, "✖️ Ні", "✖️ No"), f"lk_no_{pid}")]))
    return None


def _unlink(message, conf, lang, target):
    chat_id, by = message.chat.id, message.from_user
    accs = lr.accounts_of(db, target.id, conf.get("tag"))
    if not accs:
        return _temp(chat_id, tr(lang, f"ℹ️ {_user_who(target)} не прив'язаний у цьому клані.",
                                 f"ℹ️ {_user_who(target)} is not linked in this clan."))
    if len(accs) == 1:
        tag = accs[0][0]
        label = lr.player_label(db, tag)
        prev = lr.apply_unlink(db, tag)
        pid = lr.pending_put(db, {"kind": "undo", "tag": tag, "prev": prev, "chat": chat_id, "by": by.id})
        save_db(db)
        bot.send_message(chat_id, tr(lang, f"✅ Відв'язано: {label} від {_user_who(target)}",
                                     f"✅ Unlinked: {label} from {_user_who(target)}"),
                         parse_mode="HTML",
                         reply_markup=_kb([_btn(tr(lang, "↩️ Скасувати", "↩️ Undo"), f"lk_undo_{pid}")]))
        _audit(conf, chat_id, tr(lang, f"⛓ {_user_who(by)} відв'язав(ла) {label} від {_user_who(target)}",
                                 f"⛓ {_user_who(by)} unlinked {label} from {_user_who(target)}"))
        return None
    tags = [t for t, _p in accs]
    pid = lr.pending_put(db, {"kind": "unlink_pick", "uid": target.id, "tags": tags, "chat": chat_id,
                              "by": by.id, "username": getattr(target, "username", None)})
    save_db(db)
    # Кожна кнопка тут відв'язує — тому червоні.
    rows = [[_btn(f"{(p.get('name') or '?')[:24]} #{t}", f"lk_ul_{pid}_{t}", DANGER)] for t, p in accs]
    rows.append([_btn(tr(lang, "Усі", "All"), f"lk_ul_{pid}_ALL", DANGER)])
    bot.send_message(chat_id, tr(lang, f"У {_user_who(target)} кілька акаунтів. Який відв'язати?",
                                 f"{_user_who(target)} has several accounts. Which one to unlink?"),
                     parse_mode="HTML", reply_markup=_kb(*rows))
    return None


# --- кнопки ------------------------------------------------------------------------------------------

def _answer(call, text=None, alert=False):
    try:
        bot.answer_callback_query(call.id, text, show_alert=alert)
    except Exception:  # noqa: BLE001
        pass


# Знімки для приватної розмови (29.09.2026): тег у профілі гри — жовтою рамкою, нік розмито
# (scripts/annotate_shots.py). Файл лежить у гайдах; file_id Telegram пам'ятаємо, щоб не вантажити щоразу.
GUIDE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "miniapp", "static", "guide")
TAG_SHOT = "tg-game-playertag.jpg"
_photo_ids = {}


def _send_photo(uid, photo, caption, markup=None, key=None):
    """Фото з підписом; не вийшло (немає файла, Telegram відмовив) — той самий текст без фото."""
    try:
        src = _photo_ids.get(key) if key else None
        if src is None:
            if isinstance(photo, (bytes, bytearray)):
                src = io.BytesIO(photo)
            else:
                with open(photo, "rb") as fh:
                    src = io.BytesIO(fh.read())
        msg = bot.send_photo(uid, src, caption=caption, parse_mode="HTML", reply_markup=markup)
        if key and getattr(msg, "photo", None):
            _photo_ids[key] = msg.photo[-1].file_id
        return msg
    except Exception as e:  # noqa: BLE001 — картинка прикраса, текст головне
        logger.info("link_reply: фото не пішло (%s): %s", key or "png", e)
        return bot.send_message(uid, caption, parse_mode="HTML", reply_markup=markup)


def _edit(call, text):
    try:
        if getattr(call.message, "photo", None):
            # Картка «Це твій акаунт?» тепер фото — у фото редагується підпис, а не текст.
            bot.edit_message_caption(text, call.message.chat.id, call.message.message_id, parse_mode="HTML")
            return
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logger.debug("link_reply: редагування: %s", e)


def _tell_self_result(rec, label, linked):
    """
    Сорук вирішив заявку «🎮 Це я» — кажемо гравцеві. Доти він чув лише «заявку надіслано» і далі
    тишу. Прив'язали — одразу й пропозиція нагадувань, як після миттєвої самоприв'язки.
    """
    from .clan_api import get_private_chat_ui_lang

    uid = int(rec["uid"])
    lang = get_private_chat_ui_lang(uid, None)
    text = (tr(lang, f"✅ Сорук підтвердив: {label} прив'язано до твого Telegram.",
               f"✅ A co-leader confirmed: {label} is linked to your Telegram.") if linked else
            tr(lang, f"✖️ Сорук не підтвердив прив'язку {label}. Якщо це помилка — напиши соруку в чаті клану.",
               f"✖️ A co-leader declined linking {label}. If that is a mistake, message a co-leader in the clan chat."))
    try:
        bot.send_message(uid, text, parse_mode="HTML")
    except Exception as e:  # noqa: BLE001 — гравець міг заблокувати бота; рішення вже прийняте
        logger.info("self_link: %s не сказали про рішення сорука: %s", uid, e)
        return
    if linked:
        send_after_link_offers(uid, lang)


@bot.callback_query_handler(func=lambda c: str(c.data or "").startswith("lk_"))
def callback(call):
    chat_id, u = call.message.chat.id, call.from_user
    conf, lang = _conf_lang(chat_id)
    parts = str(call.data).split("_", 3)
    action, pid = parts[1], parts[2] if len(parts) > 2 else ""
    staff = _is_staff(u.id, chat_id)
    if action in ("ok", "no"):
        rec = lr.pending_get(db, pid, lr.CONFIRM_TTL_SEC)
        if not rec or rec.get("kind") != "confirm":
            return _answer(call, tr(lang, "Заявка вже неактуальна.", "This request has expired."), True)
        if not lr.may_confirm(rec, u.id, staff):
            return _answer(call, tr(lang, "Підтвердити може лише сам гравець або сорук.",
                                    "Only the player or a co-leader can confirm."), True)
        lr.pending_pop(db, pid)
        label = lr.player_label(db, rec["tag"])
        target = lr.who(rec["uid"], rec.get("username"), rec.get("name"))
        if action == "no":
            save_db(db)
            _answer(call)
            if rec.get("self"):
                _tell_self_result(rec, label, False)
            return _edit(call, tr(lang, f"✖️ Не прив'язано: {label} ({_user_who(u)})",
                                  f"✖️ Not linked: {label} ({_user_who(u)})"))
        if not lr.roster_tag(db, conf.get("tag"), rec["tag"]):
            save_db(db)
            _answer(call)
            return _edit(call, tr(lang, f"❌ {label} уже не в складі клану.", f"❌ {label} is no longer on the roster."))
        prev = lr.apply_link(db, rec["tag"], rec["uid"], rec.get("username"))
        save_db(db)
        logger.info("link_reply: підтверджено %s → %s (натиснув %s, попередньо %s)", rec["tag"], rec["uid"], u.id,
                    prev.get("uid"))
        _answer(call)
        _edit(call, tr(lang, f"✅ Прив'язано: {label} → {target} (підтвердив(ла) {_user_who(u)})",
                       f"✅ Linked: {label} → {target} (confirmed by {_user_who(u)})"))
        if rec.get("self"):
            _tell_self_result(rec, label, True)
        return _audit(conf, chat_id, tr(lang, f"🔗 Прив'язано {label} → {target}, підтвердив(ла) {_user_who(u)}",
                                        f"🔗 Linked {label} → {target}, confirmed by {_user_who(u)}"))
    if not staff:
        return _answer(call, tr(lang, "Лише для соруків.", "Co-leaders only."), True)
    if action == "undo":
        rec = lr.pending_get(db, pid, lr.UNDO_TTL_SEC)
        if not rec or rec.get("kind") != "undo":
            return _answer(call, tr(lang, "Скасувати вже не можна — минуло 10 хв.",
                                    "Too late to undo — 10 minutes have passed."), True)
        lr.pending_pop(db, pid)
        lr.restore(db, rec["tag"], rec["prev"])
        save_db(db)
        label = lr.player_label(db, rec["tag"])
        _answer(call)
        _edit(call, tr(lang, f"↩️ Скасовано ({label}) — {_user_who(u)}", f"↩️ Undone ({label}) — {_user_who(u)}"))
        return _audit(conf, chat_id, tr(lang, f"↩️ {_user_who(u)} скасував(ла) зміну прив'язки {label}",
                                        f"↩️ {_user_who(u)} undid the link change for {label}"))
    if action == "ul":
        rec = lr.pending_get(db, pid, lr.CONFIRM_TTL_SEC)
        which = parts[3] if len(parts) > 3 else ""
        if not rec or rec.get("kind") != "unlink_pick":
            return _answer(call, tr(lang, "Заявка вже неактуальна.", "This request has expired."), True)
        tags = rec["tags"] if which == "ALL" else [t for t in rec["tags"] if t == which]
        done = []
        for t in tags:
            p = (db.get("players") or {}).get(t) or {}
            if str(p.get("telegram_user_id") or "") == str(rec["uid"]):
                lr.apply_unlink(db, t)
                done.append(lr.player_label(db, t))
        lr.pending_pop(db, pid)
        save_db(db)
        target = lr.who(rec["uid"], rec.get("username"))
        _answer(call)
        _edit(call, tr(lang, f"✅ Відв'язано від {target}: " + (", ".join(done) or "—"),
                       f"✅ Unlinked from {target}: " + (", ".join(done) or "—")))
        return _audit(conf, chat_id, tr(lang, f"⛓ {_user_who(u)} відв'язав(ла) від {target}: " + ", ".join(done),
                                        f"⛓ {_user_who(u)} unlinked from {target}: " + ", ".join(done)))
    return _answer(call)


def self_unlink_notice(conf, uid, tag, username=None):
    """Гравець сам відв'язав акаунт у застосунку — рядок у чат соруків."""
    lang = (conf or {}).get("language") or "uk"
    label = lr.player_label(db, tag)
    target = lr.who(uid, username)
    _audit(conf, None, tr(lang, f"⛓ {target} сам(а) відв'язав(ла) {label} у застосунку",
                          f"⛓ {target} unlinked {label} themselves in the app"))


# --- «Це я»: гравець прив'язує себе сам (варіант В, 26.09.2026) ---------------------------------------
#
# Вузьке місце бота — не безпека прив'язки, а те, що свіжопідключений клан лишається наполовину
# мертвим, поки лідер вручну не пройде весь склад відповідями «лінк». Тому гравець прив'язується сам,
# але лише в трьох рамках одразу:
#
# 1. він **учасник групи цього клану** в Telegram (перевіряємо в Telegram, не віримо посиланню);
# 2. тег є **у складі саме цього клану** і **ні до кого не прив'язаний** — інакше це не самореєстрація,
#    а відбирання, і йде через сорука (`plan_link` → conflict/extra);
# 3. кожна самоприв'язка падає рядком у чат соруків із «↩️ Скасувати».
#
# Стан розмови — `db["self_link_flow"]`, година: людина натиснула кнопку в чаті й пішла шукати тег.

FLOW = "self_link_flow"
FLOW_TTL_SEC = 3600
JOIN_PREFIX = "join_"


def join_payload(chat_id):
    """Payload для кнопки в чаті клану: t.me/<бот>?start=join_cn100…"""
    from . import connect_clan as cc

    return JOIN_PREFIX + cc.encode_chat(int(chat_id))


ME_PREFIX = "me_"


def me_payload(chat_id, tag):
    """
    «🎮 Це я» під повідомленням про новенького в клані (власник, 20.10.2026): t.me/<бот>?start=me_cn100…_ТЕГ —
    тег уже в посиланні, тож бот одразу показує «Це твій акаунт?», а натиснутий Start відкриває діалог із ботом.
    """
    from . import connect_clan as cc

    return f"{ME_PREFIX}{cc.encode_chat(int(chat_id))}_{lr._norm(tag)}"


def parse_me_payload(payload):
    """(id чату, тег) або None."""
    from . import connect_clan as cc

    text = str(payload or "")
    if not text.startswith(ME_PREFIX):
        return None
    chat_raw, _, tag = text[len(ME_PREFIX):].rpartition("_")
    chat = cc.decode_chat(chat_raw)
    return (chat, lr._norm(tag)) if chat is not None and tag else None


def needs_itsme(dbx, tag):
    """
    Чи кликати гравця «🎮 Це я»: (вид, uid). "link" — бот не знає його Telegram (немає id ані в прив'язці, ані в
    кеші за @ніком); "dm" — знає, але написати не може (не запускав бота чи заблокував); None — усе гаразд.
    """
    p = ((dbx or {}).get("players") or {}).get(lr._norm(tag)) or {}
    uid = p.get("telegram_user_id")
    if not uid:
        uname = str(p.get("tg") or "").strip().lstrip("@").lower()
        uid = ((dbx or {}).get("users_cache") or {}).get(uname) if uname else None
    if not uid:
        return "link", None
    if str(uid) in ((dbx or {}).get("dm_unreachable") or {}):
        return "dm", int(uid)
    return None, int(uid)


def unlinked_count(dbx, clan_tag):
    """(не прив'язаних, усього в клані) — для заклику /itsme."""
    norm = lr._norm(clan_tag)
    tags = [t for t, p in ((dbx or {}).get("players") or {}).items()
            if p and p.get("in_clan") and lr._norm(p.get("clan_tag") or "") == norm]
    return sum(1 for t in tags if needs_itsme(dbx, t)[0] == "link"), len(tags)


def itsme_call(dbx, chat_id, clan_tag, lang, bot_username):
    """
    /itsme (власник, 21.10.2026): заклик до всіх у чаті прив'язати акаунт самостійно — для нового клану з готовим
    чатом чи після хвилі новачків. (текст, кнопки) або (текст, None), якщо посилання на бота немає.
    """
    from telebot import types

    from .button_style import PRIMARY, styled

    left, total = unlinked_count(dbx, clan_tag)
    text = tr(
        lang,
        "🎮 <b>Прив'яжіть свої акаунти до бота</b>\n\n"
        "Тицьни «🎮 Це я», натисни «Start» і надішли свій ігровий тег — бот прив'яже акаунт і:\n"
        "• тегатиме тебе, коли треба зіграти КВ чи поставити захист;\n"
        "• нагадуватиме в приват, якщо захочеш;\n"
        "• покаже твою статистику й аналітику в застосунку.\n\n"
        + (f"Ще не прив'язано: <b>{left}</b> з {total} гравців клану." if total else ""),
        "🎮 <b>Link your accounts to the bot</b>\n\n"
        "Tap “🎮 That's me”, press “Start” and send your player tag — the bot links the account and will:\n"
        "• mention you when it's time to play war or set defense;\n"
        "• remind you privately if you want;\n"
        "• show your stats and analytics in the app.\n\n"
        + (f"Not linked yet: <b>{left}</b> of {total} clan players." if total else ""),
    ).strip()
    if not bot_username:
        return text, None
    kb = types.InlineKeyboardMarkup()
    kb.add(styled(types.InlineKeyboardButton(tr(lang, "🎮 Це я — прив'язати акаунт", "🎮 That's me — link my account"),
                                             url=f"https://t.me/{bot_username}?start={join_payload(chat_id)}"),
                  PRIMARY))
    return text, kb


def parse_join_payload(payload):
    """id чату з payload або None."""
    from . import connect_clan as cc

    text = str(payload or "")
    if not text.startswith(JOIN_PREFIX):
        return None
    return cc.decode_chat(text[len(JOIN_PREFIX):])


def flow_set(uid, chat_id, now=None):
    import time

    now = int(now or time.time())
    store = db.setdefault(FLOW, {})
    for k in [k for k, v in store.items() if now - (v or {}).get("ts", 0) > FLOW_TTL_SEC]:
        store.pop(k, None)
    store[str(uid)] = {"chat": int(chat_id), "ts": now}
    return store[str(uid)]


def flow_get(uid, now=None):
    import time

    rec = (db.get(FLOW) or {}).get(str(uid))
    if not rec or (now or time.time()) - rec.get("ts", 0) > FLOW_TTL_SEC:
        return None
    return rec


def flow_clear(uid):
    (db.get(FLOW) or {}).pop(str(uid), None)


def is_member(chat_id, uid):
    """Чи людина справді в групі клану. Посиланню не віримо: його пересилають."""
    try:
        member = bot.get_chat_member(int(chat_id), int(uid))
    except Exception as e:  # noqa: BLE001
        logger.info("self_link: статус %s у %s не дізнались: %s", uid, chat_id, e)
        return False
    return getattr(member, "status", "") not in ("left", "kicked")


def _notify_staff(conf, text, markup=None):
    """
    Журнал самоприв'язки. На відміну від `_audit`, мовчати не можна НІКОЛИ: це єдиний слід того,
    що людина прив'язалась сама. Немає окремого чату соруків — пишемо в основний.
    """
    where = (conf or {}).get("log_chat_id") or (conf or {}).get("main_chat_id")
    if not where:
        return
    try:
        bot.send_message(int(where), text, parse_mode="HTML", reply_markup=markup,
                         disable_web_page_preview=True)
    except Exception as e:  # noqa: BLE001
        logger.info("self_link: журнал у %s не пішов: %s", where, e)


def _self_link_gate(user, clan_tag, tag):
    """
    Перевірки самоприв'язки без жодних змін у базі: (вид, текст, контекст).

    Вид `go` — перевірки пройдено, `контекст` несе все для рішення. Інакше — остаточна відмова
    (no_clan · not_member · not_roster · same) з текстом людині. Спільні для картки «Це ти?» і для
    самої прив'язки: друга копія перевірок розійшлася б із першою.
    """
    from .clan_api import get_private_chat_ui_lang

    uid = int(user.id)
    lang = get_private_chat_ui_lang(uid, getattr(user, "language_code", None))
    conf = (db.get("clans") or {}).get(lr._norm(clan_tag)) or {}
    chat_id = conf.get("main_chat_id")
    name = html.escape(conf.get("name") or f"#{lr._norm(clan_tag)}")
    if not conf or not chat_id:
        return "no_clan", tr(lang, "Клан не підключений до бота.", "This clan is not connected to the bot."), None
    if not is_member(chat_id, uid):
        return "not_member", tr(
            lang, f"❌ Схоже, тебе немає в чаті клану <b>{name}</b>. Прив'язати акаунт може лише учасник.",
            f"❌ You do not seem to be in the <b>{name}</b> chat. Only a member can link an account."), None

    kind, det = lr.plan_link(db, conf.get("tag"), tag, uid)
    label = lr.player_label(db, tag)
    if kind == "not_roster":
        return "not_roster", tr(
            lang, f"❌ <code>#{lr._norm(tag)}</code> немає в складі клану <b>{name}</b>. "
                  "Перевір тег — у ньому легко сплутати 0 і O.",
            f"❌ <code>#{lr._norm(tag)}</code> is not on the <b>{name}</b> roster. "
            "Check the tag — 0 and O are easy to mix up."), None
    if kind == "same":
        return "same", tr(lang, f"ℹ️ {label} уже прив'язаний до тебе.", f"ℹ️ {label} is already yours."), None
    return "go", None, {"uid": uid, "lang": lang, "conf": conf, "chat_id": chat_id, "name": name,
                        "kind": kind, "det": det, "label": label}


def self_link(user, clan_tag, tag):
    """
    Гравець прив'язує себе сам. Одна точка рішення для чату й для застосунку.

    Віддає (вид, текст людині): ok · confirm · not_member · not_roster · same · no_clan.
    Перевірки — у `_self_link_gate`; тут лише рішення.
    """
    from .dm_reminders import clear_dm_unreachable

    gate, text, ctx = _self_link_gate(user, clan_tag, tag)
    if gate != "go":
        return gate, text
    uid, lang, conf, chat_id = ctx["uid"], ctx["lang"], ctx["conf"], ctx["chat_id"]
    kind, det, label = ctx["kind"], ctx["det"], ctx["label"]
    username = getattr(user, "username", None)
    if kind == "ok":
        prev = lr.apply_link(db, tag, uid, username)
        clear_dm_unreachable(uid)
        pid = lr.pending_put(db, {"kind": "undo", "tag": lr._norm(tag), "prev": prev,
                                  "chat": int(chat_id), "by": uid})
        save_db(db)
        logger.info("self_link: %s → %s (сам, клан %s)", lr._norm(tag), uid, conf.get("tag"))
        clang = conf.get("language") or "uk"
        _notify_staff(conf, tr(clang, f"🔗 {_user_who(user)} прив'язав(ла) себе: {label}",
                               f"🔗 {_user_who(user)} self-linked: {label}"),
                      _kb(_profile_row(conf, lr._norm(tag), clang,
                                       _btn(tr(clang, "↩️ Скасувати", "↩️ Undo"), f"lk_undo_{pid}"))))
        # Не «тепер бот нагадуватиме»: особисті нагадування типово вимкнені — їх пропонує наступне
        # повідомлення (`send_reminders_offer`). Обіцянка тут була неправдою (27.09.2026).
        return "ok", tr(
            lang, f"✅ Готово: {label} прив'язано до твого Telegram.",
            f"✅ Done: {label} is linked to your Telegram.")

    # Спірне — лише через сорука: тег публічний, і «підтверди сам» означало б «забери чужий акаунт».
    clang = conf.get("language") or "uk"
    if kind == "conflict":
        old = lr.who(det["old_uid"], (det.get("old_tg") or "").lstrip("@") or None)
        why = tr(clang, f"⚠️ {_user_who(user)} каже, що {label} — його акаунт, але той прив'язаний до {old}.",
                 f"⚠️ {_user_who(user)} claims {label}, but it is linked to {old}.")
    else:
        others = ", ".join(f"<code>#{t}</code>" for t in det["others"])
        why = tr(clang, f"⚠️ {_user_who(user)} просить додати {label}, а в нього вже є {others}.",
                 f"⚠️ {_user_who(user)} asks to add {label} and already has {others}.")
    pid = lr.pending_put(db, {"kind": "confirm", "tag": lr._norm(tag), "uid": uid, "username": username,
                              "name": getattr(user, "first_name", None), "chat": int(chat_id),
                              "by": uid, "self": True})
    save_db(db)
    _notify_staff(conf, why + "\n" + tr(clang, "Вирішує сорук.", "A co-leader decides."),
                  _kb([_btn(tr(clang, "✅ Прив'язати", "✅ Link"), f"lk_ok_{pid}", SUCCESS),
                       _btn(tr(clang, "✖️ Ні", "✖️ No"), f"lk_no_{pid}")]))
    return "confirm", tr(
        lang, f"⏳ Заявку надіслано сорукам: {label}.\nЦей тег уже за кимось закріплений, тож "
              "вирішує керівництво клану — щоб ніхто не забрав чужий акаунт.",
        f"⏳ Request sent to the co-leaders: {label}.\nThis tag is already taken, so the clan staff "
        "decides — nobody may grab someone else's account.")


def start_self_link(user, chat_id, tag=None):
    """Прийшов по кнопці «Це я» з чату клану: просимо тег у приваті (або тег уже в посиланні — одразу картка)."""
    from . import connect_clan as cc
    from .clan_api import get_private_chat_ui_lang

    uid = int(user.id)
    lang = get_private_chat_ui_lang(uid, getattr(user, "language_code", None))
    clan_tag = cc.clan_of_chat(db, chat_id)
    conf = (db.get("clans") or {}).get(lr._norm(clan_tag or "")) or {}
    if not conf:
        bot.send_message(uid, tr(lang, "Цей чат ще не підключений до клану.",
                                 "That chat is not connected to a clan yet."))
        return
    name = html.escape(conf.get("name") or "")
    mine = lr.accounts_of(db, uid, conf.get("tag"))
    if mine:
        flow_clear(uid)
        save_db(db)
        have = ", ".join(lr.player_label(db, t) for t, _p in mine)
        bot.send_message(uid, tr(
            lang, f"✅ Твій акаунт у клані <b>{name}</b> уже прив'язаний: {have}.\n\n"
                  "Другий свій акаунт або заміну зроби в застосунку: «Профіль» → нік ▾.",
            f"✅ Your account in <b>{name}</b> is already linked: {have}.\n\n"
            "For a second account or a change use the app: “Profile” → nickname ▾."),
            parse_mode="HTML")
        return
    flow_set(uid, chat_id)
    save_db(db)
    if tag:
        return _offer_card(user, tag)
    # Разом із проханням — картинка, де в грі цей тег (прохання користувача 29.09.2026).
    _send_photo(uid, os.path.join(GUIDE_DIR, TAG_SHOT), tr(
        lang, f"🎮 Прив'язуємо твій акаунт до клану <b>{name}</b>.\n\n"
              "Надішли свій <b>ігровий тег</b>: відкрий профіль у Clash Royale — тег під ніком, "
              "починається з #. Натисни на нього, і гра його скопіює.\n\n"
              "Далі бот покаже акаунт — підтвердиш «✅ Так, це я», і одразу зможеш налаштувати "
              "нагадування про КВ.",
        f"🎮 Linking your account to <b>{name}</b>.\n\n"
        "Send your <b>player tag</b>: open your profile in Clash Royale — the tag is under your name "
        "and starts with #. Tap it and the game copies it.\n\n"
        "Then the bot shows the account — confirm with “✅ Yes, that's me”, and you can set up war "
        "reminders right away."), key=TAG_SHOT)


def awaiting_self_tag(message):
    """Приват, людина щойно натиснула «Це я» і ще не надіслала тег."""
    if message.chat.type != "private" or (message.text or "").startswith("/"):
        return False
    return bool(flow_get(message.from_user.id))


@bot.message_handler(func=awaiting_self_tag, content_types=["text"])
def on_self_tag(message):
    from . import connect_clan as cc
    from .clan_api import get_private_chat_ui_lang

    uid = message.from_user.id
    rec = flow_get(uid) or {}
    lang = get_private_chat_ui_lang(uid, getattr(message.from_user, "language_code", None))
    tag = cc.parse_tag(message.text)
    if not tag:
        return bot.send_message(uid, tr(
            lang, "Це не схоже на ігровий тег. Приклад: <code>#2PVYGP8R2</code>",
            "That does not look like a player tag. Example: <code>#2PVYGP8R2</code>"), parse_mode="HTML")
    return _offer_card(message.from_user, tag)


def _offer_card(user, tag):
    """Картка «Це твій акаунт?» з «✅ Так, це я» — і для надісланого тегу, і для тегу з посилання «Це я»."""
    from . import connect_clan as cc
    from .clan_api import get_private_chat_ui_lang

    uid = user.id
    rec = flow_get(uid) or {}
    lang = get_private_chat_ui_lang(uid, getattr(user, "language_code", None))
    clan_tag = cc.clan_of_chat(db, rec.get("chat"))
    # Спершу «Це ти?» з карткою акаунта, і лише потім прив'язка (так хоче користувач, 27.09.2026):
    # одна помилка в тегу — і людина тихо прив'язала б чужий вільний акаунт.
    gate, text, ctx = _self_link_gate(user, clan_tag, tag)
    if gate != "go":
        if gate == "same":
            flow_clear(uid)
            save_db(db)
        return bot.send_message(uid, text, parse_mode="HTML")
    rec["tag"] = lr._norm(tag)
    save_db(db)
    kb = _kb([_btn(tr(lang, "✅ Так, це я", "✅ Yes, that's me"), "sl_yes", SUCCESS),
              _btn(tr(lang, "↩️ Інший тег", "↩️ Another tag"), "sl_no")])
    # Картка профілю, як емблема на картці клану (29.09.2026): упізнати свій акаунт з першого погляду.
    png = None
    try:
        from .profile_card import render_for_tag

        png = render_for_tag(lr._norm(tag), lang)
    except Exception as e:  # noqa: BLE001
        logger.info("self_link: картка профілю %s не намалювалась: %s", tag, e)
    if png:
        _send_photo(uid, png, _self_link_card(ctx, tag), kb)
    else:
        bot.send_message(uid, _self_link_card(ctx, tag), parse_mode="HTML", reply_markup=kb)


def _self_link_card(ctx, tag):
    """Картка «Це ти?»: нік, рівень колекції, кубки, роль — щоб людина впізнала свій акаунт."""
    lang = ctx["lang"]
    p = (db.get("players") or {}).get(lr._norm(tag)) or {}
    facts = []
    if p.get("collection_level"):
        facts.append(f"CL {int(p['collection_level'])}")
    if p.get("trophies"):
        facts.append(f"🏆 {int(p['trophies']):,}".replace(",", " "))
    lines = [tr(lang, "🎮 <b>Це твій акаунт?</b>", "🎮 <b>Is this your account?</b>"), "",
             ctx["label"] + (" · " + " · ".join(facts) if facts else ""),
             tr(lang, f"Клан: <b>{ctx['name']}</b>", f"Clan: <b>{ctx['name']}</b>"), ""]
    if ctx["kind"] == "ok":
        lines.append(tr(lang, "Натисни «✅ Так, це я» — і бот прив'яже його до твого Telegram.",
                        "Tap “✅ Yes, that's me” and the bot links it to your Telegram."))
    else:
        lines.append(tr(lang, "Цей тег уже за кимось закріплений або в тебе є інший акаунт — після "
                              "підтвердження рішення прийме сорук.",
                        "This tag is already taken or you have another account — after you confirm, "
                        "a co-leader decides."))
    return "\n".join(lines)


@bot.callback_query_handler(func=lambda c: str(c.data or "") in ("sl_yes", "sl_no"))
def self_link_callback(call):
    from . import connect_clan as cc
    from .clan_api import get_private_chat_ui_lang

    uid = call.from_user.id
    lang = get_private_chat_ui_lang(uid, getattr(call.from_user, "language_code", None))
    rec = flow_get(uid) or {}
    if not rec.get("tag"):
        _answer(call, tr(lang, "Час вийшов — натисни «🎮 Це я» в чаті клану ще раз.",
                         "Timed out — tap “🎮 That's me” in the clan chat again."), True)
        return _edit(call, tr(lang, "⌛️ Час вийшов.", "⌛️ Timed out."))
    if call.data == "sl_no":
        rec.pop("tag", None)
        save_db(db)
        _answer(call)
        return _edit(call, tr(lang, "Гаразд. Надішли свій ігровий тег ще раз — він під ніком у профілі гри.",
                              "OK. Send your player tag again — it is under your name in the game profile."))
    kind, text = self_link(call.from_user, cc.clan_of_chat(db, rec.get("chat")), rec["tag"])
    if kind in ("ok", "confirm", "same"):
        flow_clear(uid)
        save_db(db)
    _answer(call)
    _edit(call, text)
    if kind == "ok":
        send_after_link_offers(uid, lang)


def send_after_link_offers(uid, lang):
    """Після прив'язки: нагадування про КВ, а слідом — тижнева аналітика (обидва — лише якщо ще вимкнені)."""
    send_reminders_offer(uid, lang)
    send_digest_offer(uid, lang)


def send_digest_offer(uid, lang):
    """
    Тижнева аналітика одним дотиком (прохання користувача 29.09.2026): понеділковий «Твій тиждень»
    і середовий «🎯 Твій сет на війну» йдуть за ОДНІЄЮ згодою (weekly_digest), тож і кнопка одна.
    Друга кнопка — «Профіль» у застосунку, де цей самий перемикач. Уже ввімкнено — мовчимо.
    """
    from . import weekly_digest
    from .config_runtime import MINIAPP_URL

    if not weekly_digest.linked_accounts(db, uid):
        return
    # З 08.10.2026 обидва приходять усім прив'язаним (вимикає людина сама) — тож щойно прив'язаному кажемо, що
    # і коли прийде, з кнопкою «🔕». Хто вимикав раніше — як доти, пропозиція «📊 Увімкнути».
    on = weekly_digest.is_enabled(db, uid)
    head = (tr(lang, "📊 <b>Ще одне — тижнева аналітика сюди, в приват</b>\n\n",
               "📊 <b>One more thing — weekly analytics here, in private</b>\n\n") if on else
            tr(lang, "📊 <b>І ще за бажанням — тижнева аналітика</b>\n\n",
               "📊 <b>One more, if you like — weekly analytics</b>\n\n"))
    text = head + tr(lang, "• <b>Понеділок</b> — «📬 Тиждень гравця»: твоя КВ, місце в рейтингу клану, тренд і ціль.\n"
                           "• <b>Середа</b> — «🎯 План на війну»: твій КВ-сет, сети під твою прокачку й найсильніші в меті.\n\n"
                           "Вимкнути — кнопкою «🔕» під повідомленням або в застосунку («Профіль»).",
                     "• <b>Monday</b> — “📬 Player’s week”: your war, clan rank, trend and a goal.\n"
                     "• <b>Wednesday</b> — “🎯 War plan”: your war set, sets for your cards and the strongest meta sets.\n\n"
                     "Turn off with “🔕” under the message or in the app (Profile).")
    rows = [[_btn(tr(lang, "🔕 Вимкнути", "🔕 Turn off"), weekly_digest.CB_OFF)]] if on else \
        [[_btn(tr(lang, "📊 Увімкнути", "📊 Turn on"), "wdg_on", SUCCESS)]]
    if MINIAPP_URL:
        rows.append([types.InlineKeyboardButton(tr(lang, "⚙️ У застосунку", "⚙️ In the app"),
                                                web_app=types.WebAppInfo(f"{MINIAPP_URL}/?tab=profile"))])
    try:
        bot.send_message(uid, text, parse_mode="HTML", reply_markup=_kb(*rows))
    except Exception as e:  # noqa: BLE001 — пропозиція не головне
        logger.info("self_link: пропозицію аналітики %s не надіслано: %s", uid, e)


def send_reminders_offer(uid, lang):
    """
    Одразу після прив'язки — екран нагадувань про КВ (ідея користувача, 27.09.2026): людина щойно
    прийшла сама й налаштована діяти, а «/reminders колись потім» не робить ніхто. Нагадування вже
    працюють — мовчимо. Кнопки ті самі, що в /reminders (`dmp_…`), тож екран живий.
    """
    from .dm_reminders import (DM_KIND_CW, _blockers_lines, build_dm_pref_kind_markup, dm_pref_is_active,
                               dm_prefs_blockers, format_dm_pref_kind_screen, get_dm_prefs)

    prefs = get_dm_prefs(uid)
    if dm_pref_is_active(prefs, DM_KIND_CW):
        return
    lead = [tr(lang, "🔔 <b>Останній крок — нагадування про КВ</b>",
               "🔔 <b>One last step — war reminders</b>"),
            tr(lang, "Бот може писати тобі сюди в бойовий день, якщо ти ще не відіграв усі 4 колоди. "
                     "Відіграв — мовчить. Натисни «🔔 Увімкнути»: години підставляться за розкладом клану, "
                     "а змінити їх можна дотиком по годині. Пізніше це завжди тут: /reminders",
               "The bot can message you here on a battle day if you have not played all 4 decks yet. "
               "Played them — it stays quiet. Tap “🔔 Turn on”: hours come from the clan schedule, and "
               "you can change them by tapping an hour. Later it is always here: /reminders")]
    lead += _blockers_lines(dm_prefs_blockers(uid), lang)
    try:
        bot.send_message(uid, "\n\n".join(lead) + "\n\n" + format_dm_pref_kind_screen(prefs, DM_KIND_CW, lang),
                         parse_mode="HTML", reply_markup=build_dm_pref_kind_markup(prefs, DM_KIND_CW, lang))
    except Exception as e:  # noqa: BLE001 — пропозиція не головне; прив'язка вже зроблена
        logger.info("self_link: пропозицію нагадувань %s не надіслано: %s", uid, e)
