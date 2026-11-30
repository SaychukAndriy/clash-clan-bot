"""
Модуль пакета clan_bot (колишній фрагмент bot.py).
"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import threading
import time

from .analytics import *
# Імена з підкресленням `import *` не тягне — а sync_cw їх викликає (падало
# NameError усередині except Exception, і сезон КВ тихо ставав «невідомо»).
from .analytics import _riverracelog_items
from .plotting import plt  # matplotlib лише для тих, хто малює
from . import archive_store
from .clan_api import (
    _is_connection_error,
    format_player_mastery_label,
    get_clan_config_by_chat,
    get_player_collection_level,
    get_player_king_level,
    heavy_command_feedback_ctx,
    invalidate_clan_caches_after_members_sync,
    is_module_enabled,
    reply_transport_overload_hint,
)
from .config_runtime import (
    _cw_stats_trace,
    command_busy_analytics,
    command_busy_cw_stats,
)
from .river_race import (
    _cw_stats_debug_dump_focus_clan_json,
    _pick_clan_race_medals,
    _rr_clan_obj,
    _rr_nonneg_int,
    river_race_log_items_same_week,
    river_race_participants_dedupe_by_tag,
    river_race_resolved_week_decks_for_misses,
    river_race_week_decks_by_tag_from_participants,
    RiverRaceClanStandingView,
)
from .logging_config import (
    _get_timezone,
    _t,
    format_clan_db_last_persist_line_html,
    is_cw_training_by_schedule,
    is_cw_training_effective,
)
from .clan_badge import badge_png
from .display_names import escape_player_name_html
from .i18n import tr
from .cw_fail_notify import (
    notify_cw_stats_exception,
    notify_cw_stats_failure,
    record_cw_stats_success,
    touch_clan_persist_field,
)
from .cw_rollover import (
    CW_SNAPSHOT_MINUTES_BEFORE_END,
    CW_SNAPSHOT_MINUTES_BEFORE_START,
    cw_battle_day_at,
    cw_day_end_local_hm,
    cw_is_in_snapshot_window,
    format_cw_rollover_local_label,
    learn_cw_rollover_utc_hms,
)
from .cw_excuse import format_cw_excuse_miss_suffix
from . import member_changes

# ==========================================
# 🔄 СИНХРОНІЗАЦІЯ
# ==========================================
def _format_member_level(tag, m, p_info=None):
    return format_player_mastery_label(tag, member_dict=m, player_data=p_info)


def _member_level_db_fields(tag, m, p_info=None):
    cl = get_player_collection_level(tag, member_dict=m, player_data=p_info)
    king = get_player_king_level(tag, member_dict=m, player_data=p_info)
    fields = {}
    if cl > 0:
        fields["collection_level"] = cl
    if king > 0:
        fields["king_level"] = king
    # Кубки арени зі списку складу — для рядка в «Складі» (26.09.2026). Беремо саме з `m`:
    # окремого запиту це не коштує, бо список складу вже в руках.
    trophies = 0
    try:
        trophies = int((m or {}).get("trophies") or 0)
    except (TypeError, ValueError):
        trophies = 0
    if trophies > 0:
        fields["trophies"] = trophies
    return fields


ROTATION_MAX_GAP_DAYS = 7


def _cw_rotation_source_line(player_tag, new_clan_tag, now_ts=None, lang="uk"):
    """
    Звідки прийшов гравець, якого бот уже знає з іншого свого клану: (вид, рядок).

    - "rotation" — «🔄 Ротація: з <Клан> ⬆️»: клан ТОГО САМОГО альянсу, і вийшов звідти не пізніше 7 днів тому
      (або перейшов просто зараз);
    - "back" — клан альянсу, але вийшов давніше: це повернення, а не ротація (власник, 20.10.2026: Limbo вийшов
      із Clash_UA 09.10 і прийшов у Family Ukraine 20.10 — бот написав «ротація»);
    - "other" — клан бота з іншого альянсу чи без альянсу (-=УКРАЇНА=-): гравець прийшов ззовні, ротації не було;
    - ("", "") — клан не наш, звичайний новачок.

    Читає clan_tag ДО оновлення запису — саме там ще лежить попередній клан.
    """
    from .alliance import ladder_for_clan  # пізній: цикл імпорту
    from .cw_rotation import rotation_direction_arrow
    from . import member_changes

    p = (db.get("players") or {}).get(normalize_tag(player_tag)) or {}
    old_norm = normalize_tag(p.get("clan_tag") or "")
    new_norm = normalize_tag(new_clan_tag or "")
    if not old_norm or old_norm == new_norm:
        return "", ""
    clans = db.get("clans") or {}
    if old_norm not in {normalize_tag(t) for t in clans}:
        return "", ""  # клан не наш — це просто новачок ззовні
    old_name = html.escape(str((clans.get(old_norm) or {}).get("name") or f"#{old_norm}"))
    now_ts = int(now_ts or time.time())
    left = None if p.get("in_clan") else member_changes.return_info(old_norm, normalize_tag(player_tag), now_ts + 1)
    when = ""
    if left:
        from datetime import datetime, timezone

        days, ts = left
        when = tr(lang, " · вийшов " + datetime.fromtimestamp(ts, timezone.utc).strftime("%d.%m")
                  + (" (сьогодні)" if days == 0 else f" ({days} дн. тому)"),
                  " · left " + datetime.fromtimestamp(ts, timezone.utc).strftime("%d.%m")
                  + (" (today)" if days == 0 else f" ({days} d ago)"))
    same_alliance = any(normalize_tag(s.get("tag") or "") == old_norm for s in (ladder_for_clan(new_norm) or []))
    if not same_alliance:
        return "other", tr(lang, f"↪️ Раніше був у <b>{old_name}</b> (не наш альянс){when}",
                           f"↪️ Used to be in <b>{old_name}</b> (not our alliance){when}")
    if p.get("in_clan") or (left and left[0] <= ROTATION_MAX_GAP_DAYS):
        arrow = rotation_direction_arrow(old_norm, new_norm)
        return "rotation", f"🔄 Ротація: з <b>{old_name}</b> {arrow}{when}"
    return "back", tr(lang, f"↩️ Раніше грав у <b>{old_name}</b>{when}", f"↩️ Used to play in <b>{old_name}</b>{when}")


def _itsme_invite(tag, game_name, clan_conf, main_chat_id, lang, clan_msg):
    """
    (текст, кнопки) для основного чату. Не прив'язаний — лише «👋 Нік тепер у клані!» (без кнопки, 21.10.2026);
    прив'язаний, але бот не може йому писати й він у Telegram-чаті — до вітання дописуємо «💬 Увімкнути
    нагадування». Усе гаразд — вітання як було.
    """
    from telebot import types

    from . import link_reply_bot
    from .button_style import PRIMARY, styled

    kind, uid = link_reply_bot.needs_itsme(db, tag)
    if not kind or not main_chat_id:
        return clan_msg, None
    cname = html.escape(clan_conf.get("name") or "клан")
    if kind == "link":
        # Варіант 3 (власник, 21.10.2026): без кнопки — у Telegram-чат доходить 1 з 5–7 новачків, і «Це я» на кожного
        # був шумом. Кнопку людина побачить, щойно зайде в Telegram-чат; кликати всіх — /itsme.
        return clan_msg or tr(lang, f"👋 <b>{game_name}</b> тепер у {cname}!", f"👋 <b>{game_name}</b> is now in {cname}!"), None
    # Знаємо людину, але писати їй не можемо — кличемо лише якщо вона справді в Telegram-чаті клану.
    try:
        if getattr(bot.get_chat_member(int(main_chat_id), int(uid)), "status", "") in ("left", "kicked"):
            return clan_msg, None
    except Exception:  # noqa: BLE001
        return clan_msg, None
    uname = (bot.get_me().username or "").strip()
    if not uname:
        return clan_msg, None
    url = f"https://t.me/{uname}?start={link_reply_bot.me_payload(main_chat_id, tag)}"
    who = f"<a href='tg://user?id={int(uid)}'>{game_name}</a>"
    text = (clan_msg + "\n\n" if clan_msg else "") + tr(
        lang, f"💬 {who}, бот поки не може писати тобі в приват — тицьни кнопку й натисни «Start», "
              "щоб отримувати нагадування про КВ.",
        f"💬 {who}, the bot can't message you privately yet — tap the button and press “Start” to get war "
        "reminders.")
    btn = tr(lang, "💬 Увімкнути нагадування", "💬 Turn on reminders")
    kb = types.InlineKeyboardMarkup()
    kb.add(styled(types.InlineKeyboardButton(btn, url=url), PRIMARY))
    return text, kb


def _tg_line(p_rec):
    """«👤 @нік» — посилання на Telegram прив'язаної людини (власник, 20.10.2026); не прив'язаний — ''."""
    tg = str((p_rec or {}).get("tg") or "").strip()
    uid = (p_rec or {}).get("telegram_user_id")
    if tg.startswith("@") and len(tg) > 1:
        return f"👤 <a href='https://t.me/{html.escape(tg[1:])}'>{html.escape(tg)}</a>"
    if uid:
        try:
            return f"👤 <a href='tg://user?id={int(uid)}'>Telegram</a>"
        except (TypeError, ValueError):
            return ""
    return ""


def _cw_clan_switch_fields(old_clan_tag, new_clan_tag):
    """
    Якщо гравець того ж дня перейшов з іншого клану альянсу — запам'ятовуємо звідки і коли.
    Використовується в get_debtors_info, щоб не рахувати боржником того, хто вже
    вичерпав спільний денний ліміт колод (4/день на акаунт) в попередньому клані.
    """
    old_norm = normalize_tag(old_clan_tag or "")
    new_norm = normalize_tag(new_clan_tag or "")
    if not old_norm or old_norm == new_norm:
        return {}
    return {"prev_clan_tag": old_norm, "prev_clan_switch_ts": int(time.time())}


MEMBER_EVENTS_MAX_AGE_SEC = 90 * 24 * 3600


def _record_member_event(clan_tag, tag, name, event_type, ts):
    """Лог вступів/виходів для /history (7 днів). Обрізаємо старіше 90 днів, щоб не росло вічно."""
    # Журнал живе у власному файлі, а не в базі: 60 КБ, які інакше
    # переписувались би разом з усім іншим десятки разів на день.
    events = list(archive_store.member_events())
    events.append({"tag": tag, "name": name, "clan_tag": clan_tag, "type": event_type, "ts": ts})
    cutoff = ts - MEMBER_EVENTS_MAX_AGE_SEC
    if len(events) % 20 == 0:
        events = [e for e in events if int(e.get("ts") or 0) >= cutoff]
    archive_store.save_member_events(events)


MIN_STINT_DAYS_FOR_RETURN = 1.0  # попередній стаж має бути хоча б стільки, інакше не "повернення", а просто "зайшов" (відсікає "бігунів")


def _cw_previous_stint_days(clan_tag, tag, before_ts):
    """
    Скільки днів тривало ПОПЕРЕДНЄ перебування гравця в клані (від останнього
    join/return до leave ПЕРЕД цим). None, якщо в лозі подій немає достатньо даних
    (напр. одразу після ввімкнення фічі, чи це справді перший вступ).
    """
    events = [
        e for e in (archive_store.member_events())
        if normalize_tag(e.get("clan_tag")) == clan_tag
        and e.get("tag") == tag
        and int(e.get("ts") or 0) < before_ts
    ]
    if not events:
        return None
    events.sort(key=lambda e: int(e.get("ts") or 0))
    last_leave = None
    for e in reversed(events):
        if e.get("type") == "leave":
            last_leave = e
            break
    if not last_leave:
        return None
    leave_ts = int(last_leave["ts"])
    stint_start = None
    for e in reversed(events):
        ets = int(e.get("ts") or 0)
        if ets >= leave_ts:
            continue
        if e.get("type") in ("join", "return"):
            stint_start = e
            break
    if not stint_start:
        return None
    return (leave_ts - int(stint_start["ts"])) / 86400.0


def _announce_transfer_out(old_clan_tag, tag, name, new_conf, now_ts):
    """«➡️ Нік перейшов у <клан>» — у чат соруків старого клану, і вихід у його журнал."""
    old = (db.get("clans") or {}).get(normalize_tag(old_clan_tag)) or {}
    lang = old.get("language") or "uk"
    where = old.get("log_chat_id") or old.get("main_chat_id")
    link = f"<a href='https://royaleapi.com/player/{tag}'>{escape_player_name_html(name)}</a>"
    new_name = html.escape(str(new_conf.get("name") or new_conf.get("tag") or ""))
    if where:
        try:
            bot.send_message(where, tr(lang, f"➡️ {link} перейшов у <b>{new_name}</b>",
                                       f"➡️ {link} moved to <b>{new_name}</b>"),
                             parse_mode="HTML", disable_web_page_preview=True)
        except Exception as e:
            logger.warning("sync: перехід #%s — чат соруків %s не отримав: %s", tag, where, e)
    logger.info("sync: перехід #%s з клану #%s у #%s", tag, old_clan_tag, new_conf.get("tag"))
    _record_member_event(normalize_tag(old_clan_tag), tag, name, "leave", now_ts)


# Нові ніки в грі, помічені синхронізацією складу: клан → [(тег, старий, новий, uid)]. Шле sync_all_clans ПІСЛЯ
# проходу підписів (member_tags), щоб в одному повідомленні було й «що з підписом».
_PENDING_RENAMES = {}


def sync_and_welcome_for_clan(clan_conf, suppress_welcome=False):
    """
    Синхронізує склад конкретного клану (за конфігом) та надсилає привітання/прощання
    в його основний чат і лог-чат.
    """
    clan_tag = clan_conf.get("tag", CLAN_TAG)
    # Щойно прив’язали клан/чат — на практиці бот може виконати синхронізацію
    # (у т.ч. планувальником) і тоді існуючих гравців буде сприйнято як "нових"
    # через відсутність їхніх записів в БД. Тому тимчасово приглушуємо
    # welcome/leave-повідомлення після активації клана.
    now_ts = int(time.time())
    until_ts = clan_conf.get("welcome_suppressed_until")
    effective_suppress = bool(suppress_welcome) or (until_ts is not None and now_ts < int(until_ts))
    if until_ts is not None and now_ts >= int(until_ts) and clan_tag in (db.get("clans") or {}):
        # Чистимо прапорець, щоб не блокувати сповіщення довше потрібного.
        db["clans"][clan_tag].pop("welcome_suppressed_until", None)
        save_db(db)

    main_chat_id = clan_conf.get("main_chat_id", CHAT_ID)
    log_chat_id = clan_conf.get("log_chat_id", LOG_CHAT_ID)
    _welcome_lang = (clan_conf.get("language") or "uk")

    data = api_request("members", clan_tag=clan_tag)
    if not data:
        # Досі тут був мовчазний вихід, і через нього пропущене сповіщення про
        # вхід не лишало жодного сліду: ані в лозі, ані в панелі. Тепер видно,
        # що склад цього клану в цей такт не звірявся взагалі.
        logger.warning(
            "sync: склад клану #%s не отримано (API не відповів) — вхід/вихід у цьому такті не перевірено",
            clan_tag,
        )
        return

    current_members = data.get('items', [])
    current_tags_set = {normalize_tag(m['tag']) for m in current_members}
    total_count = len(current_members)

    def _is_join(m):
        _r = db["players"].get(normalize_tag(m['tag'])) or {}
        return (not _r or not _r.get("in_clan")
                or normalize_tag(_r.get("clan_tag") or "") != normalize_tag(clan_tag))

    _leavers = sum(1 for _t, _p in db["players"].items()
                   if _p and _p.get("in_clan") and _p.get("clan_tag") == clan_tag and _t not in current_tags_set)
    running = total_count - sum(1 for m in current_members if _is_join(m)) + _leavers

    # Вихід — ПЕРЕД входами, і в кожному повідомленні лічильник на ту мить (02.10.2026). Склад бачимо раз на
    # такт: за дві хвилини двоє вийшли й двоє зайшли — доти всі чотири повідомлення казали те саме кінцеве «49».
    # Порядку подій усередині такту API не дає, тож спершу виходи, потім входи: ряд іде 49→48→47→48→49 і ніколи
    # не перескакує стелю клану, а останнє число — справжнє.
    for tag in list(db["players"].keys()):
        # Позначаємо як "вийшов" лише тих, хто був у цьому клані
        if (
            tag not in current_tags_set
            and db["players"][tag].get("in_clan")
            and db["players"][tag].get("clan_tag") == clan_tag
        ):
            db["players"][tag]["in_clan"] = False
            running -= 1
            p_name = escape_player_name_html(db["players"][tag]["name"])
            p_name_link = f"<a href='https://royaleapi.com/player/{tag}'>{p_name}</a>"
            p_tg = db["players"][tag].get('tg')

            if not effective_suppress:
                # Повідомлення в чат соруків (log_chat_id) - об'єднане повідомлення
                template = random.choice(LEAVE_TEMPLATES).format(name=p_name_link)
                leave_msg = f"{template}\nВсього у клані: {running}"
                if p_tg:
                    leave_msg += f"\n👤 Telegram: {html.escape(p_tg)}"
                
                try:
                    bot.send_message(log_chat_id, leave_msg, parse_mode='HTML', disable_web_page_preview=True)
                except Exception as e:
                    logger.warning(
                        "sync: повідомлення про вихід #%s не надіслано в чат %s: %s",
                        tag, log_chat_id, e,
                    )
                logger.info("sync: вихід із клану #%s — #%s", clan_tag, tag)

                _record_member_event(clan_tag, tag, db["players"][tag]["name"], "leave", now_ts)


    for m in current_members:
        tag = normalize_tag(m['tag'])
        name = m['name']
        role = m['role']
        safe_name = escape_player_name_html(name)

        # Новий, повернення — або ПЕРЕХІД з іншого клану бота, який свій склад ще не звірив
        # (гравець там досі «в клані»). Доти перехід ловився, лише якщо старий клан звірявся першим:
        # інакше запис мовчки міняв клан — ні вітання в новому, ні виходу в старому, ні журналу
        # (тест користувача 27.09.2026: Почитта з Glory to Ukrain у Clash Team).
        _rec = db["players"].get(tag) or {}
        moved_from = (
            normalize_tag(_rec.get("clan_tag") or "")
            if _rec.get("in_clan") and normalize_tag(_rec.get("clan_tag") or "") != normalize_tag(clan_tag)
            else ""
        )
        if tag not in db["players"] or not _rec.get("in_clan") or moved_from:
            running += 1
            is_returning = tag in db["players"]
            has_tg_link = is_returning and db["players"][tag].get('tg')
            
            # Отримуємо інформацію про гравця
            p_info = player_api_request(tag)
            war_hist = format_join_welcome_cw_block(tag, clan_tag)
            
            # Отримуємо ігрове ім'я з RoyaleAPI
            game_name = safe_name
            if p_info and p_info.get('name'):
                game_name = escape_player_name_html(p_info['name'])
            
            if not effective_suppress:
                lvl_line = _format_member_level(tag, m, p_info)
                # Гравець прийшов з іншого клану цього ж бота — це ротація, а не
                # «новий»: сорукам важливо бачити, звідки і в який бік.
                prev_kind, prev_line = _cw_rotation_source_line(tag, clan_tag, now_ts, _welcome_lang)
                rotation_line = prev_line if prev_kind == "rotation" else ""
                # Повернувся саме в цей клан — соруку важливо не «новий», а «наш, був N днів тому».
                back = None
                if is_returning and not prev_kind and not moved_from:
                    try:
                        back = member_changes.return_info(clan_tag, tag, now_ts)
                    except Exception as e:
                        logger.debug("sync: повернення #%s — журнал не прочитано: %s", tag, e)
                head = (
                    tr(_welcome_lang, "🔄 <b>РОТАЦІЯ в", "🔄 <b>ROTATED into")
                    if rotation_line
                    else tr(_welcome_lang, "↩️ <b>ПОВЕРНУВСЯ в", "↩️ <b>RETURNED to")
                    if back or prev_kind == "back"
                    else tr(_welcome_lang, "👋 <b>НОВИЙ в", "👋 <b>NEW in")
                )
                # Повідомлення в чат соруків (log_chat_id) - детальна інформація
                log_msg = (
                    f"{head} {html.escape(clan_conf.get('name', 'клан'))}</b>\n"
                    # <code>, а не <b>: Telegram копіює такий текст одним
                    # дотиком — так само, як тег нижче. Нік потрібен, щоб
                    # знайти людину в грі, тож набирати його руками зайве.
                    f"<code>{safe_name}</code> "
                    f"({lvl_line}) "
                    f"(<a href='https://royaleapi.com/player/{tag}'>RoyaleAPI</a>) "
                    f"<code>#{tag}</code>\n"
                )
                _tgl = "" if back else _tg_line(db["players"].get(tag) or {})
                if _tgl:
                    log_msg += f"{_tgl}\n"
                if prev_line:
                    log_msg += f"{prev_line}\n"
                if back:
                    log_msg += "\n".join(member_changes.return_lines(
                        _welcome_lang, back, db["players"].get(tag) or {}, name,
                        _get_timezone(clan_conf.get("timezone", "Europe/Kyiv")))) + "\n"
                if p_info:
                    log_msg += f"🏆 {p_info.get('trophies', 0)}\n"
                log_msg += f"Всього в клані: {running}\n\n"
                if war_hist:
                    log_msg += war_hist
                # Не прив'язаний — підказка соруку тут, а не в основному чаті (02.10.2026: детальна картка
                # новачка з «/link #ТЕГ @user» в основному чаті клану була зайвою для гравців).
                _prec = db["players"].get(tag) or {}
                if not (_prec.get("telegram_user_id") or _prec.get("tg")):
                    log_msg += tr(
                        _welcome_lang,
                        "\n\n✍️ Прив'язати: щойно гравець зайде в чат клану, бот сам покаже йому «🎮 Це я»; "
                        "або відповідай словом <b>лінк</b> на його повідомлення з тегом.",
                        "\n\n✍️ To link: once the player joins the clan chat, the bot shows them “🎮 That's me”; "
                        "or reply <b>link</b> to their message with the tag.",
                    )
                
                try:
                    bot.send_message(log_chat_id, log_msg, parse_mode='HTML', disable_web_page_preview=True)
                except Exception as e:
                    logger.warning(
                        "sync: повідомлення про вхід #%s не надіслано в чат соруків %s: %s",
                        tag, log_chat_id, e,
                    )

                # Повідомлення в чат клану (main_chat_id)
                if has_tg_link and prev_kind:
                    # Перейшов з іншого клану бота — це не «повернувся додому».
                    p_tg = db["players"][tag].get('tg')
                    clan_msg = tr(
                        _welcome_lang,
                        f"🔄 <b>{game_name}</b> тепер у нас! Вітаємо в "
                        f"{html.escape(clan_conf.get('name', 'клані'))}.\n✅ Прив'язка: {html.escape(p_tg)}",
                        f"🔄 <b>{game_name}</b> is with us now! Welcome to "
                        f"{html.escape(clan_conf.get('name', 'the clan'))}.\n✅ Linked: {html.escape(p_tg)}",
                    )
                elif has_tg_link:
                    # Повернення гравця з прив'язкою
                    p_tg = db["players"][tag].get('tg')
                    clan_msg = (
                        f"🎉 <b>{game_name}</b> повернувся додому! Вітаємо!\n"
                        f"✅ Прив'язка: {html.escape(p_tg)}"
                    )
                else:
                    # Новий гравець або повернення без прив'язки: у ОСНОВНИЙ чат більше нічого (02.10.2026, рішення
                    # користувача) — картка з тегом, CL і «/link #ТЕГ @user» потрібна сорукам, і вона вже пішла в
                    # їхній чат вище. Привітання самій людині — «🎮 Це я», коли вона зайде в Telegram-чат.
                    clan_msg = None

                # «🎮 Це я» лише тому, кого бот не знає в Telegram або кому не може писати (власник, 20.10.2026):
                # одна кнопка і прив'язує акаунт, і відкриває діалог із ботом (без нього нагадування не доходять).
                clan_kb = None
                try:
                    clan_msg, clan_kb = _itsme_invite(tag, game_name, clan_conf, main_chat_id, _welcome_lang, clan_msg)
                except Exception as e:  # noqa: BLE001 — запрошення не має валити вітання
                    logger.info("sync: «Це я» для #%s не склалось: %s", tag, e)
                try:
                    if clan_msg:
                        bot.send_message(main_chat_id, clan_msg, parse_mode='HTML', disable_web_page_preview=True,
                                         reply_markup=clan_kb)
                except Exception as e:
                    # Не «pass»: якщо вітання не дійшло в чат клану, це рівно те,
                    # на що потім скаржаться словами «бот не написав».
                    logger.warning(
                        "sync: вітання для #%s не надіслано в чат %s: %s",
                        tag, main_chat_id, e,
                    )
                logger.info(
                    "sync: новий у клані #%s — %s (#%s), сповіщення надіслано",
                    clan_tag, name, tag,
                )

                # "Повернувся" — лише якщо попередній стаж був хоча б MIN_STINT_DAYS_FOR_RETURN
                # (інакше це "бігун", який щойно проскочив туди-сюди, — рахуємо як звичайний join).
                event_type = "join"
                if is_returning:
                    prev_stint_days = _cw_previous_stint_days(clan_tag, tag, now_ts)
                    if prev_stint_days is not None and prev_stint_days >= MIN_STINT_DAYS_FOR_RETURN:
                        event_type = "return"
                _record_member_event(clan_tag, tag, name, event_type, now_ts)
                if moved_from:
                    # Старий клан свій склад ще не звірив і вже не звірить цього гравця (клан у записі
                    # зараз зміниться) — вихід там оголошуємо звідси.
                    _announce_transfer_out(moved_from, tag, name, clan_conf, now_ts)

            if effective_suppress:
                # Запис у БД нижче зробить гравця «наявним», тож сповіщення про
                # цей вхід уже ніколи не спрацює. Поки це навмисно (щойно
                # прив'язали клан), але в лозі слід має лишитись.
                logger.info(
                    "sync: вхід #%s у клан #%s без сповіщення (приглушено)",
                    tag, clan_tag,
                )

            # Оновлення БД
            lvl_fields = _member_level_db_fields(tag, m, p_info)
            join_fields = _cw_join_fields_for_new_member(clan_tag)
            if is_returning:
                switch_fields = _cw_clan_switch_fields(db["players"][tag].get("clan_tag"), clan_tag)
                db["players"][tag].update(
                    {
                        "name": name,
                        "in_clan": True,
                        "role": role,
                        "clan_tag": clan_tag,
                        **lvl_fields,
                        **join_fields,
                        **switch_fields,
                    }
                )
            else:
                prev = db["players"].get(tag) or {}
                db["players"][tag] = {
                    "name": name,
                    "tg": prev.get("tg"),
                    "telegram_user_id": prev.get("telegram_user_id"),
                    "in_clan": True,
                    "role": role,
                    "clan_tag": clan_tag,
                    **lvl_fields,
                    **join_fields,
                }
        else:
            old_name = db["players"][tag].get("name")
            if old_name and old_name != name and not effective_suppress:
                _PENDING_RENAMES.setdefault(normalize_tag(clan_tag), []).append(
                    (tag, old_name, name, db["players"][tag].get("telegram_user_id")))
                logger.info("sync: #%s змінив нік у грі: %r → %r", tag, old_name, name)
            lvl_fields = _member_level_db_fields(tag, m)
            switch_fields = _cw_clan_switch_fields(db["players"][tag].get("clan_tag"), clan_tag)
            db["players"][tag].update(
                {"name": name, "role": role, "in_clan": True, "clan_tag": clan_tag, **lvl_fields, **switch_fields}
            )

    touch_clan_persist_field(normalize_tag(clan_tag), "members_sync_last_ok_ts")
    save_db(db)
    invalidate_clan_caches_after_members_sync(clan_tag)

def sync_and_welcome():
    """
    Зворотно сумісна обгортка: синхронізує лише дефолтний клан.
    Для мультикланів краще викликати sync_and_welcome_for_clan(clan_conf).
    """
    conf = get_clan_config_by_chat(CHAT_ID)
    if conf:
        sync_and_welcome_for_clan(conf)

def sync_all_clans():
    """
    Синхронізує всі клани, які є в db["clans"].
    Використовується планувальником, щоб /sync майже ніколи не був потрібен.
    """
    clans = db.get("clans", {}) or {}
    # Список, а не живий словник: прохід триває десятки секунд, а бот у цей час застосовує заявки
    # із застосунку — і видалення клану посеред проходу валило планувальник «dictionary changed
    # size during iteration» (лог 26.09.2026, за дві секунди після `clan_delete`).
    for conf in list(clans.values()):
        if conf.get("paused"):
            continue  # власник призупинив бота в клані (clan_bot/clan_pause.py) — квоту API не витрачаємо
        # Знімок колод ДО синхронізації складу: гравець, який відіграв і вийшов,
        # зникає з currentriverrace разом із колодами (див. cw_snapshot_today_played_for_clan).
        try:
            if is_module_enabled(conf, "cw_check"):
                cw_snapshot_today_played_for_clan(conf.get("tag"))
        except Exception as e:
            logger.debug(f"sync_all_clans: знімок колод для {conf.get('tag')}: {e}")
        # Архів тижнів: усередині свій throttle на 6 годин, тому виклик щоп'ять
        # хвилин нічого не коштує. Офіційний лог тримає лише ~10 тижнів, і те,
        # що ми не встигли переписати, зникає назавжди.
        try:
            from .cw_week_archive import cw_week_archive_sync

            cw_week_archive_sync(conf.get("tag"))
        except Exception as e:
            logger.debug(f"sync_all_clans: архів тижнів для {conf.get('tag')}: {e}")
        try:
            sync_and_welcome_for_clan(conf)
        except Exception as e:
            logger.error(f"sync_all_clans error for {conf.get('tag')}: {e}")
        # Підпис у чаті = нік у грі (clan_bot/member_tags.py): після синхронізації складу, щоб «у клані» було свіже.
        try:
            from . import member_tags

            tag_report = {}
            member_tags.sync_clan(conf, report=tag_report)
        except Exception as e:
            tag_report = {}
            logger.warning(f"sync_all_clans: підписи в чаті для {conf.get('tag')}: {e}")
        renames = _PENDING_RENAMES.pop(normalize_tag(conf.get("tag") or ""), None)
        if renames:
            try:
                member_changes.send_renames(bot, conf, renames, tag_report)
            except Exception as e:
                logger.warning(f"sync_all_clans: новий нік — чат соруків {conf.get('tag')} не отримав: {e}")
        # Поставив підпис новому прив'язаному / прибрав відв'язаному — теж соруку (крім тих, про кого вже «✏️»).
        try:
            member_changes.send_tag_changes(bot, conf, tag_report,
                                            skip={int(r[3]) for r in renames or () if r[3]})
        except Exception as e:
            logger.warning(f"sync_all_clans: підписи — чат соруків {conf.get('tag')} не отримав: {e}")
    # @username прив'язаних — порція за прохід (кожного раз на 2 години), щоб помітити й тих, хто мовчить.
    try:
        member_changes.username_sweep()
    except Exception as e:
        logger.warning(f"sync_all_clans: перевірка @username: {e}")

CW_CLAN_SWITCH_LOOKBACK_SEC = 24 * 3600


def _cw_effective_decks_used_today(p_tag, p_db, current_clan_norm, used_here):
    """
    Ліміт 4 колоди/день спільний на акаунт, а не окремий для кожного клану альянсу.
    Якщо гравець сьогодні перейшов з іншого клану альянсу (rotation), в новому клані
    decksUsedToday стартує з 0 навіть якщо він уже відіграв колоди в старому клані —
    тому підтягуємо максимум з обох, щоб не рахувати його боржником помилково.
    """
    if not p_db:
        return used_here
    prev_tag = normalize_tag(p_db.get("prev_clan_tag") or "")
    switch_ts = int(p_db.get("prev_clan_switch_ts") or 0)
    if not prev_tag or prev_tag == current_clan_norm or not switch_ts:
        return used_here
    if int(time.time()) - switch_ts >= CW_CLAN_SWITCH_LOOKBACK_SEC:
        return used_here
    try:
        prev_race = api_request("currentriverrace", clan_tag=prev_tag, use_cache=True)
    except Exception:
        return used_here
    if not prev_race:
        return used_here
    for c in prev_race.get("clans", []) or []:
        c_obj = _rr_clan_obj(c)
        if normalize_tag(c_obj.get("tag", "")) != prev_tag:
            continue
        for pp in c_obj.get("participants", []) or []:
            if normalize_tag(pp.get("tag", "")) == p_tag:
                prev_used = int(pp.get("decksUsedToday", 0) or 0)
                return max(used_here, prev_used)
        break
    return used_here


# Дозволені символи username у Telegram (латиниця, цифри, _). Довжина 5–32.
_TG_USERNAME_ALLOWED_CHARS = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
)


def _tg_username_from_db_field(tg_raw):
    """
    players[].tg → чистий username для https://t.me/…, або None.
    Поле заповнюється і руками (/link #TAG щось), тому все, що не схоже на
    справжній username, вважаємо непридатним для посилання.
    """
    if not isinstance(tg_raw, str):
        return None
    parts = tg_raw.strip().lstrip("@").split()
    if not parts:
        return None
    u = parts[0]
    if not (5 <= len(u) <= 32):
        return None
    if any(ch not in _TG_USERNAME_ALLOWED_CHARS for ch in u):
        return None
    # Username завжди починається з літери. Інакше це числовий id, вписаний руками
    # через /link — t.me/<id> веде в нікуди.
    if not u[0].isascii() or not u[0].isalpha():
        return None
    return u


def _cw_debtor_name_html(name_html, tg_raw):
    """
    Ігровий нік боржника як посилання на його профіль (https://t.me/username).
    Саме посилання, а не @згадка: клік відкриває чат із гравцем, але сам список
    нікого не пінгує — для пінгу є кнопка «ТЕГНУТИ ГРАВЦІВ».
    """
    u = _tg_username_from_db_field(tg_raw)
    if not u:
        return name_html
    return f'<a href="https://t.me/{u}">{name_html}</a>'


def get_debtors_info(clan_tag=None):
    """
    Повертає інформацію про боржників КВ для конкретного клану.
    Формат: (text_list, tg_list, total_decks_today, played_three_days_count,
    active_count, roster_decks_used, debtor_rows), де:
    - text_list: список рядків для виводу боржників;
    - tg_list: список tg-нікнеймів для тега;
    - debtor_rows: ті самі боржники структуровано (для розсилки в ЛС) —
      tag, name, used, has_excuse, tg, telegram_user_id. Свідомо повертаємо
      звідси, а не рахуємо окремо в модулі нагадувань: дві копії правила
      «хто боржник» неминуче розійшлися б;
    - total_decks_today: загальна кількість зіграних колод за сьогодні (0–MAX_CW_DECKS).
    - played_three_days_count: скільки гравців вже мають зіграні колоди на рівні 3 днів (decksUsed >= 12);
    - active_count: скільки гравців ми включили в підрахунок (ті, хто зараз у складі і є в participants).
    """
    tag = clan_tag or CLAN_TAG
    members_data = api_request("members", clan_tag=tag)
    race_data = api_request("currentriverrace", clan_tag=tag)
    if not members_data or not race_data:
        return None, None, None, None, None, None, None

    current_tags = {
        normalize_tag(m.get("tag", ""))
        for m in (members_data.get("items", []) or [])
        if m.get("tag")
    }
    clan_race = None
    clan_outer = None
    for c in race_data.get("clans", []) or []:
        clan_obj = _rr_clan_obj(c)
        c_tag = normalize_tag(clan_obj.get("tag", ""))
        if c_tag == tag:
            clan_race = clan_obj
            clan_outer = c
            break
    if not clan_race:
        return None, None, None, None, None, None, None

    text_list, tg_list, debtor_rows = [], [], []
    clan_norm = normalize_tag(tag)
    total_decks_today = _cw_today_decks_total_for_check(clan_norm, race_data, clan_race)
    # Та сама поправка, що й у підсумку вище: інакше рядок «Відіграно колод» і
    # список боржників розходились би між собою.
    week_today = _cw_week_today(clan_norm, race_data, clan_race.get("participants"))
    played_three_days_count = 0
    active_count = 0
    roster_decks_used = []
    for p in clan_race.get("participants", []) or []:
        p_tag = normalize_tag(p.get("tag", ""))
        if not p_tag or p_tag not in current_tags:
            continue
        active_count += 1
        used = max(int(p.get("decksUsedToday", 0) or 0), int(week_today.get(p_tag, 0) or 0))
        used_total = int(p.get("decksUsed", 0) or 0)
        # 3 дні по 4 колоди = 12 колод (це сигнал, що КВ вже закрили раніше)
        if used_total >= 12:
            played_three_days_count += 1
        roster_decks_used.append(used_total)
        if used < 4:
            from .cw_excuse import format_cw_excuse_line_suffix, get_cw_excuse

            p_db = db["players"].get(p_tag)
            effective_used = _cw_effective_decks_used_today(p_tag, p_db, clan_norm, used)
            if effective_used >= 4:
                continue  # вже вичерпав денний ліміт (4/день на акаунт) в іншому клані альянсу сьогодні

            name = escape_player_name_html(p.get("name", p_tag))
            p_clan = (p_db or {}).get("clan_tag") or tag
            conf = (db.get("clans") or {}).get(normalize_tag(p_clan)) or {}
            exc_lang = conf.get("language") or "uk"
            excuse_suffix = format_cw_excuse_line_suffix(p_tag, exc_lang)
            has_excuse = bool(get_cw_excuse(p_tag))
            # У списку показуємо ігровий нік, а сам @username ховаємо в посилання t.me —
            # клік по ніку відкриває чат із гравцем, повідомлення при цьому нікого не пінгує.
            # Гравців з активною причиною не тегаємо кнопкою «ТЕГНУТИ ГРАВЦІВ».
            # Гравець міг попросити не тегати його в спільному чаті — тоді бот
            # нагадує йому лише в приваті. Прохання діє, лише поки приватні
            # нагадування справді працюють (див. dm_pref_skips_chat_tag).
            from .dm_reminders import DM_KIND_CW, dm_pref_skips_chat_tag

            from . import main_account

            tag_in_chat = bool(
                not has_excuse
                and p_db
                and p_db.get("tg")
                and not dm_pref_skips_chat_tag(p_db.get("telegram_user_id"), DM_KIND_CW)
                # ⭐ людина обрала ІНШИЙ акаунт основним — цей не тегаємо (clan_bot/main_account.py)
                and not main_account.is_secondary(db, p_db.get("telegram_user_id"), p_tag)
            )
            if tag_in_chat:
                tg_list.append(p_db["tg"])
            name_html = _cw_debtor_name_html(name, (p_db or {}).get("tg"))
            text_list.append(f"• {name_html} — <b>{effective_used}/4</b>{excuse_suffix}")
            debtor_rows.append(
                {
                    "tag": p_tag,
                    "name": p.get("name") or p_tag,
                    "used": effective_used,
                    "has_excuse": has_excuse,
                    "tg": (p_db or {}).get("tg"),
                    "telegram_user_id": (p_db or {}).get("telegram_user_id"),
                    "clan_tag": normalize_tag(p_clan),
                    # Те саме рішення «тегати в чаті», що й tg_list вище, — щоб
                    # тег із назвами акаунтів не рахував його вдруге по-своєму.
                    "tag_in_chat": tag_in_chat,
                }
            )
    if clan_outer:
        try:
            v = RiverRaceClanStandingView.from_api_entry(clan_outer)
            if v:
                season_rd = _resolve_cw_season_id(race_data, clan_tag=tag)
                day_1 = _cw_race_day_1based_from_race_data(race_data, clan_tag=tag)
                si = int(race_data.get("sectionIndex") or 0)
                _cw_race_update_tracker(normalize_tag(tag), season_rd, si, day_1, v)
        except Exception as e:
            logger.debug(f"cw_deck_tracker from get_debtors_info: {e}")
    return (
        text_list,
        tg_list,
        total_decks_today,
        played_three_days_count,
        active_count,
        roster_decks_used,
        debtor_rows,
    )


# Максимум колод у КВ за один день (50 гравців × 4 колоди)
MAX_CW_DECKS = 200

# Бойових днів у тижні гонки — чотири (перші три дні тренувальні).
CW_BATTLE_DAYS = 4


# Скільки лодка проходить за місце в денному рейтингу бойового дня (гра, скрін користувача 28.09.2026).
BOAT_DAY_BONUS = (3000, 1800, 1000, 600, 400)


def cw_medals_ceiling(medals_now, avg_per_deck, decks_today, battle_day, is_colosseum):
    """
    Скільки медалей клан ще МОЖЕ набити — стеля, до якої справді можна дійти.

    Раніше це рахувалось як «середнє × ліміт тижня», тобто «якби клан відіграв
    усі 800 колод». Але колоди, не відіграні в МИНУЛІ дні, не повертаються, і
    число обіцяло недосяжне тим сильніше, чим гірше клан грав раніше. На живому
    прикладі (колізей, день 4/4): los mercenarios показував 140 840 при досяжних
    132 741, Clash UA — 138 704 при 134 025. У клану, який грав ідеально
    (LTU Top), різниці не було зовсім — саме тому помилку й не помічали.

    Стеля дня жорстка: 200 колод. Перевірено на 50 клан-тижнях із журналу —
    жоден не перевищив 800 за тиждень, навіть маючи 104 учасники за тиждень.
    Тобто плинність складу межу не піднімає.

    `is_colosseum` міняє одиницю виміру: у колізеї колонка медалей накопичувальна
    за весь тиждень, тож рахуємо й повні дні попереду. У звичайній гонці колонка
    денна — і стеля денна, інакше змішаємо одиниці.
    """
    try:
        medals = max(0, int(medals_now or 0))
        avg = max(0.0, float(avg_per_deck or 0))
        today = max(0, int(decks_today or 0))
        day = int(battle_day or 1)
    except (TypeError, ValueError):
        return 0
    day = max(1, min(CW_BATTLE_DAYS, day))
    left = max(0, MAX_CW_DECKS - today)
    if is_colosseum:
        left += MAX_CW_DECKS * max(0, CW_BATTLE_DAYS - day)
    return int(round(medals + left * avg))


def cw_race_day_by_game_clock(race_data):
    """
    Бойовий день 1–4 за годинником САМОЇ гри. None — тренування або невідомо.

    `periodIndex` — наскрізний лічильник днів сезону, а тиждень це рівно сім
    днів: три тренувальні, далі чотири бойові. Тож день у тижні — це остача від
    ділення на сім, і жодного годинника тут не треба.

    Навіщо це замість нашого часу. Кошики днів підписувались НАШИМ кінцем дня,
    а він відстає від ігрового: заміряно по `riverracelog.createdDate`, що гра
    закриває день о 12:30–12:57 за клан, і момент плаває на кілька хвилин щотижня.
    Колоди, зіграні в цю щілину, падали в кошик попереднього дня — і день
    показував 203 колоди там, де гра не дає більше за 200. Стеля тижня 800
    витримана в усіх 50 перевірених клан-тижнях без жодного винятку.

    Перевіряємо себе тим, що гра каже двічі: `periodIndex // 7` мусить збігтись
    із `sectionIndex` (тиждень сезону). Не збіглось — значить лічильник
    влаштований інакше, ніж ми думаємо, і чесніше віддати None, ніж вигадати день.
    """
    if not isinstance(race_data, dict):
        return None
    try:
        period = int(race_data.get("periodIndex"))
        section = int(race_data.get("sectionIndex"))
    except (TypeError, ValueError):
        return None
    if period < 0 or period // 7 != section:
        return None
    slot = period % 7
    if slot < 3:
        return None          # тренувальні дні — бойового номера ще немає
    return slot - 2
# Максимум колод на одного гравця за повний тиждень гонки (4 бойові дні × 4 колоди)
MAX_CW_PLAYER_WEEK_DECKS = 16
# Максимум очок (fame) за одну колоду в КВ — для розуміння шкали середнього
MAX_FAME_PER_DECK = 225
# Коефіцієнт перерахунку fame → «медалей».
# Офіційний API (participants[].fame, clans[].periodPoints, clans[].fame) і RoyaleAPI
# працюють в ОДНІЙ шкалі — славі гонки (0…225 за колоду). Окремих «медалей» ×8 не існує:
# 200 колод × 225 = 45 000 за бойовий день, 800 × 225 = 180 000 за тиждень.
# Раніше тут стояло 8: periodPoints множився/ділився назад майже всюди, але в гілці
# «річкова гонка, periodPoints» ділення на 8 лишалось без парного множення — і колонка
# «СЕР. СЛАВИ/КОЛ.» показувала ~21 замість ~170. Множник лишений іменованим, щоб не
# «зашивати» магічну одиницю в десяток формул.
CW_MEDALS_MULTIPLIER = 1
# Теоретичний максимум слави одного гравця за тиждень: 16 колод × 225
MAX_PLAYER_MEDALS_WEEK = MAX_CW_PLAYER_WEEK_DECKS * MAX_FAME_PER_DECK  # 3600
MAX_PLAYERS_CW = 50
MAX_WEEK_MEDALS = MAX_PLAYER_MEDALS_WEEK * MAX_PLAYERS_CW  # 180_000 (теор. макс. тижня; не кап для UI)
# Захист від зіпсованих відповідей API — не плутати з ігровим «максимумом» на екрані клієнта
CW_STATS_MEDALS_SANITY_MAX = 50_000_000
# Фізична межа «денних» медалей у річковій гонці: 200 колод × 225 слави.
CW_MAX_DAILY_MEDALS_NON_COLOSSEUM = MAX_CW_DECKS * MAX_FAME_PER_DECK * CW_MEDALS_MULTIPLIER
# Ідеальні медалі за одну колоду, якщо всі 800 колод відіграні на максимум (прогноз «як усі доб’ють норму»)
IDEAL_MEDALS_PER_DECK = MAX_WEEK_MEDALS / 800.0  # 225.0


def _cw_clamp_medals_sanity(medals: int) -> int:
    try:
        v = int(medals)
    except (TypeError, ValueError):
        return 0
    return max(0, min(v, CW_STATS_MEDALS_SANITY_MAX))


def _cw_median(values):
    vals = sorted(float(v) for v in values if v is not None)
    if not vals:
        return None
    n = len(vals)
    mid = n // 2
    if n % 2:
        return vals[mid]
    return (vals[mid - 1] + vals[mid]) / 2.0


def _cw_clan_member_count_from_info(clan_info) -> int:
    """Поточна кількість гравців у клані з GET /clans/{tag}: members / memberCount або len(memberList)."""
    if not clan_info or not isinstance(clan_info, dict):
        return 0
    n = _rr_nonneg_int(clan_info.get("members"))
    if n <= 0:
        n = _rr_nonneg_int(clan_info.get("memberCount"))
    if n <= 0:
        ml = clan_info.get("memberList")
        if isinstance(ml, list):
            n = len(ml)
    return n


def _cw_players_total_denominator(clan_info, participants_unique_len: int) -> int:
    """
    Знаменник дробу «ГРАЮТЬ СЬОГОДНІ» (A/B): спочатку members із профілю клану (реальний склад, ≤50),
    бо participants у currentriverrace інколи містить сотні рядків. Якщо members немає — len після дедупу.
    """
    m = _cw_clan_member_count_from_info(clan_info)
    if m > 0:
        return m
    u = int(participants_unique_len or 0)
    return max(u, 1)


def _cw_standing_api_rank(standing: dict) -> int:
    """Місце в гонці з riverracelog.standings[] (1 — найкраще). Якщо немає — 999 для сортування в кінець."""
    if not isinstance(standing, dict):
        return 999
    for key in ("rank", "Rank"):
        if key in standing:
            try:
                v = int(standing.get(key) or 0)
                return v if v > 0 else 999
            except (TypeError, ValueError):
                break
    raw = standing.get("clan") or standing.get("clanObj")
    if isinstance(raw, dict):
        for key in ("rank", "Rank"):
            if key in raw:
                try:
                    v = int(raw.get(key) or 0)
                    return v if v > 0 else 999
                except (TypeError, ValueError):
                    break
    return 999


def _cw_river_last_day_decks_stat(
    *,
    decks_used_week: int,
    decks_used_today: int,
    week_decks_by_tag: dict,
) -> int:
    """
    Оцінка колод останнього бойового дня (макс. 200 на клан) для riverracelog.
    1) сума decksUsedToday, якщо API ще не обнулив;
    2) max(нижня_оцінка_з_кумулятиву, рівномірно_тиждень/4);
    3) якщо тиждень «майже повний» (≥700) і база висока — додаємо частку від (800 − тиждень),
       щоб не занижувати 200/200 при du−12.
    """
    dt = max(0, int(decks_used_today or 0))
    if dt > 0:
        return min(200, dt)
    du_week = max(0, int(decks_used_week or 0))
    d_gap = _cw_estimate_last_river_race_day_decks(week_decks_by_tag)
    d_uniform = min(200, max(0, int(round(float(du_week) / 4.0))))
    base = max(d_gap, d_uniform)
    if du_week >= 700 and base >= 170:
        slack = max(0, 800 - min(du_week, 800))
        extra = min(200 - base, (slack * 200 + 399) // 800)
        return min(200, base + max(0, extra))
    return min(200, base)


def _cw_estimate_last_river_race_day_decks(week_decks_by_tag: dict) -> int:
    """
    З кумулятивних колод гравця за тиждень річкової гонки (cap 16) — оцінка колод на 4-й бойовий день:
    на кожного min(4, max(0, du − 12)) (мінімум колод 4-го дня, якщо перші три дні «повні» по 4).
    Сума по ростеру; якщо хтось пропускав середні дні, значення може занижуватись.
    """
    n = 0
    for du in (week_decks_by_tag or {}).values():
        try:
            du_i = int(du)
        except (TypeError, ValueError):
            continue
        du_i = max(0, min(16, du_i))
        n += min(4, max(0, du_i - 12))
    return n


def _cw_river_log_medals_last_battle_day(
    *,
    medals_week: int,
    period_points: int,
    decks_used_week: int,
    decks_used_stat: int,
) -> int:
    """
    Медалі для звіту «минулий тиждень» річкової гонки в шкалі останнього бойового дня.
    Якщо periodPoints у логу виглядає як денні медалі (≤ ліміту одного дня) — беремо його;
    інакше тижневі медалі × (оцінка колод ост. дня / колоди за тиждень).
    """
    pp = int(period_points or 0)
    if pp > CW_STATS_MEDALS_SANITY_MAX:
        pp = 0
    if 0 < pp <= CW_MAX_DAILY_MEDALS_NON_COLOSSEUM:
        return _cw_clamp_medals_sanity(pp)
    dw = max(1, int(decks_used_week))
    ds = max(0, int(decks_used_stat))
    return _cw_clamp_medals_sanity(
        int(round(float(int(medals_week or 0))) * float(ds) / float(dw))
    )


def _cw_race_is_colosseum_week(race_data):
    """
    Тиждень «Колізей» у live API (currentriverrace): periodType/state.
    Для riverracelog використовуй _cw_race_is_colosseum_week_from_log — там немає periodType.
    """
    if not isinstance(race_data, dict):
        return False
    pt = str(race_data.get("periodType") or "").lower()
    if "colosseum" in pt or "colo" in pt:
        return True
    st = str(race_data.get("state") or "").lower()
    if "colosseum" in st or "colo" in st:
        return True
    return False


def _cw_race_max_clan_decks_in_race(race_data) -> int:
    """Макс. сумарних decksUsed по кланах у записі гонки."""
    if not isinstance(race_data, dict):
        return 0
    mx = 0
    for st in race_data.get("standings") or []:
        v = RiverRaceClanStandingView.from_api_entry(st)
        if v:
            mx = max(mx, v.decks_used_total())
    return mx


def _cw_log_season_section(race_data):
    """(сезон, sectionIndex) із запису riverracelog; (None, None) якщо не розібрали."""
    if not isinstance(race_data, dict):
        return None, None
    sk = river_race_season_id_key(race_data.get("seasonId"))
    try:
        season = int(sk) if sk is not None else None
    except (TypeError, ValueError):
        season = None
    try:
        section = int(race_data.get("sectionIndex") or 0)
    except (TypeError, ValueError):
        section = None
    return season, section


def cw_colosseum_sections_from_log(log_items, current_season=None):
    """
    {сезон: sectionIndex тижня колізею} — вираховується з самого логу.

    Колізей — ОСТАННІЙ тиждень сезону, але довжина сезону плаває: буває 5 тижнів
    (колізей = section 4), буває 4 (колізей = section 3). Тому фіксоване правило
    «section >= 4» половину колізеїв не бачить і рахує їх як звичайну гонку.

    Сезон враховуємо, лише якщо він уже ЗАВЕРШЕНИЙ: є новіший сезон у лозі або
    current_season більший. Інакше «останнім» тижнем виявиться просто найсвіжіший
    зіграний тиждень поточного сезону.

    Чи повний сезон у лозі — питати не треба: riverracelog віддає суцільне вікно
    останніх тижнів без пропусків. Якщо в лозі є хоч один тиждень новішого сезону,
    то всі пізніші тижні старішого теж були б у вікні. Тобто максимальний бачений
    тиждень завершеного сезону і є його останній, навіть коли початок сезону вже
    випав за ліміт логу.
    """
    max_sec = {}
    for race in log_items or []:
        season, section = _cw_log_season_section(race)
        if season is None or section is None:
            continue
        max_sec[season] = max(max_sec.get(season, -1), section)
    if not max_sec:
        return {}
    newest_in_log = max(max_sec)
    out = {}
    for season, section in max_sec.items():
        finished = season < newest_in_log or (
            current_season is not None and season < current_season
        )
        if finished:
            out[season] = section
    return out


def _cw_current_season_num(clan_tag):
    """
    Номер поточного сезону КВ без зайвого запиту до API: беремо збережений у БД
    (пишеться при кожному вдалому визначенні сезону в /cw_stats). Потрібен, щоб
    зрозуміти, чи найсвіжіший сезон у лозі вже завершився.
    """
    try:
        v = river_race_season_id_key(_cw_last_known_season_from_db(clan_tag))
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _cw_colo_sections_for_clan_log(log_items, clan_tag):
    """Карта тижнів колізею для логу цього клану (див. cw_colosseum_sections_from_log)."""
    return cw_colosseum_sections_from_log(log_items, _cw_current_season_num(clan_tag))


def _cw_race_is_colosseum_week_from_log(race_data, colo_sections=None) -> bool:
    """
    Завершений тиждень у riverracelog (немає periodType).

    colo_sections — карта з cw_colosseum_sections_from_log: якщо сезон цього запису
    в ній є, відповідь точна. Без карти лишається стара евристика section >= 4,
    яка не бачить колізей у сезонах із чотирьох тижнів.
    """
    if _cw_race_is_colosseum_week(race_data):
        return True
    season, section = _cw_log_season_section(race_data)
    if section is None:
        return False
    if colo_sections and season is not None and season in colo_sections:
        return section == colo_sections[season]
    return section >= 4


def _cw_last_week_context_note_html(clan_tag, *, log_season, log_section, log_is_colosseum) -> str:
    """Пояснення, коли зараз колізей, а «минулий тиждень» — інший завершений тиждень з логу."""
    try:
        rd = api_request("currentriverrace", clan_tag=clan_tag)
        cur_colo = _cw_race_is_colosseum_week(rd) if rd else False
        cur_sec = int(rd.get("sectionIndex") or 0) if rd else -1
    except Exception:
        return ""
    if not cur_colo:
        return ""
    log_week = int(log_section or 0) + 1
    cur_week = cur_sec + 1
    log_kind = "колізей" if log_is_colosseum else "річкова гонка"
    sid = html.escape(str(log_season if log_season is not None else "?"))
    return (
        f"<i>Зараз у клану <b>колізей</b> (тиждень сезону {cur_week}). "
        f"Цей звіт — <b>завершений</b> тиждень {log_week} сезону {sid} ({log_kind}) з API-логу, "
        f"<b>не</b> поточний колізей. Пропуски по <b>днях</b> колізею (напр. 0/4 за день 1) — "
        f"кнопка «Пропущені колоди» під <code>/cw_stats</code>.</i>"
    )


def _cw_clan_battle_fame_units_and_medals(view, *, is_colosseum_week: bool = False):
    """
    Бойові одиниці слави f (без repair) та медалі для UI.

    clanScore у currentriverrace нерідко збігається з трофеями клану КВ (~5k), а не з медалями гонки — не беремо.
    Сума fame учасників = кумулятивна слава за тиждень; periodPoints з API для річкової гонки — слава
    поточного бойового дня (та сама шкала, 0…225 за колоду, як у RoyaleAPI).
    У тиждень колізею кумулятив за 4 дні — лишаємо стару логіку.
    """
    if view is None:
        return 0, 0
    sp_fame = view.sum_participant_fame_only()
    m_part = _cw_clamp_medals_sanity(sp_fame * CW_MEDALS_MULTIPLIER) if sp_fame > 0 else 0
    pp = _rr_nonneg_int(view.period_points)
    if pp > CW_STATS_MEDALS_SANITY_MAX:
        pp = 0

    # Річкова гонка: periodPoints — слава за поточний день бою (як у RoyaleAPI UI).
    # Не змішуємо з тижневим кумулятивом по participants.fame.
    if not is_colosseum_week and pp > 0:
        fam = max(1, pp // max(1, CW_MEDALS_MULTIPLIER))
        return fam, _cw_clamp_medals_sanity(pp)

    if m_part > 0:
        # periodPoints поза розумними межами або відсутній — лишаємось на сумі учасників
        if pp <= 0:
            return sp_fame, m_part
        # Малий periodPoints при великій сумі учасників — типово трофеї/інше, не медалі тижня
        if m_part >= pp * 2 and pp < 20000:
            return sp_fame, m_part
        tol = max(800, int(0.12 * max(m_part, pp, 1)))
        if abs(pp - m_part) <= tol:
            return max(1, pp // max(1, CW_MEDALS_MULTIPLIER)), _cw_clamp_medals_sanity(pp)
        if pp > m_part:
            return max(1, pp // max(1, CW_MEDALS_MULTIPLIER)), _cw_clamp_medals_sanity(pp)
        return sp_fame, m_part

    if pp >= 1:
        return max(1, pp // max(1, CW_MEDALS_MULTIPLIER)), _cw_clamp_medals_sanity(pp)

    sum_contrib = view.sum_participant_contribution()
    cf = _rr_nonneg_int(view.clan_fame)
    if cf > 0:
        f = cf
    elif sum_contrib > 0:
        f = sum_contrib
    else:
        f = _pick_clan_race_medals(view.period_points, 0, 0, 0)
    base = _cw_clamp_medals_sanity(f * CW_MEDALS_MULTIPLIER)
    return f, int(base)


def cw_participant_effective_decks(participant) -> int:
    """
    Колоди гравця за тиждень — із запобіжником проти неможливих даних.

    Понад MAX_FAME_PER_DECK слави за одну колоду в грі не дають, тому ceil(fame / 225)
    — гарантований мінімум колод. Беремо максимум із нього та значення з API: якщо API
    віддав менше колод, ніж фізично потрібно для такої слави, знаменник підтягується
    до можливого мінімуму замість того, щоб роздути середнє.

    На здорових даних не спрацьовує жодного разу (перевірено на riverracelog: нуль
    учасників із fame/decks > 225) — це саме запобіжник, а не корекція. Розрив із
    RoyaleAPI у ЖИВОМУ тижні має іншу причину: currentriverrace не тримає гравців,
    які вже вийшли з клану, а завершений тиждень у лозі віддає їх усіх, і там наші
    числа збігаються з RoyaleAPI точно.
    """
    du = _rr_nonneg_int(int(getattr(participant, "decks_used", 0) or 0))
    try:
        fam = int(float(getattr(participant, "fame", 0) or 0))
    except (TypeError, ValueError):
        fam = 0
    if fam <= 0:
        return du
    min_decks = -(-fam // MAX_FAME_PER_DECK)  # ceil(fam / 225)
    min_decks = min(min_decks, MAX_CW_PLAYER_WEEK_DECKS)
    return max(du, min_decks)


def cw_effective_decks_total(view) -> int:
    """Сума колод клану за тиждень із запобіжником (див. cw_participant_effective_decks)."""
    if view is None or not getattr(view, "participants", None):
        return 0
    return sum(cw_participant_effective_decks(p) for p in view.participants if p.tag)


def _cw_clan_mean_of_player_fame_per_deck(view):
    """
    Середнє «на 1 колоду» у шкалі слави API (fame): для кожного учасника
    fame_i / decksUsed_i (лише бій, поле fame), далі середнє арифметичне
    по тих, у кого decksUsed>0. Шкала на колоду: від 0 до 225 (3600/16 за повний тиждень).
    Та сама шкала, що й у колонці «медалей» (див. CW_MEDALS_MULTIPLIER).
    """
    if view is None or not getattr(view, "participants", None):
        return 0.0
    parts = []
    for p in view.participants:
        du = cw_participant_effective_decks(p)
        if du <= 0:
            continue
        fam = float(_rr_nonneg_int(int(p.fame or 0)))
        parts.append(fam / float(du))
    if not parts:
        return 0.0
    return sum(parts) / float(len(parts))


def _cw_view_effective_repair_points(view):
    """
    Ремонт для колонки «лодка» / total_progress: спочатку repairPoints клану (RiverRaceClan),
    потім сума repairPoints учасників (RiverRaceParticipant), потім legacy boatBattle* з API.
    """
    if view is None:
        return 0
    r = _rr_nonneg_int(getattr(view, "repair_points", 0))
    if r > 0:
        return r
    try:
        sp = view.sum_participant_repair_points()
    except Exception:
        sp = 0
    if sp > 0:
        return sp
    try:
        return _rr_nonneg_int(view.sum_participant_extra())
    except Exception:
        return 0


def _cw_find_season_id_in_json(obj, *, max_depth=8, _depth=0):
    """
    Обхід JSON currentriverrace (обмежена глибина): seasonId інколи лишається лише у вкладених об'єктах.
    """
    if _depth > max_depth:
        return None
    if isinstance(obj, dict):
        for key in ("seasonId", "seasonID", "riverRaceSeasonId", "clanWarSeasonId"):
            if key in obj:
                v = obj.get(key)
                if v is not None and v != "":
                    return v
        for v in obj.values():
            r = _cw_find_season_id_in_json(v, max_depth=max_depth, _depth=_depth + 1)
            if r is not None:
                return r
    elif isinstance(obj, list) and _depth < max_depth:
        for item in obj[:40]:
            r = _cw_find_season_id_in_json(item, max_depth=max_depth, _depth=_depth + 1)
            if r is not None:
                return r
    return None


def _cw_season_from_log_items(log_items, current_section):
    """
    seasonId ПОТОЧНОЇ гонки, виведений з riverracelog.

    У лозі лише ЗАВЕРШЕНІ тижні, тому брати seasonId першого запису напряму не можна:
    після останнього тижня сезону це вже минулий сезон, і бот показував би 134, коли
    насправді йде 135. Беремо найновіший запис і порівнюємо його тиждень із поточним:
    якщо поточний тиждень не пізніший за останній завершений — сезон уже наступний.
    """
    newest = None
    for it in log_items or []:
        if not isinstance(it, dict):
            continue
        sid = it.get("seasonId")
        if sid is None or sid == "":
            continue
        try:
            sid_i = int(sid)
        except (TypeError, ValueError):
            return sid  # нечисловий id — рахувати нічого, віддаємо як є
        try:
            sec = int(it.get("sectionIndex") or 0)
        except (TypeError, ValueError):
            sec = 0
        if newest is None or (sid_i, sec) > newest:
            newest = (sid_i, sec)
    if newest is None:
        return None
    sid_i, sec = newest
    try:
        cur_sec = int(current_section)
    except (TypeError, ValueError):
        return sid_i
    return sid_i + 1 if cur_sec <= sec else sid_i


def _cw_season_from_rival_logs(race_data, own_tag_norm, current_section, limit=2):
    """
    Сезон із логу суперників по цій самій гонці — для щойно створених кланів, у яких
    власний riverracelog ще порожній (жодного завершеного тижня). Сезон у всіх кланів
    заплива однаковий, тож будь-який суперник підходить.
    """
    if not isinstance(race_data, dict):
        return None
    tried = 0
    for c in race_data.get("clans") or []:
        if not isinstance(c, dict):
            continue
        inner = _rr_clan_obj(c)
        t = normalize_tag(inner.get("tag") or c.get("tag", ""))
        if not t or t == own_tag_norm:
            continue
        try:
            sid = _cw_season_from_log_items(
                _riverracelog_items(clan_tag=t), current_section
            )
        except Exception:
            sid = None
        if sid is not None:
            return sid
        tried += 1
        if tried >= limit:
            break
    return None


def _cw_last_known_season_from_db(clan_tag):
    nt = normalize_tag(clan_tag or CLAN_TAG)
    if not nt:
        return None
    rec = (db.get("clans") or {}).get(nt) or {}
    v = rec.get("last_cw_season_id")
    if v is None or v == "":
        return None
    return v


def _cw_maybe_persist_last_season_id(clan_tag, season_id):
    if season_id is None or season_id == "":
        return
    nt = normalize_tag(clan_tag or CLAN_TAG)
    if not nt:
        return
    try:
        rec = db.setdefault("clans", {}).setdefault(nt, {})
        if rec.get("last_cw_season_id") == season_id:
            return
        rec["last_cw_season_id"] = season_id
        save_db(db)
    except Exception:
        pass


def _cw_season_id_from_log_matching_race_pool(race_data, log_items):
    """
    Якщо currentriverrace без seasonId, шукаємо в riverracelog запис, де в standings
    ті самі теги кланів, що й у поточній гонці — seasonId там зазвичай збігається з «живим» тижнем.
    """
    if not isinstance(race_data, dict) or not isinstance(log_items, list):
        return None
    tags = set()
    for c in race_data.get("clans") or []:
        if not isinstance(c, dict):
            continue
        inner = _rr_clan_obj(c)
        t = normalize_tag(inner.get("tag") or c.get("tag", ""))
        if t:
            tags.add(t)
    if not tags:
        return None
    for it in log_items:
        if not isinstance(it, dict):
            continue
        pool = set()
        for st in it.get("standings") or []:
            v = RiverRaceClanStandingView.from_api_entry(st)
            if v and v.tag:
                pool.add(v.tag)
        overlap = tags & pool
        if pool == tags or (len(tags) >= 4 and len(overlap) >= len(tags) - 1):
            cand = it.get("seasonId")
            if cand is not None and cand != "":
                return cand
    return None


def _resolve_cw_season_id(race_data, clan_tag=None):
    """
    У відповіді currentriverrace поле seasonId іноді відсутнє або порожнє.
    Тоді: клани в тілі → повний обхід JSON → riverracelog (sectionIndex / будь-який запис)
    → останній відомий seasonId у db для цього клану (після успішних /cw_stats).
    """
    if not isinstance(race_data, dict):
        return None
    sid = race_data.get("seasonId")
    if sid is not None and sid != "":
        return sid
    for c in race_data.get("clans") or []:
        if isinstance(c, dict):
            cand = c.get("seasonId")
            if cand is not None and cand != "":
                return cand
            inner = _rr_clan_obj(c)
            if isinstance(inner, dict):
                cand = inner.get("seasonId")
                if cand is not None and cand != "":
                    return cand
    nested = _cw_find_season_id_in_json(race_data)
    if nested is not None:
        return nested
    tag = clan_tag or CLAN_TAG
    try:
        log_items = _riverracelog_items(clan_tag=tag)
    except Exception:
        log_items = []
    try:
        sec_raw = race_data.get("sectionIndex")
        section = int(sec_raw) if sec_raw is not None else None
    except (TypeError, ValueError):
        section = None
    sid_log = _cw_season_from_log_items(log_items, section)
    if sid_log is not None:
        return sid_log
    # Власного логу немає (щойно створений клан — жодного завершеного тижня).
    # Сезон беремо з логу суперників по цій самій гонці.
    sid_rival = _cw_season_from_rival_logs(race_data, normalize_tag(tag), section)
    if sid_rival is not None:
        return sid_rival
    pool_sid = _cw_season_id_from_log_matching_race_pool(race_data, log_items)
    if pool_sid is not None:
        return pool_sid
    return _cw_last_known_season_from_db(tag)


def get_cw_race_stats_data(clan_tag=None):
    """
    Отримує дані поточної КВ для всіх кланів у гонці (для тексту та картинки).
    Повертає (rows, max_decks_week, is_training, season_id, section_index, day_1based, is_colosseum_week).
    Макс. колод: день 1 → 200, день 2 → 400, день 3 → 600, день 4 → 800 (кожен тиждень окремо).
    """
    race_data = api_request("currentriverrace", clan_tag=clan_tag)
    if not race_data:
        return None, 200, False, None, None, 1, False
    clans = race_data.get("clans", [])
    season_id = _resolve_cw_season_id(race_data, clan_tag=clan_tag or CLAN_TAG)
    if season_id is not None:
        _cw_maybe_persist_last_season_id(clan_tag or CLAN_TAG, season_id)
    section_index = race_data.get("sectionIndex", 0)
    if section_index is None:
        section_index = 0
    # Тренувальні дні: немає активної гонки (порожні clans)
    is_training = not clans
    if is_training:
        is_colosseum_hint = _cw_race_is_colosseum_week(race_data)
        return None, 800, True, season_id, section_index, 1, is_colosseum_hint
    # Бойовий день гонки (1–4): ліміт колод 200×день. НЕ плутати з sectionIndex — це тиждень СЕЗОНУ (0…4), не день бою.
    day_1based = _cw_race_day_effective_from_race_data(race_data, clan_tag=clan_tag or CLAN_TAG)
    max_decks_week = day_1based * 200  # 200, 400, 600, 800
    is_colosseum_week = _cw_race_is_colosseum_week(race_data)

    focus_norm = normalize_tag(clan_tag or CLAN_TAG)
    _cw_stats_debug_dump_focus_clan_json(race_data, focus_norm)

    rows = []
    clan_info_cache = {}
    for c in clans:
        view = RiverRaceClanStandingView.from_api_entry(c)
        if view is None:
            continue
        view = replace(
            view,
            participants=river_race_participants_dedupe_by_tag(view.participants),
        )
        if (
            CW_STATS_DEBUG
            and view.tag == focus_norm
            and view.first_participant_raw_keys
        ):
            unk = frozenset(view.first_participant_raw_keys) - KNOWN_RIVER_RACE_PARTICIPANT_KEYS
            if unk:
                _cw_stats_trace(
                    "cw_stats unknown participant API keys (sample): %s",
                    sorted(unk),
                )
        name = view.name
        tag = view.tag
        info = clan_info_cache.get(tag)
        if info is None and tag:
            info = clan_info_request(tag)
            clan_info_cache[tag] = info
        sum_contrib = view.sum_participant_contribution()
        decks_used = view.decks_used_total()
        decks_used_today = view.decks_used_today_total()
        battle_fame_units, medals_points = _cw_clan_battle_fame_units_and_medals(
            view, is_colosseum_week=is_colosseum_week
        )
        repair_pts = _cw_view_effective_repair_points(view)
        boat_display = _rr_nonneg_int(view.clan_fame)
        # fame у рядку — внутрішні одиниці (для тексту ×8); медалі — уже в масштабі як у грі
        total_progress = battle_fame_units + repair_pts
        players_total = _cw_players_total_denominator(info, len(view.participants))
        players_played_today = sum(1 for p in view.participants if p.decks_used_today > 0)
        players_not_finished_today = sum(
            1 for p in view.participants if 0 < p.decks_used_today < 4
        )
        players_zero_today = sum(1 for p in view.participants if p.decks_used_today == 0)
        players_four_decks_today = sum(1 for p in view.participants if p.decks_used_today >= 4)
        # Зважене середнє (сума медалей / сума колод) — для прогнозу та логів.
        # Знаменник мусить бути в тому ж періоді, що й чисельник. periodPoints — це
        # медалі ДНЯ; коли його немає (клан уже фінішував у гонці й очок за день 0),
        # медалі беруться з ТИЖНЕВОЇ суми слави учасників — тоді й колоди тижневі.
        # Раніше тижневу славу ділили на колоди сьогодні й виходило 1010 замість 170.
        pp_raw_for_avg = _rr_nonneg_int(view.period_points)
        if is_colosseum_week or pp_raw_for_avg <= 0:
            decks_for_avg = decks_used if decks_used > 0 else decks_used_today
        else:
            decks_for_avg = decks_used_today if decks_used_today > 0 else decks_used
        avg_weighted = medals_points / decks_for_avg if decks_for_avg else 0.0
        # Колонка «Середнє 1 колоди» — слава/колода (0…225). Пріоритет — зважене (сума слави клану /
        # сума колод клану), бо саме так рахує RoyaleAPI; це узгоджує наші цифри з альянсом.
        avg_mean_players = _cw_clan_mean_of_player_fame_per_deck(view)
        avg_weighted_fame = avg_weighted / float(CW_MEDALS_MULTIPLIER) if avg_weighted else 0.0
        # Два середніх, бо вони відповідають на різні питання:
        # avg      — за поточний бойовий день (медалі дня / колоди дня): як граємо саме зараз.
        # avg_week — за всі бойові дні тижня (сума слави учасників / сума їхніх колод):
        #            стабільна оцінка сили клану, саме її показує RoyaleAPI.
        avg_per_slot = avg_weighted_fame if avg_weighted_fame > 0 else avg_mean_players
        # Понад MAX_FAME_PER_DECK за колоду в грі не дають — усе вище означає биті
        # або змішані дані, і такому числу в таблиці не місце.
        avg_per_slot = min(float(avg_per_slot), float(MAX_FAME_PER_DECK))
        week_fame = view.sum_participant_fame_only()
        # Знаменник — колоди з запобіжником проти неможливих даних (fame/decks > 225).
        decks_week_eff = cw_effective_decks_total(view) or decks_used
        # Плюс ті, хто вийшов посеред тижня: гра прибирає їх зі списку разом із цифрами,
        # і середнє розходилось з RoyaleAPI до 3% (clan_bot/race_week_acc.py).
        try:
            from . import race_week_acc

            _gone_f, _gone_d = race_week_acc.extra(focus_norm, tag, section_index)
        except Exception as e:
            logger.debug("race_week extra %s: %s", tag, e)
            _gone_f, _gone_d = 0, 0
        week_fame += _gone_f
        decks_week_eff += _gone_d
        avg_week_weighted = (week_fame / decks_week_eff) if decks_week_eff > 0 else 0.0
        if avg_week_weighted <= 0:
            avg_week_weighted = avg_per_slot
        avg_week_weighted = min(float(avg_week_weighted), float(MAX_FAME_PER_DECK))
        cw_trophies = info.get("clanWarTrophies") if info else None
        if cw_trophies is None:
            cw_trophies = 0
        badge_id = (
            view.clan_obj.get("badgeId")
            or view.raw_outer.get("badgeId")
            or (info.get("badgeId") if info else None)
        )
        rows.append({
            "name": name,
            "tag": tag,
            "fame": total_progress,
            "medals": medals_points,
            "period_points_raw": _rr_nonneg_int(view.period_points),
            "decks_used": decks_used,
            "decks_used_today": decks_used_today,
            "repair_points": repair_pts,
            "boat_display": boat_display,
            "players_total": players_total,
            "players_played_today": players_played_today,
            "players_not_finished_today": players_not_finished_today,
            "players_zero_today": players_zero_today,
            "players_four_decks_today": players_four_decks_today,
            "avg": avg_per_slot,
            "avg_week": avg_week_weighted,
            "avg_weighted": avg_weighted,
            "cw_trophies": cw_trophies,
            "badge_id": badge_id,
        })
        _cw_stats_trace(
            "cw_stats source clan=%s name=%s periodPoints=%s clanScore=%s clanFame=%s sumPartFame=%s "
            "sumPartContrib=%s participantsExtra=%s battleFameUnits=%s medalsDisplay=%s repair=%s "
            "decksToday=%s decksUsed=%s avgMeanFamePerDeck=%.2f avgWeightedMedalsPerDeck=%.2f",
            tag,
            name,
            view.period_points,
            view.clan_score,
            view.clan_fame,
            view.sum_participant_fame_only(),
            sum_contrib,
            view.sum_participant_extra(),
            battle_fame_units,
            medals_points,
            repair_pts,
            decks_used_today,
            decks_used,
            avg_mean_players,
            avg_weighted,
        )
        if tag == focus_norm:
            try:
                _cw_race_update_tracker(
                    focus_norm,
                    season_id,
                    int(section_index or 0),
                    day_1based,
                    view,
                )
            except Exception as e:
                logger.debug(f"cw_deck_tracker update: {e}")
    if rows and not is_colosseum_week:
        baseline_ratios = []
        for r in rows:
            dt = int(r.get("decks_used_today", 0) or 0)
            m = int(r.get("medals", 0) or 0)
            pp = int(r.get("period_points_raw", 0) or 0)
            if dt <= 0:
                continue
            if pp <= 0:
                continue
            if 0 < m <= CW_MAX_DAILY_MEDALS_NON_COLOSSEUM:
                baseline_ratios.append(m / float(dt))
        baseline_ratio = _cw_median(baseline_ratios)
        for r in rows:
            dt = int(r.get("decks_used_today", 0) or 0)
            m = int(r.get("medals", 0) or 0)
            pp = int(r.get("period_points_raw", 0) or 0)
            suspicious = m > CW_MAX_DAILY_MEDALS_NON_COLOSSEUM
            missing_pp = pp <= 0
            if dt <= 0 or (not suspicious and not missing_pp):
                continue
            if baseline_ratio is None:
                continue
            est = _cw_clamp_medals_sanity(int(round(baseline_ratio * dt)))
            if est <= 0:
                continue
            battle_fame_units = max(1, est // max(1, CW_MEDALS_MULTIPLIER))
            repair_pts = int(r.get("repair_points", 0) or 0)
            r["medals"] = est
            r["fame"] = battle_fame_units + repair_pts
            decks_for_avg = dt if dt > 0 else int(r.get("decks_used", 0) or 0)
            if decks_for_avg > 0:
                r["avg_weighted"] = est / float(decks_for_avg)
                # Колонка «сер. слави» бралася з ДОнормалізаційного значення й лишалась
                # зіпсованою (1010 при медалях 16799 і 99 колодах), а від неї ще й
                # рахувався прогноз «МЕДАЛІ МАКС» — 202122 замість 34000.
                r["avg"] = min(est / float(decks_for_avg), float(MAX_FAME_PER_DECK))
            _cw_stats_trace(
                "cw_stats normalize river medals clan=%s pp=%s oldMedals=%s newMedals=%s decksToday=%s baseline=%.2f",
                r.get("tag"),
                pp,
                m,
                est,
                dt,
                baseline_ratio,
            )
    # Колізей: денних очок гра не дає (periodPoints = 0 у всіх, перевірено 02.10.2026), тож «середнє за
    # день» — приріст від знімка кінця вчорашнього дня (race_overview.record_day_snapshot), а за 4 дні —
    # avg_week, як у звичайному тижні.
    if rows and is_colosseum_week:
        try:
            # День — ІГРОВИЙ, як у знімках (record_day_snapshot пише game_day), а не за календарем клану.
            colosseum_day_avg(rows, focus_norm, cw_race_day_by_game_clock(race_data) or day_1based, race_data)
        except Exception as e:
            logger.debug("cw_stats: денне середнє колізею: %s", e)
    # Порядок як у грі та на RoyaleAPI — за позицією човна (clan.fame), медалі лише
    # як тайбрейк. Сортування за медалями давало інший топ-1, ніж бачать соруки в клієнті.
    rows.sort(key=lambda x: (x.get("boat_display", 0), x.get("medals", 0)), reverse=True)
    # Тренувальні дні: клани є, але гонка ще не почалась — у всіх 0 слави та 0 колод
    if rows and all((r.get("medals", 0) == 0 and r.get("repair_points", 0) == 0 and r["decks_used"] == 0) for r in rows):
        return None, 800, True, season_id, section_index, day_1based, is_colosseum_week
    return rows, max_decks_week, False, season_id, section_index, day_1based, is_colosseum_week


def cw_race_state_for_auto_jobs(clan_tag=None):
    """
    Стан river race для авто-нагадувань (Royale API: currentriverrace).
    Повертає (is_training, season_id, section_index, day_1based, is_colosseum_week).

    is_training True — тренувальні дні або гонка ще без колод/очок (бойові дні ще не пішли):
    планувальник не шле авто-перевірку КВ і авто-захист.

    is_colosseum_week — тиждень колізею (4 дні кумулятиву); евристика «гонка за 3 дні» не застосовується.

    Якщо відповіді API немає — (True, None, None, 1, False): is_training=True,
    щоб авто-нагадування НЕ надсилались при недоступному API.
    """
    try:
        _rows, _max_d, is_training, season_id, section_index, day_1based, is_col = get_cw_race_stats_data(
            clan_tag=clan_tag
        )
        return (
            bool(is_training),
            season_id,
            section_index,
            int(day_1based or 1),
            bool(is_col),
        )
    except Exception:
        # API недоступний — безпечний дефолт: вважаємо тренування, нагадування не надсилаємо.
        return True, None, None, 1, False


def _clan_conf_by_normalized_tag(norm_tag: str):
    """Конфіг клану з db['clans'] за нормалізованим тегом."""
    if not norm_tag:
        return None
    clans = db.get("clans") or {}
    for key, c in clans.items():
        if not isinstance(c, dict):
            continue
        t = normalize_tag(c.get("tag") or key)
        if t == norm_tag:
            return c
    return None


def cw_battle_day_by_clan_schedule(conf):
    """
    Бойовий день гонки 1–4 за локальним cw_day_end клану (типово 12:30).
    Повертає None під час тренування.
    """
    if not conf or is_cw_training_by_schedule(conf):
        return None
    return cw_battle_day_at(conf, normalize_tag(conf.get("tag")))


def _cw_is_within_minutes_of_battle_day_end(conf, minutes=None, clan_tag=None):
    """Чи зараз вікно знімка (типово 12:20–12:25 при кінці 12:30)."""
    norm = normalize_tag(clan_tag or (conf or {}).get("tag"))
    if not norm or not conf or is_cw_training_by_schedule(conf):
        return False
    tz = _get_timezone(conf.get("timezone", "Europe/Kyiv"))
    now_local = datetime.now(timezone.utc).astimezone(tz)
    return cw_is_in_snapshot_window(conf, norm, now_local)


def _cw_scheduler_should_run_end_snapshot(conf, now_local, clan_tag=None):
    """Автознімок за 5–10 хв до cw_day_end (типово 12:20–12:25 при кінці 12:30)."""
    if is_cw_training_by_schedule(conf):
        return False
    norm = normalize_tag(clan_tag or (conf or {}).get("tag"))
    if not norm or not cw_battle_day_at(conf, norm):
        return False
    return cw_is_in_snapshot_window(conf, norm, now_local)


def _cw_roster_tags(clan_norm):
    members_data = api_request("members", clan_tag=clan_norm)
    if members_data:
        return {
            normalize_tag(m.get("tag", ""))
            for m in (members_data.get("items") or [])
            if m.get("tag")
        }
    return {
        t
        for t, p in (db.get("players") or {}).items()
        if p.get("in_clan") and normalize_tag(p.get("clan_tag", "")) == clan_norm
    }


def _cw_join_fields_for_new_member(clan_tag):
    """День вступу в поточну гонку КВ — щоб не рахувати пропуски до цього дня."""
    norm = normalize_tag(clan_tag)
    if not norm:
        return {}
    is_training, season_id, section_index, day_1based, _is_col = cw_race_state_for_auto_jobs(
        clan_tag=norm
    )
    if is_training or not (1 <= int(day_1based or 0) <= 4):
        return {}
    return {
        "cw_joined_race_key": _cw_race_tracker_key(season_id, section_index),
        "cw_joined_battle_day": int(day_1based),
        "cw_joined_ts": int(time.time()),
    }


def _cw_player_in_clan_at_ts(clan_norm, tag, ts):
    """
    Чи був гравець у клані на момент ts — за журналом вступів/виходів (archive_store.member_events()).
    True/False, або None, якщо подій до цього моменту немає (не знаємо — не фільтруємо).
    """
    try:
        ts_i = int(ts or 0)
    except (TypeError, ValueError):
        return None
    if ts_i <= 0 or not clan_norm or not tag:
        return None
    last_type = None
    events = [
        e
        for e in (archive_store.member_events())
        if e.get("tag") == tag and normalize_tag(e.get("clan_tag")) == clan_norm
    ]
    for e in sorted(events, key=lambda x: int(x.get("ts") or 0)):
        if int(e.get("ts") or 0) > ts_i:
            break
        last_type = e.get("type")
    if last_type is None:
        return None
    return last_type != "leave"


def _cw_battle_day_end_ts_estimate(dbt, day_num):
    """
    Приблизний час кінця бойового дня day_num у цій гонці.
    Точний — з end_snapshot_ts цього дня; інакше екстраполяція від будь-якого
    іншого знятого дня (±24 год на день). Потрібен для старих записів у БД,
    де знімка саме цього дня немає.
    """
    snaps = (dbt or {}).get("end_snapshot_ts") or {}
    try:
        exact = snaps.get(str(int(day_num)))
    except (TypeError, ValueError):
        return None
    if exact:
        return int(exact)
    for d_str, ts in snaps.items():
        try:
            return int(ts) + (int(day_num) - int(d_str)) * 86400
        except (TypeError, ValueError):
            continue
    return None


def _cw_player_was_in_clan_on_day(tag, day_num, clan_norm, dbt):
    """
    Чи був гравець у складі клану на кінець бойового дня day_num.
    1) знімок складу того дня (roster_by_day) — найточніше;
    2) лог member_events на (оцінений) момент кінця того дня;
    3) None — даних немає, не фільтруємо (щоб не стирати справжні пропуски).
    """
    dbt = dbt or {}
    day_roster = (dbt.get("roster_by_day") or {}).get(str(day_num))
    if day_roster:
        return tag in set(day_roster)
    return _cw_player_in_clan_at_ts(
        clan_norm, tag, _cw_battle_day_end_ts_estimate(dbt, day_num)
    )


def _cw_day_roster_tags(clan_norm, day_num, dbt):
    """Склад клану за день day_num: збережений знімок, інакше поточний склад з API."""
    saved = ((dbt or {}).get("roster_by_day") or {}).get(str(day_num))
    if saved:
        return set(saved)
    return _cw_roster_tags(clan_norm) or set()


def _cw_player_required_from_battle_day(tag, pinfo, race_key, dbt, day_cur=4):
    """
    З якого бойового дня (1–4) гравець зобов'язаний відігравати колоди в цій гонці.
    Пріоритет: sync (cw_joined_*) → евристика пізнього вступу → знімок дня 1 → first_seen_day → 1.
    """
    pinfo = pinfo or {}
    if race_key and pinfo.get("cw_joined_race_key") == race_key:
        return max(1, min(4, int(pinfo.get("cw_joined_battle_day") or 1)))

    daily = (dbt or {}).get("daily") or {}
    cum = int(((dbt or {}).get("cum") or {}).get(tag) or 0)
    day_cur = max(1, min(4, int(day_cur or 4)))

    if day_cur >= 2 and cum > 0:
        prior_sum = sum(
            int((daily.get(str(d)) or {}).get(tag) or 0) for d in range(1, day_cur)
        )
        if prior_sum == 0:
            played_days = max(1, (cum + 3) // 4)
            join_est = max(1, day_cur - played_days + 1)
            if join_est > 1:
                return join_est

    if tag in (daily.get("1") or {}):
        return 1
    fs = (dbt.get("first_seen_day") or {}).get(tag)
    if fs is not None:
        return max(1, min(4, int(fs)))
    return 1


def _cw_repair_first_seen_days(dbt, clan_norm):
    """Виправляє first_seen_day=3 для ветеранів після деплою в середині тижня."""
    if not dbt:
        return dbt
    daily = dbt.get("daily") or {}
    d1 = daily.get("1") or {}
    if not d1:
        return dbt
    first_seen = dbt.setdefault("first_seen_day", {})
    changed = False
    for tag in d1:
        if first_seen.get(tag) != 1:
            first_seen[tag] = 1
            changed = True
    if changed:
        touch_clan_persist_field(clan_norm, "cw_deck_tracker_last_ok_ts")
        save_db(db)
    return dbt


def _cw_player_eligible_for_battle_day(tag, day_num, pinfo, race_key, dbt, day_cur=4):
    if day_num < 1 or day_num > 4:
        return False
    return day_num >= _cw_player_required_from_battle_day(
        tag, pinfo, race_key, dbt, day_cur=day_cur
    )


def _cw_participant_tags_from_view(view):
    if not view or not getattr(view, "participants", None):
        return set()
    return {p.tag for p in view.participants if p.tag}


_CW_TODAY_LOGGED = set()


def _cw_week_today(clan_norm, race_data, participants):
    """
    «Колоди сьогодні» з тижневого лічильника: {тег: 0–4}. Див. `cw_today.py`.

    Денний лічильник гри буває збитий (Sigtÿr, 14.09.2026: зіграв 3 колоди, гра
    казала 0, тижневий лічильник їх мав). Той, хто кличе, бере більше з двох.
    """
    from . import cw_today

    if not clan_norm:
        return {}
    store = db.setdefault("cw_today_base", {})
    try:
        base, today = cw_today.update(store.get(clan_norm), race_data, participants)
    except Exception as e:  # noqa: BLE001 — підстраховка, а не основний лічильник
        logger.debug("cw_today %s: %s", clan_norm, e)
        return {}
    if base is None:
        store.pop(clan_norm, None)
    elif base is not store.get(clan_norm):
        store[clan_norm] = base
    return today


def _cw_log_today_mismatch(clan_norm, race_data, tag, game_value, week_value):
    """Раз на день на гравця: щоб такі випадки було видно, а лог не засмічувався."""
    key = (clan_norm, str((race_data or {}).get("periodIndex")), tag)
    if key in _CW_TODAY_LOGGED:
        return
    _CW_TODAY_LOGGED.add(key)
    logger.info(
        "cw today: %s у клані %s — гра каже %s/4 за сьогодні, тижневий лічильник %s/4; беремо більше",
        tag, clan_norm, game_value, week_value,
    )


def _cw_day_played_map_from_view(view, roster, clan_norm=None, race_data=None):
    """
    Скільки колод відіграно сьогодні (0–4) по тегу — з live API.
    Лише учасники гонки (participants); інших зі складу клану не додаємо як 0/4.

    З `clan_norm` і `race_data` — з поправкою на збитий денний лічильник гри.
    """
    participant_tags = _cw_participant_tags_from_view(view)
    out = {}
    if not view:
        return out
    week_today = _cw_week_today(clan_norm, race_data, view.participants) if race_data else {}
    for p in view.participants:
        if not p.tag or p.tag not in roster:
            continue
        game = min(4, max(0, int(p.decks_used_today or 0)))
        out[p.tag] = max(game, int(week_today.get(p.tag, 0) or 0))
    # Теги в roster без запису в participants — не в гонці (ще не вступили / не в КВ).
    return out


class _SkipStreak(Exception):
    """День після фінішу: знімок пишемо, вогник не чіпаємо."""


def capture_cw_end_of_day_decks(clan_tag):
    """
    Знімок колод на кінець бойового дня (decksUsedToday → daily[день]).
    Викликається автоматично о 12:55 і при відкритті «пропусків» за 5 хв до 13:00.
    """
    norm = normalize_tag(clan_tag)
    if not norm:
        return False
    conf = _clan_conf_by_normalized_tag(norm)
    if not conf:
        return False
    is_training_api, season_id, section_index, day_1based, is_colosseum_week = (
        cw_race_state_for_auto_jobs(clan_tag=norm)
    )
    if is_cw_training_effective(is_training_api, is_colosseum_week, conf):
        return False
    view, rd = _get_clan_river_race_view(norm)
    if not view or not rd:
        return False
    day_cur = _cw_race_day_1based_from_race_data(rd, clan_tag=norm)
    if day_cur < 1 or day_cur > 4:
        return False

    season_rd = _resolve_cw_season_id(rd, clan_tag=norm)
    si = int(rd.get("sectionIndex") or 0)
    _cw_race_update_tracker(norm, season_rd, si, day_cur, view)

    trackers = db.setdefault("cw_deck_tracker", {})
    dbt = trackers.setdefault(norm, {})
    if not _cw_tracker_matches_race(dbt, _cw_race_tracker_key(season_rd, si)):
        return False

    roster = _cw_roster_tags(norm)
    if not roster:
        return False

    day_key = str(day_cur)
    day_played = _cw_day_played_map_from_view(view, roster, norm, rd)
    daily = dbt.setdefault("daily", {})
    daily[day_key] = day_played
    # Склад саме цього дня — щоб пізніші вихід/вступ не переписували пропуски заднім числом.
    dbt.setdefault("roster_by_day", {})[day_key] = sorted(roster)
    dbt["cum"] = {p.tag: int(p.decks_used or 0) for p in view.participants if p.tag}
    snap_ts = dbt.setdefault("end_snapshot_ts", {})
    snap_ts[day_key] = int(time.time())
    # 🔥 Вогник (clan_bot/cw_streak.py): саме цей знімок — кінець бойового дня, тож і рахуємо тут.
    # Помилка вогника не має зіпсувати знімок, на якому тримаються «пропуски».
    # День після фінішу (clan_bot/cw_finish.py) вогника не рухає — він заморожений.
    try:
        from . import cw_finish, cw_streak

        if cw_finish.day_after_finish(db, norm, si, day_cur):
            raise _SkipStreak()

        race_key = dbt.get("race_key") or _cw_race_tracker_key(season_rd, si)
        players_db = db.get("players") or {}
        cw_streak.record_day(
            db, norm, conf, race_key, day_cur, day_played,
            eligible=lambda t: _cw_player_eligible_for_battle_day(
                t, day_cur, players_db.get(t) or {}, race_key, dbt, day_cur=day_cur),
            prior_daily=daily,
        )
    except _SkipStreak:
        logger.info("cw_streak: %s день %s — після фінішу, вогник заморожено", norm, day_cur)
    except Exception as e:  # noqa: BLE001
        logger.warning("cw_streak: %s день %s: %s", norm, day_cur, e, exc_info=True)
    touch_clan_persist_field(norm, "cw_deck_tracker_last_ok_ts")
    save_db(db)
    logger.info(
        "cw_end_snapshot: clan=%s day=%s players=%s incomplete=%s",
        norm,
        day_cur,
        len(day_played),
        sum(1 for v in day_played.values() if int(v or 0) < 4),
    )
    return True


def _cw_announce_finish(norm, fin):
    """Привітання в основний чат клану — раз на тиждень, коли лодка допливла раніше за 4-й день."""
    from . import cw_finish

    conf = _clan_conf_by_normalized_tag(norm) or {}
    chat = conf.get("main_chat_id")
    if not chat or conf.get("paused") or int(fin.get("day") or 4) >= 4:
        return False
    try:
        bot.send_message(chat, cw_finish.congrats_text(conf.get("name") or norm, int(fin["day"]),
                                                       conf.get("language") or "uk"), parse_mode="HTML")
        logger.info("cw_finish: %s фінішував за %s дні — привітання в чат", norm, fin["day"])
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("cw_finish: привітання %s не надіслано: %s", norm, e)
        return False


def _cw_apply_real_day(norm, closed):
    """
    День закрито за годинником гри (cw_real_day.observe) — дописати точні числа в кошик того дня:
    поточного тижня, а якщо тиждень уже закрився — в архів минулого. Вогник цього дня перераховуємо:
    хто дограв у останні хвилини, не має втратити серію через ранній знімок.
    """
    from . import cw_real_day

    section, day, played = closed.get("section"), int(closed.get("day") or 0), closed.get("played") or {}
    if not (1 <= day <= 4) or section is None:
        return 0
    conf = _clan_conf_by_normalized_tag(norm)
    dbt = (db.get("cw_deck_tracker") or {}).get(norm) or {}
    suffix = f"_{int(section)}"
    target, archived = None, False
    if str(dbt.get("race_key") or "").endswith(suffix):
        target = dbt
    else:
        rec = archive_store.deck_archive_for(norm) or {}
        if str(rec.get("race_key") or "").endswith(suffix):
            target, archived = dict(rec), True
    if target is None:
        logger.info("cw_real_day: %s день %s (тиждень %s) — немає кошика цього тижня, пропускаю", norm, day, section)
        return 0
    daily = target.setdefault("daily", {})
    day_map = daily.setdefault(str(day), {})
    roster_day = (target.get("roster_by_day") or {}).get(str(day))
    raised = cw_real_day.merge_day(day_map, played, roster_day, None if archived else _cw_roster_tags(norm))
    target.setdefault("real_day_ts", {})[str(day)] = int(closed.get("ts") or time.time())
    if archived:
        archive_store.save_deck_archive(norm, target)
    from . import cw_finish

    if raised and conf and not cw_finish.day_after_finish(db, norm, section, day):
        try:
            from . import cw_streak

            race_key = target.get("race_key")
            players_db = db.get("players") or {}
            cw_streak.record_day(
                db, norm, conf, race_key, day, {t: day_map[t] for t in raised},
                eligible=lambda t: _cw_player_eligible_for_battle_day(
                    t, day, players_db.get(t) or {}, race_key, target, day_cur=day),
                prior_daily=daily,
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("cw_real_day: вогник %s день %s: %s", norm, day, e)
    save_db(db)
    logger.info("cw_real_day: %s день %s закрито грою — гравців %s, виправлено вгору %s%s",
                norm, day, len(played), len(raised), " (архів минулого тижня)" if archived else "")
    return len(raised)


# Хто потрапив у звіт пропусків без причини — для кнопки «📣 Тегнути всіх» під звітом (30.09.2026).
# Збирає `collect_missed_tags`; у потоці обробника, тож сусідні звіти не змішаються.
_miss_collect = threading.local()


def collect_missed_tags(fn, *args, **kwargs):
    """(результат fn, {теги гравців із пропуском без причини}) — звіт той самий, що й без збирання."""
    _miss_collect.tags = set()
    try:
        return fn(*args, **kwargs), set(_miss_collect.tags)
    finally:
        _miss_collect.tags = None


def collect_ordered_misses(fn, *args, **kwargs):
    """(результат fn, [теги рядків пропусків у порядку номерів]) — для відповіді номерами (numbered_reply)."""
    _miss_collect.ordered = []
    try:
        return fn(*args, **kwargs), list(_miss_collect.ordered)
    finally:
        _miss_collect.ordered = None


def _cw_format_day_miss_entries(
    day_played,
    roster,
    day_num,
    conf,
    clan_norm,
    race_key=None,
    dbt=None,
    day_cur=4,
    current_roster=None,
):
    """
    Рядки гравців, які не відіграли 4/4 за день; причина — лише якщо покриває цей день.

    roster=None означає «не фільтрувати за поточним складом» — day_played уже сам по собі
    коректно обмежений складом на момент знімку (капчерився при in_clan=True тоді).
    Якщо гравець вийшов з клану ПІСЛЯ того дня, він все одно мав бути показаний за той
    день — інакше вихід з клану «стирає» його пропуски заднім числом.

    Натомість того, хто на кінець ТОГО дня вже НЕ був у клані (ротований раніше, а в
    participants офіційного API лишився до кінця тижня), відсікаємо: див.
    _cw_player_was_in_clan_on_day.
    """
    players_db = db.get("players") or {}
    entries = []
    for tag, played_raw in (day_played or {}).items():
        if roster is not None and tag not in roster:
            continue
        pinfo = players_db.get(tag, {}) or {}
        if not pinfo and (roster is None or tag not in roster):
            # Тега немає ні в БД гравців, ні в поточному складі — чужий рядок з participants.
            continue
        was_in_clan = (
            _cw_player_was_in_clan_on_day(tag, day_num, clan_norm, dbt)
            if dbt is not None
            else None
        )
        if was_in_clan is False:
            continue
        if (
            was_in_clan is None
            and current_roster
            and tag not in current_roster
            and (roster is None or tag not in roster)
        ):
            # Доказів, що гравець був у клані того дня, немає (знімок складу за той день
            # не збережений і в member_events по ньому тиша), а зараз його в клані теж
            # немає. Це «хвіст» participants від давно ротованих — соруку по ньому нічого
            # робити. Знімки складу пишуться з кожним автознімком, тож далі докази будуть.
            continue
        if race_key and dbt is not None:
            if not _cw_player_eligible_for_battle_day(
                tag, day_num, pinfo, race_key, dbt, day_cur=day_cur
            ):
                continue
        played = int(played_raw or 0)
        if played >= 4:
            continue
        missed = 4 - played
        name = escape_player_name_html(str(pinfo.get("name") or tag))
        excuse = format_cw_excuse_miss_suffix(tag, day_num, conf, clan_norm)
        bucket = getattr(_miss_collect, "tags", None)
        if bucket is not None and not excuse:
            bucket.add(tag)
        entries.append((missed, played, name, _cw_misses_format_tg_cell(pinfo), excuse))
    entries.sort(key=lambda x: (-x[0], x[2].lower()))
    lines = []
    if entries:
        for rank, (_missed, played, name, tgs, excuse) in enumerate(entries, 1):
            lines.append(
                f"{rank}. {name} | {tgs} | відіграно <b>{played}/4</b>{excuse}"
            )
    else:
        lines.append(
            "• <i>Ніхто з поточного складу не пропустив у цей день.</i>"
        )
    return lines


def _cw_race_week_slot_to_battle_day(slot: int) -> int:
    """Позиція в 7-денному циклі тижня КВ: 1–3 тренування, 4–7 — бій (день бою = slot−3, макс. 4)."""
    if slot >= 4:
        return min(4, max(1, slot - 3))
    return min(4, max(1, slot))


def _cw_race_battle_day_1based(race_data):
    """
    Бойовий день river race (1–4) після тренувань (ліміт колод, звіти, трекер колод).

    sectionIndex — тиждень сезону (0…4), не день бою.

    period і periodIndex *інколи* задають слот у 7-денному циклі тижня (1–3 трен, 4–7 бій).
    Але periodIndex у відповіді API нерідко буває великим лічильником по сезону; тоді стара
    формула (p−3) обрізалась до 4 і показувала «день 4» на другому бойовому дні.

    Тому: використовуємо лише значення 1…7 як тижневий слот; пріоритет у `period`, далі
    `periodIndex` у тому ж діапазоні. Якщо обидва поза 1…7 — не застосовуємо формулу до них.
    """
    if not isinstance(race_data, dict):
        return 1

    def as_int(raw):
        if raw is None or raw == "":
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    period = as_int(race_data.get("period"))
    period_index = as_int(race_data.get("periodIndex"))

    if period is not None and 1 <= period <= 7:
        return _cw_race_week_slot_to_battle_day(period)
    if period_index is not None and 1 <= period_index <= 7:
        return _cw_race_week_slot_to_battle_day(period_index)

    for key in ("period", "periodIndex"):
        p = as_int(race_data.get(key))
        if p is None:
            continue
        if p > 7:
            logger.debug(
                "cw_race_battle_day: %s=%s поза діапазоном 1–7 (ймовірно лічильник сезону), ігноруємо",
                key,
                p,
            )
            continue
        return _cw_race_week_slot_to_battle_day(p)
    return 1


def _cw_race_day_effective_from_race_data(race_data, clan_tag=None):
    """
    Бойовий день для логіки бота: під час бою за календарем клану — з TZ (чт 12:00),
    інакше / у тренуванні — з полів API (_cw_race_battle_day_1based).
    """
    api_day = _cw_race_battle_day_1based(race_data)
    raw_tag = clan_tag if clan_tag not in (None, "") else CLAN_TAG
    conf = _clan_conf_by_normalized_tag(normalize_tag(raw_tag))
    cal_day = cw_battle_day_by_clan_schedule(conf) if conf else None
    if cal_day is not None:
        return cal_day
    return api_day


def _cw_race_day_1based_from_race_data(race_data, clan_tag=None):
    """Бойовий день 1–4: календар клану під час бою, інакше парсинг currentriverrace."""
    return _cw_race_day_effective_from_race_data(race_data, clan_tag=clan_tag)


def _get_clan_river_race_view(clan_tag):
    """Повертає (RiverRaceClanStandingView|None, race_data dict|None) для клану."""
    rd = api_request("currentriverrace", clan_tag=clan_tag)
    if not rd or not isinstance(rd, dict):
        return None, None
    ct = normalize_tag(clan_tag)
    for c in rd.get("clans") or []:
        v = RiverRaceClanStandingView.from_api_entry(c)
        if v and v.tag == ct:
            return v, rd
    return None, rd


def _cw_race_tracker_key(season_id, section_index):
    sid = season_id if season_id is not None else "unk"
    return f"{sid}_{int(section_index or 0)}"


# Один тиждень гонки — 7 днів; трохи із запасом, щоб «unk_N» одного тижня не збігся
# з «unk_N» тієї ж секції наступного сезону.
CW_RACE_KEY_MAX_AGE_SEC = int(6.5 * 24 * 3600)


def _cw_race_keys_match(stored, current, stored_ts=None):
    """
    Чи це той самий тиждень гонки.

    seasonId у currentriverrace часом відсутній, і резолв то спрацьовує, то ні —
    тоді один виклик пише ключ "135_0", інший "unk_0". Раніше це виглядало як нова
    гонка: трекер архівувався й обнулявся ПОСЕРЕД тижня, і денні пропуски зникали.
    Тому "unk" вважаємо джокером за тієї ж секції (і лише поки запис не старший
    за тиждень).
    """
    if stored == current:
        return True
    if not stored or not current:
        return False
    stored_sid, _, stored_sec = str(stored).rpartition("_")
    cur_sid, _, cur_sec = str(current).rpartition("_")
    if stored_sec != cur_sec:
        return False
    if stored_sid != "unk" and cur_sid != "unk":
        return False
    try:
        ts = int(stored_ts or 0)
    except (TypeError, ValueError):
        ts = 0
    if ts and int(time.time()) - ts > CW_RACE_KEY_MAX_AGE_SEC:
        return False
    return True


def _cw_tracker_matches_race(dbt, race_key):
    """Чи трекер клану описує саме цю гонку (з поправкою на нерезолвлений seasonId)."""
    dbt = dbt or {}
    return _cw_race_keys_match(
        dbt.get("race_key"), race_key, dbt.get("race_started_ts")
    )


def _cw_update_today_played_cache(clan_norm, race_data, clan_race) -> dict:
    """
    Оновлює знімок «колод за сьогодні» по тегах і повертає його.

    Теги, що зникли з participants (вийшли з клану), у кеші ЛИШАЮТЬСЯ: офіційний API
    прибирає гравця з currentriverrace одразу після виходу разом із його колодами за
    сьогодні, і без кешу підсумок дня падав би на 4 за кожного такого гравця.
    """
    if not clan_norm or not isinstance(clan_race, dict):
        return {}

    season_rd = _resolve_cw_season_id(race_data, clan_tag=clan_norm)
    day_1 = _cw_race_day_1based_from_race_data(race_data, clan_tag=clan_norm)
    si = int((race_data or {}).get("sectionIndex") or 0)
    rk = _cw_race_tracker_key(season_rd, si)

    trackers = db.setdefault("cw_deck_tracker", {})
    dbt = trackers.setdefault(clan_norm, {})
    same_race = _cw_tracker_matches_race(dbt, rk)
    if not same_race or int(dbt.get("d") or 0) != int(day_1 or 0):
        dbt["today_played_cache"] = {}
    # Ключ ставимо лише коли його ще немає або коли новий точніший за збережений
    # ("unk_0" → "135_0"). Перехід на іншу гонку (з архівацією й обнуленням daily)
    # робить тільки _cw_race_update_tracker — інакше стара деталізація по днях
    # лишалась би під новим ключем.
    if not dbt.get("race_key") or (
        same_race and str(dbt.get("race_key") or "").startswith("unk_")
    ):
        dbt["race_key"] = rk
    dbt["d"] = int(day_1 or 0)

    today_cache = dbt.setdefault("today_played_cache", {})
    week_today = _cw_week_today(clan_norm, race_data, clan_race.get("participants"))
    for p in clan_race.get("participants", []) or []:
        p_tag = normalize_tag(p.get("tag", ""))
        if not p_tag:
            continue
        used = min(4, max(0, int(p.get("decksUsedToday", 0) or 0)))
        from_week = int(week_today.get(p_tag, 0) or 0)
        if from_week > used:
            _cw_log_today_mismatch(clan_norm, race_data, p_tag, used, from_week)
            used = from_week
        # Хто зараз у списку — тому віримо API, навіть якщо значення МЕНШЕ за
        # збережене. Раніше тут стояв max(), і це виявилось пасткою: наш день
        # рахується від cw_day_end клану, а гра обнуляє decksUsedToday у свій
        # момент. У проміжку між ними кеш встигав набрати вчорашні четвірки —
        # і max() робив їх вічними. Клан бачив «Відіграно колод: 200/200», поки
        # у списку всі стояли з 0/4.
        #
        # Значення лишається тільки для тих, кого в списку вже немає: рівно
        # заради цього кеш і заводили — гравець, що відіграв 4 і вийшов, зникає
        # з currentriverrace разом зі своїми колодами.
        today_cache[p_tag] = used

    touch_clan_persist_field(clan_norm, "cw_deck_tracker_last_ok_ts")
    save_db(db)
    return today_cache


def _cw_today_decks_total_for_check(clan_norm, race_data, clan_race) -> int:
    """
    Скільки колод відіграно сьогодні по клану (0–MAX_CW_DECKS).

    Рахує всіх учасників гонки з API + тих, хто вже вийшов з клану, але встиг
    відіграти колоди сьогодні (зберігаємо в today_played_cache до кінця дня).
    """
    today_cache = _cw_update_today_played_cache(clan_norm, race_data, clan_race)
    total = sum(int(v or 0) for v in (today_cache or {}).values())
    return min(MAX_CW_DECKS, max(0, total))


def cw_snapshot_today_played_for_clan(clan_tag):
    """
    Знімок колод за сьогодні у такті синхронізації складу (кожні 5 хв).

    Раніше кеш поповнювався ЛИШЕ під час /check та авто-перевірки. Гравець, який
    відіграв 4/4 і вийшов між ними, зникав із currentriverrace разом зі своїми
    колодами — і /check показував «196/200» замість реальних 200. Знімок у тому ж
    такті, що й сповіщення про вихід, звужує вікно втрати до 5 хв.
    """
    norm = normalize_tag(clan_tag)
    if not norm:
        return
    race_data = api_request("currentriverrace", clan_tag=norm)
    if not race_data:
        return
    # Заразом пишемо знімок УСІЄЇ групи по цьому дню: офіційний API розбивки по
    # днях не має, тож минулий день можна лише записати вчасно. Запит уже
    # зроблено, тож це задарма.
    try:
        from .race_overview import record_day_snapshot

        # День беремо в ГРИ, а не зі свого годинника: інакше колоди, зіграні у
        # щілину між нашим кінцем дня й ігровим, лягають у кошик попереднього.
        # Свій розрахунок лишається запасним — на випадок, якщо поля гри
        # виявляться не тими, що ми думаємо.
        game_day = cw_race_day_by_game_clock(race_data)
        own_day = _cw_race_day_1based_from_race_data(race_data, clan_tag=norm)
        if game_day is not None and game_day != own_day:
            logger.info(
                "cw day: гра каже %s, наш календар %s (клан %s) — пишемо ігровий",
                game_day, own_day, norm,
            )
        record_day_snapshot(norm, race_data, game_day or own_day)
    except Exception as e:  # noqa: BLE001 — знімок колод важливіший, ніж деталізація
        logger.debug("race day snapshot for %s: %s", norm, e)
    # Справжній кінець дня гри (clan_bot/cw_real_day.py, 30.09.2026): гра перемкнула день — рахуємо
    # вчорашні колоди з тижневого лічильника, хоч би о котрій це сталося. Знімок за 5 хв до НАШОГО кінця
    # дня губив тих, хто грав у щілину до ігрового (у Family Ukraine — до 15 хв щодня).
    try:
        from . import cw_real_day

        closed = cw_real_day.observe(db, norm, race_data, cw_race_day_by_game_clock(race_data),
                                     cw_real_day.participants(race_data, norm, normalize_tag))
        if closed:
            _cw_apply_real_day(norm, closed)
    except Exception as e:  # noqa: BLE001 — запасний знімок лишається; збій тут не має ламати такт
        logger.warning("cw_real_day для %s: %s", norm, e, exc_info=True)
    # Час кінця дня — сам, за тим, коли гра справді перемикає день (clan_bot/cw_day_clock.py, 08.10.2026).
    try:
        from . import cw_day_clock
        from .cw_rollover import _clan_tz

        if cw_day_clock.tick(db, norm, race_data):
            conf = _clan_conf_by_normalized_tag(norm)
            changed = cw_day_clock.apply(db, norm, conf, _clan_tz(conf))
            if changed:
                logger.info("cw_day_clock: %s кінець дня %s → %s (гра перемикала: %s)", norm, changed[0] or "12:30",
                            changed[1], " · ".join(cw_day_clock.recent_times(db, norm, _clan_tz(conf))))
            save_db(db)
    except Exception as e:  # noqa: BLE001 — лишається попередній час; такт не ламаємо
        logger.warning("cw_day_clock для %s: %s", norm, e, exc_info=True)
    # Лодка на фініші раніше за 4-й день (clan_bot/cw_finish.py) — привітати й замовкнути до кінця тижня.
    try:
        from . import cw_finish

        fin = cw_finish.observe(db, norm, race_data, cw_race_day_by_game_clock(race_data), normalize_tag)
        if fin:
            save_db(db)
            _cw_announce_finish(norm, fin)
    except Exception as e:  # noqa: BLE001
        logger.warning("cw_finish для %s: %s", norm, e, exc_info=True)
    # Хто вийшов із клану посеред тижня — його слава й колоди (clan_bot/race_week_acc.py).
    try:
        if race_data.get("clans") and str(race_data.get("periodType") or "").lower() != "training":
            from . import race_week_acc

            race_week_acc.observe(norm, race_data.get("sectionIndex"), race_week_acc.clans_from_race(race_data))
    except Exception as e:  # noqa: BLE001
        logger.warning("race_week observe for %s: %s", norm, e)

    for c in race_data.get("clans", []) or []:
        clan_obj = _rr_clan_obj(c)
        if normalize_tag(clan_obj.get("tag", "")) == norm:
            _cw_update_today_played_cache(norm, race_data, clan_obj)
            return


def _cw_cumulative_before_today_by_tag(view):
    """
    Оцінка кумулятиву decksUsed на початок поточного river-дня (до сьогоднішніх колод).

    У офіційному API decksUsed — за весь бойовий тиждень, decksUsedToday — лише за поточний день.
    Різниця дає «базу» на ранок цього дня навіть якщо бот уперше опитав API ввечері:
    інакше fcd[день] = повний cum_now і при переході на наступний день різниця ≈ 0 для всіх.
    """
    out = {}
    if view is None or not getattr(view, "participants", None):
        return out
    for p in view.participants:
        if not p.tag:
            continue
        du = int(p.decks_used or 0)
        dut = int(p.decks_used_today or 0)
        out[p.tag] = max(0, du - dut)
    return out


def _cw_restore_same_week_archive(clan_norm, dbt, rk) -> bool:
    """
    Повертає деталізацію по днях з архіву, якщо там лежить ТОЙ САМИЙ тиждень гонки.

    Потрібно, коли різні частини коду порахували сезон по-різному (напр. 134 проти 135
    для тієї самої гонки): трекер бачив «іншу гонку», архівував зібране й починав з
    нуля, і звіт пропусків казав «немає даних за цей день».

    Ознака «той самий тиждень» — збіг СЕКЦІЇ (номера тижня в сезоні) плюс свіжість
    архіву: та сама секція наступного разу трапиться щонайменше через сезон, тобто
    значно пізніше за CW_RACE_KEY_MAX_AGE_SEC. Номер сезону навмисно не звіряємо —
    саме через його розбіжність дані й загубились.

    Викликається не лише при скиданні трекера: після втрати даних ключі вже збігаються,
    скидання не відбувається, і без цієї перевірки архів ніхто б не читав.
    """
    if dbt.get("daily"):
        return False
    archive = archive_store.deck_archive_for(clan_norm)
    a_key = archive.get("race_key")
    if not a_key or not archive.get("daily"):
        return False
    _a_sid, _, a_sec = str(a_key).rpartition("_")
    _n_sid, _, n_sec = str(rk).rpartition("_")
    if a_sec != n_sec:
        return False
    ts = int(archive.get("archived_ts") or archive.get("race_started_ts") or 0)
    if ts and int(time.time()) - ts > CW_RACE_KEY_MAX_AGE_SEC:
        return False
    for field in ("daily", "cum", "first_seen_day", "roster_by_day", "end_snapshot_ts"):
        val = archive.get(field)
        if val:
            dbt[field] = val
    logger.info(
        "cw_deck_tracker: відновлено деталізацію з архіву %s -> %s (клан %s)",
        a_key,
        rk,
        clan_norm,
    )
    return True


def _cw_race_update_tracker(clan_norm, season_id, section_index, day_1based, view):
    """
    Оновлює знімки decksUsed (кумулятив за тиждень) і при зміні river-дня фіксує,
    скільки колод зіграно за попередній день (0–4) на гравця.

    База «початку дня» для дня > 1: decksUsed − decksUsedToday (див. _cw_cumulative_before_today_by_tag),
    а не перший сирий знімок cum_now (щоб не отримати 0/4 для всіх після пізнього першого опитування).
    """
    if not clan_norm or view is None:
        return
    cum_now = {p.tag: int(p.decks_used or 0) for p in view.participants if p.tag}
    rk = _cw_race_tracker_key(season_id, section_index)
    trackers = db.setdefault("cw_deck_tracker", {})
    dbt = trackers.setdefault(clan_norm, {})

    if not _cw_tracker_matches_race(dbt, rk):
        # Архівуємо щойно завершений тиждень (єдиний слот на клан) — щоб «минулий тиждень»
        # у звіті пропусків можна було показати по днях, а не лише сумою за весь тиждень.
        if dbt.get("race_key") and dbt.get("daily"):
            # Архів живе у власному файлі клану: він дописується раз на
            # тиждень, а база переписується цілком десятки разів на день.
            record = {
                "race_key": dbt.get("race_key"),
                "daily": dbt.get("daily"),
                "cum": dbt.get("cum"),
                "first_seen_day": dbt.get("first_seen_day"),
                # Потрібні звіту «минулий тиждень по днях», щоб так само відсіювати тих,
                # кого того дня вже не було в клані.
                "roster_by_day": dbt.get("roster_by_day"),
                "end_snapshot_ts": dbt.get("end_snapshot_ts"),
                "race_started_ts": dbt.get("race_started_ts"),
                "archived_ts": int(time.time()),
            }
            archive_store.save_deck_archive(clan_norm, record)
        fcd = {}
        if day_1based == 1:
            fcd["1"] = {}
        else:
            fcd[str(day_1based)] = _cw_cumulative_before_today_by_tag(view)
        dbt.clear()
        dbt.update(
            {
                "race_key": rk,
                "race_started_ts": int(time.time()),
                "d": day_1based,
                "cum": dict(cum_now),
                "first_cum_on_day": fcd,
                "daily": {},
                "first_seen_day": {
                    tag: day_1based for tag in cum_now if tag
                },
            }
        )
        _cw_restore_same_week_archive(clan_norm, dbt, rk)
        touch_clan_persist_field(clan_norm, "cw_deck_tracker_last_ok_ts")
        save_db(db)
        return

    # Та сама гонка: якщо збережений ключ був із нерезолвленим сезоном ("unk_0"),
    # а тепер сезон відомий — уточнюємо, не чіпаючи зібрані дані.
    if str(dbt.get("race_key") or "").startswith("unk_") and not rk.startswith("unk_"):
        dbt["race_key"] = rk
    dbt.setdefault("race_started_ts", int(time.time()))
    # Деталізація порожня, хоча гонка та сама — значить її раніше стерли розбіжні
    # ключі сезону. Забираємо назад з архіву.
    _cw_restore_same_week_archive(clan_norm, dbt, rk)

    first_seen = dbt.setdefault("first_seen_day", {})
    players_db = db.get("players") or {}
    daily_existing = dbt.get("daily") or {}
    for tag in cum_now:
        if tag and tag not in first_seen:
            if tag in (daily_existing.get("1") or {}):
                first_seen[tag] = 1
            else:
                first_seen[tag] = day_1based

    prev_d = int(dbt.get("d") or day_1based)
    fcd = dbt.setdefault("first_cum_on_day", {})
    daily = dbt.setdefault("daily", {})

    if day_1based < prev_d:
        fcd.clear()
        if day_1based == 1:
            fcd["1"] = {}
        else:
            fcd[str(day_1based)] = _cw_cumulative_before_today_by_tag(view)
        dbt.update(
            {
                "race_key": rk,
                "d": day_1based,
                "cum": dict(cum_now),
                "first_cum_on_day": fcd,
                "daily": {},
            }
        )
        touch_clan_persist_field(clan_norm, "cw_deck_tracker_last_ok_ts")
        save_db(db)
        return

    if str(day_1based) not in fcd:
        if day_1based == 1:
            fcd["1"] = {}
        else:
            fcd[str(day_1based)] = _cw_cumulative_before_today_by_tag(view)

    if day_1based > prev_d:
        prev_cum = dbt.get("cum") or {}
        start = fcd.get(str(prev_d))
        if start is None:
            start = {}
        end_snap = dbt.get("end_snapshot_ts") or {}
        if end_snap.get(str(prev_d)):
            # За цей день уже є автознімок о 12:25 — він точніший (обмежений складом того
            # дня). Дописувати сюди теги з participants не можна: там лишаються ті, хто
            # вийшов з клану раніше, і вони сипались у пропуски як 0/4.
            logger.debug(
                "cw_deck_tracker: день %s уже має автознімок — не перераховуємо з кумулятиву",
                prev_d,
            )
        else:
            day_roster = _cw_day_roster_tags(clan_norm, prev_d, dbt)
            for tag in set(prev_cum.keys()) | set(start.keys()) | set(cum_now.keys()):
                pinfo = players_db.get(tag, {}) or {}
                played = min(
                    4,
                    max(0, int(prev_cum.get(tag, 0) or 0) - int(start.get(tag, 0) or 0)),
                )
                # Не в складі й без жодної колоди за той день — це «хвіст» participants
                # від давно ротованих гравців, а не пропуск нашого гравця.
                if day_roster and tag not in day_roster and played <= 0:
                    continue
                if not _cw_player_eligible_for_battle_day(
                    tag, prev_d, pinfo, rk, dbt, day_cur=day_1based
                ):
                    continue
                daily.setdefault(str(prev_d), {})[tag] = played
            if day_roster:
                dbt.setdefault("roster_by_day", {}).setdefault(
                    str(prev_d), sorted(day_roster)
                )
        dbt["d"] = day_1based
        dbt["cum"] = dict(cum_now)
        if day_1based > 1:
            # База нового дня — кумулятив на кінець попереднього дня. Формулу
            # decksUsed − decksUsedToday тут використовувати НЕ можна як єдину:
            # у момент зміни дня API ще віддає вчорашній decksUsedToday, і база
            # виходила заниженою на 4 — тоді наступного дня «зіграно» рахувалось
            # як +4 у всіх і реальні пропуски днів 2–4 зникали.
            fallback = _cw_cumulative_before_today_by_tag(view)
            base = dict(prev_cum)
            for tag, val in fallback.items():
                base[tag] = max(int(base.get(tag, 0) or 0), int(val or 0))
            fcd[str(day_1based)] = base
        else:
            fcd["1"] = {}
        gap = day_1based - prev_d
        if gap > 1:
            logger.info(
                "cw_deck_tracker: стрибок днів %s→%s для клану %s — дні між ними без деталізації",
                prev_d,
                day_1based,
                clan_norm,
            )
    else:
        dbt["cum"] = dict(cum_now)

    touch_clan_persist_field(clan_norm, "cw_deck_tracker_last_ok_ts")
    save_db(db)


def _cw_misses_format_tg_cell(pinfo):
    tg_raw = (pinfo or {}).get("tg")
    if tg_raw:
        tgs = html.escape(str(tg_raw).strip())
        if not tgs.startswith("@"):
            tgs = "@" + tgs.lstrip("@")
        return tgs
    return "<i>немає TG</i>"


def _format_cw_archived_week_day_breakdown(
    norm, conf, archive, season_id, section, week_num, sid_disp, week_kind
):
    """
    Пропуски минулого тижня по днях — з власного архіву бота (cw_deck_tracker_archive),
    збереженого автознімками ПОКИ той тиждень ще був живий. riverracelog офіційного API
    такої деталізації не дає (лише сумарний підсумок за весь тиждень).
    Повертає None, якщо архів порожній/без даних (тоді викликач впаде на сумарний звіт).
    """
    rk = archive.get("race_key")
    daily = archive.get("daily") or {}
    lines = [
        "⚠️ <b>Пропуски колод за минулий тиждень гонки (по днях)</b>",
        f"Сезон: <b>{sid_disp}</b>, тиждень сезону: <b>{week_num}</b> ({week_kind}).",
        "<i>Лише гравці, які були в клані того дня й не відіграли 4/4. "
        "Дані — з власних знімків бота за той тиждень.</i>",
        "",
    ]
    any_data = False
    for day_num in range(1, 5):
        day_played = daily.get(str(day_num)) or {}
        lines.append(f"<b>День {day_num}</b>")
        if not day_played:
            lines.append("• <i>Немає збережених даних за цей день.</i>")
            lines.append("")
            continue
        any_data = True
        lines.extend(
            _cw_format_day_miss_entries(
                day_played,
                None,
                day_num,
                conf,
                norm,
                rk,
                archive,
                4,
                current_roster=_cw_roster_tags(norm),
            )
        )
        lines.append("")
    if not any_data:
        return None
    return "\n".join(lines)


def format_cw_last_week_misses_report(clan_tag):
    """
    Хто не відіграв усі колоди за останній завершений тиждень гонки (riverracelog, limit=1).
    Норматив на гравця: MAX_CW_PLAYER_WEEK_DECKS (4 дні × 4 колоди). Рядок: пропущено/16.
    У списку лише гравці поточного складу клану (як /list): /members, інакше БД in_clan.
    У логу можуть бути десятки колишніх учасників тижня — їх відфільтровуємо.
    Кілька рядків participants[] з одним тегом (вихід/повернення в той самий тиждень) —
    decks_used об’єднуємо (сума з обмеженням 16), а не max (інакше «0» після повернення
    давало б хибні 16/16 пропусків).     Якщо колоди лишаються 0, але є fame/extra учасника — оцінка з внеску.
    Додатково: кілька знімків riverracelog за той самий тиждень (limit до 25) і макс. decksUsed
    по тегу серед усіх кланів групи гонки (якщо гравець тимчасово був в іншому клані зливу).
    """
    norm = normalize_tag(clan_tag)
    if not norm:
        return None
    members_data = api_request("members", clan_tag=norm)
    if members_data:
        roster = {
            normalize_tag(m.get("tag", ""))
            for m in (members_data.get("items") or [])
            if m.get("tag")
        }
    else:
        roster = set()
    if not roster:
        roster = {
            t
            for t, p in (db.get("players") or {}).items()
            if p.get("in_clan") and normalize_tag(p.get("clan_tag", "")) == norm
        }
    if not roster:
        return (
            "⚠️ <b>Пропуски колод за минулий тиждень гонки</b>\n\n"
            "<i>Не вдалося отримати поточний склад клану (API /members). "
            "Спробуй <code>/sync</code> або перевір прив'язку клану.</i>"
        )

    log_data = api_request("riverracelog", params={"limit": 25}, clan_tag=norm)
    if not log_data:
        return None
    items = log_data.get("items") or log_data.get("item") or []
    if not isinstance(items, list) or not items:
        return None
    race = items[0]
    matching_races = river_race_log_items_same_week(items, race)
    is_colosseum_week = _cw_race_is_colosseum_week_from_log(
        race, _cw_colo_sections_for_clan_log(items, norm)
    )
    standings = race.get("standings", [])
    view = None
    for standing in standings:
        v = RiverRaceClanStandingView.from_api_entry(standing)
        if v and v.tag == norm:
            view = v
            break
    if not view:
        return None
    season_id = race.get("seasonId")
    try:
        section = int(race.get("sectionIndex") or 0)
    except (TypeError, ValueError):
        section = 0
    week_num = section + 1
    sid_disp = html.escape(str(season_id if season_id is not None else "?"))
    week_kind = "колізей" if is_colosseum_week else "річкова гонка"

    archive = archive_store.deck_archive_for(norm) or None
    target_rk = _cw_race_tracker_key(season_id, section)
    if archive and _cw_race_keys_match(
        archive.get("race_key"), target_rk, archive.get("race_started_ts")
    ) and archive.get("daily"):
        conf = _clan_conf_by_normalized_tag(norm)
        day_report = _format_cw_archived_week_day_breakdown(
            norm, conf, archive, season_id, section, week_num, sid_disp, week_kind
        )
        if day_report:
            return day_report

    cap = MAX_CW_PLAYER_WEEK_DECKS
    merged_decks = river_race_resolved_week_decks_for_misses(
        matching_races, norm, roster, cap=cap
    )

    # Будуємо флаг «чи мав гравець будь-який внесок у нашому клані» по всіх знімках тижня.
    # decksUsed>0 | fame>0 | boat_attacks>0 | repair_points>0 → реально брав участь від нашого клану.
    # Якщо все 0 — гравець не грав за наш клан (перейшов в інший, потім повернувся) → не рахуємо пропуск.
    clan_had_activity: dict = {}  # tag → bool
    for r in matching_races:
        for st in r.get("standings") or []:
            v_st = RiverRaceClanStandingView.from_api_entry(st)
            if not v_st or v_st.tag != norm:
                continue
            for p in v_st.participants:
                if not p.tag:
                    continue
                active = (
                    _rr_nonneg_int(p.decks_used) > 0
                    or _rr_nonneg_int(p.fame) > 0
                    or _rr_nonneg_int(p.boat_attacks) > 0
                    or _rr_nonneg_int(p.repair_points) > 0
                )
                if active:
                    clan_had_activity[p.tag] = True
                elif p.tag not in clan_had_activity:
                    clan_had_activity[p.tag] = False

    sample_p = {}
    for p in view.participants:
        if p.tag and p.tag not in sample_p:
            sample_p[p.tag] = p

    # Скільки бойових днів кожен ЦІЛКОМ провів у клані — з журналу вступів/виходів (week_presence, 06.10.2026):
    # норма = 4 × ці дні. Хто пішов до кінця тижня — окремим рядком, не пропуск; хто того тижня в клані не був
    # зовсім (riverracelog тримає всіх колишніх за сезон) — не показуємо взагалі.
    from . import week_presence

    week_end = 0
    try:
        week_end = int(datetime.strptime(str(race.get("createdDate") or "")[:15], "%Y%m%dT%H%M%S")
                       .replace(tzinfo=timezone.utc).timestamp())
    except (TypeError, ValueError):
        week_end = 0
    events = archive_store.member_events() if week_end else []

    entries = []
    skipped_transferred: list = []
    left_early: list = []
    for t, played in merged_decks.items():
        # Без фільтра за поточним roster: merged_decks уже обмежений реальними учасниками
        # гонки цього клану того тижня (+ бекфіл по поточному складу) — інакше вихід з
        # клану після завершення тижня стирав би пропуски заднім числом.
        pr = week_presence.presence(events, norm, t, t in roster, week_end - 7 * 86400, week_end) \
            if week_end else None
        if pr is not None and not pr["seen"]:
            continue
        had_activity = clan_had_activity.get(t, True)
        if pr is None and not had_activity and week_end:
            continue                    # пішов ще до 30.07 (журналу про нього немає) і не грав — не той тиждень
        expected = cap if pr is None else min(cap, 4 * pr["full_days"])
        played_n = int(played or 0)
        missed = expected - played_n
        p = sample_p.get(t)
        pinfo = (db.get("players") or {}).get(t, {}) or {}
        name = escape_player_name_html(
            str(pinfo.get("name") or (p.name if p else "") or t)
        )
        if pr is not None and not pr["in_at_end"] and t not in roster:     # повернувся — як усі
            if had_activity:
                left_early.append((name, _cw_misses_format_tg_cell(pinfo), played_n))
            else:
                skipped_transferred.append((name, _cw_misses_format_tg_cell(pinfo)))
            continue
        if not had_activity and expected <= 0:
            # Був у клані того тижня, але не цілий бойовий день, і за нас не грав.
            skipped_transferred.append((name, _cw_misses_format_tg_cell(pinfo)))
            continue
        if missed <= 0:
            continue
        if not had_activity and pr is None:
            skipped_transferred.append((name, _cw_misses_format_tg_cell(pinfo)))
            continue
        entries.append((missed, name, _cw_misses_format_tg_cell(pinfo), expected, t))
    entries.sort(key=lambda x: (-x[0], x[1].lower()))
    total_missed = sum(e[0] for e in entries)
    _ordered = getattr(_miss_collect, "ordered", None)
    if _ordered is not None:
        _ordered.extend(e[4] for e in entries)

    lines = [
        "⚠️ <b>Пропуски колод за минулий тиждень гонки</b>",
        f"Сезон: <b>{sid_disp}</b>, тиждень сезону: <b>{week_num}</b> ({week_kind}).",
    ]
    ctx = _cw_last_week_context_note_html(
        norm,
        log_season=season_id,
        log_section=section,
        log_is_colosseum=is_colosseum_week,
    )
    if ctx:
        lines.append(ctx)
    lines.extend([
        "<i>Перша цифра в <code>X/16</code> — скільки <b>пропущено</b> колод за <b>весь той тиждень</b> "
        "(не за один день); 16 — усі колоди за 4 дні. Хто був у клані не всі бойові дні — норма менша "
        "(4 колоди за кожен цілий день у клані).</i>",
        "",
    ])
    if not entries:
        lines.append(
            "✅ <i>Серед поточного складу немає пропусків по колодах за той тиждень "
            "(або даних по них у логу немає).</i>"
        )
    else:
        for rank, (missed, name, tgs, expected, _t) in enumerate(entries, 1):
            part = f" <i>(у клані {expected // 4} бойов. дн.)</i>" if expected < cap else ""
            lines.append(f"{rank}. {name} | {tgs} | <b>{missed}/{expected}</b>{part}")
        lines.append("")
        lines.append(
            f"<i>📊 Сума пропущених колод у списку: <b>{total_missed}</b> "
            f"(часткові пропуски за тиждень, не «хто не грав сьогодні»).</i>"
        )
    if left_early:
        lines.append("")
        lines.append("<i>🚪 Пішли з клану до кінця тижня — пропуском не рахуємо:</i>")
        for name, tgs, n in left_early:
            lines.append(f"  • {name} | {tgs} | зіграв у нас: {n}")
    if skipped_transferred:
        lines.append("")
        lines.append(
            "<i>ℹ️ Не враховані (були в клані того тижня недовго — не цілий бойовий день — "
            "і за нас не грали):</i>"
        )
        for name, tgs in skipped_transferred:
            lines.append(f"  • {name} | {tgs}")
    return "\n".join(lines)


def format_cw_week_misses_report(clan_tag):
    """
    Пропуски по днях 1–4: автознімок за 5 хв до rollover (час з API) + live API у тому ж вікні.
    Причина (/причина) — лише для днів, які вона покриває; відіграв 4/4 — не в списку.
    """
    norm = normalize_tag(clan_tag)
    if not norm:
        return None
    view, rd = _get_clan_river_race_view(norm)
    if not view:
        return None
    conf = _clan_conf_by_normalized_tag(norm)
    learn_cw_rollover_utc_hms(norm)
    roll_label = format_cw_rollover_local_label(conf, norm) if conf else "12:30"
    snap_start_m = snap_end_m = None
    if conf:
        rh, rm = cw_day_end_local_hm(conf, norm)
        roll_mins = rh * 60 + rm
        snap_start_m = roll_mins - CW_SNAPSHOT_MINUTES_BEFORE_START
        snap_end_m = roll_mins - CW_SNAPSHOT_MINUTES_BEFORE_END
        if snap_start_m < 0:
            snap_start_m += 24 * 60
        if snap_end_m < 0:
            snap_end_m += 24 * 60
        snap_label = (
            f"{snap_start_m // 60:02d}:{snap_start_m % 60:02d}–"
            f"{snap_end_m // 60:02d}:{snap_end_m % 60:02d}"
        )
    else:
        snap_label = "12:20–12:25"

    roster = _cw_roster_tags(norm)
    if not roster:
        return (
            "⚠️ <b>Пропуски колод по днях гонки</b>\n\n"
            "<i>Не вдалося отримати склад клану з API, а в БД немає учасників з "
            "<code>in_clan</code> для цього клану. Спробуй <code>/sync</code>.</i>"
        )
    day_cur = _cw_race_day_1based_from_race_data(rd, clan_tag=norm)
    # Сезон беремо ТИМ САМИМ резолвером, що й решта коду. Власний фолбек «взяти
    # seasonId першого запису логу» давав сезон ОСТАННЬОГО ЗАВЕРШЕНОГО тижня (134),
    # тоді як get_cw_race_stats_data рахував поточний (135). Два різні ключі однієї
    # гонки — і трекер щоразу вважав це новою гонкою й обнуляв деталізацію по днях.
    season_id = _resolve_cw_season_id(rd, clan_tag=norm)
    si = int(rd.get("sectionIndex") or 0)
    rk = _cw_race_tracker_key(season_id, si)
    dbt = (db.get("cw_deck_tracker") or {}).get(norm) or {}
    tracker_ok = dbt.get("race_key") == rk

    try:
        _cw_race_update_tracker(norm, season_id, si, day_cur, view)
        dbt = (db.get("cw_deck_tracker") or {}).get(norm) or {}
        tracker_ok = dbt.get("race_key") == rk
    except Exception:
        pass
    dbt = _cw_repair_first_seen_days(dbt, norm)

    if conf and 1 <= day_cur <= 4:
        snap_ts = (dbt.get("end_snapshot_ts") or {}).get(str(day_cur))
        if not snap_ts and _cw_is_within_minutes_of_battle_day_end(conf, clan_tag=norm):
            capture_cw_end_of_day_decks(norm)
            dbt = (db.get("cw_deck_tracker") or {}).get(norm) or {}

    is_colosseum_cur = _cw_race_is_colosseum_week(rd) if rd else False
    week_num_cur = si + 1
    week_label = (
        f"колізей, тиждень сезону {week_num_cur}"
        if is_colosseum_cur
        else f"тиждень сезону {week_num_cur}"
    )

    lines = [
        "⚠️ <b>Пропуски колод по днях гонки</b>",
        f"Зараз <b>день гонки {day_cur}</b> з 4 — <b>{week_label}</b>.",
        "<i>Лише гравці поточного складу, які <b>не відіграли 4/4</b> у цей день. "
        f"Кінець дня — <b>{roll_label}</b>. Автознімок о <b>{snap_label}</b>. "
        "Причина з <code>/причина</code> показується лише для тих днів, які гравець обрав "
        "(якщо відіграв у день — його немає в списку за той день). "
        "«Минулий тиждень» під /cw_stats — <b>інший</b> завершений тиждень з API-логу.</i>",
        "",
    ]
    if not tracker_ok:
        lines.append(
            f"<i>Знімки за минулі дні цього тижня ще не зібрані — після першого бойового дня "
            f"дані з’являться автоматично о {snap_label}.</i>"
        )
        lines.append("")

    daily = dbt.get("daily") or {}
    end_snap = dbt.get("end_snapshot_ts") or {}
    near_end = bool(conf and _cw_is_within_minutes_of_battle_day_end(conf, clan_tag=norm))

    from . import cw_finish

    real_ts = dbt.get("real_day_ts") or {}
    fin_rec = (db.get(cw_finish.STORE) or {}).get(norm) or {}

    def _append_day_block(day_num: int):
        if cw_finish.day_after_finish(db, norm, si, day_num):
            lines.append(f"<b>День {day_num}</b>")
            lines.append(f"• 🏁 <i>Клан фінішував після дня {fin_rec.get('day')} — цей день не рахується "
                         "пропуском.</i>")
            lines.append("")
            return
        if day_num < day_cur:
            phase = "past"
        elif day_num == day_cur:
            phase = "today"
        else:
            phase = "future"

        label = f"<b>День {day_num}</b>"
        if phase == "today":
            label += " <i>(сьогодні)</i>"
        lines.append(label)

        if phase == "future":
            lines.append(
                f"• <i>Очікуємо дані за день {day_num} — список з’явиться після "
                f"<b>{snap_label}</b> дня {day_num} або на початку наступного дня.</i>"
            )
            lines.append("")
            return

        if phase == "today":
            day_played = daily.get(str(day_num), {})
            live = False
            if not day_played and near_end and view:
                day_played = _cw_day_played_map_from_view(view, roster, norm, rd)
                live = bool(day_played)
            if day_played:
                if end_snap.get(str(day_num)) or live:
                    src = (
                        "<i>(live API, за 5 хв до кінця дня)</i>"
                        if live
                        else f"<i>(автознімок {snap_label})</i>"
                    )
                    lines.append(src)
                # live: day_played уже побудований по поточному roster — фільтр надлишковий,
                # але не шкодить. Знімок: roster=None, щоб той, хто вийшов з клану вже
                # після цього дня, не зникав зі списку пропусків заднім числом.
                lines.extend(
                    _cw_format_day_miss_entries(
                        day_played,
                        roster if live else None,
                        day_num,
                        conf,
                        norm,
                        rk,
                        dbt,
                        day_cur,
                        current_roster=roster,
                    )
                )
                lines.append("")
                return
            lines.append(
                f"• <i>⏳ <b>День {day_num}</b> ще триває — список пропусків з’явиться "
                f"о <b>{snap_label}</b> (автоматично) або після переходу на наступний день.</i>"
            )
            lines.append("")
            return

        day_played = daily.get(str(day_num), {})
        if not day_played:
            lines.append(
                f"• <i>Немає даних за цей день: бот не встиг зняти колоди о {snap_label} "
                "і не було запиту до API після зміни дня. Надалі знімок робиться автоматично.</i>",
            )
            lines.append("")
            return

        if real_ts.get(str(day_num)):
            lines.append("<i>✓ точно — за справжнім кінцем дня гри</i>")
        elif end_snap.get(str(day_num)):
            lines.append(f"<i>⏳ за автознімком {snap_label} — уточниться після кінця дня гри</i>")
        # Минулий день — day_played зі знімку; roster=None, щоб вихід з клану пізніше
        # не стирав пропуски за дні, коли гравець ще був у складі.
        lines.extend(
            _cw_format_day_miss_entries(
                day_played,
                None,
                day_num,
                conf,
                norm,
                rk,
                dbt,
                day_cur,
                current_roster=roster,
            )
        )
        lines.append("")

    for d in range(1, 5):
        _append_day_block(d)

    return "\n".join(lines)


def _format_cw_stats_single_clan(row, season_id=None, section_index=None):
    """
    Формат для одного клану в стилі RoyaleAPI (Clan → War → River race):
    - скільки колод зіграно за поточний період (максимум 200),
    - Average medals per deck,
    - Projected medals (якщо зіграємо всі 200 колод з тим самим середнім).
    """
    name = html.escape(row["name"])
    cw_t = row.get("cw_trophies", 0)
    decks = int(row.get("decks_used", 0) or 0)
    fame_units = int(row.get("fame", 0) or 0)
    max_d = MAX_CW_DECKS
    total_medals = _cw_clamp_medals_sanity(fame_units * CW_MEDALS_MULTIPLIER)
    # Середнє у fame: 0–225 за колоду
    avg_fame_per_deck = fame_units / decks if decks else 0
    remaining_decks = max(0, max_d - decks)
    projected_medals = _cw_clamp_medals_sanity(
        int(round(total_medals + remaining_decks * IDEAL_MEDALS_PER_DECK))
    )

    if season_id is not None and section_index is not None:
        week_num = int(section_index) + 1
        header = f"<b>⚔️ СТАТИСТИКА КЛАНОВОЇ ВІЙНИ</b>\nСезон {season_id}, тиждень {week_num}"
    else:
        header = "<b>⚔️ СТАТИСТИКА КЛАНОВОЇ ВІЙНИ</b>"

    lines = [
        header,
        "━━━━━━━━━━━━━━━━━━",
        f"<b>{name}</b> [{cw_t} 🏆]",
        f"🎴 Колод зіграно: {decks}/{max_d}",
        f"⛵️ Набито: {int(total_medals)}",
        f"📈 Average fame per deck: {avg_fame_per_deck:.2f}",
        f"🎯 Projected medals (за {max_d} колод): {projected_medals:.0f}",
    ]
    return "\n".join(lines)

def _format_cw_stats_text(
    data,
    max_decks_week,
    title="<b>⚔️ СТАТИСТИКА КЛАНОВОЇ ВІЙНИ</b>",
    is_completed_week=False,
    day_1based=1,
    query_clan_tag=None,
    is_colosseum_week=False,
    medals_show_fame_product=False,
):
    """
    Формує текст КВ-статистики для поточної гонки або минулого тижня.
    Показує:
    - зіграні колоди X із динамічного максимуму (день 1–4 → 200–800),
    - скільки медалей набито,
    - середнє медалей/колода (середнє по гравцях, див. get_cw_race_stats_data),
    - максимально можливу славу, якщо решта колод зіграють ідеально.
    """
    if not data:
        return None

    lines = [title, "━━━━━━━━━━━━━━━━━━"]
    medals = ["🥇", "🥈", "🥉"] + ["🎖"] * 10

    # Для поточного тижня беремо динамічний максимум із get_cw_race_stats_data (200–800),
    # для завершеного минулого тижня: 800 (колізей) або 200 (річкова — колоди останнього бойового дня).
    max_d = max_decks_week if max_decks_week else 800

    # Показуємо тільки 5 кланів із запливу
    top_rows = list(data)[:5]

    for i, row in enumerate(top_rows):
        name = html.escape(row["name"])
        cw_t = row.get("cw_trophies", 0)
        decks_total = int(row.get("decks_used", 0) or 0)
        decks_today = int(row.get("decks_used_today", 0) or 0)
        repair_pts = int(row.get("repair_points", 0) or 0)
        fame_row = int(row.get("fame", 0) or 0)
        # Ті самі «медалі», що й у картинці /cw_stats (рядок збирається в get_cw_race_stats_data).
        total_medals = int(row.get("medals", 0) or 0)
        if total_medals <= 0:
            battle_fame = max(0, fame_row - repair_pts)
            total_medals = _cw_clamp_medals_sanity(battle_fame * CW_MEDALS_MULTIPLIER)
        else:
            total_medals = _cw_clamp_medals_sanity(total_medals)
        avg_mean = float(row.get("avg") or 0)
        avg_weighted = float(row.get("avg_weighted") or 0)
        if is_completed_week:
            decks_stat = int(row.get("decks_used_stat", row.get("decks_used", 0)) or 0)
            decks_for_avg = decks_total if decks_total > 0 else decks_today
            if avg_weighted <= 0 and decks_for_avg:
                avg_weighted = (total_medals / decks_for_avg) if decks_for_avg else 0.0
            if is_colosseum_week:
                remaining_decks = max(0, max_d - decks_stat)
                projected_max = float(
                    _cw_clamp_medals_sanity(
                        int(round(total_medals + remaining_decks * IDEAL_MEDALS_PER_DECK))
                    )
                )
                proj_note = f"за {max_d} колод"
            else:
                projected_max = float(total_medals)
                proj_note = "факт за тиждень"
            deck_part = f"{decks_stat}/{max_d}"
        else:
            if is_colosseum_week:
                decks_for_avg = decks_total if decks_total > 0 else decks_today
                proj_mult = float(max_d)
                proj_note = f"×{max_d} колод (колізей)"
            else:
                decks_for_avg = decks_today if decks_today > 0 else decks_total
                proj_mult = float(MAX_CW_DECKS)
                proj_note = "до 200 колод сьогодні"
            if avg_weighted <= 0 and decks_for_avg:
                avg_weighted = (total_medals / decks_for_avg) if decks_for_avg else 0.0
            projected_max = float(
                _cw_clamp_medals_sanity(int(round(avg_weighted * proj_mult)))
            )
            deck_part = f"{decks_today}/200"
        avg_medals_per_deck = avg_mean
        boat_show = int(row.get("boat_display", 0) or 0)
        if boat_show <= 0:
            boat_show = int(row.get("repair_points", 0) or 0)

        medal = medals[i] if i < len(medals) else "🎖"
        if is_colosseum_week and not is_completed_week:
            line = (
                f"{medal} <b>{name}</b> [{cw_t} 🏆]\n"
                f"🎴 Колод: {deck_part} | ⛵️ Лодка: {boat_show} | "
                f"📈 Середнє слави/колода (від 0 до 225): {avg_medals_per_deck:.2f}"
            )
        else:
            nabito_val = int(total_medals)
            nabito_lbl = "Набито"
            nabito_max_txt = ""
            if medals_show_fame_product and is_completed_week and not is_colosseum_week:
                nabito_val = max(0, int(round(float(decks_stat) * float(avg_mean))))
                nabito_lbl = "Набито (кол×сер.)"
                mxl = max(0, int(round(float(max_d) * float(avg_mean))))
                nabito_max_txt = f" | 📈 Макс ({max_d}×сер.): {mxl}"
            line = (
                f"{medal} <b>{name}</b> [{cw_t} 🏆]\n"
                f"🎴 Колод: {deck_part} | 📊 {nabito_lbl}: {nabito_val}{nabito_max_txt} | "
                f"📈 Середнє слави/колода (від 0 до 225): {avg_medals_per_deck:.2f} | "
                f"🎯 Прогноз медалей ({proj_note}): {projected_max:.0f}"
            )
        lines.append(line)

    return "\n\n".join(lines)

def colosseum_day_avg(rows, focus_norm, day_1based, race_data, store=None):
    """
    Колізей: row["avg"] = слава ДНЯ / колоди дня — різниця між поточними накопиченими (сума учасників, як у
    знімку) і знімком кінця попереднього дня. День 1 — накопичене з початку тижня. Немає вчорашнього знімка —
    лишаємо як було (тижневе). row["avg_week"] не чіпаємо.
    """
    day = int(day_1based or 0)
    if day < 1:
        return
    days = ((store if store is not None else (db.get("race_days") or {})).get(normalize_tag(focus_norm)) or {}).get("days") or {}
    prev = days.get(str(day - 1)) or {} if day >= 2 else {}
    cur = {}
    for entry in (race_data or {}).get("clans") or []:
        v = RiverRaceClanStandingView.from_api_entry(entry)
        if not v or not v.tag:
            continue
        parts = river_race_participants_dedupe_by_tag(v.participants)
        cur[normalize_tag(v.tag)] = (sum(_rr_nonneg_int(p.fame) for p in parts),
                                     sum(_rr_nonneg_int(p.decks_used) for p in parts))
    for r in rows:
        tag = normalize_tag(r.get("tag") or "")
        c = cur.get(tag)
        if not c:
            continue
        if day == 1:
            f, d = c
        else:
            p = prev.get(tag)
            if not p:
                continue
            f, d = c[0] - int(p.get("f") or 0), c[1] - int(p.get("d") or 0)
        if d > 0 and f >= 0:
            r["avg"] = min(f / float(d), float(MAX_FAME_PER_DECK))


def get_cw_race_stats(clan_tag=None):
    """
    Текстова статистика КВ для конкретного клану.
    Макс. колод = 200×поточний день тижня (1–4): 200, 400, 600, 800.
    """
    result = get_cw_race_stats_data(clan_tag=clan_tag)
    if not result or result[0] is None:
        return None
    data, max_decks_week, _, season_id, section_index, day_1based, is_colosseum_week = result
    week_num = (int(section_index) + 1) if section_index is not None else 1
    title = f"<b>⚔️ СТАТИСТИКА КЛАНОВОЇ ВІЙНИ</b>\nКланова війна — сезон {season_id}, тиждень {week_num}" if season_id else "<b>⚔️ СТАТИСТИКА КЛАНОВОЇ ВІЙНИ</b>"
    return _format_cw_stats_text(
        data,
        max_decks_week,
        title=title,
        day_1based=day_1based,
        query_clan_tag=clan_tag,
        is_colosseum_week=bool(is_colosseum_week),
    )

def _cw_last_day_decks_from_week_total(du: int) -> int:
    """Оцінка колод на 4-й бойовий день з кумулятиву за тиждень (cap 16)."""
    du_i = max(0, min(16, int(du or 0)))
    return min(4, max(0, du_i - 12))


def _cw_last_week_day_participation(week_decks_by_tag):
    """
    Участь в останньому бойовому дні з riverracelog (decksUsedToday там зазвичай 0).
    Повертає (відіграли хоч 1 колоду, 1–3 колоди, 4 колоди).
    """
    played = not_fin = four = 0
    for du in (week_decks_by_tag or {}).values():
        ld = _cw_last_day_decks_from_week_total(du)
        if ld <= 0:
            continue
        played += 1
        if ld >= 4:
            four += 1
        else:
            not_fin += 1
    return played, not_fin, four


def _fetch_last_week_cw_rows(clan_tag):
    """
    Останній запис riverracelog (завершений тиждень) → список rows у форматі як у get_cw_race_stats_data
    + (season_id, section_index, is_colosseum_week). Для картинки та тексту.
    """
    log_data = api_request("riverracelog", params={"limit": 25}, clan_tag=clan_tag)
    if not log_data:
        return None
    items = log_data.get("items") or log_data.get("item") or []
    if not isinstance(items, list) or not items:
        return None
    race = items[0]
    matching_races = river_race_log_items_same_week(items, race)
    is_colosseum_week = _cw_race_is_colosseum_week_from_log(
        race, _cw_colo_sections_for_clan_log(items, clan_tag)
    )
    standings = race.get("standings", [])
    if not standings:
        return None
    roster_cache: dict = {}
    rows = []
    for standing in standings:
        view_raw = RiverRaceClanStandingView.from_api_entry(standing)
        if not view_raw:
            continue
        week_decks_by_tag = river_race_week_decks_by_tag_from_participants(
            view_raw.participants, cap=16
        )
        view = replace(
            view_raw,
            participants=river_race_participants_dedupe_by_tag(view_raw.participants),
        )
        clan_norm = view.tag
        if clan_norm not in roster_cache:
            roster = _cw_roster_tags(clan_norm)
            if not roster:
                roster = {p.tag for p in view.participants if p.tag}
            roster_cache[clan_norm] = roster
        roster = roster_cache[clan_norm]
        merged_decks = river_race_resolved_week_decks_for_misses(
            matching_races, clan_norm, roster, cap=MAX_CW_PLAYER_WEEK_DECKS
        )
        info = clan_info_request(clan_norm) if clan_norm else None
        decks_used = view.decks_used_total()
        decks_used_today = view.decks_used_today_total()
        battle_fame_units, medals_week = _cw_clan_battle_fame_units_and_medals(
            view, is_colosseum_week=is_colosseum_week
        )
        repair_pts = _cw_view_effective_repair_points(view)
        boat_display = _rr_nonneg_int(view.clan_fame)
        total_progress = battle_fame_units + repair_pts
        players_total = _cw_players_total_denominator(info, len(roster))

        roster_week_decks = {t: merged_decks.get(t, 0) for t in roster}
        players_played_week = sum(1 for du in roster_week_decks.values() if du > 0)
        _, players_not_finished_today, players_four_decks_today = (
            _cw_last_week_day_participation(roster_week_decks)
        )
        players_played_today = players_played_week

        players_zero_today = sum(1 for p in view.participants if p.decks_used_today == 0)

        avg_mean_players = _cw_clan_mean_of_player_fame_per_deck(view)
        pp_raw = _rr_nonneg_int(view.period_points)

        decks_used_eff = cw_effective_decks_total(view) or decks_used
        if is_colosseum_week:
            decks_used_stat = decks_used
            medals_points = medals_week
            decks_for_avg = decks_used_eff if decks_used_eff > 0 else decks_used_today
            avg_weighted = medals_points / decks_for_avg if decks_for_avg else 0.0
            # Пріоритет — зважене (як RoyaleAPI): сума слави / сума колод.
            avg_per_slot = (
                round(avg_weighted / float(CW_MEDALS_MULTIPLIER), 2) if avg_weighted else round(avg_mean_players, 2)
            )
        else:
            wd_merged = dict(week_decks_by_tag or {})
            for t, du in merged_decks.items():
                wd_merged[t] = max(wd_merged.get(t, 0), int(du or 0))
            for p in view.participants:
                if not p.tag:
                    continue
                dumg = max(0, min(16, int(p.decks_used or 0)))
                wd_merged[p.tag] = max(wd_merged.get(p.tag, 0), dumg)
            decks_used_stat = _cw_river_last_day_decks_stat(
                decks_used_week=decks_used,
                decks_used_today=decks_used_today,
                week_decks_by_tag=wd_merged,
            )
            # Медалі останнього дня: зважене «медалі/колода» за весь тиждень з API × колоди ост. дня
            # (не середнє арифметичне fame/deck по гравцях — воно розходиться з сумою тижня).
            dwk = max(1, int(decks_used_eff))
            avg_medals_per_deck_week = float(int(medals_week or 0)) / float(dwk)
            if decks_used_stat > 0 and avg_medals_per_deck_week > 0:
                medals_points = _cw_clamp_medals_sanity(
                    int(round(avg_medals_per_deck_week * float(decks_used_stat)))
                )
            else:
                medals_points = _cw_river_log_medals_last_battle_day(
                    medals_week=medals_week,
                    period_points=pp_raw,
                    decks_used_week=decks_used,
                    decks_used_stat=max(1, int(decks_used_stat)),
                )
            avg_weighted = (
                float(medals_points) / float(decks_used_stat) if decks_used_stat > 0 else 0.0
            )
            # Пріоритет — зважене (як RoyaleAPI): сума слави / сума колод останнього дня.
            avg_per_slot = (
                round(avg_weighted / float(CW_MEDALS_MULTIPLIER), 2) if avg_weighted else round(avg_mean_players, 2)
            )

        api_rank = _cw_standing_api_rank(standing)
        nabito_fame_product = 0
        if not is_colosseum_week and int(decks_used_stat or 0) > 0:
            nabito_fame_product = max(
                0,
                int(round(float(decks_used_stat) * float(avg_per_slot))),
            )
        cw_trophies = info.get("clanWarTrophies") if info else None
        if cw_trophies is None:
            cw_trophies = 0
        badge_id = (
            view.clan_obj.get("badgeId")
            or view.raw_outer.get("badgeId")
            or (info.get("badgeId") if info else None)
        )
        rows.append({
            "name": view.name,
            "tag": view.tag,
            "fame": total_progress,
            "medals": medals_points,
            "decks_used": decks_used,
            "decks_used_stat": decks_used_stat,
            "decks_used_today": decks_used_today,
            "repair_points": repair_pts,
            "boat_display": boat_display,
            "players_total": players_total,
            "players_played_week": players_played_week,
            "players_played_today": players_played_today,
            "players_not_finished_today": players_not_finished_today,
            "players_zero_today": players_zero_today,
            "players_four_decks_today": players_four_decks_today,
            "avg": avg_per_slot,
            # Завершений тиждень: середнє й так рахується по всіх бойових днях.
            "avg_week": avg_per_slot,
            "avg_weighted": avg_weighted,
            "cw_trophies": cw_trophies,
            "badge_id": badge_id,
            "api_rank": api_rank,
            "nabito_fame_product": nabito_fame_product,
        })
    # Річкова гонка: ієрархія в знімку «минулий тиждень» — за набиттям (кол×сер.), найбільше зверху.
    # Колізей — як у клієнта за rank з логу.
    if is_colosseum_week:
        rows.sort(
            key=lambda x: (
                x.get("api_rank", 999),
                -(int(x.get("medals", 0) or 0)),
                str(x.get("tag") or ""),
            )
        )
    else:
        rows.sort(
            key=lambda x: (
                -(int(x.get("nabito_fame_product", 0) or 0)),
                -(int(x.get("medals", 0) or 0)),
                x.get("api_rank", 999),
                str(x.get("tag") or ""),
            )
        )
    season_id = race.get("seasonId")
    section = race.get("sectionIndex", 0)
    try:
        section = int(section or 0)
    except (TypeError, ValueError):
        section = 0
    return rows, season_id, section, is_colosseum_week


def _clan_week_avg_from_log_entry(race, clan_tag_norm, colo_sections=None):
    """
    Зважене середнє слави/колоду (0-225) ОДНОГО клану за ОДИН тиждень з riverracelog.
    Повертає (avg_or_None, is_colosseum_week_or_None).
    """
    standings = race.get("standings", []) or []
    for standing in standings:
        view_raw = RiverRaceClanStandingView.from_api_entry(standing)
        if not view_raw or normalize_tag(view_raw.tag) != clan_tag_norm:
            continue
        is_colo = _cw_race_is_colosseum_week_from_log(race, colo_sections)
        view = replace(
            view_raw,
            participants=river_race_participants_dedupe_by_tag(view_raw.participants),
        )
        decks_used = cw_effective_decks_total(view) or view.decks_used_total()
        if decks_used <= 0:
            return None, is_colo
        _battle_fame_units, medals_points = _cw_clan_battle_fame_units_and_medals(
            view, is_colosseum_week=is_colo
        )
        avg_weighted = medals_points / decks_used
        avg_fame_scale = avg_weighted / float(CW_MEDALS_MULTIPLIER)
        return round(avg_fame_scale, 2), is_colo
    return None, None


def get_cw_stats_3week_rolling_avg(clan_tag, weeks_each=3):
    """
    Для одного клану: середнє fame/колода (0-225) за останні `weeks_each` ЗВИЧАЙНИХ
    тижнів гонки і окремо за останні `weeks_each` тижнів КОЛІЗЕЮ, + загальне середнє
    по всіх врахованих тижнях (може бути менше weeks_each*2, якщо в лозі менше даних).
    """
    norm = normalize_tag(clan_tag)
    if not norm:
        return None
    log_data = api_request("riverracelog", params={"limit": 25}, clan_tag=norm)
    if not log_data:
        return None
    items = log_data.get("items") or log_data.get("item") or []
    if not isinstance(items, list) or not items:
        return None

    race_vals, colo_vals = [], []
    seen_weeks = set()
    colo_sections = _cw_colo_sections_for_clan_log(items, norm)
    for race in items:
        if not isinstance(race, dict):
            continue
        key = (race.get("seasonId"), race.get("sectionIndex"))
        if key in seen_weeks:
            continue
        seen_weeks.add(key)
        avg, is_colo = _clan_week_avg_from_log_entry(race, norm, colo_sections)
        if avg is None:
            continue
        if is_colo:
            if len(colo_vals) < weeks_each:
                colo_vals.append(avg)
        else:
            if len(race_vals) < weeks_each:
                race_vals.append(avg)
        if len(race_vals) >= weeks_each and len(colo_vals) >= weeks_each:
            break

    race_avg = round(sum(race_vals) / len(race_vals), 2) if race_vals else None
    colo_avg = round(sum(colo_vals) / len(colo_vals), 2) if colo_vals else None
    all_vals = race_vals + colo_vals
    overall_avg = round(sum(all_vals) / len(all_vals), 2) if all_vals else None
    return {
        "race_avg": race_avg,
        "race_weeks": len(race_vals),
        "colo_avg": colo_avg,
        "colo_weeks": len(colo_vals),
        "overall_avg": overall_avg,
        "overall_weeks": len(all_vals),
    }


def get_last_week_cw_stats_text_for_clan(clan_tag):
    """
    Повертає текст статистики минулого тижня гонки для конкретного клану з riverracelog.
    Річкова гонка: у зведенні колоди — останній бойовий день (макс. 200 на клан); колізей — 800.
    """
    pack = _fetch_last_week_cw_rows(clan_tag)
    if not pack:
        return None
    rows, season_id, section, is_colosseum_week = pack
    week_num = int(section) + 1
    sid = season_id if season_id is not None else "?"
    title = f"<b>⚔️ МИНУЛИЙ ТИЖДЕНЬ ГОНКИ</b> (сезон {sid}, тиждень сезону {week_num})"
    max_d = 800 if is_colosseum_week else 200
    return _format_cw_stats_text(
        rows,
        max_d,
        title=title,
        is_completed_week=True,
        is_colosseum_week=bool(is_colosseum_week),
        medals_show_fame_product=not bool(is_colosseum_week),
    )

def get_last_week_cw_stats_text():
    """
    Зворотно сумісна обгортка: минулий тиждень для дефолтного CLAN_TAG.
    """
    return get_last_week_cw_stats_text_for_clan(CLAN_TAG)

def _load_badge_image(badge_id):
    """Емблема клану як масив для imshow, або None.

    Адреси дзеркал і кеш живуть у `clan_bot.clan_badge` — одні на бота й
    застосунок. Доти тут був власний список із двох мертвих хостів і двох
    неправильних шляхів, тож емблеми в картинках не з'являлись узагалі, і
    ніде про це не було ні рядка: функція просто тихо віддавала None.
    """
    data = badge_png(badge_id)
    if not data:
        return None
    buf = io.BytesIO(data)
    try:
        from matplotlib import image as mimg

        arr = mimg.imread(buf)
    except Exception:
        try:
            import numpy as np
            from PIL import Image

            buf.seek(0)
            arr = np.array(Image.open(buf).convert("RGBA"))
        except Exception as e:  # noqa: BLE001
            logger.debug(f"_load_badge_image: не розпакував {badge_id}: {e}")
            return None
    return arr if arr is not None and arr.size > 0 else None


def create_cw_stats_image(
    data,
    max_decks_week=None,
    is_completed_week=False,
    title_override=None,
    battle_day_1based=None,
    is_colosseum_week=False,
    medals_show_fame_product=False,
    focus_tag=None,
):
    """
    Малює картинку статистики КВ у табличному стилі (українською).
    `focus_tag` — клан, для якого картинка: його рядки ледь підсвічено (30.09.2026), лодка 10 000 — «ФІНІШ».
    Колонка «Середнє 1 колоди» = слава на колоду (від 0 до 225): середнє по гравцях від fame/decksUsed.
    Прогноз медалей — від зваженого (сума медалей/сума колод)×множник.
    Звичайна гонка: прогноз до 200 колод сьогодні; колізей — ×max_d.
    is_completed_week=True — минулий тиждень: річкова гонка /200 (ост. бойовий день), колізей /800;
    прогноз-колонка = фактичні медалі за тиждень.
    medals_show_fame_product: для минулого тижня річкової гонки — у колонці «набито» показувати
    round(колоди_ост_дня × середня_слава/колоду) як на калькуляторі (без ×8 до «ігрових» медалей).
    Колізей (поточний тиждень): одна колонка медалей — накопичення за 4 дні (clan.fame / repair).
    Остання колонка — «МЕДАЛІ МАКС»: скільки буде медалей, якщо решта колод дня (або тижня
    в колізей) відіграють з тим самим середнім слави/колоду, тобто середнє × ліміт колод.
    """
    if not data:
        return None
    if is_completed_week:
        max_d = int(max_decks_week) if max_decks_week is not None else 800
    else:
        max_d = max_decks_week if max_decks_week is not None else MAX_CW_DECKS
    try:
        bd = int(battle_day_1based) if battle_day_1based is not None else max(1, min(4, int(max_d) // 200))
    except (TypeError, ValueError):
        bd = max(1, min(4, int(max_d) // 200 if max_d else 1))
    with plot_lock:
        try:
            configure_matplotlib_unicode_fonts()
            rows = list(data)[:5]
            if not rows:
                return None

            deck_col = f"КОЛОДИ / {max_d}" if is_completed_week else "КОЛОДИ СЬОГОДНІ"
            # Заголовки тримаємо короткими: у matplotlib-таблиці текст не переноситься
            # і не обрізається — довгий заголовок просто налазить на сусідню колонку.
            # Річкова гонка: верхня таблиця — все про поточний день (колоди, середнє,
            # медалі, прогноз), а середнє за всі бойові дні — окремою колонкою знизу.
            #
            # Колізей і завершений тиждень: окремого «денного» середнього не існує.
            # riverracelog віддає лише тижневі суми (слава і колоди за всі 4 дні), а
            # медалі останнього дня бот САМ рахує як тижневе середнє × колоди дня —
            # тобто друга колонка показувала б те саме число. Тому там одна колонка,
            # але підписана чесно: «СЕР. ЗА 4 ДНІ».
            # Поточний колізей — теж два середніх (02.10.2026): денне рахує colosseum_day_avg зі знімків.
            show_avg_week_col = not is_completed_week
            if show_avg_week_col:
                avg_col = "СЕР. СЛАВИ (ДЕНЬ)"
            else:
                avg_col = "СЕР. ЗА 4 ДНІ"
            # Колізей: медалі й так у колонці clan.fame, тому окрему «МЕДАЛІ» з periodPoints
            # не дублюємо — інакше два майже однакові числа поруч.
            colo_hide_medals = bool(is_colosseum_week and not is_completed_week)
            medals_max_hdr = "МЕДАЛІ МАКС"
            if colo_hide_medals:
                # У колізей човна немає — це накопичення медалей за 4 дні. Але офіційний
                # API віддає його тим самим полем clan.fame, що й позицію човна в річковій
                # гонці, тому колонка називалась «ЛОДКА». Підпис виправлено на «МЕДАЛІ».
                col_labels = ["#", "НАЗВА", deck_col, avg_col, "МЕДАЛІ", medals_max_hdr]
                top_col_widths = [0.05, 0.24, 0.19, 0.21, 0.14, 0.17]
            else:
                nabito_hdr = (
                    "НАБИТО (кол×сер.)"
                    if medals_show_fame_product and is_completed_week and not is_colosseum_week
                    else "МЕДАЛІ"
                )
                col_labels = ["#", "НАЗВА", deck_col, avg_col, nabito_hdr, "ЛОДКА", medals_max_hdr]
                if nabito_hdr == "МЕДАЛІ":
                    top_col_widths = [0.045, 0.185, 0.165, 0.175, 0.135, 0.125, 0.17]
                else:
                    # "НАБИТО (кол×сер.)" довший за "МЕДАЛІ" — потрібно більше місця, інакше накладається на сусідню колонку.
                    top_col_widths = [0.045, 0.19, 0.15, 0.17, 0.19, 0.10, 0.155]
            cell_text = []
            details_table = []

            def _cw_stats_detail_opt_int(v):
                if v is None:
                    return "—"
                try:
                    return str(int(v))
                except (TypeError, ValueError):
                    return "—"

            for i, row in enumerate(rows, 1):
                decks_today = int(row.get("decks_used_today", 0) or 0)
                total_decks = int(row.get("decks_used", 0) or 0)
                repair_pts = int(row.get("repair_points", 0) or 0)
                boat_disp = int(row.get("boat_display", 0) or 0)
                lodka_show = boat_disp if boat_disp > 0 else repair_pts
                # Медалі — фактичні з рядка (get_cw_race_stats_data), без капу 45k; середнє = медалі / відповідні колоди.
                raw_medals = int(row.get("medals", 0) or 0)
                if raw_medals <= 0:
                    try:
                        fame_units = int(row.get("fame", 0) or 0)
                        # fame у рядку = battle_fame + repair (одиниці API); для медалей бою не множимо repair на 8 окремо в чисельнику
                        battle_fame_units = max(0, fame_units - repair_pts)
                        if battle_fame_units > 0:
                            raw_medals = battle_fame_units * CW_MEDALS_MULTIPLIER
                    except (TypeError, ValueError):
                        pass
                medals_points = _cw_clamp_medals_sanity(raw_medals)

                safe_name = escape_for_matplotlib(row.get("name", "?"))

                avg_display = round(float(row.get("avg") or 0), 2)
                weighted = float(row.get("avg_weighted") or 0)

                if is_completed_week:
                    stat_decks = int(row.get("decks_used_stat", row.get("decks_used", 0)) or 0)
                    decks_for_avg = total_decks
                    deck_cell = f"{stat_decks}/{max_d}"
                    if weighted <= 0 and decks_for_avg:
                        weighted = (medals_points / decks_for_avg) if decks_for_avg else 0.0
                    projected_medals = int(medals_points)
                else:
                    deck_cell = f"{decks_today}/{MAX_CW_DECKS}"
                    if is_colosseum_week:
                        decks_for_avg = total_decks if total_decks > 0 else decks_today
                        proj_mult = float(max_d)
                    else:
                        decks_for_avg = decks_today if decks_today > 0 else total_decks
                        proj_mult = float(MAX_CW_DECKS)
                    if weighted <= 0 and decks_for_avg:
                        weighted = (medals_points / decks_for_avg) if decks_for_avg else 0.0
                    if decks_for_avg > 0:
                        projected_raw = weighted * proj_mult
                    else:
                        projected_raw = float(medals_points)
                    projected_medals = _cw_clamp_medals_sanity(int(round(projected_raw)))

                medals_display = int(medals_points)
                if medals_show_fame_product and is_completed_week and not is_colosseum_week:
                    sd = int(row.get("decks_used_stat", row.get("decks_used", 0)) or 0)
                    medals_display = max(0, int(round(float(sd) * float(avg_display))))
                    projected_medals = medals_display

                # «МЕДАЛІ МАКС» — скільки ще МОЖНА набити (див. cw_medals_ceiling).
                if is_completed_week:
                    # Тиждень завершено, догравати нічого — лишаємо як було.
                    medals_max_proj = _cw_clamp_medals_sanity(
                        int(round(float(avg_display) * float(max_d)))
                    )
                else:
                    medals_max_proj = _cw_clamp_medals_sanity(
                        cw_medals_ceiling(medals_display, avg_display, decks_today,
                                          bd, is_colosseum_week)
                    )

                _cw_stats_trace(
                    "cw_stats projected clan=%s medals=%s boat=%s decksToday=%s decksUsed=%s avg=%.2f projectedMedals=%s colo=%s",
                    row.get("tag", ""),
                    medals_display,
                    lodka_show,
                    decks_today,
                    total_decks,
                    avg_display,
                    projected_medals,
                    colo_hide_medals,
                )

                if colo_hide_medals:
                    cell_text.append(
                        [
                            f"{i}.",
                            safe_name,
                            deck_cell,
                            f"{avg_display:.2f}",
                            f"{lodka_show}",
                            f"{medals_max_proj}",
                        ]
                    )
                else:
                    cell_text.append(
                        [
                            f"{i}.",
                            safe_name,
                            deck_cell,
                            f"{avg_display:.2f}",
                            f"{int(medals_display)}",
                            f"{lodka_show}",
                            f"{medals_max_proj}",
                        ]
                    )

                # Прогноз медалей переїхав у верхню таблицю («МЕДАЛІ МАКС»), а тут — середнє
                # за всі бойові дні тижня: воно стабільне й показує реальну силу клану,
                # тоді як денне зранку хитається від кожного гравця.
                avg_week_display = round(float(row.get("avg_week") or avg_display), 2)
                play_n = int(
                    row.get("players_played_week", row.get("players_played_today", 0)) or 0
                ) if is_completed_week else int(row.get("players_played_today", 0) or 0)
                # Кубки КВ — актуальні на момент запиту (clanWarTrophies з профілю клану).
                cw_t = int(row.get("cw_trophies", 0) or 0)
                detail_row = [f"{i}. {safe_name}", f"{cw_t}" if cw_t > 0 else "—"]
                if show_avg_week_col:
                    detail_row.append(f"{avg_week_display:.2f}")
                detail_row.extend(
                    [
                        f"{play_n}/{int(row.get('players_total', 0) or 0)}",
                        _cw_stats_detail_opt_int(row.get("players_not_finished_today")),
                        _cw_stats_detail_opt_int(row.get("players_four_decks_today")),
                    ]
                )
                details_table.append(detail_row)

            # Бонус лодки за місце в денному рейтингу (гра, 2026: 1-е +3000 … 5-е +400) — поруч із лодкою,
            # щоб було видно, куди вона посунеться після кінця дня. Місце — за медалями дня. Лише
            # поточна річкова гонка: у колізеї лодки немає, а завершений тиждень уже нікуди не рухається.
            if not colo_hide_medals and not is_completed_week:
                order = sorted(range(len(cell_text)), key=lambda k: -int(cell_text[k][4] or 0))
                for place, k in enumerate(order):
                    if place < len(BOAT_DAY_BONUS) and int(cell_text[k][4] or 0) > 0:
                        cell_text[k][5] = f"{cell_text[k][5]} +{BOAT_DAY_BONUS[place]}"

            # Лодка на фініші (10 000) — словом, а не числом: так одразу видно, хто вже доплив. У колізеї
            # лодки немає (там сума слави), тож лише в річковій гонці.
            if not colo_hide_medals:
                for k, r in enumerate(rows):
                    if int(r.get("boat_display", 0) or 0) >= 10000:
                        cell_text[k][5] = "ФІНІШ"
            focus = normalize_tag(focus_tag or "")
            focus_rows = {k + 1 for k, r in enumerate(rows) if focus and normalize_tag(r.get("tag") or "") == focus}

            # Нижній блок (details_table) малюємо і для is_completed_week=True.
            # Окремий layout: 5 кланів зверху + деталі знизу (не стискати висоту таблиці).
            fig_height = max(7.6, len(cell_text) * 0.80 + 4.8)
            fig, ax = plt.subplots(figsize=(16, fig_height))
            ax.axis("off")
            bg = "#0f0f12"
            fig.patch.set_facecolor(bg)
            ax.set_facecolor(bg)

            top_bbox = (0.02, 0.46, 0.96, 0.48)
            table = plt.table(
                cellText=cell_text,
                colLabels=col_labels,
                loc="center",
                cellLoc="center",
                colLoc="center",
                colWidths=top_col_widths,
                bbox=top_bbox,
            )
            table.auto_set_font_size(False)
            table.set_fontsize(13)
            table.scale(1.0, 1.85)

            for (r, c), cell in table.get_celld().items():
                cell.set_edgecolor("#2a2a2f")
                txt = cell.get_text()
                if hasattr(txt, "set_interpretation"):
                    txt.set_interpretation("none")
                if r == 0:
                    cell.set_facecolor("#1a1a1f")
                    cell.set_text_props(color="#f4f4f5", weight="bold", fontsize=11.5)
                elif r in focus_rows:
                    cell.set_facecolor("#2a2412")          # свій клан — ледь тепла заливка
                    cell.set_text_props(color="#ffe9a8", fontsize=13, weight="bold")
                else:
                    cell.set_facecolor("#131317" if r % 2 == 0 else "#17171c")
                    cell.set_text_props(color="#f4f4f5", fontsize=13)

            # Нижній блок: показуємо для обох режимів (поточна КВ і минулий тиждень),
            # але дані беремо з row["players_*_today"] (для минулого тижня вони вже пораховані в _fetch_last_week_cw_rows).
            # У логу decksUsedToday після кінця тижня = 0: дріб — хто відіграв хоч 1 колоду за тиждень;
            # 1–3 / 4 КОЛ. — оцінка останнього бойового дня з кумулятиву колод.
            play_col = "ВІДІГРАЛИ КВ" if is_completed_week else "ГРАЮТЬ СЬОГОДНІ"
            # Коротко (прохання 28.09.2026): довгі «1–3 КОЛ. СЬОГОДНІ» налазили на сусідню колонку.
            if is_completed_week:
                col_13 = "1–3 ОСТ.Д."
                col_4 = "4/4 ОСТ.Д."
            else:
                col_13 = "1–3"
                col_4 = "4/4"
            details_labels = ["НАЗВА", "КУБКИ КВ"]
            if show_avg_week_col:
                days_word = "ДЕНЬ" if bd == 1 else "ДНІ"
                details_labels.append(f"СЕР. ЗА {bd} {days_word}")
                details_col_widths = [0.27, 0.13, 0.17, 0.19, 0.12, 0.12]
            else:
                details_col_widths = [0.31, 0.15, 0.21, 0.165, 0.165]
            details_labels.extend([play_col, col_13, col_4])
            details = plt.table(
                cellText=details_table,
                colLabels=details_labels,
                loc="center",
                cellLoc="center",
                colLoc="center",
                colWidths=details_col_widths,
                bbox=(0.02, 0.05, 0.96, 0.36),
            )
            details.auto_set_font_size(False)
            details.set_fontsize(12)
            details.scale(1.0, 1.75)

            for (r, c), cell in details.get_celld().items():
                cell.set_edgecolor("#2a2a2f")
                txt = cell.get_text()
                if hasattr(txt, "set_interpretation"):
                    txt.set_interpretation("none")
                if r == 0:
                    cell.set_facecolor("#1d1d22")
                    cell.set_text_props(color="#d4d4d8", weight="bold", fontsize=11)
                elif r in focus_rows:
                    cell.set_facecolor("#2a2412")
                    cell.set_text_props(color="#ffe9a8", fontsize=12, weight="bold")
                else:
                    cell.set_facecolor("#101015" if r % 2 == 0 else "#14141a")
                    cell.set_text_props(color="#f4f4f5", fontsize=12)

            if title_override:
                chart_title = title_override
            elif is_completed_week:
                chart_title = f"МИНУЛИЙ ТИЖДЕНЬ ГОНКИ  |  КОЛОДИ (макс. {max_d})"
            elif is_colosseum_week:
                # «{max_d}/{max_d}» читалось як «усі колоди відіграно» — це лише ліміт тижня.
                chart_title = (
                    f"СТАТИСТИКА ПОТОЧНОЇ КВ (КОЛІЗЕЙ)  |  ЛІМІТ: {MAX_CW_DECKS} колод/день"
                    f"  ·  день {bd}/4"
                )
            else:
                chart_title = (
                    f"СТАТИСТИКА ПОТОЧНОЇ КВ  |  ЛІМІТ: {MAX_CW_DECKS} колод/день"
                    f"  ·  день {bd}/4"
                )

            # Довгий заголовок (з сезоном/тижнем) в один рядок розтягує все зображення вшир —
            # переносимо на 2 рядки по роздільнику "|", щоб ширина картинки не "з'їдала" таблиці.
            if len(chart_title) > 80 and "  |  " in chart_title:
                title_parts = chart_title.split("  |  ")
                mid = (len(title_parts) + 1) // 2
                chart_title = (
                    "  |  ".join(title_parts[:mid]) + "\n" + "  |  ".join(title_parts[mid:])
                )

            ax.set_title(
                chart_title,
                fontsize=18,
                weight="bold",
                color="#ffffff",
                pad=14,
            )

            buf = io.BytesIO()
            # fig.savefig, а не plt.savefig: pyplot після запису ще раз малює всю фігуру (draw_idle) — на
            # таблиці /rating це 1.4 с із 4.2; стиснення PNG 1 замість 6 — ще −0.8 с, без втрати якості (24.11.2026).
            plt.gcf().savefig(
                buf,
                format="png",
                pil_kwargs={"compress_level": 1},
                bbox_inches="tight",
                pad_inches=0.15,
                dpi=180,
                facecolor=bg,
                edgecolor="none",
            )
            buf.seek(0)
            plt.close("all")
            return buf
        except Exception as e:
            logger.error(f"CW stats image error: {e}")
            plt.close("all")
            return None


def create_cw_3week_avg_image(rows, weeks_each=3):
    """
    Картинка порівняння кланів групи гонки: середнє слави/колоду (0-225) окремо за
    останні `weeks_each` звичайних тижнів і за останні `weeks_each` тижнів колізею,
    + загальне середнє. rows — від get_cw_stats_3week_rolling_avg на клан (+ name/tag).
    """
    if not rows:
        return None
    with plot_lock:
        try:
            configure_matplotlib_unicode_fonts()
            rows = list(rows)[:5]

            def _fmt(v, n):
                if v is None:
                    return "—"
                return f"{v:.2f} ({n}т)"

            col_labels = ["#", "НАЗВА", f"СЕР. ГОНКА ({weeks_each}т)", f"СЕР. КОЛІЗЕЙ ({weeks_each}т)", "ЗАГАЛЬНЕ СЕР."]
            top_col_widths = [0.05, 0.28, 0.24, 0.24, 0.19]
            cell_text = []
            for i, row in enumerate(rows, 1):
                safe_name = escape_for_matplotlib(row.get("name", "?"))
                cell_text.append([
                    f"{i}.",
                    safe_name,
                    _fmt(row.get("race_avg"), row.get("race_weeks", 0)),
                    _fmt(row.get("colo_avg"), row.get("colo_weeks", 0)),
                    _fmt(row.get("overall_avg"), row.get("overall_weeks", 0)),
                ])

            fig_height = max(4.2, len(cell_text) * 0.95 + 1.6)
            fig, ax = plt.subplots(figsize=(16, fig_height))
            ax.axis("off")
            bg = "#0f0f12"
            fig.patch.set_facecolor(bg)
            ax.set_facecolor(bg)

            table = plt.table(
                cellText=cell_text,
                colLabels=col_labels,
                loc="center",
                cellLoc="center",
                colLoc="center",
                colWidths=top_col_widths,
                bbox=(0.02, 0.04, 0.96, 0.86),
            )
            table.auto_set_font_size(False)
            table.set_fontsize(13)
            table.scale(1.0, 2.0)

            for (r, c), cell in table.get_celld().items():
                cell.set_edgecolor("#2a2a2f")
                txt = cell.get_text()
                if hasattr(txt, "set_interpretation"):
                    txt.set_interpretation("none")
                if r == 0:
                    cell.set_facecolor("#1a1a1f")
                    cell.set_text_props(color="#f4f4f5", weight="bold", fontsize=12)
                else:
                    cell.set_facecolor("#131317" if r % 2 == 0 else "#17171c")
                    cell.set_text_props(color="#f4f4f5", fontsize=13)

            ax.set_title(
                f"СЕРЕДНЄ ЗА ОСТАННІ {weeks_each} ТИЖНІ — ГОНКА / КОЛІЗЕЙ",
                fontsize=17,
                weight="bold",
                color="#ffffff",
                pad=14,
            )

            buf = io.BytesIO()
            # fig.savefig, а не plt.savefig: pyplot після запису ще раз малює всю фігуру (draw_idle) — на
            # таблиці /rating це 1.4 с із 4.2; стиснення PNG 1 замість 6 — ще −0.8 с, без втрати якості (24.11.2026).
            plt.gcf().savefig(
                buf,
                format="png",
                pil_kwargs={"compress_level": 1},
                bbox_inches="tight",
                pad_inches=0.15,
                dpi=180,
                facecolor=bg,
                edgecolor="none",
            )
            buf.seek(0)
            plt.close("all")
            return buf
        except Exception as e:
            logger.error(f"CW 3-week avg image error: {e}")
            plt.close("all")
            return None


def _photo_bytes(img):
    if isinstance(img, (bytes, bytearray)):
        return bytes(img)
    try:
        img.seek(0)
    except Exception:  # noqa: BLE001
        pass
    return img.read()


def send_photo_retry(chat_id, img, **kw):
    """
    send_photo, що переживає IMAGE_PROCESS_FAILED (22.11.2026: Telegram раз відкинув PNG /cw_stats Family Ukraine,
    хоч та сама картинка за хвилину генерується нормальною). Друга спроба — той самий кадр як RGB JPEG,
    третя — файлом (документом), щоб таблиця дійшла в будь-якому разі.
    """
    import io

    raw = _photo_bytes(img)
    try:
        return bot.send_photo(chat_id, io.BytesIO(raw), **kw)
    except Exception as e:  # noqa: BLE001
        if "IMAGE_PROCESS_FAILED" not in str(e) and "PHOTO_INVALID_DIMENSIONS" not in str(e):
            raise
        logger.warning("send_photo: %s — пробуємо JPEG", e)
    from PIL import Image

    im = Image.open(io.BytesIO(raw))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    try:
        return bot.send_photo(chat_id, io.BytesIO(buf.getvalue()), **kw)
    except Exception as e:  # noqa: BLE001
        if "IMAGE_PROCESS_FAILED" not in str(e) and "PHOTO_INVALID_DIMENSIONS" not in str(e):
            raise
        logger.warning("send_photo: JPEG теж відкинуто (%s) — шлемо файлом", e)
    doc = io.BytesIO(raw)
    doc.name = "cw.png"
    return bot.send_document(chat_id, doc, **kw)


@admin_required
def cw_stats_cmd(message):
    """Команда для адмінів: текстова статистика КВ — колоди (X / макс за тиждень), середнє, набили. У тренувальні дні — повідомлення + кнопка «минулий тиждень».

    Працює для клану, прив'язаного до поточного чату (/set_clan).
    """
    conf = get_clan_config_by_chat(message.chat.id)
    lang = (conf.get("language") or "uk") if conf else "uk"
    if not conf:
        bot.reply_to(
            message,
            _t(
                lang,
                "⚠️ Для цього чату ще не налаштований клан. Виконай <code>/set_clan #TAG</code> і спробуй ще раз.",
                "⚠️ No clan linked to this chat. Run <code>/set_clan #TAG</code> and try again.",
            ),
            parse_mode="HTML",
        )
        return
    clan_tag = conf.get("tag")
    clan_name = conf.get("name") or f"#{clan_tag}"

    try:
        with heavy_command_feedback_ctx(message, command_busy_cw_stats(lang)):
            result = get_cw_race_stats_data(clan_tag=clan_tag)
            if not result:
                notify_cw_stats_failure(conf, "no_api")
                bot.reply_to(
                    message,
                    _t(lang, "⚠️ Не вдалося отримати дані поточної КВ.", "⚠️ Could not load current river race data."),
                )
                return
            data, max_decks_week, is_training_api, season_id, section_index, day_1based, is_colosseum_week = result
            is_training = is_cw_training_effective(is_training_api, is_colosseum_week, conf)
            if is_training:
                text = _t(
                    lang,
                    "На даний момент йдуть тренувальні дні!",
                    "Training days are active right now!",
                )
                markup = types.InlineKeyboardMarkup()
                markup.add(
                    types.InlineKeyboardButton(
                        _t(lang, "📊 Переглянути минулий тиждень гонки", "📊 View last week’s race"),
                        callback_data="cw_stats_last_week",
                    )
                )
                send_temp_message(message.chat.id, text, CW_STATS_MSG_DELAY, parse_mode="HTML", reply_markup=markup)
                return
            if not data:
                notify_cw_stats_failure(conf, "no_data")
                bot.reply_to(
                    message,
                    _t(lang, "⚠️ Не вдалося отримати дані поточної КВ.", "⚠️ Could not load current river race data."),
                )
                return

            # cw_stats: дані з API; колізей на картинці без колонки медалей (лише лодка), див. create_cw_stats_image.
            img = create_cw_stats_image(
                data,
                max_decks_week=max_decks_week,
                battle_day_1based=day_1based,
                is_colosseum_week=bool(is_colosseum_week),
                focus_tag=clan_tag,
            )
            if not img:
                notify_cw_stats_failure(conf, "no_image")
                bot.reply_to(
                    message,
                    _t(
                        lang,
                        "⚠️ Не вдалося згенерувати картинку статистики КВ.",
                        "⚠️ Could not generate the CW stats image.",
                    ),
                )
                return

            try:
                r0 = data[0]
                m0 = int(r0.get("medals", 0) or 0)
                a_mean = float(r0.get("avg") or 0)
                a_w = float(r0.get("avg_weighted") or 0)
                logger.info(
                    "[cw_stats] image ok clan=%s battle_day=%s colo=%s top_medals=%s avgMeanFamePerDeck=%.2f avgWeightedMedals/Deck=%.2f (v9 fame-scale-avg)",
                    clan_tag,
                    day_1based,
                    bool(is_colosseum_week),
                    m0,
                    a_mean,
                    a_w,
                )
            except Exception:
                pass

            record_cw_stats_success(conf)
            conf_db_line = get_clan_config_by_chat(message.chat.id) or conf
            markup = types.InlineKeyboardMarkup()
            markup.add(
                types.InlineKeyboardButton(
                    _t(lang, "📊 Переглянути минулий тиждень гонки", "📊 View last week’s race"),
                    callback_data="cw_stats_last_week",
                ),
                types.InlineKeyboardButton(
                    _t(lang, "⚠️ Хто пропустив колоди", "⚠️ Who missed decks"),
                    callback_data="cw_misses",
                ),
            )
            markup.add(
                types.InlineKeyboardButton(
                    _t(lang, "📈 Середнє за 3 тижні (гонка/колізей)", "📈 3-week avg (race/colosseum)"),
                    callback_data="cw_stats_3week_avg",
                )
            )
            week_num = (int(section_index) + 1) if section_index is not None else 1
            season_disp = season_id if season_id is not None else _t(lang, "невідомо", "unknown")
            colo_hint = (
                _t(lang, " · тиждень колізею (кумулятив за 4 дні)", " · Colosseum week (4-day cumulative)")
                if is_colosseum_week
                else ""
            )
            caption = (
                _t(lang, "⚔️ <b>Поточна гонка кланів</b>", "⚔️ <b>Current clan race</b>")
                + "\n"
                f"{format_clan_line_html(clan_name, clan_tag)}\n"
                f"{format_clan_db_last_persist_line_html(conf_db_line)}\n"
                + _t(lang, "Сезон:", "Season:")
                + f" <b>{html.escape(str(season_disp))}</b>, "
                + _t(lang, "тиждень сезону:", "season week:")
                + f" <b>{week_num}</b>\n"
                + _t(lang, "День гонки (бій):", "Battle day:")
                + f" <b>{day_1based}</b> "
                + _t(lang, "з 4", "of 4")
                + f"{colo_hint}"
            )
            # Фото з таблицею лишається в чаті назавжди (не тимчасове повідомлення).
            send_photo_retry(message.chat.id, img, caption=caption, parse_mode="HTML", reply_markup=markup)
    except Exception as e:
        logger.exception("cw_stats_cmd: %s", e)
        if not _is_connection_error(e):
            try:
                notify_cw_stats_exception(conf, e)
            except Exception:
                pass
        if _is_connection_error(e):
            try:
                reply_transport_overload_hint(message, log_label="cw_stats_cmd", lang=lang)
            except Exception:
                pass
        else:
            try:
                bot.reply_to(
                    message,
                    _t(
                        lang,
                        "⚠️ Помилка під час <code>/cw_stats</code>. Соруків отримали сповіщення (якщо налаштовано лог-чат).",
                        "⚠️ Error during <code>/cw_stats</code>. Staff were notified (if a log chat is set).",
                    ),
                    parse_mode="HTML",
                )
            except Exception:
                pass


MAX_PAST_SEASONS = 2             # лише 2 минулі сезони (разом з поточним = 3 сезони)
MIN_WEEKS_FOR_PAST_SEASON = 4    # минулий сезон показуємо тільки якщо є дані за ≥4 тижнів

def _build_seasons_markup(past_season_ids, lang="uk", clan_tag=None):
    """Збирає inline-клавіатуру: до 2 кнопок «Сезон X» (минулі сезони з мінімум 4 тиж.) і, якщо є завершений сезон
    в архіві, «🏆 Підсумок сезону N» (clan_bot/season_wrapped.py, 15.10.2026)."""
    rows = []
    if past_season_ids:
        lbl = _t(lang, "Сезон", "Season")
        rows.append([
            types.InlineKeyboardButton(f"{lbl} {sid}", callback_data=f"analytics_season_{sid}")
            for sid in past_season_ids[:MAX_PAST_SEASONS]
        ])
    if clan_tag:
        try:
            from . import season_wrapped
            from .cw_week_archive import cw_week_archive_rows

            fin = season_wrapped.last_finished_season(cw_week_archive_rows(clan_tag))
            if fin is not None:
                rows.append([types.InlineKeyboardButton(
                    f"🏆 {_t(lang, 'Підсумок сезону', 'Season wrap-up')} {fin}", callback_data=f"swr_show_{fin}")])
        except Exception as e:  # noqa: BLE001 — без кнопки команда однаково корисна
            logger.debug("season_wrapped: кнопка: %s", e)
    return types.InlineKeyboardMarkup(rows) if rows else None

def _past_seasons_with_min_weeks(current_season_id, clan_tag=None):
    """Повертає до 2 минулих сезонів, для яких є дані за мінімум 4 тижні (або 5 — як є в API) для конкретного клану."""
    candidates = [s for s in get_available_season_ids(limit=10, clan_tag=clan_tag) if s != current_season_id]
    result = []
    for sid in candidates:
        if len(result) >= MAX_PAST_SEASONS:
            break
        _, season_races = get_season_data_for_season(sid, clan_tag=clan_tag)
        if len(season_races) >= MIN_WEEKS_FOR_PAST_SEASON:
            result.append(sid)
    return result

@admin_required
def analytics_cmd(message):
    """Команда для адмінів: картинка рейтингу поточного сезону + до 2 кнопок минулих сезонів (лише з ≥4 тиж. даних)."""
    conf = get_clan_config_by_chat(message.chat.id)
    lang = (conf.get("language") or "uk") if conf else "uk"
    try:
        with heavy_command_feedback_ctx(message, command_busy_analytics(lang)):
            if not conf:
                bot.reply_to(
                    message,
                    _t(
                        lang,
                        "⚙️ Спочатку налаштуй клан командою:\n/set_clan #TAG",
                        "⚙️ Set up the clan first:\n/set_clan #TAG",
                    ),
                    parse_mode="HTML",
                )
                return
            if not is_module_enabled(conf, "analytics"):
                bot.reply_to(
                    message,
                    _t(
                        lang,
                        "ℹ️ Цю функцію вимкнено для вашого клану. Увімкнути можна в конструкторі.",
                        "ℹ️ This feature is disabled for your clan. Enable it in the constructor.",
                    ),
                )
                return
            clan_tag = conf.get("tag")
            clan_name = conf.get("name") or f"#{clan_tag}"
            clan_label = f"{clan_name} (#{clan_tag})"
            # Дошка КВ сезону (05.10.2026, як у RoyaleTracker; 06.10 — лише тижні сезону, 1→N). Не вийшло — картка сезону.
            try:
                from .handlers_commands import _bot_username

                board, board_tags = five_week_board_image(clan_tag, lang, bot_name=_bot_username(), with_tags=True)
            except Exception as e:
                logger.error("season: дошка 5 тижнів %s: %s", clan_tag, e, exc_info=True)
                board, board_tags = None, []
            if board:
                _sid = None
                try:
                    _sid = (get_analytics_leaderboard(clan_tag=clan_tag) or (None,))[0]
                except Exception:  # noqa: BLE001
                    pass
                markup = _build_seasons_markup(_past_seasons_with_min_weeks(_sid, clan_tag=clan_tag) if _sid else [],
                                               lang=lang, clan_tag=clan_tag)
                # Окремими фото, а не альбомом: в альбомі Telegram ставить їх поруч, і вони знову дрібні.
                board_msgs = []
                for pi, pic in enumerate(board, 1):
                    msg = send_photo_retry(
                        message.chat.id, pic,
                        caption=(f"📊 {_t(lang, 'КВ за сезон', 'Clan wars this season')}\n"
                                 f"{format_clan_line_html(clan_name, clan_tag)}") if pi == 1 else None,
                        parse_mode="HTML", reply_markup=markup if pi == len(board) else None)
                    board_msgs.append(msg)
                    threading.Thread(target=delete_msg_later,
                                     args=(message.chat.id, msg.message_id, ANALYTICS_MSG_DELAY), daemon=True).start()
                # Відповідь числами на дошку — «Успішність гравців» (numbered_reply, 06.10.2026).
                try:
                    from . import numbered_reply

                    if numbered_reply.remember(db, message.chat.id, board_msgs, clan_tag, board_tags):
                        save_db(db)
                except Exception as e:
                    logger.warning("season: номери для відповіді: %s", e)
                return
            current_season_id, leaderboard, total_weeks = get_analytics_leaderboard(clan_tag=clan_tag)
            if not current_season_id or not leaderboard:
                bot.reply_to(
                    message,
                    _t(lang, "⚠️ Немає даних аналітики за поточний сезон.", "⚠️ No analytics data for the current season."),
                )
                return
            try:
                _cur = current_week_map(clan_tag, current_season_id)
            except Exception as e:
                logger.debug("season: поточний тиждень %s: %s", clan_tag, e)
                _cur = None
            images = create_analytics_images(
                current_season_id, leaderboard, total_weeks, clan_label=clan_label,
                clan_tag=clan_tag, current=_cur, lang=lang,
            )
            if not images:
                bot.reply_to(
                    message,
                    _t(lang, "⚠️ Не вдалося згенерувати зображення рейтингу.", "⚠️ Could not generate the rating image."),
                )
                return
            past_with_weeks = _past_seasons_with_min_weeks(current_season_id, clan_tag=clan_tag)
            markup = _build_seasons_markup(past_with_weeks, lang=lang, clan_tag=clan_tag)
            conf_db_line = get_clan_config_by_chat(message.chat.id) or conf
            wk = _t(lang, "тиж.", "wk.")
            caption = (
                f"📊 {_t(lang, 'Рейтинг сезону', 'Season rating')} {current_season_id} ({total_weeks} {wk})\n"
                f"{format_clan_line_html(clan_name, clan_tag)}\n"
                f"{format_clan_db_last_persist_line_html(conf_db_line)}"
            )
            for pi, img in enumerate(images, 1):
                cap = caption
                if len(images) > 1:
                    cap += f"\n📄 {_t(lang, 'Сторінка', 'Page')} <b>{pi}/{len(images)}</b>"
                reply_markup = markup if pi == len(images) else None
                msg = send_photo_retry(
                    message.chat.id,
                    img,
                    caption=cap,
                    parse_mode="HTML",
                    reply_markup=reply_markup,
                )
                threading.Thread(
                    target=delete_msg_later,
                    args=(message.chat.id, msg.message_id, ANALYTICS_MSG_DELAY),
                    daemon=True,
                ).start()
    except Exception as e:
        logger.exception("analytics_cmd")
        if _is_connection_error(e):
            reply_transport_overload_hint(message, log_label="analytics_cmd", lang=lang)
        else:
            try:
                bot.reply_to(
                    message,
                    _t(lang, "⚠️ Помилка при виконанні /season: ", "⚠️ Error running /season: ")
                    + str(e)[:200],
                )
            except Exception:
                pass

