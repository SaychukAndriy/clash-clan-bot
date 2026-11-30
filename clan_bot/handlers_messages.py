"""
Модуль пакета clan_bot (колишній фрагмент bot.py).
"""

# Явно, а не через `from .handlers_commands import *`: зірочка вже підводила в
# цьому проєкті — вона не тягне імена з підкресленням, і NameError вилазив
# усередині except, тобто мовчки.
import html
import threading

from .clan_api import _is_connection_error, format_player_mastery_label, get_clan_config_by_chat, get_private_chat_ui_lang, is_chat_owner
from .handlers_commands import *
from .alliance import DEFAULT_ALLIANCE_ID, alliance_for_clan, reception_entries_for_clan
from . import reception as reception_mod
from .connect_chats import reception_chat_cmd, staff_chat_cmd
from .alliance_weekly_report import ukraine_cw_trophy_ranks_cached
from .cw_excuse import is_prichina_command_message
from .cw_rivals import cw_rivals_cmd
from .i18n import tr


def _reception_clan_block(name, clan_tag, cw_trophies, details, show_cw=True, members=None):
    """
    Назва клану — сама є посиланням на RoyaleAPI (без окремого видимого лінка поруч). Одразу після назви —
    скільки гравців у клані зараз (07.10.2026): новачок бачить, де є місце.
    """
    tag = normalize_tag(clan_tag)
    name_link = f"<a href='https://royaleapi.com/clan/{tag}'>{html.escape(name)}</a>"
    if members is not None:
        name_link += f" · 👥 {int(members)}/50"
    if show_cw and cw_trophies is not None:
        header = f"🔗 {name_link} — {cw_trophies} CW"
    else:
        header = f"🔗 {name_link}"
    return f"{header}\n{details}"


def build_reception_alliance_lines(clan_tag=None):
    # (name, tag, cw_trophies, details, show_cw). Перед назвою — реальне місце клану
    # в Україні за кубками КВ (офіційний рейтинг locations/…/rankings/clanwars).
    # Раніше "🇺🇦 #1" ставилось клану з найбільшими кубками СЕРЕД НАШИХ — тобто
    # обіцяло перше місце по країні, а показувало перше місце в альянсі.
    # Список кланів приймальні — це сходинки альянсу навпаки, від найсильнішого
    # до академії. Доти те саме було виписано тут руками трьома окремими
    # константами, і додати клан означало правити їх усі три узгоджено.
    entries = []
    for e in reception_entries_for_clan(clan_tag):
        cw_trophies = members = None
        try:
            info = clan_info_request(e["tag"])
        except Exception:
            info = None
        if info:
            members = info.get("members")
            if e["show_cw"]:
                cw_trophies = info.get("clanWarTrophies")
        entries.append((e["name"], e["tag"], cw_trophies, e["req_uk"], e["show_cw"], members))

    ua_ranks = ukraine_cw_trophy_ranks_cached(
        {normalize_tag(tag) for _n, tag, _cw, _r, show, _m in entries if show}
    )

    lines = []
    for name, tag, cw, req, show, members in entries:
        rank = ua_ranks.get(normalize_tag(tag)) if show else None
        display_name = f"🇺🇦 #{rank} {name}" if rank else name
        lines.append(_reception_clan_block(display_name, tag, cw, req, show_cw=show, members=members))
    return lines


def _reception_clan_for_chat(chat_id):
    """
    Чий це чат приймальні — тег клану або None.

    Не просто «так/ні»: від клану залежить, ЧИЙ альянс показувати новачкові.
    Поки альянс один, різниці немає; з появою другого відповідь «так» без
    імені клану вітала б людину чужим списком. Основний чат клану приймальнею
    не вважається (`reception.reception_chat`).
    """
    return reception_mod.clan_for_chat(db, chat_id, RECEPTION_CHAT_ID, CLAN_TAG)


def _is_alliance_reception_chat(chat_id):
    """Чат приймальні з /setup або дефолт RECEPTION_CHAT_ID."""
    return _reception_clan_for_chat(chat_id) is not None


def _reception_member_nick(user):
    first = (user.first_name or "").strip()
    if first:
        return html.escape(first)
    if user.username:
        return html.escape(f"@{user.username}")
    return "друже"


def build_reception_welcome_text(nick, clan_tag=None):
    alliance_lines = build_reception_alliance_lines(clan_tag)
    return (
        f"<b>🇺🇦 PROSTIR | UA — ВІТАЄ ТЕБЕ! 🇺🇦</b>\n\n"
        f"Привіт, {nick}!\n"
        f"Ти щойно зробив перший крок до вступу в один з найактивніших українських альянсів.\n"
        f"Ми — не просто команда, а родина гравців, які разом ідуть до перемоги. 🏆\n\n"
        f"━━━━━━━━━━━━\n\n"
        f"📋 <b>ЯК ВСТУПИТИ?</b>\n\n"
        f"🔹 <b>КРОК 1</b> — Надішли свій ігровий тег\n"
        f"Формат: <code>#28JPQ09</code> (скопіюй зі свого профілю)\n\n"
        f"🔹 <b>КРОК 2</b> — Очікуй на перевірку\n"
        f"Рекрутери переглянуть твою статистику найближчим часом\n\n"
        f"🔹 <b>КРОК 3</b> — Отримай рішення\n"
        f"Повідомимо про результат тут, у чаті\n\n"
        f"━━━━━━━━━━━━\n\n"
        f"⚔️ <b>МІНІМАЛЬНІ ВИМОГИ</b>\n\n"
        + "\n\n".join(alliance_lines)
        + "\n\n"
        f"━━━━━━━━━━━━\n\n"
        f"<u>📢 Найкращий україномовний канал по грі "
        f"<a href='https://t.me/PROSTIR_UA_CR'>PROSTIR | UA</a>\n"
        f"Турніри, новини, кв колоди і не тільки! 💙</u>\n\n"
        f"Пиши тег — розглянемо! 💪🇺🇦"
    )


def reception_welcome_for_clan(clan_tag, nick):
    """
    Привітання приймальні: PROSTIR | UA — лише для нашого альянсу, решті — своє, з назвою клану.

    Доти текст PROSTIR (зі списком НАШИХ кланів і нашим каналом) отримував кожен клан: клан без
    альянсу брав сходинки єдиного альянсу, тобто наші.
    """
    aid, _rec = alliance_for_clan(clan_tag)
    if aid == DEFAULT_ALLIANCE_ID or (not aid and normalize_tag(clan_tag) == normalize_tag(CLAN_TAG)):
        return build_reception_welcome_text(nick, clan_tag)
    conf = (db.get("clans") or {}).get(normalize_tag(clan_tag)) or {}
    return reception_mod.basic_welcome(conf.get("name"), clan_tag, nick, conf.get("language") or "uk")


# ==========================================
# 🛑 ГОЛОВНИЙ ОБРОБНИК
# ==========================================
# Скільки живе привітання «🎮 Це я» в основному чаті: досить, щоб людина встигла натиснути, і не
# лишається в чаті назавжди.
JOIN_GREET_TTL_SEC = 30 * 60


def _greet_unlinked_in_main_chat(message, me):
    """
    Людина(и) зайшли в ОСНОВНИЙ чат клану й не прив'язані до жодного акаунта в боті — одне повідомлення
    на всіх із кнопкою «🎮 Це я». Прив'язаним — нічого (їх привітає вступ у клан у грі). Згадка за id —
    щоб сповіщення дійшло навіть тим, у кого немає @юзернейма. Клан на паузі — мовчимо.
    """
    from . import clan_pause
    from .button_style import PRIMARY, styled
    from .dm_reminders import bot_deep_link
    from .link_reply_bot import join_payload

    conf = get_clan_config_by_chat(message.chat.id)
    if not conf or str(conf.get("main_chat_id")) != str(message.chat.id) or clan_pause.is_paused(conf):
        return
    # Прив'язаний будь-де в боті — не новенький: гравець з іншого клану альянсу заходить у чат раніше, ніж
    # у клан у грі, і «🎮 Це я» йому лише плутанина (02.10.2026, Віталій у Family Ukraine). Прив'язка
    # переживає і вихід із клану, тож дивимось на всі записи, не лише «в клані».
    linked = {p.get("telegram_user_id") for p in (db.get("players") or {}).values()
              if p and p.get("telegram_user_id")}
    fresh = [u for u in (message.new_chat_members or [])
             if not getattr(u, "is_bot", False) and not (me and u.id == me.id) and u.id not in linked]
    if not fresh:
        return
    link = bot_deep_link(join_payload(message.chat.id))
    if not link:
        return
    lang = conf.get("language") or "uk"
    who = ", ".join(f'<a href="tg://user?id={int(u.id)}">{html.escape(u.first_name or u.username or "друже")}</a>'
                    for u in fresh[:10])
    name = html.escape(str(conf.get("name") or ""))
    text = tr(
        lang,
        f"👋 {who}, вітаємо в чаті <b>{name}</b>!\n\n"
        "Натисни «🎮 Це я», надішли боту свій ігровий тег і підтверди — бот знатиме твій акаунт, "
        "тегатиме тебе в КВ і зможе нагадувати особисто.",
        f"👋 {who}, welcome to the <b>{name}</b> chat!\n\n"
        "Tap “🎮 That's me”, send the bot your in-game tag and confirm — the bot will know your account, "
        "tag you in the war and can remind you privately.",
    )
    kb = types.InlineKeyboardMarkup()
    kb.add(styled(types.InlineKeyboardButton(tr(lang, "🎮 Це я — прив'язати акаунт", "🎮 That's me — link my account"),
                                             url=link), PRIMARY))
    send_temp_message(message.chat.id, text, delay=JOIN_GREET_TTL_SEC, parse_mode="HTML", reply_markup=kb,
                      disable_web_page_preview=True)
    logger.info("new_chat_members: %s — привітання «Це я» для %s", message.chat.id, [u.id for u in fresh])


@bot.message_handler(content_types=['new_chat_members'])
def handle_new_members(message):
    # Якщо бота додали в НОВИЙ чат (без налаштованого клану) — запуск онбордингу
    try:
        me = bot.get_me()
    except Exception:
        me = None
    try:
        if (
            me
            and any(u.id == me.id for u in (message.new_chat_members or []))
            and message.chat.type in ("group", "supergroup")
        ):
            from . import connect_clan, connect_wizard

            # Той, хто додав бота, стає власником цього чату в боті — але лише якщо
            # він і в Telegram адмін групи. Додати бота може й рядовий учасник
            # (якщо група це дозволяє), і роль у боті він від цього мати не має.
            # Кожен крок окремо й із логом: доти все сиділо в одному try з `pass`, і
            # збій меню команд мовчки забирав привітання в групі (15.09.2026 — «у
            # чаті немає жодного повідомлення», а в лозі порожньо).
            try:
                if connect_clan.is_tg_admin(bot, message.chat.id, message.from_user.id):
                    if connect_clan.grant(db, message.chat.id, message.from_user.id, "owner"):
                        save_db(db)
                        sync_member_command_menu(message.chat.id, message.from_user.id, True)
            except Exception as e:
                logger.warning("new_chat_members: права в %s: %s", message.chat.id, e, exc_info=True)

            # Пропускаємо, якщо для цього чату вже є клан (зворотна сумісність для старих чатів)
            if get_clan_config_by_chat(message.chat.id):
                return
            try:
                connect_wizard.send_group_prompt(message.chat.id, get_private_chat_ui_lang(
                    message.from_user.id, getattr(message.from_user, "language_code", None)), message.from_user.id)
                logger.info("new_chat_members: бота додали в %s — підказку підключення надіслано",
                            message.chat.id)
            except Exception as e:
                logger.warning("new_chat_members: підказка в %s не пішла: %s", message.chat.id, e, exc_info=True)
    except Exception as e:
        logger.warning("new_chat_members: %s", e, exc_info=True)

    # Людина з роллю в боті (чи власник бота) зайшла в чат — одразу її меню команд.
    # Інакше до наступного оновлення меню вона бачила б лише /me і /prichina.
    try:
        from . import roles as _roles_mod

        for _u in (message.new_chat_members or []):
            if getattr(_u, "is_bot", False):
                continue
            if is_bot_owner(_u.id) or _roles_mod.has_role(db, _u.id, message.chat.id):
                sync_member_command_menu(message.chat.id, _u.id, True)
    except Exception as e:
        logger.warning("new_chat_members: меню для учасника в %s: %s", message.chat.id, e)

    # Зайшов в ОСНОВНИЙ чат клану й ще не прив'язаний — одразу «🎮 Це я» (27.09.2026). Саме зараз людина
    # найуважніша, а без прив'язки бот не тегне її й не нагадає в приват.
    try:
        _greet_unlinked_in_main_chat(message, me)
    except Exception as e:  # noqa: BLE001
        logger.warning("new_chat_members: привітання в %s: %s", message.chat.id, e)

    # 🧹 Прибирання прийнятих із приймальні (clan_bot/reception_clean.py, 07.10.2026): у приймальні —
    # запам'ятати людину; в основному чаті клану — перевірити, чи вона не прийнята (тоді з приймальні — геть).
    try:
        from . import reception_clean

        _new = [u.id for u in (message.new_chat_members or []) if not getattr(u, "is_bot", False)]
        for _uid in _new:
            reception_clean.note_seen(db, message.chat.id, _uid)
        # 🤖 Приймальня-автомат (clan_bot/reception_auto.py): мовчить 10 хв — бот попросить тег.
        from . import reception_auto

        if reception_auto.on_join(db, message.chat.id, message.new_chat_members):
            save_db(db)
        if _new and any(str((c or {}).get("main_chat_id")) == str(message.chat.id)
                        for c in (db.get("clans") or {}).values()):
            reception_clean.on_main_join(bot, db, save_db, _new)
    except Exception as e:  # noqa: BLE001
        logger.warning("new_chat_members: прибирання приймальні %s: %s", message.chat.id, e)

    # Приймальня з вимкненим «вітати новачків» (Налаштування → Приймальня) — мовчимо зовсім.
    _rec_tag = _reception_clan_for_chat(message.chat.id)
    if _rec_tag and not setting_enabled((db.get("clans") or {}).get(_rec_tag) or {}, "reception_greet"):
        return

    # Кастомний текст приймальні для будь-якого чату
    try:
        reception_texts = db.get("reception_texts_by_chat") or {}
        tpl = reception_texts.get(str(message.chat.id))
        if tpl:
            for new_user in (message.new_chat_members or []):
                if me and new_user.id == me.id:
                    continue
                name = html.escape(new_user.first_name or new_user.username or "друже")
                text = tpl.replace("{name}", name)
                try:
                    _sent = bot.send_message(message.chat.id, text, parse_mode="HTML", disable_web_page_preview=True)
                    from . import reception_clean

                    reception_clean.remember_msg(db, message.chat.id, new_user.id, getattr(_sent, "message_id", None))
                except Exception:
                    continue
            return
    except Exception:
        pass

    if _is_alliance_reception_chat(message.chat.id):
        for new_user in message.new_chat_members:
            if new_user.id == bot.get_me().id:
                continue
            nick = _reception_member_nick(new_user)
            text = reception_welcome_for_clan(_reception_clan_for_chat(message.chat.id), nick)
            try:
                _sent = bot.send_message(
                    message.chat.id,
                    text,
                    parse_mode="HTML",
                    disable_web_page_preview=True,
                )
                from . import reception_clean

                reception_clean.remember_msg(db, message.chat.id, new_user.id, getattr(_sent, "message_id", None))
            except Exception as e:
                logger.error(f"Error sending welcome message: {e}")

@bot.callback_query_handler(func=lambda c: (c.data or "") in ("wpl_off", "wpl_on"))
def war_plan_off_callback(call):
    """«🔕 Не надсилати план» під «🎯 Планом на війну» (і «🔔 Повернути») — clan_bot/war_set_post.py."""
    from . import war_set_post

    off = call.data == "wpl_off"
    war_set_post.set_off(db, call.from_user.id, off)
    save_db(db)
    lang = get_private_chat_ui_lang(call.from_user.id)
    from .handlers_commands import _answer_callback_query_safe

    _answer_callback_query_safe(call.id, tr(
        lang, "🔕 Вимкнено: «Тиждень гравця» й «План на війну» більше не прийдуть. Увімкнути — «🔔» або в Профілі."
        if off else "🔔 Увімкнено: «Тиждень гравця» щопонеділка, «План на війну» щосереди.",
        "🔕 Off: “Player’s week” and the “War plan” won’t come any more. Bring back — “🔔” or in Profile."
        if off else "🔔 On: “Player’s week” every Monday, the “War plan” every Wednesday."), off)
    war_set_post.apply_toggle(bot, call, "wpl", off, lang)


@bot.callback_query_handler(func=lambda c: (c.data or "").startswith("nch_"))
def news_channel_callback(call):
    """Чернетки й керування каналом новин (clan_bot/news_channel.py) — лише власник."""
    from . import news_channel

    news_channel.on_callback(bot, db, save_db, call, OWNER_ID)


_ANL_SCALE_LAST = {}


@bot.callback_query_handler(func=lambda c: (c.data or "") == "anl_scale")
def analytics_scale_callback(call):
    """
    «📖 Як читати аналітику» під /rating (clan_bot/analytics_scale.py): таблиця «аналітика → медалі» з межами
    кольорів цього клану й коротке пояснення — відповіддю на рейтинг, зникає за 10 хв. Раз на хвилину на чат:
    кнопку бачать усі, і без цього кілька дотиків засипали б чат однаковими картинками.
    """
    import time as _time

    from . import analytics_scale
    from .analytics import analytics_thresholds
    from .clan_api import get_clan_language_for_chat, send_temp_photo
    from .handlers_commands import _answer_callback_query_safe

    chat_id = call.message.chat.id
    lang = get_clan_language_for_chat(chat_id) or "uk"
    now = _time.time()
    if now - _ANL_SCALE_LAST.get(chat_id, 0) < analytics_scale.COOLDOWN_SEC:
        _answer_callback_query_safe(call.id, tr(lang, "Таблиця вже в чаті трохи вище 👆", "The table is already above 👆"))
        return
    _ANL_SCALE_LAST[chat_id] = now
    _answer_callback_query_safe(call.id)
    conf = get_clan_config_by_chat(chat_id) or {}
    th = analytics_thresholds(conf)
    # «⚙️ Змінити межі» — одразу на картку «📊 Межі аналітики» в Налаштуваннях застосунку.
    from .handlers_commands import build_miniapp_button

    kb = None
    btn = build_miniapp_button(chat_id, lang, tr(lang, "⚙️ Змінити межі кольорів", "⚙️ Change colour lines"),
                               private=call.message.chat.type == "private", tab="settings", player="ANACOLORS")
    if btn is not None:
        kb = types.InlineKeyboardMarkup()
        kb.add(btn)
    try:
        send_temp_photo(chat_id, analytics_scale.render(lang, th), caption=analytics_scale.caption(lang, th),
                        delay=analytics_scale.SHOW_SEC, parse_mode="HTML", reply_markup=kb,
                        reply_to_message_id=call.message.message_id, allow_sending_without_reply=True)
    except Exception as e:  # noqa: BLE001
        logger.warning("analytics_scale: не надіслано в %s: %s", chat_id, e)


def _in_reception(m):
    try:
        from . import reception_clean

        return m.chat.type in ("group", "supergroup") and str(m.chat.id) in reception_clean.reception_chats(db)
    except Exception:  # noqa: BLE001
        return False


@bot.message_handler(func=_in_reception, content_types=["photo", "sticker", "video", "animation", "voice",
                                                         "video_note", "document", "audio"])
def reception_media_seen(message):
    """🧹 Фото, стікери, голосові в приймальні — теж запам'ятати, щоб прибрати разом із людиною (24.11.2026)."""
    from . import reception_clean

    if message.from_user and not message.from_user.is_bot:
        reception_clean.note_seen(db, message.chat.id, message.from_user.id, msg_id=message.message_id)


@bot.message_handler(func=lambda m: _in_reception(m) and m.from_user is not None,
                     content_types=["left_chat_member"])
def reception_kick_line(message):
    """
    Хтось вийшов із приймальні: його «⏰ чекаємо твій тег» — геть (26.11.2026). А службовий рядок «CR Clan
    Helper вилучає …» після прибирання з приймальні — теж геть (24.11.2026).
    """
    try:
        from . import reception_auto

        gone = message.left_chat_member
        if gone is not None and not gone.is_bot and reception_auto.on_leave(bot, db, message.chat.id, gone.id):
            save_db(db)
    except Exception as e:  # noqa: BLE001
        logger.debug("reception: нагадування того, хто вийшов, не прибрано: %s", e)
    try:
        if message.from_user.is_bot and message.from_user.id == bot.get_me().id:
            bot.delete_message(message.chat.id, message.message_id)
    except Exception as e:  # noqa: BLE001
        logger.debug("reception: службовий рядок не прибрано: %s", e)


@bot.callback_query_handler(func=lambda c: (c.data or "").startswith("rcl_"))
def reception_clean_callback(call):
    """«🧹 Прибрати / ✖️ Лишити» прийнятого новачка (clan_bot/reception_clean.py)."""
    from . import reception_clean

    reception_clean.on_callback(bot, db, save_db, call, is_admin)


COMMAND_HANDLERS = {
    '/start': start_cmd,
    '/me': me_cmd,
    '/check': check_cmd,
    '/remind': remind_cmd,
    '/app': app_cmd,
    '/нагадування': reminders_cmd,
    '/reminders': reminders_cmd,
    '/nahaduvannia': reminders_cmd,
    '/штрафники': excusers_cmd,
    '/penalties': penalties_cmd,
    '/ротація': rotation_cmd,
    '/rotaciya': rotation_cmd,
    '/rotation': rotation_cmd,
    '/ротація_альянс': rotation_all_cmd,
    '/rotaciya_alliance': rotation_all_cmd,
    '/rotation_all': rotation_all_cmd,
    '/тиждень_альянс': alliance_week_cmd,
    '/tyzhen_alliance': alliance_week_cmd,
    '/alliance_week': alliance_week_cmd,
    '/cw_stats': cw_stats_cmd,
    '/cw_rivals': cw_rivals_cmd,
    '/rivals': cw_rivals_cmd,          # нова назва в меню (02.10.2026); стара працює
    '/api_status': api_status_cmd,
    '/list': list_cmd,
    '/історія': member_history_cmd,
    '/istoriya': member_history_cmd,
    '/history': member_history_cmd,
    '/analytics': analytics_cmd,
    '/season': analytics_cmd,          # нова назва в меню (02.10.2026); стара працює
    '/del_analytics': del_analytics_cmd,
    '/det_analytics': del_analytics_cmd,  # Alias для зворотної сумісності
    '/del_analytics_curr': del_analytics_curr_cmd,
    '/rating': del_analytics_curr_cmd,  # нова назва в меню (02.10.2026); стара працює
    '/set_reception_text': set_reception_text_cmd,
    '/link': link_cmd,
    '/unlink': unlink_cmd,
    '/all': all_cmd,
    '/mutinfo': mutinfo_cmd,
    '/rotation_here': rotation_here_cmd,
    '/itsme': itsme_cmd,
    '/цея': itsme_cmd,
    '/mute_info': mutinfo_cmd,
    '/help': help_cmd,
    '/admins': list_admins,
    '/set_chat_owner': set_chat_owner_cmd,
    '/defense': defense_cmd,
    '/причина': prichina_cmd,
    '/reason': prichina_cmd,
    '/prichina': prichina_cmd,
    '/set_clan': set_clan_cmd,
    '/set_main_chat': set_main_chat_cmd,
    '/set_log_chat': set_log_chat_cmd,
    '/set_reception_chat': set_reception_chat_cmd,
    # Чат соруків і приймальня ПІСЛЯ підключення — для сорука клану, не лише супер-адміна.
    '/staff_chat': staff_chat_cmd,
    '/reception_chat': reception_chat_cmd,
    '/set_cw_day_end': set_cw_day_end_cmd,
    '/setup': setup_cmd,
    '/clan_status': clan_status_cmd,
    '/owner_clans': owner_clans_cmd,
}

def module_off_for_command(chat_id, command):
    """
    Модуль, який дає цю команду, вимкнений у цьому клані? Повертає його id.

    Перевірка стоїть тут, у маршрутизаторі, а не в кожному обробнику: інакше
    новий модуль означав би обхід десятка функцій, і одну з них неминуче забули б.
    Команди базової збірки сюди не потрапляють — вона не вимикається.
    """
    from .modules_registry import COMMAND_MODULE

    module_id = COMMAND_MODULE.get((command or "").lstrip("/").lower())
    if not module_id:
        return None
    conf = get_clan_config_by_chat(chat_id)
    if not conf:
        return None
    return None if is_module_enabled(conf, module_id) else module_id


def module_label(module_id, lang="uk"):
    from .modules_registry import MODULES

    for m in MODULES:
        if m["id"] == module_id:
            return m.get(f"label_{lang}") or m["label_uk"]
    return module_id


# Слова-тригери: замість команди можна написати саме слово в чаті клану.
# Значення — команда з COMMAND_HANDLERS, тож тригер поводиться як набрана команда
# (ті самі права, те саме автовидалення повідомлення).
TEXT_TRIGGERS = {
    "гонка": "/check",
    "стата": "/cw_stats",
}
# Розділові знаки й лапки навколо слова ігноруємо: «гонка?» — теж тригер.
_TRIGGER_STRIP_CHARS = " \t.,!?:;-—–«»\"'()[]"


def text_trigger_command(text):
    """
    Команда для слова-тригера або None.

    Збігатися має ВСЕ повідомлення, а не підрядок: інакше «як там гонка?» посеред
    розмови запускало б /check.
    """
    if not text:
        return None
    word = text.strip().lower().strip(_TRIGGER_STRIP_CHARS)
    return TEXT_TRIGGERS.get(word)


def _backfill_player_telegram_ids_from_message(message, username_lower):
    """
    Якщо @username збігається з players[].tg цього клану — зберігаємо telegram_user_id
    (Bot API не дає отримати user_id лише з ніка без повідомлення / reply-link).
    """
    if message.chat.type not in ("group", "supergroup"):
        return False
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        return False
    clan_tag = conf.get("tag")
    if not clan_tag:
        return False
    uid = message.from_user.id
    dirty = False
    for p in db["players"].values():
        if not p.get("in_clan") or p.get("clan_tag") != clan_tag:
            continue
        t = (p.get("tg") or "").lstrip("@").strip().lower()
        if t != username_lower:
            continue
        if p.get("telegram_user_id") != uid:
            p["telegram_user_id"] = uid
            dirty = True
    return dirty


def refresh_player_username(message):
    """
    Оновити @username прив'язаних гравців і сказати про зміну в чат соруків.

    Прив'язка тримається на `telegram_user_id` — він у Telegram не міняється
    ніколи. А `@username` міняється будь-коли, і звільнений нік Telegram віддає
    комусь іншому. Тому нік у нас — це ПІДПИС, а не ключ.

    Доти його не оновлював ніхто: `_backfill_...` лише дописує id, коли нік
    збігся, і жодне місце не переписує сам нік. Тобто людина міняла нік — і в
    базі назавжди лишався старий. Видно це ставало пізніше й криво: `/all`
    тегає неіснуючий нік, сорук шукає людину в списку й не знаходить.

    Знайти нового власника ніка бот не може: Bot API не вміє шукати людину за
    `@username` (перевірено — «chat not found»). Тому єдиний надійний момент —
    саме цей: людина щойно написала, і в повідомленні є і її id, і її поточний
    нік.

    Повертає список змін: [(clan_tag, ім'я гравця, було, стало)].
    """
    user = getattr(message, "from_user", None)
    uid = getattr(user, "id", None)
    if not uid:
        return []
    now = (getattr(user, "username", "") or "").strip().lstrip("@")
    now_cmp = now.lower()

    changes = []
    for tag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan"):
            continue
        if p.get("telegram_user_id") != uid:
            continue
        was = str(p.get("tg") or "").strip().lstrip("@")
        if was.lower() == now_cmp:
            continue
        p["tg"] = f"@{now}" if now else None
        # П'ятий елемент — хто це в Telegram (id + ім'я): без @ сорук інакше не знайде людину
        # (02.10.2026: @Koroll у базі був чужим — його вже зайняв інший, а прив'язаний «Я ПРЕЖНИЙ» без @).
        changes.append((p.get("clan_tag"), p.get("name") or tag, was, now,
                        (uid, getattr(user, "first_name", None))))
    return changes


def notify_username_changes(changes):
    """
    Сказати соручому чату кожного зачепленого клану. Один рядок, без драми.

    Пишемо саме в лог-чат клану, а не в основний: це службова дрібниця, і в
    загальному чаті вона була б шумом. Кому нема лог-чату — просто мовчимо:
    прив'язка однаково вціліла, бо тримається на id.
    """
    if not changes:
        return
    by_clan = {}
    for clan_tag, name, was, now, *who in changes:
        by_clan.setdefault(clan_tag, []).append((name, was, now, who[0] if who else None))
    clans = db.get("clans") or {}
    for clan_tag, rows in by_clan.items():
        conf = clans.get(normalize_tag(clan_tag or "")) or {}
        log_id = conf.get("log_chat_id")
        if not log_id:
            continue
        lines = []
        for name, was, now, acc in rows:
            who = f"<b>{html.escape(str(name))}</b>"
            if acc and acc[0]:
                label = html.escape(str(acc[1] or "акаунт"))
                who += f" (<a href='tg://user?id={int(acc[0])}'>{label}</a>)"
            if now:
                lines.append(
                    f"• {who}: @{html.escape(was)} → @{html.escape(now)}"
                    if was else f"• {who}: тепер @{html.escape(now)}"
                )
            else:
                lines.append(
                    f"• {who}: прибрав @{html.escape(was)} — тегати нічим"
                )
        text = (
            "🔤 <b>Змінився нік у Telegram</b>\n\n" + "\n".join(lines)
            + "\n\n<i>Прив'язку це не зламало — вона тримається на id акаунта, "
            "а не на ніку. Оновив сам.</i>"
        )
        try:
            bot.send_message(int(log_id), text, parse_mode="HTML")
        except Exception as e:
            logger.debug("notify_username_changes: чат %s — %s", log_id, e)


@bot.message_handler(func=lambda m: True, content_types=['text'])
def global_handler(message):
    # Оновлюємо кеш користувачів + (у групі клану) прив'язку id до складу за збігом @username у БД
    db_changed = False
    if message.chat.type in ("group", "supergroup") and message.from_user:
        try:
            from . import reception_clean

            reception_clean.note_seen(db, message.chat.id, message.from_user.id, msg_id=message.message_id)
        except Exception as e:  # noqa: BLE001
            logger.debug("reception_clean seen: %s", e)
        # 💤 Живий чат — живий клан (clan_bot/clan_sleep.py): мітка в пам'яті; зняли авто-паузу — зберігаємо.
        if not getattr(message.from_user, "is_bot", False):
            try:
                from . import clan_sleep

                _sconf = get_clan_config_by_chat(message.chat.id)
                if _sconf is not None and clan_sleep.touch(_sconf):
                    db_changed = True
            except Exception as e:  # noqa: BLE001
                logger.debug("clan_sleep touch: %s", e)
    if message.from_user.username:
        username_lower = message.from_user.username.lower()
        if "users_cache" not in db:
            db["users_cache"] = {}
        if db["users_cache"].get(username_lower) != message.from_user.id:
            db["users_cache"][username_lower] = message.from_user.id
            db_changed = True
        if _backfill_player_telegram_ids_from_message(message, username_lower):
            db_changed = True
    # Нік міг і змінитись — це єдиний момент, коли ми бачимо і id, і новий нік
    # одночасно. Перевіряємо навіть коли ніка немає зовсім: його могли прибрати.
    _uname_changes = refresh_player_username(message)
    if _uname_changes:
        db_changed = True
    if db_changed:
        save_db(db)
    if _uname_changes:
        notify_username_changes(_uname_changes)
    
    # --- ЛОГІКА ДЛЯ ПРИВАТНИХ ПОВІДОМЛЕНЬ ---
    # Примітка: /start у приваті обробляє handle_start (handlers_commands); сюди він не потрапляє.
    if message.chat.type == "private":
        # Ролі могли змінитись від минулої розмови — кнопка застосунку має
        # зʼявитись чи зникнути сама. Виклик дешевий: API смикаємо лише тоді,
        # коли стан справді змінився.
        sync_private_menu_button(message.from_user.id)
        if is_prichina_command_message(message):
            prichina_cmd(message)
            return
        # Персональні нагадування — налаштування самого гравця, тому пускаємо
        # їх повз гейт підписки, як і /причина.
        if is_reminders_command_message(message):
            reminders_cmd(message)
            return
        # /app теж повз гейт: команда й так лише для адмінів, а Telegram
        # відкриває застосунок саме в приватному чаті.
        if is_app_command_message(message):
            app_cmd(message)
            return
        text = (message.text or "").strip()
        if text.startswith("/"):
            cmd = text.split()[0].split("@")[0].lower()
            # 🎁 Халява — керування (лише власник бота, лише приват; clan_bot/freebies_bot.py).
            if cmd == "/freebies" and is_bot_owner(message.from_user.id):
                from . import freebies_bot

                freebies_bot.owner_cmd(message)
                return
            # 🔥 Підсилені картки сезону / офіційний баланс (clan_bot/season_cards.py) — лише власник.
            if cmd == "/boost" and is_bot_owner(message.from_user.id):
                from . import season_cards

                season_cards.owner_cmd(bot, db, save_db, message)
                return
            # 📢 Канал новин (clan_bot/news_channel.py) — лише власник, лише приват.
            if cmd == "/channel" and is_bot_owner(message.from_user.id):
                from . import news_channel

                news_channel.owner_cmd(bot, db, message)
                return
            # Тест нових тижневих повідомлень (07.10.2026) — лише власник, лише собі (clan_bot/report_test.py).
            if cmd in ("/test_week", "/test_plan") and is_bot_owner(message.from_user.id):
                from . import report_test

                report_test.handle(bot, db, message, "week" if cmd == "/test_week" else "plan")
                return
            _plang = get_private_chat_ui_lang(
                message.from_user.id,
                getattr(message.from_user, "language_code", None),
            )
            # Доти тут стояло «оформіть підписку» — на БУДЬ-ЯКУ команду в
            # приваті, хоча підписки тоді не існувало. Команди просто живуть у чаті клану.
            need_sub = tr(
                _plang,
                "Команди працюють у чаті клану, а тут — меню й застосунок. "
                "Напишіть <code>/start</code>.",
                "Commands work in the clan chat; here you have the menu and the app. "
                "Send <code>/start</code>.",
            )
            try:
                bot.send_message(message.chat.id, need_sub, parse_mode="HTML")
            except Exception as e:
                logger.debug("private /command subscription hint failed: %s", e)
            return
        # Текст без слеша в ЛС ігноруємо
        return

    if message.chat.id == RECEPTION_CHAT_ID:
        if (message.text or "").strip().startswith(('/', '!', '.')):
            try:
                bot.delete_message(message.chat.id, message.message_id)
            except Exception:
                pass
            return

    try:
        text = (message.text or "").strip()

        # --- 📋 ШАБЛОНИ ВІДПОВІДЕЙ СОРУКА (clan_bot/reply_templates.py) ---
        # «шаблони» — показати свої кнопки; кнопка у відповідь на повідомлення гравця — шаблон йому.
        # Першим: назва кнопки («Defenders») не має піти далі — ні в тригери, ні в підключення групи.
        if message.chat.type in ("group", "supergroup") and text and not text.startswith("/"):
            from . import reply_templates

            # Відповідь числами на /season, /rating чи /list — «Успішність гравців» (numbered_reply, 06.10.2026).
            if message.reply_to_message:
                try:
                    from . import numbered_reply

                    if numbered_reply.handle(bot, db, message, is_admin,
                                             lang=get_clan_language_for_chat(message.chat.id)):
                        return
                except Exception as e:
                    logger.error("numbered_reply: %s", e, exc_info=True)

            reply_templates.note(message)      # останні повідомлення гравців — кому відповідати шаблоном
            try:
                # Приймальня: кнопки шаблонів сорукові «за замовчуванням» — без слова «шаблони».
                reply_templates.auto_show(bot, db, message, is_admin, reception_chat_ids(), save=save_db)
            except Exception as e:
                logger.error("reply_templates.auto_show: %s", e, exc_info=True)
            try:
                if reply_templates.handle(bot, db, message, is_admin, ranks_fn=ukraine_cw_trophy_ranks_cached):
                    return
            except Exception as e:
                logger.error("reply_templates: %s", e, exc_info=True)

        # --- СЛОВА-ТРИГЕРИ: «гонка» = /check, «стата» = /cw_stats ---
        # Далі текст іде звичайним шляхом команди, тому працює все як у набраної:
        # права, автовидалення, виняток на видалення для /check.
        # Не-адміну слово нічого не робить (мовчки, як звичайне повідомлення) —
        # інакше бот відповідав би «тільки адміни» на кожну згадку в розмові.
        if message.chat.type in ("group", "supergroup") and not text.startswith("/"):
            _trigger = text_trigger_command(text)
            # Тригери — окремий модуль: комусь у чаті зручно, а комусь заважає,
            # що бот реагує на голе слово.
            _conf = get_clan_config_by_chat(message.chat.id) if _trigger else None
            if (
                _trigger
                and is_admin(message.from_user.id, message.chat.id)
                and (_conf is None or is_module_enabled(_conf, "triggers"))
            ):
                text = _trigger

        # --- ПРИВ'ЯЗКА ВІДПОВІДДЮ: сорук відповідає «лінк» / «анлінк» на повідомлення гравця ---
        # (clan_bot/link_reply.py). Не сорук — мовчимо: слово в розмові не має смикати бота.
        if message.chat.type in ("group", "supergroup") and message.reply_to_message and not text.startswith("/"):
            from . import link_reply

            _lk = link_reply.word_kind(text)
            if _lk and get_clan_config_by_chat(message.chat.id) and is_admin(message.from_user.id, message.chat.id):
                from . import link_reply_bot

                try:
                    link_reply_bot.handle(message, _lk)
                except Exception as e:
                    logger.error("link_reply: %s", e, exc_info=True)
                return

        # --- 🔇 МУТ ВІДПОВІДДЮ: сорук відповідає «мут 10хв / 1г / 1д [причина]» або «анмут» (clan_bot/mute.py) ---
        # Або без відповіді: «мут 1г @нік [причина]» / «анмут @нік» (20.10.2026).
        if message.chat.type in ("group", "supergroup") and not text.startswith("/"):
            from . import mute as _mute

            _mc = _mute.parse(text)
            _mconf = get_clan_config_by_chat(message.chat.id) if _mc else None
            if _mc and _mconf and is_admin(message.from_user.id, message.chat.id):
                try:
                    _who, _rest, _unknown = _mute.mention_target(bot, message, db)
                    if _unknown:
                        send_temp_message(message.chat.id, tr(
                            _mconf.get("language") or "uk",
                            f"🤷 Не знаю, хто такий @{html.escape(_unknown)}: бот бачить людину, лише коли вона "
                            "писала в чаті. Відповідай «мут» на її повідомлення або обери її з підказок після «@».",
                            f"🤷 I don't know @{html.escape(_unknown)} yet: the bot only sees people who have written "
                            "in the chat. Reply “mute” to their message or pick them from the “@” suggestions."),
                            delay=60, parse_mode="HTML")
                    elif _who or message.reply_to_message:
                        _mute.handle(bot, message, _mute.parse(_rest) if _who else _mc, db, OWNER_ID, _mconf,
                                     target=_who)
                        save_db(db)
                except Exception as e:
                    logger.error("mute: %s", e, exc_info=True)
                if _unknown or _who or message.reply_to_message:
                    return

        # --- ПІДКЛЮЧЕННЯ В ГРУПІ: тег клану в чаті без клану (connect_group.py) ---
        # Доти тут жила окрема копія підключення (тег → одразу прив'язка, без картки
        # «Це твій клан?» і без вибору мови). Тепер один шлях із карткою для всіх.
        if (
            message.chat.type in ["group", "supergroup"]
            and not text.startswith("/")
            and not get_clan_config_by_chat(message.chat.id)
        ):
            from . import connect_group

            try:
                if connect_group.on_group_text(message, text):
                    return
            except Exception as e:
                logger.error("connect_group: тег у %s: %s", message.chat.id, e, exc_info=True)
                return

        # --- Приймальня: якщо гравець кидає свій #TAG, шлемо посилання на RoyaleAPI ---
        if message.chat.type in ["group", "supergroup"] and not text.startswith("/"):
            # В онбордингу адміністратор надсилає #TAG клану.
            # У цей момент не можна сприймати цей тег як заявку гравця для приймальні.
            onboarding = db.get("onboarding") or {}
            state = onboarding.get(str(message.chat.id)) or {}
            conf_exists = get_clan_config_by_chat(message.chat.id)
            if state.get("state") == "await_tag" or not conf_exists:
                return
            # Надсилаємо лінку тільки якщо ЦЕ цей чат є "приймальнею" для відповідного клану.
            # Раніше був пошук по всіх кланах, через що за наявності кількох конфігів
            # лінка могла з'являтися і в не-приймальніх чатах.
            # Основний чат приймальнею не буває: там #теги — це обговорення, а не заявки.
            if str(reception_mod.reception_chat(conf_exists)) != str(message.chat.id):
                return
            if not setting_enabled(conf_exists, "reception_tag_reply"):
                return

            _ap = reception_mod.applicant_tag(text, (db.get("clans") or {}).keys())
            if _ap:
                player_tag = normalize_tag(_ap)
                url = f"https://royaleapi.com/player/{player_tag}"
                _rlang = conf_exists.get("language") or "uk"
                # Збір займає секунду-дві (профіль + журнали гонок) — кажемо, що робимо, і потім прибираємо.
                _wait = None
                try:
                    _wait = bot.send_message(
                        message.chat.id,
                        tr(_rlang, f"⏳ Збираю статистику <code>#{player_tag}</code> з гри…",
                           f"⏳ Collecting <code>#{player_tag}</code> stats from the game…"),
                        parse_mode="HTML", reply_to_message_id=message.message_id, allow_sending_without_reply=True)
                except Exception as e:
                    logger.debug(f"reception wait note: {e}")
                pdata = None
                try:
                    pdata = player_api_request(player_tag)
                    mastery_label = format_player_mastery_label(player_tag, player_data=pdata)
                except Exception as e:
                    logger.debug(f"reception mastery lookup error for #{player_tag}: {e}")
                    mastery_label = "CL ?"
                if not pdata:
                    # Гравця з таким тегом немає (тег клану, опечатка) — мовчимо, без «CL — ?» (21.10.2026).
                    if _wait is not None:
                        try:
                            bot.delete_message(message.chat.id, _wait.message_id)
                        except Exception:
                            pass
                    return
                # 06.10.2026: увесь рядок — посилання; «CL — 2178» без позначки «приблизно».
                msg = (
                    f"🔗 <a href='{url}'><b>{tr(_rlang, 'Профіль гравця на RoyaleAPI', 'Player profile on RoyaleAPI')}</b></a>\n"
                    f"<b>{html.escape(str(mastery_label).replace('CL ', 'CL — ', 1))}</b>"
                )
                # Вимоги клану (Налаштування → Приймальня): одразу видно, чи підходить заявник.
                _ok, _line, _cl = None, "", None
                try:
                    _cl = get_player_collection_level(player_tag, player_data=pdata) if pdata else None
                    _ok, _line = reception_mod.evaluate(
                        conf_exists.get("reception_req"), _cl,
                        (pdata or {}).get("trophies"), (pdata or {}).get("warDayWins"), _rlang)
                    if _line:
                        msg += "\n\n" + _line
                except Exception as e:
                    logger.debug(f"reception evaluate #{player_tag}: {e}")
                if setting_enabled(conf_exists, "reception_ping_staff"):
                    _ping = reception_mod.staff_mentions(db, conf_exists)
                    if _ping:
                        msg += "\n🔔 " + _ping
                # Картка КВ новачка фото (newcomer_card, 05.10.2026; 06.10 — 6 тижнів і КВ-колоди); не намалювалась —
                # текст, як доти. Тижні й колоди — різні запити до гри, тож паралельно.
                _photo = None
                _entries, _decks, _dkind, _rated = [], [], None, []
                if pdata:
                    try:
                        from concurrent.futures import ThreadPoolExecutor

                        from . import newcomer_card
                        from .handlers_commands import _bot_username
                        from .weekly_digest import _sprite

                        with ThreadPoolExecutor(max_workers=2) as _ex:
                            _f_weeks = _ex.submit(
                                newcomer_card.collect, player_tag,
                                normalize_tag(((pdata.get("clan") or {}).get("tag")) or ""), conf_exists.get("tag"))
                            _f_decks = _ex.submit(newcomer_card.war_decks, player_tag)
                            _entries = _f_weeks.result()
                            try:
                                _decks, _dkind = _f_decks.result(), "war"
                            except Exception as e:
                                logger.debug(f"reception war decks #{player_tag}: {e}")
                                _decks, _dkind = [], "war"
                        if not _decks:
                            # КВ у журналі гри немає — може, бот пам'ятає його КВ-колоди з наших кланів
                            _decks = newcomer_card.archived_war_decks(player_tag, (db.get("clans") or {}).keys())
                        # Для поради «куди» (reception_auto): немає КВ-колод — колоди з рейтингових боїв.
                        _rated = [] if _decks else newcomer_card.recent_decks(player_tag)
                        if not _decks:
                            _decks, _dkind = newcomer_card.current_deck(pdata), "current"
                        try:
                            _leagues = newcomer_card.league_rates(_entries)
                        except Exception as e:
                            logger.debug(f"reception leagues #{player_tag}: {e}")
                            _leagues = None
                        _spr, _idx = _sprite() if _decks else (None, None)
                        _photo = newcomer_card.render(pdata, _cl, _entries, _ok, _line, bot_name=_bot_username(),
                                                      lang=_rlang, decks=_decks, decks_kind=_dkind,
                                                      sprite_png=_spr, sprite_index=_idx, leagues=_leagues)
                    except Exception as e:
                        logger.warning(f"reception newcomer card #{player_tag}: {e}")
                        _photo = None
                try:
                    if _photo:
                        _card = bot.send_photo(message.chat.id, _photo, caption=msg[:1024], parse_mode="HTML",
                                               reply_to_message_id=message.message_id, allow_sending_without_reply=True)
                    else:
                        _card = bot.send_message(
                            message.chat.id,
                            msg,
                            parse_mode="HTML",
                            disable_web_page_preview=False,
                        )
                    from . import reception_clean

                    reception_clean.remember_msg(db, message.chat.id, message.from_user.id,
                                                 getattr(_card, "message_id", None))
                except Exception as e:
                    logger.debug(f"reception RoyaleAPI link send error: {e}")
                # 🤖 Приймальня-автомат: порада, куди вступати, соруку «оформіть», повно — ротація в гілку.
                # Окремим потоком: кандидати ротації — кілька запитів до гри.
                # Тег кинув сорук (чужий, щоб глянути) — не новачок: порад і повідомлень соруку не треба.
                if pdata and not is_admin(message.from_user.id, message.chat.id):
                    def _auto(_m=message, _t=player_tag, _p=pdata, _c=_cl, _en=_entries,
                              _dk=(_decks if _dkind == "war" else []), _cf=conf_exists, _lg=_rlang, _rd=_rated):
                        try:
                            from . import reception_auto

                            reception_auto.handle_tag(bot, db, _m.chat.id, _m, _t, _p, _c, _en, _dk, _cf, _lg,
                                                      rated_decks=_rd)
                            save_db(db)
                        except Exception as _e:  # noqa: BLE001
                            logger.warning("reception_auto: %s", _e, exc_info=True)

                    threading.Thread(target=_auto, name="reception_auto", daemon=True).start()
                if _wait is not None:
                    try:
                        bot.delete_message(message.chat.id, _wait.message_id)
                    except Exception:
                        pass
                # Мовчки — підпис у чаті = нік із гри (05.10.2026). Лише автору тега (сорук, що кинув чужий
                # тег, не отримає чужого ніка) і не анонімному адміну; ручний підпис і адмінів не чіпаємо.
                _u = message.from_user
                if (pdata and pdata.get("name") and not getattr(_u, "is_bot", False)
                        and not getattr(message, "sender_chat", None)
                        and not is_admin(_u.id, message.chat.id)):
                    try:
                        from . import member_tags

                        member_tags.reception_tag(message, pdata["name"], player_tag)
                    except Exception as e:
                        logger.debug("reception tag #%s: %s", player_tag, e)
        is_command = False

        if text.startswith('/'):
            cmd = text.split()[0].split('@')[0].lower()
            is_command = True
            
            if cmd in COMMAND_HANDLERS:
                # Клан на паузі (clan_bot/clan_pause.py) — пояснюємо й нічого не робимо.
                if message.chat.type in ("group", "supergroup") and not is_bot_owner(message.from_user.id):
                    from . import clan_pause
                    from .support import CONTACT

                    _pz = get_clan_config_by_chat(message.chat.id)
                    if _pz is not None and clan_pause.is_paused(_pz):
                        send_temp_message(message.chat.id,
                                          clan_pause.chat_notice(_pz, _pz.get("language") or "uk", CONTACT),
                                          delay=SYS_MSG_DELAY)
                        return
                # Для цифр росту (clan_bot/growth.py): клан справді користується ботом. Лише в
                # пам'яті — на диск піде з найближчим save_db, окремий запис того не вартий.
                if message.chat.type in ("group", "supergroup"):
                    _gconf = get_clan_config_by_chat(message.chat.id)
                    if _gconf is not None:
                        _gconf["last_cmd_ts"] = int(time.time())
                # Вимкнений модуль не просто ховає команду з меню — він її й не
                # виконує. Інакше стара команда з історії чату працювала б далі,
                # і «вимкнув, а воно відповідає» виглядало б як баг.
                _off = module_off_for_command(message.chat.id, cmd)
                if _off:
                    conf = get_clan_config_by_chat(message.chat.id)
                    lang = (conf or {}).get("language") or "uk"
                    send_temp_message(
                        message.chat.id,
                        tr(
                            lang,
                            f"🧩 Модуль <b>{module_label(_off, lang)}</b> вимкнено. "
                            "Увімкнути можна в застосунку: /app → Конструктор.",
                            f"🧩 The <b>{module_label(_off, lang)}</b> module is off. "
                            "Turn it on in the app: /app → Modules.",
                        ),
                        delay=SYS_MSG_DELAY,
                        parse_mode="HTML",
                    )
                    return
                COMMAND_HANDLERS[cmd](message)
            elif cmd == '/sync':
                if is_admin(message.from_user.id, message.chat.id):
                    clan_tag = get_clan_tag_for_chat(message.chat.id)
                    clans = db.get("clans", {})
                    conf = clans.get(clan_tag) if clan_tag else None
                    if not conf:
                        send_temp_message(message.chat.id, "⚠️ Для цього чату ще не налаштований клан. Виконай <code>/set_clan #TAG</code> і спробуй ще раз.", delay=SYS_MSG_DELAY, parse_mode='HTML')
                    else:
                        sync_and_welcome_for_clan(conf)
                        send_temp_message(message.chat.id, "✅ Дані клану оновлено.", delay=SYS_MSG_DELAY)
                else: send_denied_message(message)
            elif cmd == '/set_defense':
                if is_admin(message.from_user.id, message.chat.id):
                    clan_tag = get_clan_tag_for_chat(message.chat.id)
                    if not clan_tag:
                        send_temp_message(message.chat.id, "⚠️ Спочатку налаштуй клан: <code>/set_clan #TAG</code>", delay=SYS_MSG_DELAY, parse_mode='HTML')
                    else:
                        by_clan = db.get("defense_text_by_clan") or {}
                        by_clan[clan_tag] = text[13:].strip()
                        db["defense_text_by_clan"] = by_clan
                        if clan_tag == CLAN_TAG:
                            db["defense_text"] = by_clan[clan_tag]  # sync for backward compat
                        save_db(db)
                        send_temp_message(message.chat.id, "✅ Текст оновлено.", delay=SYS_MSG_DELAY)
                else: send_denied_message(message)
            
            # Admins Mgmt
            elif cmd in ['/addadmin', '/deladmin', '/addsuper', '/delsuper']:
                if not message.reply_to_message:
                    is_command = False
                else:
                    cid = str(message.chat.id)
                    chat_admins = db.get("chat_admins") or {}
                    roles = chat_admins.get(cid) or {"owner": [], "super": [], "admin": []}
                    if cmd in ['/addadmin', '/deladmin'] and not is_super_admin(message.from_user.id, message.chat.id):
                        send_denied_message(message)
                    elif cmd in ['/addsuper', '/delsuper'] and not (
                        is_bot_owner(message.from_user.id)
                        or is_chat_owner(message.from_user.id, message.chat.id)
                    ):
                        send_temp_message(
                            message.chat.id,
                            "⛔️ Супер-адмінів цього чату може змінювати лише власник бота або власник чату.",
                            delay=10,
                        )
                    else:
                        target = message.reply_to_message.from_user.id
                        if cmd == '/addadmin':
                            if target not in roles["admin"]:
                                roles["admin"].append(target)
                            msg = "🛡 Адмін цього чату доданий."
                        elif cmd == '/deladmin':
                            if target in roles["admin"]:
                                roles["admin"].remove(target)
                            msg = "❌ Адмін цього чату видалений."
                        elif cmd == '/addsuper':
                            if target not in roles["super"]:
                                roles["super"].append(target)
                            msg = "⭐️ Супер-адмін цього чату доданий."
                        elif cmd == '/delsuper':
                            if target in roles["super"]:
                                roles["super"].remove(target)
                            msg = "❌ Супер-адмін цього чату видалений."
                        chat_admins[cid] = roles
                        db["chat_admins"] = chat_admins
                        save_db(db)
                        still_elevated = (
                            is_bot_owner(target)
                            or target in roles.get("owner", [])
                            or target in roles.get("super", [])
                            or target in roles.get("admin", [])
                        )
                        sync_member_command_menu(message.chat.id, target, still_elevated)
                        send_temp_message(message.chat.id, msg, delay=SYS_MSG_DELAY)
            else:
                is_command = False
        
        if is_command and message.chat.type in ['group', 'supergroup']:
            # Повідомлення з командами /defense та /check не видаляємо — список має лишатися в чаті
            skip_delete = (cmd in ('/defense', '/check'))
            if not skip_delete:
                try:
                    threading.Thread(target=delete_msg_later, args=(message.chat.id, message.message_id, COMMAND_DELETE_DELAY), daemon=True).start()
                except: pass

    except Exception as e:
        if _is_connection_error(e):
            logger.warning(f"Handler Error (з'єднання): {e}")
        else:
            logger.error(f"Handler Error: {e}")

