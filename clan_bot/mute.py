"""
🔇 Мут гравця в чаті клану відповіддю (власник, 19.10.2026, варіант 3: «як «лінк» + журнал»).

Сорук відповідає порушнику одним рядком:
- «мут 10хв», «мут 1г», «мут 1д» (також «мут 30 хв», «mute 2h», «мут 3 дні»); голе «мут» — 10 хвилин;
- після тривалості можна причину: «мут 1г спам у чаті»;
- «анмут» / «розмут» / «unmute» — зняти.

Бот забирає право писати до кінця строку (Telegram сам знімає обмеження), пише в чат «🔇 Нік у муті на 1 год
(до 15:40) · причина» з кнопкою «🔊 Зняти» і рядок у чат соруків — хто, кого, на скільки, за що. Слово сорука
прибирає, щоб не смітити.

Межі:
- мутить лише сорук клану (роль у боті), і лише того, у кого роль у боті НИЖЧА за його;
- адмінів групи Telegram мутити не дає взагалі (навіть із мінімальними правами) — бот так і каже;
- боту потрібне право адміна «Обмежувати учасників» (can_restrict_members);
- строк 1 хв … 7 днів: менше 30 с Telegram сприймає як «назавжди», тож нижче хвилини не опускаємось.

Лічильник мутів (власник, 20.10.2026): бот пам'ятає, котрий це мут людини В КЛАНІ (усі чати клану — один лік,
`db["mute_counts"][тег клану][uid]`), і пише «⚠️ Уже 2-й мут цього гравця (попередній — 12.10)». Лік не
скидається з часом (правила без строку давності). Мут, знятий протягом 5 хв («🔊 Зняти» чи «анмут»), вважаємо
помилкою сорука й не рахуємо.
"""
import html
import re
import time

MIN_SEC = 60
MAX_SEC = 7 * 86400
DEFAULT_SEC = 10 * 60
CB_UN = "mute_un_"
CB_LIST = "mute_list"
LIST_DAYS = 14
UNDO_SEC = 5 * 60          # знято за 5 хв — помилка, у лік не йде
KEEP_PER_USER = 30

_MUTE = ("мут", "mute", "замутити", "заглушити")
_UNMUTE = ("анмут", "розмут", "unmute", "розмутити")
_UNITS = (  # (регулярка одиниці, секунд)
    (r"хв|хвилин[аиу]?|min|m|м", 60),
    (r"г|год|годин[аиу]?|h|hr|hour|hours|ч", 3600),
    (r"д|дн|дні|днів|день|d|day|days", 86400),
)


def parse(text):
    """
    («mute», секунд, причина) / («unmute», None, None) / None — якщо повідомлення не команда мута.
    Перше слово мусить бути словом мута; далі — необов'язкові тривалість і причина.
    """
    t = str(text or "").strip()
    if not t:
        return None
    first, _, rest = t.partition(" ")
    w = first.lower().strip(".,!:;")
    if w in _UNMUTE:
        return ("unmute", None, None)
    if w not in _MUTE:
        return None
    rest = rest.strip()
    sec, reason = DEFAULT_SEC, rest
    m = re.match(r"^(\d{1,4})\s*([a-zA-Zа-яіїєґА-ЯІЇЄҐ]+)?\.?\s*(.*)$", rest, re.S)
    if m:
        n, unit, tail = int(m.group(1)), (m.group(2) or "").lower(), m.group(3)
        mult = 60 if not unit else None                 # «мут 30» — хвилини
        for rx, k in _UNITS:
            if unit and re.fullmatch(rx, unit):
                mult = k
                break
        if mult is not None:
            sec, reason = n * mult, tail
    sec = max(MIN_SEC, min(MAX_SEC, sec))
    return ("mute", sec, reason.strip()[:200] or None)


_UNAME = re.compile(r"(?<![\w@])@([A-Za-z0-9_]{4,32})\b")


def _u16_cut(text, offset, length):
    """Вирізати шматок за зміщенням Telegram (UTF-16) — емодзі в тексті інакше зсувають позиції."""
    b = str(text or "").encode("utf-16-le")
    return (b[:offset * 2] + b[(offset + length) * 2:]).decode("utf-16-le")


def mention_target(bot, message, db):
    """
    «мут 1г @нік» без відповіді (власник, 20.10.2026). → (User або None, текст без згадки, @нік якщо не знайшли).

    - людину обрали з підказок Telegram (у неї може й не бути @ніка) — приходить text_mention з id: беремо його;
    - @нік — шукаємо id у пам'яті бота (users_cache: хто писав у чатах з ботом) і в прив'язках гравців.
    Id немає — замутити неможливо: Bot API не вміє перетворити @нік на id. Тоді (None, …, нік).
    """
    text = str(getattr(message, "text", "") or "")
    for e in getattr(message, "entities", None) or []:
        if getattr(e, "type", "") == "text_mention" and getattr(e, "user", None):
            return e.user, _u16_cut(text, e.offset, e.length), None
    m = _UNAME.search(text)
    if not m:
        return None, text, None
    uname = m.group(1)
    rest = (text[:m.start()] + text[m.end():]).replace("  ", " ")
    uid = ((db or {}).get("users_cache") or {}).get(uname.lower())
    if not uid:
        for p in ((db or {}).get("players") or {}).values():
            if p and str(p.get("tg") or "").lstrip("@").lower() == uname.lower() and p.get("telegram_user_id"):
                uid = p["telegram_user_id"]
                break
    if not uid:
        return None, rest, uname
    try:
        member = bot.get_chat_member(message.chat.id, int(uid))
        if getattr(member, "status", "") in ("left", "kicked"):
            return None, rest, uname
        return member.user, rest, None
    except Exception:  # noqa: BLE001
        return None, rest, uname


def human(sec, lang="uk"):
    uk = lang != "en"
    if sec % 86400 == 0:
        n = sec // 86400
        return f"{n} {'дн.' if uk else 'd'}"
    if sec % 3600 == 0:
        n = sec // 3600
        return f"{n} {'год' if uk else 'h'}"
    return f"{sec // 60} {'хв' if uk else 'min'}"


def rank(db, uid, chat_id, owner_id):
    """Ранг у боті: власник бота 4, owner 3, super 2, admin 1, ніхто 0."""
    from .roles import RANK, effective_roles

    try:
        uid = int(uid)
    except (TypeError, ValueError):
        return 0
    from .config_runtime import is_bot_owner

    if (owner_id and uid == int(owner_id)) or is_bot_owner(uid):
        return 4
    eff = effective_roles(db, chat_id)
    return max([RANK[r] for r in RANK if uid in eff.get(r, set())] or [0])


def _name(u):
    n = " ".join(x for x in (getattr(u, "first_name", None), getattr(u, "last_name", None)) if x) or ""
    return n or (("@" + u.username) if getattr(u, "username", None) else str(u.id))


def _mention(u):
    return f'<a href="tg://user?id={int(u.id)}">{html.escape(_name(u))}</a>'


def _no_perms():
    from telebot import types

    return types.ChatPermissions(can_send_messages=False, can_send_audios=False, can_send_documents=False,
                                 can_send_photos=False, can_send_videos=False, can_send_video_notes=False,
                                 can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False,
                                 can_add_web_page_previews=False)


def _until_text(until, conf):
    from datetime import datetime, timezone

    from .logging_config import _get_timezone

    tz = _get_timezone((conf or {}).get("timezone") or "Europe/Kyiv")
    dt = datetime.fromtimestamp(until, timezone.utc).astimezone(tz)
    today = datetime.now(timezone.utc).astimezone(tz).date()
    return dt.strftime("%H:%M") if dt.date() == today else dt.strftime("%d.%m %H:%M")


def handle(bot, message, cmd, db, owner_id, conf, target=None):
    """
    Сорук відповів «мут …» / «анмут» — або написав «мут 1г @нік» (тоді `target` — та людина).
    Повертає текст результату (для тестів) або None.
    """
    from telebot import types

    from .i18n import tr

    lang = (conf or {}).get("language") or "uk"
    chat_id = message.chat.id
    actor = message.from_user
    target = target or getattr(getattr(message, "reply_to_message", None), "from_user", None)
    kind, sec, reason = cmd

    def say(text, kb=None, keep=False):
        try:
            if keep:
                bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
            else:
                from .clan_api import send_temp_message

                send_temp_message(chat_id, text, delay=60, parse_mode="HTML")
        except Exception:  # noqa: BLE001
            pass
        return text

    if not target or getattr(target, "is_bot", False):
        return say(tr(lang, "🤔 Відповідай «мут» на повідомлення людини або напиши «мут 1г @нік».",
                      "🤔 Reply “mute” to a person’s message or write “mute 1h @username”."))
    if target.id == actor.id:
        return None
    try:
        member = bot.get_chat_member(chat_id, target.id)
        if getattr(member, "status", "") in ("administrator", "creator"):
            return say(tr(lang, f"🛡 {_mention(target)} — адмін чату: Telegram не дозволяє боту його мутити.",
                          f"🛡 {_mention(target)} is a chat admin: Telegram doesn't let the bot mute admins."))
    except Exception:  # noqa: BLE001
        pass
    if rank(db, target.id, chat_id, owner_id) >= rank(db, actor.id, chat_id, owner_id):
        return say(tr(lang, f"🛡 {_mention(target)} — сорук із такою ж або вищою роллю, мутити не можна.",
                      f"🛡 {_mention(target)} is staff with the same or a higher role — can't mute."))

    try:
        bot.delete_message(chat_id, message.message_id)      # слово сорука — прибрати
    except Exception:  # noqa: BLE001
        pass

    if kind == "unmute":
        try:
            perms = getattr(bot.get_chat(chat_id), "permissions", None) or types.ChatPermissions(
                can_send_messages=True, can_send_other_messages=True, can_add_web_page_previews=True)
            bot.restrict_chat_member(chat_id, target.id, permissions=perms)
        except Exception as e:  # noqa: BLE001
            return say(_rights_error(e, lang))
        undone = _count_undo(db, chat_id, target.id)
        _mark_lifted(db, chat_id, target.id)
        _audit(bot, conf, chat_id, tr(lang, f"🔊 {_mention(actor)} зняв мут із {_mention(target)}",
                                      f"🔊 {_mention(actor)} unmuted {_mention(target)}")
               + (tr(lang, " · знято одразу — у лік не йде", " · lifted at once — not counted") if undone else ""))
        return say(tr(lang, f"🔊 {_mention(target)} знову може писати.", f"🔊 {_mention(target)} can write again."))

    until = int(time.time()) + int(sec)
    try:
        bot.restrict_chat_member(chat_id, target.id, until_date=until, permissions=_no_perms())
    except Exception as e:  # noqa: BLE001
        return say(_rights_error(e, lang))
    why = f" · {html.escape(reason)}" if reason else ""
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(tr(lang, "🔊 Зняти", "🔊 Unmute"), callback_data=f"{CB_UN}{int(target.id)}"))
    text = tr(lang, f"🔇 {_mention(target)} у муті на {human(sec, lang)} (до {_until_text(until, conf)}){why}",
              f"🔇 {_mention(target)} is muted for {human(sec, lang)} (until {_until_text(until, conf)}){why}")
    hist = _count_add(db, chat_id, target.id, actor.id, sec, reason)
    n = len(hist)
    text += "\n" + count_line(hist, lang, conf)
    say(text, kb, keep=True)
    _audit(bot, conf, chat_id, tr(lang, f"🔇 {_mention(actor)} замутив {_mention(target)} на {human(sec, lang)}{why}"
                                        f" · {n}-й мут",
                                  f"🔇 {_mention(actor)} muted {_mention(target)} for {human(sec, lang)}{why}"
                                  f" · mute #{n}") + _history_text(hist[:-1], lang, conf))
    _log(db, chat_id, actor.id, target.id, sec, reason, name=_name(target))
    return text


def _scope(db, chat_id):
    """Лік — на клан (основний чат, чат соруків, приймальня — один), без клану — на чат."""
    tag = ((db or {}).get("bot_instances") or {}).get(str(chat_id))
    return str(tag or chat_id)


def _count_add(db, chat_id, uid, by, sec, reason):
    lst = db.setdefault("mute_counts", {}).setdefault(_scope(db, chat_id), {}).setdefault(str(int(uid)), [])
    lst.append({"ts": int(time.time()), "sec": int(sec), "by": int(by), "why": reason or ""})
    del lst[:-KEEP_PER_USER]
    return lst


def _count_undo(db, chat_id, uid, now=None):
    """Зняли протягом UNDO_SEC — останній мут не рахуємо. True, якщо прибрали."""
    lst = ((db.get("mute_counts") or {}).get(_scope(db, chat_id)) or {}).get(str(int(uid))) or []
    if lst and (now or time.time()) - lst[-1]["ts"] <= UNDO_SEC:
        lst.pop()
        return True
    return False


def mute_count(db, chat_id, uid):
    return len(((db.get("mute_counts") or {}).get(_scope(db, chat_id)) or {}).get(str(int(uid))) or [])


def _date(ts, conf):
    from datetime import datetime, timezone

    from .logging_config import _get_timezone

    tz = _get_timezone((conf or {}).get("timezone") or "Europe/Kyiv")
    return datetime.fromtimestamp(ts, timezone.utc).astimezone(tz).strftime("%d.%m")


def count_line(hist, lang="uk", conf=None):
    """Рядок під повідомленням про мут: перший / уже N-й (попередній — дата)."""
    from .i18n import tr

    n = len(hist)
    if n <= 1:
        return tr(lang, "1-й мут цього гравця.", "This player's 1st mute.")
    prev = _date(hist[-2]["ts"], conf)
    return tr(lang, f"⚠️ Уже {n}-й мут цього гравця (попередній — {prev}).",
              f"⚠️ This player's mute #{n} (previous — {prev}).")


def _history_text(prev, lang, conf):
    """Для журналу соруків: попередні мути — дата, строк, причина (останні 5)."""
    if not prev:
        return ""
    from .i18n import tr

    rows = [f"• {_date(h['ts'], conf)} — {human(h['sec'], lang)}" + (f" · {html.escape(h['why'])}" if h.get("why") else "")
            for h in prev[-5:]]
    return "\n" + tr(lang, "Попередні:", "Previous:") + "\n" + "\n".join(rows)


def _rights_error(e, lang):
    from .i18n import tr

    s = str(e).lower()
    if "not enough rights" in s or "can't restrict" in s or "need administrator rights" in s:
        return tr(lang, "⚠️ Бот не може мутити: дай йому в адмінах групи право «Обмежувати учасників».",
                  "⚠️ The bot can't mute: give it the “Ban users / restrict members” admin right.")
    if "administrator" in s or "owner" in s:
        return tr(lang, "🛡 Це адмін чату — Telegram не дозволяє боту його мутити.",
                  "🛡 This is a chat admin — Telegram doesn't let the bot mute admins.")
    return tr(lang, f"⚠️ Не вийшло: {html.escape(str(e))[:150]}", f"⚠️ Failed: {html.escape(str(e))[:150]}")


def _audit(bot, conf, chat_id, text):
    """Журнал у чат соруків (якщо він є й це не той самий чат)."""
    log = (conf or {}).get("log_chat_id")
    if not log or str(log) == str(chat_id):
        return
    try:
        bot.send_message(int(log), text, parse_mode="HTML", disable_web_page_preview=True)
    except Exception:  # noqa: BLE001
        pass


def _log(db, chat_id, actor, target, sec, reason, name=None):
    """Останні 200 мутів усіх кланів — для /mutinfo («хто зараз у муті») і для тестів."""
    lst = db.setdefault("mute_log", [])
    lst.append({"ts": int(time.time()), "chat": int(chat_id), "by": int(actor), "user": int(target),
                "sec": int(sec), "why": reason or "", "name": name or ""})
    del lst[:-200]


def _mark_lifted(db, chat_id, uid, now=None):
    """Мут зняли достроково — позначаємо останній запис цієї людини в клані, щоб /mutinfo не казав «у муті»."""
    scope = _scope(db, chat_id)
    for e in reversed(db.get("mute_log") or []):
        if int(e.get("user") or 0) == int(uid) and _scope(db, e.get("chat")) == scope:
            if not e.get("un"):
                e["un"] = int(now or time.time())
            return


def info_text(lang="uk"):
    """/mutinfo — як працює мут (власник, 20.10.2026)."""
    from .i18n import tr

    return tr(lang, (
        "🔇 <b>Мут у чаті клану</b>\n\n"
        "<b>Як дати мут</b> — сорук відповідає на повідомлення порушника:\n"
        "• <code>мут</code> — 10 хвилин\n"
        "• <code>мут 30</code> чи <code>мут 30хв</code> — 30 хвилин\n"
        "• <code>мут 1г</code> — 1 година\n"
        "• <code>мут 1д</code> — 1 доба (найдовше — 7 днів)\n"
        "• <code>мут 1г флуд</code> — з причиною, її побачать усі\n"
        "• <code>анмут</code> — зняти мут\n"
        "• без відповіді: <code>мут 1г @нік причина</code> чи <code>анмут @нік</code> — "
        "або обери людину з підказок після «@»\n\n"
        "<b>Що робить бот</b>\n"
        "• забирає право писати до кінця строку, слово сорука прибирає;\n"
        "• пише в чат, хто в муті й до котрої, з кнопкою «🔊 Зняти»;\n"
        "• рахує мути: «1-й мут», «⚠️ Уже 2-й мут…» — лік спільний для всіх чатів клану й не згорає;\n"
        "• записує все в чат соруків: хто, кого, на скільки й за що.\n\n"
        "<b>Обмеження</b>\n"
        "• мутить лише сорук і лише того, у кого роль у боті нижча;\n"
        "• адмінів Telegram-чату бот не мутить — Telegram цього не дозволяє;\n"
        "• зняти мут може лише сорук зі старшою роллю, не сам замучений;\n"
        "• знято протягом 5 хв — вважається помилкою й у лік не йде;\n"
        "• за @ніком бот знайде лише того, хто вже писав у чаті; ні — відповідай «мут» на його повідомлення;\n"
        "• боту потрібне право адміна «Блокувати користувачів».\n\n"
        "Скільки давати за яке порушення — у правилах клану."
    ), (
        "🔇 <b>Muting in the clan chat</b>\n\n"
        "<b>How to mute</b> — staff reply to the offender's message:\n"
        "• <code>mute</code> — 10 minutes\n"
        "• <code>mute 30</code> or <code>mute 30m</code> — 30 minutes\n"
        "• <code>mute 1h</code> — 1 hour\n"
        "• <code>mute 1d</code> — 1 day (7 days at most)\n"
        "• <code>mute 1h spam</code> — with a reason everyone sees\n"
        "• <code>unmute</code> — lift it\n"
        "• without a reply: <code>mute 1h @username reason</code> or <code>unmute @username</code> — "
        "or pick the person from the suggestions after “@”\n\n"
        "<b>What the bot does</b>\n"
        "• takes away the right to write until the end, removes the staff word;\n"
        "• posts who is muted and until when, with a “🔊 Unmute” button;\n"
        "• counts mutes: “1st mute”, “⚠️ mute #2…” — one count for all clan chats, it doesn't expire;\n"
        "• logs everything to the staff chat.\n\n"
        "<b>Limits</b>\n"
        "• only staff can mute, and only people with a lower bot role;\n"
        "• Telegram chat admins can't be muted by bots;\n"
        "• only staff with a higher role can lift a mute, never the muted person;\n"
        "• lifted within 5 min — counted as a mistake;\n"
        "• by @username the bot finds only people who have written in the chat; otherwise reply “mute”;\n"
        "• the bot needs the “Ban users” admin right.\n\n"
        "How long for what — see the clan rules."
    ))


def info_keyboard(lang="uk"):
    from telebot import types

    from .i18n import tr

    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(tr(lang, "📋 Хто в муті", "📋 Who is muted"), callback_data=CB_LIST))
    return kb


def _who(db, e):
    """Ім'я замученого: нік у грі прив'язаного акаунта, інакше ім'я з Telegram на момент мута."""
    uid = int(e.get("user") or 0)
    for p in (db.get("players") or {}).values():
        try:
            if p and int(p.get("telegram_user_id") or 0) == uid:
                return str(p.get("name") or e.get("name") or uid)
        except (TypeError, ValueError):
            continue
    return str(e.get("name") or uid)


def _left(sec, lang="uk"):
    """Скільки лишилось: «35 хв», «5 год 20 хв», «2 дн. 3 год»."""
    from .i18n import tr

    sec = max(60, int(sec))
    d, h, m = sec // 86400, sec % 86400 // 3600, sec % 3600 // 60
    if d:
        return tr(lang, f"{d} дн. {h} год", f"{d} d {h} h")
    if h:
        return tr(lang, f"{h} год {m} хв", f"{h} h {m} min")
    return tr(lang, f"{m} хв", f"{m} min")


def list_text(db, chat_id, conf=None, lang="uk", now=None):
    """«Хто зараз у муті» + останні мути клану за 14 днів, з номером мута людини."""
    from .i18n import tr

    now = int(now or time.time())
    scope = _scope(db, chat_id)
    mine = [e for e in (db.get("mute_log") or []) if _scope(db, e.get("chat")) == scope]
    counts = ((db.get("mute_counts") or {}).get(scope) or {})

    def who(e):
        uid = int(e.get("user") or 0)
        return f'<a href="tg://user?id={uid}">{html.escape(_who(db, e))}</a>'

    def why(e):
        return f" · {html.escape(e['why'])}" if e.get("why") else ""

    active = [e for e in mine if not e.get("un") and int(e["ts"]) + int(e["sec"]) > now]
    out = [tr(lang, "🔇 <b>Зараз у муті</b>", "🔇 <b>Muted now</b>")]
    if active:
        for e in sorted(active, key=lambda x: int(x["ts"]) + int(x["sec"])):
            left = int(e["ts"]) + int(e["sec"]) - now
            left_txt = _left(left, lang)
            out.append(tr(lang, f"• {who(e)} — до {_until_text(int(e['ts']) + int(e['sec']), conf)} (ще {left_txt}){why(e)}",
                          f"• {who(e)} — until {_until_text(int(e['ts']) + int(e['sec']), conf)} ({left_txt} left){why(e)}"))
    else:
        out.append(tr(lang, "• нікого", "• nobody"))
    recent = [e for e in mine if int(e["ts"]) >= now - LIST_DAYS * 86400 and e not in active]
    if recent:
        out += ["", tr(lang, f"📜 <b>Мути за {LIST_DAYS} днів</b>", f"📜 <b>Mutes over {LIST_DAYS} days</b>")]
        for e in sorted(recent, key=lambda x: -int(x["ts"]))[:15]:
            n = len(counts.get(str(int(e.get("user") or 0))) or [])
            tail = tr(lang, " · знято достроково", " · lifted early") if e.get("un") else ""
            total = tr(lang, f" · усього мутів: {n}", f" · mutes in total: {n}") if n > 1 else ""
            out.append(f"• {_date(int(e['ts']), conf)} {who(e)} — {human(int(e['sec']), lang)}{why(e)}{tail}{total}")
    return "\n".join(out)


def on_unmute_button(bot, call, db, owner_id, conf):
    """
    «🔊 Зняти» під повідомленням про мут — лише сорук, СТАРШИЙ за роллю за замученого, і не сам замучений
    (20.10.2026: гравець із роллю в боті, але вже не адмін Telegram, зняв мут сам із себе цією кнопкою).
    """
    from telebot import types

    from .i18n import tr

    lang = (conf or {}).get("language") or "uk"
    chat_id = call.message.chat.id

    def deny(text):
        try:
            bot.answer_callback_query(call.id, text, show_alert=True)
        except Exception:  # noqa: BLE001
            pass

    me = rank(db, call.from_user.id, chat_id, owner_id)
    if me < 1:
        return deny(tr(lang, "⛔️ Лише соруки клану", "⛔️ Clan staff only"))
    try:
        uid = int(str(call.data)[len(CB_UN):])
    except ValueError:
        return
    if uid == call.from_user.id:
        return deny(tr(lang, "⛔️ Зняти мут із себе не можна", "⛔️ You can't lift your own mute"))
    if rank(db, uid, chat_id, owner_id) >= me:
        return deny(tr(lang, "⛔️ Зняти може лише сорук зі старшою роллю", "⛔️ Only staff with a higher role can"))
    try:
        perms = getattr(bot.get_chat(chat_id), "permissions", None) or types.ChatPermissions(
            can_send_messages=True, can_send_other_messages=True, can_add_web_page_previews=True)
        bot.restrict_chat_member(chat_id, uid, permissions=perms)
    except Exception as e:  # noqa: BLE001
        try:
            bot.answer_callback_query(call.id, _rights_error(e, lang)[:180], show_alert=True)
        except Exception:  # noqa: BLE001
            pass
        return
    undone = _count_undo(db, chat_id, uid)
    _mark_lifted(db, chat_id, uid)
    try:
        bot.answer_callback_query(call.id, tr(lang, "🔊 Мут знято", "🔊 Unmuted"))
        bot.edit_message_text(call.message.html_text + (
            tr(lang, "\n🔊 Знято одразу — у лік мутів не йде", "\n🔊 Lifted at once — not counted") if undone
            else tr(lang, "\n🔊 Знято достроково", "\n🔊 Lifted early")),
                              chat_id, call.message.message_id, parse_mode="HTML", reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    _audit(bot, conf, chat_id, tr(lang, f"🔊 {_mention(call.from_user)} зняв мут кнопкою (id {uid})",
                                  f"🔊 {_mention(call.from_user)} lifted a mute by button (id {uid})"))
