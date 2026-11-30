"""
Аналітика сезонів КВ, del_analytics, графіки, RoyaleAPI fallback.
"""

import os
import unicodedata
import warnings
from typing import Dict, List, Optional

from .river_race import *
from .river_race import _rr_clan_obj
from .chart_table import (
    CHART_TABLE_BG,
    chart_table_layout,
    chart_table_layout_2col,
    paginate_rows,
    style_matplotlib_table,
)
from .display_names import normalize_player_display_name
from .config_runtime import (
    ANALYTICS_3DAY_MAX_DECKS_WEEK,
    ANALYTICS_3DAY_MAX_FRAC_GT12,
    ANALYTICS_3DAY_MEDIAN_MAX_DECKS,
    ANALYTICS_3DAY_MIN_ACTIVE_PLAYERS,
    ANALYTICS_3DAY_MIN_FRAC_GE12,
    ANALYTICS_3DAY_SOFT_MAX_FRAC_GT12,
    ANALYTICS_3DAY_SOFT_MIN_FRAC_GE10,
    ANALYTICS_3DAY_SOFT_MIN_FRAC_GE12,
    ANALYTICS_3DAY_STRONG_MAX_FRAC_GT12,
    ANALYTICS_3DAY_STRONG_MIN_FRAC_GE12,
    AUTO_CW_BEER_MIN_BATTLE_DAY,
    MAX_WEEKS_IN_SEASON,
)
from .i18n import tr
from .plotting import plt  # matplotlib лише для тих, хто малює

WAR_HISTORY_MAX_WEEKS = 6
WAR_HISTORY_CLAN_LOG_LIMIT = 25
# Стеля слави за одну колоду в КВ — понад це в грі отримати неможливо.
ANALYTICS_MAX_FAME_PER_DECK = 225
# Максимум колод на гравця за тиждень гонки: 4 бойові дні × 4 колоди.
ANALYTICS_MAX_PLAYER_WEEK_DECKS = 16


def _analytics_min_decks_for_fame(fame: float) -> int:
    """
    Скільки щонайменше колод треба, щоб набрати таку славу за тиждень:
    ceil(fame / 225) — межа, нижче якої опуститись неможливо. Запобіжник на випадок,
    коли API віддає славу без колод; на здорових даних не спрацьовує.
    """
    if fame <= 0:
        return 0
    return min(
        ANALYTICS_MAX_PLAYER_WEEK_DECKS,
        -(-int(fame) // ANALYTICS_MAX_FAME_PER_DECK),
    )


# 19.10.2026 (власник): синтетичний «4-й день» вимкнено — він дописував гравцям славу, якої вони не набивали
# (Bil11: «Сума» 6083 замість 5250, «За тижд.» 3042 замість 2625). Тепер у тижні з раннім фінішем лише відкидаємо
# колоди 4-го дня без слави (clan_bot/early_finish.py), а сума — справжня. Повернути — True.
ANALYTICS_SYNTHETIC_DAY4 = False


def _analytics_synthetic_day4_deltas(fame: float, decks: int):
    """
    Дельти для «4-го дня» = середнє за три попередні: Δfame = min(cap, fame/3),
    Δdecks пропорційно обмежено 4 (макс. колод за день у звичайній гонці).
    """
    if not ANALYTICS_SYNTHETIC_DAY4 or fame <= 0 or decks <= 0:
        return 0.0, 0
    cap = float(ANALYTICS_SYNTHETIC_DAY4_MAX_FAME)
    daily_f = fame / 3.0
    daily_d = decks / 3.0
    fame_add = min(cap, daily_f)
    if daily_f <= 0:
        return 0.0, 0
    scale = fame_add / daily_f
    decks_add = min(4.0, daily_d * scale)
    di = int(round(decks_add))
    if di < 1 and decks_add > 0:
        di = 1
    return float(fame_add), di


def _median_decks(dus):
    if not dus:
        return 0.0
    s = sorted(int(d) for d in dus)
    n = len(s)
    m = n // 2
    if n % 2:
        return float(s[m])
    return (s[m - 1] + s[m]) / 2.0


def _three_day_finish_deck_pattern_detail(dus_raw: list, day_1based: int | None) -> dict:
    """
    Повний розбір евристики «~3 бойові дні» (аналітика, /check, авто-КВ).
    """
    dus = [int(d) for d in dus_raw if int(d) > 0]
    n = len(dus)
    base = {"n_active": n, "decks_used": list(dus)}
    if n < ANALYTICS_3DAY_MIN_ACTIVE_PLAYERS:
        return {**base, "valid": False, "reject": "min_active", "pattern_ok": False}
    mx = max(dus)
    if mx > ANALYTICS_3DAY_MAX_DECKS_WEEK:
        return {**base, "valid": False, "reject": "max_deck_week", "max_deck": mx, "pattern_ok": False}

    med = _median_decks(dus)
    ge12 = sum(1 for d in dus if d >= 12)
    ge10 = sum(1 for d in dus if d >= 10)
    gt12 = sum(1 for d in dus if d > 12)
    ratio = ge12 / float(n)
    frac_gt12 = gt12 / float(n)
    frac_ge10 = ge10 / float(n)
    cap_m = float(ANALYTICS_3DAY_MEDIAN_MAX_DECKS)

    strong = (
        ratio >= ANALYTICS_3DAY_STRONG_MIN_FRAC_GE12
        and frac_gt12 <= ANALYTICS_3DAY_STRONG_MAX_FRAC_GT12
    )
    standard = ratio >= ANALYTICS_3DAY_MIN_FRAC_GE12 and med <= cap_m + 1e-9
    soft = (
        med <= cap_m + 1e-9
        and ratio >= ANALYTICS_3DAY_SOFT_MIN_FRAC_GE12
        and frac_ge10 >= ANALYTICS_3DAY_SOFT_MIN_FRAC_GE10
        and frac_gt12 <= ANALYTICS_3DAY_SOFT_MAX_FRAC_GT12
    )

    frac_gt12_blocked = frac_gt12 > ANALYTICS_3DAY_MAX_FRAC_GT12
    layer_any = standard or soft or strong

    if day_1based is None:
        pattern_ok = bool(not frac_gt12_blocked and layer_any)
        live_gate = "riverracelog"
    elif frac_gt12_blocked:
        pattern_ok = False
        live_gate = "frac_gt12"
    elif strong and int(day_1based) >= 3:
        pattern_ok = True
        live_gate = "strong+day>=3"
    elif (standard or soft) and int(day_1based) >= 4:
        pattern_ok = True
        live_gate = "standard|soft+day>=4"
    else:
        pattern_ok = False
        live_gate = "day_too_early_or_no_layer"

    return {
        **base,
        "valid": True,
        "median": med,
        "frac_ge12": ratio,
        "count_ge12": ge12,
        "frac_ge10": frac_ge10,
        "frac_gt12": frac_gt12,
        "strong": strong,
        "standard": standard,
        "soft": soft,
        "frac_gt12_blocked": frac_gt12_blocked,
        "layer_any": layer_any,
        "pattern_ok": pattern_ok,
        "live_gate": live_gate,
        "day_1based": day_1based,
    }


def _three_day_finish_deck_pattern_ok(dus: list, day_1based: int | None):
    """
    Чи схожий розподіл колод на «тиждень без масового 4-го бойового дня».
    Повертає (ok, ratio_ge12, count_ge12, n) для логів.
    """
    det = _three_day_finish_deck_pattern_detail(dus, day_1based)
    n = int(det.get("n_active") or 0)
    if not det.get("valid"):
        return False, 0.0, 0, n
    ratio = float(det.get("frac_ge12") or 0)
    ge12 = int(det.get("count_ge12") or 0)
    return bool(det.get("pattern_ok")), ratio, ge12, n


def cw_auto_check_finished_by_three_days_candidate(
    roster_decks_used: list,
    total_decks_today: int,
    day_1based: int,
    is_training_api: bool,
    is_colosseum_week: bool,
) -> tuple[bool, str]:
    """
    Кандидат для «пиво за 3 дні» (авто-/check): та сама евристика колод, що й аналітика,
    плюс сума decksUsedToday по складу в гонці == 0 (сьогодні ніхто не грав колоди).
    Мінімальний бойовий день — AUTO_CW_BEER_MIN_BATTLE_DAY (щоб не спрацьовувати занадто рано).
    """
    det = _three_day_finish_deck_pattern_detail(roster_decks_used, day_1based=int(day_1based or 0))
    if not det.get("valid"):
        return False, det.get("reject") or "invalid"
    if not det.get("pattern_ok"):
        return False, f"deck_pattern:{det.get('live_gate')}"
    if is_training_api:
        return False, "training_api"
    if is_colosseum_week:
        return False, "colosseum"
    if int(day_1based or 0) < int(AUTO_CW_BEER_MIN_BATTLE_DAY):
        return False, f"day<{AUTO_CW_BEER_MIN_BATTLE_DAY}"
    if int(total_decks_today or 0) != 0:
        return False, "decks_today_sum>0"
    return True, "ok"


def cw_clan_finished_race_now(clan_tag) -> bool:
    """Клан уже фінішував поточну гонку (19.10.2026): після фінішу колоди славу не дають — боржників немає."""
    from . import early_finish

    try:
        return early_finish.race_finished(api_request("currentriverrace", clan_tag=clan_tag) or {}, clan_tag)
    except Exception:  # noqa: BLE001
        return False


def _riverracelog_week_looks_like_3day_finish(week_stats: dict) -> bool:
    """
    Завершений тиждень у riverracelog: патерн короткого тижня (медіана + частки + м’який шар).
    """
    rows = []
    for k, v in week_stats.items():
        if k.startswith("_"):
            continue
        if not isinstance(v, dict):
            continue
        f = float(v.get("fame", 0) or 0)
        d = int(v.get("decks", 0) or 0)
        if f <= 0 and d <= 0:
            continue
        rows.append((f, d))
    if len(rows) < ANALYTICS_3DAY_MIN_ACTIVE_PLAYERS:
        return False
    dus = [d for _, d in rows]
    ok, _, _, _ = _three_day_finish_deck_pattern_ok(dus, day_1based=None)
    return ok


def _analytics_maybe_apply_3day_synthetic_to_log_week(week_stats: dict) -> None:
    if not _riverracelog_week_looks_like_3day_finish(week_stats):
        return
    for k, v in list(week_stats.items()):
        if k.startswith("_") or not isinstance(v, dict):
            continue
        fame = float(v.get("fame", 0) or 0)
        decks = int(v.get("decks", 0) or 0)
        if fame <= 0:
            continue
        d_eff = max(decks, 1)
        df, dd = _analytics_synthetic_day4_deltas(fame, d_eff)
        if df <= 0:
            continue
        v["fame"] = fame + df
        v["decks"] = d_eff + dd


def _week_entry_fame(val):
    if isinstance(val, dict):
        return float(val.get("fame", 0) or 0)
    try:
        return float(val or 0)
    except (TypeError, ValueError):
        return 0.0


def adjust_player_fame_decks_for_del_analytics_3day(fame: float, decks: int):
    """Після перевірки cw_finished_by_3_days_for_analytics: повертає (fame', decks') з синтетичним 4-м днем."""
    d0 = max(int(decks or 0), 1)
    f0 = float(fame or 0)
    if f0 <= 0:
        return f0, d0
    df, dd = _analytics_synthetic_day4_deltas(f0, d0)
    return f0 + df, d0 + dd


def _cw_finished_by_3_days_for_analytics(clan_t: str):
    """
    Детектор «тиждень з раннім фінішем гонки (умовно після ~3 бойових днів)» для звичайної гонки.

    Не колізей; серед активних (decks>0) висока частка з >=12 колод (3 повні дні по 4),
    мало гравців з decks>12; бойовий день >=4 (м’якший поріг) або >=3 (жорсткіший).
    Потрібно, бо riverracelog може ще не містити завершений тиждень, а /del_analytics вже має рахуватися.
    """
    try:
        from . import early_finish

        if early_finish.live_early(clan_t):          # денні знімки: після 4-го дня слава та сама — фінішували
            return True, 1.0, 0, 0
        race_data = api_request("currentriverrace", clan_tag=clan_t)
        if not race_data or not isinstance(race_data, dict):
            return False, 0.0, 0, 0
        try:
            from .sync_cw import _cw_race_day_effective_from_race_data, _cw_race_is_colosseum_week

            day_1based = int(_cw_race_day_effective_from_race_data(race_data, clan_tag=clan_t) or 1)
            if _cw_race_is_colosseum_week(race_data):
                return False, 0.0, 0, 0
        except Exception:
            day_1based = 1

        focus_norm = normalize_tag(clan_t)
        for c in race_data.get("clans", []) or []:
            view = RiverRaceClanStandingView.from_api_entry(c)
            if not view or view.tag != focus_norm:
                continue
            parts = river_race_participants_dedupe_by_tag(view.participants or [])
            active = [p for p in parts if p.tag and int(p.decks_used or 0) > 0]
            active_count = len(active)
            dus = [int(p.decks_used or 0) for p in active]
            ok, ratio, played_three_days_count, n = _three_day_finish_deck_pattern_ok(
                dus, day_1based=day_1based
            )
            if not ok:
                return False, ratio, played_three_days_count, n
            return True, ratio, played_three_days_count, n
        return False, 0.0, 0, 0
    except Exception:
        return False, 0.0, 0, 0


def cw_finished_by_3_days_for_analytics(clan_t: str):
    """Публічний хелпер для зовнішніх команд (щоб можна було викликати без підкреслення)."""
    return _cw_finished_by_3_days_for_analytics(clan_t)


def _build_current_week_fame_decks_from_api(clan_t: str):
    """
    Поточний тиждень з currentriverrace: tag -> {"fame", "decks"} (сирі значення).
    Для ланцюжка до 5 тижнів, коли riverracelog ще без завершеного запису.
    Аналітика: сума fame / сума decks — фактичні колоди з API (1–16), без масштабування на 16.
    """
    try:
        race_data = api_request("currentriverrace", clan_tag=clan_t)
        if not race_data or not isinstance(race_data, dict):
            return {}
        focus_norm = normalize_tag(clan_t)
        for c in race_data.get("clans", []) or []:
            view = RiverRaceClanStandingView.from_api_entry(c)
            if not view or view.tag != focus_norm:
                continue
            stats = {}
            for p in view.participants or []:
                tag = p.tag
                if not tag:
                    continue
                decks_used = int(p.decks_used or 0)
                fame = float(p.fame or 0)
                if fame <= 0:
                    continue
                stats[tag] = {
                    "fame": fame,
                    "decks": max(decks_used, 1),
                }
            return stats
        return {}
    except Exception:
        return {}

def is_short_week(participants_list):
    if not participants_list: return False
    max_fame = max([p['fame'] for p in participants_list])
    return 0 < max_fame < SHORT_WEEK_MAX_FAME

def calculate_adjusted_score(score, is_short):
    if score <= 0 or not is_short:
        return float(score)
    adjusted = score * ADJUSTED_SCORE_MULTIPLIER
    return min(adjusted, THEORETICAL_MAX_FAME_4_DAYS)


# --- АНАЛІТИКА З ДВОМА ПОКАЗНИКАМИ: ANALYTICS ТА PAYOUT ---
def _build_del_analytics_weeks_stats_and_meta(clan_t: str):
    """
    Останні до MAX_WEEKS_IN_SEASON тижнів з riverracelog + опційно «живий» тиждень з currentriverrace.
    Повертає (weeks_stats, week_metas); week_metas[i] відповідає weeks_stats[i] (новіші перші).
    Якщо riverracelog не отримано — (None, None) (треба fallback RoyaleAPI).
    Якщо лог порожній / немає релевантних тижнів — ([], []).
    """
    clan_t = normalize_tag(clan_t)
    log_data = api_request("riverracelog", clan_tag=clan_t)
    if not log_data:
        return None, None

    items = log_data.get("items", []) or []
    if not items:
        return [], []

    weeks_stats = []
    week_metas = []
    for race in items:
        clan_standing = None
        for c in race.get("standings", []) or []:
            clan_obj = _rr_clan_obj(c)
            c_tag = normalize_tag(clan_obj.get("tag", ""))
            if c_tag == clan_t:
                clan_standing = c
                break
        if not clan_standing:
            continue
        clan_obj = _rr_clan_obj(clan_standing)
        week_stats = {}
        for p in clan_obj.get("participants", []) or []:
            player_tag = normalize_tag(p.get("tag", ""))
            fame = float(p.get("fame", 0) or 0)
            decks = int(p.get("decksUsed", 0) or 0)
            if player_tag:
                week_stats[player_tag] = {"fame": fame, "decks": decks}
        if week_stats:
            from . import early_finish

            if early_finish.adjust_log_week(clan_t, race, week_stats):
                # Фінішували раніше 4-го дня: колоди — «зі славою», далі синтетичний 4-й день, як для «пива за 3 дні».
                for v in week_stats.values():
                    if isinstance(v, dict) and v.get("fame"):
                        v["fame"], v["decks"] = adjust_player_fame_decks_for_del_analytics_3day(v["fame"], v["decks"])
            else:
                _analytics_maybe_apply_3day_synthetic_to_log_week(week_stats)
            weeks_stats.append(week_stats)
            try:
                sec_idx = int(race.get("sectionIndex", 0) or 0)
            except (TypeError, ValueError):
                sec_idx = 0
            week_metas.append(
                {
                    "season_id": river_race_season_id_key(race.get("seasonId")),
                    "section_index": sec_idx,
                }
            )
        if len(weeks_stats) >= MAX_WEEKS_IN_SEASON:
            break

    if not weeks_stats:
        return [], []

    clan_finished_by_3_days, ratio, played_three_days_count, active_count = _cw_finished_by_3_days_for_analytics(clan_t)
    if clan_finished_by_3_days and len(weeks_stats) < MAX_WEEKS_IN_SEASON:
        current_week_stats = _build_current_week_fame_decks_from_api(clan_t)
        if current_week_stats:
            race_data = api_request("currentriverrace", clan_tag=clan_t) or {}
            sid = river_race_season_id_key(race_data.get("seasonId")) if race_data else None
            try:
                sec_idx = int(race_data.get("sectionIndex", 0) or 0)
            except (TypeError, ValueError):
                sec_idx = 0
            logger.info(
                f"[ANALYTICS_FINISH_BY_3] clan={clan_t} ratio={ratio:.3f} "
                f"played_three_days_count={played_three_days_count} active_count={active_count} "
                f"insert_current_week_raw_fame_decks"
            )
            weeks_stats.insert(0, current_week_stats)
            week_metas.insert(0, {"season_id": sid, "section_index": sec_idx})
            weeks_stats = weeks_stats[:MAX_WEEKS_IN_SEASON]
            week_metas = week_metas[:MAX_WEEKS_IN_SEASON]
            from . import early_finish

            _day3 = early_finish.live_day3(clan_t)
            for _ptag, pdata in weeks_stats[0].items():
                if not isinstance(pdata, dict):
                    continue
                f0 = float(pdata.get("fame", 0) or 0)
                d0 = int(pdata.get("decks", 0) or 0)
                if f0 > 0 and early_finish.live_early(clan_t):
                    f0, d0 = early_finish.effective(f0, d0, _day3.get(normalize_tag(_ptag)))
                if f0 <= 0:
                    continue
                d_eff = max(d0, 1)
                df, dd = _analytics_synthetic_day4_deltas(f0, d_eff)
                if df > 0:
                    pdata["fame"] = f0 + df
                    pdata["decks"] = d_eff + dd

    return weeks_stats, week_metas


def format_del_analytics_period_caption_line(lang, period_meta):
    """Рядок для підпису під картинкою /del_analytics та /del_analytics_curr (HTML)."""
    if not period_meta:
        return ""
    src = period_meta.get("source")
    metas = period_meta.get("week_metas") or []
    if src == "royaleapi":
        return tr(
            lang,
            "📅 <b>Період:</b> до 5 останніх тижнів КВ за даними RoyaleAPI (офіційний riverracelog недоступний).",
            "📅 <b>Period:</b> up to 5 CW weeks from RoyaleAPI data (official river race log unavailable).",
        )
    if src != "riverracelog" or not metas:
        return ""
    parts = []
    for m in metas:
        sid = m.get("season_id")
        sec = int(m.get("section_index", 0) or 0)
        wk = sec + 1
        sid_s = str(sid) if sid is not None else "?"
        parts.append(f"{sid_s}·{wk}")
    chain = " → ".join(parts)
    return tr(
        lang,
        f"📅 <b>Період:</b> {len(metas)} тижнів гонки (новіші → старіші) — "
        f"<code>{chain}</code>",
        f"📅 <b>Period:</b> {len(metas)} race weeks (newest → oldest) — "
        f"<code>{chain}</code>",
    )


def get_historical_score_data(clan_tag=None, max_rows=60):
    """
    Збирає дані за ОСТАННІ 5 КВ (тижнів) з логу клану (офіційний API).
    Якщо riverracelog недоступний (403 тощо) — fallback: історія КВ з RoyaleAPI по гравцях з БД для цього клану.

    max_rows: скільки рядків повернути після сортування (None = усі, для /del_analytics_curr).

    Повертає кортеж (results, period_meta):
    - results: список словників гравців (як раніше);
    - period_meta: {"source": "riverracelog"|"royaleapi"|"empty", "week_metas": [...]} для підпису періоду.
    """
    clan_t = clan_tag or CLAN_TAG
    empty_meta = {"source": "empty", "week_metas": []}
    royale_meta = {"source": "royaleapi", "week_metas": []}

    weeks_stats, week_metas = _build_del_analytics_weeks_stats_and_meta(clan_t)
    if weeks_stats is None:
        res = _get_historical_score_data_royaleapi(clan_t, max_rows=max_rows)
        return res, royale_meta

    if not weeks_stats:
        return [], empty_meta

    weeks_count = len(weeks_stats)
    period_meta = {"source": "riverracelog", "week_metas": list(week_metas)}

    # 2) Будуємо історію по гравцях для цих тижнів (незаповнені тижні = 0)
    player_fame = defaultdict(lambda: [0.0] * weeks_count)
    player_decks = defaultdict(lambda: [0] * weeks_count)
    for week_index, week in enumerate(weeks_stats):
        for tag, pdata in week.items():
            fam = float(pdata.get("fame", 0) if isinstance(pdata, dict) else pdata or 0)
            d = int(pdata.get("decks", 0) if isinstance(pdata, dict) else 0)
            player_fame[tag][week_index] = fam
            player_decks[tag][week_index] = d

    results = []
    # Кому таки треба гра (немає імені чи мастерства в базі — вийшли з клану) — паралельно, наперед (24.11.2026).
    _need = [t for t in set(player_fame.keys()) | set(player_decks.keys())
             if not (db["players"].get(t) or {}).get("name")
             or int((db["players"].get(t) or {}).get("collection_level") or 0) <= 0]
    if _need:
        try:
            from .clan_api import prefetch_players

            prefetch_players(_need)
        except Exception:  # noqa: BLE001 — не вийшло наперед — цикл спитає сам, як доти
            pass
    for tag in set(player_fame.keys()) | set(player_decks.keys()):
        scores_f = player_fame[tag]
        scores_d = player_decks[tag]
        # Беремо базову інформацію про гравця з локальної БД.
        # Не фільтруємо за поточним clan_tag/in_clan, щоб гравці,
        # які вже вийшли з клану, але грали за нього в цих 5 КВ, залишались у рейтингу.
        p_info = db["players"].get(tag, {})
        p_name = p_info.get("name")  # може бути None

        level = resolve_player_level_for_analytics(tag, p_db=p_info)
        need_api = (not p_name) or (level <= 0)
        if need_api:
            try:
                p_api = player_api_request(tag)
                if p_api:
                    if not p_name:
                        p_name = p_api.get("name") or None
                    level = get_player_collection_level(tag, p_db=p_info, player_data=p_api)
            except Exception:
                pass

        # Якщо після всього ім'я так і не знайшли — показуємо тег.
        if not p_name:
            p_name = tag

        total_sum = 0.0
        # Раніше тиждень зі славою, але без колод, ішов у знаменник як max(d, 1) = 1
        # колода, і середнє гравця вистрілювало в тисячі замість ~180. Понад 225 слави
        # за колоду не дають, тож ceil(fame / 225) — гарантований мінімум колод;
        # беремо максимум із нього та значення з API.
        rate_fame = 0.0
        rate_decks = 0
        weeks_played = 0
        for w in range(weeks_count):
            f = scores_f[w]
            d = int(scores_d[w] or 0)
            if f > 0:
                weeks_played += 1
                total_sum += f
                d_eff = max(d, _analytics_min_decks_for_fame(f))
                if d_eff > 0:
                    rate_fame += f
                    rate_decks += d_eff
        if weeks_played <= 0 or rate_decks <= 0:
            continue

        # Понад 225 слави за колоду в грі отримати неможливо — захист від битих даних.
        analytics = min(rate_fame / float(rate_decks), float(ANALYTICS_MAX_FAME_PER_DECK))

        results.append(
            {
                "tag": tag,
                "name": p_name,
                "level": level if level is not None else 0,
                "weeks_played": weeks_played,
                # Скільки тижнів було взагалі. Сезон буває і з 4, і з 5 тижнів,
                # а в таблиці знаменник стояв жорстко «/5» — гравець, що відіграв
                # усі чотири, виглядав як той, хто один пропустив.
                "weeks_total": weeks_count,
                "total_sum": total_sum,
                "analytics": analytics,
            }
        )

    # Сортуємо за аналітикою (середнім показником), від більшого до меншого
    results.sort(key=lambda x: x["analytics"], reverse=True)
    if max_rows is not None:
        return results[:max_rows], period_meta
    return results, period_meta


def get_del_analytics_curr_stats(clan_tag, skip_current_race=False):
    """
    Рейтинг за останні 5 тижнів КВ лише для поточного складу — та сама логіка, що /del_analytics_curr.
    Повертає (filtered_rows, period_meta).
    skip_current_race: не тягнути currentriverrace (клани без КВ, напр. PROSTIR).
    """
    clan_tag = normalize_tag(clan_tag)
    stats, period_meta = get_historical_score_data(clan_tag=clan_tag, max_rows=None)
    finished_3day = False
    if not skip_current_race:
        finished_3day, _, _, _ = cw_finished_by_3_days_for_analytics(clan_tag)

    members_data = api_request("members", clan_tag=clan_tag)
    if members_data:
        current_tags = {
            normalize_tag(m.get("tag", ""))
            for m in members_data.get("items", []) or []
            if m.get("tag")
        }
    else:
        current_tags = set(_db_player_tags_for_clan_analytics(clan_tag, only_in_clan=True))

    if not current_tags:
        return [], period_meta

    filtered = [
        row for row in stats if normalize_tag(row.get("tag", "")) in current_tags
    ]

    existing_tags = {normalize_tag(r.get("tag", "")) for r in filtered}
    race_data = None if skip_current_race else api_request("currentriverrace", clan_tag=clan_tag)
    if race_data:
        clan_obj = None
        for c in race_data.get("clans", []) or []:
            c_tag = normalize_tag((c.get("clan") or c).get("tag", ""))
            if c_tag == clan_tag:
                clan_obj = c.get("clan") or c
                break
        if clan_obj:
            members_map = {}
            if members_data:
                members_map = {
                    normalize_tag(m.get("tag", "")): m
                    for m in members_data.get("items", []) or []
                    if m.get("tag")
                }
            for p in clan_obj.get("participants", []) or []:
                p_tag = normalize_tag(p.get("tag", ""))
                if not p_tag or p_tag in existing_tags or p_tag not in current_tags:
                    continue
                fame = float(p.get("fame", 0) or 0)
                decks_used = int(p.get("decksUsed", 0) or 0)
                decks_used_today = int(p.get("decksUsedToday", 0) or 0)
                if fame <= 0 and decks_used <= 0 and decks_used_today <= 0:
                    continue

                m = members_map.get(p_tag) or {}
                p_db = db.get("players", {}).get(p_tag, {}) or {}
                p_name = m.get("name") or p_db.get("name") or p_tag
                p_level = resolve_player_level_for_analytics(p_tag, member_dict=m, p_db=p_db)
                if finished_3day and fame > 0:
                    from . import early_finish

                    if early_finish.live_early(clan_tag):
                        fame, decks_used = early_finish.effective(
                            fame, decks_used, early_finish.live_day3(clan_tag).get(p_tag))
                    fame, decks_used = adjust_player_fame_decks_for_del_analytics_3day(
                        float(fame), int(decks_used or 0)
                    )
                deck_eff = max(int(decks_used or 0), 1) if fame > 0 else 1
                analytics_val = (fame / float(deck_eff)) if fame > 0 else 0.0
                filtered.append(
                    {
                        "tag": p_tag,
                        "name": p_name,
                        "level": p_level,
                        "weeks_played": 1,
                        "total_sum": fame,
                        "analytics": analytics_val,
                    }
                )
                existing_tags.add(p_tag)

    members_map = {}
    if members_data:
        members_map = {
            normalize_tag(m.get("tag", "")): m
            for m in members_data.get("items", []) or []
            if m.get("tag")
        }

    for p_tag in current_tags:
        if p_tag in existing_tags:
            continue
        m = members_map.get(p_tag) or {}
        p_db = db.get("players", {}).get(p_tag, {}) or {}
        p_name = m.get("name") or p_db.get("name") or p_tag
        p_level = resolve_player_level_for_analytics(p_tag, member_dict=m, p_db=p_db)
        filtered.append(
            {
                "tag": p_tag,
                "name": p_name,
                "level": p_level,
                "weeks_played": 0,
                "total_sum": 0.0,
                "analytics": 0.0,
            }
        )
        existing_tags.add(p_tag)

    filtered.sort(key=lambda x: (x.get("analytics", 0), x.get("total_sum", 0)), reverse=True)
    return filtered, period_meta


RATING_2COL_THRESHOLD = 15  # понад стільки рядків -> дві колонки поруч (ширша картинка, менш витягнута по вертикалі)
# «Сума» — слава за всі враховані тижні, «Аналітика» — слава на колоду, «За тижд.» — скільки це за повний
# тиждень із 16 колод (аналітика × 16). Доти «За тижд.» = сума ÷ тижні, і гравець, що в якийсь тиждень зіграв
# 13 колод замість 16, виглядав слабшим (власник, 20.10.2026: «скільки приніс і скільки відіграв боїв»).
# Назва «За 16 колод» (власник 25.11.2026; число те саме, що доти звалось «За тижд.»): видно, звідки воно.
_RATING_COL_LABELS = ["#", "Гравець", "CL", "Тижні", "Сума", "За 16 колод", "Аналітика"]
_RATING_COL_WIDTHS = [0.05, 0.20, 0.10, 0.10, 0.10, 0.13, 0.11]


WEEK_DECKS = 16


def rating_row_per_week(row):
    """Слава за тиждень із 16 колод: справжня слава ÷ зіграні колоди × 16; 0, якщо тижнів немає."""
    weeks = int((row or {}).get("weeks_played") or 0)
    if weeks <= 0:
        return 0.0
    return float((row or {}).get("analytics") or 0.0) * WEEK_DECKS


def _rating_row_cells(idx_num, row):
    safe_name = escape_for_matplotlib(row["name"])
    return [
        str(idx_num),
        safe_name,
        str(row.get("level", 0) or 0),
        f"{row['weeks_played']}/{int(row.get('weeks_total') or 5)}",
        f"{int(row['total_sum'])}",
        f"{int(round(rating_row_per_week(row)))}",
        f"{row['analytics']:.1f}",
    ]


def _draw_rating_table(rows_data, start_num, bbox, layout, thresholds=None):
    """Малює одну таблицю рейтингу (з кольором тексту в колонці «Аналітика») у заданому bbox фігури."""
    if not rows_data:
        return None
    cell_text = [_rating_row_cells(start_num + i, row) for i, row in enumerate(rows_data)]
    labels, widths = list(_RATING_COL_LABELS), list(_RATING_COL_WIDTHS)
    # ▲▼ рух за тиждень (rating_moves.attach): колонка «±» одразу після «#» — лише коли є з чим порівняти,
    # інакше таблиця така сама, як доти.
    with_move = any("move" in r for r in rows_data)
    if with_move:
        from .rating_moves import label as _move_label

        for cells, row in zip(cell_text, rows_data):
            cells.insert(1, _move_label(row.get("move")) if "move" in row else "")
        labels.insert(1, "±")
        widths.insert(1, 0.06)
        widths[2] = max(0.16, widths[2] - 0.06)
    table = plt.table(
        cellText=cell_text,
        colLabels=labels,
        loc="center",
        cellLoc="center",
        colWidths=widths,
        bbox=bbox,
    )
    table.auto_set_font_size(False)
    table.set_fontsize(layout["cell_fontsize"])
    table.scale(1.0, layout["scale_y"])
    style_matplotlib_table(table, layout)

    # Текст усього рядка (від "Гравець" до "Аналітика", без "#") — колір за порогом,
    # фон клітинок лишається звичайним (не заливаємо).
    last_col = len(labels) - 1
    first_col = 2 if with_move else 1
    for i, row in enumerate(rows_data):
        if with_move:
            mv = row.get("move")
            cell = table.get_celld().get((i + 1, 1))
            if cell is not None:
                cell.set_text_props(weight="bold", color=("#22c55e" if (mv or 0) > 0 else "#ef4444" if (mv or 0) < 0
                                                          else "#a1a1aa"))
        color = _analytics_cell_color(row.get("analytics"), thresholds)
        if not color:
            continue
        for col in range(first_col, last_col + 1):
            cell = table.get_celld().get((i + 1, col))
            if cell is not None:
                cell.set_text_props(color=color, weight="bold")
    return table


def _create_rating_image_page(data, clan_label=None, *, start_idx=1, page_suffix="", thresholds=None):
    """
    Одна сторінка рейтингу /del_analytics. Понад RATING_2COL_THRESHOLD рядків —
    дві таблиці поруч (ширша й менш витягнута картинка, читабельніше в прев'ю Telegram).
    """
    n = len(data)
    use_2col = n > RATING_2COL_THRESHOLD

    if use_2col:
        half = (n + 1) // 2
        left_data, right_data = data[:half], data[half:]
        layout = chart_table_layout_2col(half)
    else:
        layout = chart_table_layout(n)

    fig, ax = plt.subplots(figsize=layout["figsize"])
    ax.axis("off")
    ax.set_position([0.01, 0.01, 0.98, 0.98])
    bg = CHART_TABLE_BG
    ax.set_facecolor(bg)
    fig.patch.set_facecolor(bg)

    if use_2col:
        _draw_rating_table(left_data, start_idx, layout["col_bbox_left"], layout, thresholds)
        _draw_rating_table(right_data, start_idx + len(left_data), layout["col_bbox_right"], layout, thresholds)
    else:
        _draw_rating_table(data, start_idx, layout["table_bbox"], layout, thresholds)

    title = "Рейтинг гравців (аналітика за останні 5 тижнів КВ)"
    if clan_label:
        title = f"{title}\n{clan_label}"
    if page_suffix:
        title = f"{title}\n{page_suffix}"
    ax.set_title(
        title,
        fontsize=layout["title_fontsize"],
        weight="bold",
        color="#e4e4e7",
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
        dpi=layout["dpi"],
        facecolor=bg,
        edgecolor="none",
    )
    buf.seek(0)
    plt.close("all")
    return buf


# 60, а не 50: у /del_analytics бувають і ті, хто вже вийшов, — і таблиця на 51+
# людину розповзалась на дві картинки. Одна картинка на весь склад — так її
# пересилають у чат одним повідомленням.
RATING_IMAGE_ROWS_PER_PAGE = 60  # макс. складу клану (50) в одну картинку; якщо актуальних менше — показуємо стільки, скільки є
# Типові межі кольорів; клан задає свої в Налаштуваннях (`conf["analytics_colors"]`).
# Ротація альянсу рахує за своїми порогами (cw_rotation.py) і від кольорів клану не залежить.
ANALYTICS_COLOR_LOW_MAX = 150.0   # <= 150: червоний, зона ризику
ANALYTICS_COLOR_HIGH_MIN = 175.0  # >= 175: зелений, гарний показник
ANALYTICS_COLOR_LOW = "#ef4444"
ANALYTICS_COLOR_MID = "#eab308"
ANALYTICS_COLOR_HIGH = "#22c55e"


def clean_analytics_colors(value):
    """
    Межі клану з застосунку → {"low", "high"} або {} (типові). ValueError — криве значення.

    Перевірка одна для застосунку й бота: хто застосовує заявку, той і має останнє слово.
    """
    if value in (None, "", {}):
        return {}
    if not isinstance(value, dict):
        raise ValueError("межі мають бути словником")
    try:
        low = round(float(value.get("low")), 1)
        high = round(float(value.get("high")), 1)
    except (TypeError, ValueError):
        raise ValueError("межі мають бути числами")
    if not 0 <= low < high <= ANALYTICS_MAX_FAME_PER_DECK:
        raise ValueError(f"червоне має бути нижче за зелене, обидва від 0 до {ANALYTICS_MAX_FAME_PER_DECK}")
    if (low, high) == (ANALYTICS_COLOR_LOW_MAX, ANALYTICS_COLOR_HIGH_MIN):
        return {}
    return {"low": low, "high": high}


def analytics_thresholds(conf):
    """(червоне до, зелене від) для клану: свої межі або типові."""
    rec = (conf or {}).get("analytics_colors") or {}
    try:
        low, high = float(rec["low"]), float(rec["high"])
    except (KeyError, TypeError, ValueError):
        return ANALYTICS_COLOR_LOW_MAX, ANALYTICS_COLOR_HIGH_MIN
    if not low < high:
        return ANALYTICS_COLOR_LOW_MAX, ANALYTICS_COLOR_HIGH_MIN
    return low, high


def _analytics_cell_color(value, thresholds=None):
    low, high = thresholds or (ANALYTICS_COLOR_LOW_MAX, ANALYTICS_COLOR_HIGH_MIN)
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v <= low:
        return ANALYTICS_COLOR_LOW
    if v >= high:
        return ANALYTICS_COLOR_HIGH
    return ANALYTICS_COLOR_MID


def create_rating_images(data, clan_label=None, thresholds=None):
    """Кілька картинок по RATING_IMAGE_ROWS_PER_PAGE рядків — інакше текст стає крихітним
    у стисненому Telegram-прев'ю, коли все запхано в одну дуже високу картинку.
    `thresholds` — (червоне до, зелене від) клану, `analytics_thresholds(conf)`."""
    if not data:
        return []
    pages = paginate_rows(data, RATING_IMAGE_ROWS_PER_PAGE)
    total_pages = len(pages)
    with plot_lock:
        configure_matplotlib_unicode_fonts()
        bufs = []
        try:
            start_idx = 1
            for i, page_rows in enumerate(pages, 1):
                page_suffix = f"Сторінка {i}/{total_pages}" if total_pages > 1 else ""
                buf = _create_rating_image_page(
                    page_rows, clan_label, start_idx=start_idx, page_suffix=page_suffix,
                    thresholds=thresholds,
                )
                if buf:
                    bufs.append(buf)
                start_idx += len(page_rows)
            return bufs
        except Exception as e:
            logger.error(f"Rating Plot Error: {e}")
            plt.close("all")
            return bufs


def create_rating_image(data, clan_label=None, thresholds=None):
    """Одна картинка (перша сторінка); для повного списку — create_rating_images."""
    imgs = create_rating_images(data, clan_label, thresholds)
    return imgs[0] if imgs else None

# --- ЗВИЧАЙНА АНАЛІТИКА СЕЗОНУ ---
def _riverracelog_items(clan_tag=None):
    """
    Повертає items з riverracelog для конкретного клану.
    Пробує direct-запит із limit=25/50, інакше — через api_request.
    """
    try:
        tag = clan_tag or CLAN_TAG
        # Через api_request, а не напряму: так запит бачить кеш застосунку (див.
        # clan_api.ENDPOINT_TTL_SEC). Напряму «Звіти» качали журнал двічі на
        # кожне відкриття лише заради номера сезону — 0.7 с (заміряно 14.09.2026).
        # Одна спроба на ліміт, як і було: повтори тут лише тягнули б збій.
        for limit_val in (25, 50):
            log_data = api_request("riverracelog", params={"limit": limit_val},
                                   clan_tag=tag, retries=1)
            if log_data is None:
                continue
            items = log_data.get("items") or log_data.get("item") or []
            if isinstance(items, list) and len(items) > 0:
                logger.debug(f"riverracelog: {len(items)} items (limit={limit_val})")
                return items
        log_data = api_request("riverracelog", clan_tag=tag)
        if not log_data:
            return []
        items = log_data.get("items") or log_data.get("item") or []
        out = items if isinstance(items, list) else []
        logger.debug(f"riverracelog: {len(out)} items (default)")
        return out
    except Exception as e:
        logger.warning(f"_riverracelog_items: {e}")
        return []

def get_riverracelog_items(clan_tag=None):
    """Усі записи riverracelog (items), зазвичай кілька сезонів — для колізеїв /cw_rivals тощо."""
    return _riverracelog_items(clan_tag=clan_tag)


def get_season_data(clan_tag=None):
    items = _riverracelog_items(clan_tag=clan_tag)
    if not items:
        return None, []

    current_season_id = items[0].get("seasonId")
    if current_season_id is None:
        return None, []
    season_races = [r for r in items if river_race_season_ids_equal(r.get("seasonId"), current_season_id)]
    season_races.sort(key=lambda x: int(x.get("sectionIndex", 0) or 0))  # Сортуємо 1, 2, 3...
    return current_season_id, season_races

def get_season_data_for_season(season_id, clan_tag=None):
    """Повертає (season_id, season_races) для конкретного сезону з riverracelog."""
    items = _riverracelog_items(clan_tag=clan_tag)
    season_races = [r for r in items if river_race_season_ids_equal(r.get("seasonId"), season_id)]
    season_races.sort(key=lambda x: int(x.get("sectionIndex", 0) or 0))
    return season_id, season_races

def get_available_season_ids(limit=15, clan_tag=None):
    """Повертає список ID сезонів з логу (найновіші спочатку), максимум limit."""
    items = _riverracelog_items(clan_tag=clan_tag)
    seen = set()
    result = []
    for r in items:
        sid = r.get("seasonId")
        sk = river_race_season_id_key(sid)
        if sk is not None and sk not in seen:
            seen.add(sk)
            result.append(sid)
            if len(result) >= limit:
                break
    return result

def get_analytics_leaderboard_for_season(season_id, clan_tag=None):
    """Повертає (season_id, leaderboard, total_weeks) для вказаного сезону конкретного клану. Усі 4–5 тижнів для таблиці."""
    _, season_races = get_season_data_for_season(season_id, clan_tag=clan_tag)
    if not season_races:
        return season_id, [], 0
    weeks_data = calculate_weekly_stats(season_races, include_all_weeks=True, clan_tag=clan_tag)
    total_weeks = len(weeks_data)
    leaderboard = []
    for tag, p_data in db["players"].items():
        # Фільтруємо гравців за кланом (для мультиклану); для старих даних без clan_tag
        # залишаємо зворотну сумісність тільки для базового CLAN_TAG.
        if clan_tag:
            p_clan = p_data.get("clan_tag")
            # Якщо гравець ніколи не був у цьому клані — пропускаємо
            if p_clan != clan_tag:
                continue
        else:
            if p_data.get("clan_tag") not in (None, CLAN_TAG):
                continue
        hist = []
        wk = []
        total_sum = 0
        for week_num, w in enumerate(weeks_data, start=1):
            val = w.get(tag, 0)
            vf = _week_entry_fame(val)
            wk.append((int(vf), int(val.get("decks", 0) or 0) if isinstance(val, dict) else 0) if vf > 0 else None)
            clan_fame = w.get('_clan_fame', 0)
            is_throw_explicit = (season_id, week_num) in THROW_WEEKS_EXPLICIT
            if vf > 0:
                if not is_throw_explicit and clan_fame >= THROW_WEEK_FAME_THRESHOLD:
                    total_sum += vf
                hist.append(str(int(vf)))
            else:
                hist.append("--")
        if total_sum > 0:
            leaderboard.append({
                "tag": tag,
                "name": p_data['name'],
                "total_sum": total_sum,
                "hist": hist,
                "wk": wk,
            })
    leaderboard.sort(key=lambda x: x['total_sum'], reverse=True)
    # Беремо тільки топ-60 гравців сезону
    leaderboard = leaderboard[:60]
    return season_id, leaderboard, total_weeks

def calculate_weekly_stats(season_races, include_all_weeks=False, clan_tag=None):
    """
    include_all_weeks=True — для таблиці аналітики: показуємо всі 4–5 тижнів (не відкидаємо тижні з низькою славою).
    include_all_weeks=False — для рейтингу/виплат: тільки тижні з Fame клану 5000+.
    """
    weeks_data = []
    clan_t = clan_tag or CLAN_TAG
    for race in season_races:
        week_stats = {}
        c_stand = None
        for c in race.get("standings", []) or []:
            clan_obj = _rr_clan_obj(c)
            c_tag = normalize_tag(clan_obj.get("tag", ""))
            if c_tag == clan_t:
                c_stand = c
                break
        if c_stand:
            clan_obj = _rr_clan_obj(c_stand)
            clan_total_fame = float(clan_obj.get("fame", 0) or 0)
            if not include_all_weeks and clan_total_fame < MIN_CLAN_FAME_FOR_STATS:
                continue
            parts = clan_obj.get("participants", []) or []
            for p in parts:
                player_tag = normalize_tag(p.get("tag", ""))
                fame = float(p.get("fame", 0) or 0)
                decks = int(p.get("decksUsed", 0) or 0)
                if include_all_weeks:
                    if fame > 0:
                        week_stats[player_tag] = {"fame": fame, "decks": max(decks, 1)}
                elif fame > 0:
                    week_stats[player_tag] = fame
            # Сума слави клану за тиждень (по учасниках) — для визначення зливного тижня (< 80k не йде в Суму)
            if include_all_weeks and week_stats:
                week_stats["_clan_fame"] = sum(
                    float(v.get("fame", 0) or 0)
                    for k, v in week_stats.items()
                    if not k.startswith("_") and isinstance(v, dict)
                )
                _analytics_maybe_apply_3day_synthetic_to_log_week(week_stats)
                week_stats["_clan_fame"] = sum(
                    float(v.get("fame", 0) or 0)
                    for k, v in week_stats.items()
                    if not k.startswith("_") and isinstance(v, dict)
                )
        weeks_data.append(week_stats)
    return weeks_data

def get_analytics_leaderboard(clan_tag=None):
    """
    Повертає (season_id, leaderboard, total_weeks) для поточного сезону конкретного клану.
    leaderboard: список {name, total_sum, hist}, відсортований за total_sum.
    """
    current_season_id, season_races = get_season_data(clan_tag=clan_tag)
    if not current_season_id:
        return None, [], 0
    weeks_data = calculate_weekly_stats(season_races, include_all_weeks=True, clan_tag=clan_tag)
    total_weeks = len(weeks_data)
    leaderboard = []
    for tag, p_data in db["players"].items():
        # Фільтруємо гравців за кланом (для мультиклану); для старих даних без clan_tag
        # залишаємо зворотну сумісність тільки для базового CLAN_TAG.
        if clan_tag:
            p_clan = p_data.get("clan_tag")
            if p_clan != clan_tag:
                continue
        else:
            if p_data.get("clan_tag") not in (None, CLAN_TAG):
                continue
        if not p_data.get('in_clan'):
            continue
        hist = []
        wk = []
        total_sum = 0
        for week_num, w in enumerate(weeks_data, start=1):
            val = w.get(tag, 0)
            vf = _week_entry_fame(val)
            wk.append((int(vf), int(val.get("decks", 0) or 0) if isinstance(val, dict) else 0) if vf > 0 else None)
            clan_fame = w.get('_clan_fame', 0)
            is_throw_explicit = (current_season_id, week_num) in THROW_WEEKS_EXPLICIT
            if vf > 0:
                if not is_throw_explicit and clan_fame >= THROW_WEEK_FAME_THRESHOLD:
                    total_sum += vf
                hist.append(str(int(vf)))
            else:
                hist.append("--")
        if total_sum > 0:
            leaderboard.append({
                "tag": tag,
                "name": p_data['name'],
                "total_sum": total_sum,
                "hist": hist,
                "wk": wk,
            })
    leaderboard.sort(key=lambda x: x['total_sum'], reverse=True)
    return current_season_id, leaderboard, total_weeks

def _create_analytics_image_page(
    season_id, leaderboard_chunk, total_weeks, clan_label=None, *, start_idx=1, page_suffix=""
):
    week_cols = [f"Тиж {i+1}" for i in range(total_weeks)] if total_weeks <= 5 else ["Тижні"]
    col_labels = ["#", "Гравець", "Сума"] + (week_cols if total_weeks <= 5 else ["Тижні"])
    cell_text = []
    for offset, p in enumerate(leaderboard_chunk):
        name = escape_for_matplotlib(p["name"])
        if total_weeks <= 5:
            row_data = [str(start_idx + offset), name, str(int(p["total_sum"]))] + [
                p["hist"][i] if i < len(p["hist"]) else "--" for i in range(total_weeks)
            ]
        else:
            row_data = [str(start_idx + offset), name, str(int(p["total_sum"])), " ".join(p["hist"])]
        cell_text.append(row_data)

    layout = chart_table_layout(len(cell_text))
    fig, ax = plt.subplots(figsize=layout["figsize"])
    ax.axis("off")
    ax.set_position([0.01, 0.01, 0.98, 0.98])
    bg = CHART_TABLE_BG
    ax.set_facecolor(bg)
    fig.patch.set_facecolor(bg)

    header = f"СЕЗОН {season_id}"
    if clan_label:
        header = f"{header} — {clan_label}"
    if page_suffix:
        header = f"{header} — {page_suffix}"
    # Заголовок над таблицею — трохи вище її bbox (фіксований запас з layout), а не на
    # жорсткій частці 0.94, яка при великій висоті картинки лишає величезний розрив.
    header_y = layout["table_bbox"][1] + layout["table_bbox"][3] + 0.02
    ax.text(
        0.5,
        min(0.97, header_y),
        header,
        ha="center",
        fontsize=layout["title_fontsize"],
        weight="bold",
        color="#e4e4e7",
        transform=ax.transAxes,
    )

    n_cols = len(col_labels)
    col_widths = [0.05, 0.26] + [0.12] * (n_cols - 2) if n_cols > 2 else [0.08, 0.36, 0.2]
    table = plt.table(
        cellText=cell_text,
        colLabels=col_labels,
        loc="center",
        cellLoc="center",
        colWidths=col_widths,
        bbox=layout["table_bbox"],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(layout["cell_fontsize"])
    table.scale(1.0, layout["scale_y"])
    style_matplotlib_table(table, layout)

    buf = io.BytesIO()
    # fig.savefig, а не plt.savefig: pyplot після запису ще раз малює всю фігуру (draw_idle) — на
    # таблиці /rating це 1.4 с із 4.2; стиснення PNG 1 замість 6 — ще −0.8 с, без втрати якості (24.11.2026).
    plt.gcf().savefig(
        buf,
        format="png",
        pil_kwargs={"compress_level": 1},
        bbox_inches="tight",
        pad_inches=0.12,
        dpi=layout["dpi"],
        facecolor=bg,
        edgecolor="none",
    )
    buf.seek(0)
    plt.close("all")
    return buf


def current_week_map(clan_tag, season_id=None):
    """{тег: (слава, колоди)} поточного тижня клану або None (тренування, інший сезон, API мовчить)."""
    race = api_request("currentriverrace", clan_tag=clan_tag) or {}
    if not race or str(race.get("periodType") or "").lower() == "training":
        return None
    if season_id is not None and race.get("seasonId") is not None \
            and not river_race_season_ids_equal(race.get("seasonId"), season_id):
        return None
    norm = normalize_tag(clan_tag)
    for c in race.get("clans") or []:
        obj = _rr_clan_obj(c)
        if normalize_tag(obj.get("tag", "")) != norm:
            continue
        out = {}
        for p in obj.get("participants") or []:
            out[normalize_tag(p.get("tag", ""))] = (int(p.get("fame", 0) or 0), int(p.get("decksUsed", 0) or 0))
        return out if any(f for f, _d in out.values()) else None
    return None


def _participants_map(race, norm):
    """{тег: (слава, колоди)} учасників нашого клану в записі гонки (поточної або з журналу), з нулями."""
    for c in (race or {}).get("clans") or (race or {}).get("standings") or []:
        obj = _rr_clan_obj(c)
        if normalize_tag(obj.get("tag", "")) != norm:
            continue
        return {normalize_tag(p.get("tag", "")): (int(p.get("fame", 0) or 0), int(p.get("decksUsed", 0) or 0))
                for p in obj.get("participants") or []}
    return {}


def five_week_board_data(clan_tag, lang="uk"):
    """
    Дані дошки /season (board_card): тижні ОДНОГО сезону зліва направо (1, 2, … і «зараз» останнім) — 06.10.2026:
    тиждень минулого сезону в дошці збивав з пантелику. Йде бойовий тиждень — сезон гонки; тренування — останній
    сезон із журналу. Рядки — ТЕПЕРІШНІЙ склад; «!» — був у клані в минулому тижні й зіграв 0 колод.
    Повертає dict для board_card.render або None.
    """
    from .sync_cw import _cw_colo_sections_for_clan_log, _cw_race_is_colosseum_week, \
        _cw_race_is_colosseum_week_from_log, _resolve_cw_season_id

    uk = lang != "en"
    norm = normalize_tag(clan_tag)
    items = _riverracelog_items(clan_tag=norm) or []
    race = api_request("currentriverrace", clan_tag=norm) or {}
    period = str(race.get("periodType") or "").lower()
    columns, maps = [], []
    now_col = now_map = None
    sid = None
    if race and period != "training":
        m = _participants_map(race, norm)
        if m:
            sid = _resolve_cw_season_id(race, clan_tag=norm)
            now_col = {"label": f"{sid}-{int(race.get('sectionIndex') or 0) + 1}", "kind": "now",
                       "colo": _cw_race_is_colosseum_week(race)}
            now_map = m
    if sid is None and items:
        sid = items[0].get("seasonId")
    colo_map = _cw_colo_sections_for_clan_log(items, norm)
    past = [it for it in items if str(it.get("seasonId")) == str(sid)][:5]
    for it in reversed(past):       # від 1-го тижня до останнього
        columns.append({"label": f"{it.get('seasonId')}-{int(it.get('sectionIndex') or 0) + 1}",
                        "kind": "colo" if _cw_race_is_colosseum_week_from_log(it, colo_map) else "river"})
        maps.append(_participants_map(it, norm))
    if now_col:
        columns.append(now_col)
        maps.append(now_map)
    if not columns:
        return None
    roster = {normalize_tag(t): p for t, p in (db.get("players") or {}).items()
              if p and p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") == norm}
    rows = []
    for tag, p in roster.items():
        cells = [m.get(tag) for m in maps]
        total = sum(c[0] for c in cells if c)
        warn = any(m.get(tag) is not None and not m[tag][1]
                   for col, m in zip(columns, maps) if col["kind"] != "now")
        rows.append({"name": p.get("name") or tag, "tag": tag, "cells": cells, "total": total, "warn": warn})
    rows.sort(key=lambda r: (-r["total"], str(r["name"]).lower()))
    week = maps[-1]                 # найсвіжіший тиждень — праворуч
    w_fame = sum(f for f, _d in week.values())
    w_decks = sum(d for _f, d in week.values())
    played = sum(1 for t in roster if (week.get(t) or (0, 0))[1] > 0)
    n = max(1, len(roster))
    with_play = [r["total"] for r in rows if r["total"]]
    conf = (db.get("clans") or {}).get(norm) or {}
    head = conf.get("head") or {}
    tiles = [
        ("Слава" if uk else "Fame", _num_sp(w_fame),
         (f"сер. {w_fame / w_decks:.0f}" if uk else f"avg {w_fame / w_decks:.0f}") if w_decks else "",
         w_decks / float(16 * n)),
        ("Активність" if uk else "Activity", f"{round(played / n * 100)}%", f"{played}/{len(roster)}", played / n),
        ("Середнє" if uk else "Average", _num_sp(sum(with_play) / len(with_play)) if with_play else "—",
         "за сезон" if uk else "season", None),
        ("Кубки КВ" if uk else "War trophies", _num_sp(head.get("war_trophies")) if head.get("war_trophies") else "—",
         "", None),
    ]
    if columns[-1]["kind"] == "now":
        pill = ("Колізей" if uk else "Colosseum") if columns[-1].get("colo") else ("Річкова гонка" if uk else "River race")
    else:
        pill = "Тренування" if uk else "Training"
    return {"clan_name": conf.get("name") or f"#{norm}", "clan_tag": norm, "columns": columns, "rows": rows,
            "tiles": tiles, "pill": pill, "head": head, "season": sid,
            "subtitle": f"#{norm} · {'сезон' if uk else 'season'} {sid} · {len(roster)} {'гравців' if uk else 'players'}"}


def _num_sp(v):
    return f"{int(round(float(v))):,}".replace(",", " ")


def five_week_board_image(clan_tag, lang="uk", bot_name=None, with_tags=False):
    """
    Картинки дошки /season (1 або 2 — див. board_card.PAGE_SPLIT) або None (тоді — стара картка сезону).
    with_tags — (картинки, теги в порядку номерів на дошці): для відповіді числами (numbered_reply).
    """
    from . import board_card
    from .clan_badge import badge_png, tier_for

    data = five_week_board_data(clan_tag, lang)
    if not data or not data["rows"]:
        return (None, []) if with_tags else None
    badge = None
    try:
        if data["head"].get("badge_id"):
            badge = badge_png(data["head"]["badge_id"], tier_for(data["head"].get("war_trophies") or 0))
    except Exception:  # noqa: BLE001
        badge = None
    pages = board_card.render_pages(data["clan_name"], data["clan_tag"], data["subtitle"], data["columns"],
                                    data["rows"], data["tiles"], pill=data["pill"], bot_name=bot_name, badge=badge,
                                    total_label="ЗА СЕЗОН" if lang != "en" else "SEASON", lang=lang)
    return (pages, [r["tag"] for r in data["rows"]]) if with_tags else pages


def season_card_rows(leaderboard, total_weeks, current=None, clan_tag=None):
    """Рядки для season_card: тижні свіжі першими, «за сезон» = сума тижнів + поточний."""
    rows, seen = [], set()
    for p in leaderboard:
        tag = normalize_tag(p.get("tag", ""))
        seen.add(tag)
        wk = list(p.get("wk") or [])
        wk += [None] * (total_weeks - len(wk))
        cur = (current or {}).get(tag)
        rows.append({"name": p.get("name"), "tag": tag, "weeks": list(reversed(wk[:total_weeks])), "cur": cur,
                     "total": int(p.get("total_sum") or 0) + (int(cur[0]) if cur else 0)})
    # Новенькі, у кого поки лише поточний тиждень, — теж у таблицю (доти їх не було видно до кінця тижня).
    if current and clan_tag:
        for tag, cur in current.items():
            pdb = (db.get("players") or {}).get(tag) or {}
            if tag in seen or not cur[0] or not pdb.get("in_clan") or \
                    normalize_tag(pdb.get("clan_tag") or "") != normalize_tag(clan_tag):
                continue
            rows.append({"name": pdb.get("name") or tag, "tag": tag, "weeks": [None] * total_weeks, "cur": cur,
                         "total": int(cur[0])})
    rows.sort(key=lambda r: -r["total"])
    return rows


def create_analytics_images(season_id, leaderboard, total_weeks, clan_label=None, clan_tag=None, current=None,
                            lang="uk"):
    """
    Картка сезону (clan_bot/season_card.py, 05.10.2026) — коли відомий клан; зламалась — стара таблиця
    matplotlib по RATING_IMAGE_ROWS_PER_PAGE рядків (див. create_rating_images).
    """
    if not leaderboard and not current:
        return []
    if clan_tag:
        try:
            from . import season_card
            from .clan_badge import badge_png, tier_for

            norm = normalize_tag(clan_tag)
            conf = (db.get("clans") or {}).get(norm) or {}
            head = conf.get("head") or {}
            badge = None
            try:
                if head.get("badge_id"):
                    badge = badge_png(head["badge_id"], tier_for(head.get("war_trophies") or 0))
            except Exception:  # noqa: BLE001 — без емблеми картка однаково годиться
                badge = None
            roster = {normalize_tag(t) for t, p in (db.get("players") or {}).items()
                      if p and p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") == norm}
            labels = [f"{season_id}-{i}" for i in range(total_weeks, 0, -1)]
            rows = season_card_rows(leaderboard, total_weeks, current, norm)
            pages = season_card.render_pages(conf.get("name") or f"#{norm}", norm, season_id, rows, labels,
                                             current=current, clan_head=head, badge=badge, roster=roster, lang=lang)
            if pages:
                return pages
        except Exception as e:
            logger.error(f"season_card: {e}", exc_info=True)
    if not leaderboard:
        return []
    pages = paginate_rows(leaderboard, RATING_IMAGE_ROWS_PER_PAGE)
    total_pages = len(pages)
    with plot_lock:
        configure_matplotlib_unicode_fonts()
        bufs = []
        try:
            start_idx = 1
            for i, page_rows in enumerate(pages, 1):
                page_suffix = f"Сторінка {i}/{total_pages}" if total_pages > 1 else ""
                buf = _create_analytics_image_page(
                    season_id, page_rows, total_weeks, clan_label,
                    start_idx=start_idx, page_suffix=page_suffix,
                )
                if buf:
                    bufs.append(buf)
                start_idx += len(page_rows)
            return bufs
        except Exception as e:
            logger.error(f"Analytics image error: {e}")
            plt.close("all")
            return bufs


def create_analytics_image(season_id, leaderboard, total_weeks, clan_label=None):
    """
    Малює картинку аналітики сезону у темній темі: СЕЗОН X, дата, копіювати, таблиця Гравець | Сума | Тижні.
    """
    imgs = create_analytics_images(season_id, leaderboard, total_weeks, clan_label)
    return imgs[0] if imgs else None

def weekly_summary_text(target_chat_id=None, auto_del=False):
    """
    Текстова версія аналітики сезону (fallback або для кнопки/планувальника).
    """
    current_season_id, leaderboard, total_weeks = get_analytics_leaderboard()
    if not current_season_id:
        return
    lines = [
        f"#  | Гравець     | Сума | Тижні",
        "-" * 50
    ]
    for idx, p in enumerate(leaderboard, 1):
        clean_name = re.sub(r'<[^>]+>', '', p['name'])[:10].ljust(11)
        lines.append(
            f"{idx:<2} | {clean_name}| {int(p['total_sum']):<5}| {' '.join(p['hist'])}"
        )
    full_text = f"📊 <b>СЕЗОН {current_season_id}</b>\n<pre>" + "\n".join(lines) + "</pre>"
    
    dest = target_chat_id if target_chat_id else LOG_CHAT_ID
    if len(full_text) > MAX_MESSAGE_LENGTH:
        # Розбиваємо якщо дуже довге
        chunk = 30
        part1 = "\n".join(lines[:chunk])
        part2 = "\n".join(lines[chunk:])
        msg1 = f"📊 <b>СЕЗОН {current_season_id} (1/2)</b>\n<pre>{part1}</pre>"
        msg2 = f"📊 <b>СЕЗОН {current_season_id} (2/2)</b>\n<pre>{part2}</pre>"
        
        if auto_del:
            send_temp_message(dest, msg1, ANALYTICS_MSG_DELAY, parse_mode='HTML')
            send_temp_message(dest, msg2, ANALYTICS_MSG_DELAY, parse_mode='HTML')
        else:
            bot.send_message(dest, msg1, parse_mode='HTML')
            bot.send_message(dest, msg2, parse_mode='HTML')
    else:
        if auto_del:
            send_temp_message(dest, full_text, ANALYTICS_MSG_DELAY, parse_mode='HTML')
        else:
            bot.send_message(dest, full_text, parse_mode='HTML')

# Допоміжні графічні функції
_plot_unicode_fonts_done = False
CJK_FALLBACK_FILES = ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",)
CJK_FALLBACK_FAMILIES = ("WenQuanYi Micro Hei",)


def configure_matplotlib_unicode_fonts():
    """
    Підбирає sans-serif шрифт із підтримкою японської/китайської/корейської (Windows: Segoe UI, MS Gothic…),
    щоб ніки на кшталт «パシャ» не перетворювались на «?» після рендеру.
    Викликати перед малюванням таблиць (ідемпотентно).

    Порядок: спочатку Microsoft YaHei — інакше Segoe UI як перший дає «Glyph … CJK … missing»
    для китайських/японських ніків у таблицях КВ. Далі Segoe UI / Calibri — краща латиниця
    (phonetic small caps). Рідкісні гліфи приглушуємо filterwarnings.
    """
    global _plot_unicode_fonts_done
    if _plot_unicode_fonts_done:
        return
    try:
        import matplotlib
        import matplotlib.font_manager as fm

        candidates = [
            "Microsoft YaHei UI",
            "Microsoft YaHei",
            "Segoe UI",
            "Segoe UI Variable",
            "Calibri",
            "Arial",
            "Yu Gothic UI",
            "Yu Gothic",
            "Meiryo",
            "MS PGothic",
            "Malgun Gothic",
            "Noto Sans CJK JP",
            "Noto Sans CJK SC",
            "Noto Sans CJK TC",
            "Arial Unicode MS",
            "Segoe UI Emoji",
        ]
        # Сервер (Linux) має лише DejaVu — без японських/китайських/корейських літер: нік «パシャ» був
        # квадратиками (07.10.2026). Пакет fonts-wqy-microhei (5 МБ) — ЗАПАСНИЙ шрифт у кінці списку:
        # решта тексту лишається DejaVu, а відсутні гліфи matplotlib бере з нього. addfont — бо кеш
        # шрифтів matplotlib не бачить шрифтів, доставлених після його створення.
        for path in CJK_FALLBACK_FILES:
            if os.path.exists(path):
                try:
                    fm.fontManager.addfont(path)
                except Exception as e:
                    logger.debug("addfont %s: %s", path, e)
        available = {f.name for f in fm.fontManager.ttflist}
        chosen = [n for n in candidates if n in available]
        base = list(matplotlib.rcParams.get("font.sans-serif") or [])
        merged = chosen + [x for x in base if x not in chosen]
        matplotlib.rcParams["font.sans-serif"] = merged
        # Запасний шрифт — окремою родиною в font.family: лише так matplotlib (≥3.6) добирає з нього
        # відсутні гліфи; у списку font.sans-serif бере тільки перший знайдений шрифт.
        cjk = [n for n in CJK_FALLBACK_FAMILIES if n in available and n not in chosen]
        if cjk:
            matplotlib.rcParams["font.family"] = ["sans-serif"] + cjk
        matplotlib.rcParams["axes.unicode_minus"] = False
        # Matplotlib: відсутні гліфи в обраному шрифті (CJK, phonetic Latin тощо).
        warnings.filterwarnings(
            "ignore",
            message=r".*Glyph.*missing from font\(s\).*",
            category=UserWarning,
        )
    except Exception as e:
        logger.debug("configure_matplotlib_unicode_fonts: %s", e)
    _plot_unicode_fonts_done = True


def escape_special_chars(text):
    return re.sub(r'([_$&#^])', r'\\\1', text)


def _char_ok_for_matplotlib_label(c: str) -> bool:
    """Дозволяє літери/цифри/діакритику будь-якого скрипту (японська, китайська, корейська, арабська…), без керуючих та zero-width."""
    o = ord(c)
    if o in (0x200B, 0x200C, 0x200D, 0xFEFF):
        return False
    cat = unicodedata.category(c)
    if cat == "Cc":
        return False
    if cat.startswith(("L", "N", "M")):
        return True
    if cat == "Zs":
        return True
    if cat in ("Pd", "Pc", "Pe", "Ps", "Pi", "Pf", "Po"):
        return True
    return False


def escape_for_matplotlib(text, max_len: Optional[int] = 28):
    """Текст для matplotlib: NFKC, прибрати mathtext-небезпечні символи; літери всіх алфавітів залишаються (катакана, CJK тощо).
    max_len — обрізання довжини (типово 28 для коротких підписів на графіках); None = не обрізати."""
    if not isinstance(text, str):
        text = str(text)
    text = normalize_player_display_name(text)
    s = unicodedata.normalize("NFKC", text)
    # U+FE0F/U+FE0E (variation selector) — Segoe UI їх не малює; прибираємо для PNG
    s = s.replace("\uFE0F", "").replace("\uFE0E", "")
    s = s.replace("_", " ")
    s = s.replace("^", " ").replace("$", " ").replace("&", " ")
    s = s.replace("\\", " ").replace("{", "(").replace("}", ")")
    out = [c for c in s if _char_ok_for_matplotlib_label(c)]
    s = "".join(out).strip() or "?"
    if max_len is not None and len(s) > max_len:
        return s[:max_len]
    return s

def _ra_hist_first_int(text, patterns):
    """Перше ціле з text за списком regex (група 1 — число)."""
    if not text:
        return None
    for pat in patterns:
        m = re.search(pat, text, flags=re.DOTALL | re.IGNORECASE)
        if m:
            try:
                return int(m.group(1))
            except (ValueError, IndexError):
                continue
    return None


def _ra_hist_first_season(text, patterns):
    if not text:
        return None
    for pat in patterns:
        m = re.search(pat, text, flags=re.DOTALL | re.IGNORECASE)
        if m:
            s = (m.group(1) or "").strip()
            if s:
                return s
    return None


def _fetch_royaleapi_player_cw_history_html(player_tag):
    """
    Пробує витягнути історію КВ гравця з HTML-сторінки RoyaleAPI:
    https://royaleapi.com/player/<TAG>/war/history

    Повертає список словників:
    {"season": "129-4", "clan_name": "...", "clan_tag": "...", "fame": 2000, "decks": 16}
    у тому ж порядку, як на сторінці (зазвичай від найновішого до старішого).
    """
    _season_patterns = (
        r'class="season_div"[^>]*>\s*([^<]+?)\s*<',
        r'class="[^"]*season_div[^"]*"[^>]*>\s*([^<]+?)\s*<',
        r'data-season="([^"]+)"',
        r"data-season='([^']+)'",
    )
    _decks_patterns = (
        r'class="decks_used"[^>]*>\s*([0-9]+)\s*<',
        r'class="[^"]*decks_used[^"]*"[^>]*>\s*([0-9]+)\s*<',
        r'data-decks(?:-used)?="([0-9]+)"',
    )
    _fame_patterns = (
        r'class="fame"[^>]*>\s*([0-9]+)\s*<',
        r'class="[^"]*fame[^"]*"[^>]*>\s*([0-9]+)\s*<',
        r'data-fame="([0-9]+)"',
    )
    try:
        norm_tag = normalize_tag(player_tag)
        url = f"https://royaleapi.com/player/{norm_tag}/war/history"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "uk-UA,uk;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": "https://royaleapi.com/",
        }
        res = requests.get(url, headers=headers, timeout=API_TIMEOUT)
        if res.status_code == 403:
            logger.debug(f"RoyaleAPI CW analytics 403 for {norm_tag} (доступ обмежено)")
            return []
        if res.status_code not in (200, 404):
            logger.warning(f"RoyaleAPI CW analytics HTML failed for {norm_tag}: {res.status_code}")
            return []
        html_text = res.text or ""
        # Витягуємо всі рядки таблиці історії КВ
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html_text, flags=re.DOTALL | re.IGNORECASE)
        result = []
        for row in rows:
            season_str = _ra_hist_first_season(row, _season_patterns)
            if not season_str:
                continue
            # Назва клану (всередині td.clan_name)
            m_clan_td = re.search(
                r'class="clan_name"[^>]*>(.*?)</td>',
                row,
                flags=re.DOTALL | re.IGNORECASE,
            )
            if not m_clan_td:
                m_clan_td = re.search(
                    r'class="[^"]*clan_name[^"]*"[^>]*>(.*?)</td>',
                    row,
                    flags=re.DOTALL | re.IGNORECASE,
                )
            if m_clan_td:
                clan_cell = m_clan_td.group(1)
                m_clan_name = re.search(r">([^<>]+)<", clan_cell)
                clan_name = m_clan_name.group(1).strip() if m_clan_name else "Unknown"
                m_clan_tag = re.search(r"/clan/([^/\"'>]+)/", clan_cell)
                clan_tag = normalize_tag(m_clan_tag.group(1)) if m_clan_tag else ""
            else:
                clan_name = "Unknown"
                clan_tag = ""

            decks = _ra_hist_first_int(row, _decks_patterns)
            fame = _ra_hist_first_int(row, _fame_patterns)
            if decks is None:
                decks = 0
            if fame is None:
                fame = 0

            result.append(
                {
                    "season_str": season_str,
                    "clan_name": clan_name,
                    "clan_tag": clan_tag,
                    "fame": fame,
                    "decks": decks,
                }
            )
        if not result and html_text:
            logger.debug(
                "RoyaleAPI war/history: 0 рядків після парсингу для %s (можлива зміна верстки)",
                norm_tag,
            )
        return result
    except Exception as e:
        logger.error(f"RoyaleAPI CW analytics HTML error for {player_tag}: {e}")
        return []


def _db_player_tags_for_clan_analytics(clan_t, only_in_clan=False):
    """Теги з БД, прив'язані до клану (для fallback аналітики через RoyaleAPI)."""
    clan_t = normalize_tag(clan_t)
    for tag, p_data in db["players"].items():
        if p_data.get("clan_tag") != clan_t:
            continue
        if only_in_clan and not p_data.get("in_clan"):
            continue
        yield tag


def _get_historical_score_data_royaleapi(clan_t, max_rows=60):
    """
    Останні до 5 тижнів КВ у цьому клану з HTML-історії гравців на RoyaleAPI.
    Склад береться з БД (clan_tag), щоб не залежати від /members при 403.
    """
    clan_t = normalize_tag(clan_t)
    tags = list(_db_player_tags_for_clan_analytics(clan_t, only_in_clan=False))
    if not tags:
        logger.info(f"Аналітика RoyaleAPI fallback: у БД немає гравців з clan_tag={clan_t}")
        return []

    logger.info(
        f"Аналітика: riverracelog недоступний — збираємо з RoyaleAPI "
        f"({len(tags)} гравців у БД для клану {clan_t})"
    )

    def fetch_weeks_for_player(player_tag):
        rows = _fetch_royaleapi_player_cw_history_html(player_tag)
        filtered = [
            r
            for r in rows
            if normalize_tag(r.get("clan_tag") or "") == clan_t and int(r.get("fame") or 0) > 0
        ]
        return player_tag, filtered[:5]

    results = []
    max_workers = min(5, max(1, len(tags)))
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(fetch_weeks_for_player, t): t for t in tags}
        for fut in as_completed(futures):
            try:
                player_tag, take = fut.result()
            except Exception as e:
                logger.debug(f"RoyaleAPI analytics: {e}")
                continue
            if not take:
                continue
            # Та сама логіка, що й у гілці riverracelog: тижні без відомих колод
            # (перезахід у клан обнуляє decksUsed) у знаменник не беремо.
            total_sum = 0.0
            rate_fame = 0.0
            rate_decks = 0
            weeks_played = 0
            for r in take:
                f = float(r.get("fame") or 0)
                d = int(r.get("decks") or 0)
                if f > 0:
                    weeks_played += 1
                    total_sum += f
                    d_eff = max(d, _analytics_min_decks_for_fame(f))
                    if d_eff > 0:
                        rate_fame += f
                        rate_decks += d_eff
            if weeks_played <= 0 or rate_decks <= 0:
                continue
            analytics = min(
                rate_fame / float(rate_decks), float(ANALYTICS_MAX_FAME_PER_DECK)
            )

            p_info = db["players"].get(player_tag) or {}
            p_name = p_info.get("name") or player_tag
            level = resolve_player_level_for_analytics(player_tag, p_db=p_info)

            results.append(
                {
                    "tag": player_tag,
                    "name": p_name,
                    "level": level,
                    "weeks_played": weeks_played,
                    "total_sum": total_sum,
                    "analytics": analytics,
                }
            )

    results.sort(key=lambda x: x["analytics"], reverse=True)
    if max_rows is not None:
        return results[:max_rows]
    return results


def player_clan_tag(player_tag) -> str:
    """Клан, у якому гравець зараз. Порожньо — про нього нічого не знаємо."""
    rec = (db.get("players", {}) or {}).get(normalize_tag(player_tag)) or {}
    return normalize_tag(rec.get("clan_tag") or "")


def _alliance_cw_clan_tags_for_history(clan_tag) -> List[str]:
    """
    Теги кланів із КВ у альянсі ЦЬОГО клану.

    Потрібні, щоб знайти історію гравця в сусідніх кланах: людина могла
    ротуватись усередині альянсу, і її минуле лежить там. Чужий альянс сюди
    потрапити не має — це вже не «її історія», а чужі дані.
    """
    from .alliance import ladder_for_clan

    out: List[str] = []
    for tier in ladder_for_clan(clan_tag):
        if tier.get("skip_cw"):
            continue
        t = normalize_tag(tier.get("tag"))
        if t:
            out.append(t)
    return out


def _war_history_entry_from_ra_item(it: dict) -> Optional[dict]:
    season_str = (it.get("season_str") or "").strip()
    if not season_str or "-" not in season_str:
        return None
    try:
        s_season, s_week = season_str.split("-", 1)
        season = int(s_season)
        week = int(s_week)
    except ValueError:
        return None
    return {
        "season": season,
        "week": week,
        "clan_name": it.get("clan_name", "Unknown"),
        "clan_tag": it.get("clan_tag", ""),
        "fame": int(it.get("fame", 0) or 0),
        "decks_used": int(it.get("decks", 0) or 0),
    }


def _war_history_entries_from_clan_riverracelog(
    player_tag: str,
    clan_tag: str,
    *,
    limit: int = WAR_HISTORY_CLAN_LOG_LIMIT,
) -> List[dict]:
    """Тижні КВ гравця з riverracelog одного клану."""
    player_norm = normalize_tag(player_tag)
    clan_norm = normalize_tag(clan_tag)
    if not player_norm or not clan_norm:
        return []

    log_data = api_request(
        "riverracelog",
        params={"limit": limit},
        clan_tag=clan_norm,
    )
    if not log_data:
        return []

    entries: List[dict] = []
    for race in log_data.get("items", []) or []:
        season_id = race.get("seasonId")
        if season_id is None:
            continue
        try:
            season_num = int(season_id)
        except (TypeError, ValueError):
            season_num = season_id
        week = int(race.get("sectionIndex", 0) or 0) + 1

        for standing in race.get("standings", []) or []:
            clan = standing.get("clan") or {}
            participant = next(
                (
                    p
                    for p in clan.get("participants", []) or []
                    if normalize_tag(p.get("tag", "")) == player_norm
                ),
                None,
            )
            if not participant:
                continue
            clan_name = clan.get("name", "Unknown")
            clan_tag_raw = clan.get("tag", "")
            entries.append(
                {
                    "season": season_num,
                    "week": week,
                    "clan_name": clan_name,
                    "clan_tag": normalize_tag(clan_tag_raw) if clan_tag_raw else "",
                    "fame": int(participant.get("fame", 0) or 0),
                    "decks_used": int(participant.get("decksUsed", 0) or 0),
                }
            )
            break
    return entries


def _war_history_entries_from_multi_clan_logs(
    player_tag: str,
    clan_tags: List[str],
) -> List[dict]:
    """Об'єднує riverracelog усіх переданих кланів (паралельно)."""
    tags = list(dict.fromkeys(t for t in (normalize_tag(x) for x in clan_tags) if t))
    if not tags:
        return []

    merged: List[dict] = []
    workers = min(5, len(tags))

    def _job(ct):
        return _war_history_entries_from_clan_riverracelog(player_tag, ct)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_job, ct) for ct in tags]
        for fut in as_completed(futs):
            try:
                merged.extend(fut.result())
            except Exception as e:
                logger.debug(f"multi-clan war history: {e}")
    return merged


def _merge_war_history_entries(entry_lists: List[List[dict]], *, max_weeks: int) -> List[dict]:
    """Злиття тижнів; лишаємо запис з більшою fame; тільки тижні з участю."""
    by_key: Dict[tuple, dict] = {}
    for entries in entry_lists:
        for e in entries or []:
            key = (e.get("season"), e.get("week"))
            if key[0] is None or key[1] is None:
                continue
            prev = by_key.get(key)
            if prev is None or int(e.get("fame") or 0) > int(prev.get("fame") or 0):
                by_key[key] = e

    active = [
        e
        for e in by_key.values()
        if int(e.get("fame") or 0) > 0 or int(e.get("decks_used") or 0) > 0
    ]
    active.sort(key=lambda e: (e["season"], e["week"]), reverse=True)
    return active[:max_weeks]


def _format_war_history_lines(entries: List[dict]) -> str:
    lines = ["📊 Історія кланових війн:"]
    current_clan_key = None
    for e in entries:
        clan_key = (e["clan_name"], e["clan_tag"])
        if clan_key != current_clan_key:
            tag_part = f" #{e['clan_tag']}" if e.get("clan_tag") else ""
            lines.append(f"{e['clan_name']}{tag_part}")
            current_clan_key = clan_key
        lines.append(f"{e['season']}-{e['week']} 🏅{e['fame']} ⚔️ {e['decks_used']}")
    return "\n".join(lines)


def _player_alliance_cw_entries(player_tag, clan_tag=None) -> List[dict]:
    """Останні тижні КВ гравця лише в кланах альянсу (офіційний riverracelog)."""
    alliance_tags = _alliance_cw_clan_tags_for_history(clan_tag or player_clan_tag(player_tag))
    norm = normalize_tag(player_tag)
    api_entries = _war_history_entries_from_multi_clan_logs(norm, alliance_tags)
    return _merge_war_history_entries([api_entries], max_weeks=WAR_HISTORY_MAX_WEEKS)


def _player_joined_from_alliance(player_tag, receiving_clan_tag) -> bool:
    """
    Чи гравець прийшов з іншого клану альянсу (або повертається після альянсу).
    Новачки ззовні альянсу → False.
    """
    # Альянс беремо того клану, який ПРИЙМАЄ: питання ж «прийшов до нас зсередини?»
    alliance_tags = set(_alliance_cw_clan_tags_for_history(receiving_clan_tag))
    norm = normalize_tag(player_tag)
    recv = normalize_tag(receiving_clan_tag)

    prev = normalize_tag((db.get("players", {}).get(norm) or {}).get("clan_tag") or "")
    if prev and prev in alliance_tags:
        return True

    for e in _player_alliance_cw_entries(player_tag):
        ct = normalize_tag(e.get("clan_tag") or "")
        if ct in alliance_tags and ct != recv:
            return True
    return False


def format_join_welcome_cw_block(player_tag, receiving_clan_tag) -> str:
    """
    Блок для привітання нового гравця:
    - ззовні альянсу → «Вітаємо в нашій родині <альянс>» або, якщо клан сам по собі, «в клані <назва>»
    - з альянсу → історія КВ за останні 6 тижнів

    Назву альянсу беремо ЗА КЛАНОМ, а не типову. Доти тут стояв `display_name()` без аргумента —
    тобто альянс за замовчуванням, — і чужий клан вітав новачків «у нашій родині PROSTIR | UA»
    (користувач 26.09.2026). Клан поза альянсом тепер вітає своєю назвою: у нього родини немає.
    """
    import html as html_mod

    from .alliance import alliance_for_clan
    from .alliance import display_name as alliance_display_name

    # Власник, 21.10.2026: «якщо КВ-інфи немає звідки витягнути — не подавати, щоб не захламляти чат». Тож
    # лише справжня історія КВ в альянсі; «Вітаємо в нашій родині…» й «немає даних» більше не пишемо (порожньо).
    if not _player_joined_from_alliance(player_tag, receiving_clan_tag):
        return ""
    entries = _player_alliance_cw_entries(player_tag)
    return _format_war_history_lines(entries) if entries else ""


def get_war_history_string(
    player_tag,
    clan_filter=None,
    *,
    max_weeks: int = WAR_HISTORY_MAX_WEEKS,
    include_summary: bool = False,
):
    """
    Персональна історія КВ гравця за останні max_weeks тижнів (усі клани).

    Джерела (об'єднуються):
    1) RoyaleAPI war/history — історія по різних кланах (якщо доступна).
    2) riverracelog поточного клану + усіх кланів альянсу з КВ (+ попередній clan_tag з БД).

    Формат:
    📊 Історія кланових війн:
    [Clan Name] #[clan_tag]
    [season]-[week] 🏅[fame] ⚔️ [decks_used]
    """
    norm_tag = normalize_tag(player_tag)
    max_weeks = max(1, int(max_weeks or WAR_HISTORY_MAX_WEEKS))

    ra_entries = [
        e
        for it in (_fetch_royaleapi_player_cw_history_html(player_tag) or [])
        if (e := _war_history_entry_from_ra_item(it)) is not None
    ]

    scan_tags: List[str] = list(
        _alliance_cw_clan_tags_for_history(clan_filter or player_clan_tag(player_tag))
    )
    if clan_filter:
        ct = normalize_tag(clan_filter)
        if ct and ct not in scan_tags:
            scan_tags.insert(0, ct)
    prev_clan = (db.get("players", {}).get(norm_tag) or {}).get("clan_tag")
    if prev_clan:
        pc = normalize_tag(prev_clan)
        if pc and pc not in scan_tags:
            scan_tags.append(pc)

    api_entries = _war_history_entries_from_multi_clan_logs(norm_tag, scan_tags)
    entries = _merge_war_history_entries([ra_entries, api_entries], max_weeks=max_weeks)

    if not entries:
        return (
            f"📊 Історія кланових війн: відсутня за останні {max_weeks} тижнів.\n"
            f"🔗 <a href='https://royaleapi.com/player/{norm_tag}/war/history'>RoyaleAPI</a>"
        )

    text = _format_war_history_lines(entries)
    if include_summary:
        total_fame = sum(e["fame"] for e in entries)
        total_decks = sum(e["decks_used"] for e in entries)
        weeks_count = len(entries)
        avg_fame_per_week = total_fame / weeks_count
        avg_fame_per_deck = (total_fame / total_decks) if total_decks else 0
        text += (
            f"\n\n🔢 Разом за останні {weeks_count} тижнів: "
            f"🏅{total_fame} слави, ⚔️{total_decks} колод.\n"
            f"📈 Середнє за тиждень: {avg_fame_per_week:.0f} слави, "
            f"середнє fame за колоду: {avg_fame_per_deck:.2f}."
        )
    return text

