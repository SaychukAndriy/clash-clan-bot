"""
📢 Канал новин бота @crclanhelper_news (12.10.2026, власник).

Що туди йде:
- 📌 пост-знайомство (що за бот, для кого, корисні посилання, контакт) — закріплений;
- 🏆 мета КВ щосереди 12:00 за Києвом — картинка топ-3 сетів (weekly_meta.render) і підпис, де КОЖНА з 12
  колод — посилання «скопіювати в гру»; кнопки «Сет N» ведуть у бота на цей сет;
- 🎁 безкоштовні нагороди — тією ж розсилкою, що й у чати кланів (freebies_bot.broadcast), після «✅ Розіслати»;
- 🆕 «Що нового» — дайджест оновлень.

Публічний канал — тож усе, крім халяви (її власник і так підтверджує), спершу приходить власнику в приват
ЧЕРНЕТКОЮ: точно той пост, що піде в канал, і під ним «✅ Опублікувати / ✖️ Пропустити». Мету можна
перевести в автомат кнопкою «✅ і далі без питань». Команда `/channel` — лише власник, лише приват.
"""
import html
import io
import secrets
import time
from datetime import datetime, timezone

from telebot import types

from .logging_config import module_logger

logger = module_logger(__name__)

CHANNEL_DEFAULT = "@crclanhelper_news"
KEY = "news_channel"
CB = "nch_"
TZ = "Europe/Kyiv"
DRAFTS_KEEP = 20
CONTACT = "@mc_ny"


# ------------------------------------------------------------------ стан
def state(dbx):
    st = dbx.setdefault(KEY, {})
    st.setdefault("drafts", {})
    return st


# Що публікується без чернетки: мета — `meta_auto` (як доти), рубрики (clan_bot/channel_rubrics.py) — `auto`.
AUTO_DONE = {"meta": "🔁 Мета далі йтиме щосереди сама.", "gem": "🔁 «Недооцінений сет» далі йтиме щоп'ятниці сам.",
             "upgrade": "🔁 «Що качати» далі йтиме щонеділі сам.", "counter": "🔁 «Контра тижня» далі йтиме щовівторка сама.",
             "uarank": "🔁 «Рух рейтингу» далі йтиме щопонеділка сам.",
             "gamenews": "🔁 Новини гри далі йтимуть у канал самі, з машинним перекладом."}


# 🤖 Повністю автоматично (власник 13.10.2026: «я би хотів, аби воно було повністю автоматичне»): усе йде
# в канал саме — мета, рубрики, новини з news/ у свій час (без дати — за NEWS_DELAY_MIN). Власнику — лише
# «📅 Заплановано … ✖️ Скасувати» і «✅ Вийшло». Вимкнути — перемикач у /channel; тоді знову чернетки на ✅.
FULL_AUTO_DEFAULT = True
NEWS_DELAY_MIN = 30


def full_auto(dbx):
    return bool(state(dbx).get("full_auto", FULL_AUTO_DEFAULT))


def is_auto(dbx, kind):
    if full_auto(dbx):
        return True
    st = state(dbx)
    return bool(st.get("meta_auto")) if kind == "meta" else bool((st.get("auto") or {}).get(kind))


def notify_out(bot, owner_id, what, url):
    """Коротко власнику: що вийшло в канал (повний автомат — щоб бачив, а не дізнавався з каналу)."""
    try:
        bot.send_message(owner_id, f"✅ Вийшло в канал: {what}" + (f"\n{url}" if url else ""),
                         disable_web_page_preview=True)
    except Exception:  # noqa: BLE001
        pass


def set_auto(dbx, kind, on=True):
    st = state(dbx)
    if kind == "meta":
        st["meta_auto"] = on
    else:
        st.setdefault("auto", {})[kind] = on


def channel(dbx):
    return state(dbx).get("chat") or CHANNEL_DEFAULT


def mention(dbx, lang, kb=None):
    """
    Згадка про канал під тим, що й так приходить у чати кланів (мета щосереди, халява) — варіант 2 власника
    12.10.2026: без окремих повідомлень. Лише українською: канал український. Повертає (рядок, клавіатура).
    """
    url = channel_link(dbx)
    if lang == "en" or not url:
        return "", kb
    kb = kb or types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("📢 Канал новин: мета, халява, оновлення", url=url))
    return "📢 Мета КВ, халява й новини бота — у каналі " + str(channel(dbx)), kb


def channel_link(dbx):
    ch = str(channel(dbx))
    return f"https://t.me/{ch.lstrip('@')}" if ch.startswith("@") else ""


# ------------------------------------------------------------------ посилання
def deck_link(d):
    """«Скопіювати в гру» — той самий формат, що dkLink у застосунку."""
    ids = [int(i) for i in d.get("ids") or []]
    lvl = {}
    for e in d.get("evo") or []:
        try:
            lvl[int(e[0])] = int(e[1])
        except (TypeError, ValueError, IndexError):
            continue
    u = ("https://link.clashroyale.com/deck/en/?deck=" + ";".join(map(str, ids))
         + "&slots=" + ";".join(str(lvl.get(i, 0)) for i in ids))
    tt = d.get("tt")
    return u + (f"&tt={int(tt)}" if tt else "")


def visible_len(text):
    """
    Довжина так, як її рахує Telegram для ліміту підпису (1024): ПІСЛЯ розбору HTML — без тегів і адрес
    посилань, у UTF-16 (емодзі важать 2).
    """
    import re

    plain = html.unescape(re.sub(r"<[^>]+>", "", text or ""))
    return len(plain.encode("utf-16-le")) // 2


def _app(bot_username, param):
    return f"https://t.me/{bot_username}?startapp={param}"


# ------------------------------------------------------------------ 🏆 мета
def meta_caption(sets, catalog):
    from .war_insights import deck_name
    from .weekly_meta import player_link, power_text, t100_mark

    medals = ("🥇", "🥈", "🥉")
    n_t100 = sum(1 for s in sets[:3] if s.get("_src") == "t100")
    sub = ("Гравці, що фінішували в топ-100 світу (🏆), і найсильніший сет топ-50 кланів КВ."
           if n_t100 else "Сети найкращих гравців топ-50 кланів КВ світу.")
    out = ["🏆 <b>Мета КВ тижня</b> · топ-3 сети", sub + " Тапни назву колоди — вона скопіюється в гру.", ""]
    for n, s in enumerate(sets[:3]):
        res = f"{power_text(s, True)} · {s.get('wins', 0)}–{s.get('decided', 0) - s.get('wins', 0)}"
        mark = t100_mark(s) + (" 👑" if s.get("ult") else "") + (f" 🏆#{s['top_rank']}" if s.get("top_rank") else "")
        out.append(f"{medals[n]} <b>Сет {n + 1}</b> — {player_link(s)}{mark} · {res}")
        for k, d in enumerate(s.get("decks") or [], 1):
            out.append(f"{k}. <a href=\"{html.escape(deck_link(d))}\">{html.escape(deck_name(d.get('ids'), catalog))}</a>")
        out.append("")
    out.append("🎯 Сет під твої картки й рівні — кнопкою нижче, у боті.")
    return "\n".join(out)


def meta_keyboard(sets, bot_username):
    kb = types.InlineKeyboardMarkup()
    if not bot_username:
        return kb
    from .weekly_meta import set_param

    kb.row(*[types.InlineKeyboardButton(f"🃏 Сет {n}", url=_app(bot_username, f"g_decks_{set_param(s, n) if s.get('_src') else 'M' + str(s.get('_wi', n - 1) + 1)}"))
             for n, s in enumerate(sets[:3], 1)])
    kb.add(types.InlineKeyboardButton("🎯 Сет під мої картки", url=_app(bot_username, "g_decks_MY")))
    # 🔔 підписка на мету в приват (clan_bot/meta_subs.py, 24.11.2026) — з каналу в бота
    kb.add(types.InlineKeyboardButton("🔔 Надсилати мету мені щосереди", url=f"https://t.me/{bot_username}?start=metaon"))
    kb.add(types.InlineKeyboardButton("🤖 Бот для твого клану", url=f"https://t.me/{bot_username}?start=connect_ch"))
    return kb


# Хештеги (власник, 13.10.2026): у каналі тап по хештегу показує всі такі пости — мету минулих тижнів,
# усі халяви, усі оновлення. Дописуємо ПІСЛЯ обрізання підпису, щоб вони не загубились.
TAG_META = "#мета_кв #сети_кв"
TAG_FREEBIE = "#халява"
TAG_NEWS = "#оновлення"


def with_tags(text, tags):
    return f"{text}\n\n{tags}" if tags and tags not in text else text


def meta_post(bot_username, now=None):
    """(png, caption, kb) або None, коли знімок мети порожній чи старий."""
    from . import archive_store, weekly_meta

    png, _text, sets = weekly_meta.build("uk", now=now)
    if not sets:
        return None
    catalog = (archive_store.deck_meta() or {}).get("catalog") or {}
    text = meta_caption(sets, catalog)
    if visible_len(text) > 1000:     # підпис до фото ≤ 1024; різати HTML посередині не можна — без підказки
        text = text.rsplit("\n\n", 1)[0]
    return png, with_tags(text, TAG_META), meta_keyboard(sets, bot_username)


# ------------------------------------------------------------------ 📌 знайомство
def _guides(dbx):
    pages = ((dbx.get("telegraph") or {}).get("pages") or {})

    def url(k):
        v = pages.get(k)
        return v.get("url") if isinstance(v, dict) else (v if isinstance(v, str) else None)
    return [(t, url(k)) for k, t in (("first", "Перші 15 хвилин: підключаємо бота до клану"),
                                     ("staff", "Гайд для сорука й лідера"),
                                     ("player", "Гайд для гравця"),
                                     ("decks", "Колоди й мета КВ"),
                                     ("war", "КВ у боті: бій, дуель, захист")) if url(k)]


def intro_text(dbx, bot_username):
    links = "\n".join(f"• <a href=\"{html.escape(u)}\">{html.escape(t)}</a>" for t, u in _guides(dbx))
    bot_line = f"• Бот: @{bot_username}\n" if bot_username else ""
    # 12.10.2026 (власник): не наголошувати «безкоштовно» — замість цього «спробуй і напиши» та підтримка
    # банкою. Підтримка добровільна й нічого не вмикає (Fan Content Policy, CLAUDE.md «Тарифів немає»).
    return (
        "👑 <b>CR Clan Helper</b> — помічник для кланів Clash Royale у КВ\n\n"
        "<b>Що це.</b> Telegram-бот і застосунок, які беруть на себе рутину клану у війні (КВ): хто не відіграв "
        "колоди, нагадування, аналітика, сети під твої картки.\n\n"
        "<b>🛡 Лідерам і сорукам</b>\n"
        "• перевірка КВ і тег тих, хто не відіграв, — за розкладом\n"
        "• аналітика й рейтинг гравців за 5 тижнів, табель пропусків\n"
        "• захист човна, ротація між кланами альянсу, приймальня для новачків\n"
        "• усе налаштовується в застосунку, без команд\n\n"
        "<b>🎮 Гравцям</b>\n"
        "• нагадування про КВ у приват\n"
        "• «📬 Тиждень гравця» щопонеділка й «🎯 План на війну» щосереди\n"
        "• мета КВ, сети під твої картки, «Скласти сет» і поділитися ним\n\n"
        "<b>📢 У цьому каналі</b>\n"
        "мета КВ щосереди з топ-3 сетами, безкоштовні нагороди з магазину й новини бота.\n\n"
        "<b>🚀 Як почати</b>\n"
        + (f"Напиши боту @{bot_username} /start і розпочни підключення клану — це займає 15 хвилин. " if bot_username
           else "Напиши боту /start і розпочни підключення клану — це займає 15 хвилин. ")
        + f"І обов'язково напиши автору — {CONTACT}: допоможу з налаштуванням, підключу альянс, вислухаю "
        "ідеї.\n\n"
        "<b>💛 Підтримка</b>\n"
        "Бот живе завдяки кланам, які ним користуються: сервер, оновлення й нові функції щотижня. Якщо бот "
        "допомагає твоєму клану — підтримай проєкт, кожна гривня йде на розвиток.\n\n"
        "<b>🔗 Корисне</b>\n" + bot_line + links + "\n\n"
        "<i>Неофіційний фан-проєкт, не пов'язаний із Supercell і не схвалений нею.</i>"
    )


def intro_keyboard(bot_username):
    kb = types.InlineKeyboardMarkup()
    if bot_username:
        kb.row(types.InlineKeyboardButton("🤖 Відкрити бота", url=f"https://t.me/{bot_username}?start=ch"),
               types.InlineKeyboardButton("🔌 Підключити клан", url=f"https://t.me/{bot_username}?start=connect_ch"))
        kb.add(types.InlineKeyboardButton("📖 Гайд у застосунку", url=_app(bot_username, "g_guide_intro")))
    from .support import jar_url

    jar = jar_url()
    write = types.InlineKeyboardButton("✉️ Написати автору", url=f"https://t.me/{CONTACT.lstrip('@')}")
    if jar:
        kb.row(types.InlineKeyboardButton("💛 Підтримати", url=jar), write)
    else:
        kb.add(write)
    return kb


# ------------------------------------------------------------------ 🆕 що нового
# Новини — файлами в репозиторії (`news/<дата-назва>.json` + картинка поруч): їх готують разом із кодом
# (текст + знімки з жовтою рамкою — scripts/shoot.mjs і scripts/news_card.py). Після деплою бот сам шле
# власнику чернетку кожної нової новини — раз (`drafted`); у канал вона йде лише після «✅».
NEWS_DIR = __import__("pathlib").Path(__file__).resolve().parent.parent / "news"


def news_at(item):
    """Коли новина має вийти (aware datetime за Києвом) або None — одразу / битий час."""
    after = str(item.get("after") or "").strip()
    if not after:
        return None
    from zoneinfo import ZoneInfo

    try:
        return datetime.strptime(after, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/Kyiv"))
    except ValueError:
        return None


WD_UK = ("пн", "вт", "ср", "чт", "пт", "сб", "нд")


def when_text(ts):
    """«чт 15.10, 18:00» за Києвом."""
    from zoneinfo import ZoneInfo

    d = datetime.fromtimestamp(ts, ZoneInfo("Europe/Kyiv"))
    return f"{WD_UK[d.weekday()]} {d:%d.%m}, {d:%H:%M}"


def news_due(item, now=None):
    """
    Серія постів (власник, 13.10.2026): великий пак розтягуємо на 2–3 пости — у файлі поле
    "after": "2026-10-15 18:00" (за Києвом). До цього часу чернетка власнику не йде; далі — як завжди,
    публікує лише його ✅. Без поля — одразу.
    """
    after = str(item.get("after") or "").strip()
    if not after:
        return True
    from zoneinfo import ZoneInfo

    try:
        at = datetime.strptime(after, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/Kyiv"))
    except ValueError:
        return True                 # битий час — не тримаємо новину вічно
    return (now or datetime.now(timezone.utc)) >= at


def news_items():
    """[(id, {"text", "image"?, "after"?})] від найстаршої; биті файли пропускаємо."""
    import json

    out = []
    for f in sorted(NEWS_DIR.glob("*.json")) if NEWS_DIR.is_dir() else []:
        try:
            item = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(item, dict) and item.get("text"):
            out.append((f.stem, item))
    return out


def _news_photo(item):
    img = item.get("image")
    path = NEWS_DIR / img if img else None
    return path.read_bytes() if path and path.is_file() else None


def send_news_draft(bot, dbx, owner_id, nid, item, now=None):
    u = _bot_username()
    at = news_at(item)
    future = at and not news_due(item, now)
    return send_draft(bot, dbx, owner_id, "news", with_tags(item["text"], item.get("tags", TAG_NEWS)),
                      digest_keyboard(u), photo=_news_photo(item), at=at.timestamp() if future else None)


def _title(text):
    """Перший рядок поста без HTML — для «📅 Заплановано: …»."""
    import re

    return re.sub(r"<[^>]+>", "", (text or "").split("\n", 1)[0]).strip()[:80]


def send_preview(bot, dbx, chat, did):
    """Запланований пост — у `chat` таким, яким вийде, і «☝️ Так вийде …» з «👁 / ✖️». False — поста вже немає."""
    d = (state(dbx).get("scheduled") or {}).get(did)
    if not d:
        return False
    kb = types.InlineKeyboardMarkup.de_json(d["kb"]) if d.get("kb") else None
    photo = d.get("photo") or (_news_photo({"image": d["news_image"]}) if d.get("news_image") else None)
    _send(bot, chat, d["text"], kb, io.BytesIO(photo) if isinstance(photo, bytes) else photo, d.get("preview"))
    bot.send_message(chat, f"☝️ Так вийде {when_text(d['at'])}.", reply_markup=_sched_kb(did))
    return True


def _sched_kb(did):
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("👁 Показати", callback_data=f"{CB}prev_{did}"),
           types.InlineKeyboardButton("✖️ Скасувати", callback_data=f"{CB}unsch_{did}"))
    return kb


def schedule_news(bot, dbx, owner_id, nid, item, now=None):
    """Повний автомат: новина — одразу в розклад; власнику один рядок із «👁 / ✖️»."""
    u = _bot_username()
    now_ts = (now or datetime.now(timezone.utc)).timestamp()
    at = news_at(item)
    at_ts = int(max(at.timestamp(), now_ts) if at else now_ts + NEWS_DELAY_MIN * 60)
    did = secrets.token_hex(4)
    d = {"kind": "news", "text": with_tags(item["text"], item.get("tags", TAG_NEWS)),
         "kb": digest_keyboard(u).to_dict(), "news_image": item.get("image"), "at": at_ts, "ts": int(now_ts)}
    state(dbx).setdefault("scheduled", {})[did] = d
    bot.send_message(owner_id, f"📅 Заплановано: {_title(d['text'])} — {when_text(at_ts)}. Вийде в канал сам.",
                     reply_markup=_sched_kb(did))
    return did


def post_photo_auto(bot, dbx, owner_id, kind, text, png, kb=None):
    """
    Пост із картинкою (баланс, підсилені картки — clan_bot/season_cards.py): у повному автоматі — власнику сам пост
    (заодно Telegram дає file_id картинки) і «📅 Заплановано … 👁 / ✖️», за NEWS_DELAY_MIN хв — у канал; інакше —
    звичайна чернетка на ✅.
    """
    if not full_auto(dbx):
        return send_draft(bot, dbx, owner_id, kind, text, kb, photo=png)
    msg = bot.send_photo(owner_id, io.BytesIO(png), caption=text, parse_mode="HTML", reply_markup=kb)
    did = secrets.token_hex(4)
    at = int(time.time()) + NEWS_DELAY_MIN * 60
    state(dbx).setdefault("scheduled", {})[did] = {
        "kind": kind, "text": text, "kb": kb.to_dict() if kb else None, "at": at, "ts": int(time.time()),
        "photo": msg.photo[-1].file_id if getattr(msg, "photo", None) else None}
    bot.send_message(owner_id, f"☝️ 📅 Заплановано в канал: {_title(text)} — {when_text(at)}. Вийде сам.",
                     reply_markup=_sched_kb(did))
    return did


def _adopt_drafts(dbx):
    """Повний автомат: чернетки з датою, що вже чекали на «📅», — у розклад без кнопок."""
    st = state(dbx)
    moved = 0
    for did in [k for k, v in st["drafts"].items() if v.get("at")]:
        st.setdefault("scheduled", {})[did] = st["drafts"].pop(did)
        moved += 1
    return moved


def run_scheduled(bot, dbx, save, owner_id, now=None):
    """Заплановані пости (📅): час настав — у канал, власнику коротко «вийшов». Один за тік."""
    moved = _adopt_drafts(dbx) if full_auto(dbx) else 0
    if moved:
        save(dbx)
        try:
            bot.send_message(owner_id, f"🤖 Повний автомат: {moved} чернеток із датою — у розкладі, вийдуть самі. "
                             "Список і «✖️ Скасувати» — /channel → «📅 Заплановані пости».")
        except Exception:  # noqa: BLE001
            pass
    sch = state(dbx).setdefault("scheduled", {})
    now_ts = (now or datetime.now(timezone.utc)).timestamp()
    for did, d in sorted(sch.items(), key=lambda kv: kv[1].get("at", 0)):
        if now_ts < d.get("at", 0):
            continue
        sch.pop(did, None)
        save(dbx)                   # ДО публікації: збій чи перезапуск не продублює пост у каналі
        try:
            kb = types.InlineKeyboardMarkup.de_json(d["kb"]) if d.get("kb") else None
            photo = d.get("photo") or (_news_photo({"image": d["news_image"]}) if d.get("news_image") else None)
            url = publish(bot, dbx, d["text"], kb, photo, d.get("pin"), d.get("preview"))
            notify_out(bot, owner_id, _title(d["text"]), url)
            logger.info("news_channel: запланований пост %s вийшов: %s", did, url)
        except Exception as e:  # noqa: BLE001
            logger.warning("news_channel: запланований пост %s не вийшов: %s", did, e)
            try:
                bot.send_message(owner_id, f"⚠️ Запланований пост не вийшов: {e}"[:300])
            except Exception:  # noqa: BLE001
                pass
        return True
    return False


def run_news_tick(bot, dbx, save, owner_id, now=None):
    """
    Новини з news/: файл без "after" (чи вже настав) — чернетка «✅ / ✖️»; майбутній — ОДРАЗУ чернеткою з
    «📅 Запланувати на …» (власник 13.10.2026: затвердити пак наперед і не чекати біля телефона). По одній
    за тік, кожна раз.
    """
    if run_scheduled(bot, dbx, save, owner_id, now):
        return True
    st = state(dbx)
    done = st.setdefault("drafted", [])
    for nid, item in news_items():
        if nid in done:
            continue
        # Позначка ПІСЛЯ надсилання (13.10.2026): старий процес під час деплою встиг надіслати пост, а кнопок
        # «✅ / ✖️» — ні, бо його вимкнули посередині; позначка вже стояла, і чернетка лишилась без кнопок.
        # Тепер обірвана чернетка прийде наново з новим процесом. Збій Telegram (виняток) теж позначаємо —
        # щоб не слати ту саму щопівхвилини.
        try:
            if full_auto(dbx):
                schedule_news(bot, dbx, owner_id, nid, item, now=now)
                logger.info("news_channel: новина %s — у розклад (автомат)", nid)
            else:
                send_news_draft(bot, dbx, owner_id, nid, item, now=now)
                logger.info("news_channel: чернетка новини %s — власнику", nid)
        except Exception as e:  # noqa: BLE001
            logger.warning("news_channel: чернетка %s не надіслана: %s", nid, e)
        done.append(nid)
        del done[:-100]
        save(dbx)
        return True
    return False


DIGEST_EXAMPLE = (
    "🆕 <b>Що нового в боті</b>\n\n"
    "📤 <b>Поділитися сетом.</b> Склав сет — надішли другу фото з колодами: він скопіює їх кнопками 1️⃣–4️⃣ "
    "або відкриє в боті й підбере заміну під свої картки.\n"
    "👉 КВ-колоди → «Скласти сет» → «📤 Поділитися»\n\n"
    "👤 <b>Колода під тімейта.</b> Кнопка «👤 Я ▾» угорі КВ-колод: обери тімейта або введи тег — уся вкладка "
    "порахується під його прокачку, а готовий сет надішлеш йому.\n\n"
    "📖 <b>Як читати аналітику.</b> Під /rating — кнопка з таблицею «аналітика → медалі за день, тиждень "
    "і 5 тижнів». Межі кольорів кожен клан задає сам.\n\n"
    "⏰ <b>Кінець дня КВ — сам.</b> Бот стежить, коли гра справді перемикає день у твоєму клані, і сам "
    "підлаштовує нагадування — навіть коли з новим сезоном час зсувається."
)


def digest_keyboard(bot_username):
    kb = types.InlineKeyboardMarkup()
    if bot_username:
        kb.row(types.InlineKeyboardButton("📖 Гайд", url=_app(bot_username, "g_guide_intro")),
               types.InlineKeyboardButton("🤖 Відкрити бота", url=f"https://t.me/{bot_username}?start=ch"))
    return kb


# ------------------------------------------------------------------ чернетки
# Картинка над знайомством (12.10.2026): колаж «Що вміє CR Clan Helper» з жовтими рамками
# (scripts/shoot.mjs + scripts/news_card.py). Не фото з підписом — підпис до фото ≤ 1024, а знайомство
# довше й із кнопками; тому велике прев'ю посилання НАД текстом (ліміт тексту 4096).
INTRO_IMAGE = "channel-intro.jpg"
INTRO_IMAGE_VER = "1"           # міняти разом із картинкою: Telegram кешує прев'ю за адресою


def intro_preview_url():
    from .config_runtime import MINIAPP_URL

    return f"{MINIAPP_URL}/guide-img/{INTRO_IMAGE}?v={INTRO_IMAGE_VER}" if MINIAPP_URL else None


def _send(bot, chat, text, kb, photo=None, preview=None):
    if photo is not None:
        return bot.send_photo(chat, photo, caption=text, parse_mode="HTML", reply_markup=kb)
    if preview:
        return bot.send_message(chat, text, parse_mode="HTML", reply_markup=kb,
                                link_preview_options=types.LinkPreviewOptions(
                                    url=preview, prefer_large_media=True, show_above_text=True))
    return bot.send_message(chat, text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)


def send_draft(bot, dbx, owner_id, kind, text, kb, photo=None, pin=False, preview=None, extra=None, at=None):
    """Точний вигляд поста — власнику, і під ним «✅ Опублікувати / ✖️ Пропустити». Повертає id чернетки."""
    msg = _send(bot, owner_id, text, kb, io.BytesIO(photo) if isinstance(photo, bytes) else photo, preview)
    did = secrets.token_hex(4)
    drafts = state(dbx)["drafts"]
    drafts[did] = {"kind": kind, "text": text, "kb": kb.to_dict() if kb else None, "pin": bool(pin),
                   "preview": preview,
                   "photo": msg.photo[-1].file_id if getattr(msg, "photo", None) else None, "ts": int(time.time()),
                   **(extra or {}), **({"at": int(at)} if at else {})}
    for old in sorted(drafts, key=lambda k: drafts[k].get("ts", 0))[:-DRAFTS_KEEP]:
        drafts.pop(old, None)
    ctl = types.InlineKeyboardMarkup()
    if at:
        ctl.row(types.InlineKeyboardButton(f"📅 Запланувати на {when_text(at)}", callback_data=f"{CB}sched_{did}"))
        ctl.row(types.InlineKeyboardButton("✅ Опублікувати зараз", callback_data=f"{CB}pub_{did}"),
                types.InlineKeyboardButton("✖️ Пропустити", callback_data=f"{CB}skip_{did}"))
        bot.send_message(owner_id, f"☝️ Чернетка для каналу {channel(dbx)} на {when_text(at)}. Затвердиш зараз — "
                         "вийде сама в цей час.", reply_markup=ctl)
        return did
    ctl.row(types.InlineKeyboardButton("✅ Опублікувати", callback_data=f"{CB}pub_{did}"),
            types.InlineKeyboardButton("✖️ Пропустити", callback_data=f"{CB}skip_{did}"))
    if kind == "gamenews":           # 🎬 машинний переклад — власник може замінити рядок своїм (game_news.py)
        ctl.add(types.InlineKeyboardButton("✏️ Виправити переклад", callback_data=f"{CB}fix_{did}"))
    # новини гри вмикаються окремо: загальний автомат каналу їх не публікує без погляду людини
    already = bool((state(dbx).get("auto") or {}).get(kind)) if kind == "gamenews" else is_auto(dbx, kind)
    if kind in AUTO_DONE and not already:
        ctl.add(types.InlineKeyboardButton("✅ І далі публікувати " + ("мету" if kind == "meta" else "цю рубрику")
                                           + " без питань", callback_data=f"{CB}auto_{did}"))
    bot.send_message(owner_id, f"☝️ Чернетка для каналу {channel(dbx)}" + (" (буде закріплена)" if pin else "")
                     + ". Опублікувати?", reply_markup=ctl)
    return did


def publish(bot, dbx, text, kb, photo=None, pin=False, preview=None):
    """Пост у канал. Повертає посилання на пост або ''."""
    ch = channel(dbx)
    msg = _send(bot, ch, text, kb, photo, preview)
    if pin:
        try:
            bot.pin_chat_message(ch, msg.message_id, disable_notification=True)
        except Exception as e:  # noqa: BLE001 — немає права закріплювати: пост однаково вийшов
            logger.info("news_channel: не закріпилось: %s", e)
    base = channel_link(dbx)
    return f"{base}/{msg.message_id}" if base else ""


def on_callback(bot, dbx, save, call, owner_id):
    def _answer_callback_query_safe(cid, text=None):
        try:
            bot.answer_callback_query(cid, text)
        except Exception:  # noqa: BLE001 — застаріла кнопка: відповідь не критична
            pass

    from .config_runtime import is_bot_owner

    if call.from_user.id != owner_id and not is_bot_owner(call.from_user.id):
        _answer_callback_query_safe(call.id, "Лише власник бота")
        return
    act, _, did = call.data[len(CB):].partition("_")
    if act == "sched":
        d = state(dbx)["drafts"].pop(did, None)
        if not d or not d.get("at"):
            save(dbx)
            _answer_callback_query_safe(call.id, "Цю чернетку вже оброблено")
            return
        state(dbx).setdefault("scheduled", {})[did] = d
        save(dbx)
        _answer_callback_query_safe(call.id, "Заплановано")
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("✖️ Скасувати", callback_data=f"{CB}unsch_{did}"))
        try:
            bot.edit_message_text(f"📅 Заплановано на {when_text(d['at'])} — вийде в канал сам.",
                                  call.message.chat.id, call.message.message_id, reply_markup=kb)
        except Exception:  # noqa: BLE001
            pass
        return
    if act == "prev":
        ok = send_preview(bot, dbx, call.message.chat.id, did)
        _answer_callback_query_safe(call.id, None if ok else "Уже вийшов або скасований")
        return
    if act == "list":
        _answer_callback_query_safe(call.id)
        sch = sorted((state(dbx).get("scheduled") or {}).items(), key=lambda kv: kv[1].get("at", 0))
        if not sch:
            bot.send_message(call.message.chat.id, "📅 Запланованих постів немає.")
            return
        for k, d in sch[:30]:
            bot.send_message(call.message.chat.id, f"📅 {when_text(d['at'])} — {_title(d['text'])}",
                             reply_markup=_sched_kb(k))
        return
    if act == "fullauto":
        st = state(dbx)
        st["full_auto"] = not full_auto(dbx)
        save(dbx)
        _answer_callback_query_safe(call.id, "Повністю автоматично" if st["full_auto"] else "Через чернетки на ✅")
        try:
            bot.edit_message_text(status_text(bot, dbx), call.message.chat.id, call.message.message_id,
                                  parse_mode="HTML", reply_markup=status_keyboard(dbx),
                                  disable_web_page_preview=True)
        except Exception:  # noqa: BLE001
            pass
        return
    if act == "fix":
        d = state(dbx)["drafts"].get(did)
        if not d:
            _answer_callback_query_safe(call.id, "Цю чернетку вже оброблено")
            return
        _answer_callback_query_safe(call.id)
        prompt = bot.send_message(call.message.chat.id, "✏️ Надішли одним повідомленням рядок українською — він стане "
                                                        "текстом поста замість машинного перекладу.")

        def _take(m):
            from . import game_news

            dd = state(dbx)["drafts"].pop(did, None)
            if not dd or not (m.text or "").strip() or (m.text or "").startswith("/"):
                if dd:
                    state(dbx)["drafts"][did] = dd
                bot.send_message(m.chat.id, "Не змінено — натисни «✏️» ще раз і надішли текст.")
                return
            kb = types.InlineKeyboardMarkup.de_json(dd["kb"]) if dd.get("kb") else None
            send_draft(bot, dbx, owner_id, dd.get("kind") or "gamenews", game_news.fix_text(dd, m.text), kb,
                       preview=dd.get("preview"), extra={k: dd[k] for k in ("item",) if k in dd})
            save(dbx)
            _edit(bot, call, "✏️ Виправлено — нова чернетка нижче.")

        bot.register_next_step_handler(prompt, _take)
        return
    if act == "unsch":
        d = state(dbx).setdefault("scheduled", {}).pop(did, None)
        save(dbx)
        _answer_callback_query_safe(call.id, "Скасовано" if d else "Уже вийшов або скасований")
        _edit(bot, call, "✖️ Скасовано — у канал не піде." if d else "Цей пост уже вийшов або скасований.")
        return
    if act in ("pub", "skip", "auto"):
        d = state(dbx)["drafts"].pop(did, None)
        save(dbx)
        if not d:
            _answer_callback_query_safe(call.id, "Цю чернетку вже оброблено")
            return
        if act == "skip":
            _answer_callback_query_safe(call.id, "Пропущено")
            _edit(bot, call, "✖️ Пропущено — у канал не пішло.")
            return
        if act == "auto":
            set_auto(dbx, d.get("kind") or "meta")
            save(dbx)
        try:
            kb = types.InlineKeyboardMarkup.de_json(d["kb"]) if d.get("kb") else None
            url = publish(bot, dbx, d["text"], kb, d.get("photo"), d.get("pin"), d.get("preview"))
        except Exception as e:  # noqa: BLE001
            logger.warning("news_channel: не опубліковано: %s", e)
            _answer_callback_query_safe(call.id, "Не вийшло — дивись лог")
            _edit(bot, call, f"⚠️ Не опубліковано: {html.escape(str(e))[:200]}")
            return
        if d.get("key"):                 # рубрика: цей сет більше не повторюємо найближчі тижні
            from .channel_rubrics import remember

            remember(dbx, d.get("kind"), d["key"])
            save(dbx)
        _answer_callback_query_safe(call.id, "Опубліковано")
        _edit(bot, call, "✅ Опубліковано" + (f": {url}" if url else "")
              + ("\n" + AUTO_DONE.get(d.get("kind"), AUTO_DONE["meta"]) if act == "auto" else ""))
        return
    if act == "test":
        _answer_callback_query_safe(call.id)
        send_test(bot, dbx, save, owner_id, did)
        return
    if act == "metaauto":
        st = state(dbx)
        st["meta_auto"] = not st.get("meta_auto")
        save(dbx)
        _answer_callback_query_safe(call.id, "Мета: автоматично" if st["meta_auto"] else "Мета: через чернетку")
        try:
            bot.edit_message_text(status_text(bot, dbx), call.message.chat.id, call.message.message_id,
                                  parse_mode="HTML", reply_markup=status_keyboard(dbx),
                                  disable_web_page_preview=True)
        except Exception:  # noqa: BLE001
            pass


def _edit(bot, call, text):
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, disable_web_page_preview=True)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ /channel
def _bot_username():
    from .handlers_commands import _bot_username as f

    return f()


def status_text(bot, dbx):
    ch = channel(dbx)
    try:
        me = bot.get_me()
        m = bot.get_chat_member(ch, me.id)
        rights = (f"бот — {m.status}, публікувати: {'✅' if getattr(m, 'can_post_messages', False) else '❌'}, "
                  f"редагувати: {'✅' if getattr(m, 'can_edit_messages', False) else '❌'}")
    except Exception as e:  # noqa: BLE001
        rights = f"⚠️ не бачу каналу: {html.escape(str(e))[:120]}"
    st = state(dbx)
    auto = full_auto(dbx)
    mode = ("🤖 <b>Повністю автоматично</b>: усе виходить саме, тобі — «📅 Заплановано» і «✅ Вийшло».\n\n"
            if auto else "✋ Через чернетки: кожен пост чекає твого ✅.\n\n")
    return (f"📢 <b>Канал новин</b>: {html.escape(str(ch))}\n{rights}\n\n" + mode
            + f"🏆 Мета щосереди 12:00 (Київ): {'автоматично' if is_auto(dbx, 'meta') else 'чернеткою тобі на ✅'}\n"
            + f"💎 Недооцінений сет щоп'ятниці 18:00: {'автоматично' if is_auto(dbx, 'gem') else 'чернеткою тобі на ✅'}\n"
            + f"🧩 Що качати — щонеділі 18:00; 🛡 Контра — щовівторка 18:00; 🇺🇦 Рух рейтингу — щопонеділка 13:00: "
              f"{'автоматично' if is_auto(dbx, 'upgrade') else 'чернеткою тобі на ✅'}\n"
            + "🎁 Халява: разом із розсилкою в клани, після твого «✅ Розіслати»\n"
            + f"📝 Чернеток чекає: {len(st['drafts'])}\n"
            + _scheduled_line(st) + "\n"
            + "Тестові пости кнопками нижче приходять СЮДИ чернеткою — у канал лише після «✅ Опублікувати».")


def _scheduled_line(st):
    sch = sorted((d.get("at", 0) for d in (st.get("scheduled") or {}).values()))
    return f"📅 Заплановано: {len(sch)}" + (f", найближчий — {when_text(sch[0])}" if sch else "") + "\n"


def status_keyboard(dbx):
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🤖 Повністю автоматично ✅" if full_auto(dbx) else "✋ Через чернетки (увімкнути автомат)",
                                      callback_data=f"{CB}fullauto_x"))
    kb.add(types.InlineKeyboardButton("📅 Заплановані пости", callback_data=f"{CB}list_x"))
    kb.add(types.InlineKeyboardButton("📌 Пост-знайомство (закріпити)", callback_data=f"{CB}test_intro"))
    kb.add(types.InlineKeyboardButton("🏆 Мета КВ тижня — зараз", callback_data=f"{CB}test_meta"))
    kb.add(types.InlineKeyboardButton("💎 Недооцінений сет — зараз", callback_data=f"{CB}test_gem"))
    kb.row(types.InlineKeyboardButton("🧩 Що качати", callback_data=f"{CB}test_upgrade"),
           types.InlineKeyboardButton("🛡 Контра", callback_data=f"{CB}test_counter"),
           types.InlineKeyboardButton("🇺🇦 Рейтинг", callback_data=f"{CB}test_uarank"))
    kb.add(types.InlineKeyboardButton("🆕 Останнє «Що нового»", callback_data=f"{CB}test_digest"))
    kb.add(types.InlineKeyboardButton("🎬 Тест: новина гри (останній ролик)", callback_data=f"{CB}test_gamenews"))
    kb.add(types.InlineKeyboardButton(
        "🔁 Мета: " + ("автоматично ✅" if state(dbx).get("meta_auto") else "через чернетку"),
        callback_data=f"{CB}metaauto_x"))
    return kb


def owner_cmd(bot, dbx, message):
    bot.send_message(message.chat.id, status_text(bot, dbx), parse_mode="HTML",
                     reply_markup=status_keyboard(dbx), disable_web_page_preview=True)


def send_test(bot, dbx, save, owner_id, kind):
    u = _bot_username()
    try:
        if kind == "gamenews":           # 🎬 останній ролик — чернеткою з перекладом (game_news.py)
            from . import game_news

            items = [i for i in game_news.fetch_items() if i["src"] == "youtube"]
            if not items:
                bot.send_message(owner_id, "YouTube зараз не відповів — спробуй за хвилину.")
                return
            game_news.offer(bot, dbx, save, owner_id, dict(items[0]))
            return
        if kind == "intro":
            send_draft(bot, dbx, owner_id, "intro", intro_text(dbx, u), intro_keyboard(u), pin=True,
                       preview=intro_preview_url())
        elif kind == "meta":
            p = meta_post(u)
            if not p:
                bot.send_message(owner_id, "Знімок мети порожній або старший за 3 доби — посту немає.")
                return
            send_draft(bot, dbx, owner_id, "meta", p[1], p[2], photo=p[0])
        elif kind == "gem":
            from .channel_rubrics import gem_post

            p = gem_post(u, dbx)
            if not p:
                bot.send_message(owner_id, "Знімок мети старий або сильних рідкісних сетів замало — посту немає.")
                return
            send_draft(bot, dbx, owner_id, "gem", p[1], p[2], photo=p[0], extra={"key": p[3]})
        elif kind in ("upgrade", "counter", "uarank"):
            from .channel_rubrics import build as rubric_build

            p = rubric_build(kind, u, dbx)
            if not p:
                bot.send_message(owner_id, {"upgrade": "Знімок мети старий — посту немає.",
                                            "counter": "Боїв «колода проти колоди» ще замало (збираються щоночі з "
                                                       "15.10) — контри поки немає.",
                                            "uarank": "Історії рейтингу ще менше тижня — порівнювати нема з чим."}[kind])
                return
            send_draft(bot, dbx, owner_id, kind, p[1], p[2], photo=p[0], extra={"key": p[3]})
        elif kind == "digest":
            items = [x for x in news_items() if news_due(x[1])]     # серія: майбутні ще не показуємо
            if items:
                send_news_draft(bot, dbx, owner_id, *items[-1])
            else:
                send_draft(bot, dbx, owner_id, "digest", DIGEST_EXAMPLE, digest_keyboard(u))
    except Exception as e:  # noqa: BLE001
        logger.warning("news_channel: тестовий пост %s: %s", kind, e)
        bot.send_message(owner_id, f"⚠️ Не вийшло: {e}"[:300])
    save(dbx)


# ------------------------------------------------------------------ щосереди
def run_meta_tick(bot, dbx, save, owner_id, now_utc=None):
    """Тік планувальника: середа 12:00–12:30 за Києвом — мета в канал (або чернеткою власнику)."""
    from .logging_config import _get_timezone
    from .weekly_meta import is_due

    now_local = (now_utc or datetime.now(timezone.utc)).astimezone(_get_timezone(TZ))
    st = state(dbx)
    key = now_local.date().isoformat()
    if not is_due(now_local, st.get("meta_fired") == key):
        return False
    st["meta_fired"] = key          # позначка ДО надсилання: збій не повторює пост щопівхвилини
    save(dbx)
    u = _bot_username()
    p = meta_post(u)
    if not p:
        logger.info("news_channel: мети тижня немає — пост у канал пропущено")
        return False
    png, text, kb = p
    try:
        from . import meta_subs

        meta_subs.broadcast(png, text, kb)
    except Exception as e:  # noqa: BLE001 — розсилка підписаним не має зірвати пост у канал
        logger.warning("news_channel: мета підписаним: %s", e)
    if is_auto(dbx, "meta"):
        url = publish(bot, dbx, text, kb, io.BytesIO(png) if png else None)
        notify_out(bot, owner_id, "🏆 Мета КВ тижня", url)
        logger.info("news_channel: мета тижня в каналі %s", url)
    else:
        send_draft(bot, dbx, owner_id, "meta", text, kb, photo=png)
        save(dbx)
        logger.info("news_channel: мета тижня — чернетка власнику")
    return True
