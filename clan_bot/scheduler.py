"""
Модуль пакета clan_bot (колишній фрагмент bot.py).
"""

import threading

from .logging_config import _get_timezone, is_cw_training_by_schedule, is_cw_training_effective
from .handlers_messages import *
from .river_race import river_race_season_id_key
from .analytics import (
    _riverracelog_items,
    cw_auto_check_finished_by_three_days_candidate,
    cw_clan_finished_race_now,
)
from .clash_api_health import run_scheduled_healthcheck
from .deck_meta_run import nightly_job, own_refresh_job
from .rating_cache import refresh_job as rating_refresh_job
from .player_history import refresh_job as player_history_job
from .config_runtime import (
    CLASH_API_HEALTHCHECK_MINUTES,
    SYNC_INTERVAL_MINUTES,
    TIME_BASED_JOBS_INTERVAL_SEC,
    clash_official_api_unavailable_auto,
)
from .i18n import tr
from .cw_fail_notify import check_cw_stats_stale_reminders
from .sync_cw import _cw_scheduler_should_run_end_snapshot
from .dm_reminders import (
    DM_KIND_CW,
    DM_KIND_DEFENSE,
    DM_PREF_KINDS,
    cw_is_training_now,
    dm_prefs_player_entries,
    get_dm_prefs,
    personal_reminder_due,
    send_personal_cw_reminder,
    send_personal_defense_reminder,
)
from .handlers_commands import _send_defense_message, _bot_username
from . import weekly_meta, weekly_digest

# ==========================================
# ⏰ ПЛАНУВАЛЬНИК
# ==========================================

AUTO_CW_API_UNAVAILABLE_NOTIFY_THROTTLE_SEC = 4 * 3600

# Коли збирати КВ-колоди (час серверний, тобто UTC).
# Світова мета — раз на добу вночі. Свої клани ще раз удень: журнал боїв тримає
# 30 останніх, а в активного гравця це лише близько двох діб.
DECK_META_WORLD_AT = "01:30"
DECK_META_OWN_AT = "13:40"


def _notify_auto_cw_api_unavailable_for_clan(tag, conf, main_id, log_id):
    """Раз на кілька годин: основний чат і за наявності — лог-чат."""
    nt = normalize_tag(tag)
    if not nt:
        return
    now = int(time.time())
    root = db.setdefault("auto_cw_api_unavailable_notify_ts", {})
    last = int(root.get(nt, 0) or 0)
    if now - last < AUTO_CW_API_UNAVAILABLE_NOTIFY_THROTTLE_SEC:
        return
    root[nt] = now
    db["auto_cw_api_unavailable_notify_ts"] = root
    try:
        save_db(db)
    except Exception as e:
        logger.warning("auto_cw_api_unavailable: save_db failed: %s", e)
    lang = (conf or {}).get("language") or "uk"
    msg = clash_official_api_unavailable_auto(lang)
    try:
        bot.send_message(main_id, msg, parse_mode="HTML")
    except Exception as e:
        logger.warning("auto_cw_api_unavailable: main chat %s: %s", main_id, e)
    if log_id:
        try:
            bot.send_message(log_id, msg, parse_mode="HTML")
        except Exception as e:
            logger.warning("auto_cw_api_unavailable: log chat %s: %s", log_id, e)


def check_cw_start_and_notify():
    """Якщо почалося КВ (день 1) — один раз надсилає в чат клану повідомлення про старт."""
    try:
        race_data = api_request("currentriverrace")
        if not race_data or int(race_data.get("sectionIndex", 0)) != 1:
            return
        items = _riverracelog_items()
        if not items:
            return
        first = items[0]
        try:
            sec_idx = int(first.get("sectionIndex") or 0)
        except (TypeError, ValueError):
            sec_idx = 0
        race_key = [river_race_season_id_key(first.get("seasonId")), sec_idx]
        if db.get("last_cw_start_sent") == race_key:
            return
        bot.send_message(CHAT_ID, "⚔️Розпочалося КВ, сплануйте собі час аби його відіграти, всім успіху!⚔️", parse_mode='HTML')
        db["last_cw_start_sent"] = race_key
        save_db(db)
    except Exception as e:
        logger.debug(f"check_cw_start_and_notify: {e}")

def _run_auto_check_for_clan(tag, conf):
    """
    Виконує авто-перевірку КВ для одного клану.
    Повертає True якщо слот вважається відпрацьованим (надіслано або реальне тренування),
    False якщо API недоступний у бойовий день — планувальник має повторити спробу.
    """
    main_id = conf.get("main_chat_id")
    if not main_id:
        return True  # конфіг без чату — не повторювати
    if not conf.get("auto_check_enabled", True):
        return True

    lang = conf.get("language") or "uk"
    log_id = conf.get("log_chat_id")

    is_training_api, season_id, section_index, day_1based, is_colosseum_week = cw_race_state_for_auto_jobs(
        clan_tag=tag
    )
    is_training_eff = is_cw_training_effective(is_training_api, is_colosseum_week, conf)
    if is_training_eff:
        # Якщо API каже «тренування», але календар говорить «бойовий день» —
        # це означає API був тимчасово недоступний. Не маркуємо слот виконаним.
        if is_training_api and not is_cw_training_by_schedule(conf):
            logger.warning(
                "auto_check: API недоступний для %s у бойовий день — спроба повториться за 30с", tag
            )
            return False
        logger.debug(
            "auto_check skipped: training clan=%s (api=%s colosseum=%s)",
            tag, is_training_api, is_colosseum_week,
        )
        return True  # реальне тренування — слот done

    try:
        tz_id = conf.get("timezone", "Europe/Kyiv")
        tz = _get_timezone(tz_id)
        now_local = datetime.now(timezone.utc).astimezone(tz)
        logger.info(
            f"[AUTO_CW_FINISH_BY_3_DEBUG] tag={tag} weekday={now_local.weekday()} "
            f"day_1based={day_1based} is_training_api={is_training_api}"
        )
    except Exception as e:
        logger.debug(f"Auto CW finish-by-3-days debug/tz failed for clan {tag}: {e}")

    text_list, _, total_decks, played_three_days_count, active_count, roster_dus, _rows = (
        get_debtors_info(clan_tag=tag)
    )
    if text_list is None:
        logger.warning("auto_check_job: немає даних API для автоперевірки КВ, clan=%s", tag)
        _notify_auto_cw_api_unavailable_for_clan(tag, conf, main_id, log_id)
        return

    # «Пиво за 3 дні» — узгоджено з аналітикою (_three_day_finish_deck_pattern) + сума decksUsedToday == 0.
    try:
        beer_ok, beer_why = cw_auto_check_finished_by_three_days_candidate(
            roster_dus,
            int(total_decks) if isinstance(total_decks, int) else -1,
            int(day_1based or 0),
            bool(is_training_api),
            bool(is_colosseum_week),
        )
        # Люди дограють колоди 4-го дня й після фінішу (славу ті не дають) — тоді шаблон колод не спрацьовує.
        # Гра сама каже, що клан фінішував (finishTime) — цього досить (19.10.2026).
        if not beer_ok and int(day_1based or 0) >= 4 and not is_colosseum_week and cw_clan_finished_race_now(tag):
            beer_ok, beer_why = True, "finishTime"
        candidate_finished_by_3 = beer_ok
        ratio = played_three_days_count / float(active_count) if active_count else 0.0
        logger.info(
            f"[AUTO_CW_FINISH_BY_3_RATIO] tag={tag} total_decks_today={total_decks} "
            f"played_three_days_count={played_three_days_count} active_count={active_count} "
            f"ratio={ratio:.3f} beer_ok={beer_ok} beer_why={beer_why} "
            f"is_training_api={is_training_api} colosseum={is_colosseum_week} "
            f"candidate_finished_by_3={candidate_finished_by_3}"
        )
        if candidate_finished_by_3:
            # Debounce: підтвердити 2 послідовні детекції в межах window_sec.
            race_key = f"{normalize_tag(tag)}|{season_id or 'unk'}|{int(section_index or 0)}"
            now_ts = int(time.time())
            state = db.setdefault("cw_finish_by_3_state", {})
            st = state.get(race_key) or {"cnt": 0, "last_ts": 0}

            window_sec = 120
            required_confirm = 2

            if now_ts - int(st.get("last_ts") or 0) <= window_sec:
                st["cnt"] = int(st.get("cnt") or 0) + 1
            else:
                st["cnt"] = 1
            st["last_ts"] = now_ts

            confirmed = int(st["cnt"]) >= required_confirm
            state[race_key] = st
            try:
                save_db(db)
            except Exception as e:
                logger.warning("auto_check: save_db (finish_by_3 state) failed: %s", e)

            # Важливо: не відправляємо список/теги, якщо candidate=true.
            # Повідомлення про пиво відправляємо лише коли confirmed=true.
            if confirmed:
                sent = db.setdefault("cw_finish_by_3_sent", {})
                if not sent.get(race_key):
                    msg_ok = tr(
                        lang,
                        "Ваш клан завершив гонку за 3 дні! Вип'ємо пива за це!",
                        "Your clan finished the race in 3 days! Cheers — time for a beer!",
                    )
                    logger.info(f"[AUTO_CW_FINISH_BY_3_SKIP] confirmed finished-by-3; sending beer msg for {tag}")
                    try:
                        bot.send_message(main_id, msg_ok, parse_mode="HTML")
                    except Exception as e:
                        logger.debug(f"auto_check_job finished-by-3 send to main chat failed: {e}")
                    if log_id:
                        try:
                            bot.send_message(log_id, msg_ok, parse_mode="HTML")
                        except Exception:
                            pass
                    sent[race_key] = True
                    try:
                        save_db(db)
                    except Exception as e:
                        logger.warning("auto_check: save_db (finish_by_3 sent) failed: %s", e)
            else:
                logger.info(f"[AUTO_CW_FINISH_BY_3_SKIP] candidate=true; waiting confirm cnt={st.get('cnt')} for {tag}")
            return True
    except Exception:
        pass
    if not text_list:
        # Якщо всі відіграли — шлемо таке ж повідомлення, як при ручному /check
        msg_ok = tr(lang, "✅Усі гравці відіграли свої колоди", "✅ All players used their decks")
        if isinstance(total_decks, int):
            msg_ok += tr(
                lang,
                f"\nВідіграно колод: <b>{total_decks}/{MAX_CW_DECKS}</b>",
                f"\nDecks played: <b>{total_decks}/{MAX_CW_DECKS}</b>",
            )
        try:
            bot.send_message(main_id, msg_ok, parse_mode='HTML')
            if log_id:
                try:
                    bot.send_message(
                        log_id,
                        tr(lang, "Всі колоди відіграні!", "All decks played!"),
                        parse_mode='HTML',
                    )
                except Exception:
                    pass
        except Exception as e:
            logger.warning("auto_check: не вдалося надіслати (all played) до %s: %s", main_id, e)
        return True

    header = tr(lang, "⚠️ <b>АВТО-ПЕРЕВІРКА:</b>", "⚠️ <b>AUTO CW CHECK:</b>")
    if isinstance(total_decks, int):
        header += tr(
            lang,
            f"\nВідіграно колод: <b>{total_decks}/{MAX_CW_DECKS}</b>",
            f"\nDecks played: <b>{total_decks}/{MAX_CW_DECKS}</b>",
        )
    text = header + "\n\n" + "\n".join(text_list)
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "📢 ТЕГНУТИ ГРАВЦІВ", "📢 TAG PLAYERS"),
            callback_data="tag_debtors",
        )
    )
    try:
        # disable_web_page_preview: ніки — посилання t.me, інакше Telegram чіпляє прев'ю профілю.
        bot.send_message(
            main_id,
            text,
            parse_mode='HTML',
            reply_markup=markup,
            disable_web_page_preview=True,
        )
    except Exception as e:
        logger.warning("auto_check: не вдалося надіслати список боржників до %s: %s", main_id, e)
        return False  # помилка відправки — дозволити повтор
    # Приват замість тегання клановим перемикачем більше не керуємо (прибрано
    # 26.09.2026 — див. `dm_reminders.migrate_clan_dm_toggle_to_personal_prefs`):
    # хто хоче приват замість тегу, вмикає це собі сам («🔔 Нагадування» в
    # профілі), а не сорук для всього клану одразу.
    if setting_enabled(conf, "auto_tag_on_cw_reminder"):
        try:
            time.sleep(0.5)
            send_cw_debtor_tag_messages(main_id, tag)
        except Exception as e:
            logger.debug(f"auto_check_job auto-tag CW to {main_id}: {e}")
    return True


def _run_auto_defense_for_clan(tag, conf):
    """
    Виконує авто-нагадування захисту для одного клану (без урахування часу).
    Повертає True, якщо спробу варто вважати виконаною для слота (щоб зберегти auto_defense_fired).
    False — тимчасова помилка; планувальник може повторити в ту саму хвилину.
    """
    main_id = conf.get("main_chat_id")
    if not main_id:
        logger.warning(
            f"auto_defense: клан {tag} — немає main_chat_id (прив'яжи основний чат у /setup), нагадування не надіслано"
        )
        return False
    if not conf.get("auto_defense_enabled", True):
        logger.warning(f"auto_defense: клан {tag} — авто нагадування захисту вимкнено в /setup")
        return False
    is_training_api, _, _, _, is_colosseum_week = cw_race_state_for_auto_jobs(clan_tag=tag)
    is_training_eff = is_cw_training_effective(is_training_api, is_colosseum_week, conf)
    if is_training_eff:
        logger.debug(
            "auto_defense skipped: training_effective=%s (api=%s colosseum=%s) clan=%s",
            is_training_eff,
            is_training_api,
            is_colosseum_week,
            tag,
        )
        # True — слот вважаємо відпрацьованим, щоб не повторювати спробу кожні 30 с у ту саму хвилину.
        return True
    try:
        slot_done, should_auto_tag = _send_defense_message(main_id, tag)
    except Exception as e:
        logger.warning(f"auto_defense: клан {tag} main_chat={main_id} помилка відправки: {e}")
        return False
    if not slot_done:
        logger.warning(
            f"auto_defense: клан {tag} — не вдалося надіслати повідомлення (мережа/Telegram); спроба повториться в ту саму хвилину"
        )
    if should_auto_tag and setting_enabled(conf, "auto_tag_on_defense_reminder"):
        try:
            time.sleep(0.5)
            send_defense_tag_messages(main_id, tag)
        except Exception as e:
            logger.debug(f"auto_defense_job auto-tag to {main_id}: {e}")
    if slot_done:
        logger.info(f"auto_defense: клан {tag} — слот захисту відпрацьовано (chat {main_id})")
    return slot_done


def auto_check_job():
    """Стара сумісна точка входу: автонагадування про КВ без урахування часу."""
    try:
        clans = db.get("clans", {}) or {}
        for tag, conf in clans.items():
            _run_auto_check_for_clan(tag, conf)
    except Exception as e:
        logger.debug(f"auto_check_job: {e}")


def auto_defense_job():
    """Стара сумісна точка входу: автонагадування про захист без урахування часу."""
    try:
        clans = db.get("clans", {}) or {}
        for tag, conf in clans.items():
            _run_auto_defense_for_clan(tag, conf)
    except Exception as e:
        logger.debug(f"auto_defense_job: {e}")


def _normalize_clock_slots(raw):
    """
    Години з конфігу (список або один рядок) -> список 'HH:MM' для порівняння з strftime.
    Інакше один пошкоджений запис може дати TypeError у виразі hhmm in hours.
    """
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        out = []
        for x in raw:
            if x is None:
                continue
            s = str(x).strip()
            if s:
                out.append(s)
        return out
    s = str(raw).strip()
    return [s] if s else []


def _find_active_slot(hours, now_local, window_min=5):
    """
    Повертає рядок слота (напр. '20:00'), якщо поточний час знаходиться в межах
    window_min хвилин ПІСЛЯ налаштованого слота. Використовує СЛОТ як ключ fired_check,
    тому бот надсилає повідомлення навіть якщо пропустив точну хвилину (перезапуск тощо).
    """
    now_mins = now_local.hour * 60 + now_local.minute
    for slot in hours:
        try:
            sh, sm = map(int, slot.split(":"))
        except Exception:
            continue
        diff = now_mins - (sh * 60 + sm)
        if 0 <= diff < window_min:
            return slot
    return None


def run_personal_dm_reminders(now_utc, today_str):
    """
    Персональні нагадування, які гравці налаштували собі самі (/нагадування).

    Викликається з тіку кожні 30 с. Дорогу перевірку «чи тренувальні дні» робимо
    ОДИН раз на клан за тік і лише коли комусь із того клану справді припадає
    слот — інакше це був би запит до API щопівхвилини на кожен клан.
    """
    prefs_store = db.get("dm_prefs") or {}
    if not prefs_store:
        return False

    fired = db.setdefault("dm_prefs_fired", {})
    training_cache = {}
    changed = False

    for uid_str in list(prefs_store.keys()):
        try:
            uid = int(uid_str)
        except (TypeError, ValueError):
            continue
        prefs = get_dm_prefs(uid)
        if not any(prefs[k]["enabled"] for k in DM_PREF_KINDS):
            continue
        for tag, player in dm_prefs_player_entries(uid):
            from . import main_account

            if main_account.is_secondary(db, uid, tag):
                continue  # ⭐ людина обрала інший акаунт основним — про цей не нагадуємо
            conf = (db.get("clans") or {}).get(normalize_tag(player.get("clan_tag") or ""))
            if not conf or conf.get("paused"):
                continue  # немає клану або власник його призупинив (clan_bot/clan_pause.py)
            if not is_module_enabled(conf, "cw_check"):
                continue
            tz = _get_timezone(conf.get("timezone", "Europe/Kyiv"))
            now_local = now_utc.astimezone(tz)
            lang = conf.get("language") or "uk"

            for kind in DM_PREF_KINDS:
                if not personal_reminder_due(uid, kind, now_local.hour, prefs=prefs):
                    continue
                # Слот — година; ключ із датою і годиною, щоб за тік у ту саму
                # годину надіслати рівно один раз навіть після перезапуску бота.
                key = f"{uid}|{tag}|{kind}|{today_str}|{now_local.hour:02d}"
                if key in fired:
                    continue
                if kind == DM_KIND_CW:
                    ctag = normalize_tag(conf.get("tag") or "")
                    from . import cw_finish

                    if cw_finish.quiet_now(db, ctag):
                        fired[key] = False
                        changed = True
                        continue  # клан уже фінішував — колоди цього тижня нічого не змінюють
                    if ctag not in training_cache:
                        training_cache[ctag] = cw_is_training_now(ctag, conf)
                    if training_cache[ctag] is not False:
                        continue  # тренувальні дні або API мовчить — не турбуємо
                    ok = send_personal_cw_reminder(uid, tag, player, conf, lang)
                else:
                    ok = send_personal_defense_reminder(uid, tag, player, conf, lang)
                # Ключ ставимо в будь-якому разі: «не треба було слати» — теж
                # відпрацьований слот, інакше бот пробував би це щопівхвилини.
                fired[key] = bool(ok)
                changed = True

    if changed:
        # Чистимо вчорашні ключі, щоб словник не ріс вічно.
        for k in [k for k in fired if f"|{today_str}|" not in k]:
            fired.pop(k, None)
        db["dm_prefs_fired"] = fired
    return changed


def _report_abandoned_connects():
    try:
        from .connect_wizard import report_abandoned

        report_abandoned()
    except Exception as e:
        logger.warning("report_abandoned: %s", e)


def _purge_clan_trash():
    try:
        from .clan_trash import purge_expired

        if purge_expired(db):
            save_db(db)
    except Exception as e:
        logger.warning("clan trash purge: %s", e)


def _offsite_backup():
    """Раз на добу — копія бази й архівів власнику в приват (clan_bot/offsite.py)."""
    try:
        from . import offsite
        from .config_runtime import DB_FILE, OWNER_ID

        offsite.send_daily_backup(bot, db, save_db, OWNER_ID, DB_FILE)
    except Exception as e:
        logger.warning("offsite backup: %s", e, exc_info=True)


def _cw_streak_backfill():
    from . import cw_streak

    try:
        if cw_streak.backfill(db):
            save_db(db)
    except Exception as e:  # noqa: BLE001
        logger.warning("cw_streak: заповнення: %s", e, exc_info=True)


def _rankings_cycle():
    """🌍 Рейтинги кланів (clan_bot/clan_rankings.py): знімок раз на добу, сусіди — щовівторка (після війни)
    і коли їх ще немає. Окремим потоком: сусіди — кілька десятків журналів гонок."""
    def run():
        from . import archive_store, clan_rankings
        from .clan_api import _api_get_json, api_request
        import time
        from datetime import datetime, timezone

        try:
            store = archive_store.rankings()
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            days = store.get("days") or []
            if not days or days[-1].get("d") != today:
                locs = [((c or {}).get("head") or {}).get("loc") for c in (db.get("clans") or {}).values()]
                clan_rankings.snapshot_job(lambda path, params: _api_get_json(path, params=params,
                                                                              log_context="rankings"),
                                           countries=[x["id"] for x in locs if x and x.get("id")])
                store = archive_store.rankings()
            peers = store.get("peers") or {}
            age = time.time() - int(peers.get("generated") or 0)
            if (age > 8 * 86400 or peers.get("v") != clan_rankings.PEERS_VERSION
                    or (datetime.now(timezone.utc).weekday() == 1 and age > 3 * 86400)):
                clans = {t: c for t, c in (db.get("clans") or {}).items() if c and not c.get("paused")}
                country = {}
                for t, c in clans.items():
                    loc = (c.get("head") or {}).get("loc") or {}
                    lid = int(loc.get("id") or 0)
                    country[t] = "ua" if not lid or lid == clan_rankings.UA_LOCATION else f"c{lid}"
                clan_rankings.peers_job(
                    lambda tag: (api_request("riverracelog", clan_tag=tag, params={"limit": 10}) or {}).get("items"),
                    list(clans), country_of=country)
        except Exception as e:  # noqa: BLE001
            logger.warning("рейтинги: %s", e, exc_info=True)

    threading.Thread(target=run, name="rankings", daemon=True).start()


def _season_wrapped_cycle():
    """🏆 Підсумок сезону (clan_bot/season_wrapped.py): щогодини — чи закінчився в когось сезон."""
    from . import season_wrapped

    try:
        season_wrapped.run_tick(bot, db, save_db, OWNER_ID, bot_name=_bot_username())
    except Exception as e:  # noqa: BLE001
        logger.warning("season_wrapped: %s", e, exc_info=True)


def _support_cycle():
    from . import support_cycle

    support_cycle.job()


def _setup_nudge():
    """Через добу після підключення — лідеру, що ще не налаштовано (clan_bot/setup_nudge.py)."""
    try:
        from . import setup_nudge
        from .clan_api import get_private_chat_ui_lang
        from .config_runtime import MINIAPP_URL
        from .setup_status import setup_status

        def markup(conf, lang):
            if not MINIAPP_URL:
                return None
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton(
                tr(lang, "⚙️ Відкрити Налаштування", "⚙️ Open Settings"),
                web_app=types.WebAppInfo(f"{MINIAPP_URL}/?tab=settings&chat_id={conf.get('main_chat_id')}")))
            return kb

        setup_nudge.run(db, save_db, bot, setup_status, get_private_chat_ui_lang, markup)
    except Exception as e:
        logger.warning("setup nudge: %s", e, exc_info=True)


def _heartbeat():
    from . import offsite

    offsite.write_heartbeat()


def time_based_jobs_tick():
    """
    Автонагадування КВ та захисту. Викликається кожні 30 секунд.

    Що робить:
    - Для кожного клану бере часовий пояс (timezone) і поточний локальний час.
    - Якщо поточний час збігається з однією з годин у cw_check_hours (напр. 19:00) —
      один раз на день відправляє в основний чат клану (main_chat_id) результат перевірки КВ:
      або «Усі відіграли», або список боржників з кнопкою «ТЕГНУТИ ГРАВЦІВ».
      Понеділок: до 13:00, якщо увімкнено день «Пн» (або дні не задані); після 13:00 — ніколи.
      Середа: лише з 13:00. Чт–Нд: за обраними днями та годинами.
      За бажанням (/setup) можна увімкнути автотег боржників одразу після цього повідомлення.
    - Аналогічно для авто-нагадування захисту (defense_days + defense_hours);
      за бажанням — автотег списку захисту після нагадування.

    Щоб працювало: у клану мають бути main_chat_id, auto_check_enabled=True
    та непорожній cw_check_hours (напр. ["19:00"]). Налаштування — /setup.

    Під час тренування авто-нагадування не шлються: якщо так каже currentriverrace,
    або за календарем (Пн 12:40+, Вт/Ср, Чт до 13:00 у timezone клану) — API часто помилково
    показує колоди під час трену.
    """
    try:
        now_utc = datetime.now(timezone.utc)
        today_str = now_utc.date().isoformat()
        clans = db.get("clans", {}) or {}
        fired_check = db.get("auto_check_fired") or {}
        fired_def = db.get("auto_defense_fired") or {}
        fired_snap = db.get("cw_end_snapshot_fired") or {}
        fired_meta = db.get("weekly_meta_fired") or {}
        meta_cache = {}   # картинка мети одна на мову за прохід, не на клан
        changed = False

        try:
            if run_personal_dm_reminders(now_utc, today_str):
                changed = True
        except Exception as e:
            logger.warning("personal_dm_reminders: %s", e)

        # Особистий тижневий підсумок (лише хто ввімкнув сам). Позначки й запис
        # бази — усередині, розсилка окремим потоком.
        try:
            weekly_digest.run_due(bot, db, save_db, now_utc)
        except Exception as e:
            logger.warning("weekly_digest: %s", e)
        # 🎯 «Твій сет на війну» — у середу, тим, хто ввімкнув тижневий підсумок (clan_bot/war_set_post.py).
        try:
            from . import war_set_post

            war_set_post.run_due(bot, db, save_db, now_utc)
        except Exception as e:
            logger.warning("war_set_post: %s", e)
        # ⚠️ «Нижня десятка КВ» — у середу о 14:00, особисто в приват останнім 10 за рейтингом (bottom_push.py).
        try:
            from . import bottom_push

            bottom_push.run_due(bot, db, save_db, now_utc)
        except Exception as e:
            logger.warning("bottom_push: %s", e)
        # 📢 Рекомендація каналу новин — кожна друга субота з 05.12.2026, 12:00 (channel_promo.py).
        try:
            from . import channel_promo

            channel_promo.run_due(bot, db, save_db, now_utc)
        except Exception as e:
            logger.warning("channel_promo: %s", e)
        # 🆕 «Що нового в боті» — неділя 19:00, у чат соруків (staff_news.py).
        try:
            from . import staff_news

            staff_news.run_due(bot, db, save_db, now_utc)
        except Exception as e:
            logger.warning("staff_news: %s", e)
        # 🗓 Щотижневий табель пропусків — понеділок 14:00, у чат соруків (weekly_misses_post.py).
        try:
            from . import weekly_misses_post

            weekly_misses_post.run_due(bot, db, save_db, now_utc)
        except Exception as e:
            logger.warning("weekly_misses_post: %s", e)

        from . import clan_pause

        for tag, conf in clans.items():
            if clan_pause.is_paused(conf):
                continue  # власник призупинив бота в цьому клані
            try:
                tz_id = conf.get("timezone", "Europe/Kyiv")
                tz = _get_timezone(tz_id)
                now_local = now_utc.astimezone(tz)
                hhmm = now_local.strftime("%H:%M")
                weekday = now_local.weekday()  # 0=Mon

                # Щотижневий пост мети КВ (середа 12:00 за часом клану).
                meta_key = f"{tag}|{today_str}|weekly_meta"
                if (conf.get("main_chat_id")
                        and weekly_meta.is_due(now_local, meta_key in fired_meta)
                        and setting_enabled(conf, weekly_meta.SETTING)):
                    # Позначка ДО надсилання: збій посеред відправки не має
                    # повторювати пост у чат кожні 30 секунд пів години.
                    fired_meta[meta_key] = True
                    changed = True
                    try:
                        if weekly_meta.post(bot, conf["main_chat_id"], conf.get("language") or "uk",
                                            _bot_username(), cache=meta_cache):
                            logger.info("weekly_meta: пост у клан %s", tag)
                    except Exception as e:
                        logger.warning("weekly_meta: клан %s — не надіслано: %s", tag, e)

                # Автознімок колод о 12:55 (5 хв до 13:00) — хто не відіграв 4/4 сьогодні
                if _cw_scheduler_should_run_end_snapshot(conf, now_local, tag):
                    snap_key = f"{tag}|{today_str}|cw_end_snap"
                    if snap_key not in fired_snap:
                        logger.info(
                            "cw_end_snapshot tick: clan=%s local=%s", tag, hhmm
                        )
                        capture_cw_end_of_day_decks(tag)
                        fired_snap[snap_key] = True
                        changed = True

                # Авто-перевірка КВ
                if conf.get("auto_check_enabled", True):
                    hours = _normalize_clock_slots(conf.get("cw_check_hours"))
                    cw_days = [d for d in (conf.get("cw_check_days") or []) if d in {0, 3, 4, 5, 6}]
                    # Хвилини від півночі (узгоджено з 13:00, без помилок рядкового порівняння "12:30" тощо).
                    mins = now_local.hour * 60 + now_local.minute
                    noon13 = 13 * 60

                    def _cw_auto_check_day_allowed():
                        """
                        Пн: лише до 12:40 (кінець КВ-тижня), якщо увімкнено або дні ще не задані.
                        Вт/Ср: тренування — ніколи.
                        Чт: лише з 13:00 (початок КВ-тижня).
                        Пт–Нд: цілий день, якщо день увімкнено.
                        """
                        if weekday == 0:   # Понеділок: лише до 12:40
                            mon_end = 12 * 60 + 40
                            if mins >= mon_end:
                                return False
                            return (0 in cw_days) or (not cw_days)
                        if weekday in (1, 2):  # Вівторок, Середа: тренування
                            return False
                        if weekday == 3:   # Четвер: лише з 13:00
                            return ((3 in cw_days) or (not cw_days)) and (mins >= noon13)
                        if weekday in (4, 5, 6):  # Пт–Нд: цілий день
                            return (weekday in cw_days) or (not cw_days)
                        return False

                    active_slot = (
                        _find_active_slot(hours, now_local) if _cw_auto_check_day_allowed() else None
                    )
                    if active_slot:
                        key = f"{tag}|{today_str}|check|{active_slot}"
                        from . import cw_finish

                        if key not in fired_check and cw_finish.quiet_now(db, normalize_tag(tag)):
                            # Клан уже фінішував (лодка 10 000) — до кінця тижня без тегів і списків.
                            fired_check[key] = True
                            changed = True
                            logger.info("auto_check: клан %s фінішував — слот %s пропущено", tag, active_slot)
                        if key not in fired_check:
                            logger.info(
                                "auto_check: спроба клан=%s слот=%s (час=%s) tz=%s",
                                tag, active_slot, hhmm, tz_id,
                            )
                            slot_done = _run_auto_check_for_clan(tag, conf)
                            if slot_done:
                                fired_check[key] = True
                                changed = True
                                logger.info(
                                    "auto_check: слот %s відпрацьовано клан=%s", active_slot, tag
                                )
                            else:
                                logger.warning(
                                    "auto_check: слот %s НЕ відпрацьовано клан=%s — повтор за 30с",
                                    active_slot, tag,
                                )

                # Авто-нагадування захисту
                if conf.get("auto_defense_enabled", True):
                    raw_def_days = conf.get("defense_days") or []
                    defense_days = []
                    for d in raw_def_days:
                        try:
                            iv = int(d)
                            if iv in {0, 1, 2}:  # тільки Пн, Вт, Ср
                                defense_days.append(iv)
                        except (TypeError, ValueError):
                            continue
                    defense_hours = _normalize_clock_slots(conf.get("defense_hours"))
                    def_mins = now_local.hour * 60 + now_local.minute

                    def _defense_day_time_allowed() -> bool:
                        """Пн: лише з 13:00; Ср: лише до 12:00; Вт: будь-яка година."""
                        if weekday not in defense_days:
                            return False
                        if weekday == 0:   # Понеділок — лише з 13:00
                            return def_mins >= 13 * 60
                        if weekday == 2:   # Середа — лише до 12:00
                            return def_mins < 12 * 60
                        return True        # Вівторок — без обмежень

                    active_def_slot = (
                        _find_active_slot(defense_hours, now_local) if _defense_day_time_allowed() else None
                    )
                    if active_def_slot:
                        key = f"{tag}|{today_str}|def|{active_def_slot}"
                        if key not in fired_def:
                            logger.info(
                                "auto_defense: спроба клан %s — слот %s (час %s) (%s, weekday=%s)",
                                tag, active_def_slot, hhmm, tz_id, weekday,
                            )
                            if _run_auto_defense_for_clan(tag, conf):
                                fired_def[key] = True
                                changed = True
            except Exception as e:
                logger.warning(
                    f"time_based_jobs_tick: клан {tag} пропущено через помилку (інші клани не блокуються): {e}",
                    exc_info=True,
                )

        # 📢 Мета тижня в канал новин (clan_bot/news_channel.py): середа 12:00 за Києвом, раз на тиждень.
        try:
            from . import news_channel

            news_channel.run_meta_tick(bot, db, save_db, OWNER_ID, now_utc)
            news_channel.run_news_tick(bot, db, save_db, OWNER_ID)
            from . import channel_rubrics       # 💎 рубрики з колодами: п'ятниця 18:00 — недооцінений сет

            channel_rubrics.run_tick(bot, db, save_db, OWNER_ID, now_utc)
            from . import season_cards          # 🔥 офіційний баланс і підсилені картки сезону (раз на 6 год)

            season_cards.run_tick(bot, db, save_db, OWNER_ID)
            from . import game_news             # 🎬 ролики YouTube і блог Supercell — чернеткою з перекладом
            game_news.run_tick(bot, db, save_db, OWNER_ID)
        except Exception as e:  # noqa: BLE001
            logger.warning("news_channel: тік: %s", e)
        # 📬 Запросити в приват тих, кому «Тиждень гравця» не дійшов (clan_bot/dm_invite.py).
        try:
            from . import dm_invite

            dm_invite.run_tick(bot, db, save_db, _bot_username(), now_utc)
        except Exception as e:  # noqa: BLE001 — запрошення не має ламати розклад кланів
            logger.warning("dm_invite: тік: %s", e)

        if changed:
            db["auto_check_fired"] = fired_check
            db["auto_defense_fired"] = fired_def
            db["cw_end_snapshot_fired"] = fired_snap
            db["weekly_meta_fired"] = fired_meta
            save_db(db)
    except Exception as e:
        logger.warning(f"time_based_jobs_tick: {e}", exc_info=True)

def _reception_auto_cycle():
    """🤖 Новачки в приймальні без тегу (clan_bot/reception_auto.py): через 10 хв і далі раз на 6 год — нагадати."""
    try:
        from . import reception_auto

        n = reception_auto.run_tick(bot, db, save_db)
        if n:
            logger.info("reception_auto: нагадали %s", n)
    except Exception as e:  # noqa: BLE001
        logger.warning("reception_auto: %s", e)


def _channel_stats_job():
    try:
        from . import channel_stats, news_channel
        from .config_runtime import bot
        from .templates_db import db

        channel_stats.record_members(bot, news_channel.channel(db))
    except Exception as e:  # noqa: BLE001
        logger.info("channel_stats: %s", e)


def _reception_clean_cycle():
    """🧹 Прийняті новачки, що досі в приймальні (clan_bot/reception_clean.py) — окремим потоком."""
    import threading

    def _work():
        try:
            from . import reception_clean
            from .config_runtime import bot
            from .templates_db import db, save_db

            n = reception_clean.run_cycle(bot, db, save_db)
            if n:
                logger.info("reception_clean: оброблено %s", n)
        except Exception as e:
            logger.warning("reception_clean: %s", e)

    threading.Thread(target=_work, name="reception_clean", daemon=True).start()


def _freebies_cycle():
    try:
        from . import freebies_bot

        freebies_bot.run_cycle_async()
    except Exception as e:
        logger.warning("freebies: %s", e)


# Скільки днів тримати позначки «це вже спрацювало». Двох тижнів вистачає з
# великим запасом: усі вони прив'язані до КОНКРЕТНОЇ дати в самому ключі.
FIRED_FLAGS_KEEP_DAYS = 14

# Ключі виглядають так: "GQ9VJUCU|2026-03-15|check|16:20". Дата всередині —
# саме тому старі записи мертві за побудовою: ключ на 15 березня більше ніколи
# не збереться, бо сьогодні інша дата.
FIRED_FLAG_SECTIONS = ("auto_check_fired", "auto_defense_fired",
                       "cw_end_snapshot_fired", "weekly_meta_fired",
                       "weekly_digest_fired")


def prune_fired_flags(keep_days=FIRED_FLAGS_KEEP_DAYS):
    """
    Викидає позначки спрацьованих перевірок, старші за keep_days.

    Це не історія, а робочий стан «сьогодні о 16:20 ми вже нагадували». Але
    ніхто його ніколи не прибирав, і в базі лежали записи піврічної давнини:
    78 КБ із 592, тобто кожне збереження бази тягало їх за собою.

    Повторного нагадування це спричинити не може: у ключі стоїть дата, і ключ
    за минулий день удруге не збереться. Саме тому чистити безпечно, а тримати
    — безглуздо.
    """
    from datetime import date, timedelta

    cutoff = (date.today() - timedelta(days=int(keep_days))).isoformat()
    removed = 0
    for section in FIRED_FLAG_SECTIONS:
        store = db.get(section)
        if not isinstance(store, dict):
            continue
        for key in list(store):
            parts = str(key).split("|")
            if len(parts) < 2:
                continue
            day = parts[1]
            # Чіпаємо лише те, що впевнено розпізнали як дату. Ключ незвичної
            # форми лишаємо: краще зайвий запис, ніж загублений стан.
            if len(day) == 10 and day[4] == "-" and day[7] == "-" and day < cutoff:
                store.pop(key, None)
                removed += 1
    if removed:
        save_db(db)
        logger.info("prune_fired_flags: прибрано %s застарілих позначок", removed)
    return removed


def clan_sleep_cycle():
    """💤 Сплячі клани: попередження через 30 днів тиші, ще через 7 — авто-пауза (clan_bot/clan_sleep.py)."""
    from . import clan_sleep
    from .config_runtime import OWNER_ID as _owner

    try:
        clan_sleep.run(bot, db, save_db, _owner)
    except Exception as e:  # noqa: BLE001
        logger.warning("clan_sleep: %s", e)


def attach_known_telegram_ids():
    """
    Дописати `telegram_user_id` там, де він У НАС УЖЕ Є, але не проставлений.

    Прив'язка буває двох сортів. Надійна — reply на повідомлення гравця плюс
    `/link #TAG`: там бот бачить живий обʼєкт користувача й зберігає id. Крихка —
    `/link #TAG @юзернейм`: там лише рядок тексту, id немає.

    Різниця не косметична: `/all` і нагадування в приват працюють ВИКЛЮЧНО по
    id, а @юзернейм людина може змінити будь-коли, і знайти її після цього
    неможливо — Bot API не вміє шукати за @юзернеймом (перевірено).

    Водночас бот роками складає `users_cache` (@юзернейм → id) з кожного
    повідомлення, яке бачить. Тобто id половини «крихких» у нас лежить поруч —
    просто ніхто ніколи не зіставив одне з одним. На бойовій базі це 35 із 51.

    Окремою задачею, бо наявний бекфіл спрацьовує лише в мить, коли людина
    пише. Хто написав ДО того, як його прив'язали, лишався крихким назавжди.
    """
    from .clan_api import normalize_tag

    cache = {str(k).strip().lstrip("@").lower(): v
             for k, v in (db.get("users_cache") or {}).items()}
    if not cache:
        return 0
    fixed = 0
    for tag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan") or p.get("telegram_user_id"):
            continue
        uname = str(p.get("tg") or "").strip().lstrip("@").lower()
        if not uname:
            continue
        uid = cache.get(uname)
        try:
            uid = int(uid) if uid is not None else None
        except (TypeError, ValueError):
            uid = None
        if not uid:
            continue
        p["telegram_user_id"] = uid
        fixed += 1
        logger.info("attach_known_telegram_ids: #%s (%s) → id %s",
                    normalize_tag(tag), p.get("name") or "?", uid)
    # Решту — питаємо Telegram напряму (MTProto, 24.11.2026; без ключів нічого не робить). Порцією: пошуки
    # обмежені, а за 6 год до наступного проходу нових крихких набереться небагато.
    from . import tg_resolve

    if tg_resolve.enabled():
        asked = 0
        for tag, p in (db.get("players") or {}).items():
            if asked >= RESOLVE_BATCH:
                break
            if not p or not p.get("in_clan") or p.get("telegram_user_id"):
                continue
            uname = str(p.get("tg") or "").strip().lstrip("@").lower()
            if not uname:
                continue
            asked += 1
            uid = tg_resolve.resolve(uname)
            if isinstance(uid, int):
                p["telegram_user_id"] = uid
                tg_resolve.remember(db, uname, uid)
                fixed += 1
                logger.info("attach_known_telegram_ids: #%s (%s) → id %s через Telegram",
                            normalize_tag(tag), p.get("name") or "?", uid)
    if fixed:
        save_db(db)
        logger.info("attach_known_telegram_ids: полагоджено %s прив'язок", fixed)
    return fixed


RESOLVE_BATCH = 30


def refresh_clan_heads():
    """
    Оновити емблему й кубки війни всіх кланів — раз на пів години.

    Ці два числа малюються на екрані вибору клану, і доти їх питав сам
    застосунок: шість кланів послідовно = 3 секунди при кожному відкритті, бо
    кеш API живе 5 хвилин, а застосунок відкривають раз на годину. Тепер їх
    складає сюди бот, а застосунок бере готове.

    Окремою задачею, а не «доїде разом із чимось»: бот майже не звертається до
    `clans/<тег>` у фоні — двохвилинна синхронізація питає склад, а не сам клан.
    Покластись на випадковий виклик означало б, що в частини кланів емблема не
    з'явиться ніколи, і саме в них екран лишиться повільним.

    Пів години — бо емблему міняють раз на роки, а кубки раз на тиждень. Шість
    запитів на пів години не видно ні в лозі, ні в квоті.
    """
    from .clan_api import clan_info_request, normalize_tag

    done = 0
    for tag in list((db.get("clans") or {})):
        norm = normalize_tag(tag)
        if not norm:
            continue
        try:
            # Сам виклик і кладе результат у конфіг (_remember_clan_head) —
            # у пам'ять. Наше тут лише зберегти все одним записом наприкінці.
            if clan_info_request(norm):
                done += 1
        except Exception as e:
            logger.debug("refresh_clan_heads %s: %s", norm, e)
    if done:
        save_db(db)
    logger.debug("refresh_clan_heads: оновлено %s з %s", done, len(db.get("clans") or {}))


def scheduler_loop():
    schedule.clear()  # запобігаємо дублюванню задач при перезапуску потоку
    schedule.every(SYNC_INTERVAL_MINUTES).minutes.do(sync_all_clans)
    schedule.every(30).minutes.do(check_cw_start_and_notify)
    schedule.every(4).hours.do(check_cw_stats_stale_reminders)
    schedule.every(CLASH_API_HEALTHCHECK_MINUTES).minutes.do(run_scheduled_healthcheck)
    schedule.every(30).minutes.do(refresh_clan_heads)
    # Дешево (лише памʼять), але корисно: нові крихкі прив'язки зʼявляються
    # щоразу, коли сорук лінкує через @юзернейм, а кеш увесь час росте.
    schedule.every(6).hours.do(attach_known_telegram_ids)
    schedule.every(3).hours.do(clan_sleep_cycle)
    schedule.every(12).hours.do(prune_fired_flags)
    # Рейтинг гравців для застосунку: перевірка раз на 20 хв, а перераховує лише
    # застарілі (старші за 3 год). Сам прохід — окремий потік, ~хвилина на всі клани.
    schedule.every(20).minutes.do(rating_refresh_job)
    # Історія гравців для профілю: знімок раз на добу, з 03:00 UTC. Щогодинний
    # запуск лише добирає тих, кого сьогодні ще не зняли (перезапуск, API мовчало).
    schedule.every(1).hours.do(player_history_job)
    # Хто почав підключати клан і кинув — власнику раз на годину (connect_wizard).
    schedule.every(1).hours.do(_report_abandoned_connects)
    # Кошик кланів: старше 7 днів — прибрати назавжди.
    schedule.every(1).hours.do(_purge_clan_trash)
    # Копія поза сервер (щодня після 04:00 UTC) і пульс для зовнішнього монітора.
    schedule.every(1).hours.do(_offsite_backup)
    schedule.every(1).minutes.do(_heartbeat)
    # 🎁 Халява з магазину: раз на 10 хв проходимо джерела (clan_bot/freebies.py), окремим потоком.
    schedule.every(10).minutes.do(_freebies_cycle)
    schedule.every(30).minutes.do(_reception_clean_cycle)
    # 📈 Підписники каналу — раз на добу (повтори в межах дня нічого не питають), clan_bot/channel_stats.py.
    schedule.every(1).hours.do(_channel_stats_job)
    schedule.every(1).minutes.do(_reception_auto_cycle)
    schedule.every(1).hours.do(_setup_nudge)
    # Цикл 4 тижні: м'яке «підтримайте автора» соруку на 3-му тижні й звіт власнику
    # (clan_bot/support_cycle.py). Бот безкоштовний — це прохання, а не вимога.
    schedule.every(1).hours.do(_support_cycle)
    # 🌍 Рейтинги кланів: щогодини перевіряємо, чи є сьогоднішній знімок (сам запит — раз на добу).
    schedule.every(1).hours.do(_rankings_cycle)
    schedule.every(1).hours.do(_season_wrapped_cycle)
    _rank_t = threading.Timer(240, _rankings_cycle)
    _rank_t.daemon = True
    _rank_t.start()
    _heartbeat()
    # І раз через 5 хв після старту: щогодинна задача вперше спрацьовує лише
    # через годину, а кожен деплой перезапускає бота — у день частих деплоїв
    # знімок не робився б узагалі. П'ять хвилин — щоб не збігтись зі стартовою
    # синхронізацією кланів.
    # daemon — інакше таймер тримав би процес живим при зупинці служби.
    # Сторінки telegra.ph: кожен деплой перезапускає бота — за хвилину після старту оновлюємо ті,
    # чий текст у longread.py змінився (clan_bot/telegraph.py → publish_many).
    from .handlers_commands import telegraph_autopublish

    _tgph = threading.Timer(60, telegraph_autopublish)
    _tgph.daemon = True
    _tgph.start()
    # 🔥 Вогник (clan_bot/cw_streak.py): тим, кого ще немає, — з архіву й минулих днів тижня. Інакше
    # до найближчого кінця бойового дня в усіх стояв би нуль. Повторний запуск нічого не міняє.
    _fire = threading.Timer(120, _cw_streak_backfill)
    _fire.daemon = True
    _fire.start()
    # І щогодини: гравець, що вступив після старту, інакше лишався б без вогника до кінця бойового дня.
    schedule.every(1).hours.do(_cw_streak_backfill)
    _first_history = threading.Timer(300, player_history_job)
    _first_history.daemon = True
    _first_history.start()
    # Колоди КВ. Час у UTC — сервер живе в ньому; 01:30 UTC це 04:30 за Києвом,
    # тобто найтихіша година. Прохід топ-50 триває ~11 хвилин, тому обидві
    # задачі лише СТАРТУЮТЬ окремий потік і одразу повертаються: інакше на цей
    # час зупинилась би вся решта планувальника, включно з синхронізацією.
    schedule.every().day.at(DECK_META_WORLD_AT).do(nightly_job)
    schedule.every().day.at(DECK_META_OWN_AT).do(own_refresh_job)
    # Головний таймер для авто-перевірки КВ та авто-нагадування захисту:
    # перевіряємо кожні TIME_BASED_JOBS_INTERVAL_SEC, щоб не пропустити потрібну хвилину.
    schedule.every(TIME_BASED_JOBS_INTERVAL_SEC).seconds.do(time_based_jobs_tick)
    logger.info(
        "Scheduler loop started (auto CW/defense every %ss, sync every %s min)",
        TIME_BASED_JOBS_INTERVAL_SEC,
        SYNC_INTERVAL_MINUTES,
    )
    while True:
        try:
            schedule.run_pending()
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as e:
            logger.error("Scheduler run_pending error: %s", e, exc_info=True)
        try:
            time.sleep(SCHEDULER_CHECK_INTERVAL)
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception:
            pass
