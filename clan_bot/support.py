"""
Підтримка автора замість Pro (погоджено 27.09.2026).

Чому так. API гри підпорядковане Fan Content Policy Supercell, а вона забороняє «a fee of any kind
(including in-app functionalities)» і дозволяє донати, лише «not tied to any special features, IAPs
or other benefits». Тому тарифів немає (Pro вимкнено 27.09.2026, код тарифів прибрано 06.10.2026), а тут — те,
що дозволено:

- підтримка напряму автору (особисте повідомлення) або в банку — добровільна й НІЧОГО не вмикає
  й не вимикає; зірки Telegram (валюта XTR) написані, але поки вимкнені — STARS_ENABLED;
- сторінка подяки на telegra.ph — лише з імен тих, хто сам погодився там бути;
- місце під спонсора в пості мети тижня (реклама політикою дозволена).

Головне правило для наступних змін: жодна функція бота не може залежати від того, чи людина
підтримала автора. Інакше це знову плата, лише під іншою назвою.

Сховище:
- `db["support"]`    — {"jar_url": str|None, "sponsor": {"text", "url"}|None};
- `db["supporters"]` — {id: {"name", "show": True|False|None, "items": [{"ts", "stars"|"note"}]}};
  id — Telegram id людини або `m_<ts>` для внесених власником вручну (банка, переказ).
"""
import html
import time

from telebot import types

from .button_style import PRIMARY, styled
from .config_runtime import OWNER_ID, bot
from .config_runtime import is_bot_owner  # noqa: E402 — власник або співвласник бота (20.11.2026)
from .i18n import tr
from .logging_config import module_logger
from .templates_db import db, save_db

logger = module_logger(__name__)

KEY = "support"
SUPPORTERS = "supporters"
STAR_AMOUNTS = (50, 100, 250, 500)
# Зірки поки вимкнено (так хоче власник, 27.09.2026): підтримка — напряму автору, особистим
# повідомленням. Код оплати зірками лишився: увімкнути — True, і кнопки повернуться на екран.
CONTACT = "@mc_ny"       # автор бота — для підтримки й питань (доти жив у plan.py)
STARS_ENABLED = False
PAYLOAD_PREFIX = "sup_"
CB = "sup_"
THANKS_KEY = "thanks"


def author():
    """@юзернейм автора."""
    return CONTACT


def author_url():
    return "https://t.me/" + author().lstrip("@")


def settings():
    rec = db.get(KEY)
    return rec if isinstance(rec, dict) else {}


def _settings_for_write():
    rec = db.get(KEY)
    if not isinstance(rec, dict):
        rec = db[KEY] = {}
    return rec


# Банка автора (створена 27.09.2026). Типова — щоб не залежати від того, чи хтось надіслав
# /support_jar; команда її перекриває, а «/support_jar off» ховає зовсім.
DEFAULT_JAR_URL = "https://send.monobank.ua/jar/2YJRGLAtnP"
# Картка банки — для переказу з іншого банку, де посилання mono не відкривається.
JAR_CARD = "4874 1000 3375 5144"


def jar_url():
    rec = settings()
    if "jar_url" in rec:
        return rec["jar_url"] or None
    return DEFAULT_JAR_URL


def jar_card():
    """Номер картки показуємо лише поруч із ТІЄЮ Ж банкою: інша банка — інша картка."""
    return JAR_CARD if jar_url() == DEFAULT_JAR_URL else None


def sponsor():
    """{"text", "url"} або None."""
    sp = settings().get("sponsor")
    return sp if isinstance(sp, dict) and sp.get("text") else None


def supporters():
    rec = db.get(SUPPORTERS)
    return rec if isinstance(rec, dict) else {}


# --- екран «💛 Підтримати автора» ------------------------------------------------------------------

def screen(lang):
    """(текст, розмітка) — з /start і звідусіль, де раніше були «Тарифи»."""
    from . import telegraph

    jar, card = jar_url(), jar_card()
    # Банка — головна дія (синя): це найкоротший шлях від «хочу підтримати» до «підтримав».
    # Гроші з банки йдуть автору напряму, без посередників — саме це й кажемо.
    how_uk = (f"підтримайте автора <b>напряму</b> — у його банку"
              + (f" (картка банки: <code>{card}</code>)" if card else "")
              + f" або просто напишіть йому, {author()}.") if jar else \
        f"підтримайте автора <b>напряму</b>: напишіть йому, {author()}, і домовтесь, як вам зручно."
    how_en = (f"support the author <b>directly</b> — to their jar"
              + (f" (jar card: <code>{card}</code>)" if card else "")
              + f" or just message them, {author()}.") if jar else \
        f"support the author <b>directly</b>: message them, {author()}, and agree on whatever suits you."
    text = tr(
        lang,
        "💛 <b>Підтримати автора</b>\n\n"
        "Бот тримається на одній людині: сервер, оновлення й нові функції щотижня. Якщо бот допомагає "
        f"вашому клану — {how_uk} Без посередників: уся підтримка йде тому, хто робить бота.\n\n"
        "Сума й час — які вам зручно, це добровільно. Кожного, хто підтримав і погодився, згадуємо на "
        "сторінці подяки.\n\n"
        f"Є ідея, питання чи хочете підключити ще клан або альянс — пишіть {author()}.",
        "💛 <b>Support the author</b>\n\n"
        "The bot is run by one person: the server, updates and new features every week. If the bot helps "
        f"your clan, {how_en} No middlemen: all support goes to the person who makes the bot.\n\n"
        "Any amount, any time — it is voluntary. Everyone who supported and agreed is named on the "
        "thank-you page.\n\n"
        f"Have an idea, a question, or want to connect another clan or an alliance — message {author()}.",
    )
    kb = types.InlineKeyboardMarkup()
    if jar:
        kb.add(styled(types.InlineKeyboardButton(tr(lang, "🫙 Банка на підтримку", "🫙 Support jar"), url=jar),
                      PRIMARY))
    if card:
        # Для тих, у кого інший банк: номер копіюється одним дотиком, а не виписується руками.
        kb.add(types.InlineKeyboardButton(tr(lang, "📋 Скопіювати номер картки банки", "📋 Copy the jar card number"),
                                          copy_text=types.CopyTextButton(card.replace(" ", ""))))
    if STARS_ENABLED:
        kb.row(*[types.InlineKeyboardButton(f"⭐ {n}", callback_data=f"{CB}star_{n}") for n in STAR_AMOUNTS])
    kb.add(styled(types.InlineKeyboardButton(tr(lang, f"✉️ Написати автору {author()}",
                                                f"✉️ Message the author {author()}"), url=author_url()),
                  None if jar else PRIMARY))
    thanks = telegraph.page_button(db, THANKS_KEY, tr(lang, "🙏 Сторінка подяки", "🙏 Thank-you page"))
    if thanks:
        kb.add(thanks)
    return text, kb


# --- зірки Telegram --------------------------------------------------------------------------------

def send_invoice(chat_id, amount, lang):
    title = tr(lang, "Підтримка автора бота", "Support the bot's author")
    desc = tr(lang, "Добровільна підтримка автора бота.", "Voluntary support for the bot's author.")
    bot.send_invoice(chat_id, title, desc, f"{PAYLOAD_PREFIX}{int(amount)}", None, "XTR",
                     [types.LabeledPrice(tr(lang, "Підтримка", "Support"), int(amount))])


@bot.callback_query_handler(func=lambda c: str(c.data or "").startswith(CB + "star_"))
def on_star_button(call):
    from .clan_api import get_private_chat_ui_lang

    lang = get_private_chat_ui_lang(call.from_user.id, getattr(call.from_user, "language_code", None))
    try:
        amount = int(str(call.data).rsplit("_", 1)[1])
    except ValueError:
        amount = 0
    if not STARS_ENABLED or amount not in STAR_AMOUNTS:  # стара кнопка з історії чату — нічого не робимо
        return bot.answer_callback_query(call.id)
    bot.answer_callback_query(call.id)
    try:
        send_invoice(call.message.chat.id, amount, lang)
    except Exception as e:  # noqa: BLE001
        logger.warning("support: рахунок не надіслано: %s", e)
        bot.send_message(call.message.chat.id, tr(lang, f"⚠️ Не вийшло. Напиши автору: {author()}",
                                                  f"⚠️ That failed. Message the author: {author()}"))


@bot.pre_checkout_query_handler(func=lambda q: str(q.invoice_payload or "").startswith(PAYLOAD_PREFIX))
def on_pre_checkout(query):
    bot.answer_pre_checkout_query(query.id, ok=True)


def record(uid, name, stars=None, note=None, now=None):
    """Запис підтримки. Повертає запис людини."""
    store = db.setdefault(SUPPORTERS, {})
    rec = store.setdefault(str(uid), {"name": name, "show": None, "items": []})
    if name:
        rec["name"] = name
    item = {"ts": int(now or time.time())}
    if stars:
        item["stars"] = int(stars)
    if note:
        item["note"] = str(note)[:120]
    rec["items"].append(item)
    return rec


def _consent_kb(lang):
    return types.InlineKeyboardMarkup().row(
        types.InlineKeyboardButton(tr(lang, "🙏 Так, згадайте мене", "🙏 Yes, mention me"), callback_data=CB + "show_1"),
        types.InlineKeyboardButton(tr(lang, "Ні, анонімно", "No, anonymously"), callback_data=CB + "show_0"))


@bot.message_handler(content_types=["successful_payment"])
def on_paid(message):
    from .clan_api import get_private_chat_ui_lang

    pay = message.successful_payment
    if not str(getattr(pay, "invoice_payload", "") or "").startswith(PAYLOAD_PREFIX):
        return
    u = message.from_user
    lang = get_private_chat_ui_lang(u.id, getattr(u, "language_code", None))
    name = ("@" + u.username) if getattr(u, "username", None) else (u.first_name or str(u.id))
    stars = int(getattr(pay, "total_amount", 0) or 0)
    rec = record(u.id, name, stars=stars)
    save_db(db)
    logger.info("support: %s підтримав(ла) на %s ⭐", u.id, stars)
    ask = rec.get("show") is None
    bot.send_message(u.id, tr(lang, "💛 <b>Дякую!</b> Це справді допомагає боту жити й рости.",
                              "💛 <b>Thank you!</b> It really helps the bot live and grow.")
                     + ("\n\n" + tr(lang, "Згадати тебе на сторінці подяки? Лише ім'я, без суми.",
                                    "Mention you on the thank-you page? Just the name, no amount.") if ask else ""),
                     parse_mode="HTML", reply_markup=_consent_kb(lang) if ask else None)
    try:
        bot.send_message(int(OWNER_ID), f"💛 {html.escape(name)} підтримав(ла): ⭐ {stars}")
    except Exception as e:  # noqa: BLE001
        logger.info("support: власнику не сказали: %s", e)


@bot.callback_query_handler(func=lambda c: str(c.data or "") in (CB + "show_1", CB + "show_0"))
def on_consent(call):
    from .clan_api import get_private_chat_ui_lang

    lang = get_private_chat_ui_lang(call.from_user.id, getattr(call.from_user, "language_code", None))
    rec = supporters().get(str(call.from_user.id))
    if not rec:
        return bot.answer_callback_query(call.id)
    rec["show"] = call.data.endswith("_1")
    save_db(db)
    bot.answer_callback_query(call.id)
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    if rec["show"]:
        url = publish_thanks()
        bot.send_message(call.from_user.id, tr(lang, "🙏 Додано на сторінку подяки.", "🙏 Added to the thank-you page.")
                         + (f"\n{url}" if url else ""), disable_web_page_preview=True)


# --- сторінка подяки -------------------------------------------------------------------------------

def thanks_names():
    """Імена тих, хто погодився, — у порядку першої підтримки. Без сум: подяка, а не рейтинг."""
    rows = []
    for rec in supporters().values():
        if rec.get("show") and rec.get("name"):
            first = min((i.get("ts") or 0) for i in rec.get("items") or [{"ts": 0}])
            rows.append((first, str(rec["name"])))
    return [n for _ts, n in sorted(rows)]


def thanks_blocks():
    names = thanks_names()
    return [
        ("p", "Бот для кланів Clash Royale живе завдяки людям нижче — тим, хто підтримав автора."),
        ("p", "Це подяка — і ми дякуємо у відповідь."),
        ("h3", "Дякуємо 💛"),
        ("ul", names) if names else ("p", "Тут поки порожньо — можете стати першими."),
        ("hr", None),
        ("p", f"Підтримати автора — напряму: [банка]({jar_url() or author_url()}) або напишіть йому, "
              f"{author()}. Або в боті: /start → «💛 Підтримати автора»."),
    ]


def publish_thanks():
    """Оновити сторінку подяки. Адреса або None (telegra.ph не відповів — нічого страшного)."""
    from . import telegraph
    from .handlers_commands import _bot_username

    url, why = telegraph.publish(db, THANKS_KEY, "Дякуємо тим, хто підтримав бота", thanks_blocks(),
                                 _bot_username())
    if why:
        logger.info("support: сторінку подяки не оновлено: %s", why)
    else:
        save_db(db)
    return url


# --- команди власника й /paysupport ----------------------------------------------------------------

def _owner_private(m):
    return m.chat.type == "private" and is_bot_owner(m.from_user.id)


def _arg(m):
    parts = (m.text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


@bot.message_handler(commands=["paysupport"])
def paysupport_cmd(message):
    """Telegram вимагає від ботів, що приймають зірки, команду /paysupport."""
    from .clan_api import get_private_chat_ui_lang

    lang = get_private_chat_ui_lang(message.from_user.id, getattr(message.from_user, "language_code", None))
    bot.send_message(message.chat.id, tr(
        lang, f"💛 Підтримка автора добровільна й нічого не змінює в боті. Питання щодо платежу чи "
              f"повернення зірок — напишіть автору: {author()}.",
        f"💛 Supporting the author is voluntary and changes nothing in the bot. Questions about a payment "
        f"or a refund of stars — message the author: {author()}."))


@bot.message_handler(commands=["support_jar"], func=_owner_private)
def jar_cmd(message):
    """/support_jar https://send.monobank.ua/jar/… — або off."""
    arg = _arg(message)
    rec = _settings_for_write()
    if arg.lower() in ("off", "-", "ні"):
        rec["jar_url"] = None  # саме None, а не видалити: інакше повернулась би типова банка
        reply = "🫙 Банку прибрано з екрана підтримки."
    elif arg.lower() in ("default", "типова"):
        rec.pop("jar_url", None)
        reply = f"🫙 Типова банка: {DEFAULT_JAR_URL}"
    elif arg.startswith("https://"):
        rec["jar_url"] = arg
        reply = f"🫙 Банка: {arg}"
    else:
        reply = f"Формат: /support_jar https://… або /support_jar off\nЗараз: {jar_url() or 'немає'}"
    save_db(db)
    bot.send_message(message.chat.id, reply, disable_web_page_preview=True)


@bot.message_handler(commands=["sponsor"], func=_owner_private)
def sponsor_cmd(message):
    """/sponsor Текст | https://посилання — рядок і кнопка під постом мети тижня. /sponsor off — прибрати."""
    arg = _arg(message)
    rec = _settings_for_write()
    if arg.lower() in ("off", "-", "ні"):
        rec.pop("sponsor", None)
        reply = "🤝 Спонсора прибрано."
    elif "|" in arg and arg.split("|", 1)[1].strip().startswith("https://"):
        text, url = (x.strip() for x in arg.split("|", 1))
        rec["sponsor"] = {"text": text[:80], "url": url}
        reply = f"🤝 Спонсор: {text[:80]} → {url}\nЗ'явиться під найближчим постом мети тижня."
    else:
        sp = sponsor()
        reply = ("Формат: /sponsor Текст | https://посилання — або /sponsor off\n"
                 f"Зараз: {sp['text'] + ' → ' + sp['url'] if sp else 'немає'}")
    save_db(db)
    bot.send_message(message.chat.id, reply, disable_web_page_preview=True)


@bot.message_handler(commands=["thanks"], func=_owner_private)
def thanks_cmd(message):
    """/thanks Ім'я — додати на сторінку подяки того, хто підтримав повз бота (банка, переказ)."""
    name = _arg(message)[:40]
    if not name:
        names = thanks_names()
        return bot.send_message(message.chat.id, "Формат: /thanks Ім'я\nНа сторінці зараз: "
                                + (", ".join(names) if names else "нікого"))
    rec = record(f"m_{int(time.time())}", name, note="вручну")
    rec["show"] = True
    save_db(db)
    url = publish_thanks()
    bot.send_message(message.chat.id, f"🙏 Додано: {name}" + (f"\n{url}" if url else ""),
                     disable_web_page_preview=True)
