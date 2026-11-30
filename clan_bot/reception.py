"""
Приймальня клану: чий це чат, яке привітання і що сказати, коли її підключили (17.09.2026).

Приймальня — чат для тих, хто хоче вступити в клан. Бот вітає кожного, хто заходить, а на ігровий
тег відповідає посиланням на профіль.

Доти `connect_clan.attach` типово ставив приймальнею ОСНОВНИЙ чат, а привітання було одне —
«PROSTIR | UA — ВІТАЄ ТЕБЕ» зі списком кланів нашого альянсу. Тож у кожному чужому клані людина,
що зайшла в основний чат, отримувала рекламу нашого альянсу, а на кожен `#тег` в обговоренні бот
відповідав профілем гравця. Тепер:

- приймальні за замовчуванням немає — її обирає сам клан (Налаштування або `/reception_chat #ТЕГ`);
- основний чат приймальнею не буває ніколи: `assign_chat` його не приймає, а старий запис
  «приймальня = основний» (так підключились клани до 17.09) тут вважається порожнім;
- привітання PROSTIR — лише для нашого альянсу; решта кланів отримує своє, з назвою клану;
- своє привітання кожен чат задає `/set_reception_text` (`db["reception_texts_by_chat"]`).
"""
import html

CUSTOM_KEY = "reception_texts_by_chat"
# Приклад у підказці. {name} — це те, що бот замінить ім'ям, тож у тексті він лишається дужками.
EXAMPLE_UK = "Привіт, {name}! Кинь свій тег — глянемо профіль 💪"
EXAMPLE_EN = "Hi, {name}! Send your tag — we will check your profile 💪"
RESET_WORDS = ("off", "reset", "скинути", "стандартне")


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def reception_chat(conf):
    """Чат приймальні клану або None. Збіг з основним чатом — це «не задано», а не приймальня."""
    conf = conf or {}
    rec = conf.get("reception_chat_id")
    if not rec or str(rec) == str(conf.get("main_chat_id")):
        return None
    return rec


def clan_for_chat(db, chat_id, fallback_chat=None, fallback_tag=None):
    """
    Чия це приймальня — тег клану або None.

    Від клану залежить, ЧИЄ привітання показувати. `fallback_*` — старий глобальний
    RECEPTION_CHAT_ID із config_runtime (спільна приймальня альянсу до появи конфігів).
    """
    for tag, conf in (db.get("clans") or {}).items():
        rec = reception_chat(conf)
        if rec is not None and str(rec) == str(chat_id):
            return tag
    if fallback_chat is not None and str(chat_id) == str(fallback_chat):
        return fallback_tag
    return None


def custom_text(db, chat_id):
    return ((db.get(CUSTOM_KEY) or {}).get(str(chat_id)) or "").strip()


def basic_welcome(name, tag, nick, lang):
    """Стандартне привітання клану, що не в нашому альянсі. `nick` — уже екранований."""
    link = f"<a href='https://royaleapi.com/clan/{_norm(tag)}'>{html.escape(name or '#' + _norm(tag))}</a>"
    if lang == "en":
        return (
            f"👋 Welcome to the <b>{link}</b> clan reception, {nick}!\n\n"
            "Want to join? Send your game tag — like <code>#28JPQ09</code>, it is in your in-game profile.\n"
            "The bot will show your profile, and a co-leader will check it and reply here."
        )
    return (
        f"👋 Вітаємо в приймальні клану <b>{link}</b>, {nick}!\n\n"
        "Хочеш до нас? Надішли свій ігровий тег — на кшталт <code>#28JPQ09</code>, він є у твоєму профілі в грі.\n"
        "Бот покаже твій профіль, а сорук клану перегляне його й відповість тут."
    )


def fill_custom(template, nick):
    return template.replace("{name}", nick)


def assigned_text(conf, lang, preview):
    """
    Повідомлення в чат, щойно його зробили приймальнею: що тут робить бот, як виглядатиме
    привітання (`preview` — готовий текст) і як поставити своє.
    """
    name = html.escape((conf or {}).get("name") or "")
    if lang == "en":
        return (
            f"🚪 <b>{name}</b> clan reception is connected — a chat for those who want to join.\n\n"
            "Here the bot:\n"
            "• greets everyone who enters;\n"
            "• replies to a game tag (#…) with a link to the player's profile.\n\n"
            f"This is how the greeting looks:\n<blockquote>{preview}</blockquote>\n\n"
            "✏️ <b>Your own greeting</b> — send the command with the text here; the bot replaces {name} "
            "with the newcomer's name:\n"
            f"<code>/set_reception_text {html.escape(EXAMPLE_EN)}</code>\n"
            "Back to the standard one: <code>/set_reception_text off</code>"
        )
    return (
        f"🚪 Приймальню клану <b>{name}</b> підключено — це чат для тих, хто хоче вступити.\n\n"
        "Що тут робить бот:\n"
        "• вітає кожного, хто заходить;\n"
        "• на ігровий тег (#…) відповідає посиланням на профіль гравця.\n\n"
        f"Ось так виглядатиме привітання:\n<blockquote>{preview}</blockquote>\n\n"
        "✏️ <b>Своє привітання</b> — надішли тут команду й текст; {name} бот замінить ім'ям новачка:\n"
        f"<code>/set_reception_text {html.escape(EXAMPLE_UK)}</code>\n"
        "Повернути стандартне: <code>/set_reception_text off</code>"
    )


def is_reset(text):
    return str(text or "").strip().lower() in RESET_WORDS


# --- налаштування з застосунку (17.09.2026) ------------------------------------------------------------
#
# Перемикачі живуть у SETTINGS_BOOL_DEFAULTS (`reception_greet`, `reception_tag_reply`,
# `reception_ping_staff`), вимоги — `conf["reception_req"]`, текст — `db["reception_texts_by_chat"]`
# за чатом приймальні (так само, як /set_reception_text). Перевірки однакові для застосунку й бота:
# хто застосовує заявку, той і має останнє слово.

# «Перемоги в КВ» прибрано 26.09.2026 (користувач): наявні записи з ними `clean_req` просто
# відкине, бо йде рівно цим списком.
REQ_FIELDS = ("cl", "trophies")
REQ_MAX = {"cl": 10000, "trophies": 20000, "war_wins": 10000}
TEXT_MAX = 2000
REQ_LABELS = {"cl": ("CL", "CL"), "trophies": ("кубки", "trophies"), "war_wins": ("перемоги в КВ", "war wins")}


def clean_req(value):
    """{"cl": n, …} лише з заданих полів (0 або порожньо — без вимоги). ValueError — криве значення."""
    if not isinstance(value, dict):
        raise ValueError("вимоги мають бути словником")
    out = {}
    for key in REQ_FIELDS:
        raw = value.get(key)
        if raw in (None, ""):
            continue
        try:
            n = int(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{key}: не число")
        if n < 0 or n > REQ_MAX[key]:
            raise ValueError(f"{key}: від 0 до {REQ_MAX[key]}")
        if n:
            out[key] = n
    return out


def clean_text(value):
    """Своє привітання: рядок до 2000 символів. Порожній — повернути стандартне."""
    text = str(value or "").strip()
    if len(text) > TEXT_MAX:
        raise ValueError(f"привітання довше за {TEXT_MAX} символів")
    return text


# Тег гравця — лише ці символи й 5–12 знаків (21.10.2026: «🏆 #7 Clash_UA» бот прийняв за тег «7» і відповів
# «Профіль гравця… CL — ?»).
_TAG_RE = None


def applicant_tag(text, clan_tags=()):
    """
    Тег заявника з повідомлення в приймальні або None. Пропускаємо: місце в рейтингу (#7), теги кланів бота,
    посилання на КЛАН (royaleapi.com/clan/…, link.clashroyale.com/…clanInfo…).
    """
    import re

    global _TAG_RE
    if _TAG_RE is None:
        _TAG_RE = re.compile(r"(?<![A-Za-z0-9/])#([0289PYLQGRJCUVpylqgrjcuv]{5,12})(?![A-Za-z0-9])")
    t = str(text or "")
    clans = {str(c).lstrip("#").upper() for c in clan_tags or ()}
    clan_links = {m.upper() for m in re.findall(r"royaleapi\.com/clan/#?([0-9A-Za-z]+)", t)}
    clan_links |= {m.upper() for m in re.findall(r"clanInfo\?id=#?([0-9A-Za-z]+)", t, re.I)}
    for m in _TAG_RE.finditer(t):
        tag = m.group(1).upper()
        if tag in clans or tag in clan_links:
            continue
        return tag
    return None


def evaluate(req, cl, trophies, war_wins, lang="uk"):
    """
    Заявник проти вимог клану. (None, "") — вимог немає; (True, рядок) — підходить; (False, рядок).
    Невідоме значення (гра не віддала) — не вада заявника: пишемо «?» і не рахуємо як нестачу.
    """
    req = req or {}
    if not req:
        return None, ""
    have = {"cl": cl, "trophies": trophies, "war_wins": war_wins}
    short, unknown = [], []
    for key in REQ_FIELDS:
        need = req.get(key)
        if not need:
            continue
        label = REQ_LABELS[key][1 if lang == "en" else 0]
        val = have.get(key)
        if val is None or (key == "cl" and not val):
            unknown.append(f"{label} ?")
        elif int(val) < int(need):
            short.append(f"{label} {int(val)} {'of' if lang == 'en' else 'з'} {int(need)}")
    tail = (" · " + ", ".join(unknown)) if unknown else ""
    if short:
        return False, ("❌ Not enough: " if lang == "en" else "❌ Не вистачає: ") + " · ".join(short) + tail
    return True, ("✅ Meets the clan requirements" if lang == "en" else "✅ Підходить за вимогами клану") + tail


def staff_mentions(db, conf, limit=5):
    """Посилання-згадки власників і супер-адмінів клану для «кликати соруків». Порожньо — нікого."""
    from .roles import effective_roles

    main = (conf or {}).get("main_chat_id")
    if not main:
        return ""
    eff = effective_roles(db, main)
    uids = sorted(eff.get("owner") or set()) + sorted((eff.get("super") or set()) - (eff.get("owner") or set()))
    return " ".join(f"<a href='tg://user?id={int(u)}'>👤</a>" for u in uids[:limit])


def plain(html_text):
    """Telegram-HTML → звичайний текст для попереднього перегляду в застосунку."""
    import re

    return html.unescape(re.sub(r"<[^>]+>", "", str(html_text or "")))
