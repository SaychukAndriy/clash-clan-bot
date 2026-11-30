"""
Нагадування лідеру через добу після підключення (17.09.2026).

Щойно підключений клан формально працює, але наполовину: без годин бот не нагадує сам, без
прив'язок нікого не тегне. Картка «Що ще налаштувати» (`setup_status.py`) це показує — але лише
тому, хто відкрив Налаштування. А найважливіша — перша доба:
клан, що не побачив користі, бота покине.

Тому раз: через 24 год після `connected_ts` тому, хто підключав (`connected_by`), — ті самі пункти,
що й у картці, і кнопка в Налаштування. Лише ОДИН раз на клан (`conf["setup_nudge_ts"]`), лише в
вікні 24–72 год (старі клани в день деплою не отримають «привіт через добу» через місяць), і лише
якщо є що налаштовувати. Позначку ставимо ДО надсилання: збій не повторюється щогодини — краще
промовчати раз, ніж засипати людину.
"""
import html
import time

from .i18n import tr
from .logging_config import module_logger

logger = module_logger(__name__)

AFTER_SEC = 24 * 3600
WINDOW_END_SEC = 72 * 3600
MARK = "setup_nudge_ts"

ITEM_TEXT = {
    "cw_hours": ("⏰ Не задані години перевірки КВ — бот не нагадуватиме боржникам сам.",
                 "⏰ No war check hours — the bot will not remind debtors on its own."),
    "def_hours": ("🛡 Не задані години нагадування про захист.",
                  "🛡 No defense reminder hours."),
    "linked": ("🔗 Прив'язано до Telegram {n} з {of} гравців — решту бот не тегне й не нагадає.",
               "🔗 {n} of {of} players linked to Telegram — the bot cannot tag or remind the rest."),
    "staff_chat": ("📜 Чат соруків не обрано — службові звіти йдуть у чат клану.",
                   "📜 No staff chat — service reports go to the clan chat."),
}


def due_clans(db, now=None):
    """[(тег, конфіг)] кланів, яким саме час нагадати."""
    now = now or time.time()
    out = []
    for tag, conf in (db.get("clans") or {}).items():
        if not conf or conf.get(MARK) or not conf.get("connected_by"):
            continue
        age = now - int(conf.get("connected_ts") or 0)
        if AFTER_SEC <= age < WINDOW_END_SEC:
            out.append((tag, conf))
    return out


def message_text(conf, items, lang):
    name = html.escape(conf.get("name") or "")
    lines = []
    for it in items:
        pair = ITEM_TEXT.get(it.get("id"))
        if pair:
            lines.append("• " + tr(lang, *pair).format(n=it.get("n", 0), of=it.get("of", 0)))
    head = tr(lang, f"👋 Минула доба, як <b>{name}</b> у боті. Ось що ще варто налаштувати, щоб він працював на повну:",
              f"👋 A day since <b>{name}</b> joined the bot. Here is what is still worth setting up:")
    tail = tr(lang, "Усе це — у застосунку, «Налаштування». Займе кілька хвилин.",
              "All of it is in the app, “Settings”. It takes a few minutes.")
    return head + "\n\n" + "\n".join(lines) + "\n\n" + tail


def run(db, save_db, bot, status_fn, lang_fn, markup_fn=None, now=None):
    """Розіслати належні нагадування. Кількість надісланих."""
    now = int(now or time.time())
    sent = 0
    for tag, conf in due_clans(db, now):
        conf[MARK] = now
        save_db(db)
        items = (status_fn(db, tag, conf) or {}).get("items") or []
        if not items:
            continue
        uid = int(conf["connected_by"])
        lang = lang_fn(uid)
        try:
            bot.send_message(uid, message_text(conf, items, lang), parse_mode="HTML",
                             reply_markup=markup_fn(conf, lang) if markup_fn else None)
            sent += 1
            logger.info("setup_nudge: %s → %s (%s пунктів)", tag, uid, len(items))
        except Exception as e:  # noqa: BLE001 — людина могла заблокувати бота
            logger.info("setup_nudge: %s → %s не пішло: %s", tag, uid, e)
    return sent
