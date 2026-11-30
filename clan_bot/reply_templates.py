"""
📋 Шаблони відповідей сорука (02.10.2026, погоджено з користувачем).

Як працює:
- сорук пише в чаті клану чи приймальні слово «шаблони» — бот відповідає йому клавіатурою під полем вводу
  з ЙОГО кнопками. Клавіатура вибіркова (`selective`): бачить лише той, кому бот відповів, новачки — ні;
- сорук відповідає на повідомлення гравця й тисне кнопку («Defenders») — бот прибирає службове слово і
  публікує шаблон ВІДПОВІДДЮ саме цьому гравцеві, з живими цифрами клану. Без відповіді — просто в чат;
- «✖️ Сховати шаблони» прибирає клавіатуру.

Кнопки й тексти — у кожного свої (`db["reply_templates"][uid]`), редагуються в застосунку (Налаштування →
«🚪 Приймальня» → «📋 Шаблони відповідей»), заявка `reply_templates_set`. Поки людина нічого не зберегла — типові: по кнопці
на кожен клан альянсу, від найсильнішого, з текстом користувача.

Підстановки: {clan} {rank} {cw} {link} {tag} {members} — для клану, обраного в шаблоні.
"""
import re

STORE = "reply_templates"
MAX_ITEMS = 8
LABEL_MAX = 24
TEXT_MAX = 1500
SHOW_WORDS = {"шаблони", "шаблон", "templates"}
HIDE_LABEL = "✖️ Сховати шаблони"
HIDE_LABEL_EN = "✖️ Hide templates"

# Нейтральний текст без прапора (02.10.2026: 🇺🇦 на Windows малюється буквами «UA»). {rank} — уже з «#».
DEFAULT_TEXT = (
    "👋 Вітаємо в приймальні!\n"
    "\n"
    "Пропонуємо тобі клан «{clan}»\n"
    "🏆 {rank} в Україні · ⚔️ {cw} кубків КВ\n"
    "👥 Склад: {members}\n"
    "🔗 {link}\n"
    "\n"
    "Що для нас важливо:\n"
    "• щодня відігравати всі 4 колоди КВ (16/16 за тиждень);\n"
    "• не виходить зіграти — попередь у чаті клану.\n"
    "\n"
    "Підходить? Відпиши «так» — і сорук підкаже, що далі."
)
DEFAULT_TEXT_EN = (
    "👋 Welcome to the reception!\n"
    "\n"
    "We offer you the clan “{clan}”\n"
    "🏆 {rank} in Ukraine · ⚔️ {cw} war trophies\n"
    "👥 Roster: {members}\n"
    "🔗 {link}\n"
    "\n"
    "What matters to us:\n"
    "• play all 4 war decks every day (16/16 a week);\n"
    "• can't play — let the clan chat know.\n"
    "\n"
    "Sounds good? Reply “yes” and a co-leader will tell you what's next."
)
PLACEHOLDERS = ("clan", "rank", "cw", "link", "tag", "members")


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def clan_of_chat(db, chat_id):
    """Чий це чат: клан за основним/соруків/приймальнею або спільна приймальня альянсу."""
    from . import reception
    from .clan_api import get_clan_config_by_chat
    from .config_runtime import CLAN_TAG, RECEPTION_CHAT_ID

    conf = get_clan_config_by_chat(chat_id)
    if conf and conf.get("tag"):
        return _norm(conf["tag"])
    return _norm(reception.clan_for_chat(db, chat_id, RECEPTION_CHAT_ID, CLAN_TAG) or "") or None


def defaults(db, clan_tag, lang="uk"):
    """По кнопці на кожен клан альянсу (від найсильнішого); клан без альянсу — одна кнопка."""
    from .alliance import ladder_for_clan

    text = DEFAULT_TEXT_EN if lang == "en" else DEFAULT_TEXT
    tiers = list(reversed(ladder_for_clan(clan_tag) or [])) if clan_tag else []
    if not tiers and clan_tag:
        conf = (db.get("clans") or {}).get(_norm(clan_tag)) or {}
        tiers = [{"tag": clan_tag, "name": conf.get("name") or f"#{_norm(clan_tag)}"}]
    out = []
    for tier in tiers[:MAX_ITEMS]:
        label = str(tier.get("name") or f"#{_norm(tier.get('tag'))}")[:LABEL_MAX]
        if label and label not in {i["l"] for i in out}:
            out.append({"l": label, "t": text, "c": _norm(tier.get("tag"))})
    return out


def items_for(db, uid, clan_tag, lang="uk"):
    """(шаблони людини, чи це типові)."""
    own = (db.get(STORE) or {}).get(str(uid))
    if isinstance(own, list) and own:
        return own, False
    return defaults(db, clan_tag, lang), True


def clean_items(raw):
    """Перевірка того, що прийшло із застосунку. ValueError із поясненням людською мовою."""
    if not isinstance(raw, list):
        raise ValueError("бита заявка")
    if len(raw) > MAX_ITEMS:
        raise ValueError(f"не більше {MAX_ITEMS} кнопок")
    out, seen = [], set()
    for x in raw:
        if not isinstance(x, dict):
            raise ValueError("бита заявка")
        label = " ".join(str(x.get("l") or "").split())
        text = str(x.get("t") or "").strip()
        if not label or not text:
            raise ValueError("у кожної кнопки має бути назва й текст")
        if len(label) > LABEL_MAX:
            raise ValueError(f"назва кнопки — до {LABEL_MAX} символів")
        if len(text) > TEXT_MAX:
            raise ValueError(f"текст — до {TEXT_MAX} символів")
        if label.lower() in seen or label.lower() in SHOW_WORDS or label in (HIDE_LABEL, HIDE_LABEL_EN):
            raise ValueError(f"назва «{label}» повторюється або зайнята")
        seen.add(label.lower())
        out.append({"l": label, "t": text, "c": _norm(x.get("c"))[:12]})
    return out


def values_for(db, tags, ranks_fn=None):
    """{тег: {clan, rank, cw, link, tag, members}} — живі цифри з бази (емблема/кубки) і місце в Україні."""
    tags = {_norm(t) for t in tags if _norm(t)}
    ranks = {}
    if ranks_fn and tags:
        try:
            ranks = {_norm(k): v for k, v in (ranks_fn(tags) or {}).items()}
        except Exception:  # noqa: BLE001 — без місця шаблон однаково годиться
            ranks = {}
    out = {}
    for t in tags:
        conf = (db.get("clans") or {}).get(t) or {}
        head = conf.get("head") or {}
        members = sum(1 for p in (db.get("players") or {}).values()
                      if p and p.get("in_clan") and _norm(p.get("clan_tag")) == t)
        out[t] = {"clan": conf.get("name") or f"#{t}", "rank": f"#{ranks[t]}" if ranks.get(t) else "—",
                  "cw": head.get("war_trophies") or "—", "link": f"https://royaleapi.com/clan/{t}",
                  "tag": f"#{t}", "members": f"{members}/50" if members else "—"}
    return out


def render(text, vals):
    """Підставити {clan} {rank} … ; невідома дужка лишається як є (людина могла писати фігурні дужки)."""
    vals = vals or {}
    return re.sub(r"\{(\w+)\}", lambda m: str(vals[m.group(1)]) if m.group(1) in vals else m.group(0), text)


def keyboard(items, lang="uk"):
    from telebot import types

    # НЕ is_persistent і без кнопки «Сховати» (02.10.2026): так Telegram показує в полі вводу власний значок
    # клавіатури — згорнути/розгорнути кнопки одним дотиком, не пишучи знову «шаблони». Постійна клавіатура
    # цей значок прибирала, а «Сховати» знімала клавіатуру зовсім.
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, selective=True, row_width=2)
    labels = [i["l"] for i in items]
    for k in range(0, len(labels), 2):
        kb.row(*[types.KeyboardButton(x) for x in labels[k:k + 2]])
    return kb


# Останні повідомлення людей у чатах — щоб шаблон ішов відповіддю ГРАВЦЕВІ без ручного «відповісти»
# (02.10.2026: у режимі відповіді Telegram ховає кнопки під полем вводу). Лише в пам'яті: після перезапуску
# перший шаблон просто піде в чат без відповіді.
RECENT_N = 30
RECENT_TTL_SEC = 3 * 3600
ANON_ID = 1087968824          # GroupAnonymousBot — анонімний адмін групи
_recent = {}                  # chat → [(message_id, uid, ts)]


def _is_person(msg):
    u = getattr(msg, "from_user", None)
    return bool(u) and not getattr(u, "is_bot", False) and u.id != ANON_ID and not getattr(msg, "sender_chat", None)


def note(message, now=None):
    """Запам'ятати повідомлення людини (не бота, не анонімного адміна, не каналу)."""
    import time

    if not _is_person(message):
        return
    rows = _recent.setdefault(message.chat.id, [])
    rows.append((message.message_id, message.from_user.id, now or time.time()))
    del rows[:-RECENT_N]


def pick_target(chat, presser_uid, is_staff, now=None):
    """Останнє повідомлення ГРАВЦЯ: не того, хто тисне, не сорука, не старіше 3 годин. None — нікому."""
    import time

    now = now or time.time()
    for mid, uid, ts in reversed(_recent.get(chat) or []):
        if now - ts > RECENT_TTL_SEC:
            return None
        if uid == presser_uid or is_staff(uid, chat):
            continue
        return mid
    return None


SHOWN = "reply_templates_shown"     # {чат: {хто: ts}} — кому в приймальні бот уже видав кнопки сам


def _who_key(message):
    return "anon" if not _is_person(message) else str(message.from_user.id)


def forget_shown(db, uid):
    """Шаблони змінено — наступне повідомлення сорука в приймальні отримає оновлені кнопки."""
    for marks in (db.get(SHOWN) or {}).values():
        marks.pop(str(uid), None)


def auto_show(bot, db, message, is_staff, reception_ids, save=None):
    """
    Приймальня: кнопки шаблонів «за замовчуванням» (02.10.2026) — сорук не мусить писати «шаблони». Щойно він
    уперше пише в приймальні, бот відповідає йому кнопками; один раз (і знову — після зміни шаблонів).
    Повертає True, якщо кнопки видано. Повідомлення сорука далі обробляється як зазвичай.
    """
    chat = message.chat.id
    if str(chat) not in reception_ids:
        return False
    text = " ".join(str(message.text or "").split())
    if text.lower() in SHOW_WORDS or not is_staff(message.from_user.id, chat):
        return False
    marks = db.setdefault(SHOWN, {}).setdefault(str(chat), {})
    key = _who_key(message)
    if key in marks:
        return False
    import time

    marks[key] = int(time.time())
    if save:
        save(db)
    _send_keyboard(bot, db, message, auto=True)
    return True


def _send_keyboard(bot, db, message, auto=False):
    import html as _html

    chat, uid = message.chat.id, message.from_user.id
    items, _default = items_for(db, uid, clan_of_chat(db, chat), "uk")
    if not items:
        return False
    anon = not _is_person(message)
    # Кому показувати кнопки: тому, на чиє повідомлення бот відповів, І тому, кого він згадав. Згадка тримає
    # клавіатуру й після того, як «шаблони» видалили (02.10.2026). Анонімного адміна згадати неможливо.
    who = "" if anon else (f"<a href='tg://user?id={int(uid)}'>"
                           f"{_html.escape(getattr(message.from_user, 'first_name', None) or 'сорук')}</a>, ")
    tail = ("\n⚠️ Ти пишеш анонімно — не видаляй повідомлення, на яке бот відповів, інакше кнопки зникнуть "
            "(повернути — слово «шаблони»)." if anon else "")
    bot.send_message(
        chat,
        "📋 " + (who[:1].upper() + who[1:] if who else "") + "твої шаблони — під полем вводу (бачиш лише ти).\n"
        "Тисни кнопку — бот відповість останньому гравцеві, що писав у чаті "
        "(або тому, на чиє повідомлення відповідаєш ти).\n"
        "Згорнути чи розгорнути кнопки — значок клавіатури ⌨️ у полі вводу.\n"
        "Змінити: застосунок → Налаштування → «🚪 Приймальня» → «📋 Шаблони відповідей»." + tail,
        parse_mode="HTML", reply_to_message_id=message.message_id, allow_sending_without_reply=True,
        reply_markup=keyboard(items))
    return True


def handle(bot, db, message, is_staff, ranks_fn=None):
    """
    Для маршрутизатора повідомлень у групах. True — повідомлення наше (далі не обробляти).
    Не сорук — False завжди: слово «шаблони» чи «Defenders» у розмові гравців бота не смикає.
    """
    import html as _html

    from telebot import types

    text = " ".join(str(message.text or "").split())
    if not text or text.startswith("/"):
        return False
    uid, chat = message.from_user.id, message.chat.id
    low = text.lower()
    is_show = low in SHOW_WORDS
    is_hide = text in (HIDE_LABEL, HIDE_LABEL_EN)
    own = (db.get(STORE) or {}).get(str(uid))
    # Дешево відсіяти звичайну розмову ДО перевірки прав: шукаємо лише свої слова й назви кнопок.
    if not (is_show or is_hide):
        if isinstance(own, list) and own:
            items = own
        else:
            clan = clan_of_chat(db, chat)
            items = defaults(db, clan) if clan else []
        hit = next((i for i in items if i["l"] == text), None)
        if not hit:
            return False
    if not is_staff(uid, chat):
        return False
    lang = "uk"
    anon = not _is_person(message)
    # Кому показувати кнопки: тому, на чиє повідомлення бот відповів, І тому, кого він згадав. Згадка тримає
    # клавіатуру й після того, як «шаблони» видалили (02.10.2026). Анонімного адміна згадати неможливо.
    who = "" if anon else (f"<a href='tg://user?id={int(uid)}'>"
                           f"{_html.escape(getattr(message.from_user, 'first_name', None) or 'сорук')}</a>, ")
    if is_hide:
        bot.send_message(chat, who + "шаблони сховано. Повернути — слово «шаблони».", parse_mode="HTML",
                         reply_to_message_id=message.message_id, allow_sending_without_reply=True,
                         reply_markup=types.ReplyKeyboardRemove(selective=True))
        return True
    if is_show:
        return _send_keyboard(bot, db, message)
    # Кому: на чиє повідомлення відповів сорук (якщо це людина, а не бот), інакше — останньому гравцеві.
    rep = getattr(message, "reply_to_message", None)
    target = rep.message_id if rep is not None and _is_person(rep) and not is_staff(rep.from_user.id, chat) \
        else pick_target(chat, uid, is_staff)
    vals = values_for(db, [hit.get("c")], ranks_fn).get(_norm(hit.get("c")), {}) if hit.get("c") else {}
    body = render(hit["t"], vals)
    try:
        bot.delete_message(chat, message.message_id)      # службове «Defenders» сорука — не для гравця
    except Exception:  # noqa: BLE001
        pass
    kw = {"disable_web_page_preview": True}
    if target is not None:
        kw.update(reply_to_message_id=target, allow_sending_without_reply=True)
    bot.send_message(chat, body, **kw)
    return True
