"""
Привітання в приваті з ботом — `/start` без параметрів (варіант Б, 15.09.2026).

Доти перше повідомлення було фото + 1200 символів «для соруків… API… зріз
складу», а кнопки стояли під цією стіною, і на телефоні їх не було видно. Ще
два екрани («Що я вмію», «Детально») на 4000 символів описували старі команди,
які давно переїхали в застосунок, — меню бота суперечило гайду.

Тепер екранів чотири, і всі короткі:
- home    — два рядки «що я роблю» і «Хто ти?»: 🛡 сорук / 🎮 гравець, мова;
- staff   — що бот дає клану + «🔌 Підключити клан», гайд, підтримка автора; якщо людина
            вже сорук підключеного клану — «🚀 Відкрити застосунок» першою;
- player  — `_private_player_text_and_markup` (чи прив'язаний, що може сам);
- pricing — «💛 Підтримати автора» (стара назва екрана; тарифів немає).

Бот упізнає людину: сорук одразу бачить свій екран, прив'язаний гравець — свій.
Подробиці не дублюються: «Що вміє бот» відкриває гайд (одне джерело правди).

Фото: якщо лежить `assets/start_cover.jpg|png` (нейтральна картинка без назви
одного клану), привітання приходить фото з підписом; ні — текстом. Навігація
редагує той самий лист — і текст, і підпис.
"""
import os

from telebot import types
from .button_style import DANGER, PRIMARY, SUCCESS, styled

from .config_runtime import MINIAPP_URL, OWNER_ID, bot
from .config_runtime import is_bot_owner  # noqa: E402 — власник або співвласник бота (20.11.2026)
from .i18n import tr
from .logging_config import module_logger
from .templates_db import db

logger = module_logger(__name__)

SCREENS = ("home", "staff", "player", "pricing")
# Старі кнопки з повідомлень, що лишились у чатах, мають вести кудись осмислено.
LEGACY = {"pp_nav_home": "home", "pp_features": "staff", "pp_detail_what": "staff",
          "pp_pricing": "pricing", "pp_player": "player", "pp_staff": "staff", "pp_home": "home"}
LEGACY_LANG = {"main": "home", "feat": "staff", "detail": "staff", "price": "pricing",
               "home": "home", "staff": "staff", "player": "player", "pricing": "pricing"}
COVER_NAMES = ("start_cover.jpg", "start_cover.png")
# file_id обкладинки після першого надсилання: далі Telegram бере вже завантажене фото.
_cover_file_id = {}
ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")


def cover_path():
    return next((os.path.join(ASSETS, n) for n in COVER_NAMES if os.path.isfile(os.path.join(ASSETS, n))), None)


def staff_clans(user_id):
    """[(назва клану, основний чат, тег)] — клани, де людина має роль у чаті."""
    from .clan_api import normalize_tag

    # Ролі читаємо напряму, а не через has_clan_chat_role: той для власника бота
    # віддає True скрізь, і власник «був би сорукам» усіх кланів.
    out, seen = [], set()
    clans = db.get("clans") or {}
    roles_by_chat = db.get("chat_admins") or {}
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return out
    for cid, tag in (db.get("bot_instances") or {}).items():
        tag = normalize_tag(tag)
        if tag in seen or tag not in clans:
            continue
        roles = roles_by_chat.get(str(cid)) or {}
        if any(uid in (roles.get(r) or []) for r in ("owner", "super", "admin")):
            conf = clans[tag]
            out.append((conf.get("name") or tag, conf.get("main_chat_id") or cid, tag))
            seen.add(tag)
    return out


LEAD_ROLES = ("leader", "coLeader")
ROLE_NAMES = {"leader": ("лідер", "leader"), "coLeader": ("співкерівник", "co-leader"),
              "elder": ("старійшина", "elder"), "member": ("рядовий", "member")}


def game_accounts(user_id):
    """[(нік, тег клану, роль у грі)] — прив'язані акаунти, що зараз у складі кланів бота."""
    from .clan_api import normalize_tag

    out = []
    for p in (db.get("players") or {}).values():
        if p and p.get("in_clan") and p.get("telegram_user_id") == user_id:
            out.append((p.get("name") or "?", normalize_tag(p.get("clan_tag") or ""), p.get("role") or ""))
    return sorted(out, key=lambda a: (a[2] not in LEAD_ROLES, a[0].lower()))


def is_linked_player(user_id):
    return bool(game_accounts(user_id))


def is_owner(user_id):
    try:
        return is_bot_owner(user_id)
    except (TypeError, ValueError):
        return False


def first_screen(user_id):
    # Сорук — той, у кого права в боті, АБО хто керує кланом у грі: йому потрібна
    # підказка «прав у боті немає — ось що зробити», а вона живе на екрані сорука.
    if is_owner(user_id) or staff_clans(user_id) or any(r in LEAD_ROLES for _n, _t, r in game_accounts(user_id)):
        return "staff"
    if is_linked_player(user_id):
        return "player"
    return "home"


def share_bot_button(lang, user_id=None):
    """
    «📤 Порадити бота» — Telegram відкриває вибір, кому переслати. None — ім'я бота невідоме.

    Реферальних бонусів більше немає (тарифи скасовано) — просте посилання на бота з коротким описом.
    """
    from urllib.parse import quote

    from .handlers_commands import _bot_username

    username = _bot_username()
    if not username:
        return None
    text = tr(lang,
              "Бот для кланів Clash Royale: рахує колоди КВ, нагадує тим, хто забув, і має готові метові сети. "
              "Клан підключає адмін чату — за хвилину.",
              "A bot for Clash Royale clans: counts war decks, reminds those who forgot and has ready meta sets. "
              "A chat admin connects the clan in a minute.")
    url = f"https://t.me/share/url?url={quote(f'https://t.me/{username}')}&text={quote(text)}"
    return types.InlineKeyboardButton(tr(lang, "📤 Порадити бота лідеру клану", "📤 Recommend the bot to a leader"),
                                      url=url)


def _guide_button(lang, label, sec, chat_id=None):
    if not MINIAPP_URL:
        return None
    url = f"{MINIAPP_URL}/?tab=guide&sec={sec}" + (f"&chat_id={chat_id}" if chat_id else "")
    return types.InlineKeyboardButton(label, web_app=types.WebAppInfo(url))


def _back(lang, to="home"):
    return types.InlineKeyboardButton(tr(lang, "⬅️ Назад", "⬅️ Back"), callback_data="pp_" + to)


def _longread_button(lang, key, label):
    """Кнопка на довгу сторінку telegra.ph. None — сторінок ще немає (не запускали `/telegraph`)."""
    from . import telegraph
    from .templates_db import db

    return telegraph.page_button(db, key, label)


def home_screen(lang):
    text = tr(
        lang,
        "👋 <b>Привіт! Я CR Clan Helper.</b>\n"
        "Рахую колоди Кланової війни в Clash Royale, нагадую тим, хто забув, і показую аналітику клану.\n\n"
        "Хто ти?",
        "👋 <b>Hi! I am CR Clan Helper.</b>\n"
        "I count Clan War decks in Clash Royale, remind those who forgot and show clan analytics.\n\n"
        "Who are you?",
    )
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton(tr(lang, "🛡 Я сорук клану", "🛡 I lead a clan"), callback_data="pp_staff"),
           types.InlineKeyboardButton(tr(lang, "🎮 Я гравець", "🎮 I am a player"), callback_data="pp_player"))
    kb.row(types.InlineKeyboardButton("🇺🇦 UA", callback_data="pml_home_uk"),
           types.InlineKeyboardButton("🇬🇧 EN", callback_data="pml_home_en"))
    # 📢 Канал новин (власник, 13.10.2026, варіант 3) — лише українською: канал український.
    if lang != "en":
        try:
            from . import news_channel

            url = news_channel.channel_link(db)
            if url:
                text = text.replace("\n\nХто ти?", "\n\n📢 Мета КВ, бафи сезону й новини — у каналі "
                                    + str(news_channel.channel(db)) + "\n\nХто ти?")
                kb.add(types.InlineKeyboardButton("📢 Канал новин", url=url))
        except Exception:  # noqa: BLE001 — згадка не має ламати привітання
            pass
    return text, kb


def staff_screen(lang, user_id):
    import html

    from .handlers_commands import build_miniapp_button

    clans = db.get("clans") or {}
    owner = is_owner(user_id)
    mine = staff_clans(user_id)
    rights_tags = {t for _n, _c, t in mine}
    accounts = game_accounts(user_id)
    lines = []
    # Хто ти в грі і які права в боті — окремими рядками: це різні речі. У 12 із 39
    # соруків права є в кількох кланах, а в 4 ігровий клан зовсім не той, де права.
    for name, tag, role in accounts:
        clan = (clans.get(tag) or {}).get("name") or ("#" + tag)
        rn = ROLE_NAMES.get(role)
        lines.append(tr(lang, "🎮 Твій акаунт: <b>{n}</b> — {c}{r}", "🎮 Your account: <b>{n}</b> — {c}{r}").format(
            n=html.escape(name), c=html.escape(clan),
            r=(" (" + tr(lang, rn[0], rn[1]) + ")") if rn else ""))
    if owner:
        lines.append(tr(lang, f"🛡 Права в боті: <b>усі клани ({len(clans)})</b> — ти власник бота",
                        f"🛡 Bot rights: <b>all clans ({len(clans)})</b> — you own the bot"))
    elif mine:
        lines.append(tr(lang, "🛡 Права в боті: ", "🛡 Bot rights: ")
                     + ", ".join("<b>" + html.escape(n) + "</b>" for n, _c, _t in mine))
    if not owner:
        for name, tag, role in accounts:
            if role not in LEAD_ROLES:
                continue
            if tag not in clans:
                lines.append(tr(lang, f"💡 Клан <b>#{html.escape(tag)}</b> ще не підключений — підключи його кнопкою нижче.",
                                f"💡 Clan <b>#{html.escape(tag)}</b> is not connected yet — connect it below."))
            elif tag not in rights_tags:
                cn = html.escape(clans[tag].get("name") or tag)
                lines.append(tr(
                    lang,
                    f"⚠️ У <b>{cn}</b> ти керуєш кланом у грі, але прав у боті немає. Попроси адміна чату "
                    "клану відповісти на твоє повідомлення командою /addadmin.",
                    f"⚠️ You lead <b>{cn}</b> in the game but have no rights in the bot. Ask the clan chat admin "
                    "to reply to your message with /addadmin."))
    head = ("\n".join(lines) + "\n\n") if lines else ""
    text = head + tr(
        lang,
        "🛡 <b>Що бот робить для клану</b>\n\n"
        "• кидає в чат, хто не відіграв КВ, і нагадує — тегом або в приват;\n"
        "• складає список захисту корабля;\n"
        "• показує аналітику гравців по тижнях і суперників у гонці;\n"
        "• пише в чат соруків, хто прийшов і пішов.\n\n"
        "Налаштовується все в застосунку, без команд. Підключення — близько хвилини.",
        "🛡 <b>What the bot does for a clan</b>\n\n"
        "• posts who has not played war and reminds them — by tag or in private;\n"
        "• builds the boat defense list;\n"
        "• shows player analytics by week and race rivals;\n"
        "• tells the staff chat who joined and left.\n\n"
        "Everything is set up in the app, no commands. Connecting takes about a minute.",
    )
    kb = types.InlineKeyboardMarkup()
    # Застосунок — на клані ігрового акаунта, якщо там є права; інакше перший клан із правами.
    target = None
    for _n, tag, _r in accounts:
        conf = clans.get(tag) or {}
        if conf.get("main_chat_id") and (owner or tag in rights_tags):
            target = conf["main_chat_id"]
            break
    if target is None and mine:
        target = mine[0][1]
    if target is None and owner and clans:
        target = next(iter(clans.values())).get("main_chat_id")
    if target:
        app = build_miniapp_button(target, lang, label=tr(lang, "🚀 Відкрити застосунок", "🚀 Open the app"),
                                   private=True)
        if app:
            kb.add(styled(app, PRIMARY))
    mine = mine or ([("", target, "")] if owner and target else [])
    # Синя — одна на екран: є клан — застосунок, немає — підключення.
    kb.add(styled(types.InlineKeyboardButton(
        tr(lang, "🔌 Підключити ще клан", "🔌 Connect another clan") if mine
        else tr(lang, "🔌 Підключити клан", "🔌 Connect a clan"), callback_data="cc_start"),
        None if mine else PRIMARY))
    guide = (_guide_button(lang, tr(lang, "📖 Перший день після підключення", "📖 The first day after connecting"),
                           "firstday", mine[0][1]) if mine
             else _guide_button(lang, tr(lang, "📖 Що вміє бот — гайд", "📖 What the bot does — guide"), "intro"))
    if guide:
        kb.add(guide)
    # Сторінка telegra.ph поруч із вбудованим гайдом: той короткий і всередині застосунку, а цю
    # пересилають знайомому лідеру й читають ДО підключення. Не публікували — кнопки просто немає.
    long_btn = _longread_button(lang, "first", tr(lang, "📖 Гайд від А до Я", "📖 Full guide"))
    if long_btn:
        kb.add(long_btn)
    if mine and not owner:
        share = share_bot_button(lang, user_id)
        if share:
            kb.add(share)
    # Екран лишився за старою назвою «pricing» (старі кнопки в чатах ведуть сюди), але тарифів
    # більше немає — там «💛 Підтримати автора» (clan_bot/support.py, 27.09.2026).
    kb.row(types.InlineKeyboardButton(tr(lang, "💛 Підтримати автора", "💛 Support the author"),
                                      callback_data="pp_pricing"),
           _back(lang))
    return text, kb


def pricing_screen(lang, user_id=None):
    """Екран за старою назвою «pricing» — це «💛 Підтримати автора» (тарифів немає, support.py)."""
    from . import support

    text, kb = support.screen(lang)
    kb.add(_back(lang, "staff"))
    return text, kb


def screen(name, lang, user_id):
    if name == "staff":
        return staff_screen(lang, user_id)
    if name == "player":
        from .handlers_commands import _private_player_text_and_markup

        return _private_player_text_and_markup(lang, user_id)
    if name == "pricing":
        return pricing_screen(lang, user_id)
    return home_screen(lang)


def send_start(message):
    """`/start` без параметрів: перший екран за тим, хто це, — фото з підписом або текстом."""
    from .clan_api import get_private_chat_ui_lang

    user = message.from_user
    lang = get_private_chat_ui_lang(user.id, getattr(user, "language_code", None))
    text, kb = screen(first_screen(user.id), lang, user.id)
    cover = cover_path()
    if cover and len(text) <= 1024:
        try:
            key = (cover, os.path.getmtime(cover))
            if key in _cover_file_id:
                return bot.send_photo(message.chat.id, _cover_file_id[key], caption=text, parse_mode="HTML",
                                      reply_markup=kb)
            with open(cover, "rb") as fh:
                sent = bot.send_photo(message.chat.id, fh, caption=text, parse_mode="HTML", reply_markup=kb)
            try:
                _cover_file_id[key] = sent.photo[-1].file_id
            except Exception:  # noqa: BLE001 — не вийшло запам'ятати: наступного разу завантажимо знову
                pass
            return sent
        except Exception as e:  # noqa: BLE001
            logger.warning("start_menu: фото не пішло: %s", e)
    return bot.send_message(message.chat.id, text, parse_mode="HTML", reply_markup=kb,
                            disable_web_page_preview=True)


def _edit(call, text, kb):
    """Той самий лист: підпис, якщо це фото; текст — інакше. Не вийшло — новим листом."""
    m = call.message
    try:
        if m.content_type == "photo":
            if len(text) > 1024:
                raise ValueError("підпис задовгий")
            bot.edit_message_caption(caption=text, chat_id=m.chat.id, message_id=m.message_id,
                                     parse_mode="HTML", reply_markup=kb)
        else:
            bot.edit_message_text(text, m.chat.id, m.message_id, parse_mode="HTML", reply_markup=kb,
                                  disable_web_page_preview=True)
        return
    except Exception as e:  # noqa: BLE001
        if "not modified" in str(getattr(e, "description", "") or e).lower():
            return
        logger.debug("start_menu: не відредагувалось: %s", e)
    bot.send_message(m.chat.id, text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)


def parse_lang_callback(data):
    """«pml_<екран>_<мова>» (і старі pm_lang_uk/en) → (екран, мова) або (None, None)."""
    if data in ("pm_lang_uk", "pm_lang_en"):
        return "home", data[-2:]
    parts = str(data or "").split("_")
    if len(parts) == 3 and parts[0] == "pml" and parts[1] in LEGACY_LANG and parts[2] in ("uk", "en"):
        return LEGACY_LANG[parts[1]], parts[2]
    return None, None


@bot.callback_query_handler(func=lambda call: (call.data or "") in LEGACY)
def callback_screen(call):
    from .clan_api import get_private_chat_ui_lang

    bot.answer_callback_query(call.id)
    if call.message.chat.type != "private":
        return
    lang = get_private_chat_ui_lang(call.from_user.id, getattr(call.from_user, "language_code", None))
    _edit(call, *screen(LEGACY[call.data], lang, call.from_user.id))


@bot.callback_query_handler(func=lambda call: parse_lang_callback(call.data)[0] is not None)
def callback_lang(call):
    from .clan_api import set_private_chat_ui_lang

    name, lang = parse_lang_callback(call.data)
    if call.message.chat.type != "private":
        bot.answer_callback_query(call.id)
        return
    set_private_chat_ui_lang(call.from_user.id, lang)
    bot.answer_callback_query(call.id, tr(lang, "✅ Мову збережено.", "✅ Language saved."))
    _edit(call, *screen(name, lang, call.from_user.id))
