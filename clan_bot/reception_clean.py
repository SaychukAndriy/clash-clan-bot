"""
🧹 Прибрати прийнятого новачка з приймальні (07.10.2026; власник обрав «варіант 2, потім 1»).

Прийнятий — це дві умови разом: людина прив'язана до гравця, який ЗАРАЗ у клані в грі, і вона в основному
чаті цього клану. Тоді в приймальні їй робити нічого: бот прибирає її звідти разом з усією історією і своїми
повідомленнями їй (привітання про клани, картка новачка).

Як саме. Бан і одразу розбан (людина зможе повернутись). **`revoke_messages` повідомлень людини НЕ видаляє**
(24.11.2026, скрін власника: «вилучає Валер4ік», а його «Обіцяю грати активно» лишились) — у супергрупі він лише
забирає в неї доступ до історії. Тому бот сам запам'ятовує номери її повідомлень у приймальні (`umsgs`, 48 год —
старші Telegram ботам видаляти не дає) і видаляє їх пачкою (`delete_messages`), разом зі своїми їй і службовим
рядком «бот вилучає …» (handlers_messages). Соруків і адмінів не чіпаємо.

Режими — перемикач клану `reception_auto_clean` (Налаштування → Приймальня):
- вимкнено (типово, «варіант 2») — у чат соруків «🧹 Прибрати / ✖️ Лишити», без натискання нічого не робимо;
- увімкнено («варіант 1») — прибирає одразу й пише в чат соруків, що зробив.

Коли перевіряємо: людина зайшла в основний чат клану (`on_main_join`) і раз на 30 хв по всіх, кого бот бачив у
приймальні (`run_cycle`), — так ловимо й тих, кого спершу додали в чат, а в гру потім. Хто вже питаний і кого
«лишили» — повторно не питаємо. Стан — `db["reception_clean"]`: seen / msgs / asked.
"""
import html
import threading
import time

from .logging_config import module_logger

logger = module_logger(__name__)

KEY = "reception_clean"
CB = "rcl_"
SETTING = "reception_auto_clean"
SEEN_KEEP_DAYS = 30
MSG_KEEP_SEC = 48 * 3600
IN_CHAT = ("member", "administrator", "creator", "restricted")
_lock = threading.Lock()


def state(db):
    st = db.get(KEY)
    if not isinstance(st, dict):
        st = db[KEY] = {}
    for k in ("seen", "msgs", "asked", "umsgs"):
        st.setdefault(k, {})
    return st


def reception_chats(db):
    """{чат приймальні (str): [теги кланів]} — спільна приймальня належить кільком кланам."""
    from . import reception

    out = {}
    for tag, conf in (db.get("clans") or {}).items():
        ch = reception.reception_chat(conf or {})
        if ch:
            out.setdefault(str(ch), []).append(str(tag).lstrip("#").upper())
    return out


USER_MSGS_KEEP = 100


def note_seen(db, chat_id, uid, now=None, msg_id=None):
    """
    Людину бачили в приймальні (зайшла або написала). Лише в пам'ять: запише найближчий save_db.
    msg_id — її повідомлення: запам'ятовуємо (48 год, до USER_MSGS_KEEP), щоб прибрати разом із нею.
    """
    if str(chat_id) not in reception_chats(db) or not uid:
        return
    now = int(now or time.time())
    st = state(db)
    st["seen"].setdefault(str(chat_id), {})[str(uid)] = now
    if msg_id:
        rows = st["umsgs"].setdefault(str(chat_id), {}).setdefault(str(uid), [])
        rows[:] = [r for r in rows if now - int(r[1]) < MSG_KEEP_SEC][-(USER_MSGS_KEEP - 1):] + [[int(msg_id), now]]


def _delete_ids(bot, chat_id, ids):
    """Видалити повідомлення пачками по 100 (Bot API deleteMessages); не вийшло пачкою — поштучно. Скільки видалено."""
    ids = sorted({int(i) for i in ids})
    n = 0
    for i in range(0, len(ids), 100):
        part = ids[i:i + 100]
        try:
            bot.delete_messages(int(chat_id), part)
            n += len(part)
            continue
        except Exception:  # noqa: BLE001 — старі (>48 год) або вже видалені валять пачку — пробуємо по одному
            pass
        for mid in part:
            try:
                bot.delete_message(int(chat_id), mid)
                n += 1
            except Exception:  # noqa: BLE001
                pass
    return n


def remember_msg(db, chat_id, uid, msg_id, now=None):
    """Повідомлення бота цій людині в приймальні — щоб прибрати його разом із нею (лише 48 год)."""
    if not (msg_id and uid) or str(chat_id) not in reception_chats(db):
        return
    rows = state(db)["msgs"].setdefault(str(chat_id), {}).setdefault(str(uid), [])
    now = int(now or time.time())
    rows[:] = [r for r in rows if now - int(r[1]) < MSG_KEEP_SEC][-10:] + [[int(msg_id), now]]


def accepted(db, uid, rec_chat):
    """[(тег клану, гравець)] — акаунти людини, що зараз у клані, чия приймальня — `rec_chat`."""
    clans = reception_chats(db).get(str(rec_chat)) or []
    out = []
    for tag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan") or str(p.get("telegram_user_id") or "") != str(uid):
            continue
        ct = str(p.get("clan_tag") or "").lstrip("#").upper()
        if ct in clans:
            out.append((ct, dict(p, tag=tag)))
    return out


def _status(bot, chat_id, uid):
    try:
        return bot.get_chat_member(int(chat_id), int(uid)).status
    except Exception:  # noqa: BLE001 — не знаємо — вважаємо, що не в чаті
        return None


def _is_staff(db, uid, chats):
    from . import roles
    from .config_runtime import OWNER_ID
    from .config_runtime import is_bot_owner

    if is_bot_owner(uid):
        return True
    return any(roles.has_role(db, int(uid), int(c)) for c in chats if c)


def decide(db, uid, rec_chat, status_fn, now=None):
    """
    Що робити з людиною: None (нічого) або (тег клану, гравець). Мережа — через `status_fn(chat, uid)`.
    Перевірки: не питали/не лишали; прийнята в клан; є в чаті клану; досі в приймальні й не адмін; не сорук.
    """
    st = state(db)
    key = f"{rec_chat}|{uid}"
    if (st["asked"].get(key) or {}).get("status") in ("asked", "kept", "done"):
        return None
    acc = accepted(db, uid, rec_chat)
    if not acc:
        return None
    # Спершу — чи людина досі в приймальні: хто вийшов, того більше не перевіряємо (і не питаємо Telegram щоразу).
    rs = status_fn(rec_chat, uid)
    if rs not in ("member", "restricted"):
        if rs in ("left", "kicked"):
            (st["seen"].get(str(rec_chat)) or {}).pop(str(uid), None)
        return None
    for ct, p in acc:
        main = ((db.get("clans") or {}).get(ct) or {}).get("main_chat_id")
        if not main or status_fn(main, uid) not in IN_CHAT:
            continue
        if _is_staff(db, uid, [rec_chat, main]):
            return None
        return ct, p
    return None


def clean(bot, db, rec_chat, uid):
    """Прибрати людину з приймальні з історією (бан + розбан) і повідомлення бота їй. (прибрали?, видалено)"""
    banned = False
    try:
        me = bot.get_chat_member(int(rec_chat), bot.get_me().id)
        if getattr(me, "can_restrict_members", False):
            bot.ban_chat_member(int(rec_chat), int(uid), revoke_messages=True)
            bot.unban_chat_member(int(rec_chat), int(uid), only_if_banned=True)
            banned = True
    except Exception as e:  # noqa: BLE001
        logger.warning("reception_clean: бан %s у %s: %s", uid, rec_chat, e)
    st = state(db)
    # Застарілі (>48 год) Telegram просто не видалить — пробуємо всі збережені, відсіву за часом тут не треба.
    ids = [m for m, _ts in (st["msgs"].get(str(rec_chat)) or {}).pop(str(uid), [])]
    own = [m for m, _ts in (st["umsgs"].get(str(rec_chat)) or {}).pop(str(uid), [])]
    deleted = _delete_ids(bot, rec_chat, ids + own)
    (st["seen"].get(str(rec_chat)) or {}).pop(str(uid), None)
    return banned, deleted


def _who(p, uid):
    name = html.escape(str(p.get("name") or p.get("tag") or uid))
    return f'<a href="tg://user?id={int(uid)}">{name}</a> (#{html.escape(str(p.get("tag") or ""))})'


def _keyboard(rec_chat, uid):
    from telebot import types

    kid = f"{str(rec_chat).lstrip('-')}_{uid}"
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("🧹 Прибрати", callback_data=f"{CB}ok_{kid}"),
           types.InlineKeyboardButton("✖️ Лишити", callback_data=f"{CB}no_{kid}"))
    return kb


def handle_one(bot, db, rec_chat, uid, now=None):
    """Перевірити людину й діяти за режимом клану. True — щось зробили (спитали або прибрали)."""
    from .clan_api import setting_enabled
    from .weekly_misses_post import staff_chat

    hit = decide(db, uid, rec_chat, lambda c, u: _status(bot, c, u), now)
    if not hit:
        return False
    ct, p = hit
    conf = (db.get("clans") or {}).get(ct) or {}
    clan = html.escape(conf.get("name") or ct)
    staff = staff_chat(conf) or conf.get("main_chat_id")
    key = f"{rec_chat}|{uid}"
    st = state(db)
    if setting_enabled(conf, SETTING):
        banned, deleted = clean(bot, db, rec_chat, uid)
        st["asked"][key] = {"status": "done", "ts": int(time.time()), "clan": ct}
        text = (f"🧹 {_who(p, uid)} — у клані {clan} у грі й у чаті клану, тож прибрав із приймальні"
                + (" разом з його повідомленнями." if banned else " (права банити немає — лише свої повідомлення).")
                + (f" Повідомлень прибрано: {deleted}." if deleted else ""))
        try:
            if staff:
                bot.send_message(int(staff), text, parse_mode="HTML", disable_web_page_preview=True)
        except Exception as e:  # noqa: BLE001
            logger.info("reception_clean: звіт у %s: %s", staff, e)
        return True
    if not staff:
        return False
    try:
        bot.send_message(int(staff), (f"🧹 <b>Прийнятий новачок досі в приймальні</b>\n{_who(p, uid)} уже в клані "
                                      f"{clan} у грі й у чаті клану.\nПрибрати з приймальні разом з його повідомленнями "
                                      "й привітанням бота?"),
                         parse_mode="HTML", reply_markup=_keyboard(rec_chat, uid), disable_web_page_preview=True)
        st["asked"][key] = {"status": "asked", "ts": int(time.time()), "clan": ct}
        return True
    except Exception as e:  # noqa: BLE001
        logger.info("reception_clean: питання в %s: %s", staff, e)
        return False


def on_main_join(bot, db, save_db, user_ids):
    """Хтось зайшов в основний чат клану — перевірити його в усіх приймальнях (окремим потоком)."""
    def _work():
        with _lock:
            did = False
            for rec in reception_chats(db):
                for uid in user_ids:
                    did = handle_one(bot, db, rec, uid) or did
            if did:
                save_db(db)

    threading.Thread(target=_work, name="reception_clean", daemon=True).start()


def run_cycle(bot, db, save_db, now=None):
    """Раз на 30 хв: усі, кого бот бачив у приймальнях за 30 днів. Повертає, скількох обробили."""
    now = int(now or time.time())
    n = 0
    with _lock:
        st = state(db)
        if not st.get("seeded"):
            # Засів один раз: Telegram не дає боту список учасників, тож тих, хто ВЖЕ сидить у приймальні, бот
            # бачив би, лише коли напишуть. Беремо прив'язаних гравців кланів цієї приймальні — decide() сам
            # перевірить, чи вони там.
            for rec, clans in reception_chats(db).items():
                for p in (db.get("players") or {}).values():
                    uid = (p or {}).get("telegram_user_id")
                    if uid and p.get("in_clan") and str(p.get("clan_tag") or "").lstrip("#").upper() in clans:
                        st["seen"].setdefault(rec, {}).setdefault(str(uid), now)
            st["seeded"] = now
        for rec, seen in list(st["seen"].items()):
            for uid, ts in list(seen.items()):
                if now - int(ts) > SEEN_KEEP_DAYS * 86400:
                    seen.pop(uid, None)
                    continue
                if handle_one(bot, db, rec, int(uid), now):
                    n += 1
        save_db(db)
    return n


def on_callback(bot, db, save_db, call, is_admin_fn):
    """«🧹 Прибрати» / «✖️ Лишити» — лише сорук того чату, куди прийшло питання."""
    data = (call.data or "")[len(CB):]
    action, _, kid = data.partition("_")
    rec_raw, _, uid = kid.rpartition("_")
    if not (rec_raw and uid.isdigit()):
        bot.answer_callback_query(call.id)
        return
    rec = "-" + rec_raw
    if not is_admin_fn(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Лише соруки.", show_alert=True)
        return
    st = state(db)
    key = f"{rec}|{uid}"
    if (st["asked"].get(key) or {}).get("status") != "asked":
        bot.answer_callback_query(call.id, "Уже вирішено.")
        return
    who = html.escape(call.from_user.first_name or "сорук")
    if action == "ok":
        banned, deleted = clean(bot, db, rec, int(uid))
        st["asked"][key]["status"] = "done"
        res = (f"\n\n✅ Прибрано ({who})" + ("" if banned else " — права банити немає, прибрано лише повідомлення бота")
               + (f", повідомлень прибрано: {deleted}" if deleted else "") + ".")
        bot.answer_callback_query(call.id, "Прибрано")
    else:
        st["asked"][key]["status"] = "kept"
        res = f"\n\n✖️ Лишили в приймальні ({who})."
        bot.answer_callback_query(call.id, "Лишаємо")
    save_db(db)
    try:
        bot.edit_message_text((call.message.html_text or call.message.text or "") + res, call.message.chat.id,
                              call.message.message_id, parse_mode="HTML", disable_web_page_preview=True)
    except Exception as e:  # noqa: BLE001
        logger.debug("reception_clean: правка питання: %s", e)
