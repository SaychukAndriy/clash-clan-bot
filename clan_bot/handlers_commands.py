"""
Модуль пакета clan_bot (колишній фрагмент bot.py).
"""

from .logging_config import _get_timezone, _t, format_clan_db_last_persist_line_html, is_cw_training_effective
from .display_names import cw_debtor_tag_lines, escape_player_name_html
from .sync_cw import *
from .sync_cw import (
    _fetch_last_week_cw_rows,
    _cw_last_week_context_note_html,
    _cw_race_keys_match,
    _cw_race_tracker_key,
)
import hashlib
import html
import os
import time
import traceback

from . import archive_store
from .clan_api import (
    _is_connection_error,
    get_clan_config_by_chat,
    has_clan_chat_role,
    get_clan_language_for_chat,
    get_player_collection_level,
    format_player_mastery_label,
    get_private_chat_ui_lang,
    is_module_enabled,
    resolve_player_level_for_analytics,
    heavy_command_busy_reply,
    heavy_command_clear_busy,
    reply_transport_overload_hint,
    set_private_chat_ui_lang,
)
from .config_runtime import is_bot_owner  # noqa: E402 — власник або співвласник бота (20.11.2026)
from .config_runtime import (
    CW_CHECK_HOUR_SLOTS,
    DB_FILE,
    DEFENSE_HOUR_SLOTS,
    MINIAPP_SHORT_NAME,
    MINIAPP_URL,
    ALL_MEMBERS_CHUNK_SIZE,
    CHECK_MSG_DELAY,
    clash_official_api_unavailable_check,
    clash_official_api_unavailable_data,
    command_busy_analytics,
    command_busy_chart,
)
from .i18n import tr
from .clash_api_health import format_api_status_html
from .analytics import cw_auto_check_finished_by_three_days_candidate, rating_row_per_week
from .cw_fail_notify import notify_cw_stats_failure
from .cw_excuse import (
    CW_EXCUSE_MAX_LEN,
    CW_EXCUSE_MIN_LEN,
    build_cw_excuse_days_markup,
    build_cw_excuse_manage_markup,
    clear_cw_excuse,
    clear_cw_excuse_pending,
    build_cw_excuse_account_markup,
    find_linked_player_for_user,
    find_linked_players_for_user,
    find_player_by_tg_username,
    format_excuse_days_label,
    format_excuse_remaining_days_label,
    get_cw_excuse,
    get_cw_excuse_pending,
    get_excuse_rows_for_clan,
    is_prichina_command_message,
    parse_cw_excuse_days_callback,
    parse_prichina_args,
    parse_prichina_tag_and_reason,
    parse_prichina_username_and_reason,
    save_cw_excuse,
    set_cw_excuse_pending,
    user_owns_player,
)
from .cw_penalties import build_cw_penalties_parts, format_cw_excusers_report
from .cw_rollover import (
    _parse_hm_string,
    cw_day_end_local_hm,
    cw_time_until_start,
    format_cw_time_left,
    learn_cw_rollover_utc_hms,
)
from .cw_rotation import (
    format_alliance_rotation_report,
    rotation_direction_arrow,
    format_clan_rotation_report,
    format_promote_to_elder_report,
    format_rotation_draft_text,
)
from . import alliance_invites
from .alliance import alliance_by_id, alliance_for_clan
from .alliance_weekly_report import format_alliance_weekly_report
from .button_style import DANGER, PRIMARY, SUCCESS, styled
from .dm_reminders import (
    DM_FAIL_BLOCKED,
    DM_KIND_CW,
    DM_KIND_DEFENSE,
    DM_PREF_KINDS,
    DM_PREF_MIN_PER_DAY,
    DM_START_PAYLOAD,
    build_dm_pref_kind_markup,
    build_dm_prefs_menu_markup,
    dm_pref_is_active,
    dm_pref_skips_chat_tag,
    dm_prefs_blockers,
    dm_prefs_player_names,
    format_dm_pref_kind_screen,
    format_dm_prefs_menu,
    toggle_dm_pref_no_chat_tag,
    get_dm_prefs,
    dm_prefs_player_entries,
    set_dm_pref_enabled,
    toggle_dm_pref_hour,
    bot_deep_link,
    build_invite_markup,
    build_invite_messages,
    clear_dm_unreachable,
    cw_is_training_now,
    format_remind_preview,
    format_reminder_report,
    link_player_by_username,
    remind_audience,
    send_cw_reminders,
    send_defense_reminders,
)


def _reply_module_disabled(message, lang):
    """Гейт конструктора Mini App: модуль вимкнено для цього клану."""
    bot.reply_to(
        message,
        tr(
            lang,
            "ℹ️ Цю функцію вимкнено для вашого клану. Увімкнути можна в конструкторі.",
            "ℹ️ This feature is disabled for your clan. Enable it in the constructor.",
        ),
    )


def _answer_callback_query_safe(call_id, text=None, show_alert=False):
    """Telegram вимагає answerCallbackQuery протягом ~10 с; після довгої роботи query прострочується."""
    try:
        return bot.answer_callback_query(call_id, text, show_alert=show_alert)
    except Exception as e:
        desc = (getattr(e, "description", None) or str(e)).lower()
        if "query is too old" in desc or "query id is invalid" in desc:
            return None
        logger.debug("answer_callback_query failed: %s", e)
        return None


# ==========================================
# 🎮 КОМАНДИ
# ==========================================
# Команди для ВСІХ учасників групи (без адмінських прав)
COMMANDS_USER_UK = [
    types.BotCommand("me", "Моя статистика"),
    types.BotCommand("prichina", "Причина пропуску КВ (також /причина)"),
]
COMMANDS_USER_EN = [
    types.BotCommand("me", "My stats"),
    types.BotCommand("prichina", "CW skip reason (also /причина)"),
]
# `/app` і `/api_status` СВІДОМО не в цьому списку, хоч і працюють. Меню «/» —
# це те, чим користуються щодня; кожен зайвий рядок у ньому робить потрібне
# довшим для пошуку. Застосунок відкривають кнопкою меню бота в приваті, а
# статус API дивляться раз на місяць, коли щось не так.
# Команди для адмінів чату (відображаються Telegram-адмінам групи,
# а також вручну для бот-рівневих admin/super/owner — див. sync_member_command_menu)
# Порядок — за частотою (02.10.2026): що набирають щодня, те й угорі. Описи короткі: Telegram їх обрізає.
# Перейменовані (/rating, /season, /rivals) старими назвами теж працюють — у меню лише нові.
# /setup і /penalties прибрані з меню, але працюють: налаштування — у застосунку, активність — у «Звітах».
COMMANDS_ADMIN_UK = [
        types.BotCommand("check", "Хто не відіграв КВ — список і тег"),
        types.BotCommand("cw_stats", "Гонка зараз: місце, лодка, пропуски"),
        types.BotCommand("rating", "Рейтинг КВ за 5 тижнів (картинка)"),
        types.BotCommand("me", "Моя статистика (у відповідь — чужа)"),
        types.BotCommand("prichina", "Причина пропуску КВ"),
        types.BotCommand("defense", "Захист човна: топ-15 за CL"),
        types.BotCommand("all", "Скликати всіх прив'язаних"),
        types.BotCommand("itsme", "Заклик прив'язати акаунти «🎮 Це я»"),
        types.BotCommand("remind", "Нагадати в приват про КВ чи захист"),
        types.BotCommand("rivals", "Суперники в гонці"),
        types.BotCommand("season", "Рейтинг сезону по тижнях"),
        types.BotCommand("list", "Склад і прив'язки Telegram"),
        types.BotCommand("history", "Хто прийшов і пішов за 7 днів"),
        types.BotCommand("rotation", "Ротація клану: кого вгору, кого вниз"),
        types.BotCommand("rotation_all", "Ротація всього альянсу"),
        types.BotCommand("alliance_week", "Звіт альянсу за тиждень КВ"),
        types.BotCommand("help", "Довідка"),
        types.BotCommand("mutinfo", "Мут: як працює і хто зараз у муті"),
]
COMMANDS_ADMIN_EN = [
        types.BotCommand("check", "Who hasn't played war — list and tag"),
        types.BotCommand("cw_stats", "The race now: place, boat, misses"),
        types.BotCommand("rating", "War rating over 5 weeks (image)"),
        types.BotCommand("me", "My stats (as a reply — theirs)"),
        types.BotCommand("prichina", "War absence reason"),
        types.BotCommand("defense", "Boat defense: top 15 by CL"),
        types.BotCommand("all", "Summon everyone linked"),
        types.BotCommand("itsme", "Ask everyone to link “🎮 That's me”"),
        types.BotCommand("remind", "DM reminder about war or defense"),
        types.BotCommand("rivals", "Race rivals"),
        types.BotCommand("season", "Season rating by week"),
        types.BotCommand("list", "Roster and Telegram links"),
        types.BotCommand("history", "Who joined and left over 7 days"),
        types.BotCommand("rotation", "Clan rotation: who goes up or down"),
        types.BotCommand("rotation_all", "Whole alliance rotation"),
        types.BotCommand("alliance_week", "Alliance war week report"),
        types.BotCommand("help", "Help"),
        types.BotCommand("mutinfo", "Mutes: how it works and who is muted"),
]
COMMANDS_PRIVATE_UK = [
    types.BotCommand("start", "Початок роботи та умови підключення"),
    types.BotCommand("reminders", "Мої нагадування про КВ і захист (/нагадування)"),
    types.BotCommand("prichina", "Причина пропуску КВ (також /причина)"),
]
COMMANDS_PRIVATE_EN = [
    types.BotCommand("start", "Getting started and how to subscribe"),
    types.BotCommand("reminders", "My CW and defense reminders"),
    types.BotCommand("prichina", "CW skip reason (also /причина)"),
]


def setup_bot_commands_menu():
    """Встановлює список команд у меню "/" у Telegram (uk + en за language_code клієнта)."""
    try:
        bot.set_my_commands(COMMANDS_PRIVATE_UK, scope=types.BotCommandScopeAllPrivateChats())
        bot.set_my_commands(
            COMMANDS_PRIVATE_EN,
            scope=types.BotCommandScopeAllPrivateChats(),
            language_code="en",
        )
        # Звичайні учасники груп бачать лише /me
        bot.set_my_commands(COMMANDS_USER_UK, scope=types.BotCommandScopeAllGroupChats())
        bot.set_my_commands(
            COMMANDS_USER_EN,
            scope=types.BotCommandScopeAllGroupChats(),
            language_code="en",
        )
        # Telegram-адміни груп бачать повний список адмінських команд
        bot.set_my_commands(COMMANDS_ADMIN_UK, scope=types.BotCommandScopeAllChatAdministrators())
        bot.set_my_commands(
            COMMANDS_ADMIN_EN,
            scope=types.BotCommandScopeAllChatAdministrators(),
            language_code="en",
        )
        sync_reception_menus()
        # Default scope — лише команди для звичайних користувачів
        bot.set_my_commands(COMMANDS_USER_UK, scope=types.BotCommandScopeDefault())
        bot.set_my_commands(
            COMMANDS_USER_EN,
            scope=types.BotCommandScopeDefault(),
            language_code="en",
        )
        logger.debug("Bot commands menu updated")
    except Exception as e:
        logger.warning(f"set_my_commands failed: {e}")


def hidden_commands_for_chat(chat_id):
    """Назви команд, які цей чат не має бачити: їхні модулі вимкнені."""
    from .modules_registry import COMMAND_MODULE

    conf = get_clan_config_by_chat(chat_id)
    if not conf:
        return set()
    return {
        cmd for cmd, module_id in COMMAND_MODULE.items()
        if not is_module_enabled(conf, module_id)
    }


def sync_chat_command_menu(chat_id):
    """
    Приводить меню «/» цього чату у відповідність до увімкнених модулів.

    Коли все увімкнено, окреме меню чату ПРИБИРАЄМО, а не ставимо копію
    загального: інакше в кожного чату завівся б власний знімок списку команд,
    і після наступної правки коду вони б розійшлися — рівно та біда, яку вже
    лікує refresh_all_member_command_menus.
    """
    hidden = hidden_commands_for_chat(chat_id)
    try:
        scope = types.BotCommandScopeChat(chat_id=chat_id)
        if not hidden:
            bot.delete_my_commands(scope=scope)
            bot.delete_my_commands(scope=scope, language_code="en")
            return 0
        keep_uk = [c for c in COMMANDS_ADMIN_UK if c.command not in hidden]
        keep_en = [c for c in COMMANDS_ADMIN_EN if c.command not in hidden]
        bot.set_my_commands(keep_uk, scope=scope)
        bot.set_my_commands(keep_en, scope=scope, language_code="en")
        return len(hidden)
    except Exception as e:
        logger.warning("sync_chat_command_menu failed for chat=%s: %s", chat_id, e)
        return 0


def refresh_chat_command_menus():
    """
    Меню чатів після перезапуску. Чіпаємо лише ті, де щось вимкнено — решті
    підходить загальне меню, і зайві виклики API нікому не потрібні.
    """
    touched = 0
    for cid in list((db.get("bot_instances") or {})):
        try:
            chat_id = int(cid)
        except (TypeError, ValueError):
            continue
        if hidden_commands_for_chat(chat_id):
            sync_chat_command_menu(chat_id)
            touched += 1
    if touched:
        logger.info("refresh_chat_command_menus: оновлено меню чатів: %s", touched)
    return touched


# Чати, у яких персональне меню неможливе. Наповнюється з відповіді Telegram і
# живе до перезапуску: склад чатів за цей час не міняється, а зберігати в БД
# нема сенсу — при переїзді групи в супергрупу id однаково стане іншим.
_NO_MEMBER_SCOPE_CHATS = set()

# Відповіді Telegram, після яких ходити в цей чат більше немає сенсу НІКОЛИ в
# межах цього запуску. Три різні причини, один наслідок:
#
# - «upgraded to a supergroup» — оманливий текст: насправді Telegram просто не
#   вміє персональних меню у ЗВИЧАЙНИХ групах, лише в супергрупах, і жодного
#   переїзду не було. Перевірено дослідом: у супергрупі та сама область працює;
# - «chat not found» — чату немає;
# - «bot was kicked» / «group chat was deleted» — бота там більше немає.
#
# Через ці рядки лог роками виглядав так, ніби в базі повно мертвих чатів. На
# один запуск їх було 19, і серед них губилось справжнє.
_MEMBER_SCOPE_IMPOSSIBLE = (
    "upgraded to a supergroup",
    "chat not found",
    "bot was kicked",
    "group chat was deleted",
)


def reception_chat_ids():
    """
    Чати-приймальні всіх кланів (і стара спільна RECEPTION_CHAT_ID). Там меню соруків не показуємо
    (02.10.2026): приймальня — для тих, хто ХОЧЕ вступити, а /check, /rating тощо там без сенсу. Спільна
    приймальня в bot_instances записана за одним кланом, тож доти бот роздавав у ній меню його соруків.
    """
    from .reception import reception_chat

    ids = {str(reception_chat(c)) for c in (db.get("clans") or {}).values() if reception_chat(c)}
    if RECEPTION_CHAT_ID:
        ids.add(str(RECEPTION_CHAT_ID))
    return ids


def sync_reception_menus():
    """Адміни Telegram-групи приймальні бачать те саме, що й усі (а не загальне меню адмінів груп)."""
    for cid in reception_chat_ids():
        try:
            scope = types.BotCommandScopeChatAdministrators(chat_id=int(cid))
            bot.set_my_commands(COMMANDS_USER_UK, scope=scope)
            bot.set_my_commands(COMMANDS_USER_EN, scope=scope, language_code="en")
        except Exception as e:  # noqa: BLE001 — бота могли вилучити з приймальні
            logger.info("sync_reception_menus: %s — %s", cid, e)


def sync_member_command_menu(chat_id, user_id, elevated):
    """
    Оновлює меню "/" для конкретного учасника чату (BotCommandScopeChatMember).

    Бот-рівневі ролі (admin/super/owner з /addadmin, /addsuper, /set_chat_owner)
    — це власна система прав бота, окрема від реальних прав адміністратора
    Telegram. BotCommandScopeAllChatAdministrators реагує лише на справжніх
    Telegram-адмінів групи, тож без явного виклику тут меню користувача,
    якому видали бот-роль, не оновлюється сама по собі.

    У звичайній групі це неможливо — там пробуємо РАЗ на чат, а не на кожного
    учасника.
    """
    if chat_id in _NO_MEMBER_SCOPE_CHATS:
        return
    if elevated and str(chat_id) in reception_chat_ids():
        elevated = False            # у приймальні персонального меню соруків немає — і давнє прибираємо
    try:
        scope = types.BotCommandScopeChatMember(chat_id=chat_id, user_id=user_id)
        if elevated:
            bot.set_my_commands(COMMANDS_ADMIN_UK, scope=scope)
            bot.set_my_commands(COMMANDS_ADMIN_EN, scope=scope, language_code="en")
        else:
            bot.delete_my_commands(scope=scope)
            bot.delete_my_commands(scope=scope, language_code="en")
    except Exception as e:
        msg = str(e)
        if any(sig in msg for sig in _MEMBER_SCOPE_IMPOSSIBLE):
            _NO_MEMBER_SCOPE_CHATS.add(chat_id)
            logger.debug(
                "sync_member_command_menu: персональне меню недоступне в чаті %s "
                "(звичайна група або бота там немає) — більше не пробую: %s",
                chat_id, msg,
            )
            return
        logger.warning(f"sync_member_command_menu failed for chat={chat_id} user={user_id}: {e}")


def user_has_clan_access(user_id):
    """
    Чи має людина права хоч в одному клані цього бота.

    Права тут — власні ролі бота (owner/super/admin), а не адмінство в Telegram.
    Перебираємо всі прив'язані чати, бо сорук може мати роль у чаті соруків і не
    мати в основному.

    Перевірка та сама, що й у застосунку, і саме тому без глобальних списків:
    інакше кнопка з'являлась би в людей, яким застосунок усе одно відповість
    «немає доступних кланів» — обіцянка, якої він не виконає.

    Відколи в застосунок пускають і звичайних гравців (на читання, лише свій
    клан), «доступ» означає два різні шляхи: роль у чаті АБО місце у складі
    клану. Тому й тут дві перевірки — інакше 230 прив'язаних гравців мали б
    доступ, але не мали б кнопки, якою його відкрити.
    """
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    for cid in (db.get("bot_instances") or {}):
        try:
            if has_clan_chat_role(uid, int(cid)):
                return True
        except (TypeError, ValueError):
            continue
    # Звичайний гравець: прив'язаний за id і зараз у складі. Саме за id, не за
    # @юзернеймом — той людина міняє будь-коли, а звільнений нік Telegram
    # віддає комусь іншому.
    for p in (db.get("players") or {}).values():
        if p and p.get("in_clan") and p.get("telegram_user_id") == uid:
            return True
    return False


# Відповіді Telegram, після яких повторювати виклик немає сенсу: людина ніколи не
# писала боту, заблокувала його або видалила акаунт. Заміряно 13.09.2026: один
# користувач давав «user not found» ~8 разів на день щодня — пакетний обхід знову
# й знову пробував прибрати йому кнопку, кеш через помилку не оновлювався, і
# попередження засмічували лог, який читає панель власника.
_PERMANENT_TG_ERRORS = ("user not found", "chat not found", "bot was blocked",
                        "user is deactivated")
PRIVATE_MENU_RETRY_SEC = 7 * 86400


def sync_private_menu_button(user_id):
    """
    Кнопка «Застосунок» у приваті — лише тим, у кого є права.

    За замовчуванням її немає (див. setup_default_menu_button), інакше кожен
    гравець бачив би кнопку, яка веде в «Немає доступних кланів». Ставимо
    персонально, а стан памʼятаємо в БД: без цього був би зайвий виклик API на
    кожне повідомлення.

    Роль могли видати або забрати пізніше, тому перевіряємо при кожній розмові —
    кнопка сама зʼявиться чи зникне з наступного повідомлення людини.
    """
    if not MINIAPP_URL:
        return
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return
    wanted = user_has_clan_access(uid)
    cache = db.setdefault("private_menu_button", {})
    if cache.get(str(uid)) is wanted:
        return
    try:
        if wanted:
            button = types.MenuButtonWebApp(
                type="web_app",
                text="Застосунок",
                web_app=types.WebAppInfo(MINIAPP_URL),
            )
        else:
            button = types.MenuButtonCommands(type="commands")
        bot.set_chat_menu_button(chat_id=uid, menu_button=button)
        cache[str(uid)] = wanted
        # Вдалось — отже людина досяжна, позначку недосяжності знімаємо.
        (db.get("private_menu_unreachable") or {}).pop(str(uid), None)
        save_db(db)
    except Exception as e:
        text = str(e).lower()
        if any(p in text for p in _PERMANENT_TG_ERRORS):
            db.setdefault("private_menu_unreachable", {})[str(uid)] = int(time.time())
            save_db(db)
            logger.info("sync_private_menu_button: user=%s недосяжний (%s) — пакетний "
                        "обхід пропускатиме його тиждень", uid, e)
            return
        logger.warning("sync_private_menu_button failed for user=%s: %s", uid, e)


def setup_default_menu_button():
    """
    Кнопка меню за замовчуванням — звичайні команди, без застосунку.

    Раніше застосунок висів глобально (scripts/set_menu_button.py --set), тож
    його бачив кожен, хто відкривав бота, включно з гравцями без прав. Тепер
    типовий стан порожній, а кому треба — отримує кнопку персонально.
    """
    try:
        bot.set_chat_menu_button(menu_button=types.MenuButtonCommands(type="commands"))
    except Exception as e:
        logger.warning("setup_default_menu_button failed: %s", e)


def refresh_staff_menu_buttons():
    """
    Розставляє кнопки меню тим, хто вже спілкувався з ботом у приваті.

    Потрібно після зміни типової кнопки: інакше соруки лишились би без
    застосунку до свого наступного повідомлення. Заразом прибирає кнопку в тих,
    хто роль втратив.

    Беремо лише людей із відомим приватним чатом — Telegram відповість помилкою
    на чат, якого не існує, а лог і без того рясніє такими.
    """
    if not MINIAPP_URL:
        return
    known = set()
    for source in ((db.get("pm_ui_lang") or {}), (db.get("private_menu_button") or {})):
        for uid in source:
            try:
                known.add(int(uid))
            except (TypeError, ValueError):
                continue
    # Недосяжних пропускаємо тиждень. Лише в ПАКЕТНОМУ обході: якщо людина сама
    # напише боту, виклик із обробника повідомлень іде як завжди — вона досяжна.
    unreachable = db.get("private_menu_unreachable") or {}
    now = time.time()
    skipped = 0
    for uid in known:
        ts = unreachable.get(str(uid))
        if ts and now - float(ts) < PRIVATE_MENU_RETRY_SEC:
            skipped += 1
            continue
        sync_private_menu_button(uid)
    if known:
        logger.info("refresh_staff_menu_buttons: перевірено %s приватних чатів, "
                    "пропущено недосяжних %s", len(known) - skipped, skipped)


def _member_menu_fingerprint(chat_admins):
    """
    Відбиток стану, від якого залежать персональні меню.

    Дві складові, і обидві потрібні: ролі (кому меню належить) і сам список
    команд (що в ньому написано). Без другої нова команда не доїхала б до тих,
    у кого меню вже виставлене, — а це рівно та хвороба, яку цей прохід лікує.
    """
    try:
        roles_part = sorted(
            (str(cid), role, int(uid))
            for cid, roles in (chat_admins or {}).items()
            for role in ("owner", "super", "admin")
            for uid in (roles.get(role) or [])
            if str(uid).lstrip("-").isdigit()
        )
        cmds_part = [
            (c.command, c.description)
            for c in list(COMMANDS_ADMIN_UK) + list(COMMANDS_ADMIN_EN)
        ]
        # Приймальні — теж частина відбитка: змінився їх список (чи правило) — меню перевиставляються.
        raw = repr((roles_part, cmds_part, sorted(reception_chat_ids()), "reception-v1")).encode("utf-8")
        return hashlib.sha1(raw).hexdigest()
    except Exception as e:  # noqa: BLE001 — відбиток не має валити старт бота
        logger.debug("member menu fingerprint: %s", e)
        return ""


def refresh_all_member_command_menus():
    """
    Персональне меню (BotCommandScopeChatMember) — це "знімок" COMMANDS_ADMIN_UK/EN
    на момент видачі бот-ролі (/addadmin, /addsuper, /set_chat_owner, авто-owner при
    доданні бота в чат). Якщо потім змінити список команд у коді, ці знімки лишаються
    старими — людина бачить застарілий список, хоча інші (через AllChatAdministrators)
    вже бачать новий. Викликається при кожному старті бота, щоб самолікуватись після
    кожного деплою.

    Але робить це лише тоді, коли є що лікувати. Раніше кожен запуск слав у
    Telegram 220 запитів (110 меню × дві мови) і тримав мережу зайнятою 6–10
    секунд — а деплой буває по десять разів на день. Тепер порівнюємо відбиток
    «хто які ролі має + який зараз список команд»: збігся — не чіпаємо нічого.
    Відбиток включає саме список команд, тож нова команда в коді все одно
    розійдеться по всіх, як і було задумано.
    """
    try:
        # Власник бота має права в кожному чаті кланів (is_admin), але в чаті, де він у
        # Telegram звичайний учасник, бачив меню гравця (16.09.2026, чат соруків Clash_UA).
        # Тому в меню він стоїть у кожному прив'язаному чаті — не записуючи цього в ролі.
        # Ролі діють на весь клан (roles.py): меню в кожному чаті — за ролями всіх чатів клану.
        from . import roles as _roles_mod

        chat_admins = {cid: dict(roles or {}) for cid, roles in (db.get("chat_admins") or {}).items()}
        for cid in (db.get("bot_instances") or {}):
            eff = _roles_mod.effective_roles(db, cid)
            chat_admins[str(cid)] = {r: sorted(eff[r] | ({OWNER_ID} if r == "owner" else set()))
                                     for r in ("owner", "super", "admin")}
        fingerprint = _member_menu_fingerprint(chat_admins)
        if fingerprint and db.get("member_menu_fingerprint") == fingerprint:
            logger.info("refresh_all_member_command_menus: ролі й команди ті самі — пропускаю")
            return
        refreshed = 0
        for cid_str, roles in chat_admins.items():
            try:
                chat_id = int(cid_str)
            except (TypeError, ValueError):
                continue
            uids = set()
            for role in ("owner", "super", "admin"):
                for uid in roles.get(role) or []:
                    try:
                        uids.add(int(uid))
                    except (TypeError, ValueError):
                        continue
            for uid in uids:
                sync_member_command_menu(chat_id, uid, True)
                refreshed += 1
        if refreshed:
            logger.info("refresh_all_member_command_menus: оновлено %s персональних меню", refreshed)
        # Відбиток записуємо ЛИШЕ після повного проходу: обірветься посередині —
        # наступний запуск чесно почне спочатку, а не вважатиме роботу зробленою.
        if fingerprint:
            db["member_menu_fingerprint"] = fingerprint
            save_db(db)
    except Exception as e:
        logger.warning(f"refresh_all_member_command_menus failed: {e}")


def _private_player_text_and_markup(lang, user_id):
    """
    Екран «Я гравець»: що бот робить із гравцем і що гравець може зробити сам.

    Прив'язаний — кнопка на свій профіль у застосунку. Ні — чесно кажемо, хто
    прив'язує (сорук, а не сам гравець: /link лише для соруків).
    """
    linked = [
        p for p in (db.get("players") or {}).values()
        if p and p.get("in_clan") and p.get("telegram_user_id") == user_id
    ]
    clan_chat = None
    for p in linked:
        conf = (db.get("clans") or {}).get(normalize_tag(p.get("clan_tag") or "")) or {}
        if conf.get("main_chat_id"):
            clan_chat = conf["main_chat_id"]
            break
    status = (
        tr(lang, "✅ Твій акаунт прив'язаний: " + ", ".join(html.escape(p.get("name") or "?") for p in linked) + ".",
           "✅ Your account is linked: " + ", ".join(html.escape(p.get("name") or "?") for p in linked) + ".")
        if linked else
        # Гравець прив'язується сам (28.09.2026: текст ще казав, що лише через сорука й /link).
        tr(lang, "⚠️ Твій акаунт ще не прив'язаний. Зроби це сам: у чаті свого клану натисни «🎮 Це я» "
                 "(під привітанням бота або в застосунку), надішли свій ігровий тег і підтверди «✅ Так, це я». "
                 "Або попроси сорука відповісти на твоє повідомлення з тегом словом <code>лінк</code>.",
           "⚠️ Your account is not linked yet. Do it yourself: in your clan chat tap “🎮 It's me” (under the "
           "bot's greeting or in the app), send your player tag and confirm “✅ Yes, it's me”. Or ask a "
           "co-leader to reply “link” to your message with the tag.")
    )
    text = tr(
        lang,
        "🎮 <b>Ти гравець клану</b>\n\n"
        "Бот рахує колоди Кланової війни й нагадує тим, хто ще не відіграв. Налаштовувати тобі нічого не треба.\n\n"
        f"{status}\n\n"
        "Що можеш сам:\n"
        "• /reminders — нагадування сюди, в приват, у зручні години. Бот пише, лише якщо ти ще не відіграв.\n"
        "• /reason — не встигаєш на КВ? Поясни пропуск на 1–5 днів, і тебе не тегатимуть.\n"
        "• «Мій профіль» — КВ сьогодні, бої, колекція, прогрес і тижневий підсумок.",
        "🎮 <b>You are a clan player</b>\n\n"
        "The bot counts Clan War decks and reminds those who have not played yet. You do not need to set anything up.\n\n"
        f"{status}\n\n"
        "What you can do yourself:\n"
        "• /reminders — reminders here, in private, at hours you choose. The bot writes only if you have not played.\n"
        "• /reason — cannot make it to the war? Explain the miss for 1–5 days and you will not be tagged.\n"
        "• “My profile” — war today, battles, collection, progress and the weekly digest.",
    )
    kb = types.InlineKeyboardMarkup()
    if clan_chat:
        btn = build_miniapp_button(clan_chat, lang, label=tr(lang, "👤 Мій профіль", "👤 My profile"),
                                   private=True, tab="profile")
        if btn:
            kb.add(btn)
    from .start_menu import share_bot_button

    share = share_bot_button(lang, user_id)
    if share:
        kb.add(share)
    # Гравцю — своя довга сторінка, не соручина: там про прив'язку, КВ, захист і нагадування.
    from . import telegraph

    player_page = telegraph.page_button(db, "player", tr(lang, "📖 Гайд від А до Я", "📖 Full guide"))
    if player_page:
        kb.add(player_page)
    kb.add(types.InlineKeyboardButton(tr(lang, "⬅️ Назад", "⬅️ Back"), callback_data="pp_nav_home"))
    return text, kb


@bot.message_handler(commands=['start'])
def handle_start(message):
    """
    Старт у приваті:
    - за наявності файлу — промо‑фото (короткий підпис) + окреме текстове повідомлення з меню
      (щоб розділи відкривались через edit_message_text);
    - інакше одне текстове повідомлення з меню.
    """
    # У групах /start нам не потрібен — просто ігноруємо
    if message.chat.type != "private":
        return

    sync_private_menu_button(message.from_user.id)
    # БУДЬ-ЯКИЙ «Старт» у приваті — діалог є, тож позначка «не можу написати» більше не правда (12.10.2026):
    # доти її знімала лише кнопка нагадувань, і людина, що натиснула звичайний «Старт», так і лишалась
    # пропущеною в «Тижні гравця» й «Плані на війну» (обидва обходять позначених).
    clear_dm_unreachable(message.from_user.id)

    # Прийшов по запрошенню з чату (deep link) — тепер бот може йому писати.
    parts = (message.text or "").split(maxsplit=1)
    payload = parts[1].strip() if len(parts) > 1 else ""
    # 📈 Прийшов кнопкою з поста каналу (connect_ch, metaon) — у лічильник Панелі власника (channel_stats.py).
    try:
        from . import channel_stats

        channel_stats.note_start(message.from_user.id, payload)
    except Exception as e:  # noqa: BLE001
        logger.debug("channel_stats: %s", e)
    if payload == DM_START_PAYLOAD:
        clear_dm_unreachable(message.from_user.id)
        link_player_by_username(message.from_user)
        _dl_lang = get_private_chat_ui_lang(
            message.from_user.id,
            getattr(message.from_user, "language_code", None),
        )
        try:
            bot.send_message(
                message.chat.id,
                tr(
                    _dl_lang,
                    "✅ <b>Готово.</b> Тепер бот писатиме тобі сюди: нагадування про колоди КВ, "
                    "«📬 Тиждень гравця» щопонеділка й «🎯 План на війну» щосереди.",
                    "✅ <b>Done.</b> The bot will now message you here: war deck reminders, "
                    "“📬 Player’s week” every Monday and the “🎯 War plan” every Wednesday.",
                ),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.debug("deep link confirm send failed: %s", e)

    # Підключення клану: кнопка з групи (з id чату) або з меню.
    from . import connect_clan

    # «Змінити» чат соруків / приймальню з Налаштувань застосунку.
    from . import connect_chats

    _pick = connect_chats.parse_start_payload(payload)
    if _pick:
        connect_chats.start_pick(message.from_user, *_pick)
        return

    # «🔔 Отримувати халяву в приват» під постом халяви (clan_bot/freebies_bot.py).
    from . import freebies_bot

    if payload == freebies_bot.START_ON:
        freebies_bot.start_subscribe(message.from_user)
        return

    # «🔔 Надсилати мету мені щосереди» під постом мети в каналі (clan_bot/meta_subs.py).
    from . import meta_subs

    if payload == meta_subs.START_ON:
        meta_subs.start_subscribe(message.from_user)
        return

    # «🎮 Це я — прив'язати акаунт» із чату клану. Далі окрема розмова (просимо тег), і головне
    # меню тут тільки заважало б: людина відкрила посилання заради однієї дії.
    from . import link_reply_bot

    _me = link_reply_bot.parse_me_payload(payload)
    if _me:
        clear_dm_unreachable(message.from_user.id)
        link_player_by_username(message.from_user)
        link_reply_bot.start_self_link(message.from_user, _me[0], tag=_me[1])
        return
    _join_chat = link_reply_bot.parse_join_payload(payload)
    if _join_chat is not None:
        clear_dm_unreachable(message.from_user.id)
        link_player_by_username(message.from_user)
        link_reply_bot.start_self_link(message.from_user, _join_chat)
        return

    is_connect, connect_chat = connect_clan.parse_start_payload(payload)
    if is_connect:
        from . import connect_wizard

        connect_wizard.start(message.from_user, connect_chat)
        return

    # Прийшов по запрошенню в альянс. Далі — окрема розмова, головне меню тут
    # тільки заважало б: людина відкрила посилання заради однієї дії.
    if payload.startswith(alliance_invites.START_PREFIX):
        _alliance_invite_offer(message, payload[len(alliance_invites.START_PREFIX):])
        return

    # Після «Приклад захисту» або гайду соруків з /setup — доставка в ЛС після /start
    key = str(message.from_user.id)
    pending_d = db.get("pending_defense_guide") or {}
    pending_s = db.get("pending_staff_guide") or {}
    if key in pending_d or key in pending_s:
        pm_lang = get_private_chat_ui_lang(
            message.from_user.id,
            getattr(message.from_user, "language_code", None),
        )
        if key in pending_d:
            try:
                if send_full_defense_guide_to_user(message.chat.id, lang=pm_lang):
                    pending_d.pop(key, None)
            except Exception as e:
                logger.error(f"pending defense guide error: {e}")
        if key in pending_s:
            raw = pending_s.get(key)
            sg_lang = raw if raw in ("uk", "en") else pm_lang
            try:
                if send_staff_soruky_guide_to_user(message.chat.id, lang=sg_lang):
                    pending_s.pop(key, None)
            except Exception as e:
                logger.error(f"pending staff guide error: {e}")
        db["pending_defense_guide"] = pending_d
        db["pending_staff_guide"] = pending_s
        save_db(db)
        return

    # Звичайний /start — коротке привітання за роллю (start_menu.py).
    from . import start_menu

    start_menu.send_start(message)


@bot.message_handler(func=is_prichina_command_message, content_types=["text"])
def handle_prichina_command(message):
    """ЛС і групи: /причина /reason для прив'язаних гравців."""
    prichina_cmd(message)


def _resolve_prichina_target(message, admin_ctx, trailing, lang):
    """
    Визначає, кому призначається причина.
    Повертає (tag, player_dict, reason_text, on_behalf) — on_behalf=True, якщо адмін
    задає причину іншому гравцю (reply або "/причина #TAG текст").
    Якщо адмінський сценарій не вдався (гравця не знайдено) — сама надсилає
    повідомлення про помилку і повертає (False, None, None, False).
    """
    reply_msg = getattr(message, "reply_to_message", None)
    reply_user = getattr(reply_msg, "from_user", None) if reply_msg else None

    # Сценарій 1: адмін відповідає (reply) на повідомлення гравця + /причина "текст"
    if admin_ctx and reply_user and not getattr(reply_user, "is_bot", False):
        tag, p = find_linked_player_for_user(reply_user)
        if not tag or not p:
            bot.reply_to(
                message,
                tr(
                    lang,
                    "⚠️ Цього гравця не знайдено серед прив'язаних.\n"
                    "Спочатку прив'яжи: reply на його повідомлення + <code>/link #TAG</code>.",
                    "⚠️ This player is not linked in the bot roster.\n"
                    "Link them first: reply to their message + <code>/link #TAG</code>.",
                ),
                parse_mode="HTML",
            )
            return False, None, None, False
        return tag, p, trailing, True

    # Сценарій 2: адмін пише "/причина #TAG текст причини"
    if admin_ctx and trailing:
        tag_from_text, rest = parse_prichina_tag_and_reason(trailing)
        if tag_from_text:
            players = db.get("players") or {}
            p = players.get(tag_from_text)
            if not p or not p.get("in_clan"):
                bot.reply_to(
                    message,
                    tr(
                        lang,
                        f"⚠️ Гравця <code>#{html.escape(tag_from_text)}</code> не знайдено серед активного складу клану.",
                        f"⚠️ Player <code>#{html.escape(tag_from_text)}</code> was not found in the active clan roster.",
                    ),
                    parse_mode="HTML",
                )
                return False, None, None, False
            return tag_from_text, p, rest, True

    # Сценарій 2b: адмін пише "/причина @user текст причини"
    if admin_ctx and trailing:
        uname, rest = parse_prichina_username_and_reason(trailing)
        if uname:
            conf = get_clan_config_by_chat(message.chat.id) or {}
            tag_by_user, p = find_player_by_tg_username(uname, conf.get("tag"))
            if not tag_by_user or not p:
                bot.reply_to(
                    message,
                    tr(
                        lang,
                        f"⚠️ Гравця <b>@{html.escape(uname)}</b> не знайдено серед прив'язаних.\n"
                        "Прив'яжи: <code>/link #TAG @user</code> або reply на його "
                        "повідомлення + <code>/link #TAG</code>.",
                        f"⚠️ Player <b>@{html.escape(uname)}</b> is not linked in the roster.\n"
                        "Link them: <code>/link #TAG @user</code> or reply to their "
                        "message + <code>/link #TAG</code>.",
                    ),
                    parse_mode="HTML",
                )
                return False, None, None, False
            return tag_by_user, p, rest, True

    # Сценарій 3: гравець задає причину собі
    accounts = find_linked_players_for_user(message.from_user)
    if len(accounts) <= 1:
        tag, p = accounts[0] if accounts else (None, None)
        return tag, p, trailing, False

    # Акаунтів кілька. Доти причина мовчки лягала на перший — навіть коли
    # боргував другий. Спершу те, що людина могла сказати сама:
    # «/причина #ТЕГ текст» — тег одного зі своїх акаунтів.
    tag_from_text, rest = parse_prichina_tag_and_reason(trailing)
    if tag_from_text:
        for tag, p in accounts:
            if normalize_tag(tag) == tag_from_text:
                return tag, p, rest, False
    # У чаті клану — акаунт саме цього клану, якщо він там один.
    if message.chat.type != "private":
        here = normalize_tag((get_clan_config_by_chat(message.chat.id) or {}).get("tag") or "")
        mine_here = [a for a in accounts if normalize_tag(a[1].get("clan_tag") or "") == here]
        if len(mine_here) == 1:
            return mine_here[0][0], mine_here[0][1], trailing, False
    # Інакше питаємо кнопками. Текст причини чекає в «очікуванні» без акаунта.
    used = {}
    for tag, p in accounts:
        ctag = normalize_tag(p.get("clan_tag") or "")
        cache = ((db.get("cw_deck_tracker") or {}).get(ctag) or {}).get("today_played_cache") or {}
        if normalize_tag(tag) in cache:
            used[normalize_tag(tag)] = int(cache.get(normalize_tag(tag)) or 0)
    set_cw_excuse_pending(message.from_user.id, "", trailing or "", None)
    bot.reply_to(
        message,
        tr(
            lang,
            "📝 <b>У тебе кілька акаунтів. Для якого причина?</b>",
            "📝 <b>You have several accounts. Which one is the reason for?</b>",
        ),
        parse_mode="HTML",
        reply_markup=build_cw_excuse_account_markup(accounts, lang, used),
    )
    return False, None, None, False


def prichina_cmd(message):
    if message.chat.type == "private":
        lang = get_private_chat_ui_lang(
            message.from_user.id,
            getattr(message.from_user, "language_code", None),
        )
    else:
        conf = get_clan_config_by_chat(message.chat.id) or {}
        lang = conf.get("language") or "uk"

    admin_ctx = is_admin(message.from_user.id, message.chat.id)
    trailing = parse_prichina_args(message.text)

    tag, p, reason, on_behalf = _resolve_prichina_target(message, admin_ctx, trailing, lang)
    if tag is False:
        # Помилка вже надіслана всередині _resolve_prichina_target
        return

    if not tag or not p:
        bot.reply_to(
            message,
            tr(
                lang,
                "⚠️ Тебе не знайдено серед прив'язаних гравців.\n"
                "Попроси адміна: <code>/link #TAG @user</code> "
                "або reply на твоє повідомлення + <code>/link #TAG</code>.",
                "⚠️ You are not linked in the bot roster.\n"
                "Ask an admin: <code>/link #TAG @user</code> "
                "or reply to your message + <code>/link #TAG</code>.",
            ),
            parse_mode="HTML",
        )
        return

    _prichina_for_target(
        lambda text, parse_mode="HTML", reply_markup=None: bot.reply_to(
            message, text, parse_mode=parse_mode, reply_markup=reply_markup),
        message.from_user.id, tag, p, reason, on_behalf, lang,
    )


def _prichina_for_target(say, user_id, tag, p, reason, on_behalf, lang):
    """
    Друга половина /причина: ціль уже відома. `say(text, parse_mode, reply_markup)`
    — куди відповідати: на команду чи в повідомлення з кнопками вибору акаунта.
    """
    # Якщо причина вже є і нова не вказана — показуємо меню управління
    existing = get_cw_excuse(tag)
    if existing and not reason:
        short = html.escape(str(existing.get("text") or "")[:120])
        remaining = format_excuse_remaining_days_label(existing, lang)
        # Заповнюємо pending існуючим текстом, щоб кнопки "продовжити" його зберегли
        set_cw_excuse_pending(user_id, tag, existing.get("text", ""), p.get("clan_tag"))
        who = escape_player_name_html(p.get("name") or tag) if on_behalf else None
        say(
            tr(
                lang,
                (
                    f"📝 <b>У {who} вже є активна причина:</b>\n"
                    f"<i>{short}</i>{remaining}\n\n"
                    f"Обери, на скільки днів <b>продовжити</b>, або скасуй:"
                ) if on_behalf else (
                    f"📝 <b>У тебе вже є активна причина:</b>\n"
                    f"<i>{short}</i>{remaining}\n\n"
                    f"Обери, на скільки днів <b>продовжити</b>, або скасуй:"
                ),
                (
                    f"📝 <b>{who} already has an active reason:</b>\n"
                    f"<i>{short}</i>{remaining}\n\n"
                    f"Choose how many days to <b>extend</b> it, or cancel:"
                ) if on_behalf else (
                    f"📝 <b>You already have an active reason:</b>\n"
                    f"<i>{short}</i>{remaining}\n\n"
                    f"Choose how many days to <b>extend</b> it, or cancel:"
                ),
            ),
            parse_mode="HTML",
            reply_markup=build_cw_excuse_manage_markup(tag, lang),
        )
        return

    if not reason:
        if on_behalf:
            say(
                tr(
                    lang,
                    f"📝 Напиши причину для <b>{escape_player_name_html(p.get('name') or tag)}</b> одразу після команди:\n"
                    f"<code>/причина #{tag} не встиг через роботу</code>\n"
                    f"або <code>/причина @user текст</code>, або reply на його повідомлення "
                    f"+ <code>/причина текст</code> — текст будь-який, від {CW_EXCUSE_MIN_LEN} символів",
                    f"📝 Add the reason for <b>{escape_player_name_html(p.get('name') or tag)}</b> right after the command:\n"
                    f"<code>/reason #{tag} busy at work</code>\n"
                    f"or <code>/reason @user text</code>, or reply to their message "
                    f"+ <code>/reason text</code> — any text, at least {CW_EXCUSE_MIN_LEN} characters",
                ),
                parse_mode="HTML",
            )
            return
        say(
            tr(
                lang,
                "📝 Напиши причину одразу після команди:\n"
                "<code>/причина не встиг через роботу</code>\n"
                "або <code>/reason busy at work</code>",
                "📝 Add your reason right after the command:\n"
                "<code>/reason busy at work</code>\n"
                "or <code>/причина не встиг через роботу</code>",
            ),
            parse_mode="HTML",
        )
        return
    if len(reason) < CW_EXCUSE_MIN_LEN:
        say(
            tr(
                lang,
                f"⚠️ Занадто коротко — причина від {CW_EXCUSE_MIN_LEN} символів. Текст будь-який.",
                f"⚠️ Too short — the reason needs at least {CW_EXCUSE_MIN_LEN} characters. Any text works.",
            ),
        )
        return
    if len(reason) > CW_EXCUSE_MAX_LEN:
        say(
            tr(
                lang,
                f"⚠️ Занадто довго (макс. {CW_EXCUSE_MAX_LEN} символів).",
                f"⚠️ Too long (max {CW_EXCUSE_MAX_LEN} characters).",
            ),
        )
        return

    set_cw_excuse_pending(user_id, tag, reason, p.get("clan_tag"))
    short_reason = html.escape(reason if len(reason) <= 120 else reason[:117] + "…")
    who = escape_player_name_html(p.get("name") or tag) if on_behalf else None
    say(
        tr(
            lang,
            (
                f"📝 <b>Обери, на скільки днів причина {who} буде актуальна:</b>\n"
                f"<i>{short_reason}</i>"
            ) if on_behalf else (
                f"📝 <b>Обери, скільки днів причина буде актуальна:</b>\n"
                f"<i>{short_reason}</i>"
            ),
            (
                f"📝 <b>Choose how many days this reason for {who} stays active:</b>\n"
                f"<i>{short_reason}</i>"
            ) if on_behalf else (
                f"📝 <b>Choose how many days this reason stays active:</b>\n"
                f"<i>{short_reason}</i>"
            ),
        ),
        parse_mode="HTML",
        reply_markup=build_cw_excuse_days_markup(tag, lang),
    )


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("mute_un_"))
def callback_mute_unmute(call):
    """«🔊 Зняти» під повідомленням про мут (clan_bot/mute.py) — лише сорук."""
    from . import mute

    mute.on_unmute_button(bot, call, db, OWNER_ID, get_clan_config_by_chat(call.message.chat.id) or {})
    save_db(db)   # лік мутів (зняли одразу — не рахуємо)


@admin_required
def itsme_cmd(message):
    """
    /itsme — заклик у чат клану прив'язати акаунти самостійно (варіант 3, власник 21.10.2026); «/itsme pin» — ще й
    закріпити. Сама команда прибирається.
    """
    from . import link_reply_bot

    conf = get_clan_config_by_chat(message.chat.id)
    lang = get_clan_language_for_chat(message.chat.id)
    if not conf:
        bot.reply_to(message, tr(lang, "⚠️ Спочатку підключи клан.", "⚠️ Connect the clan first."))
        return
    text, kb = link_reply_bot.itsme_call(db, message.chat.id, conf.get("tag"), lang, _bot_username())
    try:
        bot.delete_message(message.chat.id, message.message_id)
    except Exception:  # noqa: BLE001
        pass
    sent = bot.send_message(message.chat.id, text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
    if any(w in (message.text or "").lower() for w in ("pin", "закріп")):
        try:
            bot.pin_chat_message(message.chat.id, sent.message_id, disable_notification=True)
        except Exception as e:  # noqa: BLE001
            logger.info("itsme: не закріпилось у %s: %s", message.chat.id, e)


def rotation_here_cmd(message):
    """
    /rotation_here — написати в гілці «Ротація» спільного чату соруків: сюди бот шле картки новачків приймальні
    й пропозиції ротації (clan_bot/reception_auto.py). Лише власник бота чи власник альянсу.
    """
    from . import reception_auto

    uid = message.from_user.id
    aids = [aid for aid, a in (db.get("alliances") or {}).items()
            if is_bot_owner(uid) or uid in (a.get("owners") or [])]
    if not aids:
        return
    thread = getattr(message, "message_thread_id", None) if getattr(message, "is_topic_message", False) else None
    for aid in aids:
        reception_auto.set_topic(db, aid, message.chat.id, thread)
    save_db(db)
    send_temp_message(message.chat.id, tr(
        get_clan_language_for_chat(message.chat.id),
        "✅ Сюди бот надсилатиме новачків із приймальні й пропозиції ротації.",
        "✅ The bot will post reception newcomers and rotation proposals here."), delay=30)


@admin_required
def mutinfo_cmd(message):
    """/mutinfo — як працює мут і кнопка «📋 Хто в муті» (власник, 20.10.2026)."""
    from . import mute

    lang = get_clan_language_for_chat(message.chat.id)
    bot.send_message(message.chat.id, mute.info_text(lang), parse_mode="HTML",
                     reply_markup=mute.info_keyboard(lang), disable_web_page_preview=True)


@bot.callback_query_handler(func=lambda call: call.data == "mute_list")
def callback_mute_list(call):
    """«📋 Хто в муті» під /mutinfo — лише сорук клану."""
    from . import mute

    lang = get_clan_language_for_chat(call.message.chat.id)
    if mute.rank(db, call.from_user.id, call.message.chat.id, OWNER_ID) < 1:
        _answer_callback_query_safe(call.id, tr(lang, "⛔️ Лише соруки клану", "⛔️ Clan staff only"), show_alert=True)
        return
    _answer_callback_query_safe(call.id)
    conf = get_clan_config_by_chat(call.message.chat.id) or {}
    bot.send_message(call.message.chat.id, mute.list_text(db, call.message.chat.id, conf, lang),
                     parse_mode="HTML", disable_web_page_preview=True,
                     reply_to_message_id=call.message.message_id)


@bot.callback_query_handler(func=lambda call: call.data == "dmi_tag")
def callback_dm_invite_tag_all(call):
    """«📢 Тегнути всіх» під «Тиждень гравця прийшов не всім» — лише сорук, по 7 тегів у повідомленні."""
    from . import dm_invite

    chat_id = call.message.chat.id
    if not is_admin(call.from_user.id, chat_id):
        return _answer_callback_query_safe(call.id, "⛔️ Лише соруки клану", True)
    clan_tag = get_clan_tag_for_chat(chat_id)
    if not clan_tag:
        return _answer_callback_query_safe(call.id, "—")
    conf = get_clan_config_by_chat(chat_id) or {}
    _answer_callback_query_safe(call.id, "📢 Тегаю…")
    n = dm_invite.tag_all(bot, db, chat_id, normalize_tag(clan_tag), conf.get("language") or "uk", _bot_username())
    if not n:
        bot.send_message(chat_id, tr(conf.get("language") or "uk", "✅ Усі вже відкрили бота.",
                                     "✅ Everyone has opened the bot already."))


@bot.callback_query_handler(func=lambda call: call.data == "sdm_off")
def callback_season_dm_off(call):
    """«🔕 Не надсилати підсумок сезону» під «Твій сезон» (clan_bot/season_personal.py)."""
    from . import season_personal

    season_personal.on_off(bot, call, db, save_db)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("swr_"))
def callback_season_wrapped(call):
    """🏆 Підсумок сезону: «✅ / ✖️» власника щодо розсилки і кнопка «🏆 Підсумок сезону N» під /season."""
    from . import season_wrapped

    if call.data in ("swr_ok", "swr_no"):
        return season_wrapped.on_callback(bot, call, db, save_db, OWNER_ID)
    conf = get_clan_config_by_chat(call.message.chat.id)
    try:
        sid = int(str(call.data).rsplit("_", 1)[1])
    except (TypeError, ValueError):
        sid = None
    if not conf or sid is None:
        return _answer_callback_query_safe(call.id, "—")
    _answer_callback_query_safe(call.id, "⏳")
    try:
        if not season_wrapped.send(bot, call.message.chat.id, conf.get("tag"), conf, sid, _bot_username()):
            bot.send_message(call.message.chat.id, tr(conf.get("language") or "uk",
                                                      "⚠️ Замало даних за цей сезон.", "⚠️ Not enough data for this season."))
    except Exception as e:  # noqa: BLE001
        logger.warning("season_wrapped: кнопка: %s", e, exc_info=True)


@bot.callback_query_handler(func=lambda call: call.data == "wdg_on")
def callback_weekly_digest_on(call):
    """«📊 Увімкнути» під пропозицією після прив'язки: понеділковий підсумок і середовий сет на війну."""
    from . import weekly_digest

    uid = call.from_user.id
    lang = get_private_chat_ui_lang(uid, getattr(call.from_user, "language_code", None))
    if not weekly_digest.linked_accounts(db, uid):
        return _answer_callback_query_safe(call.id, tr(
            lang, "Спершу прив'яжи свій ігровий акаунт.", "Link your game account first."), True)
    if weekly_digest.set_enabled(db, uid, True):
        save_db(db)
    _answer_callback_query_safe(call.id, tr(
        lang, "🔔 Увімкнено: «Тиждень гравця» щопонеділка, «План на війну» щосереди.",
        "🔔 On: “Player’s week” every Monday, the “War plan” every Wednesday."))
    from . import war_set_post

    war_set_post.apply_toggle(bot, call, "wdg", False, lang)


@bot.callback_query_handler(func=lambda call: call.data == "wdg_off")
def callback_weekly_digest_off(call):
    """«🔕 Вимкнути» під особистим тижневим підсумком — лише свій, у приваті."""
    from . import weekly_digest

    lang = get_private_chat_ui_lang(call.from_user.id, getattr(call.from_user, "language_code", None))
    if weekly_digest.set_enabled(db, call.from_user.id, False):
        save_db(db)
    # 08.10.2026: «🔕» вимикає ОБИДВА тижневі повідомлення (спільний список із «🔕 Не надсилати план») — так і
    # кажемо, і на місці кнопок лишаємо «🔔 Повернути», як під планом.
    _answer_callback_query_safe(call.id, tr(
        lang, "🔕 Вимкнено: «Тиждень гравця» й «План на війну» більше не прийдуть. Увімкнути — «🔔» або в Профілі.",
        "🔕 Off: “Player’s week” and the “War plan” won’t come any more. Bring back — “🔔” or in Profile."), True)
    from . import war_set_post

    war_set_post.apply_toggle(bot, call, "wdg", True, lang)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("cw_excuse_acc_"))
def callback_cw_excuse_account(call):
    """
    Людина з кількома акаунтами обрала, для якого /причина.

    Далі все як у звичайній команді: текст уже був — питаємо дні; не було —
    просимо написати; причина вже стоїть — меню продовження. Право — лише свій
    акаунт: кнопку в чаті клану може натиснути будь-хто.
    """
    raw = (call.data or "").removeprefix("cw_excuse_acc_")
    if call.message.chat.type == "private":
        lang = get_private_chat_ui_lang(
            call.from_user.id, getattr(call.from_user, "language_code", None))
    else:
        lang = (get_clan_config_by_chat(call.message.chat.id) or {}).get("language") or "uk"

    def say(text, parse_mode="HTML", reply_markup=None):
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id,
                                  parse_mode=parse_mode, reply_markup=reply_markup)
        except Exception:
            bot.send_message(call.message.chat.id, text, parse_mode=parse_mode,
                             reply_markup=reply_markup)

    pending = get_cw_excuse_pending(call.from_user.id)
    if not raw:
        # «Скасувати» — лише своє очікування, чуже не чіпаємо.
        if pending and not pending.get("player_tag"):
            clear_cw_excuse_pending(call.from_user.id)
            _answer_callback_query_safe(call.id)
            say(tr(lang, "✖️ Скасовано — причину не збережено.",
                   "✖️ Cancelled — no reason was saved."))
        else:
            _answer_callback_query_safe(call.id)
        return

    tag = normalize_tag(raw)
    if not user_owns_player(call.from_user, tag):
        bot.answer_callback_query(
            call.id,
            tr(lang, "⛔️ Це не твій акаунт.", "⛔️ This is not your account."),
            show_alert=True,
        )
        return
    if not pending or pending.get("player_tag"):
        bot.answer_callback_query(
            call.id,
            tr(lang, "⚠️ Час вийшов — надішли /причина знову.",
               "⚠️ Timed out — send /reason again."),
            show_alert=True,
        )
        return
    p = (db.get("players") or {}).get(tag) or {}
    _answer_callback_query_safe(call.id)
    text = (pending.get("text") or "").strip()
    if not text and not get_cw_excuse(tag):
        # Без тексту звичайна відповідь порадила б «/причина текст» — і людина
        # знову отримала б питання «для якого акаунта». Даємо команду одразу з
        # тегом: так вона ляже на обраний акаунт без питань.
        clear_cw_excuse_pending(call.from_user.id)
        say(tr(
            lang,
            f"📝 Напиши причину для <b>{escape_player_name_html(p.get('name') or tag)}</b>:\n"
            f"<code>/причина #{tag} не встиг через роботу</code>",
            f"📝 Send the reason for <b>{escape_player_name_html(p.get('name') or tag)}</b>:\n"
            f"<code>/reason #{tag} busy at work</code>",
        ))
        return
    _prichina_for_target(say, call.from_user.id, tag, p, text, False, lang)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("cw_excuse_d_"))
def callback_cw_excuse_days(call):
    days, cb_tag = parse_cw_excuse_days_callback(call.data)
    if not days or not cb_tag:
        _answer_callback_query_safe(call.id)
        return

    if call.message.chat.type == "private":
        lang = get_private_chat_ui_lang(
            call.from_user.id,
            getattr(call.from_user, "language_code", None),
        )
    else:
        conf = get_clan_config_by_chat(call.message.chat.id) or {}
        lang = conf.get("language") or "uk"

    is_self = user_owns_player(call.from_user, cb_tag)
    if not is_self and not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(
            call.id,
            tr(lang, "⛔️ Це не твій профіль.", "⛔️ This is not your profile."),
            show_alert=True,
        )
        return

    pending = get_cw_excuse_pending(call.from_user.id)
    if not pending or normalize_tag(pending.get("player_tag")) != cb_tag:
        bot.answer_callback_query(
            call.id,
            tr(
                lang,
                "⚠️ Час вийшов — надішли /причина знову.",
                "⚠️ Timed out — send /reason again.",
            ),
            show_alert=True,
        )
        return

    p = (db.get("players") or {}).get(cb_tag) or {}

    reason = (pending.get("text") or "").strip()
    if not reason:
        clear_cw_excuse_pending(call.from_user.id)
        bot.answer_callback_query(call.id)
        return

    save_cw_excuse(
        cb_tag,
        reason,
        call.from_user,
        pending.get("clan_tag") or p.get("clan_tag"),
        ttl_days=days,
    )
    clear_cw_excuse_pending(call.from_user.id)

    dur = format_excuse_days_label(days, lang)
    confirm = tr(
        lang,
        (
            f"✅ Причину збережено на <b>{html.escape(dur)}</b>.\n"
            f"Гравець: <b>{escape_player_name_html(p.get('name') or cb_tag)}</b> "
            f"(<code>#{cb_tag}</code>)\n"
            f"Сорук побачить її у <code>/check</code> та <code>/штрафники</code>."
        ),
        (
            f"✅ Reason saved for <b>{html.escape(dur)}</b>.\n"
            f"Player: <b>{escape_player_name_html(p.get('name') or cb_tag)}</b> "
            f"(<code>#{cb_tag}</code>)\n"
            f"Staff will see it in <code>/check</code> and <code>/penalties</code>."
        ),
    )
    bot.answer_callback_query(call.id, tr(lang, "✅ Збережено", "✅ Saved"))
    try:
        bot.edit_message_text(
            confirm,
            call.message.chat.id,
            call.message.message_id,
            parse_mode="HTML",
        )
    except Exception:
        bot.send_message(call.message.chat.id, confirm, parse_mode="HTML")


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("cw_excuse_self_cancel_"))
def callback_cw_excuse_self_cancel(call):
    """Гравець скасовує власну причину через кнопку в меню /причина."""
    raw_tag = (call.data or "").removeprefix("cw_excuse_self_cancel_")
    tag = normalize_tag(raw_tag)
    if not tag:
        _answer_callback_query_safe(call.id)
        return

    if call.message.chat.type == "private":
        lang = get_private_chat_ui_lang(
            call.from_user.id,
            getattr(call.from_user, "language_code", None),
        )
    else:
        conf = get_clan_config_by_chat(call.message.chat.id) or {}
        lang = conf.get("language") or "uk"

    # Перевіряємо що це саме власна причина користувача (або адмін)
    if not user_owns_player(call.from_user, tag) and not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(
            call.id,
            tr(lang, "⛔️ Це не твоя причина.", "⛔️ This is not your reason."),
            show_alert=True,
        )
        return

    clear_cw_excuse_pending(call.from_user.id)
    removed = clear_cw_excuse(tag)
    if removed:
        bot.answer_callback_query(call.id, tr(lang, "✅ Причину скасовано.", "✅ Reason cancelled."))
        try:
            bot.edit_message_text(
                tr(lang, "✅ Причину скасовано.", "✅ Reason cancelled."),
                call.message.chat.id,
                call.message.message_id,
                parse_mode="HTML",
            )
        except Exception:
            pass
    else:
        bot.answer_callback_query(
            call.id,
            tr(lang, "ℹ️ Причину вже скасовано.", "ℹ️ Reason already cancelled."),
            show_alert=True,
        )


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("cw_excuse_abort_"))
def callback_cw_excuse_abort(call):
    """
    Передумав ставити причину — поки її ще не збережено.

    Тут причина лежить у стані «очікує вибору днів». Доти вийти з нього не було
    як: не натиснеш день — питання висить у чаті, а стан живе, поки не протухне
    сам. Тому це «не ставити», а не «зняти наявну» (для другого є окрема
    кнопка).

    Право перевіряємо як і скрізь: свою причину скасовує сам гравець, чужу —
    лише сорук.
    """
    tag = normalize_tag((call.data or "").removeprefix("cw_excuse_abort_"))
    if call.message.chat.type == "private":
        lang = get_private_chat_ui_lang(
            call.from_user.id, getattr(call.from_user, "language_code", None))
    else:
        lang = (get_clan_config_by_chat(call.message.chat.id) or {}).get("language") or "uk"

    if not user_owns_player(call.from_user, tag) and not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(
            call.id,
            tr(lang, "⛔️ Це не твоя причина.", "⛔️ This is not your reason."),
            show_alert=True,
        )
        return

    clear_cw_excuse_pending(call.from_user.id)
    _answer_callback_query_safe(call.id)
    try:
        bot.edit_message_text(
            tr(lang, "✖️ Скасовано — причину не збережено.",
               "✖️ Cancelled — no reason was saved."),
            call.message.chat.id, call.message.message_id, parse_mode="HTML",
        )
    except Exception as e:
        logger.debug("cw_excuse_abort: не вдалось перемалювати: %s", e)


def start_cmd(message):
    from . import connect_clan, connect_wizard

    if not is_admin(message.from_user.id, message.chat.id) and not connect_clan.is_tg_admin(
            bot, message.chat.id, message.from_user.id):
        send_denied_message(message)
        return
    setup_bot_commands_menu()
    remove_kbd = types.ReplyKeyboardRemove(selective=False)
    conf = get_clan_config_by_chat(message.chat.id)
    if conf:
        bot.send_message(
            message.chat.id,
            "👋 Бот уже підключений до цього чату.\n"
            "Продовжуй налаштування через <code>/setup</code>.\n"
            "Усі команди: <code>/help</code>.",
            reply_markup=remove_kbd,
            parse_mode='HTML',
        )
        return

    connect_wizard.send_group_prompt(message.chat.id, get_private_chat_ui_lang(
        message.from_user.id, getattr(message.from_user, "language_code", None)), message.from_user.id)

@admin_required
def help_cmd(message):
    """
    Коротка довідка: головні команди за призначенням + кнопка на гайд.

    Доти тут був повний опис усіх команд — 5917 символів, які Telegram не
    надсилав зовсім, а коли їх почали різати на частини — стіна тексту, яку ніхто
    не дочитував. Подробиці живуть у гайді застосунку, тут лише «що набрати».
    """
    conf = get_clan_config_by_chat(message.chat.id) or {}
    lang = conf.get("language", "uk")
    text = help_short_text(lang, is_bot_owner(message.from_user.id))
    kb = None
    username = _bot_username()
    if username:
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton(
            tr(lang, "📖 Повний гайд із поясненнями", "📖 Full guide with explanations"),
            url=f"https://t.me/{username}?startapp={encode_startapp_chat_id(message.chat.id)}_guide_firstday"))
    send_temp_message(message.chat.id, text, HELP_MSG_DELAY, parse_mode='HTML', reply_markup=kb)


def help_short_text(lang, is_owner=False):
    text = tr(
        lang,
        "📖 <b>Команди бота</b>\n\n"
        "<b>Щодня</b>\n"
        "/check — хто не відіграв КВ (і кнопка тегу)\n"
        "/defense — список захисту корабля\n"
        "/all — скликати клан\n"
        "/cw_stats — поточна гонка детально\n"
        "/rivals — суперники в гонці\n\n"
        "<b>Склад</b>\n"
        "/list — склад і прив'язки до Telegram\n"
        "/link #ТЕГ — відповіддю на повідомлення гравця: прив'язати\n"
        "/unlink #ТЕГ — зняти прив'язку\n"
        "/history — хто прийшов і пішов за 7 днів\n"
        "«мут 1г» — відповіддю: мут (не адмінам групи), «анмут» — зняти\n\n"
        "<b>Аналітика</b>\n"
        "/rating — рейтинг КВ за 5 тижнів (картинка лишається в чаті)\n"
        "/season — рейтинг сезону по тижнях\n"
        "/me — у відповідь на повідомлення гравця: його статистика\n\n"
        "<b>Альянс</b>\n"
        "/rotation — ротація клану · /rotation_all — ротація альянсу · /alliance_week — звіт тижня\n\n"
        "<b>Налаштування</b>\n"
        "/app — застосунок: години, перемикачі, модулі, чати клану\n"
        "/addadmin — відповіддю: дати людині права сорука в цьому чаті\n\n"
        "<b>Гравцям</b> (у приваті з ботом)\n"
        "/reminders — нагадування в приват · /reason — причина пропуску КВ\n\n"
        "Усе з поясненнями й знімками — у гайді 👇",
        "📖 <b>Bot commands</b>\n\n"
        "<b>Daily</b>\n"
        "/check — who has not played war (and a tag button)\n"
        "/defense — the boat defense list\n"
        "/all — summon the clan\n"
        "/cw_stats — the current race in detail\n"
        "/rivals — race rivals\n\n"
        "<b>Roster</b>\n"
        "/list — roster and Telegram links\n"
        "/link #TAG — as a reply to a player's message: link them\n"
        "/unlink #TAG — remove a link\n"
        "/history — who joined and left over 7 days\n"
        "“mute 1h” — as a reply: mute (not group admins), “unmute” — lift\n\n"
        "<b>Analytics</b>\n"
        "/rating — war rating over 5 weeks (the image stays in the chat)\n"
        "/season — season rating by week\n"
        "/me — as a reply to a player's message: their stats\n\n"
        "<b>Alliance</b>\n"
        "/rotation — clan rotation · /rotation_all — alliance rotation · /alliance_week — weekly report\n\n"
        "<b>Settings</b>\n"
        "/app — the app: hours, switches, modules, clan chats\n"
        "/addadmin — as a reply: give that person co-leader rights in this chat\n\n"
        "<b>For players</b> (in private with the bot)\n"
        "/reminders — private reminders · /reason — war absence reason\n\n"
        "Everything with explanations and screenshots is in the guide 👇",
    )
    if is_owner:
        text += tr(lang, "\n\n<b>Власнику</b>: /owner_clans · /export_db · /log",
                   "\n\n<b>Owner</b>: /owner_clans · /export_db · /log")
    return text


@admin_required
def list_admins(message):
    cid = str(message.chat.id)
    chat_admins = db.get("chat_admins") or {}
    roles = chat_admins.get(cid) or {"owner": [], "super": [], "admin": []}

    lines = [f"👑 <b>ВЛАСНИК БОТА:</b>", f"• {get_name_from_id(OWNER_ID)}", ""]
    # Співвласник має ті самі права в усіх чатах — показуємо окремо, щоб було видно, звідки права (20.11.2026).
    from .config_runtime import CO_OWNER_IDS

    co = [u for u in sorted(CO_OWNER_IDS) if int(u) != int(OWNER_ID)]
    if co:
        lines += ["🤝 <b>Співвласник бота</b> <i>(права в усіх чатах):</i>"] + [f"• {get_name_from_id(u)}" for u in co] + [""]

    if roles.get("owner"):
        lines.append("⭐️ <b>Власник(и) цього чату:</b>")
        for uid in roles["owner"]:
            lines.append(f"• {get_name_from_id(uid)}")
        lines.append("")

    if roles.get("super"):
        lines.append("⭐️ <b>Супер-адміни цього чату:</b>")
        for uid in roles["super"]:
            lines.append(f"• {get_name_from_id(uid)}")
        lines.append("")

    if roles.get("admin"):
        lines.append("🛡 <b>Адміни цього чату:</b>")
        for uid in roles["admin"]:
            lines.append(f"• {get_name_from_id(uid)}")

    text = "\n".join(lines)
    send_temp_message(message.chat.id, text, ADMINS_MSG_DELAY, parse_mode='HTML')


def set_chat_owner_cmd(message):
    """
    Призначити / зняти Власника чату.
    Працює тільки як reply. Доступно власнику бота або поточному власнику цього чату.
    """
    if not message.reply_to_message:
        send_temp_message(message.chat.id, "ℹ️ Використовуй команду як reply на повідомлення користувача.", delay=10)
        return

    cid = str(message.chat.id)
    chat_admins = db.get("chat_admins") or {}
    roles = chat_admins.get(cid) or {"owner": [], "super": [], "admin": []}

    # Тільки OWNER_ID або поточний власник цього чату може змінювати власників
    if not is_bot_owner(message.from_user.id) and message.from_user.id not in roles["owner"]:
        send_temp_message(message.chat.id, "⛔️ Лише власник бота або поточний власник цього чату може змінювати власників.", delay=10)
        return

    target = message.reply_to_message.from_user.id
    owners = roles.get("owner") or []
    if target in owners:
        owners = [uid for uid in owners if uid != target]
        action_text = "⭐️ Власника чату знято:"
    else:
        owners.append(target)
        action_text = "⭐️ Власника чату призначено:"

    roles["owner"] = owners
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

    name = get_name_from_id(target)
    send_temp_message(message.chat.id, f"{action_text} {name}", delay=SYS_MSG_DELAY, parse_mode='HTML')


def owner_clans_cmd(message):
    """
    Панель розробника: показує всі підключені клани та їхні основні чати.
    Доступна тільки власнику бота (OWNER_ID).
    """
    if not is_bot_owner(message.from_user.id):
        return

    clans = db.get("clans", {}) or {}
    if not clans:
        send_temp_message(message.chat.id, "ℹ️ Жодного клану ще не підключено.", delay=SYS_MSG_DELAY)
        return

    markup = types.InlineKeyboardMarkup()
    row = []
    for tag, conf in sorted(clans.items(), key=lambda x: x[0]):
        name = conf.get("name", tag)
        btn_text = f"{name} (#{tag})"
        row.append(types.InlineKeyboardButton(btn_text, callback_data=f"owner_clan_{tag}"))
        if len(row) == 2:
            markup.row(*row)
            row = []
    if row:
        markup.row(*row)

    text = "👑 <b>Адмін‑панель розробника</b>\n\nВибери клан, щоб подивитись деталі."
    bot.send_message(message.chat.id, text, reply_markup=markup, parse_mode='HTML')

def me_accounts_for(user):
    """
    Ігрові акаунти цієї людини, які зараз у складі. Список тегів.

    Спершу за `telegram_user_id`: він у Telegram не міняється ніколи. Далі, для
    тих, кого встигли прив'язати лише за @юзернеймом, — за ним. Порядок саме
    такий, а не навпаки: @юзернейм людина міняє будь-коли, і звільнений
    Telegram віддає його комусь іншому, тож покладатись на нього першим
    означало б колись показати чужу статистику.

    Кілька акаунтів — звичайна річ: на бойовій базі таких 13 людей.
    """
    uid = getattr(user, "id", None)
    uname = (getattr(user, "username", "") or "").strip().lstrip("@").lower()
    by_id, by_name = [], []
    for tag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan"):
            continue
        if uid and p.get("telegram_user_id") == uid:
            by_id.append(normalize_tag(tag))
            continue
        if uname and str(p.get("tg") or "").strip().lstrip("@").lower() == uname:
            by_name.append(normalize_tag(tag))
    return by_id or by_name


def _me_pick_for_chat(tags, chat_id):
    """
    Який саме акаунт мався на увазі, коли їх кілька.

    Чат сам це підказує: людина пише `/me` у чаті свого клану, і акаунт із
    цього клану — майже напевно той, про який ідеться. На бойовій базі це
    знімає питання для 9 із 13 багатоакаунтних, без жодного зайвого дотику.

    Лишається неоднозначно (кілька акаунтів в одному клані, або приват, де
    клану немає) — повертаємо None, і тоді питаємо кнопками. Мовчки взяти
    перший-ліпший не можна: саме так воно й працювало, і людина бачила
    статистику не того акаунта, не розуміючи чому.
    """
    if len(tags) == 1:
        return tags[0]
    conf = get_clan_config_by_chat(chat_id)
    clan_tag = normalize_tag((conf or {}).get("tag") or "")
    if not clan_tag:
        return None
    here = [t for t in tags
            if normalize_tag(((db.get("players") or {}).get(t) or {}).get("clan_tag") or "") == clan_tag]
    return here[0] if len(here) == 1 else None


def _me_send_account(chat_id, found_tag, lang, on_behalf=None):
    """Картка одного акаунта. `on_behalf` — коли сорук дивиться чужий."""
    bot.send_chat_action(chat_id, "typing")
    p_info = player_api_request(found_tag)
    if not p_info:
        send_temp_message(
            chat_id,
            tr(lang, "❌ Не вдалося отримати інформацію про гравця.",
               "❌ Could not load player info."),
            delay=10,
        )
        return
    conf = get_clan_config_by_chat(chat_id)
    clan_tag = conf.get("tag") if conf else CLAN_TAG
    hist_text = get_war_history_string(found_tag, clan_filter=clan_tag)
    mastery = get_player_collection_level(found_tag, player_data=p_info)
    mastery_txt = f"CL {mastery}" if mastery > 0 else "CL ?"
    head = ""
    if on_behalf:
        head = tr(lang, f"👀 Акаунт {html.escape(on_behalf)}\n\n",
                  f"👀 {html.escape(on_behalf)}'s account\n\n")
    # Жарт лише у своїй картці: коли сорук дивиться чужу статистику, це
    # робоча довідка, і випадковий жарт у ній недоречний.
    joke = "" if on_behalf else f"<i>{random.choice(JOKES_LIST)}</i>\n\n"
    # 🔥 бойові дні КВ поспіль із 4/4 (clan_bot/cw_streak.py) — одразу під ніком: це й є мотивація.
    from . import cw_streak

    fire_n, fire_best = cw_streak.get(db, found_tag), cw_streak.best(db, found_tag)
    fire = ""
    if fire_n:
        fire = tr(lang, f"🔥 <b>{cw_streak.days_uk(fire_n, battle=True)}</b> КВ поспіль із 4/4",
                  f"🔥 <b>{fire_n}</b> war days in a row at 4/4")
        if fire_best > fire_n:
            fire += tr(lang, f" · рекорд {fire_best}", f" · best {fire_best}")
        fire += "\n"
    elif fire_best:
        fire = tr(lang, f"🔥 Вогник згас — рекорд {fire_best}. Відіграй сьогодні 4/4, щоб запалити знову.\n",
                  f"🔥 Streak is out — best {fire_best}. Play 4/4 today to light it again.\n")
    msg = (f"{head}👤 <b>{escape_player_name_html(p_info['name'])}</b> (<code>#{found_tag}</code>)\n"
           f"{fire}"
           f"🎖 {mastery_txt} | 🏆 {p_info.get('trophies', 0)}\n"
           f"🔗 <a href='https://royaleapi.com/player/{found_tag}'>RoyaleAPI</a>\n\n"
           f"{joke}{hist_text}")
    send_temp_message(chat_id, msg, ME_MSG_DELAY, parse_mode="HTML",
                      disable_web_page_preview=True)


def me_cmd(message):
    """
    Своя статистика — або чужа, якщо сорук відповів на повідомлення людини.

    Reply свідомо лише для соруків: `/me` відкрита всім, а відповідь на чуже
    повідомлення показує зв'язку «цей Telegram = цей ігровий акаунт». Ця
    зв'язка є в `/list`, а той під адміном, — відкрити її всім через `/me`
    означало б обійти власну ж перевірку.
    """
    try:
        _me_lang = get_clan_language_for_chat(message.chat.id)
        reply = getattr(message, "reply_to_message", None)
        target = getattr(reply, "from_user", None) if reply else None
        on_behalf = None
        if target and not getattr(target, "is_bot", False):
            if not is_admin(message.from_user.id, message.chat.id):
                send_temp_message(
                    message.chat.id,
                    tr(_me_lang,
                       "⛔️ Дивитись чужу статистику можуть лише соруки. "
                       "Твоя власна — просто <code>/me</code> без відповіді.",
                       "⛔️ Only staff can look up someone else's stats. "
                       "For your own, just send <code>/me</code> without replying."),
                    delay=SYS_MSG_DELAY, parse_mode="HTML",
                )
                return
            on_behalf = (f"@{target.username}" if getattr(target, "username", None)
                         else (getattr(target, "first_name", "") or str(target.id)))
        else:
            target = message.from_user

        tags = me_accounts_for(target)
        if not tags:
            who = tr(_me_lang, "Цю людину", "This person") if on_behalf \
                else tr(_me_lang, "Тебе", "You")
            send_temp_message(
                message.chat.id,
                tr(
                    _me_lang,
                    f"⚠️ {who} не знайдено в прив'язках. Прив'язати може сорук: "
                    "reply на повідомлення + <code>/link #TAG</code>.",
                    f"⚠️ {who} not found among the links. Staff can link: "
                    "reply to the message + <code>/link #TAG</code>.",
                ),
                delay=15, parse_mode="HTML",
            )
            return

        picked = _me_pick_for_chat(tags, message.chat.id)
        if picked:
            _me_send_account(message.chat.id, picked, _me_lang, on_behalf)
            return

        # Кілька акаунтів, і чат не підказує який. Питаємо кнопками з ІГРОВИМИ
        # іменами: тег людина про себе не пам'ятає, а ім'я впізнає одразу.
        # Сорук дивиться чужого: у кнопці ще й id того, чиї це акаунти, — інакше натискання сорука
        # відкидалось «це не твій акаунт» (02.10.2026: 4 людини мають по два акаунти в одному клані).
        kb = types.InlineKeyboardMarkup()
        for t in tags[:8]:
            p = (db.get("players") or {}).get(t) or {}
            data = f"me_acc:{t}:{int(target.id)}" if on_behalf else f"me_acc:{t}"
            kb.add(types.InlineKeyboardButton(f"{p.get('name') or t} (#{t})", callback_data=data))
        ask = (tr(_me_lang, f"👥 У {html.escape(on_behalf)} кілька акаунтів ({len(tags)}). Чий показати?",
                  f"👥 {html.escape(on_behalf)} has several accounts ({len(tags)}). Which one?")
               if on_behalf else
               tr(_me_lang, f"👥 Тут кілька твоїх акаунтів ({len(tags)}). Чий показати?",
                  f"👥 You have several accounts here ({len(tags)}). Which one?"))
        send_temp_message(message.chat.id, ask, delay=ME_MSG_DELAY, reply_markup=kb)
    except Exception as e:
        logger.error(f"Me Error: {e}", exc_info=True)
        send_temp_message(message.chat.id, "❌ Помилка при отриманні інформації. Спробуй пізніше.", delay=10)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("me_acc:"))
def callback_me_account(call):
    """Вибір акаунта в /me. Свій — будь-кому; чужий (у кнопці id власника) — лише соруку цього чату й лише
    акаунт того самого власника: кнопку могли й переслати."""
    parts = (call.data or "").split(":")
    tag = normalize_tag(parts[1] if len(parts) > 1 else "")
    owner = int(parts[2]) if len(parts) > 2 and parts[2].lstrip("-").isdigit() else None
    lang = get_clan_language_for_chat(call.message.chat.id)
    on_behalf = None
    p_rec = (db.get("players") or {}).get(tag) or {}
    if (owner and owner != call.from_user.id and is_admin(call.from_user.id, call.message.chat.id)
            and p_rec.get("telegram_user_id") == owner):
        on_behalf = p_rec.get("tg") or p_rec.get("name") or tag
    elif tag not in me_accounts_for(call.from_user):
        bot.answer_callback_query(
            call.id,
            tr(lang, "⛔️ Це не твій акаунт.", "⛔️ That is not your account."),
            show_alert=True,
        )
        return
    _answer_callback_query_safe(call.id)
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception as e:
        logger.debug("me_acc: не вдалось прибрати питання: %s", e)
    _me_send_account(call.message.chat.id, tag, lang, on_behalf)

@admin_required
def list_cmd(message):
    clan_tag = get_clan_tag_for_chat(message.chat.id)
    lang = get_clan_language_for_chat(message.chat.id)
    bot.send_chat_action(message.chat.id, 'typing')
    if not clan_tag:
        send_temp_message(
            message.chat.id,
            tr(
                lang,
                "⚙️ Для цього чату ще не налаштований клан. Виконай <code>/set_clan #TAG</code> і потім /sync.",
                "⚙️ No clan linked to this chat. Run <code>/set_clan #TAG</code> then /sync.",
            ),
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )
        return
    items = sorted(
        db["players"].items(),
        key=lambda x: (
            not x[1].get("in_clan", False),
            not (x[1].get("tg") or x[1].get("telegram_user_id")),
            x[1].get("name") or "",
        ),
    )
    active_lines = []
    active_tags = []
    count = 0
    for tag, p in items:
        if p.get('in_clan') and p.get("clan_tag") == clan_tag:
            count += 1
            active_tags.append(tag)
            # Три стани, а не два. Доти ✅ стояла й там, де є лише @юзернейм —
            # і сорук не бачив, що ця людина не тегається в /all і не отримує
            # нагадувань. Найгірше в тій позначці було саме те, що вона
            # заспокоювала.
            has_id = bool(p.get("telegram_user_id"))
            if has_id:
                emoji = "✅"
                tg_txt = (html.escape(p["tg"]) if p.get("tg")
                          else f"<i>{tr(lang, 'без @юзернейма, але тегається', 'no @username, still mentionable')}</i>")
            elif p.get("tg"):
                # Точне формулювання важливе: без id людина НЕ зникає — у
                # /check її @юзернейм друкується текстом, і Telegram сам робить
                # із нього справжню згадку. Втрачається саме скликання, бо воно
                # згадує через id. Написати «не тегне» взагалі — злякати даремно.
                emoji = "⚠️"
                _tg_hint = tr(
                    lang,
                    "— лише @юзернейм; у /check тегається, у скликанні — текстом",
                    "— @username only; mentioned in /check, plain text in the summon",
                )
                tg_txt = html.escape(p["tg"]) + " <i>" + _tg_hint + "</i>"
            else:
                emoji = "❌"
                tg_txt = f"<i>{tr(lang, 'немає', 'none')}</i>"
            active_lines.append(f"{count}. {emoji} <b>{escape_player_name_html(p.get('name') or tag)}</b> (<code>#{tag}</code>) — {tg_txt}")

    list_hints = tr(
        lang,
        "\U0001f517 <b>\u041f\u0440\u0438\u0432'\u044f\u0437\u043a\u0430:</b> <code>/link #TAG @\u043d\u0456\u043a</code> \u0430\u0431\u043e reply \u043d\u0430 \u043f\u043e\u0432\u0456\u0434\u043e\u043c\u043b\u0435\u043d\u043d\u044f \u0433\u0440\u0430\u0432\u0446\u044f + <code>/link #TAG</code>\n"
        "\U0001f9f9 <b>\u0417\u043d\u044f\u0442\u0438:</b> <code>/unlink #TAG</code>\n\n",
        "\U0001f517 <b>Link:</b> <code>/link #TAG @user</code> or reply to the player's message + <code>/link #TAG</code>\n"
        "\U0001f9f9 <b>Unlink:</b> <code>/unlink #TAG</code>\n\n",
    )
    header = (
        tr(lang, f"\U0001f4cb <b>\u0421\u041a\u041b\u0410\u0414 ({count}):</b>\n\n", f"\U0001f4cb <b>ROSTER ({count}):</b>\n\n")
        + list_hints
    )
    full = header + "\n".join(active_lines)

    if len(full) > MAX_MESSAGE_LENGTH:
        _sent = [send_temp_message(message.chat.id, header + "\n".join(active_lines[:MAX_LIST_CHUNK]), LIST_MSG_DELAY, parse_mode='HTML'),
                 send_temp_message(message.chat.id, "\n".join(active_lines[MAX_LIST_CHUNK:]), LIST_MSG_DELAY, parse_mode='HTML')]
    else:
        _sent = [send_temp_message(message.chat.id, full, LIST_MSG_DELAY, parse_mode='HTML')]
    # Відповідь числами на список — «Успішність гравців» (numbered_reply, 06.10.2026).
    try:
        from . import numbered_reply

        if numbered_reply.remember(db, message.chat.id, _sent, clan_tag, active_tags):
            save_db(db)
    except Exception as e:
        logger.warning("list: номери для відповіді: %s", e)


MEMBER_HISTORY_WINDOW_SEC = 7 * 24 * 3600
# Прийняли в клан і кікнули менш ніж за годину — це «приймальня» (щоб гравець написав
# у Telegram), а не реальна зміна складу. У /history такі рядки лише створюють шум.
MEMBER_HISTORY_SHORT_STINT_SEC = 60 * 60


def _member_history_group_by_player(events, clan_tag):
    """
    Зводить події вступів/виходів за вікном до одного запису на гравця.

    Повертає (buckets, short_stint_count), де buckets — dict із ключами
    "new" / "returned" / "left" / "rotated"; кожен запис:
    (ts, name_html, cycles, tag, dest_clan_tag). dest_clan_tag заповнений лише
    для "rotated", в решті None — форма однакова, щоб її не треба було вгадувати.
    name_html уже екранований — повторно не екранувати.

    "rotated" — гравець вийшов із цього клану, але зараз він в ІНШОМУ клані, який
    веде цей самий бот. Тобто це не втрата людини, а ротація всередині альянсу, і
    показувати її разом із «пішли» означало б лякати соруків на рівному місці.
    Гравець потрапляє рівно в одну секцію: той, хто вийшов і зайшов назад,
    показується тільки як «повернувся», а не двічі в «зайшли» і «вийшли».
    """
    players_db = db.get("players") or {}
    by_tag = {}
    for e in events:
        tag = normalize_tag(e.get("tag") or "")
        if not tag:
            continue
        by_tag.setdefault(tag, []).append(e)

    buckets = {"new": [], "returned": [], "left": [], "rotated": []}
    short_stint = 0
    known_clans = {normalize_tag(t) for t in (db.get("clans") or {})}
    for tag, evs in by_tag.items():
        evs.sort(key=lambda x: int(x.get("ts") or 0))
        pinfo = players_db.get(tag) or {}
        if pinfo:
            in_clan_now = bool(pinfo.get("in_clan")) and normalize_tag(
                pinfo.get("clan_tag") or ""
            ) == clan_tag
        else:
            in_clan_now = evs[-1].get("type") != "leave"

        name = escape_player_name_html(
            str(pinfo.get("name") or evs[-1].get("name") or tag)
        )
        leaves = [e for e in evs if e.get("type") == "leave"]
        entries = [e for e in evs if e.get("type") in ("join", "return")]
        had_return_event = any(e.get("type") == "return" for e in evs)

        # Сумарний час у клані в межах вікна (лише повні пари вхід→вихід).
        in_ts = None
        time_in_clan = 0
        for e in evs:
            ts = int(e.get("ts") or 0)
            if e.get("type") in ("join", "return"):
                in_ts = ts
            elif e.get("type") == "leave" and in_ts is not None:
                time_in_clan += max(0, ts - in_ts)
                in_ts = None

        if not in_clan_now:
            # Перша подія — вихід: гравець був у клані ще до вікна, тобто це
            # звичайний вихід, а не «приймальня», навіть якщо далі були забіги.
            joined_inside_window = evs[0].get("type") in ("join", "return")
            if (
                joined_inside_window
                and leaves
                and time_in_clan < MEMBER_HISTORY_SHORT_STINT_SEC
            ):
                short_stint += 1
                continue
            ts = int(leaves[-1].get("ts") or 0) if leaves else int(evs[-1].get("ts") or 0)
            dest = normalize_tag(pinfo.get("clan_tag") or "")
            if pinfo.get("in_clan") and dest and dest != clan_tag and dest in known_clans:
                buckets["rotated"].append((ts, name, len(leaves), tag, dest))
            else:
                buckets["left"].append((ts, name, len(leaves), tag, None))
            continue

        ts = int(entries[-1].get("ts") or 0) if entries else int(evs[-1].get("ts") or 0)
        if leaves or had_return_event:
            buckets["returned"].append((ts, name, max(1, len(leaves)), tag, None))
        else:
            buckets["new"].append((ts, name, 0, tag, None))

    for key in buckets:
        buckets[key].sort(key=lambda x: -x[0])
    return buckets, short_stint


@admin_required
def member_history_cmd(message):
    """Хто зайшов/вийшов із клану за останні 7 днів (з моменту виклику команди назад)."""
    clan_tag = get_clan_tag_for_chat(message.chat.id)
    lang = get_clan_language_for_chat(message.chat.id)
    if not clan_tag:
        send_temp_message(
            message.chat.id,
            tr(
                lang,
                "⚙️ Для цього чату ще не налаштований клан. Виконай <code>/set_clan #TAG</code>.",
                "⚙️ No clan linked to this chat. Run <code>/set_clan #TAG</code>.",
            ),
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )
        return

    conf = get_clan_config_by_chat(message.chat.id) or {}
    tz = _get_timezone(conf.get("timezone", "Europe/Kyiv"))
    now_ts = int(time.time())
    cutoff_ts = now_ts - MEMBER_HISTORY_WINDOW_SEC

    events = [
        e for e in (archive_store.member_events())
        if normalize_tag(e.get("clan_tag")) == clan_tag and int(e.get("ts") or 0) >= cutoff_ts
    ]
    events.sort(key=lambda e: int(e.get("ts") or 0))

    buckets, short_stint = _member_history_group_by_player(events, clan_tag)
    joins, returns, leaves = buckets["new"], buckets["returned"], buckets["left"]
    rotated = buckets["rotated"]

    if not joins and not returns and not leaves and not rotated:
        text = tr(
            lang,
            "📋 За останні 7 днів змін складу не було.",
            "📋 No roster changes in the last 7 days.",
        )
        if short_stint:
            text += tr(
                lang,
                f"\n<i>(не рахуючи {short_stint} прийнятих і кікнутих у межах години)</i>",
                f"\n<i>(not counting {short_stint} accepted and kicked within an hour)</i>",
            )
        send_temp_message(message.chat.id, text, delay=LIST_MSG_DELAY, parse_mode="HTML")
        return

    def _who(name, tag):
        # Нік — посилання на RoyaleAPI (02.10.2026): сорук одним дотиком бачить профіль, кого обговорюють.
        # Прив'язаний — ще й його Telegram: @нік у <code> (видно й копіюється, але НЕ пінгує людину тим,
        # що соруки дивляться історію); прив'язаний без @ — просто позначка.
        who = f"<a href='https://royaleapi.com/player/{tag}'>{name}</a>" if tag else f"<b>{name}</b>"
        p = (db.get("players") or {}).get(tag) or {}
        tg = str(p.get("tg") or "").strip()
        if tg:
            who += f" · 👤 <code>{html.escape(tg if tg.startswith('@') else '@' + tg)}</code>"
        elif p.get("telegram_user_id"):
            who += " · 👤 TG"
        return who

    def _fmt_line(entry):
        ts, name, cycles, tag, _dest = entry
        dt = datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(tz)
        line = f"• {_who(name, tag)} — {dt.strftime('%d.%m %H:%M')}"
        if cycles >= 2:
            line += f" 🔁×{cycles}"
        return line

    def _fmt_rotated_line(entry):
        """Ротований: куди пішов і в який бік по сходинках альянсу."""
        ts, name, _cycles, tag, dest = entry
        dt = datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(tz)
        dest_conf = (db.get("clans") or {}).get(dest) or {}
        dest_name = html.escape(str(dest_conf.get("name") or f"#{dest}"))
        return (
            f"• {_who(name, tag)} {rotation_direction_arrow(clan_tag, dest)} "
            f"<b>{dest_name}</b> — {dt.strftime('%d.%m %H:%M')}"
        )

    in_clan_now = sum(
        1
        for p in (db.get("players") or {}).values()
        if p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") == clan_tag
    )

    parts = [
        tr(lang, "📋 <b>Історія складу за 7 днів</b>", "📋 <b>Roster history — last 7 days</b>"),
        tr(
            lang,
            f"<i>+{len(joins)} нових · ↩{len(returns)} повернулись · "
            f"🔄{len(rotated)} ротовані · −{len(leaves)} пішли · "
            f"зараз у клані: {in_clan_now}</i>",
            f"<i>+{len(joins)} new · ↩{len(returns)} returned · "
            f"🔄{len(rotated)} rotated · −{len(leaves)} left · "
            f"in clan now: {in_clan_now}</i>",
        ),
    ]
    if joins:
        parts.append(tr(lang, f"\n🎉 <b>Нові ({len(joins)}):</b>", f"\n🎉 <b>New ({len(joins)}):</b>"))
        parts.extend(_fmt_line(x) for x in joins)
    if returns:
        parts.append(tr(lang, f"\n🔄 <b>Повернулись ({len(returns)}):</b>", f"\n🔄 <b>Returned ({len(returns)}):</b>"))
        parts.extend(_fmt_line(x) for x in returns)
    if leaves:
        parts.append(tr(lang, f"\n🚪 <b>Пішли ({len(leaves)}):</b>", f"\n🚪 <b>Left ({len(leaves)}):</b>"))
        parts.extend(_fmt_line(x) for x in leaves)
    if rotated:
        parts.append(
            tr(
                lang,
                f"\n🔄 <b>Ротовані ({len(rotated)}):</b>",
                f"\n🔄 <b>Rotated ({len(rotated)}):</b>",
            )
        )
        parts.extend(_fmt_rotated_line(x) for x in rotated)
    if short_stint:
        parts.append(
            tr(
                lang,
                f"\n<i>🔁 Прийняті й кікнуті в межах години (приймальня): {short_stint} — у списку не показані.</i>",
                f"\n<i>🔁 Accepted and kicked within an hour (intake): {short_stint} — hidden from the list.</i>",
            )
        )

    # Кнопка в застосунок: той самий «Рух складу за 7 днів» у «Звітах» — з картками гравців і без обмеження
    # на довжину повідомлення. У групі — посилання startapp (web_app-кнопки Telegram там не приймає).
    kb = None
    btn = build_miniapp_button(message.chat.id, lang,
                               label=tr(lang, "📊 Рух складу в застосунку", "📊 Roster moves in the app"),
                               private=message.chat.type == "private", tab="reports", player="MOVES")
    if btn:
        kb = types.InlineKeyboardMarkup()
        kb.add(btn)
    send_temp_message(message.chat.id, "\n".join(parts), LIST_MSG_DELAY, parse_mode="HTML",
                      disable_web_page_preview=True, reply_markup=kb)


@admin_required
def check_cmd(message):
    bot.send_chat_action(message.chat.id, 'typing')
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr("uk", "⚠️ Спочатку налаштуй клан: /set_clan #TAG", "⚠️ Set up the clan first: /set_clan #TAG"),
        )
        return
    lang = conf.get("language") or "uk"
    if not is_module_enabled(conf, "cw_check"):
        _reply_module_disabled(message, lang)
        return
    clan_tag = conf.get("tag")

    # Клан уже фінішував (лодка 10 000, clan_bot/cw_finish.py) — колоди до кінця тижня нічого не змінюють,
    # тож список боржників і теги були б лише шумом (прохання користувача 30.09.2026).
    from . import cw_finish

    fin = cw_finish.current(db, normalize_tag(clan_tag or ""))
    if fin:
        bot.send_message(message.chat.id, tr(
            lang,
            f"🏁 <b>Клан уже фінішував</b> — лодка на фініші після дня {fin.get('day')}.\n"
            "До кінця тижня колоди нічого не змінюють, тому бот нікого не тегає й не нагадує.",
            f"🏁 <b>The clan has already finished</b> — the boat reached the finish after day {fin.get('day')}.\n"
            "Until the week ends decks change nothing, so the bot tags and reminds no one."), parse_mode="HTML")
        return

    # У тренувальні дні /check не показує боржників,
    # а повідомляє скільки часу лишилось до початку КВ.
    try:
        _, _, is_training_api, _, _, day_1based, is_colosseum_week = get_cw_race_stats_data(
            clan_tag=clan_tag
        )
    except Exception:
        is_training_api = False
        day_1based = None
        is_colosseum_week = False

    # Календар пн–ср не накладаємо на колізей (див. is_cw_training_effective).
    is_training = is_cw_training_effective(is_training_api, is_colosseum_week, conf)

    if is_training:
        hours, minutes, war_start = cw_time_until_start(conf, clan_tag)

        bot.send_message(
            message.chat.id,
            tr(
                lang,
                (
                    "🗓️ <b>Зараз йдуть тренувальні дні</b>\n"
                    f"До початку КВ залишилось: <b>{hours} год {minutes} хв</b>\n"
                    f"(до <code>{war_start.strftime('%d.%m %H:%M')}</code>)\n\n"
                    "Після старту КВ можеш знову використати команду <code>/check</code>."
                ),
                (
                    "🗓️ <b>Training days are active</b>\n"
                    f"Time until CW starts: <b>{hours} h {minutes} min</b>\n"
                    f"(until <code>{war_start.strftime('%d.%m %H:%M')}</code>)\n\n"
                    "After CW starts you can use <code>/check</code> again."
                ),
            ),
            parse_mode="HTML",
        )
        return
    
    d_list, _, total_decks, played_three_days_count, active_count, roster_dus, _rows = (
        get_debtors_info(clan_tag=clan_tag)
    )
    if d_list is None:
        send_temp_message(
            message.chat.id,
            clash_official_api_unavailable_check(lang),
            delay=CHECK_MSG_DELAY,
            parse_mode="HTML",
        )
        return

    try:
        beer_ok, beer_why = cw_auto_check_finished_by_three_days_candidate(
            roster_dus,
            int(total_decks) if isinstance(total_decks, int) else -1,
            int(day_1based or 0),
            bool(is_training_api),
            bool(is_colosseum_week),
        )
        if not beer_ok and int(day_1based or 0) >= 4 and not is_colosseum_week:
            from .analytics import cw_clan_finished_race_now

            if cw_clan_finished_race_now(clan_tag):
                beer_ok, beer_why = True, "finishTime"
        logger.info(
            f"[CW_FINISH_BY_3_DETECT] tag={clan_tag} total_decks_today={total_decks} "
            f"active_count={active_count} beer_ok={beer_ok} beer_why={beer_why}"
        )
        if beer_ok:
            bot.send_message(
                message.chat.id,
                tr(
                    lang,
                    "Ваш клан завершив гонку за 3 дні! Вип'ємо пива за це!",
                    "Your clan finished the race in 3 days! Cheers — time for a beer!",
                ),
                parse_mode="HTML",
            )
            return
    except Exception:
        pass

    # Скільки лишилось до кінця бойового дня — найпершим рядком. Доти /check
    # казав лише «хто не відіграв», і на питання «а чи встигнуть» кожен
    # відповідав собі сам, звіряючись із годинником і часовим поясом клану.
    try:
        _left = format_cw_time_left(conf, clan_tag, lang)
        left_line = tr(
            lang,
            f"⏳ До кінця бойового дня: <b>{_left}</b>\n",
            f"⏳ Battle day ends in: <b>{_left}</b>\n",
        )
    except Exception:  # noqa: BLE001
        left_line = ""

    if not d_list:
        msg_ok = left_line + tr(lang, "✅Усі гравці відіграли свої колоди",
                                "✅ All players used their decks")
        if isinstance(total_decks, int):
            msg_ok += tr(
                lang,
                f"\nВідіграно колод: <b>{total_decks}/{MAX_CW_DECKS}</b>",
                f"\nDecks played: <b>{total_decks}/{MAX_CW_DECKS}</b>",
            )
        bot.send_message(message.chat.id, msg_ok, parse_mode='HTML')
        log_id = conf.get("log_chat_id")
        if log_id:
            log_lang = get_clan_language_for_chat(log_id)
            try:
                bot.send_message(
                    log_id,
                    tr(log_lang, "Всі колоди відіграні!", "All decks played!"),
                    parse_mode='HTML',
                )
            except Exception:
                pass
        return
    header = left_line + tr(lang, "⚠️ НЕ ВІДІГРАЛИ КВ:", "⚠️ CW DECKS NOT FINISHED:")
    if isinstance(total_decks, int):
        header += tr(
            lang,
            f"\nВідіграно колод: <b>{total_decks}/{MAX_CW_DECKS}</b>",
            f"\nDecks played: <b>{total_decks}/{MAX_CW_DECKS}</b>",
        )
    text = header + "\n\n" + "\n".join(d_list)
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "📢 ТЕГНУТИ ГРАВЦІВ", "📢 TAG PLAYERS"),
            callback_data="tag_debtors",
        )
    )
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "📩 Нагадати в ЛС", "📩 Remind in DM"),
            callback_data="cw_remind_dm",
        )
    )
    # Під /check лишаються лише дві дії, які стосуються САМЕ цього списку:
    # тегнути боржників і нагадати їм у приват. «Штрафники / активність» і
    # «Звіти в застосунку» звідси прибрані — це переходи в інші звіти, а не
    # робота з тим, що показано вище, і вони робили повідомлення довшим за
    # сам список. Обидва місця нікуди не поділись: /penalties у чаті й
    # вкладка «Звіти» в застосунку.
    # disable_web_page_preview: ніки — посилання t.me, інакше Telegram чіпляє прев'ю профілю.
    bot.send_message(
        message.chat.id,
        text,
        parse_mode='HTML',
        reply_markup=markup,
        disable_web_page_preview=True,
    )


def _remind_preview(chat_id, conf, lang):
    """
    Екран /remind: скільки бот дістане, скільки ні — і лише потім кнопки.

    Команда навмисно НЕ шле нічого одразу: розсилка на весь клан з одного дотику
    — надто дорога помилка, щоб робити її без підтвердження.
    """
    clan_tag = conf.get("tag")
    audience = remind_audience(clan_tag)
    is_training = cw_is_training_now(clan_tag, conf)
    markup = types.InlineKeyboardMarkup()
    # Кнопка КВ стоїть завжди й першою — щоб місце під нею не «стрибало» між
    # тренувальними й бойовими днями. У тренувальні дні вона не розсилає, а
    # відповідає, скільки лишилось до старту КВ.
    markup.add(styled(
        types.InlineKeyboardButton(
            tr(lang, "⚔️ Нагадати про колоди КВ", "⚔️ Remind about CW decks"),
            callback_data="cw_remind_send",
        ), PRIMARY))
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "🛡 Нагадати про захист", "🛡 Remind about defense"),
            callback_data="cw_remind_defense",
        )
    )
    invite_n = len(audience["no_dialog"]) + len(audience["no_link"]) + len(audience["blocked"])
    if invite_n:
        markup.add(_invite_button(lang, invite_n))
    store = db.setdefault("dm_last_unreachable", {})
    store[str(chat_id)] = {
        "names": (audience["no_dialog"] + audience["no_link"])[:50],
        "blocked": audience["blocked"][:50],
        "ts": int(time.time()),
    }
    try:
        save_db(db)
    except Exception as e:
        logger.warning("remind_preview: save_db не вдався: %s", e)
    bot.send_message(
        chat_id,
        format_remind_preview(audience, lang, is_training),
        parse_mode="HTML",
        reply_markup=markup,
        disable_web_page_preview=True,
    )


def _run_dm_broadcast(chat_id, conf, lang, kind, only=None):
    """
    Сама розсилка (kind: "cw" або "defense") + звіт. Окремий потік: 50 повідомлень
    із паузами інакше підвісили б обробник кнопки.

    `only` — лише ці гравці (галочки в застосунку); діє для КВ.
    """
    clan_tag = conf.get("tag")
    def _worker():
        try:
            if kind == "defense":
                report = send_defense_reminders(clan_tag, conf, lang)
            else:
                report = send_cw_reminders(clan_tag, conf, lang, only=only)
        except Exception as e:
            logger.exception("dm_broadcast(%s): %s", kind, e)
            try:
                bot.send_message(
                    chat_id,
                    tr(lang, "⚠️ Не вдалося розіслати нагадування.", "⚠️ Could not send the reminders."),
                )
            except Exception:
                pass
            return
        if report == "training":
            send_temp_message(
                chat_id,
                tr(
                    lang,
                    "🗓️ Зараз тренувальні дні — колод для КВ ще немає, розсилку скасовано.",
                    "🗓️ Training days are on — there are no CW decks yet, sending cancelled.",
                ),
                delay=SYS_MSG_DELAY,
                parse_mode="HTML",
            )
            return
        if report is None:
            send_temp_message(
                chat_id,
                clash_official_api_unavailable_check(lang),
                delay=CHECK_MSG_DELAY,
                parse_mode="HTML",
            )
            return

        unreachable = list(report["failed"]["no_dialog"]) + list(report["no_link"])
        blocked = list(report["failed"].get(DM_FAIL_BLOCKED) or [])
        deep_link = bot_deep_link() if unreachable or blocked else None
        text = format_reminder_report(report, lang, bool(deep_link), kind=kind)
        markup = None
        if deep_link:
            # Імена кладемо в БД, а не в callback_data: там ліміт 64 байти.
            store = db.setdefault("dm_last_unreachable", {})
            store[str(chat_id)] = {"names": unreachable[:50], "blocked": blocked[:50], "ts": int(time.time())}
            try:
                save_db(db)
            except Exception as e:
                logger.warning("dm_broadcast: save_db (unreachable) не вдався: %s", e)
            markup = types.InlineKeyboardMarkup()
            markup.add(_invite_button(lang, len(unreachable) + len(blocked)))
        try:
            bot.send_message(
                chat_id,
                text,
                parse_mode="HTML",
                reply_markup=markup,
                disable_web_page_preview=True,
            )
        except Exception as e:
            logger.warning("dm_broadcast: звіт не надіслано в %s: %s", chat_id, e)

    threading.Thread(target=_worker, daemon=True).start()


def _remind_conf_or_none(call):
    """Спільна перевірка прав і клану для кнопок розсилки."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return None
    conf = get_clan_config_by_chat(call.message.chat.id)
    if not conf:
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            tr("uk", "⚠️ Клан для чату не налаштований.", "⚠️ No clan linked to this chat."),
        )
        return None
    return conf


@admin_required
def remind_cmd(message):
    """Показує, скільком бот може написати в ЛС, і дає кнопки розсилки."""
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr("uk", "⚠️ Спочатку налаштуй клан: /set_clan #TAG", "⚠️ Set up the clan first: /set_clan #TAG"),
        )
        return
    lang = conf.get("language") or "uk"
    if not is_module_enabled(conf, "cw_check"):
        _reply_module_disabled(message, lang)
        return
    bot.send_chat_action(message.chat.id, "typing")
    threading.Thread(
        target=lambda: _remind_preview(message.chat.id, conf, lang), daemon=True
    ).start()


@bot.callback_query_handler(func=lambda call: call.data == "cw_remind_dm")
def callback_cw_remind_dm(call):
    """Кнопка під /check — веде на той самий екран підтвердження, що й /remind."""
    conf = _remind_conf_or_none(call)
    if not conf:
        return
    lang = conf.get("language") or "uk"
    bot.answer_callback_query(call.id)
    threading.Thread(
        target=lambda: _remind_preview(call.message.chat.id, conf, lang), daemon=True
    ).start()


@bot.callback_query_handler(func=lambda call: call.data == "cw_remind_send")
def callback_cw_remind_send(call):
    conf = _remind_conf_or_none(call)
    if not conf:
        return
    lang = conf.get("language") or "uk"
    clan_tag = conf.get("tag")
    # У тренувальні дні не мовчимо і не розсилаємо — кажемо, коли починати бити.
    if cw_is_training_now(clan_tag, conf) is not False:
        bot.answer_callback_query(call.id)
        try:
            hours, minutes, war_start = cw_time_until_start(conf, clan_tag)
            when = f"<code>{war_start.strftime('%d.%m %H:%M')}</code>"
            bot.send_message(
                call.message.chat.id,
                tr(
                    lang,
                    "🗓️ <b>Зараз тренувальні дні</b> — колод КВ ще немає, "
                    "розсилати нема про що.\n"
                    f"До старту КВ: <b>{hours} год {minutes} хв</b> (до {when}).",
                    "🗓️ <b>Training days are on</b> — there are no CW decks yet, "
                    "nothing to remind about.\n"
                    f"CW starts in: <b>{hours} h {minutes} min</b> (at {when}).",
                ),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.warning("cw_remind_send (training): %s", e)
        return
    bot.answer_callback_query(
        call.id, tr(lang, "⚔️ Розсилаю про колоди…", "⚔️ Sending deck reminders…")
    )
    _run_dm_broadcast(call.message.chat.id, conf, lang, "cw")


@bot.callback_query_handler(func=lambda call: call.data == "cw_remind_defense")
def callback_cw_remind_defense(call):
    conf = _remind_conf_or_none(call)
    if not conf:
        return
    lang = conf.get("language") or "uk"
    bot.answer_callback_query(
        call.id, tr(lang, "🛡 Розсилаю про захист…", "🛡 Sending defense reminders…")
    )
    _run_dm_broadcast(call.message.chat.id, conf, lang, "defense")


@bot.callback_query_handler(func=lambda call: call.data == "cw_remind_invite")
def callback_cw_remind_invite(call):
    """Кидає в чат запрошення з deep link для тих, кого бот не дістає."""
    conf = _remind_conf_or_none(call)
    if conf is None:
        return
    lang = conf.get("language") or "uk"
    # Посилання несе id чату: тоді бот не лише відкриє приват, а й прив'яже акаунт (26.09.2026).
    from .link_reply_bot import join_payload

    deep_link = bot_deep_link(join_payload(call.message.chat.id))
    if not deep_link:
        bot.answer_callback_query(
            call.id,
            tr(lang, "⚠️ Telegram не відповів, спробуй ще раз.", "⚠️ Telegram did not respond, try again."),
            show_alert=True,
        )
        return
    rec = (db.get("dm_last_unreachable") or {}).get(str(call.message.chat.id)) or {}
    messages = build_invite_messages(rec.get("names") or [], rec.get("blocked") or [], lang)
    if not messages:
        bot.answer_callback_query(call.id, tr(lang, "Кликати нікого — бот може написати всім.",
                                              "Nobody to call — the bot can message everyone."), show_alert=True)
        return
    bot.answer_callback_query(call.id)

    def _worker():
        for i, (text, with_button) in enumerate(messages):
            if i:
                time.sleep(0.5)
            try:
                bot.send_message(
                    call.message.chat.id,
                    text,
                    parse_mode="HTML",
                    reply_markup=build_invite_markup(lang, deep_link) if with_button else None,
                    disable_web_page_preview=True,
                )
            except Exception as e:
                logger.warning("cw_remind_invite: не надіслано: %s", e)

    # Кілька повідомлень із паузами — окремим потоком, щоб не тримати обробник кнопки.
    threading.Thread(target=_worker, name="remind-invite", daemon=True).start()


def _invite_button(lang, n):
    """Кнопка під /remind і звітом розсилки: тегнути в чаті тих, кому бот не пише."""
    return types.InlineKeyboardButton(
        tr(lang, f"📣 Тегнути в чаті, щоб написали боту ({n})", f"📣 Tag them in chat to message the bot ({n})"),
        callback_data="cw_remind_invite",
    )



REMINDERS_COMMAND_NAMES = ("нагадування", "reminders", "nahaduvannia")


def is_app_command_message(message):
    """Чи це /app. Потрібно, щоб пустити команду повз гейт підписки в приваті."""
    text = (message.text or "").strip()
    if not text.startswith("/"):
        return False
    return text.split()[0].split("@")[0].lower() == "/app"


def is_reminders_command_message(message):
    """Чи це команда персональних нагадувань (укр/лат назви)."""
    text = (message.text or "").strip()
    if not text.startswith("/"):
        return False
    cmd = text.split()[0].split("@")[0].lstrip("/").lower()
    return cmd in REMINDERS_COMMAND_NAMES


def reminders_cmd(message):
    """
    Персональні нагадування: гравець вмикає й налаштовує їх собі сам, у приваті.

    Свідомо доступна БЕЗ прав адміна: це налаштування самого гравця, а не клану.
    """
    lang = get_private_chat_ui_lang(
        message.from_user.id,
        getattr(message.from_user, "language_code", None),
    )
    if message.chat.type != "private":
        bot.reply_to(
            message,
            tr(
                lang,
                "🔔 Налаштування нагадувань — в особистих із ботом. Напиши мені "
                "<code>/нагадування</code> у приват.",
                "🔔 Reminder settings live in the private chat with the bot. Send me "
                "<code>/reminders</code> there.",
            ),
            parse_mode="HTML",
        )
        return
    entries = dm_prefs_player_entries(message.from_user.id)
    if not entries:
        bot.send_message(
            message.chat.id,
            tr(
                lang,
                "⚠️ Не бачу тебе серед гравців клану.\n"
                "Натисни «🎮 Це я — прив'язати акаунт» під повідомленням бота в чаті клану, "
                "або попроси сорука: <code>/link #TAG @твій_нік</code>.",
                "⚠️ I don't see you in a clan roster.\n"
                "Tap “🎮 That's me — link my account” under the bot's message in the clan chat, "
                "or ask the staff: <code>/link #TAG @your_nick</code>.",
            ),
            parse_mode="HTML",
        )
        return
    prefs = get_dm_prefs(message.from_user.id)
    names = dm_prefs_player_names(message.from_user.id)
    bot.send_message(
        message.chat.id,
        format_dm_prefs_menu(prefs, lang, names, dm_prefs_blockers(message.from_user.id)),
        parse_mode="HTML",
        reply_markup=build_dm_prefs_menu_markup(prefs, lang),
    )


def _dmp_lang(call):
    return get_private_chat_ui_lang(
        call.from_user.id, getattr(call.from_user, "language_code", None)
    )


def _dmp_show_menu(call, lang):
    prefs = get_dm_prefs(call.from_user.id)
    names = dm_prefs_player_names(call.from_user.id)
    try:
        bot.edit_message_text(
            format_dm_prefs_menu(prefs, lang, names, dm_prefs_blockers(call.from_user.id)),
            call.message.chat.id,
            call.message.message_id,
            parse_mode="HTML",
            reply_markup=build_dm_prefs_menu_markup(prefs, lang),
        )
    except Exception as e:
        logger.debug("dmp menu edit: %s", e)


def _dmp_show_kind(call, kind, lang):
    prefs = get_dm_prefs(call.from_user.id)
    try:
        bot.edit_message_text(
            format_dm_pref_kind_screen(prefs, kind, lang),
            call.message.chat.id,
            call.message.message_id,
            parse_mode="HTML",
            reply_markup=build_dm_pref_kind_markup(prefs, kind, lang),
        )
    except Exception as e:
        logger.debug("dmp kind edit: %s", e)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("dmp_"))
def callback_dm_prefs(call):
    """Меню персональних нагадувань. Кожен керує лише своїми — прав адміна не треба."""
    data = call.data or ""
    lang = _dmp_lang(call)
    if data == "dmp_back":
        _answer_callback_query_safe(call.id)
        _dmp_show_menu(call, lang)
        return
    if data.startswith("dmp_open_"):
        kind = data.removeprefix("dmp_open_")
        if kind not in DM_PREF_KINDS:
            _answer_callback_query_safe(call.id)
            return
        _answer_callback_query_safe(call.id)
        _dmp_show_kind(call, kind, lang)
        return
    if data.startswith("dmp_en_"):
        rest = data.removeprefix("dmp_en_")
        kind, _, flag = rest.rpartition("_")
        if kind not in DM_PREF_KINDS:
            _answer_callback_query_safe(call.id)
            return
        res = set_dm_pref_enabled(call.from_user.id, kind, flag == "1")
        if flag == "1" and res.get("_seeded"):
            bot.answer_callback_query(
                call.id,
                tr(
                    lang,
                    "🔔 Увімкнено. Години підставив за розкладом клану — зміни, якщо незручно.",
                    "🔔 On. Hours were prefilled from the clan schedule — change them if needed.",
                ),
                show_alert=True,
            )
        else:
            _answer_callback_query_safe(
                call.id,
                tr(lang, "🔔 Увімкнено", "🔔 On") if flag == "1" else tr(lang, "🔕 Вимкнено", "🔕 Off"),
            )
        _dmp_show_kind(call, kind, lang)
        return
    if data.startswith("dmp_tag_"):
        rest = data.removeprefix("dmp_tag_")
        kind, _, flag = rest.rpartition("_")
        if kind not in DM_PREF_KINDS:
            _answer_callback_query_safe(call.id)
            return
        prefs2 = toggle_dm_pref_no_chat_tag(call.from_user.id, kind, flag == "1")
        if flag == "1" and not dm_pref_is_active(prefs2, kind):
            # Без робочого привату людина прибрала б себе і з чату, і з ЛС —
            # тобто зникла б із поля зору взагалі. Кажемо це одразу.
            bot.answer_callback_query(
                call.id,
                tr(
                    lang,
                    "⚠️ Увімкнено, але нагадування в приват ще не працюють — "
                    "спершу увімкни їх і обери дві години, інакше не нагадає ніде.",
                    "⚠️ Enabled, but your private reminders are not running yet — "
                    "turn them on and pick two hours, otherwise nothing will remind you.",
                ),
                show_alert=True,
            )
        else:
            _answer_callback_query_safe(
                call.id,
                tr(lang, "🔇 У чаті не тегатиму", "🔇 I will not tag you in chat")
                if flag == "1"
                else tr(lang, "🔔 Тегатиму й у чаті", "🔔 I will tag you in chat too"),
            )
        _dmp_show_kind(call, kind, lang)
        return
    if data.startswith("dmp_h_"):
        rest = data.removeprefix("dmp_h_")
        kind, _, hour = rest.rpartition("_")
        if kind not in DM_PREF_KINDS or not hour.isdigit():
            _answer_callback_query_safe(call.id)
            return
        prefs2, err = toggle_dm_pref_hour(call.from_user.id, kind, int(hour))
        if err == "max":
            bot.answer_callback_query(
                call.id,
                tr(
                    lang,
                    "⚠️ Більше 6 нагадувань на добу — це вже спам.",
                    "⚠️ More than 6 reminders a day is spam.",
                ),
                show_alert=True,
            )
        elif (
            not prefs2[kind]["enabled"]
            and len(prefs2[kind]["hours"]) >= DM_PREF_MIN_PER_DAY
        ):
            # Обрав години, але вимикач лишився вимкненим — інакше людина йде
            # з упевненістю, що налаштувала, а бот мовчить.
            bot.answer_callback_query(
                call.id,
                tr(
                    lang,
                    "⚠️ Години збережено, але нагадування ВИМКНЕНІ. "
                    "Натисни «🔔 Увімкнути» вгорі.",
                    "⚠️ Hours saved, but reminders are OFF. Tap “🔔 Turn on” above.",
                ),
                show_alert=True,
            )
        else:
            _answer_callback_query_safe(call.id)
        _dmp_show_kind(call, kind, lang)
        return
    _answer_callback_query_safe(call.id)


_BOT_USERNAME_CACHE = {}


def _bot_username():
    """Ім'я бота для посилань t.me. Питаємо Telegram один раз за запуск."""
    if "value" not in _BOT_USERNAME_CACHE:
        try:
            _BOT_USERNAME_CACHE["value"] = (bot.get_me().username or "").strip()
        except Exception as e:
            logger.debug("bot username: %s", e)
            return ""
    return _BOT_USERNAME_CACHE["value"]


def encode_startapp_chat_id(chat_id):
    """
    Пакує id чату в параметр startapp.

    Telegram дозволяє в startapp лише [A-Za-z0-9_-], і id групи починається з
    мінуса. Саме через це застосунок відкривався «нізвідки»: параметр не доходив,
    чату він не знав і показував вибір клану замість потрібного.

    Тому мінус кодуємо літерою: -1001700000001 -> cn1001700000001.
    """
    text = str(chat_id).strip()
    if text.startswith("-"):
        return "cn" + text[1:]
    return "c" + text


# Куди саме відкривати застосунок. Список закритий навмисно: помилка в назві
# вкладки інакше тихо відкривала б «Склад», і зрозуміти, чому посилання «майже
# працює», було б ніяк.
MINIAPP_TABS = ("roster", "settings", "analytics", "race", "decks", "reports",
                "constructor", "guide", "profile")


def build_startapp_param(chat_id, tab=None, player_tag=None):
    """
    Параметр startapp із ціллю: чат, вкладка, гравець.

    Telegram дозволяє тут лише [A-Za-z0-9_-], тож частини склеюємо через «_»:
    cn1001700000001_reports_8G90YY20. Тег гравця й так із цього алфавіту, а
    мінус у номері чату кодує encode_startapp_chat_id.
    """
    param = encode_startapp_chat_id(chat_id)
    if not tab and not player_tag:
        return param
    param += "_" + (tab if tab in MINIAPP_TABS else "roster")
    if player_tag:
        param += "_" + normalize_tag(player_tag)
    return param


def build_miniapp_button(chat_id, lang, label=None, private=True, tab=None, player=None):
    """
    Кнопка «відкрити застосунок» — саме там, де людина зараз потрібна.

    Бот пише в чат «не відіграли: 12» — і дотик має вести у «Звіти» цього
    клану, а не на «Склад», звідки ще треба дійти. Ціль передається двома
    різними способами, бо й кнопки різні: у приваті це web_app і звичайні
    параметри адреси, у групі — посилання з startapp.

    Повертає None, якщо застосунок не налаштований.
    """
    if not MINIAPP_URL:
        return None
    text = label or tr(lang, "🚀 Відкрити застосунок", "🚀 Open the app")
    if private:
        url = f"{MINIAPP_URL}/?chat_id={chat_id}"
        if tab in MINIAPP_TABS:
            url += f"&tab={tab}"
        if player:
            url += f"&player={normalize_tag(player)}"
        return types.InlineKeyboardButton(text, web_app=types.WebAppInfo(url))

    username = _bot_username()
    if not username:
        return None
    # Direct Link Mini App: із увімкненим Main App таке посилання розгортає
    # застосунок ПРЯМО в цьому чаті.
    param = build_startapp_param(chat_id, tab, player)
    if MINIAPP_SHORT_NAME:
        url = f"https://t.me/{username}/{MINIAPP_SHORT_NAME}?startapp={param}"
    else:
        url = f"https://t.me/{username}?startapp={param}"
    return types.InlineKeyboardButton(text, url=url)


def build_miniapp_markup(chat_id, lang, label=None, private=True, tab=None, player=None):
    """
    Кнопка, що відкриває Mini App із контекстом чату.

    ВАЖЛИВО: web_app-кнопки Telegram приймає ЛИШЕ в приватних чатах. У групі
    такий самий запит падає з BUTTON_TYPE_INVALID, і повідомлення не надсилається
    зовсім — саме через це /app у чаті соруків мовчав.

    Тому в групі даємо звичайне посилання в приват до бота: там кнопка меню
    відкриє застосунок. chat_id передаємо через startapp, щоб застосунок одразу
    знав, чий клан показувати.

    Повертає None, якщо MINIAPP_URL не заданий.
    """
    button = build_miniapp_button(chat_id, lang, label=label, private=private,
                                  tab=tab, player=player)
    if button is None:
        return None
    markup = types.InlineKeyboardMarkup()
    markup.add(button)
    return markup


@admin_required
def app_cmd(message):
    """Відкрити Mini App: налаштування, аналітика, звіти, конструктор."""
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr("uk", "⚠️ Спочатку налаштуй клан: /set_clan #TAG", "⚠️ Set up the clan first: /set_clan #TAG"),
        )
        return
    lang = conf.get("language") or "uk"
    is_private = message.chat.type == "private"
    # Назву клану пишемо в тексті й на кнопці: один бот веде кілька кланів,
    # а шапку самого застосунку Telegram підписує іменем бота, не клану.
    clan_name = (conf.get("clan_name") or conf.get("name") or "").strip()
    clan_name_html = (
        html.escape(clan_name) if clan_name
        else tr(lang, "Застосунок клану", "Clan app")
    )
    label = ("🚀 " + clan_name) if clan_name else None
    markup = build_miniapp_markup(message.chat.id, lang, label=label, private=is_private)
    if markup is None:
        bot.reply_to(
            message,
            tr(
                lang,
                "⚠️ Застосунок ще не налаштований: не задано <code>MINIAPP_URL</code>.",
                "⚠️ The app is not configured yet: <code>MINIAPP_URL</code> is not set.",
            ),
            parse_mode="HTML",
        )
        return
    body = tr(
        lang,
        "🚀 <b>" + clan_name_html + "</b>\n"
        "Склад, налаштування, аналітика, звіти й конструктор модулів.",
        "🚀 <b>" + clan_name_html + "</b>\n"
        "Roster, settings, analytics, reports and the module constructor.",
    )
    bot.send_message(
        message.chat.id,
        body,
        parse_mode="HTML",
        reply_markup=markup,
        disable_web_page_preview=True,
    )



@bot.message_handler(commands=["log"])
def log_cmd(message):
    """
    Надіслати власнику файл зі збоями бота.

    Щоб не лізти на сервер щоразу, коли щось пішло не так: у файлі згорнутий
    список останніх помилок із трасуванням плюс хвіст logs/bot.log. Такий файл
    можна просто переслати тому, хто це виправлятиме.

    Обмеження ті самі, що й в /export_db, і з тієї ж причини: у логах трапляються
    id чатів і ніки гравців.
    """
    if message.chat.type != "private" or not is_bot_owner(message.from_user.id):
        logger.warning(
            "log: відмовлено user_id=%s chat_type=%s",
            message.from_user.id,
            message.chat.type,
        )
        return

    from .error_log import error_counts, format_report

    counts = error_counts()
    report = format_report()
    data = report.encode("utf-8")
    stamp = time.strftime("%Y%m%d-%H%M")
    buf = io.BytesIO(data)
    buf.name = f"bot-errors-{stamp}.txt"

    if counts["unique"]:
        last = time.strftime("%d.%m %H:%M", time.localtime(counts["last_ts"]))
        head = (
            f"🩺 <b>Збої бота</b>\n"
            f"Різних: <b>{counts['unique']}</b> · спрацювань: <b>{counts['total']}</b>\n"
            f"Помилок: <b>{counts['error']}</b> · попереджень: <b>{counts['warning']}</b>\n"
            f"Останній: <b>{last}</b>"
        )
    else:
        head = "🩺 <b>Збоїв не було</b>\nВідколи бот запустився, жодного попередження."

    bot.send_document(
        message.chat.id,
        buf,
        caption=head + "\n\n<i>У файлі — деталі й хвіст логів.</i>",
        parse_mode="HTML",
        visible_file_name=buf.name,
    )
    logger.info("log: звіт надіслано власнику (%s записів)", counts["unique"])


@bot.message_handler(commands=["telegraph"])
def telegraph_cmd(message):
    """
    Опублікувати (або оновити) великі сторінки про бота в telegra.ph. Лише власник, лише приват.

    Тексти лежать у `longread.py`, адреси — у базі: правка в репозиторії → ця команда → сторінка
    оновилась за тією самою адресою. Сторінки користувача (правила клану) бот не чіпає — вони не його.

    Сторінки посилаються одна на одну, а адресу нової знаєш лише ПІСЛЯ створення. Тому прохід буває
    другий — але лише коли з'явилась адреса, якої в посиланнях ще не було (тобто на першій публікації
    або після втрати сторінки). Звичайне оновлення тексту ходить в API один раз.
    """
    if message.chat.type != "private" or not is_bot_owner(message.from_user.id):
        logger.warning("telegraph: відмовлено user_id=%s chat_type=%s",
                       message.from_user.id, message.chat.type)
        return
    from . import longread, telegraph

    # telegra.ph на серію правок просить зачекати (FLOOD_WAIT) — прохід може тривати до хвилини.
    bot.send_message(message.chat.id, "⏳ Публікую сторінки — до хвилини, telegra.ph просить не поспішати.")
    # Команда — примусово все (перевірити, полагодити); після деплою бот сам оновлює лише змінене.
    result = telegraph.publish_many(db, list(longread.PAGES), longread.build, _bot_username(), force=True)
    save_db(db)
    bot.send_message(message.chat.id, "📰 <b>Сторінки telegra.ph</b>\n" + telegraph_report(result),
                     parse_mode="HTML", disable_web_page_preview=True)


def telegraph_report(result, only_changed=False):
    """Звіт — тими самими розділами, що й мапа внизу кожної сторінки (longread.SECTIONS)."""
    from . import longread

    lines = []
    for sec_title, keys in longread.SECTIONS:
        rows = []
        for key in keys:
            title, url, why, changed = result[key]
            if only_changed and not changed:
                continue
            rows.append(f"✅ <a href=\"{url}\">{html.escape(title)}</a>" if url
                        else f"⚠️ {html.escape(title)} — {html.escape(str(why))}")
        if rows:
            lines += ["", f"<b>{html.escape(sec_title)}</b>", *rows]
    if any(not v[1] for v in result.values()):
        lines += ["", "Щось не опублікувалось — надішли /telegraph ще раз за хвилину."]
    return "\n".join(lines)


def telegraph_autopublish():
    """
    Після кожного запуску (тобто деплою): оновити на telegra.ph лише сторінки, чий текст змінився.

    Доти після правки гайду сторінки лишались старими, доки власник не згадає про /telegraph. Сказати
    власнику — лише коли щось справді оновилось або не вийшло: тихий деплой без змін нічого не пише.
    """
    from . import longread, telegraph

    try:
        result = telegraph.publish_many(db, list(longread.PAGES), longread.build, _bot_username())
    except Exception as e:  # noqa: BLE001
        logger.warning("telegraph: автопублікація: %s", e, exc_info=True)
        return
    changed = {k: v for k, v in result.items() if v[3]}
    if not changed:
        return
    save_db(db)
    try:
        bot.send_message(OWNER_ID, "📰 <b>Після деплою оновив сторінки telegra.ph</b>\n"
                         + telegraph_report(result, only_changed=True),
                         parse_mode="HTML", disable_web_page_preview=True)
    except Exception as e:  # noqa: BLE001
        logger.info("telegraph: власнику не сказали: %s", e)


@bot.message_handler(commands=["export_db"])
def export_db_cmd(message):
    """
    Надіслати файл БД власнику бота в особисті.

    Запасний канал, коли до сервера немає доступу по SSH (фаєрвол, бан fail2ban):
    база потрібна, щоб перевіряти зміни на справжніх даних, а не на вигаданих.

    Обмеження навмисно жорсткі — у файлі telegram id і ніки всіх гравців:
    - лише OWNER_ID, лише приватний чат;
    - стороннім не відповідаємо взагалі, щоб команда не «світилась»;
    - кожен виклик пишеться в лог.

    Окремим message_handler, а не через COMMAND_HANDLERS: у приваті все, крім
    кількох винятків, упирається в гейт підписки, а свій handler його обходить
    (так само працює /start).
    """
    if message.chat.type != "private" or message.from_user.id != OWNER_ID:
        logger.warning(
            "export_db: відмовлено user_id=%s chat_type=%s",
            message.from_user.id,
            message.chat.type,
        )
        return

    path = os.path.abspath(DB_FILE)
    if not os.path.exists(path):
        bot.send_message(
            message.chat.id,
            f"⚠️ Файл БД не знайдено: <code>{html.escape(path)}</code>",
            parse_mode="HTML",
        )
        return

    size = os.path.getsize(path)
    players = len(db.get("players") or {})
    clans = len(db.get("clans") or {})
    caption = (
        f"🗄 <b>Копія бази бота</b>\n"
        f"Гравців: <b>{players}</b> · кланів: <b>{clans}</b>\n"
        f"Розмір: <b>{size // 1024} КБ</b>\n\n"
        f"<i>Це знімок на цю мить. Бот далі пише у свій файл — копія не оновлюється.</i>"
    )
    logger.warning("export_db: надсилаю БД власнику (%s байт)", size)
    try:
        with open(path, "rb") as f:
            bot.send_document(
                message.chat.id,
                f,
                visible_file_name="clan_members.json",
                caption=caption,
                parse_mode="HTML",
            )
    except Exception as e:
        logger.exception("export_db: %s", e)
        bot.send_message(
            message.chat.id,
            f"⚠️ Не вдалося надіслати файл: <code>{html.escape(str(e))}</code>",
            parse_mode="HTML",
        )


def _build_cancel_excuse_markup(excuse_rows, lang="uk"):
    """Інлайн-клавіатура: кнопка ❌ [ім'я] для кожного гравця з активною причиною."""
    markup = types.InlineKeyboardMarkup()
    for tag, name in excuse_rows:
        short = html.escape(name[:18] + "…" if len(name) > 18 else name)
        markup.add(types.InlineKeyboardButton(
            f"❌ {short}",
            callback_data=f"cancel_excuse_{tag}",
        ))
    return markup


@admin_required
def excusers_cmd(message):
    """Лише гравці з активною /причиною + кнопки скасування для адміна."""
    bot.send_chat_action(message.chat.id, "typing")
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr("uk", "⚠️ Спочатку налаштуй клан: /set_clan #TAG", "⚠️ Set up the clan first: /set_clan #TAG"),
        )
        return
    lang = conf.get("language") or "uk"
    if not is_module_enabled(conf, "cw_check"):
        _reply_module_disabled(message, lang)
        return
    clan_tag = conf.get("tag")
    text = format_cw_excusers_report(clan_tag, lang=lang)
    if not text:
        send_temp_message(
            message.chat.id,
            clash_official_api_unavailable_data(lang),
            delay=CHECK_MSG_DELAY,
            parse_mode="HTML",
        )
        return
    excuse_rows = get_excuse_rows_for_clan(clan_tag)
    markup = _build_cancel_excuse_markup(excuse_rows, lang) if excuse_rows else None
    _send_cw_misses_text_chunks(message.chat.id, text)
    if markup:
        label = tr(lang, "❌ Скасувати причину:", "❌ Cancel reason:")
        send_temp_message(message.chat.id, label, 3600, reply_markup=markup)


@admin_required
def penalties_cmd(message):
    bot.send_chat_action(message.chat.id, "typing")
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr("uk", "⚠️ Спочатку налаштуй клан: /set_clan #TAG", "⚠️ Set up the clan first: /set_clan #TAG"),
        )
        return
    lang = conf.get("language") or "uk"
    if not is_module_enabled(conf, "cw_check"):
        _reply_module_disabled(message, lang)
        return
    clan_tag = conf.get("tag")
    header_lines, player_lines = build_cw_penalties_parts(clan_tag, lang)
    if not header_lines and not player_lines:
        send_temp_message(
            message.chat.id,
            clash_official_api_unavailable_data(lang),
            delay=CHECK_MSG_DELAY,
            parse_mode="HTML",
        )
        return
    _send_penalties_parts_chunked(message.chat.id, header_lines, player_lines)
    excuse_rows = get_excuse_rows_for_clan(clan_tag)
    if excuse_rows:
        markup = _build_cancel_excuse_markup(excuse_rows, lang)
        label = tr(lang, "❌ Скасувати причину:", "❌ Cancel reason:")
        send_temp_message(message.chat.id, label, 3600, reply_markup=markup)


def _rotation_require_log_chat(message, conf, lang):
    log_id = conf.get("log_chat_id")
    if log_id and int(message.chat.id) != int(log_id):
        bot.reply_to(
            message,
            tr(
                lang,
                "⚠️ Ротація — лише в <b>чаті соруків</b> (лог). Признач: <code>/set_log_chat</code> у потрібному чаті.",
                "⚠️ Rotation works only in the <b>staff log chat</b>. Assign it with <code>/set_log_chat</code>.",
            ),
            parse_mode="HTML",
        )
        return False
    return True


def _run_rotation_async(message, lang, busy_text, report_fn, reply_markup=None):
    busy_id = heavy_command_busy_reply(message, busy_text)

    def _worker():
        try:
            text = report_fn()
            if not text:
                send_temp_message(
                    message.chat.id,
                    clash_official_api_unavailable_data(lang),
                    delay=CHECK_MSG_DELAY,
                    parse_mode="HTML",
                )
                return
            _send_html_text_chunks(
                message.chat.id, text, ROTATION_MSG_DELAY, reply_markup=reply_markup
            )
        except Exception as e:
            logger.exception("rotation failed: %s", e)
            try:
                bot.reply_to(
                    message,
                    tr(lang, "⚠️ Не вдалося зібрати ротацію.", "⚠️ Could not build rotation report."),
                )
            except Exception:
                pass
        finally:
            heavy_command_clear_busy(message.chat.id, busy_id)

    threading.Thread(target=_worker, daemon=True).start()


def _build_rotation_promote_markup(lang):
    """Кнопка під звітом /rotation — список на підвищення до старійшини."""
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "⬆️ Підвищення (старійшина)", "⬆️ Promote (elder)"),
            callback_data="rotation_promote_elder",
        )
    )
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "📝 Приблизний текст ротації", "📝 Draft rotation post"),
            callback_data="rotation_draft_text",
        )
    )
    return markup


@bot.callback_query_handler(func=lambda call: call.data == "rotation_promote_elder")
def callback_rotation_promote_elder(call):
    """Хто за поточний сезон КВ заслужив старійшину (кнопка під /rotation)."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    conf = get_clan_config_by_chat(call.message.chat.id)
    if not conf:
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            tr("uk", "⚠️ Клан для чату не налаштований.", "⚠️ No clan linked to this chat."),
        )
        return
    lang = conf.get("language") or "uk"
    clan_tag = conf.get("tag")
    clan_name = conf.get("name")
    bot.answer_callback_query(
        call.id, tr(lang, "⬆️ Рахую підвищення…", "⬆️ Building promotion list…")
    )

    def _worker():
        try:
            text = format_promote_to_elder_report(clan_tag, clan_name=clan_name, lang=lang)
            if not text:
                send_temp_message(
                    call.message.chat.id,
                    clash_official_api_unavailable_data(lang),
                    delay=CHECK_MSG_DELAY,
                    parse_mode="HTML",
                )
                return
            _send_html_text_chunks(call.message.chat.id, text, ROTATION_MSG_DELAY)
        except Exception as e:
            logger.exception("rotation_promote_elder failed: %s", e)
            try:
                bot.send_message(
                    call.message.chat.id,
                    tr(
                        lang,
                        "⚠️ Не вдалося зібрати список на підвищення.",
                        "⚠️ Could not build the promotion list.",
                    ),
                )
            except Exception:
                pass

    threading.Thread(target=_worker, daemon=True).start()


@bot.callback_query_handler(func=lambda call: call.data == "rotation_draft_text")
def callback_rotation_draft_text(call):
    """Чернетка допису про ротацію: бот дає факти, сорук дописує рішення."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    conf = get_clan_config_by_chat(call.message.chat.id)
    if not conf:
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            tr("uk", "⚠️ Клан для чату не налаштований.", "⚠️ No clan linked to this chat."),
        )
        return
    lang = conf.get("language") or "uk"
    clan_tag = conf.get("tag")
    clan_name = conf.get("name")
    bot.answer_callback_query(
        call.id, tr(lang, "📝 Збираю чернетку…", "📝 Building the draft…")
    )

    def _worker():
        try:
            text = format_rotation_draft_text(clan_tag, clan_name=clan_name, lang=lang)
            if not text:
                send_temp_message(
                    call.message.chat.id,
                    clash_official_api_unavailable_data(lang),
                    delay=CHECK_MSG_DELAY,
                    parse_mode="HTML",
                )
                return
            # Без прев'ю: у рядках гравців є посилання на RoyaleAPI.
            _send_html_text_chunks(
                call.message.chat.id,
                text,
                ROTATION_MSG_DELAY,
                disable_web_page_preview=True,
            )
        except Exception as e:
            logger.exception("rotation_draft_text failed: %s", e)
            try:
                bot.send_message(
                    call.message.chat.id,
                    tr(
                        lang,
                        "⚠️ Не вдалося зібрати чернетку ротації.",
                        "⚠️ Could not build the rotation draft.",
                    ),
                )
            except Exception:
                pass

    threading.Thread(target=_worker, daemon=True).start()


@admin_required
def rotation_cmd(message):
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr("uk", "⚠️ Спочатку налаштуй клан: /set_clan #TAG", "⚠️ Set up the clan first: /set_clan #TAG"),
        )
        return
    lang = conf.get("language") or "uk"
    if not is_module_enabled(conf, "rotation"):
        _reply_module_disabled(message, lang)
        return
    if not _rotation_require_log_chat(message, conf, lang):
        return
    clan_tag = conf.get("tag")
    clan_name = conf.get("name")
    _run_rotation_async(
        message,
        lang,
        tr(
            lang,
            "⏳ Збираю ротацію для цього клану (~15 с)…",
            "⏳ Building rotation for this clan (~15 s)…",
        ),
        lambda: format_clan_rotation_report(clan_tag, clan_name=clan_name, lang=lang),
        reply_markup=_build_rotation_promote_markup(lang),
    )


@admin_required
def alliance_week_cmd(message):
    """Тижневий звіт альянсу за останній завершений тиждень КВ (усі клани з КВ)."""
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr("uk", "⚠️ Спочатку налаштуй клан: /set_clan #TAG", "⚠️ Set up the clan first: /set_clan #TAG"),
        )
        return
    lang = conf.get("language") or "uk"
    _run_rotation_async(
        message,
        lang,
        tr(
            lang,
            "⏳ Збираю тижневий звіт альянсу (~20 с)…",
            "⏳ Building alliance weekly report (~20 s)…",
        ),
        lambda: format_alliance_weekly_report(conf.get("tag"), lang=lang),
    )


@admin_required
def rotation_all_cmd(message):
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr("uk", "⚠️ Спочатку налаштуй клан: /set_clan #TAG", "⚠️ Set up the clan first: /set_clan #TAG"),
        )
        return
    lang = conf.get("language") or "uk"
    if not _rotation_require_log_chat(message, conf, lang):
        return
    _run_rotation_async(
        message,
        lang,
        tr(
            lang,
            "⏳ Збираю ротацію по альянсу (макс. 2↑/2↓, ~25 с)…",
            "⏳ Building alliance rotation (max 2 up/down, ~25 s)…",
        ),
        lambda: format_alliance_rotation_report(conf.get("tag"), lang=lang),
    )


def what_is_this_markup(lang, section="tagged"):
    """
    Кнопка «❓ Що це?» під повідомленням, де бот когось тегає.

    Людину пінгнули, а вона не знає, хто це і чого хоче, — спам чи ні. Кнопка
    веде в гайд на розділ (у групі — лише посилання startapp; «g» = без клану).
    """
    username = _bot_username()
    if not username:
        return None
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(tr(lang, "❓ Що це?", "❓ What is this?"),
                                      url=f"https://t.me/{username}?startapp=g_guide_{section}"))
    return kb


def send_cw_debtor_tag_messages(chat_id, clan_tag_norm):
    """
    Надсилає теги боржників КВ у чат (та сама логіка, що й кнопка «Тегнути гравців»).
    Використовується callback'ом і авто-нагадуванням КВ (якщо увімкнено автотег).
    """
    if not clan_tag_norm:
        return
    lang = get_clan_language_for_chat(chat_id)
    # Якщо в базі мало прив'язаних Telegram-нікнеймів, частина боржників не буде процитована.
    try:
        linked_tg_count = sum(
            1
            for p in (db.get("players") or {}).values()
            if p.get("in_clan")
            and (p.get("clan_tag") == clan_tag_norm)
            and (p.get("tg") or p.get("telegram_user_id"))
        )
    except Exception:
        linked_tg_count = None

    _, tg_list, _, _, _, _, debtor_rows = get_debtors_info(clan_tag=clan_tag_norm)
    if tg_list is None:
        try:
            bot.send_message(chat_id, clash_official_api_unavailable_data(lang), parse_mode="HTML")
        except Exception:
            pass
        return
    if not tg_list:
        try:
            bot.send_message(
                chat_id,
                tr(lang, "✅ Всі з TG зіграли!", "✅ Everyone with TG has played!"),
            )
        except Exception:
            pass
        return

    if linked_tg_count is not None and linked_tg_count < 5:
        warn_text = tr(
            lang,
            (
                "⚠️ Щоб усім гравцям приходили нагадування по КВ, потрібно прив'язати решту гравців у бота.\n"
                "Команда: <code>/link #TAG @username</code> або reply на повідомлення гравця + <code>/link #TAG</code>."
            ),
            (
                "⚠️ For CW reminders to reach everyone, link the rest of the roster.\n"
                "Use <code>/link #TAG @username</code> or reply to the player’s message + <code>/link #TAG</code>."
            ),
        )
        try:
            bot.send_message(chat_id, warn_text, parse_mode='HTML')
        except Exception:
            pass

    # Рядок на людину з назвами її акаунтів — див. `cw_debtor_tag_lines`. Порожньо
    # (старий формат рядків без `tag_in_chat`) — голий перелік, як було.
    lines = cw_debtor_tag_lines(debtor_rows)
    sep = "\n"
    if not lines:
        lines = [html.escape(u if str(u).startswith("@") else f"@{u}") for u in tg_list]
        sep = " "
    # 19.10.2026 (власник, варіант 1): нове нагадування прибирає теги попереднього раунду в цьому чаті — у чаті
    # лишається лише останній, а сповіщення з попереднього вже давно дійшли (видаляти одразу не можна: Telegram
    # прибирає й саме сповіщення).
    _store = db.setdefault("cw_tag_msgs", {})
    for _mid in (_store.get(str(chat_id)) or {}).get("ids") or []:
        try:
            bot.delete_message(chat_id, _mid)
        except Exception:  # noqa: BLE001 — уже видалене руками або старше 48 год
            pass
    _sent_ids = []
    for i in range(0, len(lines), TAG_DEBTORS_CHUNK_SIZE):
        chunk = lines[i:i + TAG_DEBTORS_CHUNK_SIZE]
        last = i + TAG_DEBTORS_CHUNK_SIZE >= len(lines)
        try:
            _m = bot.send_message(
                chat_id,
                tr(
                    lang,
                    "📢 <b>НАГАДУВАННЯ КВ!</b>\n" + sep.join(chunk) + "\n⬇️ Зайдіть в гру!",
                    "📢 <b>CW REMINDER!</b>\n" + sep.join(chunk) + "\n⬇️ Jump into the game!",
                ),
                parse_mode="HTML",
                reply_markup=what_is_this_markup(lang) if last else None,
                # Ніки — посилання на RoyaleAPI: без цього під кожною п'ятіркою картка сторінки.
                disable_web_page_preview=True,
            )
            if getattr(_m, "message_id", None):
                _sent_ids.append(_m.message_id)
        except Exception as e:
            logger.warning(f"tag_debtors send_message failed: {e}")
        time.sleep(1)
    _store[str(chat_id)] = {"ids": _sent_ids, "ts": int(time.time())}
    try:
        save_db(db)
    except Exception:  # noqa: BLE001
        pass


@bot.callback_query_handler(func=lambda call: call.data == "tag_debtors")
def callback_tag_debtors(call):
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    bot.answer_callback_query(call.id, "📢 Тегаю...")
    clan_tag = get_clan_tag_for_chat(call.message.chat.id)
    clan_tag_norm = normalize_tag(clan_tag) if clan_tag else None
    send_cw_debtor_tag_messages(call.message.chat.id, clan_tag_norm)

DEFENSE_GUIDE_HINT = (
    "⚠️ Щоб отримати приклад колод на захист: напиши боту в <b>особисті</b> — "
    "імʼя бота → «Написати» → <code>/start</code>.\n"
    "У ЛС прийде одне повідомлення з текстом гайду захисту човна.\n"
    "Потім у чаті клану знову натисни «Приклад захисту», якщо треба повторити."
)
DEFENSE_GUIDE_HINT_EN = (
    "⚠️ To get the boat-defense deck guide: open a <b>private chat</b> with the bot — "
    "tap the bot → “Message” → <code>/start</code>.\n"
    "You’ll get one PM with the sample defense text.\n"
    "Tap “Defense sample” again in the clan chat if you need a reminder."
)

STAFF_GUIDE_HINT = (
    "⚠️ Щоб отримати гайд для соруків: відкрий <b>особисті</b> з ботом — "
    "імʼя бота → «Написати» → <code>/start</code>.\n"
    "Після /start гайд надійде автоматично."
)
STAFF_GUIDE_HINT_EN = (
    "⚠️ To get the staff (co-lead) guide: open a <b>private chat</b> with the bot — "
    "tap the bot → Message → <code>/start</code>.\n"
    "The guide will be sent right after."
)


def send_full_defense_guide_to_user(chat_id, lang=None):
    """Гайд колод на захист човна в приват (одне повідомлення). lang: uk|en (у ЛС chat_id == user_id)."""
    if lang is None:
        lang = get_private_chat_ui_lang(chat_id)
    deck_text = DEFENSE_GUIDE_TEXT if lang == "uk" else DEFENSE_GUIDE_TEXT_EN
    try:
        bot.send_message(chat_id, deck_text)
    except Exception as e:
        logger.error(f"send_full_defense_guide_to_user (колоди): {e}")
        return False
    return True


def send_staff_soruky_guide_to_user(chat_id, lang=None):
    """Гайд команд і логіки для соруків у приват (одне повідомлення)."""
    if lang is None:
        lang = get_private_chat_ui_lang(chat_id)
    staff_text = SORUKY_COMMANDS_GUIDE_TEXT if lang == "uk" else SORUKY_COMMANDS_GUIDE_TEXT_EN
    try:
        bot.send_message(chat_id, staff_text)
    except Exception as e:
        logger.error(f"send_staff_soruky_guide_to_user: {e}")
        return False
    return True


# Очки за місце в захисті корабля: перший захист дає 59, другий 53 і так далі.
#
# Числа з ГРИ, не з API: офіційний API про захист не віддає нічого взагалі — в
# учасника гонки є лише tag, name, fame, repairPoints, boatAttacks, decksUsed,
# decksUsedToday, і `boatAttacks` це напад, а не захист. Тому таблиця тут
# зашита, і це свідома ціна: гра змінить числа — бот показуватиме старі, поки
# хтось не звірить руками.
#
# Значення дав користувач 07.09.2026. Перевірити їх легко, бо вони не випадкові:
# це п'ятнадцять простих чисел підряд від 59 до 5. Збився порядок або вкралось
# складене число — таблиця зіпсована.
DEFENSE_SLOT_POINTS = (59, 53, 47, 43, 41, 37, 31, 29, 23, 19, 17, 13, 11, 7, 5)

# Скільки людей кличемо на захист — рівно стільки, скільки є оплачуваних місць.
# Виводимо з таблиці, а не пишемо окремо: розійшлися б — останні в списку
# отримали б місце без очок або очки без місця.
DEFENSE_TOP_N = len(DEFENSE_SLOT_POINTS)


def defense_slot_points(idx):
    """Очки за місце `idx` (з одиниці). Поза таблицею — нуль, а не здогадка."""
    return DEFENSE_SLOT_POINTS[idx - 1] if 1 <= idx <= len(DEFENSE_SLOT_POINTS) else 0


def _defense_player_line(idx, p, link=False):
    """
    Рядок гравця в списку захисту: «9. (23) FeRuM — lvl 2127 — @Gravelino».

    Спільний для повного списку і для тегу обраних, щоб номери й формат збігались:
    сорук тикає «9» у меню — і в тегу бачить ту саму дев'ятку.

    Очки в дужках одразу після номера: місце в списку саме по собі нічого не
    каже, а різниця між першим і останнім тут дванадцятикратна (59 проти 5).

    `link` (18.09.2026, так хоче користувач): нік у грі сам є згадкою Telegram за id —
    «1. (59) RespekT — lvl 2322», без «@нік» у кінці. Натиснув — відкрився учасник, а в тегу
    згадка ще й надсилає сповіщення. Немає id (прив'язка лише за ніком) — нік звичайний, а
    «@нік» лишається в кінці: інакше тег до людини не дійшов би зовсім. Так само, коли людина
    заборонила посилання на акаунт (`no_link`, 07.10.2026) — посилання за id тоді не тегає.
    """
    name = escape_player_name_html(p.get("name") or "?")
    handle = p.get("tg_handle") or ""
    if link and p.get("uid") and not p.get("no_link"):
        name = f'<a href="tg://user?id={int(p["uid"])}">{name}</a>'
        handle = ""
    mastery = int(p.get("mastery") or p.get("collection_level") or 0)
    pts = defense_slot_points(idx)
    head = f"{idx}. ({pts}) " if pts else f"{idx}. "
    return f"{head}{name} — lvl {mastery} — {handle}".rstrip(" —")


_PRIVATE_FWD = {}
PRIVATE_FWD_TTL = 24 * 3600


def _private_forwards(uid):
    """
    Чи заборонив гравець посилання на свій акаунт (Telegram → Приватність → Пересилання).
    Тоді нік-посилання tg://user Telegram показує ЗВИЧАЙНИМ текстом і сповіщення не шле (07.10.2026:
    так «Ruslanchik» у тегу захисту не тегнувся). Кеш на добу; збій запиту — вважаємо, що ні.
    """
    hit = _PRIVATE_FWD.get(uid)
    if hit and time.time() - hit[0] < PRIVATE_FWD_TTL:
        return hit[1]
    try:
        val = bool(getattr(bot.get_chat(int(uid)), "has_private_forwards", False))
    except Exception:
        val = False
    _PRIVATE_FWD[uid] = (time.time(), val)
    return val


def _defense_with_uids(players):
    """
    Копії рядків складу з id Telegram (старі залочені списки id ще не мали) і @ніком із бази, якщо
    в складі його немає. `no_link` — посилання за id не спрацює (приватність), тегаємо через @нік.
    """
    out = []
    for p in players or []:
        q = dict(p)
        rec = (db.get("players") or {}).get(q.get("tag") or "") or {}
        if not q.get("uid"):
            q["uid"] = rec.get("telegram_user_id")
        if not q.get("tg_handle") and str(rec.get("tg") or "").startswith("@"):
            q["tg_handle"] = rec["tg"]
        if q.get("uid") and q.get("tg_handle") and _private_forwards(q["uid"]):
            q["no_link"] = True
        out.append(q)
    return out


def _defense_quiet(p):
    """
    Гравець сам попросив не тегати його в чаті про захист (/reminders → «🔇 Не тегати мене
    в чаті») — і приват у нього справді працює. До 27.09.2026 перемикач на екрані захисту
    нічого не робив: тег захисту його не читав, діяв він лише для КВ.
    """
    return dm_pref_skips_chat_tag(p.get("uid"), DM_KIND_DEFENSE)


def _defense_guide_markup(lang):
    """Кнопки під тегом захисту: приклад захисту (гайд) і «Що це?» (розділ гайда бота)."""
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(tr(lang, "🛡 Приклад захисту", "🛡 Defense example"),
                                      callback_data="defense_guide"))
    what = what_is_this_markup(lang)
    if what:
        for row in what.keyboard:
            kb.row(*row)
    return kb


def relock_defense_roster(clan_tag):
    """
    Зафіксувати склад захисту ЗАРАЗ (погоджено 18.09.2026): коли сорук кидає повний список, номери
    мають відповідати саме цьому моменту, а не першому /defense тижня. API мовчить — лишаємо старий.
    """
    tag = normalize_tag(clan_tag)
    fresh = _get_defense_players_for_clan(tag)
    if fresh is None:
        return _get_locked_defense_roster(tag)
    week_key = _cw_training_week_key(tag)
    locks = db.setdefault("defense_lock", {})
    locks[tag] = {"week_key": week_key, "players": fresh, "locked_ts": int(time.time())}
    db["defense_lock"] = locks
    (db.setdefault("defense_pick_state", {})).pop(tag, None)
    save_db(db)
    return fresh, week_key


def post_defense_full(chat_id, clan_tag):
    """
    Повний список захисту «вручну» (/defense, «📋 Показати повний список», застосунок), 18.09.2026:
    склад фіксується в цю мить → список (нік — згадка Telegram) → одразу тег по 5 тими самими
    рядками, під останнім — «Приклад захисту» (гайд у приват, як доти) і «Що це?». Гайд у ЧАТ не
    шлемо — лише кнопкою (так хоче користувач). Розклад — на `_send_defense_message` і своєму
    перемикачі автотегу, щоб не засипати чат щодня.
    """
    relock_defense_roster(clan_tag)
    slot_done, sent = _send_defense_message(chat_id, clan_tag)
    if not sent:
        return slot_done
    send_defense_tag_messages(chat_id, clan_tag)
    return True


def _send_defense_message(chat_id, clan_tag, compact_if_locked=False):
    """
    Формує та надсилає повідомлення зі списком захисту + кнопки:
    - 📢 Тегнути за списком
    - Приклад захисту
    Використовується як для команди /defense, так і для авто-нагадування.
    Повертає (slot_done, should_auto_tag) для планувальника:
    slot_done — слот вважати відпрацьованим; should_auto_tag — надсилати автотег (лише після успішного списку).

    compact_if_locked=True (ручний /defense): якщо повний список цього тижня вже
    друкувався, замість 15 рядків з іменами надсилаємо саме меню відбору — соруки
    тикають номери тих, хто ще не поставив захист, і тег іде лише по них.
    """
    lang = get_clan_language_for_chat(chat_id)
    players, week_key = _get_locked_defense_roster(clan_tag)
    if (
        compact_if_locked
        and players
        and _defense_full_list_already_sent(clan_tag, week_key)
    ):
        try:
            _send_defense_pick_menu(chat_id, clan_tag, players, week_key, lang)
        except Exception as e:
            logger.debug(f"defense pick menu send error to {chat_id}: {e}")
            return (False, False)
        return (True, False)
    if players is None:
        try:
            send_temp_message(
                chat_id,
                clash_official_api_unavailable_data(lang),
                delay=SYS_MSG_DELAY,
                parse_mode="HTML",
            )
        except Exception:
            pass
        return (True, False)
    if not players:
        try:
            send_temp_message(
                chat_id,
                tr(
                    lang,
                    "⚠️ Немає достатньо гравців із прив'язаним username (@user), щоб сформувати список захисту.",
                    "⚠️ Not enough players with linked @username to build the defense list.",
                ),
                delay=SYS_MSG_DELAY,
            )
        except Exception:
            pass
        # Розклад уже відпрацював — не даємо планувальнику безкінечно ретраїти цю ж хвилину.
        return (True, False)

    lines = [
        tr(lang, "🛡 <b>НА ЗАХИСТ!</b>", "🛡 <b>DEFENSE TIME!</b>"),
        tr(
            lang,
            f"🛡 <b>ТОП {DEFENSE_TOP_N} ГРАВЦІВ НА ЗАХИСТ КОРАБЛЯ!</b>",
            f"🛡 <b>TOP {DEFENSE_TOP_N} PLAYERS FOR BOAT DEFENSE!</b>",
        ),
        "",
    ]
    for idx, p in enumerate(_defense_with_uids(players), 1):
        lines.append(_defense_player_line(idx, p, link=True))
    lines.append("")
    lines.append(tr(lang, DEFENSE_GUIDE_HINT, DEFENSE_GUIDE_HINT_EN))

    body = "\n".join(lines)
    markup = types.InlineKeyboardMarkup()
    markup.row(
        types.InlineKeyboardButton(
            tr(lang, "📢 Тегнути за списком", "📢 Tag defense list"),
            callback_data="tag_defense_list",
        ),
        types.InlineKeyboardButton(
            tr(lang, "Приклад захисту", "Defense sample"),
            callback_data="defense_guide",
        ),
    )
    markup.row(
        types.InlineKeyboardButton(
            tr(lang, "✅ Позначити, хто поставив", "✅ Mark who's set"),
            callback_data=f"defpick_open_{normalize_tag(clan_tag)}",
        )
    )
    try:
        if len(body) <= MAX_MESSAGE_LENGTH:
            bot.send_message(chat_id, body, parse_mode="HTML", reply_markup=markup)
            _mark_defense_full_list_sent(clan_tag)
            return (True, True)
        header = "\n".join(lines[:3])
        footer = lines[-1]
        player_lines = lines[3:-2]
        chunks = []
        cur = [header, ""]
        cur_len = len(header) + 2
        for pline in player_lines:
            add = pline + "\n"
            if cur_len + len(add) > MAX_MESSAGE_LENGTH - 80:
                chunks.append("\n".join(cur).rstrip())
                cur = [pline]
                cur_len = len(pline) + 1
            else:
                cur.append(pline)
                cur_len += len(add)
        if cur:
            tail = "\n".join(cur).rstrip()
            if len(tail) + len(footer) + 4 <= MAX_MESSAGE_LENGTH:
                chunks.append(tail + "\n\n" + footer)
            else:
                chunks.append(tail)
                chunks.append(footer)
        for i, chunk in enumerate(chunks):
            bot.send_message(
                chat_id,
                chunk,
                parse_mode="HTML",
                reply_markup=markup if i == 0 else None,
            )
        _mark_defense_full_list_sent(clan_tag)
        return (True, True)
    except Exception as e:
        logger.debug(f"defense message send error to {chat_id}: {e}")
        return (False, False)


def send_defense_tag_messages(chat_id, clan_tag, only_idx=None):
    """
    Надсилає теги топ-15 для захисту (логіка кнопки «Тегнути за списком»).
    Використовується callback'ом і авто-нагадуванням захисту (якщо увімкнено автотег).

    `only_idx` — номери місць (з одиниці), кого саме тегнути. Порожньо або None
    означає всіх. Потрібне застосунку: там сорук ставить галочки навпроти місць
    і тегає лише тих, кого треба. Список беремо ТОЙ САМИЙ залочений, тож номер
    у застосунку означає те саме місце, що в чаті, — інакше «тегни дев'ятого»
    вказувало б на різних людей залежно від того, звідки тиснули.
    """
    lang = get_clan_language_for_chat(chat_id)
    players, _week_key = _get_locked_defense_roster(clan_tag)
    # (місце, гравець): номер місця лишається тим, що в списку, навіть коли тегаємо лише обраних.
    numbered = list(enumerate(_defense_with_uids(players), 1)) if players else []
    if players and only_idx:
        want = {int(i) for i in only_idx if str(i).strip().lstrip("-").isdigit()}
        numbered = [(i, p) for i, p in numbered if i in want]
        players = [p for _i, p in numbered]
    if players is None:
        try:
            bot.send_message(chat_id, clash_official_api_unavailable_data(lang), parse_mode="HTML")
        except Exception:
            pass
        return
    if not players:
        try:
            bot.send_message(
                chat_id,
                tr(lang, "🤷‍♂️ Нікого не знайдено для тега.", "🤷‍♂️ No one to tag."),
            )
        except Exception:
            pass
        return
    # По 5 згадок на повідомлення — щоб Telegram надіслав сповіщення всім. Рядки ті самі, що в
    # списку (18.09.2026): «1. (59) Нік — lvl 2322», нік — згадка за id, тож місце й очки видно одразу.
    seen, lines = set(), []
    for i, p in numbered:
        if p.get("tg_handle") in seen:
            continue
        seen.add(p.get("tg_handle"))
        if _defense_quiet(p):
            continue  # нагадування йому йде в приват, у чаті — як просив, без тегу
        lines.append(_defense_player_line(i, p, link=True))
    if not lines:
        try:
            bot.send_message(chat_id, tr(
                lang,
                "🔕 Тегати в чаті нікого: усі з цього списку отримують нагадування про захист у приват.",
                "🔕 Nobody to tag in chat: everyone on this list gets defense reminders privately.",
            ))
        except Exception:
            pass
        return
    for i in range(0, len(lines), 5):
        chunk = lines[i:i + 5]
        last = i + 5 >= len(lines)
        try:
            bot.send_message(
                chat_id,
                tr(lang, "📢 <b>УВАГА, ЗАХИСТ!</b>\n", "📢 <b>DEFENSE ALERT!</b>\n") + "\n".join(chunk),
                parse_mode="HTML",
                reply_markup=_defense_guide_markup(lang) if last else None,
            )
        except Exception as e:
            logger.warning(f"defense tag send_message failed: {e}")
        if not last:
            # Пауза між повідомленнями, щоб Telegram не різав серію; після останнього — не чекаємо.
            # Була 1 с після КОЖНОГО: /defense «працював» 5.5 с, з них 3 — сон (заміряно 24.11.2026).
            time.sleep(0.35)


def _defense_mastery(tag, member, p_db):
    """
    Мастерство для СОРТУВАННЯ списку захисту — з бази, а не з API.

    Заміряно: `resolve_player_level_for_analytics` для кожного кандидата означає
    окремий запит `players/{tag}`, і на клані це **44 запити за 7.9 секунди**.
    Саме через них команда й думала так довго.

    У базі це число вже лежить: його пише синхронізація складу. Перевірено на
    десяти гравцях — збережене збігається з грою ТОЧНО, різниці нуль. Та й за
    природою мастерство лише зростає й повільно, а нам воно потрібне тільки щоб
    упорядкувати п'ятнадцять місць.

    Немає в базі — тоді питаємо API, як і раніше: краще один повільний виклик,
    ніж людина без місця в списку.
    """
    stored = int((p_db or {}).get("collection_level") or 0)
    if stored > 0:
        return stored
    return resolve_player_level_for_analytics(tag, member_dict=member, p_db=p_db)


def _get_defense_players_for_clan(clan_tag):
    """
    Топ-15 гравців на захист (лише з TG), за мастерством (CL) від більшого до меншого.
    Формат: {"name", "mastery", "collection_level", "tg_handle", ...}.
    None — не вдалося отримати /members; [] — кандидатів немає.
    """
    if not clan_tag:
        return []
    try:
        members_data = api_request("members", clan_tag=clan_tag)
    except Exception:
        members_data = None
    if members_data is None:
        return None
    if not members_data:
        return []

    items = members_data.get("items") or []
    clan_tag_norm = normalize_tag(clan_tag)

    players = []
    for m in items:
        tag = normalize_tag(m.get("tag", ""))
        if not tag:
            continue
        p = db.get("players", {}).get(tag) or {}
        if not p.get("in_clan"):
            continue
        p_clan = p.get("clan_tag")
        if p_clan and normalize_tag(p_clan) != clan_tag_norm:
            continue
        tg_raw = p.get("tg")
        if not tg_raw:
            continue
        m_tg = re.search(r'@([a-zA-Z0-9_]+)', str(tg_raw))
        tg_clean = m_tg.group(1) if m_tg else str(tg_raw).strip().lstrip("@").split()[0].rstrip("(")
        if not tg_clean:
            continue
        name = m.get("name") or p.get("name") or tag
        mastery = _defense_mastery(tag, m, p)
        players.append(
            {
                "tag": tag,
                "name": name,
                "mastery": mastery,
                "collection_level": mastery,
                "tg_handle": f"@{tg_clean}",
                # Для посилання з ніка на Telegram учасника (працює й після зміни @ніка).
                "uid": p.get("telegram_user_id"),
            }
        )

    players.sort(key=lambda x: (-int(x["mastery"] or 0), x["name"].lower()))
    return players[:DEFENSE_TOP_N]


def _cw_training_week_key(clan_tag):
    """
    Ключ поточного тренувального тижня (season_id_sectionIndex) — той самий, що й для
    трекера колод КВ. Незмінний увесь тиждень (тренування + бойові дні), тому годиться,
    щоб «залочити» топ-15 на захист рівно на один тиждень.
    """
    try:
        _, _, _, season_id, section_index, _, _ = get_cw_race_stats_data(clan_tag=clan_tag)
    except Exception:
        season_id, section_index = None, None
    return _cw_race_tracker_key(season_id, section_index)


def _get_locked_defense_roster(clan_tag):
    """
    Топ-15 на захист, залочені на поточний тренувальний тиждень: перший виклик /defense
    цього тижня фіксує список у db, наступні виклики повертають той самий склад навіть
    якщо CL когось змінився. Повертає (roster, week_key) або (None/[], week_key).
    """
    tag = normalize_tag(clan_tag)
    if not tag:
        return [], None
    week_key = _cw_training_week_key(tag)
    locks = db.setdefault("defense_lock", {})
    rec = locks.get(tag)
    # Ключ тижня рахується з seasonId, який API інколи не віддає ("unk_0" замість "135_0").
    # Пряме порівняння через це скидало лок посеред тижня і склад топ-15 «оживав».
    if (
        rec
        and rec.get("players") is not None
        and _cw_race_keys_match(rec.get("week_key"), week_key, rec.get("locked_ts"))
    ):
        if str(rec.get("week_key") or "").startswith("unk_") and not week_key.startswith("unk_"):
            rec["week_key"] = week_key
            db["defense_lock"] = locks
            save_db(db)
        return rec["players"], rec.get("week_key") or week_key

    players = _get_defense_players_for_clan(tag)
    if players is None:
        return None, week_key
    locks[tag] = {
        "week_key": week_key,
        "players": players,
        "locked_ts": int(time.time()),
    }
    db["defense_lock"] = locks
    # Новий тиждень — скидаємо будь-яке попереднє позначення "хто поставив".
    picks = db.setdefault("defense_pick_state", {})
    picks.pop(tag, None)
    db["defense_pick_state"] = picks
    save_db(db)
    return players, week_key


def _defense_full_list_already_sent(clan_tag, week_key):
    """Чи повний список захисту вже друкувався в чат цього тижня."""
    rec = (db.get("defense_lock") or {}).get(normalize_tag(clan_tag)) or {}
    if not rec.get("full_sent_ts"):
        return False
    return _cw_race_keys_match(rec.get("week_key"), week_key, rec.get("locked_ts"))


def _mark_defense_full_list_sent(clan_tag):
    """Запам'ятовує, що повний список цього тижня вже надсилали (далі — компактне меню)."""
    tag = normalize_tag(clan_tag)
    locks = db.setdefault("defense_lock", {})
    rec = locks.get(tag)
    if not rec:
        return
    rec["full_sent_ts"] = int(time.time())
    db["defense_lock"] = locks
    save_db(db)


@admin_required
def defense_cmd(message):
    """
    Авто-список захисту:
    - бере поточний клан чату,
    - тягне склад клану з API,
    - обирає топ-15 гравців із прив'язаним TG за мастерством (CL),
    - формує список для захисту та кнопки для тега й гайда.
    """
    lang = get_clan_language_for_chat(message.chat.id)
    clan_tag = get_clan_tag_for_chat(message.chat.id)
    if not clan_tag:
        send_temp_message(
            message.chat.id,
            tr(
                lang,
                "⚠️ Спочатку налаштуй клан для цього чату: <code>/set_clan #TAG</code>",
                "⚠️ Link a clan to this chat first: <code>/set_clan #TAG</code>",
            ),
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )
        return
    conf = get_clan_config_by_chat(message.chat.id) or {}
    if not is_module_enabled(conf, "boat_defense"):
        _reply_module_disabled(message, lang)
        return

    # Повторний /defense цього тижня — одразу меню відбору, без 15 рядків з іменами.
    players, week_key = _get_locked_defense_roster(clan_tag)
    if players and _defense_full_list_already_sent(clan_tag, week_key):
        _send_defense_message(message.chat.id, clan_tag, compact_if_locked=True)
        return
    post_defense_full(message.chat.id, clan_tag)

@bot.callback_query_handler(func=lambda call: call.data == "defense_guide")
def callback_defense_guide(call):
    """Кнопка «Приклад захисту» — кожен може натиснути; гайд тільки в особисті (ЛС)."""
    _lg = get_clan_language_for_chat(call.message.chat.id)
    _pm = get_private_chat_ui_lang(
        call.from_user.id,
        getattr(call.from_user, "language_code", None),
    )
    bot.answer_callback_query(
        call.id,
        tr(_pm, "📩 Надсилаю гайд у приват...", "📩 Sending guide in private..."),
    )
    if send_full_defense_guide_to_user(call.from_user.id, lang=_pm):
        return
    # Не вдалося надіслати в ЛС (немає діалогу з ботом) — pending + підказка в чаті
    try:
        pending = db.get("pending_defense_guide") or {}
        pending[str(call.from_user.id)] = int(time.time())
        db["pending_defense_guide"] = pending
        save_db(db)
    except Exception as e:
        logger.error(f"pending_defense_guide save error: {e}")
    try:
        bot.send_message(
            call.message.chat.id,
            tr(_lg, DEFENSE_GUIDE_HINT, DEFENSE_GUIDE_HINT_EN),
            reply_to_message_id=call.message.message_id,
            parse_mode="HTML",
        )
    except Exception:
        pass

@bot.callback_query_handler(func=lambda call: call.data == "tag_defense_list")
def callback_tag_defense_list(call):
    if not is_admin(call.from_user.id, call.message.chat.id):
        return
    bot.answer_callback_query(call.id, "📢 Тегаю...")
    clan_tag = get_clan_tag_for_chat(call.message.chat.id)
    send_defense_tag_messages(call.message.chat.id, clan_tag)


DEFPICK_NAME_MAXLEN = 14


def _defpick_state(clan_tag, week_key):
    """Стан позначок «хто НЕ поставив» для цього клану/тижня. Скидається при зміні тижня."""
    picks = db.setdefault("defense_pick_state", {})
    rec = picks.get(clan_tag)
    if not rec or not _cw_race_keys_match(
        rec.get("week_key"), week_key, rec.get("created_ts")
    ):
        rec = {"week_key": week_key, "selected": [], "created_ts": int(time.time())}
        picks[clan_tag] = rec
        db["defense_pick_state"] = picks
        save_db(db)
    return rec


def _build_defpick_markup(clan_tag, roster, selected_idx, lang="uk", with_full_list=False):
    markup = types.InlineKeyboardMarkup()
    row = []
    for idx, p in enumerate(roster, 1):
        short = p["name"][:DEFPICK_NAME_MAXLEN]
        mark = "✅ " if idx in selected_idx else ""
        row.append(
            types.InlineKeyboardButton(
                f"{mark}{idx}. {short}",
                callback_data=f"defpick_t_{clan_tag}_{idx}",
            )
        )
        if len(row) == 3:
            markup.row(*row)
            row = []
    if row:
        markup.row(*row)
    markup.row(styled(
        types.InlineKeyboardButton(
            tr(lang, f"📢 Відправити ({len(selected_idx)})", f"📢 Send ({len(selected_idx)})"),
            callback_data=f"defpick_send_{clan_tag}",
        ), PRIMARY))
    if with_full_list:
        markup.row(
            types.InlineKeyboardButton(
                tr(lang, "📋 Показати повний список", "📋 Show full list"),
                callback_data=f"deffull_{clan_tag}",
            )
        )
    return markup


def _send_defense_pick_menu(chat_id, clan_tag, roster, week_key, lang, with_full_list=True):
    """Компактне меню «хто НЕ поставив захист»: кнопки 1–15 + «Відправити»."""
    state = _defpick_state(normalize_tag(clan_tag), week_key)
    selected = set(state.get("selected") or [])
    text = tr(
        lang,
        "🛡 <b>Хто НЕ поставив захист цього тижня?</b>\n"
        "Склад топ-15 уже зафіксовано на цей тиждень КВ — номери ті самі, що й у списку.\n"
        "Натисни на гравця, щоб додати його в тег. Повторний натиск — прибрати.\n"
        "Коли готово — «📢 Відправити».",
        "🛡 <b>Who has NOT set up defense this week?</b>\n"
        "The top-15 is locked for this war week — the numbers match the posted list.\n"
        "Tap a player to add them to the tag. Tap again to remove.\n"
        "When ready — «📢 Send».",
    )
    bot.send_message(
        chat_id,
        text,
        parse_mode="HTML",
        reply_markup=_build_defpick_markup(
            normalize_tag(clan_tag), roster, selected, lang, with_full_list=with_full_list
        ),
    )


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("defpick_open_"))
def callback_defpick_open(call):
    """«✅ Позначити, хто поставив» — відкриває меню 1-15 для ручного відбору, кого тегати."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        _answer_callback_query_safe(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    lang = get_clan_language_for_chat(call.message.chat.id)
    clan_tag = normalize_tag((call.data or "").removeprefix("defpick_open_"))
    roster, week_key = _get_locked_defense_roster(clan_tag)
    if not roster:
        bot.answer_callback_query(
            call.id,
            tr(lang, "⚠️ Список захисту порожній.", "⚠️ Defense list is empty."),
            show_alert=True,
        )
        return
    bot.answer_callback_query(call.id)
    # Меню відкрито з-під уже надрукованого списку — дублювати його кнопкою не треба.
    _send_defense_pick_menu(
        call.message.chat.id, clan_tag, roster, week_key, lang, with_full_list=False
    )


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("deffull_"))
def callback_defense_show_full(call):
    """«📋 Показати повний список» — друкує залочений топ-15 повністю, коли він таки потрібен."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        _answer_callback_query_safe(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    clan_tag = normalize_tag((call.data or "").removeprefix("deffull_"))
    _answer_callback_query_safe(call.id)
    post_defense_full(call.message.chat.id, clan_tag)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("defpick_t_"))
def callback_defpick_toggle(call):
    """Тап по гравцю в меню відбору — тоглить його в/зі списку тегу."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        _answer_callback_query_safe(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    rest = (call.data or "").removeprefix("defpick_t_")
    clan_tag_raw, _, idx_raw = rest.rpartition("_")
    clan_tag = normalize_tag(clan_tag_raw)
    try:
        idx = int(idx_raw)
    except ValueError:
        _answer_callback_query_safe(call.id)
        return

    lang = get_clan_language_for_chat(call.message.chat.id)
    roster, week_key = _get_locked_defense_roster(clan_tag)
    if not roster or idx < 1 or idx > len(roster):
        bot.answer_callback_query(
            call.id,
            tr(lang, "⚠️ Список застарів — відкрий меню знову.", "⚠️ List is stale — reopen the menu."),
            show_alert=True,
        )
        return

    state = _defpick_state(clan_tag, week_key)
    selected = set(state.get("selected") or [])
    if idx in selected:
        selected.discard(idx)
    else:
        selected.add(idx)
    state["selected"] = sorted(selected)
    picks = db.get("defense_pick_state") or {}
    picks[clan_tag] = state
    db["defense_pick_state"] = picks
    save_db(db)

    bot.answer_callback_query(call.id)
    try:
        bot.edit_message_reply_markup(
            call.message.chat.id,
            call.message.message_id,
            reply_markup=_build_defpick_markup(clan_tag, roster, selected, lang),
        )
    except Exception:
        pass


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("defpick_send_"))
def callback_defpick_send(call):
    """«📢 Відправити» — тегає лише тих, кого відмітили в меню відбору."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        _answer_callback_query_safe(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    lang = get_clan_language_for_chat(call.message.chat.id)
    clan_tag = normalize_tag((call.data or "").removeprefix("defpick_send_"))
    roster, week_key = _get_locked_defense_roster(clan_tag)
    if not roster:
        _answer_callback_query_safe(call.id)
        return

    state = _defpick_state(clan_tag, week_key)
    selected_idx = sorted(set(state.get("selected") or []))
    if not selected_idx:
        bot.answer_callback_query(
            call.id,
            tr(lang, "⚠️ Нікого не обрано.", "⚠️ No one selected."),
            show_alert=True,
        )
        return

    # Тегаємо тими самими рядками, що й у списку — з номером, ніком і рівнем.
    # Самі лише @нікнейми не давали зрозуміти, кого саме позначили.
    roster_u = _defense_with_uids(roster)
    picked = [i for i in selected_idx if 1 <= i <= len(roster_u)]
    # Хто сам попросив не тегати його в чаті — не тегаємо й за галочкою: нагадування йому
    # приходить у приват. Сорук бачить, скількох це стосується, у підсумку нижче.
    quiet = [i for i in picked if _defense_quiet(roster_u[i - 1])]
    lines = [_defense_player_line(i, roster_u[i - 1], link=True) for i in picked if i not in quiet]
    if not lines:
        bot.answer_callback_query(call.id, tr(
            lang,
            "🔕 Усі обрані просили нагадувати їм лише в приват — у чаті тегати нікого.",
            "🔕 Everyone selected asked for private reminders only — nobody to tag in chat.",
        ), show_alert=True)
        return
    bot.answer_callback_query(call.id, tr(lang, "📢 Тегаю...", "📢 Tagging..."))
    header = tr(
        lang,
        "📢 <b>ЩЕ НЕ ПОСТАВИЛИ ЗАХИСТ!</b>",
        "📢 <b>STILL HAVEN'T SET DEFENSE!</b>",
    )
    # По 5 згадок на повідомлення — щоб Telegram надіслав сповіщення всім.
    for i in range(0, len(lines), 5):
        chunk = lines[i:i + 5]
        try:
            bot.send_message(
                call.message.chat.id,
                header + "\n" + "\n".join(chunk),
                parse_mode="HTML",
                reply_markup=_defense_guide_markup(lang) if i + 5 >= len(lines) else None,
            )
        except Exception as e:
            logger.warning(f"defense pick send_message failed: {e}")
        time.sleep(1)

    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
        bot.edit_message_text(
            tr(
                lang,
                f"✅ Тег надіслано ({len(lines)})."
                + (f"\n🔕 Ще {len(quiet)} — лише в приват, як вони самі просили." if quiet else ""),
                f"✅ Tag sent ({len(lines)})."
                + (f"\n🔕 {len(quiet)} more — private only, as they asked." if quiet else ""),
            ),
            call.message.chat.id,
            call.message.message_id,
            parse_mode="HTML",
        )
    except Exception:
        pass

@bot.callback_query_handler(func=lambda call: call.data == "cw_stats_last_week")
def callback_cw_stats_last_week(call):
    """Показати результат минулого тижня гонки картинкою (як /cw_stats), fallback — текст."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    bot.answer_callback_query(call.id, "📊 Завантажую минулий тиждень...")
    try:
        bot.send_chat_action(call.message.chat.id, "upload_photo")
    except Exception:
        pass
    conf = get_clan_config_by_chat(call.message.chat.id)
    clan_tag = conf.get("tag") if conf else CLAN_TAG
    clan_name = conf.get("name") if conf else f"#{clan_tag}"
    conf_notify = conf if (conf and conf.get("log_chat_id")) else None
    try:
        pack = _fetch_last_week_cw_rows(clan_tag)
        if not pack:
            if conf_notify:
                notify_cw_stats_failure(conf_notify, "last_week_no_api")
            bot.send_message(call.message.chat.id, "⚠️ Не вдалося отримати дані минулого тижня.")
            return
        rows, season_id, section, is_colosseum_week = pack
        if not rows:
            if conf_notify:
                notify_cw_stats_failure(conf_notify, "last_week_no_data")
            bot.send_message(call.message.chat.id, "⚠️ Не вдалося отримати дані минулого тижня.")
            return
        week_num = int(section) + 1
        sid = season_id if season_id is not None else "?"
        max_dw = 800 if is_colosseum_week else 200
        if is_colosseum_week:
            title_override = (
                f"МИНУЛИЙ ТИЖДЕНЬ КОЛІЗЕЮ  |  КОЛОДИ: до {max_dw} за тиждень  |  "
                f"сезон {sid}, тиждень сезону {week_num}"
            )
        else:
            title_override = (
                f"МИНУЛИЙ ТИЖДЕНЬ (РІЧКА)  |  КОЛОДИ: останній бойовий день (до {max_dw})  |  "
                f"сезон {sid}, тиждень сезону {week_num}  |  середнє — за всі 4 дні"
            )
        ctx_note = _cw_last_week_context_note_html(
            clan_tag,
            log_season=season_id,
            log_section=section,
            log_is_colosseum=bool(is_colosseum_week),
        )
        img = create_cw_stats_image(
            rows,
            max_decks_week=max_dw,
            is_completed_week=True,
            title_override=title_override,
            is_colosseum_week=bool(is_colosseum_week),
            medals_show_fame_product=not bool(is_colosseum_week),
            focus_tag=clan_tag,
        )
        if img:
            markup = types.InlineKeyboardMarkup()
            markup.add(
                types.InlineKeyboardButton(
                    "⚠️ Хто пропустив колоди",
                    callback_data="cw_misses_last_week",
                )
            )
            caption = (
                f"📊 <b>Минулий тиждень гонки</b>\n"
                f"{format_clan_line_html(clan_name, clan_tag)}\n"
                f"{format_clan_db_last_persist_line_html(get_clan_config_by_chat(call.message.chat.id) or conf)}\n"
                f"Сезон: <b>{html.escape(str(sid))}</b>, тиждень сезону: <b>{week_num}</b>"
                f" ({'колізей' if is_colosseum_week else 'річкова гонка'})"
            )
            # Слава по днях і середнє за день — з наших знімків (clan_bot/race_overview.py).
            try:
                from .race_overview import days_summary_line
                from .river_race import river_race_season_id_key

                _days = days_summary_line(
                    clan_tag, f"{river_race_season_id_key(season_id) or 'unk'}_{int(section)}",
                    lang=(conf or {}).get("language") or "uk")
                if _days:
                    caption += f"\n{_days}"
            except Exception as e:
                logger.debug("last week days line: %s", e)
            if ctx_note:
                caption += f"\n\n{ctx_note}"
            # Фото з таблицею лишається в чаті назавжди (не тимчасове повідомлення).
            bot.send_photo(
                call.message.chat.id,
                img,
                caption=caption,
                parse_mode="HTML",
                reply_markup=markup,
            )
            return
        text = get_last_week_cw_stats_text_for_clan(clan_tag)
        if text:
            send_temp_message(call.message.chat.id, text, CW_STATS_MSG_DELAY, parse_mode="HTML")
        else:
            if conf_notify:
                notify_cw_stats_failure(conf_notify, "last_week_no_render")
            bot.send_message(call.message.chat.id, "⚠️ Не вдалося отримати дані минулого тижня.")
    except Exception as e:
        logger.exception("callback_cw_stats_last_week: %s", e)
        if conf_notify:
            try:
                tb = traceback.format_exc()[-3500:]
                notify_cw_stats_failure(
                    conf_notify,
                    "last_week_exception",
                    f"{type(e).__name__}: {e}\n\n{tb}",
                )
            except Exception:
                pass
        try:
            bot.send_message(
                call.message.chat.id,
                "⚠️ Помилка при завантаженні минулого тижня. Якщо налаштовано лог-чат — соруків сповіщено.",
            )
        except Exception:
            pass


@bot.callback_query_handler(func=lambda call: call.data == "cw_stats_3week_avg")
def callback_cw_stats_3week_avg(call):
    """Середнє слави/колоду за останні 3 тижні — окремо гонка/колізей, для кожного клану поточної групи."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    bot.answer_callback_query(call.id, "📈 Рахую середнє за 3 тижні...")
    try:
        bot.send_chat_action(call.message.chat.id, "upload_photo")
    except Exception:
        pass
    conf = get_clan_config_by_chat(call.message.chat.id)
    clan_tag = conf.get("tag") if conf else CLAN_TAG
    try:
        result = get_cw_race_stats_data(clan_tag=clan_tag)
        if not result or not result[0]:
            bot.send_message(call.message.chat.id, "⚠️ Не вдалося отримати список кланів поточної гонки.")
            return
        group_rows = result[0]
        rows = []
        for grow in group_rows[:5]:
            gtag = grow.get("tag")
            gname = grow.get("name") or gtag
            avg_data = get_cw_stats_3week_rolling_avg(gtag) or {}
            rows.append({"name": gname, "tag": gtag, **avg_data})
        img = create_cw_3week_avg_image(rows)
        if not img:
            bot.send_message(call.message.chat.id, "⚠️ Не вдалося згенерувати картинку середнього за 3 тижні.")
            return
        caption = (
            "📈 <b>Середнє за останні 3 тижні — гонка / колізей</b>\n"
            f"{format_clan_line_html(conf.get('name') if conf else clan_tag, clan_tag)}"
        )
        bot.send_photo(call.message.chat.id, img, caption=caption, parse_mode="HTML")
    except Exception as e:
        logger.exception("callback_cw_stats_3week_avg: %s", e)
        try:
            bot.send_message(call.message.chat.id, "⚠️ Помилка при підрахунку середнього за 3 тижні.")
        except Exception:
            pass


def _send_html_text_chunks(chat_id, text, delay, reply_markup=None, disable_web_page_preview=False):
    """
    Розбиває довгий HTML-текст на кілька повідомлень з авто-видаленням через delay сек.
    reply_markup чіпляється лише до ОСТАННЬОГО шматка — інакше та сама кнопка
    дублюється під кожним повідомленням довгого звіту.
    """
    if len(text) <= MAX_MESSAGE_LENGTH:
        send_temp_message(
            chat_id,
            text,
            delay,
            parse_mode="HTML",
            reply_markup=reply_markup,
            disable_web_page_preview=disable_web_page_preview,
        )
        return
    parts = []
    cur = []
    cur_len = 0
    for line in text.split("\n"):
        add = line + "\n"
        if cur_len + len(add) > MAX_MESSAGE_LENGTH - 50:
            parts.append("\n".join(cur))
            cur = [line]
            cur_len = len(line) + 1
        else:
            cur.append(line)
            cur_len += len(add)
    if cur:
        parts.append("\n".join(cur))
    for i, chunk in enumerate(parts):
        send_temp_message(
            chat_id,
            chunk,
            delay,
            parse_mode="HTML",
            reply_markup=reply_markup if i == len(parts) - 1 else None,
            disable_web_page_preview=disable_web_page_preview,
        )


def _send_cw_misses_text_chunks(chat_id, text):
    """Розбиває довгий HTML-текст пропусків колод на кілька повідомлень."""
    _send_html_text_chunks(chat_id, text, CW_STATS_MSG_DELAY)


PENALTIES_CHUNK_SIZE = 25


def _send_penalties_parts_chunked(chat_id, header_lines, player_lines, delay=CW_STATS_MSG_DELAY, chunk_size=PENALTIES_CHUNK_SIZE):
    """
    Надсилає вже побудований звіт штрафників логічними блоками по chunk_size
    гравців (а не за довжиною символів, як _send_html_text_chunks) — розбиття
    завжди на рівних, зрозумілих межах.
    """
    if not player_lines:
        if header_lines:
            send_temp_message(chat_id, "\n".join(header_lines), delay, parse_mode="HTML")
        return

    total_pages = (len(player_lines) + chunk_size - 1) // chunk_size
    for page in range(total_pages):
        chunk = player_lines[page * chunk_size : (page + 1) * chunk_size]
        page_header = list(header_lines)
        if total_pages > 1 and page_header:
            page_header[0] = page_header[0] + f" · {page + 1}/{total_pages}"
        send_temp_message(chat_id, "\n".join(page_header + chunk), delay, parse_mode="HTML")


@bot.callback_query_handler(func=lambda call: call.data == "cw_penalties")
def callback_cw_penalties(call):
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    conf = get_clan_config_by_chat(call.message.chat.id)
    if not conf:
        bot.send_message(
            call.message.chat.id,
            tr("uk", "⚠️ Клан для чату не налаштований.", "⚠️ No clan linked to this chat."),
        )
        return
    lang = conf.get("language") or "uk"
    clan_tag = conf.get("tag")
    header_lines, player_lines = build_cw_penalties_parts(clan_tag, lang)
    if not header_lines and not player_lines:
        bot.send_message(
            call.message.chat.id,
            clash_official_api_unavailable_data(lang),
            parse_mode="HTML",
        )
        return
    _send_penalties_parts_chunked(call.message.chat.id, header_lines, player_lines)
    excuse_rows = get_excuse_rows_for_clan(clan_tag)
    if excuse_rows:
        markup = _build_cancel_excuse_markup(excuse_rows, lang)
        label = tr(lang, "❌ Скасувати причину:", "❌ Cancel reason:")
        send_temp_message(call.message.chat.id, label, 3600, reply_markup=markup)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("cancel_excuse_"))
def callback_cancel_excuse(call):
    """Адмін скасовує причину гравця зі списку /штрафники або /penalties."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return

    raw_tag = (call.data or "").removeprefix("cancel_excuse_")
    tag = normalize_tag(raw_tag)
    if not tag:
        _answer_callback_query_safe(call.id)
        return

    conf = get_clan_config_by_chat(call.message.chat.id)
    lang = (conf.get("language") if conf else None) or "uk"
    clan_tag = conf.get("tag") if conf else None

    p_db = (db.get("players") or {}).get(tag) or {}
    name = escape_player_name_html(p_db.get("name") or f"#{tag}")

    removed = clear_cw_excuse(tag)
    if not removed:
        bot.answer_callback_query(
            call.id,
            tr(lang, "ℹ️ Причину вже скасовано або не знайдено.", "ℹ️ Reason already cleared or not found."),
            show_alert=True,
        )
        return

    bot.answer_callback_query(
        call.id,
        tr(lang, f"✅ Причину {name} скасовано", f"✅ Reason for {name} cleared"),
    )

    # Оновлюємо клавіатуру: видаляємо кнопку цього гравця
    excuse_rows = get_excuse_rows_for_clan(clan_tag) if clan_tag else []
    try:
        if excuse_rows:
            new_markup = _build_cancel_excuse_markup(excuse_rows, lang)
            bot.edit_message_reply_markup(
                call.message.chat.id,
                call.message.message_id,
                reply_markup=new_markup,
            )
        else:
            bot.edit_message_text(
                tr(lang, "✅ Усі причини скасовано.", "✅ All reasons cleared."),
                call.message.chat.id,
                call.message.message_id,
            )
    except Exception:
        pass


@bot.callback_query_handler(func=lambda call: call.data == "cw_misses_last_week")
def callback_cw_misses_last_week(call):
    """Під картинкою «минулий тиждень»: хто не відіграв усі колоди за той тиждень (riverracelog). Не залежить від тренувальних днів."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    conf = get_clan_config_by_chat(call.message.chat.id)
    if not conf:
        bot.send_message(
            call.message.chat.id,
            tr("uk", "⚠️ Клан для чату не налаштований.", "⚠️ No clan linked to this chat."),
        )
        return
    lang = conf.get("language") or "uk"
    clan_tag = conf.get("tag")
    text, missed = collect_missed_tags(format_cw_last_week_misses_report, clan_tag)
    if not text:
        bot.send_message(
            call.message.chat.id,
            tr(
                lang,
                "⚠️ Не вдалося отримати лог минулого тижня з API (riverracelog).",
                "⚠️ Could not load last week's log from the API (riverracelog).",
            ),
            parse_mode="HTML",
        )
        return
    _send_html_text_chunks(call.message.chat.id, text, CW_STATS_MSG_DELAY,
                           reply_markup=_miss_tag_markup(missed, "lw", lang))


@bot.callback_query_handler(func=lambda call: call.data == "cw_misses")
def callback_cw_misses(call):
    """Кнопка з /cw_stats: пропуски колод за минулі дні тижня + сьогодні (зі знімків та API)."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    conf = get_clan_config_by_chat(call.message.chat.id)
    if not conf:
        bot.send_message(
            call.message.chat.id,
            tr("uk", "⚠️ Клан для чату не налаштований.", "⚠️ No clan linked to this chat."),
        )
        return
    lang = conf.get("language") or "uk"
    clan_tag = conf.get("tag")
    try:
        _, _, is_training_api, _, _, _, is_colosseum_week = get_cw_race_stats_data(clan_tag=clan_tag)
    except Exception:
        is_training_api = False
        is_colosseum_week = False
    is_training = is_cw_training_effective(is_training_api, is_colosseum_week, conf)
    if is_training:
        bot.send_message(
            call.message.chat.id,
            tr(
                lang,
                "🗓️ Зараз тренувальні дні — пропуски по днях гонки недоступні.",
                "🗓️ Training days — per-day miss report is not available.",
            ),
            parse_mode="HTML",
        )
        return
    text, missed = collect_missed_tags(format_cw_week_misses_report, clan_tag)
    if not text:
        bot.send_message(
            call.message.chat.id,
            clash_official_api_unavailable_data(lang),
            parse_mode="HTML",
        )
        return
    _send_html_text_chunks(call.message.chat.id, text, CW_STATS_MSG_DELAY,
                           reply_markup=_miss_tag_markup(missed, "cur", lang))


def _miss_tag_markup(tags, which, lang):
    """Кнопка «📣 Тегнути всіх (N)» під останнім повідомленням звіту пропусків. Нікого — без кнопки."""
    if not tags:
        return None
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(tr(lang, f"📣 Тегнути всіх ({len(tags)})", f"📣 Tag everyone ({len(tags)})"),
                                      callback_data=f"cw_miss_tag:{which}"))
    return kb


def tag_players_by7(chat_id, tags, lang, title):
    """
    Тегнути гравців за тегами — та сама логіка, що скликання /all: по ALL_MEMBERS_CHUNK_SIZE (7) емодзі-згадок
    в одному повідомленні, згадка за Telegram-id. Людину з кількома акаунтами — ОДИН раз (прохання
    користувача 30.09.2026). Без id, але з @юзернеймом — окремим рядком «@нік». Повертає, скільки згадано.
    """
    players = db.get("players") or {}
    users, seen, text_only = [], set(), []
    for tag in sorted(tags or ()):
        p = players.get(normalize_tag(tag)) or {}
        uid = p.get("telegram_user_id")
        try:
            uid = int(uid) if uid is not None else None
        except (TypeError, ValueError):
            uid = None
        if not uid:
            uid = _user_id_from_linked_tg_field(p.get("tg"))
        if not uid:
            uname = str(p.get("tg") or "").strip().lstrip("@")
            if uname and uname.lower() not in {u.lower() for u in text_only}:
                text_only.append(uname)
            continue
        if uid in seen:
            continue
        try:
            member = bot.get_chat_member(chat_id, uid)
        except Exception:  # noqa: BLE001 — не в чаті або Telegram не відповів
            continue
        if member.status in ("left", "kicked") or member.user.id in seen:
            continue
        seen.add(member.user.id)
        users.append(member.user)
    total = (len(users) + ALL_MEMBERS_CHUNK_SIZE - 1) // ALL_MEMBERS_CHUNK_SIZE
    for ci in range(total):
        chunk = users[ci * ALL_MEMBERS_CHUNK_SIZE:(ci + 1) * ALL_MEMBERS_CHUNK_SIZE]
        part = f" ({ci + 1}/{total})" if total > 1 else ""
        text, entities = build_summon_text_with_mention_entities(
            chunk, f"{title}{part}\n\n", "", emoji_index_start=ci * ALL_MEMBERS_CHUNK_SIZE)
        bot.send_message(chat_id, text, entities=entities)
    if text_only:
        bot.send_message(chat_id, (title if not users else "") + ("\n\n" if not users else "")
                         + " ".join("@" + u for u in text_only))
    return len(users) + len(text_only)


@bot.callback_query_handler(func=lambda call: str(call.data or "").startswith("cw_miss_tag:"))
def callback_cw_miss_tag(call):
    """«📣 Тегнути всіх» під звітом пропусків: список рахуємо заново, тегаємо по 7, кнопку прибираємо."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    conf = get_clan_config_by_chat(call.message.chat.id)
    if not conf:
        bot.answer_callback_query(call.id)
        return
    lang = conf.get("language") or "uk"
    last_week = call.data.endswith(":lw")
    fn = format_cw_last_week_misses_report if last_week else format_cw_week_misses_report
    _text, missed = collect_missed_tags(fn, conf.get("tag"))
    if not missed:
        bot.answer_callback_query(call.id, tr(lang, "Нікого тегати — усі з причиною або без пропусків.",
                                              "Nobody to tag."), show_alert=True)
        return
    bot.answer_callback_query(call.id)
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception as e:  # noqa: BLE001
        logger.debug("cw_miss_tag: кнопку не прибрано: %s", e)
    # Текст — від користувача (30.09.2026): не просто тег, а прохання пояснити пропуск.
    title = tr(lang, "⚠️ Шановні гравці, напишіть причину, чому ви пропустили колоди КВ!",
               "⚠️ Dear players, please write why you missed your war decks!")
    n = tag_players_by7(call.message.chat.id, missed, lang, title)
    logger.info("cw_miss_tag: чат %s — тегнуто %s (%s)", call.message.chat.id, n, "lw" if last_week else "cur")


@bot.callback_query_handler(func=lambda call: call.data and call.data.startswith("owner_clan_") and not call.data.startswith("owner_clan_del_"))
def callback_owner_clan(call):
    """Детальна інформація про клан для /owner_clans (тільки OWNER_ID)."""
    if not is_bot_owner(call.from_user.id):
        bot.answer_callback_query(call.id)
        return

    tag = normalize_tag(call.data.replace("owner_clan_", "", 1))
    clans = db.get("clans", {}) or {}
    conf = clans.get(tag)
    if not conf:
        bot.answer_callback_query(call.id, "Клан не знайдено.", show_alert=True)
        return

    lang = conf.get("language", "uk")

    def _fmt_chat(cid, label):
        if not cid:
            return f"{label}: <i>{'не налаштовано' if lang == 'uk' else 'not set'}</i>"
        try:
            chat = bot.get_chat(cid)
            title = chat.title or chat.username or str(cid)
            return f"{label}: {html.escape(title)} ({cid})"
        except Exception:
            return f"{label}: <i>{'невідомий чат' if lang == 'uk' else 'unknown chat'}</i> ({cid})"

    tz = conf.get("timezone", "Europe/Kyiv")
    tz_label = tz
    hours = conf.get("cw_check_hours") or []
    hours_str = ", ".join(sorted(hours)) if hours else "—"
    cw_days = conf.get("cw_check_days") or []
    cw_days_str = ", ".join(str(wd) for wd in cw_days) if cw_days else "—"
    defense_days = conf.get("defense_days") or []
    defense_days_str = ", ".join(str(wd) for wd in defense_days) if defense_days else "—"
    defense_hours = conf.get("defense_hours") or []
    defense_hours_str = ", ".join(sorted(defense_hours)) if defense_hours else "—"

    main_id = conf.get("main_chat_id")
    log_id = conf.get("log_chat_id")
    rec_id = conf.get("reception_chat_id")

    lines = [
        f"🏰 <b>{html.escape(conf.get('name', tag))}</b> (<code>#{tag}</code>)",
        "",
        _fmt_chat(main_id, "Основний чат"),
        _fmt_chat(log_id, "Лог-чат"),
        _fmt_chat(rec_id, "Приймальня"),
        "",
        f"Мін. слава для статистики: <b>{conf.get('min_cw', MIN_CLAN_FAME_FOR_STATS)}</b>",
        f"Часовий пояс: <b>{tz_label}</b>",
        f"Дні перевірки КВ: <b>{cw_days_str}</b>",
        f"Години перевірки КВ: <b>{hours_str}</b>",
        f"Дні захисту: <b>{defense_days_str}</b>",
        f"Години захисту: <b>{defense_hours_str}</b>",
        "",
        f"Мова клану: <b>{conf.get('language', 'uk')}</b>",
    ]

    from . import clan_pause

    if clan_pause.is_paused(conf):
        lines += ["", f"⏸ <b>На паузі</b>: {clan_pause.reason_text(conf, 'uk')}"]
    text = "\n".join(lines)

    # Кнопки: пауза, видалити клан повністю з БД та повернутися до списку
    markup = types.InlineKeyboardMarkup()
    markup.row(types.InlineKeyboardButton("▶️ Відновити", callback_data=f"ownpz_go_{tag}")
               if clan_pause.is_paused(conf)
               else types.InlineKeyboardButton("⏸ Призупинити бота в клані", callback_data=f"ownpz_ask_{tag}"))
    markup.row(
        styled(types.InlineKeyboardButton("❌ Видалити клан", callback_data=f"owner_clan_del_{tag}"), DANGER),
        types.InlineKeyboardButton("⬅️ Назад", callback_data="owner_clans_back"),
    )
    bot.send_message(call.message.chat.id, text, parse_mode='HTML', reply_markup=markup)


@bot.callback_query_handler(func=lambda call: str(call.data or "").startswith("slp_ok:"))
def callback_clan_alive(call):
    """«✋ Ми тут» під попередженням про сплячий клан (clan_bot/clan_sleep.py)."""
    from . import clan_sleep

    clan_sleep.on_alive(bot, db, save_db, call)


@bot.callback_query_handler(func=lambda call: str(call.data or "").startswith("ownpz_"))
def callback_owner_pause(call):
    """
    Пауза клану власником (clan_bot/clan_pause.py): ask → вибір причини → pause; go → відновити.
    Соруки клану дізнаються одразу — у чаті соруків (або основному, якщо його немає).
    """
    from . import clan_pause
    from .support import CONTACT

    if not is_bot_owner(call.from_user.id):
        return bot.answer_callback_query(call.id, "⛔️ Лише власник бота.", show_alert=True)
    _pfx, action, rest = str(call.data).split("_", 2)
    if action == "ask":
        tag = normalize_tag(rest)
        kb = types.InlineKeyboardMarkup()
        for key, (uk, _en) in clan_pause.REASONS.items():
            kb.add(types.InlineKeyboardButton(f"⏸ {uk}", callback_data=f"ownpz_r_{key}_{tag}"))
        bot.answer_callback_query(call.id)
        return bot.send_message(call.message.chat.id, f"Причина паузи для <code>#{tag}</code> — її побачать соруки:",
                                parse_mode="HTML", reply_markup=kb)
    if action == "r":
        reason, tag = rest.split("_", 1)
        tag = normalize_tag(tag)
        ok = clan_pause.pause(tag, call.from_user.id, reason)
    else:
        tag = normalize_tag(rest)
        ok = clan_pause.resume(tag)
    if not ok:
        return bot.answer_callback_query(call.id, "Клану немає або він уже в цьому стані.", show_alert=True)
    save_db(db)
    conf = (db.get("clans") or {}).get(tag) or {}
    lang = conf.get("language") or "uk"
    note = (clan_pause.chat_notice(conf, lang, CONTACT) if action == "r" else
            tr(lang, "▶️ Бот у клані знову працює — усе, як було до паузи.",
               "▶️ The bot works in this clan again — everything as before the pause."))
    where = conf.get("log_chat_id") or conf.get("main_chat_id")
    if where:
        try:
            bot.send_message(int(where), note)
        except Exception as e:  # noqa: BLE001
            logger.info("pause: соруків %s не сповістили: %s", tag, e)
    logger.info("pause: %s → %s (%s)", tag, "пауза" if action == "r" else "відновлено", call.from_user.id)
    bot.answer_callback_query(call.id, "⏸ Призупинено" if action == "r" else "▶️ Відновлено")
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception:  # noqa: BLE001
        pass


@bot.callback_query_handler(func=lambda call: call.data == "owner_clans_back")
def callback_owner_clans_back(call):
    """Повернення до списку кланів із /owner_clans (тільки OWNER_ID)."""
    if not is_bot_owner(call.from_user.id):
        bot.answer_callback_query(call.id)
        return
    bot.answer_callback_query(call.id)
    # Викликаємо ту саму логіку, що й команда /owner_clans
    fake_msg = SimpleNamespace(
        chat=call.message.chat,
        from_user=call.from_user,
        text="/owner_clans",
        message_id=call.message.message_id,
    )
    owner_clans_cmd(fake_msg)


# Розділи БД, які ключуються тегом клану. Разом із кланом мають піти й вони —
# інакше база лишається засміченою тим, чого вже не існує.
CLAN_KEYED_SECTIONS = (
    "cw_deck_tracker",
    # cw_deck_tracker_archive тут більше немає: він переїхав у файли, і
    # прибирає його archive_store.delete_clan (див. нижче).
    "defense_lock",
    "defense_pick_state",
    "cw_day_end_learned",
    "defense_by_chat",
    "reception_texts_by_chat",
)


def purge_clan_leftovers(clan_tag, *, dry_run=False):
    """
    Прибирає все, що лишається від видаленого клану: записи гравців, події складу
    і службові розділи, що ключуються його тегом.

    dry_run=True рахує те саме, нічого не змінюючи — щоб показати наслідки ДО
    видалення. Одна функція на підрахунок і на дію: окремий «лічильник» рано чи
    пізно розійшовся б із тим, що видаляється насправді.

    Гравця чіпаємо, лише якщо його поточний clan_tag — саме цей. Хто встиг
    перейти в інший клан альянсу, має інший тег і лишається недоторканим.
    """
    tag = normalize_tag(clan_tag)
    stats = {"players": 0, "events": 0, "misc": 0}
    if not tag:
        return stats

    players = db.get("players") or {}
    doomed = [
        t for t, p in players.items()
        if p and normalize_tag(p.get("clan_tag") or "") == tag
    ]
    stats["players"] = len(doomed)
    if not dry_run:
        for ptag in doomed:
            players.pop(ptag, None)
        db["players"] = players

    events = archive_store.member_events()
    kept = [e for e in events if normalize_tag(e.get("clan_tag") or "") != tag]
    stats["events"] = len(events) - len(kept)
    if not dry_run:
        # Журнал живе у власному файлі, тож і прибирати треба там, а не в базі:
        # інакше видалення клану лишало б його події жити далі.
        archive_store.save_member_events(kept)
        # Те саме з архівами тижнів і колод — вони теж уже не в базі.
        stats["misc"] += archive_store.delete_clan(tag)

    for section in CLAN_KEYED_SECTIONS:
        data = db.get(section)
        if isinstance(data, dict) and tag in data:
            stats["misc"] += 1
            if not dry_run:
                data.pop(tag, None)
                db[section] = data

    # Ключі виду "TAG|дата|..." — лічильники відпрацьованих слотів планувальника.
    for section in ("auto_check_fired", "auto_defense_fired", "cw_end_snapshot_fired",
                    "cw_finish_by_3_state", "cw_finish_by_3_sent"):
        data = db.get(section)
        if not isinstance(data, dict):
            continue
        stale = [k for k in data if str(k).split("|")[0].upper() == tag]
        stats["misc"] += len(stale)
        if not dry_run:
            for k in stale:
                data.pop(k, None)
            db[section] = data

    if not dry_run:
        logger.warning(
            "purge_clan_leftovers: #%s — гравців %s, подій %s, службових %s",
            tag, stats["players"], stats["events"], stats["misc"],
        )
    return stats


def delete_clan_completely(clan_tag, by=None):
    """
    Видалити клан = перенести в КОШИК на 7 днів (`clan_trash.py`). Повертає
    статистику перенесеного або None, якщо клану немає.

    Доти видалення було одразу назавжди, і 16.09.2026 випадково видалений Clash_UA
    втратив архіви, яких немає в копіях бази. Спільна для /owner_clans і Панелі власника.
    """
    from . import clan_trash

    stats = clan_trash.move_to_trash(db, normalize_tag(clan_tag), by=by)
    if stats is None:
        return None
    save_db(db)
    return stats


@bot.callback_query_handler(func=lambda call: call.data and call.data.startswith("owner_clan_del_"))
def callback_owner_clan_delete(call):
    """Повне видалення клану з БД (тільки OWNER_ID)."""
    if not is_bot_owner(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔️ Лише власник бота.", show_alert=True)
        return

    tag = normalize_tag(call.data.replace("owner_clan_del_", "", 1))
    stats = delete_clan_completely(tag, by=call.from_user.id)
    if stats is None:
        bot.answer_callback_query(call.id, "Клан не знайдено.", show_alert=True)
        return

    bot.answer_callback_query(
        call.id,
        "Клан у кошику на 7 днів (гравців "
        f"{stats['players']}, подій складу {stats['events']}). Повернути — Панель власника → Кошик.",
        show_alert=True,
    )

@bot.callback_query_handler(func=lambda call: call.data and call.data.startswith("analytics_season_") and not call.data.startswith("analytics_seasons_page_"))
def callback_analytics_season(call):
    """Відправляє картинку аналітики за обраний минулий сезон."""
    if not is_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Тільки адміни!", show_alert=True)
        return
    conf_early = get_clan_config_by_chat(call.message.chat.id)
    lang_cb = (conf_early.get("language") or "uk") if conf_early else "uk"
    try:
        season_id = int(call.data.replace("analytics_season_", ""))
    except ValueError:
        bot.answer_callback_query(
            call.id,
            tr(lang_cb, "❌ Невірний сезон.", "❌ Invalid season."),
        )
        return
    bot.answer_callback_query(
        call.id,
        tr(lang_cb, f"📊 Завантажую сезон {season_id}...", f"📊 Loading season {season_id}..."),
    )
    conf = conf_early
    clan_tag = conf.get("tag") if conf else None
    clan_label = None
    clan_name = None
    if conf and clan_tag:
        clan_name = conf.get("name") or f"#{clan_tag}"
        clan_label = f"{clan_name} (#{clan_tag})"
    else:
        clan_label = None
    _, leaderboard, total_weeks = get_analytics_leaderboard_for_season(season_id, clan_tag=clan_tag)
    if not leaderboard:
        bot.send_message(
            call.message.chat.id,
            tr(
                lang_cb,
                f"⚠️ Немає даних за сезон {season_id}.",
                f"⚠️ No data for season {season_id}.",
            ),
        )
        return
    images = create_analytics_images(season_id, leaderboard, total_weeks, clan_label=clan_label,
                                     clan_tag=clan_tag, lang=lang_cb)
    if images:
        conf_line = get_clan_config_by_chat(call.message.chat.id) or conf
        snap = format_clan_db_last_persist_line_html(conf_line)
        if conf and clan_tag:
            extra = f"\n{format_clan_line_html(clan_name, clan_tag)}\n{snap}"
        else:
            extra = f"\n{snap}"
        wk = tr(lang_cb, "тиж.", "wk.")
        caption = f"📊 {tr(lang_cb, 'Сезон', 'Season')} {season_id} ({total_weeks} {wk}){extra}"
        _send_chart_photo_pages(call.message.chat.id, images, caption, ANALYTICS_MSG_DELAY, lang_cb)
    else:
        bot.send_message(
            call.message.chat.id,
            tr(
                lang_cb,
                f"⚠️ Не вдалося згенерувати зображення за сезон {season_id}.",
                f"⚠️ Could not generate image for season {season_id}.",
            ),
        )

def _build_setup_text_and_markup(conf, tag):
    """Повертає (text, markup) для майстра налаштування."""
    lang = conf.get("language", "uk")
    main_id = conf.get("main_chat_id")
    log_id = conf.get("log_chat_id")
    rec_id = conf.get("reception_chat_id")
    auto_check = conf.get("auto_check_enabled", True)
    auto_defense = conf.get("auto_defense_enabled", True)
    auto_tag_cw = conf.get("auto_tag_on_cw_reminder", False)
    auto_tag_def = conf.get("auto_tag_on_defense_reminder", False)

    def _fmt_chat(cid):
        if not cid:
            return _t(lang, "не налаштовано", "not set")
        try:
            chat = bot.get_chat(cid)
            title = chat.title or chat.username or str(cid)
            return html.escape(title)
        except Exception:
            return _t(lang, "невідомий чат", "unknown chat")

    text = _t(
        lang,
        # Ukrainian
        (
            "🧩 <b>Майстер налаштування клану</b>\n\n"
            f"{format_clan_line_html(conf.get('name'), tag)}\n"
            f"Мова: <b>Українська</b>\n\n"
            "Поточні налаштування:\n"
            f"🏠 Основний чат: { _fmt_chat(main_id) }\n"
            f"📜 Лог-чат: { _fmt_chat(log_id) }\n"
            f"🚪 Приймальня: { _fmt_chat(rec_id) }\n"
            f"📢 Авто-перевірка КВ: {'✅ увімкнено' if auto_check else '⬜ вимкнено'}\n"
            f"🛡 Авто-нагадування захисту: {'✅ увімкнено' if auto_defense else '⬜ вимкнено'}\n"
            f"📣 Автотег боржників (КВ): {'✅ увімкнено' if auto_tag_cw else '⬜ вимкнено'}\n"
            f"📣 Автотег списку захисту: {'✅ увімкнено' if auto_tag_def else '⬜ вимкнено'}\n\n"
            "1️⃣ Обери мову інтерфейсу.\n"
            "2️⃣ Через меню «⚙️ Налаштування чатів» привʼяжи основний, лог-чат та приймальню.\n"
            "3️⃣ Через ⚙️ Авто-перевірка КВ налаштуй час, часовий пояс та ввімкнення нагадувань."
        ),
        # English
        (
            "🧩 <b>Clan setup wizard</b>\n\n"
            f"{format_clan_line_html(conf.get('name'), tag, label='Clan')}\n"
            f"Language: <b>English</b>\n\n"
            "Current settings:\n"
            f"🏠 Main chat: { _fmt_chat(main_id) }\n"
            f"📜 Log chat: { _fmt_chat(log_id) }\n"
            f"🚪 Reception: { _fmt_chat(rec_id) }\n"
            f"📢 Auto CW check: {'✅ enabled' if auto_check else '⬜ disabled'}\n"
            f"🛡 Auto defense reminder: {'✅ enabled' if auto_defense else '⬜ disabled'}\n"
            f"📣 Auto-tag CW debtors: {'✅ on' if auto_tag_cw else '⬜ off'}\n"
            f"📣 Auto-tag defense list: {'✅ on' if auto_tag_def else '⬜ off'}\n\n"
            "1️⃣ Choose interface language.\n"
            "2️⃣ Via “⚙️ Chat settings” link main, log and reception chats.\n"
            "3️⃣ Via ⚙️ Auto CW check configure time, timezone and reminders."
        ),
    )
    markup = types.InlineKeyboardMarkup()
    # Мова
    markup.row(
        types.InlineKeyboardButton("🇺🇦 Українська", callback_data="setup_lang_uk"),
        types.InlineKeyboardButton("🇬🇧 English", callback_data="setup_lang_en"),
    )
    # Меню чатів
    markup.row(
        types.InlineKeyboardButton(
            _t(lang, "⚙️ Налаштування чатів", "⚙️ Chat settings"),
            callback_data="setup_chats_menu",
        ),
    )
    # Авто-перевірка та авто-захист
    markup.row(
        types.InlineKeyboardButton(
            _t(lang, "⚙️ Авто-перевірка КВ", "⚙️ Auto CW check"),
            callback_data="setup_auto_check_menu",
        ),
    )
    markup.row(
        types.InlineKeyboardButton(
            _t(lang, "⚙️ Авто-нагадування захисту", "⚙️ Auto defense reminder"),
            callback_data="setup_auto_defense_menu",
        ),
    )
    # Друга сторінка майстра (колишнє «Додаткове меню»)
    markup.row(
        types.InlineKeyboardButton(
            _t(lang, "➡️ Вперед", "➡️ Next"),
            callback_data="setup_status",
        ),
    )
    return text, markup

@bot.callback_query_handler(func=lambda call: call.data and call.data.startswith("setup_"))
def callback_setup(call):
    """Обробник кнопок майстра налаштування (/setup)."""
    if not is_super_admin(call.from_user.id, call.message.chat.id):
        bot.answer_callback_query(call.id, "⛔️ Лише Супер-адміни.", show_alert=True)
        return
    tag = get_clan_tag_for_chat(call.message.chat.id)
    clans = db.get("clans", {})
    if tag not in clans:
        bot.answer_callback_query(call.id, "⚠️ Спочатку виконай /set_clan.", show_alert=True)
        return
    conf = clans[tag]
    data = call.data
    if data in ("setup_lang_uk", "setup_lang_en"):
        lang = "uk" if data == "setup_lang_uk" else "en"
        conf["language"] = lang
        clans[tag] = conf
        db["clans"] = clans
        set_private_chat_ui_lang(call.from_user.id, lang)
        txt, markup = _build_setup_text_and_markup(conf, tag)
        try:
            bot.edit_message_text(
                txt,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=markup,
                parse_mode="HTML",
            )
        except Exception:
            bot.send_message(
                call.message.chat.id,
                txt,
                parse_mode="HTML",
                reply_markup=markup,
            )
        bot.answer_callback_query(call.id, "Мова збережена." if lang == "uk" else "Language saved.")
    elif data in ("setup_role_main", "setup_role_log", "setup_role_reception"):
        lang = conf.get("language", "uk")
        # Обмеження на зміну чатів клану:
        # - завжди дозволено OWNER_ID
        # - дозволено локальному власнику старого чату цієї ролі
        # - дозволено, якщо користувач є власником ЦЬОГО чату (де натискає кнопку)
        role_key = {
            "setup_role_main": "main_chat_id",
            "setup_role_log": "log_chat_id",
            "setup_role_reception": "reception_chat_id",
        }[data]
        current_chat_id = call.message.chat.id
        caller_id = call.from_user.id

        if not is_bot_owner(caller_id):
            chat_admins = db.get("chat_admins") or {}

            def _is_owner(chat_id):
                roles = chat_admins.get(str(chat_id)) or {}
                return caller_id in (roles.get("owner") or [])

            existing_chat = conf.get(role_key)
            # Якщо роль уже прив'язана до іншого чату, змінювати її може тільки власник того чату або OWNER_ID
            if existing_chat and existing_chat != current_chat_id and not _is_owner(existing_chat):
                bot.answer_callback_query(
                    call.id,
                    _t(
                        lang,
                        "⛔️ Лише власник поточного чату цієї ролі або власник бота може змінювати її.",
                        "⛔️ Only the owner of the chat currently linked to this role, or the bot owner, can change it.",
                    ),
                    show_alert=True,
                )
                return
            # Також вимагаємо, щоб користувач був власником нового чату
            if not _is_owner(current_chat_id):
                bot.answer_callback_query(
                    call.id,
                    _t(
                        lang,
                        "⛔️ Лише власник цього чату або власник бота може привʼязати чат до ролі.",
                        "⛔️ Only this chat’s owner or the bot owner can link the chat to a role.",
                    ),
                    show_alert=True,
                )
                return

        conf[role_key] = current_chat_id
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)

        role_label = {
            "setup_role_main": _t(lang, "Основний чат", "Main chat"),
            "setup_role_log": _t(lang, "Лог-чат", "Log chat"),
            "setup_role_reception": _t(lang, "Приймальня", "Reception"),
        }[data]
        bot.answer_callback_query(
            call.id,
            role_label + _t(lang, " збережено.", " saved."),
        )
    elif data == "setup_chats_menu":
        # Підменю для прив'язки чатів (локалізоване)
        lang = conf.get("language", "uk")
        txt = _t(
            lang,
            "⚙️ <b>Налаштування чатів</b>\n\n"
            "Натисни потрібну роль, щоб привʼязати <b>цей</b> чат до ролі клану.",
            "⚙️ <b>Chat settings</b>\n\n"
            "Tap a role to link <b>this</b> chat to the clan role.",
        )
        markup = types.InlineKeyboardMarkup()
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "🏠 Основний чат", "🏠 Main chat"),
                callback_data="setup_role_main",
            )
        )
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "📜 Лог-чат", "📜 Log chat"),
                callback_data="setup_role_log",
            )
        )
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "🚪 Приймальня", "🚪 Reception"),
                callback_data="setup_role_reception",
            )
        )
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "⬅️ Назад", "⬅️ Back"),
                callback_data="setup_back_main",
            )
        )
        try:
            bot.edit_message_text(txt, call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
        except Exception:
            bot.send_message(call.message.chat.id, txt, parse_mode='HTML', reply_markup=markup)
        bot.answer_callback_query(call.id)
    elif data == "setup_back_main":
        txt, markup = _build_setup_text_and_markup(conf, tag)
        try:
            bot.edit_message_text(txt, call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
        except Exception:
            bot.send_message(call.message.chat.id, txt, parse_mode='HTML', reply_markup=markup)
        bot.answer_callback_query(call.id)
    elif data == "setup_auto_check_menu":
        # Підменю авто-перевірки КВ (стан + вибір TZ + вибір годин)
        enabled = conf.get("auto_check_enabled", True)
        has_tz = "timezone" in conf
        tz_id = conf.get("timezone", "Europe/Kyiv")

        def _tz_label_for_ac(tz_code):
            mapping = {
                "Etc/GMT+12": "UTC−12 — Лінія дат (Тихий океан)",
                "America/Los_Angeles": "UTC−08 (PST) — Лос-Анджелес, Ванкувер",
                "America/Denver": "UTC−07 (MST) — Денвер, Фенікс",
                "America/Chicago": "UTC−06 (CST) — Чикаго, Мехіко",
                "America/New_York": "UTC−05 (EST) — Нью-Йорк, Торонто",
                "America/Sao_Paulo": "UTC−03 — Буенос-Айрес, Бразиліа",
                "Europe/London": "UTC+00 (GMT) — Лондон, Дублін, Лісабон",
                "Europe/Berlin": "UTC+01 (CET) — Париж, Берлін, Рим",
                "Europe/Kyiv": "UTC+02 (EET) — Київ, Афіни, Каїр",
                "Europe/Istanbul": "UTC+03 (MSK) — Стамбул, Ер-Ріяд",
                "Asia/Dubai": "UTC+04 — Дубай, Баку",
                "Asia/Kolkata": "UTC+05:30 (IST) — Делі, Мумбаї",
                "Asia/Bangkok": "UTC+07 — Бангкок, Джакарта",
                "Asia/Shanghai": "UTC+08 (CST) — Пекін, Сінгапур, Гонконг",
                "Asia/Tokyo": "UTC+09 (JST) — Токіо, Сеул",
            }
            return mapping.get(tz_code, tz_code)

        tz_label = _tz_label_for_ac(tz_id)
        hours = conf.get("cw_check_hours") or []
        hours_str = ", ".join(sorted(hours)) if hours else "—"
        # Пн до 12:40; Вт/Ср — недоступні; Чт лише з 13:00; Пт–Нд цілий день.
        allowed_cw_days = {0, 3, 4, 5, 6}
        cw_days = [d for d in (conf.get("cw_check_days") or []) if d in allowed_cw_days]
        lang = conf.get("language", "uk")
        days_labels = {
            0: _t(lang, "Пн", "Mon"),
            3: _t(lang, "Чт", "Thu"),
            4: _t(lang, "Пт", "Fri"),
            5: _t(lang, "Сб", "Sat"),
            6: _t(lang, "Нд", "Sun"),
        }
        active_days = set(cw_days)
        cw_days_str = ", ".join(days_labels[d] for d in sorted(active_days)) if active_days else "—"
        status_word = _t(lang, "увімкнено", "enabled") if enabled else _t(lang, "вимкнено", "disabled")
        auto_tag_cw = conf.get("auto_tag_on_cw_reminder", False)
        txt = _t(
            lang,
            "⚙️ <b>Авто-перевірка КВ</b>\n\n"
            f"Стан: {'🟩' if enabled else '🟥'} <b>{status_word}</b>\n"
            f"Часовий пояс: <b>{tz_label}</b>\n"
            f"Дні перевірки: <b>{cw_days_str}</b>\n"
            f"Години нагадувань: <b>{hours_str}</b>\n"
            f"Автотег боржників: {'✅ увімкнено' if auto_tag_cw else '⬜ вимкнено'}\n\n"
            "<i>⏱ Пн — до 12:40; Чт — лише з 13:00; Пт–Нд — цілий день.</i>\n\n"
            "Оберіть параметри нижче.",
            "⚙️ <b>Auto CW check</b>\n\n"
            f"Status: {'🟩' if enabled else '🟥'} <b>{status_word}</b>\n"
            f"Timezone: <b>{tz_label}</b>\n"
            f"Check days: <b>{cw_days_str}</b>\n"
            f"Reminder hours: <b>{hours_str}</b>\n"
            f"Auto-tag debtors: {'✅ on' if auto_tag_cw else '⬜ off'}\n\n"
            "<i>⏱ Mon — until 12:40; Thu — from 13:00 only; Fri–Sun — all day.</i>\n\n"
            "Choose options below.",
        )
        markup = types.InlineKeyboardMarkup()
        # 1) Увімкнути / вимкнути
        markup.row(
            types.InlineKeyboardButton(
                ("🟩 " if enabled else "🟥 ") + _t(lang, "Увімкнути / вимкнути", "Enable / disable"),
                callback_data="setup_auto_check_toggle",
            ),
        )
        markup.row(
            types.InlineKeyboardButton(
                ("✅ " if auto_tag_cw else "⬜ ")
                + _t(lang, "📣 Автотег боржників після нагадування", "📣 Auto-tag debtors after reminder"),
                callback_data="setup_auto_tag_cw_toggle",
            ),
        )
        # 2) Вибір часового поясу
        tz_btn_label = (
            _t(lang, "🌍 Обрати часовий пояс", "🌍 Choose timezone")
            if not has_tz
            else f"🌍 {tz_label}"
        )
        markup.row(
            types.InlineKeyboardButton(tz_btn_label, callback_data="setup_auto_check_tz_menu"),
        )
        # 3) Дні: Чт (з 13:00) | Пт | Сб | Нд (цілий день) | Пн (до 12:40)
        # Рядок 1: Чт, Пт, Сб
        markup.row(*[
            types.InlineKeyboardButton(
                ("✅ " if d in active_days else "⬜ ") + days_labels[d],
                callback_data=f"setup_auto_check_day_{d}",
            )
            for d in (3, 4, 5)
        ])
        # Рядок 2: Нд, Пн
        markup.row(*[
            types.InlineKeyboardButton(
                ("✅ " if d in active_days else "⬜ ") + days_labels[d],
                callback_data=f"setup_auto_check_day_{d}",
            )
            for d in (6, 0)
        ])
        # 4) Вибір годин (CW_CHECK_HOUR_SLOTS слотів)
        for idx in range(CW_CHECK_HOUR_SLOTS):
            label = hours[idx] if idx < len(hours) else _t(lang, f"➕ Обрати годину {idx+1}", f"➕ Choose hour {idx+1}")
            markup.row(
                types.InlineKeyboardButton(label, callback_data=f"setup_auto_check_hour_menu_{idx}")
            )
        # Назад у головне меню /setup
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "⬅️ Назад", "⬅️ Back"),
                callback_data="setup_back_main",
            )
        )
        try:
            bot.edit_message_text(txt, call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
        except Exception:
            bot.send_message(call.message.chat.id, txt, parse_mode='HTML', reply_markup=markup)
        bot.answer_callback_query(call.id)
    elif data == "setup_auto_check_toggle":
        conf["auto_check_enabled"] = not conf.get("auto_check_enabled", True)
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        # Повертаємося до меню авто-перевірки
        call.data = "setup_auto_check_menu"
        return callback_setup(call)
    elif data == "setup_auto_tag_cw_toggle":
        conf["auto_tag_on_cw_reminder"] = not conf.get("auto_tag_on_cw_reminder", False)
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        call.data = "setup_auto_check_menu"
        return callback_setup(call)
    elif data == "setup_auto_check_tz_menu":
        # Меню вибору часового поясу
        lang = conf.get("language", "uk")
        txt = _t(
            lang,
            "🌍 <b>Вибір часового поясу</b>\n\n"
            "Оберіть часовий пояс, за яким буде працювати авто-перевірка КВ.",
            "🌍 <b>Timezone selection</b>\n\n"
            "Choose the timezone for the auto CW check.",
        )
        markup = types.InlineKeyboardMarkup()
        tz_options = [
            (_t(lang, "UTC−12 — Лінія дат (Тихий океан)", "UTC−12 — Date Line (Pacific Ocean)"), "Etc/GMT+12"),
            (_t(lang, "UTC−08 (PST) — Лос-Анджелес, Ванкувер", "UTC−08 (PST) — Los Angeles, Vancouver"), "America/Los_Angeles"),
            (_t(lang, "UTC−07 (MST) — Денвер, Фенікс", "UTC−07 (MST) — Denver, Phoenix"), "America/Denver"),
            (_t(lang, "UTC−06 (CST) — Чикаго, Мехіко", "UTC−06 (CST) — Chicago, Mexico City"), "America/Chicago"),
            (_t(lang, "UTC−05 (EST) — Нью-Йорк, Торонто", "UTC−05 (EST) — New York, Toronto"), "America/New_York"),
            (_t(lang, "UTC−03 — Буенос-Айрес, Бразиліа", "UTC−03 — Buenos Aires, Brasília"), "America/Sao_Paulo"),
            (_t(lang, "UTC+00 (GMT) — Лондон, Дублін, Лісабон", "UTC+00 (GMT) — London, Dublin, Lisbon"), "Europe/London"),
            (_t(lang, "UTC+01 (CET) — Париж, Берлін, Рим", "UTC+01 (CET) — Paris, Berlin, Rome"), "Europe/Berlin"),
            (_t(lang, "UTC+02 (EET) — Київ, Афіни, Каїр", "UTC+02 (EET) — Kyiv, Athens, Cairo"), "Europe/Kyiv"),
            (_t(lang, "UTC+03 (MSK) — Стамбул, Ер-Ріяд", "UTC+03 (MSK) — Istanbul, Riyadh"), "Europe/Istanbul"),
            (_t(lang, "UTC+04 — Дубай, Баку", "UTC+04 — Dubai, Baku"), "Asia/Dubai"),
            (_t(lang, "UTC+05:30 (IST) — Делі, Мумбаї", "UTC+05:30 (IST) — Delhi, Mumbai"), "Asia/Kolkata"),
            (_t(lang, "UTC+07 — Бангкок, Джакарта", "UTC+07 — Bangkok, Jakarta"), "Asia/Bangkok"),
            (_t(lang, "UTC+08 (CST) — Пекін, Сінгапур, Гонконг", "UTC+08 (CST) — Beijing, Singapore, Hong Kong"), "Asia/Shanghai"),
            (_t(lang, "UTC+09 (JST) — Токіо, Сеул", "UTC+09 (JST) — Tokyo, Seoul"), "Asia/Tokyo"),
        ]
        for label, tz_id in tz_options:
            markup.row(
                types.InlineKeyboardButton(label, callback_data=f"setup_auto_check_tz_{tz_id}")
            )
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "⬅️ Назад", "⬅️ Back"),
                callback_data="setup_auto_check_menu",
            )
        )
        try:
            bot.edit_message_text(txt, call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
        except Exception:
            bot.send_message(call.message.chat.id, txt, parse_mode='HTML', reply_markup=markup)
        bot.answer_callback_query(call.id)
    elif data.startswith("setup_auto_check_tz_"):
        tz_id = data.replace("setup_auto_check_tz_", "", 1)
        conf["timezone"] = tz_id
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        call.data = "setup_auto_check_menu"
        return callback_setup(call)
    elif data.startswith("setup_auto_check_hour_menu_"):
        # Меню вибору години (0–23) з пагінацією: 0–11 та 12–23.
        lang = conf.get("language", "uk")
        try:
            rest = data.replace("setup_auto_check_hour_menu_", "", 1)
            parts = rest.split("_")
            slot_idx = int(parts[0])
            page = int(parts[2]) if len(parts) > 2 and parts[1] == "p" else int(parts[1][1:]) if len(parts) > 1 and parts[1].startswith("p") else 0
        except Exception:
            slot_idx = 0
            page = 0
        hours = conf.get("cw_check_hours") or []
        txt = _t(
            lang,
            "⏰ <b>Вибір години нагадування</b>\n\n"
            f"Натисни на годину, щоб додати її до списку (максимум {CW_CHECK_HOUR_SLOTS}).\n"
            "Якщо година вже була вибрана — вона буде видалена.",
            "⏰ <b>Pick reminder hour</b>\n\n"
            f"Tap an hour to add it to the list (max {CW_CHECK_HOUR_SLOTS}).\n"
            "If the hour is already selected, it will be removed.",
        )
        markup = types.InlineKeyboardMarkup()
        buttons = []
        start_h = 0 if page == 0 else 12
        end_h = 12 if page == 0 else 24
        for h in range(start_h, end_h):
            hh = f"{h:02d}:00"
            label = hh
            buttons.append(
                types.InlineKeyboardButton(
                    label,
                    callback_data=f"setup_auto_check_hour_{h:02d}_{slot_idx}_p{page}",
                )
            )
        for i in range(0, len(buttons), 4):
            markup.row(*buttons[i:i+4])
        # Навігація по сторінках
        nav_buttons = []
        if page == 1:
            nav_buttons.append(
                types.InlineKeyboardButton(
                    _t(lang, "⬅️ 00–11", "⬅️ 00–11"),
                    callback_data=f"setup_auto_check_hour_menu_{slot_idx}_p0",
                )
            )
        if page == 0:
            nav_buttons.append(
                types.InlineKeyboardButton(
                    _t(lang, "➡️ 12–23", "➡️ 12–23"),
                    callback_data=f"setup_auto_check_hour_menu_{slot_idx}_p1",
                )
            )
        if nav_buttons:
            markup.row(*nav_buttons)
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "⬅️ Назад", "⬅️ Back"),
                callback_data="setup_auto_check_menu",
            )
        )
        try:
            bot.edit_message_text(
                txt,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=markup,
                parse_mode="HTML",
            )
        except Exception:
            bot.send_message(call.message.chat.id, txt, parse_mode="HTML", reply_markup=markup)
        bot.answer_callback_query(call.id)
    elif data.startswith("setup_auto_check_hour_"):
        try:
            rest = data.replace("setup_auto_check_hour_", "", 1)
            parts = rest.split("_")
            hh_part = parts[0]
            slot_part = parts[1]
            h = int(hh_part)
            slot_idx = int(slot_part)
        except (ValueError, IndexError):
            bot.answer_callback_query(call.id)
            return
        hh = f"{h:02d}:00"
        hours = conf.get("cw_check_hours") or []
        # Якщо така година вже є в списку — видаляємо (toggle off)
        if hh in hours:
            hours = [t for t in hours if t != hh]
        else:
            # Додаємо або замінюємо в конкретному слоті
            while len(hours) < slot_idx + 1:
                hours.append(None)
            hours[slot_idx] = hh
            # Прибираємо None та дублікати, зберігаючи порядок
            new_hours = []
            for t in hours:
                if not t:
                    continue
                if t not in new_hours:
                    new_hours.append(t)
            hours = new_hours[:CW_CHECK_HOUR_SLOTS]
        conf["cw_check_hours"] = hours
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        call.data = "setup_auto_check_menu"
        return callback_setup(call)
    elif data.startswith("setup_auto_check_day_"):
        # Тогл дня для авто-перевірки КВ: Пн / Чт–Нд (Вт/Ср недоступні)
        d = int(data.rsplit("_", 1)[-1])
        allowed_cw_days = {0, 3, 4, 5, 6}
        if d not in allowed_cw_days:
            call.data = "setup_auto_check_menu"
            return callback_setup(call)
        days = [x for x in (conf.get("cw_check_days") or []) if x in allowed_cw_days]
        if d in days:
            days = [x for x in days if x != d]
        else:
            days.append(d)
        conf["cw_check_days"] = sorted(days)
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        call.data = "setup_auto_check_menu"
        return callback_setup(call)
    elif data == "setup_auto_defense_menu":
        # Підменю авто-нагадування захисту
        enabled = conf.get("auto_defense_enabled", True)
        tz_id = conf.get("timezone", "Europe/Kyiv")
        defense_days = conf.get("defense_days") or []
        hours = conf.get("defense_hours") or []

        def _tz_label_for_ac(tz_code):
            mapping = {
                "Etc/GMT+12": "UTC−12 — Лінія дат (Тихий океан)",
                "America/Los_Angeles": "UTC−08 (PST) — Лос-Анджелес, Ванкувер",
                "America/Denver": "UTC−07 (MST) — Денвер, Фенікс",
                "America/Chicago": "UTC−06 (CST) — Чикаго, Мехіко",
                "America/New_York": "UTC−05 (EST) — Нью-Йорк, Торонто",
                "America/Sao_Paulo": "UTC−03 — Буенос-Айрес, Бразиліа",
                "Europe/London": "UTC+00 (GMT) — Лондон, Дублін, Лісабон",
                "Europe/Berlin": "UTC+01 (CET) — Париж, Берлін, Рим",
                "Europe/Kyiv": "UTC+02 (EET) — Київ, Афіни, Каїр",
                "Europe/Istanbul": "UTC+03 (MSK) — Стамбул, Ер-Ріяд",
                "Asia/Dubai": "UTC+04 — Дубай, Баку",
                "Asia/Kolkata": "UTC+05:30 (IST) — Делі, Мумбаї",
                "Asia/Bangkok": "UTC+07 — Бангкок, Джакарта",
                "Asia/Shanghai": "UTC+08 (CST) — Пекін, Сінгапур, Гонконг",
                "Asia/Tokyo": "UTC+09 (JST) — Токіо, Сеул",
            }
            return mapping.get(tz_code, tz_code)

        tz_label = _tz_label_for_ac(tz_id)
        lang = conf.get("language", "uk")
        days_labels = {
            0: _t(lang, "Пн", "Mon"),
            1: _t(lang, "Вт", "Tue"),
            2: _t(lang, "Ср", "Wed"),
            3: _t(lang, "Чт", "Thu"),
            4: _t(lang, "Пт", "Fri"),
            5: _t(lang, "Сб", "Sat"),
            6: _t(lang, "Нд", "Sun"),
        }
        _allowed_def_days = {0, 1, 2}  # тільки Пн, Вт, Ср
        active_days = set()
        stale_days = []
        for d in defense_days or []:
            try:
                iv = int(d)
                if iv in _allowed_def_days:
                    active_days.add(iv)
                elif 0 <= iv <= 6:
                    stale_days.append(iv)
            except (TypeError, ValueError):
                pass
        # Auto-remove stale days (Чт–Нд) that are no longer valid
        if stale_days:
            conf["defense_days"] = sorted(active_days)
            clans[tag] = conf
            db["clans"] = clans
            save_db(db)
        hours_str = ", ".join(sorted(hours)) if hours else "—"
        days_line = ", ".join(days_labels[d] for d in sorted(active_days)) if active_days else "—"
        warn_no_days = bool(hours) and not active_days
        _stale_labels = {3: "Чт", 4: "Пт", 5: "Сб", 6: "Нд"}
        warn_stale_uk = (
            "\n⚠️ <i>Видалено застарілі дні ("
            + ", ".join(_stale_labels.get(d, str(d)) for d in sorted(stale_days))
            + ") — захист доступний лише Пн/Вт/Ср.</i>\n"
        ) if stale_days else ""
        warn_stale_en = (
            "\n⚠️ <i>Removed outdated days ("
            + ", ".join({3: "Thu", 4: "Fri", 5: "Sat", 6: "Sun"}.get(d, str(d)) for d in sorted(stale_days))
            + ") — defense only available Mon/Tue/Wed.</i>\n"
        ) if stale_days else ""

        status_word = _t(lang, "увімкнено", "enabled") if enabled else _t(lang, "вимкнено", "disabled")
        auto_tag_def = conf.get("auto_tag_on_defense_reminder", False)
        warn_uk = (
            "\n⚠️ <i>Обрано години, але жодного дня — нагадування не підуть. Увімкни потрібні дні нижче.</i>\n"
            if warn_no_days
            else ""
        )
        warn_en = (
            "\n⚠️ <i>Hours set but no days selected — reminders will not run. Enable days below.</i>\n"
            if warn_no_days
            else ""
        )
        txt = _t(
            lang,
            "⚙️ <b>Авто-нагадування захисту</b>\n\n"
            f"Стан: {'🟩' if enabled else '🟥'} <b>{status_word}</b>\n"
            f"Часовий пояс: <b>{tz_label}</b>\n"
            f"Дні нагадувань: <b>{days_line}</b>\n"
            f"Години нагадувань: <b>{hours_str}</b>\n"
            f"Автотег списку захисту: {'✅ увімкнено' if auto_tag_def else '⬜ вимкнено'}\n"
            f"{warn_stale_uk}{warn_uk}\n"
            "<i>⏱ Пн — нагадування лише з 13:00; Ср — лише до 12:00.</i>\n\n"
            "Оберіть параметри нижче.",
            "⚙️ <b>Auto defense reminder</b>\n\n"
            f"Status: {'🟩' if enabled else '🟥'} <b>{status_word}</b>\n"
            f"Timezone: <b>{tz_label}</b>\n"
            f"Reminder days: <b>{days_line}</b>\n"
            f"Reminder hours: <b>{hours_str}</b>\n"
            f"Auto-tag defense list: {'✅ on' if auto_tag_def else '⬜ off'}\n"
            f"{warn_stale_en}{warn_en}\n"
            "<i>⏱ Mon — reminders only from 13:00; Wed — only before 12:00.</i>\n\n"
            "Choose options below.",
        )

        markup = types.InlineKeyboardMarkup()
        # Тільки Пн (0), Вт (1), Ср (2) — вікно захисту Пн≥13:00 … Ср<12:00.
        row_btns = []
        for d in (0, 1, 2):
            label = ("✅ " if d in active_days else "⬜ ") + days_labels[d]
            row_btns.append(types.InlineKeyboardButton(label, callback_data=f"setup_auto_defense_day_{d}"))
        markup.row(*row_btns)

        # Тумблер увімк/вимк
        markup.row(
            types.InlineKeyboardButton(
                ("🟩 " if enabled else "🟥 ") + _t(lang, "Увімкнути / вимкнути", "Enable / disable"),
                callback_data="setup_auto_defense_toggle",
            ),
        )
        markup.row(
            types.InlineKeyboardButton(
                ("✅ " if auto_tag_def else "⬜ ")
                + _t(lang, "📣 Автотег списку захисту після нагадування", "📣 Auto-tag defense list after reminder"),
                callback_data="setup_auto_tag_defense_toggle",
            ),
        )

        # Вибір часового поясу (такий самий список, як для авто-check)
        tz_btn_label = (
            _t(lang, "🌍 Обрати часовий пояс", "🌍 Choose timezone")
            if "timezone" not in conf
            else f"🌍 {tz_label}"
        )
        markup.row(
            types.InlineKeyboardButton(tz_btn_label, callback_data="setup_auto_defense_tz_menu"),
        )

        # Вибір годин (до 3 слотів)
        for idx in range(3):
            label = hours[idx] if idx < len(hours) else _t(lang, f"➕ Обрати годину {idx+1}", f"➕ Choose hour {idx+1}")
            markup.row(
                types.InlineKeyboardButton(label, callback_data=f"setup_auto_defense_hour_menu_{idx}")
            )

        # Назад у головне меню /setup
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "⬅️ Назад", "⬅️ Back"),
                callback_data="setup_back_main",
            )
        )

        try:
            bot.edit_message_text(txt, call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
        except Exception:
            bot.send_message(call.message.chat.id, txt, parse_mode='HTML', reply_markup=markup)
        bot.answer_callback_query(call.id)
    elif data == "setup_auto_defense_toggle":
        conf["auto_defense_enabled"] = not conf.get("auto_defense_enabled", True)
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        call.data = "setup_auto_defense_menu"
        return callback_setup(call)
    elif data == "setup_auto_tag_defense_toggle":
        conf["auto_tag_on_defense_reminder"] = not conf.get("auto_tag_on_defense_reminder", False)
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        call.data = "setup_auto_defense_menu"
        return callback_setup(call)
    elif data.startswith("setup_auto_defense_day_"):
        try:
            d = int(data.replace("setup_auto_defense_day_", "", 1))
        except ValueError:
            bot.answer_callback_query(call.id)
            return
        if d not in {0, 1, 2}:  # тільки Пн, Вт, Ср — вікно захисту
            bot.answer_callback_query(call.id)
            return
        days = conf.get("defense_days") or []
        if d in days:
            days = [x for x in days if x != d]
        else:
            days.append(d)
        conf["defense_days"] = sorted(days)
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        call.data = "setup_auto_defense_menu"
        return callback_setup(call)
    elif data == "setup_auto_defense_tz_menu":
        lang = conf.get("language", "uk")
        txt = _t(
            lang,
            "🌍 <b>Вибір часового поясу</b>\n\n"
            "Оберіть часовий пояс, за яким буде працювати авто-нагадування захисту.",
            "🌍 <b>Timezone selection</b>\n\n"
            "Choose the timezone for the auto defense reminder.",
        )
        markup = types.InlineKeyboardMarkup()
        tz_options = [
            (_t(lang, "UTC−12 — Лінія дат (Тихий океан)", "UTC−12 — Date Line (Pacific Ocean)"), "Etc/GMT+12"),
            (_t(lang, "UTC−08 (PST) — Лос-Анджелес, Ванкувер", "UTC−08 (PST) — Los Angeles, Vancouver"), "America/Los_Angeles"),
            (_t(lang, "UTC−07 (MST) — Денвер, Фенікс", "UTC−07 (MST) — Denver, Phoenix"), "America/Denver"),
            (_t(lang, "UTC−06 (CST) — Чикаго, Мехіко", "UTC−06 (CST) — Chicago, Mexico City"), "America/Chicago"),
            (_t(lang, "UTC−05 (EST) — Нью-Йорк, Торонто", "UTC−05 (EST) — New York, Toronto"), "America/New_York"),
            (_t(lang, "UTC−03 — Буенос-Айрес, Бразиліа", "UTC−03 — Buenos Aires, Brasília"), "America/Sao_Paulo"),
            (_t(lang, "UTC+00 (GMT) — Лондон, Дублін, Лісабон", "UTC+00 (GMT) — London, Dublin, Lisbon"), "Europe/London"),
            (_t(lang, "UTC+01 (CET) — Париж, Берлін, Рим", "UTC+01 (CET) — Paris, Berlin, Rome"), "Europe/Berlin"),
            (_t(lang, "UTC+02 (EET) — Київ, Афіни, Каїр", "UTC+02 (EET) — Kyiv, Athens, Cairo"), "Europe/Kyiv"),
            (_t(lang, "UTC+03 (MSK) — Стамбул, Ер-Ріяд", "UTC+03 (MSK) — Istanbul, Riyadh"), "Europe/Istanbul"),
            (_t(lang, "UTC+04 — Дубай, Баку", "UTC+04 — Dubai, Baku"), "Asia/Dubai"),
            (_t(lang, "UTC+05:30 (IST) — Делі, Мумбаї", "UTC+05:30 (IST) — Delhi, Mumbai"), "Asia/Kolkata"),
            (_t(lang, "UTC+07 — Бангкок, Джакарта", "UTC+07 — Bangkok, Jakarta"), "Asia/Bangkok"),
            (_t(lang, "UTC+08 (CST) — Пекін, Сінгапур, Гонконг", "UTC+08 (CST) — Beijing, Singapore, Hong Kong"), "Asia/Shanghai"),
            (_t(lang, "UTC+09 (JST) — Токіо, Сеул", "UTC+09 (JST) — Tokyo, Seoul"), "Asia/Tokyo"),
        ]
        for label, tz_id in tz_options:
            markup.row(
                types.InlineKeyboardButton(label, callback_data=f"setup_auto_defense_tz_{tz_id}")
            )
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "⬅️ Назад", "⬅️ Back"),
                callback_data="setup_auto_defense_menu",
            )
        )
        try:
            bot.edit_message_text(txt, call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
        except Exception:
            bot.send_message(call.message.chat.id, txt, parse_mode='HTML', reply_markup=markup)
        bot.answer_callback_query(call.id)
    elif data.startswith("setup_auto_defense_tz_"):
        tz_id = data.replace("setup_auto_defense_tz_", "", 1)
        conf["timezone"] = tz_id
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        call.data = "setup_auto_defense_menu"
        return callback_setup(call)
    elif data.startswith("setup_auto_defense_hour_menu_"):
        # Меню вибору години захисту (0–23) з пагінацією: 0–11 та 12–23.
        try:
            rest = data.replace("setup_auto_defense_hour_menu_", "", 1)
            parts = rest.split("_")
            slot_idx = int(parts[0])
            page = int(parts[2]) if len(parts) > 2 and parts[1] == "p" else int(parts[1][1:]) if len(parts) > 1 and parts[1].startswith("p") else 0
        except Exception:
            slot_idx = 0
            page = 0
        hours = conf.get("defense_hours") or []
        lang = conf.get("language", "uk")
        txt = _t(
            lang,
            "⏰ <b>Вибір години нагадування про захист</b>\n\n"
            "Натисни на годину, щоб додати її до списку (максимум 3).\n"
            "Якщо година вже була вибрана — вона буде видалена.",
            "⏰ <b>Select defense reminder hour</b>\n\n"
            "Tap an hour to add it to the list (max 3).\n"
            "If the hour is already selected, it will be removed.",
        )
        markup = types.InlineKeyboardMarkup()
        buttons = []
        start_h = 0 if page == 0 else 12
        end_h = 12 if page == 0 else 24
        for h in range(start_h, end_h):
            hh = f"{h:02d}:00"
            label = hh
            buttons.append(
                types.InlineKeyboardButton(
                    label,
                    callback_data=f"setup_auto_defense_hour_{h:02d}_{slot_idx}_p{page}",
                )
            )
        for i in range(0, len(buttons), 4):
            markup.row(*buttons[i:i+4])
        nav_buttons = []
        if page == 1:
            nav_buttons.append(
                types.InlineKeyboardButton(
                    _t(lang, "⬅️ 00–11", "⬅️ 00–11"),
                    callback_data=f"setup_auto_defense_hour_menu_{slot_idx}_p0",
                )
            )
        if page == 0:
            nav_buttons.append(
                types.InlineKeyboardButton(
                    _t(lang, "➡️ 12–23", "➡️ 12–23"),
                    callback_data=f"setup_auto_defense_hour_menu_{slot_idx}_p1",
                )
            )
        if nav_buttons:
            markup.row(*nav_buttons)
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "⬅️ Назад", "⬅️ Back"),
                callback_data="setup_auto_defense_menu",
            )
        )
        try:
            bot.edit_message_text(
                txt,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=markup,
                parse_mode="HTML",
            )
        except Exception:
            bot.send_message(call.message.chat.id, txt, parse_mode="HTML", reply_markup=markup)
        bot.answer_callback_query(call.id)
    elif data.startswith("setup_auto_defense_hour_"):
        try:
            rest = data.replace("setup_auto_defense_hour_", "", 1)
            parts = rest.split("_")
            hh_part = parts[0]
            slot_part = parts[1]
            h = int(hh_part)
            slot_idx = int(slot_part)
        except (ValueError, IndexError):
            bot.answer_callback_query(call.id)
            return
        hh = f"{h:02d}:00"
        hours = conf.get("defense_hours") or []
        if hh in hours:
            hours = [t for t in hours if t != hh]
        else:
            while len(hours) < slot_idx + 1:
                hours.append(None)
            hours[slot_idx] = hh
            new_hours = []
            for t in hours:
                if not t:
                    continue
                if t not in new_hours:
                    new_hours.append(t)
            hours = new_hours[:DEFENSE_HOUR_SLOTS]
        conf["defense_hours"] = hours
        clans[tag] = conf
        db["clans"] = clans
        save_db(db)
        call.data = "setup_auto_defense_menu"
        return callback_setup(call)
    elif data == "setup_status":
        # Підменю статусу/аналітики (локалізоване)
        lang = conf.get("language", "uk")
        txt = _t(
            lang,
            # UA
            (
                "📋 <b>Додаткове меню налаштування</b>\n\n"
                "<b>📊 Аналітика за сезон</b> — рейтинг гравців клану за поточний сезон (картинка).\n"
                "<b>📈 Аналітика за 5 тижнів</b> — те саме, що <code>/rating</code>: рейтинг за останні 5 тижнів лише для гравців, які зараз у складі (картинка).\n"
                "<b>🔔 Нагадування КВ</b> — надіслати повідомлення /check в основний чат клану.\n"
                "<b>⚔️ Статистика КВ</b> — текстова статистика поточної гонки (колоди, слава, середнє).\n"
                "<b>📖 Решта команд</b> — повний список команд бота (/help).\n"
                "<b>📡 Статус API</b> — останній успішний запит до Clash API, остання помилка (403/таймаут), планова перевірка.\n"
                "<b>📘 Тест гайд для сорука</b> — довгий текст команд і логіки для соруків (у приват боту).\n\n"
                "Обери, що саме показати:"
            ),
            # EN
            (
                "📋 <b>Additional setup menu</b>\n\n"
                "<b>📊 Season analytics</b> — clan player ranking for the current season (image).\n"
                "<b>📈 5‑week analytics</b> — same as <code>/rating</code>: last 5 CW weeks for the <b>current roster only</b> (image).\n"
                "<b>🔔 CW reminder</b> — send /check message to the clan main chat.\n"
                "<b>⚔️ CW statistics</b> — text stats for the current race (decks, fame, average).\n"
                "<b>📖 Other commands</b> — full bot command list (/help).\n"
                "<b>📡 API status</b> — last successful Clash API call, last error (403/timeout), scheduled probe.\n"
                "<b>📘 Staff guide (test)</b> — long staff/co-lead commands & logic guide (sent in PM).\n\n"
                "Choose what to show:"
            ),
        )
        markup = types.InlineKeyboardMarkup()
        # Верхній ряд: аналітика
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "📊 Аналітика за сезон", "📊 Season analytics"),
                callback_data="setup_status_analytics_season",
            ),
            types.InlineKeyboardButton(
                _t(lang, "📈 Аналітика за 5 тижнів", "📈 Analytics (5 weeks)"),
                callback_data="setup_status_analytics_5w",
            ),
        )
        # Другий ряд: нагадування КВ + статистика КВ
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "🔔 Нагадування КВ", "🔔 CW reminder"),
                callback_data="setup_status_check",
            ),
            types.InlineKeyboardButton(
                _t(lang, "⚔️ Статистика КВ", "⚔️ CW statistics"),
                callback_data="setup_status_cw_stats",
            ),
        )
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "📡 Статус API Clash", "📡 Clash API status"),
                callback_data="setup_status_api",
            ),
        )
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "📘 Тест гайд для сорука", "📘 Staff guide (test)"),
                callback_data="setup_status_staff_guide",
            ),
        )
        # Нижній ряд: решта команд + назад
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "📖 Решта команд", "📖 Other commands"),
                callback_data="setup_status_help",
            ),
            types.InlineKeyboardButton(
                _t(lang, "⬅️ Назад", "⬅️ Back"),
                callback_data="setup_back_main",
            ),
        )
        try:
            bot.edit_message_text(txt, call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
        except Exception:
            bot.send_message(call.message.chat.id, txt, parse_mode='HTML', reply_markup=markup)
        bot.answer_callback_query(call.id)
    elif data == "setup_status_staff_guide":
        clan_lang = conf.get("language", "uk")
        if clan_lang not in ("uk", "en"):
            clan_lang = "uk"
        bot.answer_callback_query(
            call.id,
            tr(clan_lang, "📩 Надсилаю гайд у приват…", "📩 Sending guide in private…"),
        )
        if send_staff_soruky_guide_to_user(call.from_user.id, lang=clan_lang):
            pass
        else:
            try:
                pending = db.get("pending_staff_guide") or {}
                pending[str(call.from_user.id)] = clan_lang
                db["pending_staff_guide"] = pending
                save_db(db)
            except Exception as e:
                logger.error(f"pending_staff_guide save error: {e}")
            try:
                bot.send_message(
                    call.message.chat.id,
                    tr(clan_lang, STAFF_GUIDE_HINT, STAFF_GUIDE_HINT_EN),
                    reply_to_message_id=call.message.message_id,
                    parse_mode="HTML",
                )
            except Exception:
                pass
    elif data == "setup_status_analytics_season":
        # Викликаємо /analytics (аналітика за сезон)
        lang = conf.get("language", "uk")
        _answer_callback_query_safe(call.id, command_busy_analytics(lang))
        try:
            fake_msg = SimpleNamespace(
                chat=call.message.chat,
                from_user=call.from_user,
                message_id=call.message.message_id,
            )
            analytics_cmd(fake_msg)
        except Exception as e:
            logger.error(f"setup_status_analytics_season error: {e}")
    elif data == "setup_status_analytics_5w":
        # Викликаємо /del_analytics_curr (рейтинг 5 тижнів — актуальний склад)
        lang = conf.get("language", "uk")
        _answer_callback_query_safe(call.id, command_busy_chart(lang))
        try:
            fake_msg = SimpleNamespace(
                chat=call.message.chat,
                from_user=call.from_user,
                message_id=call.message.message_id,
            )
            del_analytics_curr_cmd(fake_msg)
        except Exception as e:
            logger.error(f"setup_status_analytics_5w error: {e}")
    elif data == "setup_status_check":
        # Викликаємо /check (нагадування КВ) у основному чаті клану
        lang = conf.get("language", "uk")
        _answer_callback_query_safe(
            call.id,
            _t(lang, "⏳ Надсилаю нагадування в основний чат…", "⏳ Sending reminder to main chat…"),
        )
        try:
            clans = db.get("clans", {}) or {}
            main_conf = clans.get(tag) or {}
            main_chat_id = main_conf.get("main_chat_id") or call.message.chat.id
            fake_msg = SimpleNamespace()
            fake_msg.chat = SimpleNamespace()
            fake_msg.chat.id = main_chat_id
            fake_msg.from_user = call.from_user
            fake_msg.text = "/check"
            check_cmd(fake_msg)
        except Exception as e:
            logger.error(f"setup_status_check error: {e}")
    elif data == "setup_status_cw_stats":
        # Викликаємо /cw_stats (текстова статистика поточної гонки)
        lang = conf.get("language", "uk")
        _answer_callback_query_safe(
            call.id,
            tr(
                lang,
                "⏳ Збираю статистику КВ — зачекайте хвильку.",
                "⏳ Collecting CW stats — please wait a moment.",
            ),
        )
        try:
            fake_msg = SimpleNamespace(
                chat=call.message.chat,
                from_user=call.from_user,
                message_id=call.message.message_id,
                text="/cw_stats",
            )
            cw_stats_cmd(fake_msg)
        except Exception as e:
            logger.error(f"setup_status_cw_stats error: {e}")
    elif data == "setup_status_help":
        # Викликаємо /help (решта команд)
        try:
            fake_msg = SimpleNamespace()
            fake_msg.chat = call.message.chat
            fake_msg.from_user = call.from_user
            help_cmd(fake_msg)
        except Exception as e:
            logger.error(f"setup_status_help error: {e}")
        bot.answer_callback_query(call.id)
    elif data == "setup_status_api":
        lang = conf.get("language", "uk")
        txt = format_api_status_html(conf)
        markup = types.InlineKeyboardMarkup()
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "🔄 Оновити", "🔄 Refresh"),
                callback_data="setup_status_api",
            ),
        )
        markup.row(
            types.InlineKeyboardButton(
                _t(lang, "⬅️ Назад", "⬅️ Back"),
                callback_data="setup_status",
            ),
        )
        ok_toast = _t(lang, "✅ Дані оновлено", "✅ Updated")
        try:
            bot.edit_message_text(
                txt,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=markup,
                parse_mode="HTML",
            )
            bot.answer_callback_query(call.id, ok_toast)
        except Exception as e:
            desc = (getattr(e, "description", None) or str(e)).lower()
            # Той самий текст, що вже на екрані — Telegram не дає edit; не шлемо нове повідомлення
            if "message is not modified" in desc or "message_not_modified" in desc:
                bot.answer_callback_query(call.id, ok_toast)
            else:
                logger.warning("setup_status_api edit_message_text failed: %s", e)
                try:
                    bot.send_message(call.message.chat.id, txt, parse_mode="HTML", reply_markup=markup)
                except Exception as send_e:
                    logger.warning("setup_status_api send_message failed: %s", send_e)
                bot.answer_callback_query(call.id)

# === КОМАНДА /DEL_ANALYTICS (З ДВОМА ПОКАЗНИКАМИ) ===

def _send_chart_photo_pages(chat_id, images, caption, delay, lang="uk", reply_markup=None):
    """
    Відправляє 1+ картинок; при посторінковому виводі — підпис на кожній. delay=None — не видаляти.
    `reply_markup` — лише під ОСТАННЬОЮ сторінкою (кнопка одна на весь рейтинг).
    """
    if not images:
        return False
    total = len(images)
    sent = []
    for i, img in enumerate(images, 1):
        cap = caption
        if total > 1:
            cap += tr(
                lang,
                f"\n📄 Сторінка <b>{i}/{total}</b>",
                f"\n📄 Page <b>{i}/{total}</b>",
            )
        msg = bot.send_photo(chat_id, img, caption=cap, parse_mode="HTML",
                             reply_markup=reply_markup if i == total else None)
        sent.append(msg)
        if delay is not None:
            threading.Thread(
                target=delete_msg_later, args=(chat_id, msg.message_id, delay)
            ).start()
    return sent or True


def send_analytics_images_dm(user_id, conf, lang, kind):
    """
    Картинка рейтингу або сезону — в приват тому, хто натиснув у застосунку.

    Ті самі картинки, що й у командах, щоб їх можна було переслати в чат. У
    приваті вони НЕ видаляються за годину, як у чаті клану: людина просила їх
    собі. Окремий потік: малювання займає кілька секунд, а черга застосунку
    мусить іти далі.
    """
    from . import archive_store
    from .rating_cache import refresh_clan

    clan_tag = conf.get("tag")
    clan_name = conf.get("name") or f"#{clan_tag}"
    clan_label = f"{clan_name} (#{clan_tag})"

    def _worker():
        try:
            if kind == "season":
                # Поточний сезон і лише актуальний склад — як у команді аналітики.
                season_id, leaderboard, total_weeks = get_analytics_leaderboard(clan_tag=clan_tag)
                if season_id is None:
                    bot.send_message(user_id, clash_official_api_unavailable_check(lang), parse_mode="HTML")
                    return
                try:
                    _cur = current_week_map(clan_tag, season_id)
                except Exception:  # noqa: BLE001
                    _cur = None
                images = create_analytics_images(season_id, leaderboard, total_weeks, clan_label=clan_label,
                                                 clan_tag=clan_tag, current=_cur, lang=lang) \
                    if (leaderboard or _cur) else []
                wk = tr(lang, "тиж.", "wk.")
                caption = (f"📊 {tr(lang, 'Сезон', 'Season')} {season_id} ({total_weeks} {wk})\n"
                           f"{format_clan_line_html(clan_name, clan_tag)}")
            else:
                # Картинку просять «зараз» — тож рахуємо заново, на актуальний склад,
                # і заразом оновлюємо таблицю в застосунку.
                refresh_clan(clan_tag)
                rec = archive_store.rating_for(clan_tag)
                images = create_rating_images(rec.get("rows") or [], clan_label=clan_label,
                                              thresholds=analytics_thresholds(conf)) \
                    if rec.get("rows") else []
                hint = tr(lang,
                          "\n(клан фінішував за 3 дні: колоди 4-го дня славу не дають і в «Аналітиці» не рахуються)",
                          "\n(the clan finished in 3 days: day-4 decks give no fame and are not counted in the score)") \
                    if rec.get("finished_by_3") else ""
                caption = (tr(lang, "📊 <b>Таблиця аналітики (актуальний склад, 5 тижнів)</b>",
                              "📊 <b>Analytics table (current roster, 5 weeks)</b>")
                           + f"\n{format_clan_line_html(clan_name, clan_tag)}{hint}")
                period_line = format_del_analytics_period_caption_line(lang, rec.get("period_meta") or {})
                if period_line:
                    caption += "\n" + period_line
            if not images:
                bot.send_message(user_id, tr(lang, "⚠️ Для картинки поки немає даних.",
                                             "⚠️ No data for the picture yet."))
                return
            total = len(images)
            for i, img in enumerate(images, 1):
                cap = caption + (tr(lang, f"\n📄 Сторінка <b>{i}/{total}</b>",
                                    f"\n📄 Page <b>{i}/{total}</b>") if total > 1 else "")
                bot.send_photo(user_id, img, caption=cap, parse_mode="HTML")
        except Exception as e:  # noqa: BLE001 — потік не має падати мовчки
            logger.warning("send_analytics_images_dm(%s, %s): %s", user_id, kind, e)

    threading.Thread(target=_worker, name="analytics-dm", daemon=True).start()


@admin_required
def del_analytics_cmd(message):
    """
    Рейтинг за останні 5 тижнів КВ для КОНКРЕТНОГО клану (клан чату).
    Показує:
    - СУМУ (total_sum) за реальні тижні
    - АНАЛІТИКУ (analytics) за формулою (середнє × 5 / 100)

    Враховує всіх гравців, які грали ці КВ (навіть якщо вже вийшли з клану).
    """
    lang = get_clan_language_for_chat(message.chat.id)
    busy_id = heavy_command_busy_reply(message, command_busy_chart(lang))
    try:
        conf = get_clan_config_by_chat(message.chat.id)
        if not conf:
            bot.reply_to(
                message,
                tr(
                    lang,
                    "⚙️ Спочатку налаштуй клан командою:\n/set_clan #TAG",
                    "⚙️ Set up the clan first:\n/set_clan #TAG",
                ),
                parse_mode="HTML",
            )
            return
        lang = conf.get("language") or "uk"
        if not is_module_enabled(conf, "analytics"):
            _reply_module_disabled(message, lang)
            return
        clan_tag = conf.get("tag")
        clan_name = conf.get("name") or f"#{clan_tag}"

        # Отримуємо дані для цього клану
        stats, period_meta = get_historical_score_data(clan_tag=clan_tag)

        if not stats:
            bot.reply_to(
                message,
                tr(lang, "❌ Недостатньо даних у логах клану.", "❌ Not enough data in the clan river race log."),
            )
            return

        clan_label = f"{clan_name} (#{clan_tag})"
        images = create_rating_images(stats, clan_label=clan_label, thresholds=analytics_thresholds(conf))

        if images:
            finished_by_3, _, _, _ = cw_finished_by_3_days_for_analytics(clan_tag)
            hint = (
                tr(
                    lang,
                    "\n(клан фінішував за 3 дні: колоди 4-го дня славу не дають і в «Аналітиці» не рахуються)",
                    "\n(the clan finished in 3 days: day-4 decks give no fame and are not counted in the score)",
                )
                if finished_by_3
                else ""
            )
            conf_line = get_clan_config_by_chat(message.chat.id) or conf
            period_line = format_del_analytics_period_caption_line(lang, period_meta)
            caption = (
                tr(
                    lang,
                    "📊 <b>Рейтинг гравців (останні 5 тижнів)</b>",
                    "📊 <b>Player rating (last 5 weeks)</b>",
                )
                + "\n"
                f"{format_clan_line_html(clan_name, clan_tag)}\n"
                f"{format_clan_db_last_persist_line_html(conf_line)}{hint}"
            )
            if period_line:
                caption += "\n" + period_line
            _send_chart_photo_pages(message.chat.id, images, caption, ANALYTICS_MSG_DELAY, lang)
        else:
            bot.reply_to(
                message,
                tr(lang, "❌ Помилка створення графіку.", "❌ Could not build the chart."),
            )
    except Exception as e:
        logger.exception("del_analytics_cmd")
        if _is_connection_error(e):
            reply_transport_overload_hint(message, log_label="del_analytics_cmd", lang=lang)
        else:
            try:
                bot.reply_to(
                    message,
                    tr(lang, "⚠️ Помилка при виконанні /del_analytics: ", "⚠️ Error running /del_analytics: ")
                    + str(e)[:200],
                    parse_mode="HTML",
                )
            except Exception:
                pass
    finally:
        heavy_command_clear_busy(message.chat.id, busy_id)


def _del_analytics_curr_cmd_impl(message):
    """
    Рейтинг за останні 5 тижнів КВ ТІЛЬКИ ДЛЯ АКТУАЛЬНИХ гравців клану (які зараз у складі).

    Логіка:
    - Беремо ті ж самі дані, що й /del_analytics (останні 5 тижнів).
    - Отримуємо поточний склад клану через API /members.
    - Фільтруємо рейтинг так, щоб залишились лише гравці, які зараз у клані.
    """
    conf = get_clan_config_by_chat(message.chat.id)
    lang = conf.get("language") or "uk" if conf else "uk"
    if not conf:
        bot.reply_to(
            message,
            tr(
                lang,
                "⚙️ Спочатку налаштуй клан командою:\n/set_clan #TAG",
                "⚙️ Set up the clan first:\n/set_clan #TAG",
            ),
            parse_mode="HTML",
        )
        return
    if not is_module_enabled(conf, "analytics"):
        _reply_module_disabled(message, lang)
        return
    clan_tag = conf.get("tag")
    clan_name = conf.get("name") or f"#{clan_tag}"

    filtered, period_meta = get_del_analytics_curr_stats(clan_tag)
    # ▲▼ рух за тиждень (clan_bot/rating_moves.py) — колонка «±» на картинці, коли є з чим порівняти.
    try:
        from . import rating_moves

        if filtered:
            rating_moves.remember(clan_tag, filtered, period_meta)
            rating_moves.attach(clan_tag, filtered, period_meta)
    except Exception as e:  # noqa: BLE001
        logger.info("rating: рух за тиждень: %s", e)
    if not filtered:
        bot.reply_to(
            message,
            tr(
                lang,
                "❌ Не вдалося отримати поточний склад клану (API і БД порожні).",
                "❌ Could not load current roster (API and DB empty).",
            ),
        )
        return
    finished_3day, _, _, _ = cw_finished_by_3_days_for_analytics(clan_tag)

    clan_label = f"{clan_name} (#{clan_tag})"
    images = create_rating_images(filtered, clan_label=clan_label, thresholds=analytics_thresholds(conf))
    if images:
        hint = (
            tr(
                lang,
                "\n(клан фінішував за 3 дні: колоди 4-го дня славу не дають і в «Аналітиці» не рахуються)",
                "\n(the clan finished in 3 days: day-4 decks give no fame and are not counted in the score)",
            )
            if finished_3day
            else ""
        )
        conf_line = get_clan_config_by_chat(message.chat.id) or conf
        period_line = format_del_analytics_period_caption_line(lang, period_meta)
        caption = (
            tr(
                lang,
                "📊 <b>Рейтинг актуальних гравців (останні 5 тижнів)</b>",
                "📊 <b>Current roster rating (last 5 weeks)</b>",
            )
            + "\n"
            f"{format_clan_line_html(clan_name, clan_tag)}\n"
            f"{format_clan_db_last_persist_line_html(conf_line)}{hint}"
        )
        if period_line:
            caption += "\n" + period_line
        # Рейтинг актуального складу лишається в чаті назавжди (користувач, 02.10.2026): на нього посилаються
        # весь тиждень. Решта аналітики, як і доти, зникає за годину.
        # «📖 Як читати аналітику» (12.10.2026, власник): таблиця «аналітика → медалі» з межами клану.
        _kb = types.InlineKeyboardMarkup()
        _kb.add(types.InlineKeyboardButton(tr(lang, "📖 Як читати аналітику", "📖 How to read analytics"),
                                           callback_data="anl_scale"))
        _sent = _send_chart_photo_pages(message.chat.id, images, caption, None, lang, reply_markup=_kb)
        # Відповідь числами на цю картинку — «Успішність гравців» (numbered_reply, 06.10.2026).
        try:
            from . import numbered_reply

            _stats = {}
            for _r in filtered:
                _wp = int(_r.get("weeks_played") or 0)
                _stats[normalize_tag(_r.get("tag") or "")] = [
                    round(float(_r.get("analytics") or 0), 1),
                    round(rating_row_per_week(_r)) if _wp else None, int(_r.get("level") or 0)]
            if isinstance(_sent, list) and numbered_reply.remember(
                    db, message.chat.id, _sent, clan_tag, [_r.get("tag") for _r in filtered], stats=_stats):
                save_db(db)
        except Exception as e:
            logger.warning("rating: номери для відповіді: %s", e)
    else:
        bot.reply_to(
            message,
            tr(lang, "❌ Помилка створення графіку.", "❌ Could not build the chart."),
        )


@admin_required
def del_analytics_curr_cmd(message):
    lang = get_clan_language_for_chat(message.chat.id)
    busy_id = heavy_command_busy_reply(message, command_busy_chart(lang))
    try:
        return _del_analytics_curr_cmd_impl(message)
    except Exception as e:
        logger.exception("del_analytics_curr_cmd")
        if _is_connection_error(e):
            reply_transport_overload_hint(message, log_label="del_analytics_curr_cmd", lang=lang)
        else:
            try:
                bot.reply_to(
                    message,
                    tr(lang, "⚠️ Помилка при виконанні /rating: ", "⚠️ Error running /rating: ")
                    + str(e)[:200],
                    parse_mode="HTML",
                )
            except Exception:
                pass
    finally:
        heavy_command_clear_busy(message.chat.id, busy_id)


@admin_required
def set_clan_cmd(message):
    """
    Прив'язує поточний чат до клану альянсу та створює/оновлює конфіг цього клану.
    Формат: /set_clan #TAG [Назва клану]
    """
    # Безпека прив'язки клану:
    # - OWNER_ID завжди може виконати /set_clan
    # - в іншому разі перевіряємо, чи це перше прив'язування, або чи користувач є власником цього чату
    if not is_bot_owner(message.from_user.id):
        clans = db.get("clans", {}) or {}
        instances = db.get("bot_instances", {}) or {}
        chat_id_str = str(message.chat.id)
        # Якщо чат уже прив'язаний до якогось клану через bot_instances — змінювати може тільки OWNER_ID
        if chat_id_str in instances:
            send_temp_message(message.chat.id, "⛔️ Лише власник бота може змінювати клан для цього чату.", delay=SYS_MSG_DELAY)
            return
        # Якщо клан із цим тегом уже має main_chat_id — /set_clan для нього має робити лише OWNER_ID
        # (перенесення клану виконується вручну власником бота)
        from . import connect_clan

        if not connect_clan.is_tg_admin(bot, message.chat.id, message.from_user.id):
            send_temp_message(message.chat.id, "⛔️ Підключити клан може лише адміністратор цього чату.",
                              delay=SYS_MSG_DELAY)
            return
    try:
        parts = message.text.split()
        if len(parts) < 2:
            raise ValueError
        tag = normalize_tag(parts[1])
        custom_name = " ".join(parts[2:]).strip() if len(parts) > 2 else None

        # Унікальність прив'язки клану:
        # якщо цей clan_tag вже прив'язаний до іншого chat_id — звичайним адмінам забороняємо.
        instances = db.get("bot_instances", {}) or {}
        current_chat_id = str(message.chat.id)
        bound_chat_ids = [
            str(cid) for cid, t in instances.items()
            if normalize_tag(t) == tag and str(cid) != current_chat_id
        ]
        if bound_chat_ids and not is_bot_owner(message.from_user.id):
            admin_ref = get_name_from_id(OWNER_ID)
            tg_ref = (
                f"@{message.from_user.username}"
                if message.from_user.username
                else f"ID: {message.from_user.id}"
            )
            send_temp_message(
                message.chat.id,
                "⚠️ Цей клан вже підключений до іншого чату.\n\n"
                "Клан можна прив'язати лише один раз до чату.\n"
                f"Звернись до адміна {admin_ref}.\n"
                f"Вкажи, що підключаєш клан <code>#{tag}</code>, і твій Telegram: <code>{html.escape(tg_ref)}</code>.",
                delay=SYS_MSG_DELAY,
                parse_mode="HTML",
            )
            return

        info = clan_info_request(tag)
        if not info:
            send_temp_message(message.chat.id, f"❌ Клан з тегом #{tag} не знайдено через API.", delay=SYS_MSG_DELAY)
            return

        clan_name = custom_name or info.get("name") or f"#{tag}"

        clans = db.get("clans", {})
        existing = clans.get(tag, {})
        # За замовчуванням новий клан використовує поточний чат як main/log/reception,
        # поки адміністратор не переналаштує це через /setup або set_*_chat.
        clans[tag] = {
            "tag": tag,
            "name": clan_name,
            "main_chat_id": message.chat.id,
            "log_chat_id": existing.get("log_chat_id") or message.chat.id,
            "reception_chat_id": existing.get("reception_chat_id") or message.chat.id,
            "min_cw": existing.get("min_cw", MIN_CLAN_FAME_FOR_STATS),
            "language": existing.get("language", "uk"),
            "auto_check_enabled": existing.get("auto_check_enabled", True),
            "auto_defense_enabled": existing.get("auto_defense_enabled", True),
            # Приглушуємо mass-welcome/leave після первинної прив’язки.
            "welcome_suppressed_until": int(time.time()) + 360,
        }
        db["clans"] = clans

        if "bot_instances" not in db:
            db["bot_instances"] = {}
        db["bot_instances"][str(message.chat.id)] = tag
        save_db(db)

        # Одразу синхронізуємо склад нового клану (без вітальних повідомлень),
        # щоб /list та інші команди працювали без /sync
        try:
            sync_and_welcome_for_clan(clans[tag], suppress_welcome=True)
        except Exception as e:
            logger.error(f"auto sync after set_clan failed for {tag}: {e}")

        send_temp_message(
            message.chat.id,
            f"✅ Клан <b>{html.escape(clan_name)}</b> (<code>#{tag}</code>) прив'язаний до цього чату.",
            delay=SYS_MSG_DELAY,
            parse_mode='HTML',
        )
    except ValueError:
        send_temp_message(message.chat.id, "Формат: /set_clan #TAG [Назва]", delay=SYS_MSG_DELAY)
    except Exception as e:
        logger.error(f"set_clan_cmd error: {e}")
        send_temp_message(message.chat.id, "❌ Помилка при збереженні клану.", delay=SYS_MSG_DELAY)

@admin_required
def set_main_chat_cmd(message):
    """Позначає поточний чат як основний чат клану (для команд /cw_stats, /check тощо)."""
    if not is_super_admin(message.from_user.id, message.chat.id):
        send_temp_message(message.chat.id, "⛔️ Лише Супер-адміни можуть змінювати чати клану.", delay=SYS_MSG_DELAY)
        return
    tag = get_clan_tag_for_chat(message.chat.id)
    clans = db.get("clans", {})
    if tag not in clans:
        send_temp_message(message.chat.id, "⚠️ Спочатку налаштуй клан: /set_clan #TAG", delay=SYS_MSG_DELAY)
        return
    clans[tag]["main_chat_id"] = message.chat.id
    # Щоб команди працювали в цьому чаті одразу після /setup
    # (і щоб get_clan_config_by_chat його знаходив через bot_instances).
    db.setdefault("bot_instances", {})[str(message.chat.id)] = tag
    db["clans"] = clans
    save_db(db)
    send_temp_message(message.chat.id, "✅ Цей чат позначено як основний чат клану.", delay=SYS_MSG_DELAY)

@admin_required
def set_log_chat_cmd(message):
    """Позначає поточний чат як чат логів для клану (повідомлення для адмінів)."""
    if not is_super_admin(message.from_user.id, message.chat.id):
        send_temp_message(message.chat.id, "⛔️ Лише Супер-адміни можуть змінювати чати клану.", delay=SYS_MSG_DELAY)
        return
    tag = get_clan_tag_for_chat(message.chat.id)
    clans = db.get("clans", {})
    if tag not in clans:
        send_temp_message(message.chat.id, "⚠️ Спочатку налаштуй клан: /set_clan #TAG", delay=SYS_MSG_DELAY)
        return
    clans[tag]["log_chat_id"] = message.chat.id
    db.setdefault("bot_instances", {})[str(message.chat.id)] = tag
    db["clans"] = clans
    save_db(db)
    send_temp_message(message.chat.id, "✅ Цей чат позначено як лог-чат клану.", delay=SYS_MSG_DELAY)

@admin_required
def set_reception_chat_cmd(message):
    """Позначає поточний чат як приймальню клану (чат для рекрутингу)."""
    if not is_super_admin(message.from_user.id, message.chat.id):
        send_temp_message(message.chat.id, "⛔️ Лише Супер-адміни можуть змінювати чати клану.", delay=SYS_MSG_DELAY)
        return
    tag = get_clan_tag_for_chat(message.chat.id)
    clans = db.get("clans", {})
    if tag not in clans:
        send_temp_message(message.chat.id, "⚠️ Спочатку налаштуй клан: /set_clan #TAG", delay=SYS_MSG_DELAY)
        return
    clans[tag]["reception_chat_id"] = message.chat.id
    db.setdefault("bot_instances", {})[str(message.chat.id)] = tag
    db["clans"] = clans
    save_db(db)
    send_temp_message(message.chat.id, "✅ Цей чат позначено як приймальню клану.", delay=SYS_MSG_DELAY)

@admin_required
def set_cw_day_end_cmd(message):
    """
    Локальний час кінця бойового дня КВ для клану цього чату (типово 12:30).
    Впливає на /check, /cw_stats, тренувальні дні за розкладом, вікно знімка колод
    і межі бойових днів 1-4 — усе орієнтується саме на це значення.
    """
    tag = get_clan_tag_for_chat(message.chat.id)
    clans = db.get("clans", {})
    if not tag or tag not in clans:
        send_temp_message(message.chat.id, "⚠️ Спочатку налаштуй клан: /set_clan #TAG", delay=SYS_MSG_DELAY)
        return

    parts = (message.text or "").split(maxsplit=1)
    raw = parts[1].strip() if len(parts) > 1 else ""

    if raw.lower() in ("auto", "авто"):
        clans[tag]["cw_day_end_auto"] = True
        db["clans"] = clans
        save_db(db)
        send_temp_message(
            message.chat.id,
            "✅ Час кінця бойового дня бот визначатиме сам — за тим, коли гра справді перемикає день.",
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )
        return

    if raw.lower() in ("off", "reset", "скинути", "default"):
        clans[tag]["cw_day_end_auto"] = False
        clans[tag].pop("cw_day_end", None)
        db["clans"] = clans
        save_db(db)
        send_temp_message(
            message.chat.id,
            "✅ Час кінця бойового дня скинуто на типовий <b>12:30</b>.",
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )
        return

    hm = _parse_hm_string(raw)
    if not hm:
        current = clans[tag].get("cw_day_end") or "12:30 (типово)"
        from .clan_api import setting_enabled

        auto = setting_enabled(clans[tag], "cw_day_end_auto")
        send_temp_message(
            message.chat.id,
            f"📝 Поточний час кінця бойового дня КВ цього клану: <b>{current}</b>"
            + (" (🤖 визначає бот)" if auto else " (вручну)") + "\n\n"
            "Поставити вручну (бот перестане міняти сам), за локальним часом клану, наприклад:\n"
            "<code>/set_cw_day_end 12:50</code>\n\n"
            "Знову визначати автоматично: <code>/set_cw_day_end auto</code>",
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )
        return

    h, m = hm
    clans[tag]["cw_day_end"] = f"{h:02d}:{m:02d}"
    clans[tag]["cw_day_end_auto"] = False       # ручний час — бот його більше не міняє
    db["clans"] = clans
    save_db(db)
    send_temp_message(
        message.chat.id,
        f"✅ Час кінця бойового дня КВ для цього клану встановлено на <b>{h:02d}:{m:02d}</b>.\n"
        "Це одразу вплине на /check, /cw_stats, знімок колод і автонагадування.",
        delay=SYS_MSG_DELAY,
        parse_mode="HTML",
    )

@admin_required
def setup_cmd(message):
    """
    Інтерактивне налаштування клану через кнопки.
    Кроки:
      1) Обрати мову (uk/en)
      2) Позначити роль поточного чату (основний / лог / приймальня)
    Попередня умова: клан вже має бути прив'язаний через /set_clan.
    """
    if not is_super_admin(message.from_user.id, message.chat.id):
        send_temp_message(message.chat.id, "⛔️ Лише Супер-адміни можуть запускати майстер налаштування.", delay=SYS_MSG_DELAY)
        return
    tag = get_clan_tag_for_chat(message.chat.id)
    clans = db.get("clans", {})
    if tag not in clans:
        text = (
            "⚙️ Спочатку налаштуй клан командою:\n"
            "<code>/set_clan #TAG</code>"
        )
        send_temp_message(message.chat.id, text, delay=SYS_MSG_DELAY, parse_mode='HTML')
        return
    conf = clans[tag]
    text, markup = _build_setup_text_and_markup(conf, tag)
    bot.send_message(message.chat.id, text, reply_markup=markup, parse_mode='HTML')

@admin_required
def clan_status_cmd(message):
    """
    Показує поточний статус клану для цього чату:
    мову, основний чат, лог-чат, приймальню.
    """
    lang0 = get_clan_language_for_chat(message.chat.id)
    if not is_super_admin(message.from_user.id, message.chat.id):
        send_temp_message(
            message.chat.id,
            tr(lang0, "⛔️ Лише Супер-адміни можуть дивитись статус клану.", "⛔️ Only super-admins can view clan status."),
            delay=SYS_MSG_DELAY,
        )
        return
    tag = get_clan_tag_for_chat(message.chat.id)
    clans = db.get("clans", {})
    if tag not in clans:
        send_temp_message(
            message.chat.id,
            tr(
                lang0,
                "⚠️ Для цього чату ще не налаштований клан. Виконай /set_clan #TAG.",
                "⚠️ No clan linked to this chat. Run /set_clan #TAG.",
            ),
            delay=SYS_MSG_DELAY,
        )
        return
    conf = clans[tag]
    lang = conf.get("language", "uk")
    def _fmt_chat(cid, label):
        if not cid:
            return f"{label}: <i>{_t(lang, 'не налаштовано', 'not set')}</i>"
        try:
            chat = bot.get_chat(cid)
            title = chat.title or chat.username or str(cid)
            return f"{label}: {html.escape(title)}"
        except Exception:
            return f"{label}: <i>{_t(lang, 'невідомий чат', 'unknown chat')}</i>"
    auto_check = conf.get("auto_check_enabled", True)
    auto_defense = conf.get("auto_defense_enabled", True)
    on = _t(lang, "✅ увімкнено", "✅ on")
    off = _t(lang, "⬜ вимкнено", "⬜ off")
    lines = [
        tr(lang, "📋 <b>Статус клану</b>", "📋 <b>Clan status</b>"),
        "",
        format_clan_line_html(conf.get("name"), tag),
        _t(lang, "Мова:", "Language:")
        + f" <b>{'Українська' if lang == 'uk' else 'English'}</b>",
        "",
        _fmt_chat(conf.get("main_chat_id"), _t(lang, "🏠 Основний чат", "🏠 Main chat")),
        _fmt_chat(conf.get("log_chat_id"), _t(lang, "📜 Лог-чат", "📜 Log chat")),
        _fmt_chat(conf.get("reception_chat_id"), _t(lang, "🚪 Приймальня", "🚪 Reception")),
        "",
        f"{_t(lang, '📢 Авто-перевірка КВ:', '📢 Auto CW check:')} {on if auto_check else off}",
        f"{_t(lang, '🛡 Авто-нагадування захисту:', '🛡 Auto defense reminder:')} {on if auto_defense else off}",
        f"{_t(lang, '📣 Автотег боржників (КВ):', '📣 Auto-tag CW debtors:')} {on if conf.get('auto_tag_on_cw_reminder') else off}",
        f"{_t(lang, '📣 Автотег списку захисту:', '📣 Auto-tag defense list:')} {on if conf.get('auto_tag_on_defense_reminder') else off}",
    ]
    text = "\n".join(lines)
    send_temp_message(message.chat.id, text, delay=SYS_MSG_DELAY, parse_mode='HTML')

@admin_required
def api_status_cmd(message):
    """Останній успішний/невдалий запит до Clash API + планова перевірка."""
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        send_temp_message(
            message.chat.id,
            tr(
                get_clan_language_for_chat(message.chat.id),
                "⚠️ Для цього чату ще не налаштований клан. Виконай <code>/set_clan #TAG</code>.",
                "⚠️ No clan linked to this chat. Run <code>/set_clan #TAG</code>.",
            ),
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )
        return
    txt = format_api_status_html(conf)
    send_temp_message(message.chat.id, txt, delay=ADMINS_MSG_DELAY, parse_mode="HTML")

@bot.callback_query_handler(func=lambda call: call.data in ("onboard_lang_uk", "onboard_lang_en"))
def callback_onboard_lang(call):
    """Старі кнопки мови з привітань у групах — ведуть у нове підключення в групі."""
    from . import connect_group

    if not is_bot_owner(call.from_user.id) and not connect_group.can_act(call.from_user.id, call.message.chat.id):
        _answer_callback_query_safe(call.id, tr("uk", "Лише адміністратор чату.", "Chat admins only."))
        return
    _answer_callback_query_safe(call.id)
    connect_group.on_lang(call, "uk" if call.data == "onboard_lang_uk" else "en")

@admin_required
def set_reception_text_cmd(message):
    """
    Задає кастомний текст, який бот буде надсилати в цьому чаті при вході нових користувачів.
    Варіанти використання:
    1) /set_reception_text ТЕКСТ
    2) /set_reception_text у reply на повідомлення з потрібним текстом.

    Можна використовувати плейсхолдер {name} — він буде замінений на ім'я/нік нового користувача.
    """
    chat_id = message.chat.id
    text_arg = ""
    parts = message.text.split(maxsplit=1)
    if len(parts) > 1:
        text_arg = parts[1].strip()
    if not text_arg and message.reply_to_message and message.reply_to_message.text:
        text_arg = message.reply_to_message.text.strip()
    from . import reception

    if not text_arg:
        send_temp_message(
            chat_id,
            "Формат: <code>/set_reception_text ТЕКСТ</code> або як reply на повідомлення з текстом.\n"
            "Можна використовувати {name} — воно буде замінено на ім'я нового користувача.\n"
            f"Приклад: <code>/set_reception_text {html.escape(reception.EXAMPLE_UK)}</code>\n"
            "Повернути стандартне привітання: <code>/set_reception_text off</code>",
            delay=SYS_MSG_DELAY,
            parse_mode='HTML',
        )
        return
    reception_texts = db.get("reception_texts_by_chat") or {}
    if reception.is_reset(text_arg):
        reception_texts.pop(str(chat_id), None)
        db["reception_texts_by_chat"] = reception_texts
        save_db(db)
        send_temp_message(chat_id, "✅ Своє привітання прибрано — бот вітатиме стандартним.",
                          delay=SYS_MSG_DELAY)
        return
    reception_texts[str(chat_id)] = text_arg
    db["reception_texts_by_chat"] = reception_texts
    save_db(db)
    # Показуємо, як його побачить новачок: крива розмітка (< без тега) інакше з'ясувалась би
    # лише тоді, коли привітання мовчки не прийде.
    try:
        bot.send_message(
            chat_id,
            "✅ Привітання збережено. Так його побачить новачок:\n\n"
            + reception.fill_custom(text_arg, html.escape(message.from_user.first_name or "друже")),
            parse_mode='HTML',
            disable_web_page_preview=True,
        )
    except Exception as e:
        logger.info("set_reception_text: зразок у %s не пішов: %s", chat_id, e)
        send_temp_message(
            chat_id,
            "⚠️ Привітання збережено, але Telegram не приймає його розмітку — новачок його не отримає. "
            "Прибери символи &lt; і &gt; або закрий теги й надішли ще раз.",
            delay=SYS_MSG_DELAY,
            parse_mode='HTML',
        )

def _normalize_tg_handle(raw):
    """
    «https://t.me/demchess0», «t.me/demchess0», «demchess0» → «@demchess0» (20.10.2026: сорук вставив посилання,
    і бот не знайшов id у кеші, хоч людина там була, — шукав «https://t.me/demchess0»).
    """
    s = str(raw or "").strip()
    m = re.match(r"^(?:https?://)?(?:www\.)?(?:t|telegram)\.me/([A-Za-z0-9_]{4,32})/?$", s, re.I)
    if m:
        return "@" + m.group(1)
    if re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,31}", s):
        return "@" + s.lstrip("@")
    return s


def _user_id_from_linked_tg_field(tg_raw):
    """
    Поле players[].tg — зазвичай @username. Числовий id береться з users_cache
    (після будь-якого повідомлення гравця в чаті, /link reply або backfill у handlers_messages).
    Bot API не дозволяє надійно отримати user_id лише з публічного @username.
    """
    if not tg_raw or not isinstance(tg_raw, str):
        return None
    username_clean = tg_raw.lstrip("@").strip().lower()
    if not username_clean:
        return None
    return (db.get("users_cache") or {}).get(username_clean)


@admin_required
def link_cmd(message):
    """
    Прив'язати ігровий тег до Telegram-акаунта. ТІЛЬКИ адмін і вище.

    Доти перевірки не було ЖОДНОЇ, хоч команда й не показана в меню гравця:
    меню — це косметика, набрати команду може будь-хто. А теги однокланівців
    публічні (видно і в грі, і в /list), тож будь-який учасник чату міг
    відповісти на власне повідомлення командою `/link #ЧУЖИЙ_ТЕГ` і забрати
    чужий акаунт собі.

    Сьогодні ціна цього невелика — подати чужу «причину» й отримувати чужі
    нагадування. Але саме на цій прив'язці стоятиме доступ гравця до
    застосунку, і тоді вона стане ключем від даних клану.
    """
    _link_lang = get_clan_language_for_chat(message.chat.id)
    try:
        args = message.text.split()
        reply = message.reply_to_message
        # Reply на повідомлення гравця + /link #TAG — зберігаємо telegram_user_id (найнадійніше для /all)
        if reply and getattr(reply, "from_user", None) and len(args) >= 2:
            tag = normalize_tag(args[1])
            # Той самий шлях, що й відповідь словом «лінк» (clan_bot/link_reply.py): тег лише зі
            # складу цього клану, чужу прив'язку без підтвердження не перезаписуємо, є «Скасувати».
            if get_clan_config_by_chat(message.chat.id):
                from . import link_reply_bot

                link_reply_bot.handle(message, "link", tag=tag)
                return
            if tag not in db["players"]:
                send_temp_message(
                    message.chat.id,
                    tr(_link_lang, "❌ Тег не знайдено.", "❌ Tag not found."),
                    delay=SYS_MSG_DELAY,
                )
                return
            u = reply.from_user
            if getattr(u, "is_bot", False):
                send_temp_message(
                    message.chat.id,
                    tr(_link_lang, "❌ Не можна прив'язати бота.", "❌ Cannot link a bot."),
                    delay=SYS_MSG_DELAY,
                )
                return
            pl = db["players"][tag]
            pl["telegram_user_id"] = int(u.id)
            if getattr(u, "username", None):
                pl["tg"] = f"@{u.username}"
                db.setdefault("users_cache", {})[u.username.lower()] = u.id
            save_db(db)
            who = f"@{u.username}" if u.username else str(u.id)
            send_temp_message(
                message.chat.id,
                tr(_link_lang, f"✅ Прив'язано #{tag} → {who}", f"✅ Linked #{tag} → {who}"),
                delay=SYS_MSG_DELAY,
            )
            return
        if len(args) < 3:
            raise ValueError
        tag = normalize_tag(args[1])
        tg = _normalize_tg_handle(args[2])
        if tag in db["players"]:
            db["players"][tag]["tg"] = tg
            # Форма з @юзернеймом сама по собі дає лише РЯДОК — id немає, а без
            # нього не працюють ні /all, ні нагадування в приват. Але id часто
            # уже лежить у кеші: бот запам'ятовує його з кожного повідомлення,
            # яке бачить. Тоді прив'язка стає повноцінною одразу.
            uname = str(tg).strip().lstrip("@").lower()
            uid = (db.get("users_cache") or {}).get(uname)
            try:
                uid = int(uid) if uid is not None else None
            except (TypeError, ValueError):
                uid = None
            if not uid:
                # Бот ще не бачив цю людину — питаємо Telegram напряму (MTProto, 24.11.2026). Без ключів — None.
                from . import tg_resolve

                found = tg_resolve.resolve(uname)
                if found == "bot":
                    db["players"][tag].pop("tg", None)
                    save_db(db)
                    send_temp_message(message.chat.id, tr(_link_lang, f"❌ {tg} — це бот, а не гравець.",
                                                          f"❌ {tg} is a bot, not a player."), delay=SYS_MSG_DELAY)
                    return
                if isinstance(found, int):
                    uid = found
                    tg_resolve.remember(db, uname, uid)
            if uid:
                db["players"][tag]["telegram_user_id"] = uid
            save_db(db)
            # Різниця між надійною й крихкою прив'язкою мусить бути ВИДНА.
            # Доти обидві відповідали однаковим бадьорим «✅ Прив'язано», і
            # сорук не мав як дізнатись, що половина складу не тегається.
            if uid:
                # Коли все добре — просто «готово». Пояснювати, ЩО саме добре,
                # тут нема кому: сорук про це не питав, а зайвий текст робить
                # звичайну відповідь схожою на попередження.
                text = tr(
                    _link_lang,
                    f"✅ Прив'язано: {tg}",
                    f"✅ Linked: {tg}",
                )
            else:
                # Кнопка «Це я» (24.11.2026): згадка @ніка сповістить людину, натиснути може лише власник цього
                # юзернейму — і бот побачить її id. Повідомлення живе добу, а не хвилину: людина може й не
                # бути в мережі.
                text = tr(
                    _link_lang,
                    f"⚠️ {tg}, тебе прив'язали до <code>#{tag}</code>, але бот ще не знає твій Telegram. "
                    "Натисни кнопку нижче — і прив'язку буде завершено (теги /all, нагадування).",
                    f"⚠️ {tg}, you were linked to <code>#{tag}</code>, but the bot does not know your Telegram "
                    "yet. Tap the button below to finish linking (/all mentions, reminders).",
                )
                kb = types.InlineKeyboardMarkup()
                kb.add(types.InlineKeyboardButton(tr(_link_lang, "🎮 Це я", "🎮 That's me"),
                                                  callback_data=f"{LINK_ME_CB}{tag}"))
                send_temp_message(message.chat.id, text, delay=LINK_ME_TTL_SEC, parse_mode="HTML",
                                  reply_markup=kb)
                return
            send_temp_message(
                message.chat.id, text, delay=SYS_MSG_DELAY, parse_mode="HTML",
            )
        else:
            send_temp_message(
                message.chat.id,
                tr(_link_lang, "❌ Тег не знайдено.", "❌ Tag not found."),
                delay=SYS_MSG_DELAY,
            )
    except Exception:
        send_temp_message(
            message.chat.id,
            tr(
                _link_lang,
                "Формат: <code>/link #TAG @username</code> або reply на повідомлення гравця + <code>/link #TAG</code>",
                "Usage: <code>/link #TAG @username</code> or reply to the player’s message + <code>/link #TAG</code>",
            ),
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )


LINK_ME_CB = "lnkme:"
LINK_ME_TTL_SEC = 24 * 3600


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith(LINK_ME_CB))
def callback_link_me(call):
    """
    «🎮 Це я» під прив'язкою за @юзернеймом: id бере лише людина з ТИМ САМИМ юзернеймом, що й у прив'язці.
    Чужий дотик нічого не змінює — інакше будь-хто забрав би собі чужу прив'язку.
    """
    tag = normalize_tag(call.data[len(LINK_ME_CB):])
    lang = get_clan_language_for_chat(call.message.chat.id)
    p = (db.get("players") or {}).get(tag) or {}
    want = str(p.get("tg") or "").strip().lstrip("@").lower()
    mine = str(call.from_user.username or "").lower()
    if not want:
        return bot.answer_callback_query(call.id, tr(lang, "Цю прив'язку вже змінили.", "This link has changed."),
                                         show_alert=True)
    if mine != want:
        return bot.answer_callback_query(call.id, tr(
            lang, f"Ця кнопка — для @{want}. Якщо це ти, але юзернейм інший, попроси сорука відповісти на твоє "
                  "повідомлення словом «лінк».",
            f"This button is for @{want}. If it is you with another username, ask a co-leader to reply to your "
            "message with «лінк»."), show_alert=True)
    p["telegram_user_id"] = int(call.from_user.id)
    db.setdefault("users_cache", {})[mine] = int(call.from_user.id)
    save_db(db)
    logger.info("link: «Це я» #%s → %s (@%s)", tag, call.from_user.id, mine)
    bot.answer_callback_query(call.id, tr(lang, "✅ Готово!", "✅ Done!"))
    try:
        bot.edit_message_text(tr(lang, f"✅ Прив'язано повністю: @{html.escape(call.from_user.username)} ↔ "
                                       f"<b>{html.escape(p.get('name') or '')}</b> <code>#{tag}</code>",
                                 f"✅ Fully linked: @{html.escape(call.from_user.username)} ↔ "
                                 f"<b>{html.escape(p.get('name') or '')}</b> <code>#{tag}</code>"),
                              call.message.chat.id, call.message.message_id, parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logger.debug("link: «Це я» редагування: %s", e)
    try:
        threading.Thread(target=delete_msg_later, args=(call.message.chat.id, call.message.message_id, SYS_MSG_DELAY),
                         daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


@admin_required
@admin_required
def unlink_cmd(message):
    """Зняти прив'язку. Теж лише адмін: інакше її міг би зняти будь-хто."""
    """Знімає прив'язку Telegram з ігрового тегу (поля tg та telegram_user_id)."""
    conf = get_clan_config_by_chat(message.chat.id)
    lang = (conf.get("language") if conf else None) or get_clan_language_for_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr(
                lang,
                "⚠️ Спочатку налаштуй клан: /set_clan #TAG",
                "⚠️ Set up the clan first: /set_clan #TAG",
            ),
        )
        return
    clan_tag = conf.get("tag")
    try:
        args = message.text.split()
        if len(args) < 2:
            raise ValueError
        tag = normalize_tag(args[1])
        if tag not in db["players"]:
            send_temp_message(
                message.chat.id,
                tr(lang, "❌ Тег не знайдено в базі.", "❌ Tag not found in the database."),
                delay=SYS_MSG_DELAY,
            )
            return
        pl = db["players"][tag]
        if pl.get("clan_tag") != clan_tag:
            send_temp_message(
                message.chat.id,
                tr(
                    lang,
                    "❌ Цей ігровий тег не зі складу клану, прив'язаного до цього чату.",
                    "❌ This player tag is not on the roster of the clan linked to this chat.",
                ),
                delay=SYS_MSG_DELAY,
            )
            return
        if not pl.get("tg") and not pl.get("telegram_user_id"):
            send_temp_message(
                message.chat.id,
                tr(lang, "ℹ️ Для цього тега немає прив'язки до Telegram.", "ℹ️ This tag has no Telegram link."),
                delay=SYS_MSG_DELAY,
            )
            return
        pl["tg"] = None
        pl.pop("telegram_user_id", None)
        save_db(db)
        send_temp_message(
            message.chat.id,
            tr(lang, f"✅ Прив'язку знято: <code>#{tag}</code>", f"✅ Unlinked: <code>#{tag}</code>"),
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )
    except Exception:
        send_temp_message(
            message.chat.id,
            tr(
                lang,
                "Формат: <code>/unlink #TAG</code>",
                "Usage: <code>/unlink #TAG</code>",
            ),
            delay=SYS_MSG_DELAY,
            parse_mode="HTML",
        )


@admin_required
def all_cmd(message):
    """
    Тегає тільки тих гравців клану, хто є в поточному чаті.
    Використовує перевірку через Telegram API.
    """
    conf = get_clan_config_by_chat(message.chat.id)
    if not conf:
        bot.reply_to(
            message,
            tr(
                get_clan_language_for_chat(message.chat.id),
                "⚠️ Спочатку налаштуй клан: /set_clan #TAG",
                "⚠️ Set up the clan first: /set_clan #TAG",
            ),
        )
        return
    clan_tag = conf.get("tag")
    lang = conf.get("language") or "uk"

    roster_players = [
        p
        for p in db["players"].values()
        if (p.get("tg") or p.get("telegram_user_id"))
        and p.get("in_clan")
        and p.get("clan_tag") == clan_tag
    ]
    if not roster_players:
        return

    chat_members_users = []  # список User об'єктів (хто в чаті)
    seen_telegram_ids = set()
    # Кого не вийде згадати через id. Доти таких просто пропускали — мовчки, і
    # людина не отримувала скликання взагалі, хоч і сиділа в чаті. На бойовій
    # базі це 16 із 262: ті, хто ніколи нічого не написав, тож бот не бачив
    # їхнього id. Їх згадаємо звичайним текстом: @юзернейм у повідомленні
    # Telegram сам перетворює на справжню згадку зі сповіщенням.
    text_only = []

    for p in roster_players:
        try:
            user_id = p.get("telegram_user_id")
            try:
                user_id = int(user_id) if user_id is not None else None
            except (TypeError, ValueError):
                user_id = None
            if not user_id:
                user_id = _user_id_from_linked_tg_field(p.get("tg"))
            if not user_id:
                uname = str(p.get("tg") or "").strip().lstrip("@")
                if uname:
                    text_only.append(uname)
                continue
            try:
                member = bot.get_chat_member(message.chat.id, user_id)
                if member.status not in ["left", "kicked"]:
                    tid = member.user.id
                    if tid not in seen_telegram_ids:
                        seen_telegram_ids.add(tid)
                        chat_members_users.append(member.user)
            except Exception:
                continue
        except Exception as e:
            logger.debug("Error checking roster member: %s", e)
            continue

    if not chat_members_users and not text_only:
        bot.send_message(
            message.chat.id,
            tr(
                lang,
                "⚠️ Нікого з прив'язкою не вдалося згадати в цьому чаті (немає id, не той клан або учасник не в групі). "
                "Подивись /list; надійно: reply на повідомлення гравця + <code>/link #TAG</code> або нехай напише тут хоч раз.",
                "⚠️ No linked roster members could be mentioned here (missing id, wrong clan, or user not in this chat). "
                "Check /list; reliable fix: reply to their message + <code>/link #TAG</code>, or they post here once.",
            ),
            parse_mode="HTML",
        )
        return

    name = message.from_user.first_name or message.from_user.username or tr(lang, "Хтось", "Someone")
    # Як у «Зазивали» (власник, 20.10.2026): /all відповіддю на оголошення — кожна частина скликання теж іде
    # відповіддю на НЬОГО (у кожному сповіщенні видно, куди кличуть), без «частина 1/N»: перша — «X запустив
    # скликання» + емодзі, середні — лише емодзі, остання — емодзі + «Скликання завершено». Саму команду прибираємо.
    target = getattr(message, "reply_to_message", None)
    reply_to = target.message_id if target else None
    try:
        bot.delete_message(message.chat.id, message.message_id)
    except Exception:  # noqa: BLE001 — немає права видаляти: команда просто лишиться
        pass
    total_chunks = max(1, (len(chat_members_users) + ALL_MEMBERS_CHUNK_SIZE - 1) // ALL_MEMBERS_CHUNK_SIZE)
    emoji_off = 0
    for ci in range(total_chunks):
        chunk = chat_members_users[ci * ALL_MEMBERS_CHUNK_SIZE : (ci + 1) * ALL_MEMBERS_CHUNK_SIZE]
        intro = tr(lang, f"{name} запустив скликання.\n\n", f"{name} started a summon.\n\n") if ci == 0 else ""
        outro = tr(lang, "\n\nСкликання завершено.", "\n\nSummon complete.") if ci == total_chunks - 1 else ""
        text, entities = build_summon_text_with_mention_entities(
            chunk, intro, outro, emoji_index_start=emoji_off
        )
        emoji_off += len(chunk)
        _summon_send(message.chat.id, text, reply_to, entities=entities)

    if text_only:
        # Окремим повідомленням, а не в тому самому: там згадки стоять на
        # емодзі через entities, і домішати до них звичайний текст означало б
        # рахувати зміщення в UTF-16 ще й для нього. Тут ціна помилки — чужа
        # згадка не туди, тож простіше й надійніше окремо.
        _summon_send(
            message.chat.id,
            tr(
                lang,
                "➕ Ще, за @юзернеймом: " + " ".join("@" + u for u in text_only),
                "➕ Also, by @username: " + " ".join("@" + u for u in text_only),
            ),
            reply_to,
            disable_web_page_preview=True,
        )


def _summon_send(chat_id, text, reply_to=None, **kw):
    """Частина скликання — відповіддю на оголошення; оголошення вже видалили — просто в чат."""
    if reply_to:
        try:
            return bot.send_message(chat_id, text, reply_to_message_id=reply_to, **kw)
        except Exception as e:  # noqa: BLE001
            logger.info("all: відповідь на %s не вдалась (%s) — шлю без неї", reply_to, e)
    return bot.send_message(chat_id, text, **kw)


# ==========================================
# 🤝 ЗАПРОШЕННЯ В АЛЬЯНС
# ==========================================
#
# Приймає людина, а вступає КЛАН — і саме тому тут дві дії, а не одна. Спершу
# питаємо, від чийого імені вона говорить: у соруків бувають ролі в кількох
# чатах, і мовчазне «взяв перший-ліпший» приєднало б не той клан. Скасувати це
# потім може лише власник альянсу руками.


def _clans_i_can_speak_for(user_id):
    """
    Клани, від імені яких ця людина може приймати рішення.

    Право те саме, що й у застосунку — роль у чаті клану (has_clan_chat_role),
    а не глобальні списки адмінів. Інакше глобальний адмін заводив би в альянс
    клани, до яких не має жодного стосунку.
    """
    out = {}
    for cid, tag in (db.get("bot_instances") or {}).items():
        t = normalize_tag(tag)
        if not t or t in out:
            continue
        try:
            if not has_clan_chat_role(int(user_id), int(cid)):
                continue
        except (TypeError, ValueError):
            continue
        conf = (db.get("clans") or {}).get(t)
        if not conf:
            continue
        aid, _ = alliance_for_clan(t)
        out[t] = {"tag": t, "name": conf.get("name") or ("#" + t), "alliance_id": aid}
    return out


def _alliance_invite_offer(message, code):
    """Показати, куди кличуть, і спитати, від імені якого клану приймаємо."""
    uid = message.from_user.id
    lang = get_private_chat_ui_lang(uid, getattr(message.from_user, "language_code", None))

    def say(text):
        bot.send_message(message.chat.id, text, parse_mode="HTML")

    rec = alliance_invites.find(code)
    st = alliance_invites.state(rec)
    if st != "ok":
        say({
            "gone": tr(lang, "🔗 Такого запрошення немає.",
                       "🔗 No such invitation."),
            "used": tr(lang, "🔗 Це запрошення вже використали. Попроси нове.",
                       "🔗 This invitation has already been used. Ask for a new one."),
            "revoked": tr(lang, "🔗 Це запрошення відкликали.",
                          "🔗 This invitation was revoked."),
            "expired": tr(lang, "🔗 Термін дії запрошення минув — воно живе 7 днів.",
                          "🔗 The invitation has expired — they last 7 days."),
        }[st])
        return

    arec = alliance_by_id(rec.get("alliance_id")) or {}
    aname = arec.get("name") or tr(lang, "альянс", "alliance")
    members = ", ".join(
        (t.get("name") or ("#" + str(t.get("tag"))))
        for t in reversed(arec.get("clans") or [])
    )

    mine = _clans_i_can_speak_for(uid)
    free = [c for c in mine.values() if not c["alliance_id"]]

    head = tr(
        lang,
        "🤝 Тебе запрошують у альянс <b>{}</b>.".format(html.escape(aname)),
        "🤝 You are invited to the <b>{}</b> alliance.".format(html.escape(aname)),
    )
    if members:
        head += tr(
            lang,
            "\n\nЗараз у ньому: {}.".format(html.escape(members)),
            "\n\nCurrently in it: {}.".format(html.escape(members)),
        )

    if not mine:
        say(head + tr(
            lang,
            "\n\n⛔️ Але приймати нема від чийого імені: бот не знає жодного клану, "
            "де в тебе є роль. Спершу твій клан має підключитись до бота, а тобі — "
            "отримати роль у його чаті.",
            "\n\n⛔️ But there is no clan to accept on behalf of: the bot knows no "
            "clan where you hold a role. Your clan must connect to the bot first, "
            "and you need a role in its chat.",
        ))
        return

    if not free:
        busy = ", ".join(c["name"] for c in mine.values())
        say(head + tr(
            lang,
            "\n\nℹ️ Але всі твої клани вже в альянсі: {}. Клан може бути лише в "
            "одному — спершу треба вийти зі старого.".format(html.escape(busy)),
            "\n\nℹ️ But all your clans are already in an alliance: {}. A clan can "
            "only be in one — leave the old one first.".format(html.escape(busy)),
        ))
        return

    kb = types.InlineKeyboardMarkup()
    for c in sorted(free, key=lambda x: x["name"].lower()):
        kb.add(types.InlineKeyboardButton(
            tr(lang, "✅ Приєднати " + c["name"], "✅ Join as " + c["name"]),
            callback_data="ally:{}:{}".format(code, c["tag"]),
        ))
    kb.add(types.InlineKeyboardButton(
        tr(lang, "✖️ Не зараз", "✖️ Not now"), callback_data="allyno"))

    tail = tr(
        lang,
        "\n\nКлан стане окремою сходинкою в самому низу — далі власник альянсу "
        "поставить його на місце. Увімкнеться модуль «Альянс»: спільна ротація "
        "й тижневий звіт.\n\nВід імені якого клану приймаєш?",
        "\n\nThe clan will take its own step at the very bottom — the alliance "
        "owner will place it properly afterwards. The «Alliance» module will be "
        "turned on: shared rotation and the weekly report.\n\nWhich clan are you "
        "accepting for?",
    )
    bot.send_message(message.chat.id, head + tail, parse_mode="HTML", reply_markup=kb)


@bot.callback_query_handler(func=lambda call: (call.data or "") == "allyno")
def callback_alliance_invite_decline(call):
    lang = get_private_chat_ui_lang(
        call.from_user.id, getattr(call.from_user, "language_code", None))
    _answer_callback_query_safe(call.id)
    try:
        bot.edit_message_text(
            tr(lang,
               "Гаразд. Посилання лишається чинним — повернешся, коли вирішиш.",
               "Fine. The link stays valid — come back when you decide."),
            call.message.chat.id, call.message.message_id, parse_mode="HTML",
        )
    except Exception as e:
        logger.debug("ally decline edit: %s", e)


@bot.callback_query_handler(func=lambda call: (call.data or "").startswith("ally:"))
def callback_alliance_invite_accept(call):
    """
    Прийняти запрошення.

    Права перевіряємо ЗАНОВО, хоч кнопку й малювали за ними: кнопка живе в чаті
    скільки завгодно довго, а роль у чаті могли за цей час забрати. Саме
    запрошення й склад альянсу перевіряє redeem — останнє слово за тим, хто
    застосовує.
    """
    lang = get_private_chat_ui_lang(
        call.from_user.id, getattr(call.from_user, "language_code", None))
    parts = (call.data or "").split(":", 2)
    if len(parts) != 3:
        _answer_callback_query_safe(call.id)
        return
    _, code, tag = parts
    tag = normalize_tag(tag)

    mine = _clans_i_can_speak_for(call.from_user.id)
    if tag not in mine:
        bot.answer_callback_query(
            call.id,
            tr(lang, "⛔️ У тебе більше немає ролі в чаті цього клану.",
               "⛔️ You no longer hold a role in this clan's chat."),
            show_alert=True,
        )
        return

    ok, msg = alliance_invites.redeem(code, tag, call.from_user.id)
    if not ok:
        bot.answer_callback_query(call.id, "⛔️ " + str(msg), show_alert=True)
        return

    rec = alliance_invites.find(code) or {}
    arec = alliance_by_id(rec.get("alliance_id")) or {}
    aname = html.escape(arec.get("name") or "")
    cname = html.escape(mine[tag]["name"])
    _answer_callback_query_safe(call.id)
    try:
        bot.edit_message_text(
            tr(lang,
               "✅ <b>{}</b> у альянсі <b>{}</b>.\n\nЩо змінилось: у чаті клану "
               "з'явились команди спільної ротації й тижневого звіту альянсу, а "
               "сам клан став окремою сходинкою внизу. Місце на сходинках "
               "визначає власник альянсу.".format(cname, aname),
               "✅ <b>{}</b> has joined <b>{}</b>.\n\nWhat changed: the clan chat "
               "now has the shared rotation and alliance weekly report commands, "
               "and the clan took its own step at the bottom. Its place on the "
               "ladder is set by the alliance owner.".format(cname, aname)),
            call.message.chat.id, call.message.message_id, parse_mode="HTML",
        )
    except Exception as e:
        logger.debug("ally accept edit: %s", e)

    _notify_alliance_owners(arec, tag, mine[tag]["name"], call.from_user)


def _notify_alliance_owners(arec, tag, clan_name, joined_by):
    """
    Сказати власникам, що ключем скористались.

    Мовчазне приєднання — найгірше з можливого: власник дізнався б про новий
    клан випадково, з екрана ротації. Не дійшло (людина ніколи не писала боту) —
    не біда: в застосунку склад однаково видно.
    """
    who = (getattr(joined_by, "username", None) or "").strip()
    who = ("@" + who) if who else (getattr(joined_by, "first_name", "") or str(joined_by.id))
    text = (
        "🤝 <b>{}</b> (#{}) приєднався до альянсу <b>{}</b> — прийняв {}.\n\n"
        "Клан став окремою сходинкою внизу. Постав його на місце в застосунку: "
        "<b>Налаштування → 🏰 Альянс → ✏️ Змінити</b>."
    ).format(html.escape(clan_name), tag, html.escape(arec.get("name") or ""), html.escape(who))
    for owner in (arec.get("owners") or []):
        try:
            bot.send_message(int(owner), text, parse_mode="HTML")
        except Exception as e:
            logger.debug("не вдалось сповістити власника %s: %s", owner, e)


# Майстер підключення клану реєструє свої обробники тут — ДО загального
# текстового обробника з handlers_messages, інакше тег у приваті туди б і пішов.
from . import connect_wizard  # noqa: E402,F401

# Привітання в приваті (кнопки екранів і мови) — теж до загального текстового обробника.
from . import start_menu  # noqa: E402,F401
from . import connect_group  # noqa: E402,F401
from . import connect_chats  # noqa: E402,F401
from . import meta_subs  # noqa: E402,F401 — «🔕 Не надсилати мету» (24.11.2026)
from . import weekly_digest_bot  # noqa: E402,F401 — «📤 Поділитися» й формат під «Тижнем гравця» (24.11.2026)
from . import link_reply_bot  # noqa: E402,F401 — кнопки прив'язки відповіддю «лінк»
from . import freebies_bot  # noqa: E402,F401 — кнопки халяви (підтвердження власника, «🔕»)
from . import support  # noqa: E402,F401 — «💛 Підтримати автора», зірки, /paysupport, /sponsor
from . import chat_migration as _chat_migration  # noqa: E402

# Група стала супергрупою: перенести налаштування на новий номер і повторити запит.
_chat_migration.install(bot)
_chat_migration.register_handlers(bot)
