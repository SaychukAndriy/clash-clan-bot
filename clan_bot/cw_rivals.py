"""
Зведення по суперниках у гонці річки за сезоном (riverracelog + опційно поточний тиждень).
Команда /cw_rivals — для планування; метрики узгоджені з логікою медалей /cw_stats.
"""

from __future__ import annotations

import html
import io
import re
import threading
import time as _time
from .plotting import plt  # matplotlib лише для тих, хто малює
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Tuple

from telebot import types

from .analytics import (
    configure_matplotlib_unicode_fonts,
    escape_for_matplotlib,
    get_available_season_ids,
    get_riverracelog_items,
    get_season_data,
    get_season_data_for_season,
)
from .clan_api import (
    admin_required,
    api_request,
    clan_info_request,
    format_clan_line_html,
    get_clan_config_by_chat,
    heavy_command_feedback_ctx,
    is_admin,
    normalize_tag,
    reply_transport_overload_hint,
    send_temp_message,
    send_temp_photo,
)
from .config_runtime import CW_STATS_MSG_DELAY, bot, command_busy_cw_stats, plot_lock
from .cw_fail_notify import notify_cw_stats_exception
from .i18n import tr
from .logging_config import _t, format_clan_db_last_persist_line_html, logger
from .river_race import (
    RiverRaceClanStandingView,
    _rr_clan_obj,
    _rr_nonneg_int,
    river_race_participants_dedupe_by_tag,
    river_race_season_id_key,
    river_race_season_ids_equal,
)
from .sync_cw import (
    _cw_clan_battle_fame_units_and_medals,
    _resolve_cw_season_id,
    _cw_race_is_colosseum_week,
    _cw_race_is_colosseum_week_from_log,
    cw_colosseum_sections_from_log,
    cw_effective_decks_total,
    _cw_view_effective_repair_points,
    _is_connection_error,
    get_cw_race_stats_data,
)

# Скільки останніх тижнів КВ брати для зведеної таблиці /cw_rivals.
_CW_RIVALS_RECENT_WEEKS_N = 5

# --- Історія суперників за останні місяці (зведена таблиця /cw_rivals) ---
# Сезон КВ = один місяць. Три сезони — це ~12 тижнів гонки + 3 колізеї: достатньо,
# щоб середнє було стабільним, і не так давно, щоб склад клану встиг повністю змінитись.
_CW_RIVALS_HISTORY_SEASONS = 3
# Тиждень, у якому клан відіграв менше цієї кількості колод із 800, у середнє не йде:
# це не «слабко зіграли», а «клан не грав» (розпався, всіх кікнули тощо), і таке
# заниження робить суперника на папері значно слабшим, ніж він є.
_CW_RIVALS_MIN_WEEK_DECKS = 600
# Скільки записів логу просимо на клан. Офіційний API зберігає лише ~10 останніх
# тижнів гонки незалежно від limit, тож фактичне вікно — близько 2 місяців.
_CW_RIVALS_HISTORY_LOG_LIMIT = 25

# Кеш результатів _fetch_rival_log_items: tag|limit -> (timestamp, items)
_rival_log_cache: Dict[str, Tuple[float, List[dict]]] = {}
_rival_log_cache_lock = threading.Lock()
_RIVAL_LOG_CACHE_TTL = 3600   # 1 година
_RIVAL_LOG_CACHE_MAX = 64     # макс. кількість записів (64 унікальних тег+limit)


def _safe_int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _standing_row_from_entry(entry: Any, race: Optional[dict] = None) -> Optional[Tuple[str, str, int, int, int, int]]:
    """
    Один рядок standing: (tag_norm, name, rank, decks, medals, success_200).
    rank з API; якщо 0 — доранжуємо пізніше по медалях.
    """
    if not isinstance(entry, dict):
        return None
    view = _standing_view(entry)
    if view is None or not view.tag:
        return None
    view = replace(
        view,
        participants=river_race_participants_dedupe_by_tag(view.participants),
    )
    is_colo = _cw_race_is_colosseum_week(race) if isinstance(race, dict) else False
    _, medals = _cw_clan_battle_fame_units_and_medals(view, is_colosseum_week=is_colo)
    decks = view.decks_used_total()
    sum_fame = view.sum_participant_fame_only()
    if decks > 0 and sum_fame > 0:
        avg_fame_per_deck = float(sum_fame) / float(decks)
        success_200 = max(0, int(round(avg_fame_per_deck * 200.0)))
    else:
        success_200 = 0
    rank = _safe_int(entry.get("rank"), 0)
    if rank <= 0:
        rank = _safe_int(view.raw_outer.get("rank"), 0)
    name = str(view.name or "?").strip() or "?"
    return (view.tag, name, rank, decks, max(0, int(medals)), success_200)


def _assign_ranks_by_medals(rows: List[Tuple[str, str, int, int, int, int]]) -> List[Tuple[str, str, int, int, int, int]]:
    """Якщо rank відсутній — 1..N за спаданням медалей."""
    if not rows:
        return rows
    if all(r[2] > 0 for r in rows):
        return rows
    sorted_rows = sorted(rows, key=lambda x: -x[4])
    return [(t, n, i + 1, d, m, s200) for i, (t, n, _r, d, m, s200) in enumerate(sorted_rows)]


def _week_snapshot_from_race(race: dict) -> Dict[str, Tuple[str, int, int, int, int]]:
    """
    Тиждень з логу: tag -> (display_name, rank, decks, medals, success_200).
    """
    standings = race.get("standings") or []
    if not isinstance(standings, list):
        return {}
    raw: List[Tuple[str, str, int, int, int, int]] = []
    for st in standings:
        row = _standing_row_from_entry(st, race)
        if row:
            raw.append(row)
    raw = _assign_ranks_by_medals(raw)
    out: Dict[str, Tuple[str, int, int, int, int]] = {}
    for tag, name, rank, decks, medals, success_200 in raw:
        out[tag] = (name, rank, decks, medals, success_200)
    return out


# Розбір рядка гонки — один раз на той самий словник. Екран «Суперників»
# розбирав ті самі 50 рядків журналу ~1000 разів (97 тисяч учасників за запит,
# 2 с процесора — заміряно 14.09.2026): кожна допоміжна функція шукала свій клан
# заново. Словники відповідей API після отримання не змінюються, тож вид для
# того самого об'єкта той самий. Ключ — id, а поруч сам об'єкт: id звільненого
# словника Python може віддати новому, і тоді `is` не збіжиться.
_VIEW_MEMO = {}
_VIEW_MEMO_MAX = 800


def _standing_view(entry):
    key = id(entry)
    hit = _VIEW_MEMO.get(key)
    if hit is not None and hit[0] is entry:
        return hit[1]
    view = RiverRaceClanStandingView.from_api_entry(entry)
    if len(_VIEW_MEMO) >= _VIEW_MEMO_MAX:
        _VIEW_MEMO.clear()
    _VIEW_MEMO[key] = (entry, view)
    return view


def _find_standing_dict_for_tag(race: dict, tag_norm: str) -> Optional[dict]:
    for st in race.get("standings") or []:
        if not isinstance(st, dict):
            continue
        view = _standing_view(st)
        if view and view.tag == tag_norm:
            return st
    return None


def _cw_rivals_boat_points_from_standing(st: dict) -> Optional[int]:
    """
    Очки «човна» / Лодка як у клієнті та get_cw_race_stats_data:
    спочатку clan.fame (boat_display), потім repairPoints, потім boat battle extra.
    Лише repair давав 0 у riverracelog → fallback на медалі ~1.1M.
    """
    view = _standing_view(st)
    if not view:
        return None
    boat_display = _rr_nonneg_int(view.clan_fame)
    if boat_display > 0:
        return int(boat_display)
    r = _cw_view_effective_repair_points(view)
    if r > 0:
        return int(r)
    ex = view.sum_participant_extra()
    if ex > 0:
        return int(ex)
    return None


def _trophies_cell_from_standing(st: dict) -> str:
    """Трофеї КВ + зміна за тиждень (як у RiverRaceStanding: trophyChange, clan.clanWarTrophies)."""
    view = _standing_view(st)
    if not view:
        return "—"
    cwt = _safe_int(view.clan_obj.get("clanWarTrophies"), 0)
    if cwt <= 0:
        cwt = _safe_int(st.get("clanWarTrophies"), 0)
    delta = _safe_int(st.get("trophyChange"), 0)
    if cwt == 0 and delta == 0:
        return "—"
    return f"{cwt}{delta:+d}"


def _cw_rivals_trophy_cell_for_plot(s: str) -> str:
    """
    Текст для matplotlib table (трофеї тижня).
    Не використовувати escape_for_matplotlib — він прибирає «+» (категорія Sm), тому 4895+10 перетворювалось на 010.
    """
    if not s:
        return "—"
    t = unicodedata.normalize("NFKC", str(s)).strip()
    if t in ("—", "-", "?", ""):
        return "—"
    # дозволяємо цифри, +, ASCII-мінус; інші символи прибираємо
    out: List[str] = []
    for c in t:
        if c.isdigit() or c in "+-":
            out.append(c)
        elif c in "\u2212\u2013":  # minus sign, en dash
            out.append("-")
    return "".join(out) if out else "—"


def _cw_rivals_trophy_column_chained(
    week_rows: List[ClanRivalWeekRow],
    current_war_trophies: Optional[int],
) -> List[str]:
    """
    week_rows — від новішого тижня до старішого (як у таблиці).
    Кубки на кінець тижня: від актуальних назад через trophyChange (T_старіший = T_новіший − delta).
    """
    if not week_rows:
        return []
    if current_war_trophies is None:
        return [_cw_rivals_trophy_cell_for_plot(r.trophies_cell) for r in week_rows]
    T = int(current_war_trophies)
    out: List[str] = []
    for r in week_rows:
        d = int(r.trophy_change)
        out.append(f"{T}{d:+d}")
        T = T - d
        if T < 0:
            T = 0
    return out


@dataclass
class ClanRivalWeekRow:
    season_id: Any
    week_1based: int
    trophies_cell: str
    trophy_change: int
    # Кубки ПІСЛЯ цього тижня. Окремо від `trophies_cell`, бо той будується з
    # `clanWarTrophies`, а в журналі гонок такого поля немає ЗОВСІМ — кубки там
    # лежать у `clanScore`, і це значення ДО тижня. Заміряно: у Clan Royal
    # секція 4 дає clanScore 4938 при зміні +100, тобто після тижня 5038 — рівно
    # те число, що показує таблиця в чаті.
    trophies_after: Optional[int]
    rank: int
    decks: int
    medals: int
    boat_pts: Optional[int]
    # Медалі в тій самій шкалі, що й зведена таблиця: гонка — сер. × 200 (бойовий день),
    # колізей — сер. × 800 (весь тиждень). Очки човна для цього не годяться: у гонці це
    # позиція в заплаві, а не «скільки набили».
    medals_scaled: Optional[int]
    display_name: str


def _cw_rivals_current_season_num(clan_tag: str) -> Optional[int]:
    """Номер поточного сезону КВ — щоб знати, чи найсвіжіший сезон у лозі вже закритий."""
    try:
        raw = api_request("currentriverrace", clan_tag=clan_tag, use_cache=True)
        sid = river_race_season_id_key(_resolve_cw_season_id(raw, clan_tag=clan_tag))
        return int(sid) if sid is not None else None
    except (TypeError, ValueError):
        return None


def collect_clan_rival_week_rows(
    season_races: List[dict],
    tag_norm: str,
    colo_sections: Optional[Dict[int, int]] = None,
) -> List[ClanRivalWeekRow]:
    """Усі тижні з логу, де клан був у цій групі (для детального звіту)."""
    rows: List[ClanRivalWeekRow] = []
    for race in season_races:
        snap = _week_snapshot_from_race(race)
        if tag_norm not in snap:
            continue
        name, rank, decks, medals, _success_200 = snap[tag_norm]
        st = _find_standing_dict_for_tag(race, tag_norm)
        trophies_cell = _trophies_cell_from_standing(st) if st else "—"
        delta = _safe_int(st.get("trophyChange"), 0) if st else 0
        before = _safe_int(((st or {}).get("clan") or {}).get("clanScore"), 0)
        trophies_after = (before + delta) if before > 0 else None
        sid = race.get("seasonId")
        sec = int(race.get("sectionIndex", 0) or 0)
        week_1based = sec + 1
        boat_pts: Optional[int] = _cw_rivals_boat_points_from_standing(st) if st else None
        _metric = _cw_rivals_week_medals_for_tag(race, tag_norm, colo_sections)
        medals_scaled = _metric[2] if _metric else None
        rows.append(
            ClanRivalWeekRow(
                season_id=sid,
                week_1based=week_1based,
                trophies_cell=trophies_cell,
                trophy_change=delta,
                rank=rank,
                decks=decks,
                medals=medals,
                boat_pts=boat_pts,
                trophies_after=trophies_after,
                medals_scaled=medals_scaled,
                display_name=name,
            )
        )

    def _sort_key(r: ClanRivalWeekRow) -> Tuple[int, Any]:
        sk = river_race_season_id_key(r.season_id)
        try:
            skn = int(sk) if sk is not None else 0
        except (TypeError, ValueError):
            skn = 0
        return skn, r.week_1based

    rows.sort(key=_sort_key, reverse=True)
    return rows


@dataclass
class RivalAgg:
    name: str
    ranks: List[int] = field(default_factory=list)
    decks: List[int] = field(default_factory=list)
    medals: List[int] = field(default_factory=list)
    success_200: List[int] = field(default_factory=list)

    def add(self, name: str, rank: int, decks: int, medals: int, success_200: int = 0) -> None:
        if name and name != "?":
            self.name = name
        self.ranks.append(rank)
        self.decks.append(decks)
        self.medals.append(medals)
        self.success_200.append(max(0, int(success_200 or 0)))

    def averages(self) -> Tuple[float, float, float]:
        n = len(self.ranks)
        if n == 0:
            return 0.0, 0.0, 0.0
        return (
            sum(self.ranks) / n,
            sum(self.decks) / n,
            sum(self.success_200) / n,
        )

    def success_sum_200(self) -> int:
        return int(sum(self.success_200))

    def medals_sum_api(self) -> int:
        return int(sum(int(x or 0) for x in self.medals))


@dataclass
class RivalHistory:
    """Скільки клан реально набиває — окремо в гонці й окремо в колізеї."""

    tag: str
    name: str
    race_medals: List[int] = field(default_factory=list)
    colo_medals: List[int] = field(default_factory=list)
    skipped_weeks: int = 0

    @staticmethod
    def _avg(vals: List[int]) -> Optional[int]:
        return int(round(sum(vals) / len(vals))) if vals else None

    def race_avg(self) -> Optional[int]:
        return self._avg(self.race_medals)

    def colo_avg(self) -> Optional[int]:
        return self._avg(self.colo_medals)

    def has_data(self) -> bool:
        return bool(self.race_medals or self.colo_medals)


def _cw_rivals_week_medals_for_tag(
    race: dict, tag_norm: str, colo_sections: Optional[Dict[int, int]] = None
) -> Optional[Tuple[bool, int, int]]:
    """
    Один тиждень логу для клану: (це_колізей, колоди_за_тиждень, медалі).

    Медалі приводимо до однакової бази, щоб тижні були порівнянні між собою:
    гонка — середнє × 200 (один бойовий день, як «НАБИТО» в /cw_stats),
    колізей — середнє × 800 (там усі 4 дні йдуть кумулятивом).
    Інакше клан, який відіграв 780 колод, виглядав би слабшим за того, хто відіграв 800.
    """
    st = _find_standing_dict_for_tag(race, tag_norm)
    if not st:
        return None
    view = _standing_view(st)
    if view is None:
        return None
    view = replace(
        view,
        participants=river_race_participants_dedupe_by_tag(view.participants),
    )
    # Колоди з запобіжником проти неможливих даних (fame/decks > 225).
    decks = cw_effective_decks_total(view) or view.decks_used_total()
    sum_fame = view.sum_participant_fame_only()
    if decks <= 0 or sum_fame <= 0:
        return None
    is_colo = _cw_race_is_colosseum_week_from_log(race)
    if colo_sections:
        sk = river_race_season_id_key(race.get("seasonId"))
        try:
            sn = int(sk) if sk is not None else None
        except (TypeError, ValueError):
            sn = None
        if sn is not None and sn in colo_sections:
            is_colo = int(race.get("sectionIndex", 0) or 0) == colo_sections[sn]
    avg_per_deck = float(sum_fame) / float(decks)
    scale = 800.0 if is_colo else 200.0
    return is_colo, decks, int(round(avg_per_deck * scale))


def _cw_rivals_newest_season(items_by_tag: Dict[str, List[dict]]) -> Optional[int]:
    """Найсвіжіший seasonId серед логів усіх кланів групи (спільна точка відліку)."""
    newest: Optional[int] = None
    for items in items_by_tag.values():
        for race in items or []:
            if not isinstance(race, dict):
                continue
            sk = river_race_season_id_key(race.get("seasonId"))
            try:
                sn = int(sk) if sk is not None else None
            except (TypeError, ValueError):
                sn = None
            if sn is not None and (newest is None or sn > newest):
                newest = sn
    return newest


def build_rivals_history(
    tags: List[str],
    name_hints: Optional[Dict[str, str]] = None,
    *,
    seasons_back: int = _CW_RIVALS_HISTORY_SEASONS,
    current_season: Optional[int] = None,
) -> List[RivalHistory]:
    """
    Для кожного клану групи — середні медалі за останні `seasons_back` сезонів,
    окремо по річковій гонці та колізею. Тижні, де клан відіграв менше
    _CW_RIVALS_MIN_WEEK_DECKS колод, не враховуються (клан тоді просто не грав).
    """
    hints = {normalize_tag(k): v for k, v in (name_hints or {}).items()}
    items_by_tag: Dict[str, List[dict]] = {}
    for raw in tags:
        t = normalize_tag(raw)
        if not t or t in items_by_tag:
            continue
        items_by_tag[t] = _fetch_rival_log_items(t, limit=_CW_RIVALS_HISTORY_LOG_LIMIT)

    newest = _cw_rivals_newest_season(items_by_tag)
    min_season = None if newest is None else newest - (max(1, int(seasons_back)) - 1)

    out: List[RivalHistory] = []
    for tag, items in items_by_tag.items():
        hist = RivalHistory(tag=tag, name=hints.get(tag) or f"#{tag}")
        colo_sections = cw_colosseum_sections_from_log(items, current_season)
        for race in items or []:
            if not isinstance(race, dict):
                continue
            if min_season is not None:
                sk = river_race_season_id_key(race.get("seasonId"))
                try:
                    sn = int(sk) if sk is not None else None
                except (TypeError, ValueError):
                    sn = None
                if sn is None or sn < min_season:
                    continue
            metric = _cw_rivals_week_medals_for_tag(race, tag, colo_sections)
            if metric is None:
                continue
            is_colo, decks, medals = metric
            if decks < _CW_RIVALS_MIN_WEEK_DECKS:
                hist.skipped_weeks += 1
                continue
            (hist.colo_medals if is_colo else hist.race_medals).append(medals)
            st = _find_standing_dict_for_tag(race, tag)
            if st:
                v = _standing_view(st)
                if v and v.name and v.name != "?":
                    hist.name = v.name
        out.append(hist)

    def _sort_key(h: RivalHistory) -> Tuple[int, int]:
        return (-(h.race_avg() or 0), -(h.colo_avg() or 0))

    out.sort(key=_sort_key)
    return out


def analyze_season_rivals(
    our_tag: str,
    season_id: Any,
    season_races: List[dict],
) -> Tuple[Dict[str, RivalAgg], List[str], bool]:
    """
    Повертає (агрегати по тегу, попередження, чи «плавний» склад групи).
    """
    warnings: List[str] = []
    our_norm = normalize_tag(our_tag)
    per_week_sets: List[frozenset] = []
    aggregates: Dict[str, RivalAgg] = defaultdict(lambda: RivalAgg("?"))

    for race in season_races:
        snap = _week_snapshot_from_race(race)
        if not snap:
            continue
        if our_norm not in snap:
            continue
        per_week_sets.append(frozenset(snap.keys()))
        for tag, (name, rank, decks, medals, success_200) in snap.items():
            aggregates[tag].add(name, rank, decks, medals, success_200)

    unstable = False
    if len(per_week_sets) >= 2:
        base = per_week_sets[0]
        for s in per_week_sets[1:]:
            if s != base:
                unstable = True
                break
    if unstable:
        warnings.append("pool_mismatch")

    if our_norm in aggregates and len(aggregates[our_norm].ranks) == 0:
        aggregates.pop(our_norm, None)

    return dict(aggregates), warnings, unstable


def _sorted_rival_rows_for_display(
    aggregates: Dict[str, RivalAgg], our_norm: str
) -> List[Tuple[str, str, float, float, float, int, float, int, bool]]:
    """
    «Сер.» і «API сер.» діляться на власну к-сть тижнів КОЖНОГО клану (len(agg.ranks)),
    а не на спільний дільник (к-сть тижнів у НАШОМУ логу). Раніше ділили на спільний —
    суперник із даними лише за 1 тиждень отримував середнє, поділене на 5, і виглядав
    у рази слабшим/сильнішим, ніж насправді (не порівнювалось з «Колоди», яке вже й так
    рахувалось по власній к-сті тижнів кожного клану — звідси розбіжна статистика).
    """
    rows_out: List[Tuple[str, str, float, float, float, int, float, int, bool]] = []
    for tag, agg in aggregates.items():
        ar, ad, _avg_success_local = agg.averages()
        own_weeks = max(1, len(agg.ranks))
        sum_success = agg.success_sum_200()
        avg_success = float(sum_success) / float(own_weeks)
        sum_api = agg.medals_sum_api()
        avg_api = float(sum_api) / float(own_weeks)
        rows_out.append((tag, agg.name, ar, ad, avg_success, sum_success, avg_api, sum_api, tag == our_norm))
    rows_out.sort(key=lambda x: (-x[4], -x[5], x[3], x[2]))
    return rows_out


def _cw_rivals_last_n_weeks_for_our_clan(
    items: List[dict], our_norm: str, n: int
) -> List[dict]:
    """Останні n тижнів логу, де наш клан був у standings поточної групи."""
    if n <= 0 or not items:
        return []

    def _time_key(r: dict) -> Tuple[int, int]:
        sk = river_race_season_id_key(r.get("seasonId"))
        try:
            skn = int(sk) if sk is not None else -(10 ** 9)
        except (TypeError, ValueError):
            skn = -(10 ** 9)
        return skn, int(r.get("sectionIndex", 0) or 0)

    races = sorted((r for r in items if isinstance(r, dict)), key=_time_key, reverse=True)
    out: List[dict] = []
    for race in races:
        snap = _week_snapshot_from_race(race)
        if snap and our_norm in snap:
            out.append(race)
            if len(out) >= n:
                break
    return out


def _live_race_clan_names_with_raw(
    clan_tag: str,
) -> Tuple[Dict[str, str], Optional[dict]]:
    """Один запит currentriverrace → ({normalized_tag: name}, raw_response).

    Повертає імена кланів поточної гонки (працює навіть у тренувальні дні)
    і сирий відповідь API для подальшого вилучення seasonId без повторного виклику.
    """
    try:
        raw = api_request("currentriverrace", clan_tag=clan_tag)
        if not isinstance(raw, dict):
            return {}, None
        out: Dict[str, str] = {}
        for c in raw.get("clans") or []:
            if not isinstance(c, dict):
                continue
            t = normalize_tag(c.get("tag") or "")
            n = str(c.get("name") or "?")
            if t:
                out[t] = n
        return out, raw
    except Exception:
        return {}, None


def _live_race_clan_names(clan_tag: str) -> Dict[str, str]:
    """Зворотна сумісність — повертає лише dict імен."""
    names, _ = _live_race_clan_names_with_raw(clan_tag)
    return names


def _fetch_rival_log_items(tag: str, limit: int = 10) -> List[dict]:
    """Завантажує riverracelog суперника за тегом. Кешується на 1 годину (thread-safe)."""
    cache_key = f"{tag}|{limit}"
    now = _time.time()
    with _rival_log_cache_lock:
        cached = _rival_log_cache.get(cache_key)
        if cached is not None:
            ts, items = cached
            if now - ts < _RIVAL_LOG_CACHE_TTL:
                return items
    try:
        resp = api_request("riverracelog", clan_tag=tag, params={"limit": limit})
        if not isinstance(resp, dict):
            return []
        items = [r for r in (resp.get("items") or []) if isinstance(r, dict)]
        with _rival_log_cache_lock:
            # Якщо кеш переповнений — видаляємо найстаріший запис
            if len(_rival_log_cache) >= _RIVAL_LOG_CACHE_MAX:
                oldest = min(_rival_log_cache, key=lambda k: _rival_log_cache[k][0])
                del _rival_log_cache[oldest]
            _rival_log_cache[cache_key] = (now, items)
        return items
    except Exception:
        return []


def _build_rival_agg_from_log(items: List[dict], tag_norm: str, n: int = 3) -> Optional["RivalAgg"]:
    """Будує RivalAgg для суперника з його власного riverracelog за останні n тижнів."""
    if not items:
        return None

    def _time_key(r: dict) -> Tuple[int, int]:
        sk = river_race_season_id_key(r.get("seasonId"))
        try:
            skn = int(sk) if sk is not None else -(10 ** 9)
        except (TypeError, ValueError):
            skn = -(10 ** 9)
        return skn, int(r.get("sectionIndex", 0) or 0)

    races_sorted = sorted(
        (r for r in items if isinstance(r, dict)), key=_time_key, reverse=True
    )

    result: Optional[RivalAgg] = None
    count = 0
    for race in races_sorted:
        snap = _week_snapshot_from_race(race)
        if tag_norm not in snap:
            continue
        name, rank, decks, medals, success_200 = snap[tag_norm]
        if result is None:
            result = RivalAgg(name)
        result.add(name, rank, decks, medals, success_200)
        count += 1
        if count >= n:
            break
    return result


def _live_week_snapshot(our_tag: str, season_id: Any) -> Optional[Dict[str, Tuple[str, int, int, int, int]]]:
    """Поточний незавершений тиждень з currentriverrace, якщо сезон збігається."""
    pack = get_cw_race_stats_data(clan_tag=our_tag)
    if not pack or not pack[0]:
        return None
    rows, _max_d, is_training, live_sid, _sec, _day, _col = pack
    if is_training or not rows:
        return None
    if season_id is not None and live_sid is not None:
        if not river_race_season_ids_equal(season_id, live_sid):
            return None
    out: Dict[str, Tuple[str, int, int, int, int]] = {}
    for i, r in enumerate(rows, start=1):
        tag = normalize_tag(r.get("tag", ""))
        if not tag:
            continue
        name = str(r.get("name") or "?")
        medals = int(r.get("medals", 0) or 0)
        decks = int(r.get("decks_used", 0) or 0)
        avg = float(r.get("avg") or 0.0)
        success_200 = max(0, int(round(avg * 200.0)))
        out[tag] = (name, i, decks, medals, success_200)
    return out if out else None


def _season_label(sid: Any) -> str:
    return html.escape(str(sid if sid is not None else "?"))


def _season_plain(sid: Any) -> str:
    """Текст сезону без HTML (для matplotlib)."""
    if sid is None:
        return "?"
    return str(river_race_season_id_key(sid))


def _cw_rivals_fetch_war_trophies_by_tag(tags: List[str]) -> Dict[str, Optional[int]]:
    """Актуальні кубки КВ (clanWarTrophies) з API по тегах суперників."""
    out: Dict[str, Optional[int]] = {}
    seen: set[str] = set()
    for raw in tags:
        t = normalize_tag(raw)
        if not t or t in seen:
            continue
        seen.add(t)
        info = clan_info_request(t)
        if not info:
            out[t] = None
            continue
        v = info.get("clanWarTrophies")
        try:
            out[t] = int(v) if v is not None else None
        except (TypeError, ValueError):
            out[t] = None
    return out


def _cw_rivals_num(v: Optional[int]) -> str:
    """34200 → «34 200»; None → «—»."""
    if v is None:
        return "—"
    return f"{int(v):,}".replace(",", " ")


def create_cw_rivals_history_image(
    history: List[RivalHistory],
    *,
    lang: str,
    seasons_back: int,
    our_norm: str,
    war_trophies_by_tag: Optional[Dict[str, Optional[int]]] = None,
) -> Optional[io.BytesIO]:
    """PNG: скільки кожен клан групи набиває в гонці та в колізеї за останні місяці."""
    if not history:
        return None
    with plot_lock:
        try:
            import matplotlib.pyplot as plt

            configure_matplotlib_unicode_fonts()
            if lang == "uk":
                col_labels = [
                    "КЛАН",
                    "ГОНКА (за день)",
                    "КОЛІЗЕЙ (за тиждень)",
                    "ТИЖНІВ Г/К",
                    "КУБКИ КВ",
                ]
                title = "СКІЛЬКИ НАБИВАЮТЬ — ОСТАННІ ТИЖНІ КВ"
                sub = (
                    "Гонка — медалі за бойовий день (сер. × 200). "
                    "Колізей — за весь тиждень (сер. × 800).\n"
                    f"Офіційний API зберігає ~10 останніх тижнів (≈2 міс.). Тижні, де клан "
                    f"відіграв менше {_CW_RIVALS_MIN_WEEK_DECKS} колод із 800, не враховані. "
                    "* — ваш клан."
                )
            else:
                col_labels = [
                    "CLAN",
                    "RACE (per day)",
                    "COLOSSEUM (per week)",
                    "WEEKS R/C",
                    "CW TROPHIES",
                ]
                title = "MEDALS PACE — RECENT CW WEEKS"
                sub = (
                    "Race — medals per battle day (avg × 200). "
                    "Colosseum — whole week (avg × 800).\n"
                    f"The official API keeps ~10 recent weeks (~2 months). Weeks with fewer than "
                    f"{_CW_RIVALS_MIN_WEEK_DECKS} of 800 decks are excluded. * marks your clan."
                )

            wt = war_trophies_by_tag or {}
            cell_text: List[List[str]] = []
            for h in history:
                disp = ("* " if h.tag == our_norm else "") + escape_for_matplotlib(h.name)
                cup = wt.get(h.tag)
                cell_text.append(
                    [
                        disp,
                        _cw_rivals_num(h.race_avg()),
                        _cw_rivals_num(h.colo_avg()),
                        f"{len(h.race_medals)}/{len(h.colo_medals)}",
                        "—" if cup is None else str(int(cup)),
                    ]
                )

            n = len(cell_text)
            fig_height = max(4.2, n * 0.52 + 3.2)
            fig, ax = plt.subplots(figsize=(12.8, fig_height))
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
                colWidths=[0.28, 0.19, 0.22, 0.16, 0.15],
                bbox=(0.02, 0.12, 0.96, 0.78),
            )
            table.auto_set_font_size(False)
            table.set_fontsize(11)
            table.scale(1.0, 1.6)

            for (r, c), cell in table.get_celld().items():
                cell.set_edgecolor("#2a2a2f")
                txt = cell.get_text()
                if hasattr(txt, "set_interpretation"):
                    txt.set_interpretation("none")
                if r == 0:
                    cell.set_facecolor("#1a1a1f")
                    cell.set_text_props(color="#f4f4f5", weight="bold", fontsize=10.5)
                else:
                    cell.set_facecolor("#131317" if r % 2 == 0 else "#17171c")
                    cell.set_text_props(color="#f4f4f5", fontsize=11)

            ax.set_title(f"{title}\n{sub}", fontsize=13, weight="bold", color="#e4e4e7", pad=12)

            buf = io.BytesIO()
            # fig.savefig, а не plt.savefig: pyplot після запису ще раз малює всю фігуру (draw_idle) — на
            # таблиці /rating це 1.4 с із 4.2; стиснення PNG 1 замість 6 — ще −0.8 с, без втрати якості (24.11.2026).
            plt.gcf().savefig(
                buf,
                format="png",
                pil_kwargs={"compress_level": 1},
                bbox_inches="tight",
                pad_inches=0.18,
                dpi=140,
                facecolor=bg,
                edgecolor="none",
            )
            buf.seek(0)
            plt.close("all")
            return buf
        except Exception as e:
            logger.error("create_cw_rivals_history_image: %s", e)
            try:
                import matplotlib.pyplot as plt

                plt.close("all")
            except Exception:
                pass
            return None


def _rivals_history_pre_html(history: List[RivalHistory], lang: str, our_norm: str) -> str:
    """Текстовий резерв, якщо matplotlib не зміг згенерувати PNG."""
    if not history:
        return ""
    w_name = max(14, min(22, max((len(h.name) for h in history), default=14)))
    lines = [
        tr(lang, "СКІЛЬКИ НАБИВАЮТЬ", "MEDALS PACE"),
        f"{tr(lang, 'Клан', 'Clan'):<{w_name}}  {tr(lang, 'Гонка', 'Race'):>9}  "
        f"{tr(lang, 'Колізей', 'Colosseum'):>10}  {tr(lang, 'Тижнів', 'Weeks'):>7}",
    ]
    for h in history:
        label = h.name[: w_name - 2] + ".." if len(h.name) > w_name else h.name
        if h.tag == our_norm:
            label = "*" + label
        lines.append(
            f"{label:<{w_name}}  {_cw_rivals_num(h.race_avg()):>9}  "
            f"{_cw_rivals_num(h.colo_avg()):>10}  "
            f"{len(h.race_medals)}/{len(h.colo_medals):<5}"
        )
    return "<pre>" + html.escape("\n".join(lines)) + "</pre>"


def create_cw_rivals_clan_weeks_image(
    week_rows: List[ClanRivalWeekRow],
    *,
    lang: str,
    clan_display_name: str,
    current_war_trophies: Optional[int] = None,
) -> Optional[io.BytesIO]:
    """
    PNG: місце/колоди — середнє за N тижнів таблиці; Медалі — скільки клан набив
    у той тиждень у тій самій шкалі, що й зведена таблиця (гонка — сер. × 200,
    колізей — сер. × 800). У рядку СЕРЕДНЄ — середнє медалей за тижні таблиці.
    """
    if not week_rows:
        return None
    with plot_lock:
        try:
            import matplotlib.pyplot as plt

            configure_matplotlib_unicode_fonts()
            n = len(week_rows)
            avg_r = sum(r.rank for r in week_rows) / n
            avg_d = sum(r.decks for r in week_rows) / n

            if lang == "uk":
                col_labels = ["Сезон", "Трофеї КВ", "Місце", "Колоди", "Медалі"]
                avg_lbl = "СЕРЕДНЄ"
            else:
                col_labels = ["Season", "CW trophies", "Place", "Decks", "Medals"]
                avg_lbl = "AVG"
            hint_ln1 = tr(
                lang,
                f"Місце та колоди — середнє за {n} тиж. цієї таблиці.",
                f"Place & decks — avg over {n} weeks in this table.",
            )
            hint_ln2 = tr(
                lang,
                "Медалі — за бойовий день (сер. × 200); тиждень колізею — за весь тиждень (сер. × 800).",
                "Medals — per battle day (avg × 200); colosseum week — per full week (avg × 800).",
            )
            avg_hint = f"{hint_ln1}\n{hint_ln2}"

            cup_suffix = tr(lang, "кубків КВ", "CW tr.")
            if current_war_trophies is not None:
                raw_title = f"{clan_display_name.strip() or '?'} · {int(current_war_trophies)} {cup_suffix}"
            else:
                raw_title = clan_display_name.strip() or "?"
            title_line = escape_for_matplotlib(raw_title, max_len=None)
            safe_hint = escape_for_matplotlib(avg_hint, max_len=None)

            trophy_cols = [
                _cw_rivals_trophy_cell_for_plot(s)
                for s in _cw_rivals_trophy_column_chained(week_rows, current_war_trophies)
            ]
            cell_text: List[List[str]] = []
            for r, t_cell in zip(week_rows, trophy_cols):
                sk = river_race_season_id_key(r.season_id)
                pts_cell = _cw_rivals_num(r.medals_scaled)
                cell_text.append(
                    [
                        f"{sk}-{r.week_1based}",
                        t_cell,
                        str(int(r.rank)),
                        str(int(r.decks)),
                        pts_cell,
                    ]
                )

            col_widths = [0.12, 0.22, 0.10, 0.12, 0.20]
            cw_sum = float(sum(col_widths))
            w_fracs = [c / cw_sum for c in col_widths]
            left, tw = 0.015, 0.97

            main_bottom = 0.04
            gap = 0.014
            title_y = 0.985
            hint_y = 0.905
            tables_top = hint_y - 0.052
            total_stack = max(0.28, tables_top - main_bottom)
            avg_h = max(0.052, min(0.085, total_stack * 0.15))
            main_h = total_stack - gap - avg_h
            if main_h < 0.2:
                avg_h = max(0.045, total_stack * 0.12)
                main_h = total_stack - gap - avg_h
            avg_top = tables_top
            avg_bottom = avg_top - avg_h

            fig_height = max(5.0, 3.6 + n * 0.52)
            fig, ax = plt.subplots(figsize=(10.2, fig_height))
            ax.axis("off")
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            bg = "#0f0f12"
            fig.patch.set_facecolor(bg)
            ax.set_facecolor(bg)

            ax.text(
                0.5,
                title_y,
                title_line,
                transform=ax.transAxes,
                fontsize=16,
                fontweight="bold",
                color="#f4f4f5",
                va="top",
                ha="center",
            )
            ax.text(
                0.5,
                hint_y,
                safe_hint,
                transform=ax.transAxes,
                fontsize=8.5,
                color="#9ca3af",
                va="top",
                ha="center",
                linespacing=1.2,
            )

            table_main = plt.table(
                cellText=cell_text,
                colLabels=col_labels,
                loc="center",
                cellLoc="center",
                colLoc="center",
                colWidths=col_widths,
                bbox=(left, main_bottom, tw, main_h),
            )
            table_main.auto_set_font_size(False)
            base_fs = min(11, max(9.5, 9 + main_h * 1.8))
            table_main.set_fontsize(base_fs)
            v_scale_main = min(2.75, max(1.5, 1.35 + main_h * 1.15))
            table_main.scale(1.0, v_scale_main)

            for (r, c), cell in table_main.get_celld().items():
                cell.set_edgecolor("#2a2a2f")
                txt = cell.get_text()
                if hasattr(txt, "set_interpretation"):
                    txt.set_interpretation("none")
                if r == 0:
                    cell.set_facecolor("#1a1a1f")
                    cell.set_text_props(color="#f4f4f5", weight="bold", fontsize=base_fs)
                else:
                    stripe = (r - 1) % 2 == 0
                    cell.set_facecolor("#131317" if stripe else "#17171c")
                    cell.set_text_props(color="#f4f4f5", fontsize=base_fs)

            mvals = [r.medals_scaled for r in week_rows if r.medals_scaled is not None]
            avg_pts_s = (
                _cw_rivals_num(int(round(sum(mvals) / len(mvals)))) if mvals else "—"
            )
            avg_cells = [[avg_lbl, "", f"{avg_r:.1f}", f"{avg_d:.0f}", avg_pts_s]]
            table_avg = plt.table(
                cellText=avg_cells,
                colLabels=None,
                loc="center",
                cellLoc="center",
                colLoc="center",
                colWidths=col_widths,
                bbox=(left, avg_bottom, tw, avg_h),
            )
            table_avg.auto_set_font_size(False)
            table_avg.set_fontsize(base_fs)
            table_avg.scale(1.0, max(1.45, min(2.0, 1.25 + avg_h * 8.0)))
            for (_r, _c), cell in table_avg.get_celld().items():
                cell.set_edgecolor("#2a2a2f")
                cell.set_facecolor("#232328")
                txt = cell.get_text()
                if hasattr(txt, "set_interpretation"):
                    txt.set_interpretation("none")
                cell.set_text_props(color="#f4f4f5", weight="bold", fontsize=base_fs)

            # горизонтальна стрілка всередині 2-ї клітинки рядка «СЕРЕДНЄ» (кол. «Трофеї КВ») → вправо на «Місце»
            x_col2_l = left + tw * w_fracs[0]
            x_col2_r = left + tw * (w_fracs[0] + w_fracs[1])
            y_avg_mid = avg_bottom + avg_h * 0.5
            h_pad = tw * w_fracs[1] * 0.14
            arr_x0 = x_col2_l + h_pad
            arr_x1 = x_col2_r - h_pad
            if arr_x1 > arr_x0 + 0.025:
                ax.annotate(
                    "",
                    xy=(arr_x1, y_avg_mid),
                    xytext=(arr_x0, y_avg_mid),
                    xycoords="axes fraction",
                    textcoords="axes fraction",
                    arrowprops=dict(
                        arrowstyle="-|>",
                        color="#a1a1aa",
                        lw=1.35,
                        mutation_scale=10,
                        connectionstyle="arc3,rad=0",
                    ),
                    zorder=15,
                )

            buf = io.BytesIO()
            # fig.savefig, а не plt.savefig: pyplot після запису ще раз малює всю фігуру (draw_idle) — на
            # таблиці /rating це 1.4 с із 4.2; стиснення PNG 1 замість 6 — ще −0.8 с, без втрати якості (24.11.2026).
            plt.gcf().savefig(
                buf,
                format="png",
                pil_kwargs={"compress_level": 1},
                bbox_inches="tight",
                pad_inches=0.2,
                dpi=140,
                facecolor=bg,
                edgecolor="none",
            )
            buf.seek(0)
            plt.close("all")
            return buf
        except Exception as e:
            logger.error("create_cw_rivals_clan_weeks_image: %s", e)
            try:
                import matplotlib.pyplot as plt

                plt.close("all")
            except Exception:
                pass
            return None


def _cw_rivals_live_snap_html(
    lang: str,
    live_snap: Optional[Dict[str, Tuple[str, int, int, int, int]]],
    our_norm: str,
) -> str:
    """Текст «поточний тиждень» (окремо від підпису до фото — ліміт caption 1024)."""
    if not live_snap:
        return ""
    lines: List[str] = [
        "",
        tr(lang, "<b>Поточний тиждень (живі дані)</b>", "<b>Current week (live)</b>"),
    ]
    live_rows = []
    for tag, (name, rank, decks, medals, _success_200) in live_snap.items():
        live_rows.append((tag, name, rank, decks, medals, tag == our_norm))
    live_rows.sort(key=lambda x: x[2])
    wn = max(14, min(22, max((len(r[1]) for r in live_rows), default=14)))
    pre2 = [
        f"{'Клан' if lang == 'uk' else 'Clan':<{wn}}  {'Місц.':>5}  {'Колод':>6}  {'Медалі':>8}",
        "─" * (wn + 24),
    ]
    for tag, name, rank, decks, medals, is_us in live_rows:
        lab = name[: wn - 2] + ".." if len(name) > wn else name
        if is_us:
            lab = "*" + lab
        pre2.append(f"{lab:<{wn}}  {rank:5d}  {decks:6d}  {medals:8d}")
    lines.append(f"<pre>{html.escape(chr(10).join(pre2))}</pre>")
    return "\n".join(lines)


def build_cw_rivals_caption_html(
    *,
    lang: str,
    clan_name: str,
    clan_tag: str,
    conf_line_html: str,
    season_id: Any,
    log_weeks_used: int,
    unstable_pool: bool,
    live_snap: Optional[Dict[str, Tuple[str, int, int, int, int]]],
    our_tag: str,
    with_live_snap: bool = True,
    history: Optional[List["RivalHistory"]] = None,
) -> str:
    """Підпис / повний текст: метадані; таблиця середніх на картинці. Живий тиждень — опційно (для фото краще окремим повідомленням)."""
    our_norm = normalize_tag(our_tag)
    lines: List[str] = []

    title = tr(lang, "⚔️ <b>Група гонки</b>", "⚔️ <b>Race group</b>")
    lines.append(title)
    lines.append(format_clan_line_html(clan_name, clan_tag))
    if conf_line_html:
        lines.append(conf_line_html)
    if history is not None:
        skipped = sum(h.skipped_weeks for h in history)
        lines.append(
            tr(lang, "Період:", "Period:")
            + f" <b>{_CW_RIVALS_HISTORY_SEASONS}</b> "
            + tr(lang, "останні місяці", "recent months")
        )
        if skipped:
            lines.append(
                "<i>"
                + tr(
                    lang,
                    f"Не враховано тижнів, де клан майже не грав (менше "
                    f"{_CW_RIVALS_MIN_WEEK_DECKS} колод із 800): {skipped}.",
                    f"Skipped weeks where a clan barely played (under "
                    f"{_CW_RIVALS_MIN_WEEK_DECKS} of 800 decks): {skipped}.",
                )
                + "</i>"
            )
    else:
        lines.append(
            tr(lang, "Сезон:", "Season:")
            + f" <b>{_season_label(season_id)}</b> · "
            + tr(lang, "тижнів у логу:", "weeks in log:")
            + f" <b>{log_weeks_used}</b>"
        )
    if unstable_pool:
        lines.append(
            "<i>"
            + tr(
                lang,
                "Увага: склад групи змінювався між тижнями (різні клани в standings). Середні — умовні.",
                "Note: the race group changed between weeks. Averages are indicative.",
            )
            + "</i>"
        )
    lines.append("")
    lines.append(
        "<i>"
        + tr(
            lang,
            "Скільки клан набиває: «Гонка» — медалі за бойовий день (сер. × 200), "
            "«Колізей» — за весь тиждень (сер. × 800). Ділиш на колоди — отримуєш "
            "середнє за колоду: 34 000 за день це 170. «Тижнів Г/К» — скільки тижнів "
            "гонки й колізею потрапило в розрахунок. * — ваш клан. Кнопки — деталь по тижнях.",
            "Medals pace: 'Race' — medals per battle day (avg × 200), 'Colosseum' — per full "
            "week (avg × 800). Divide by decks for fame per deck: 34,000 per day is 170. "
            "'Weeks R/C' — how many race and colosseum weeks went into the average. "
            "* marks your clan. Buttons open weekly details.",
        )
        + "</i>"
    )

    if with_live_snap and live_snap:
        lines.append(_cw_rivals_live_snap_html(lang, live_snap, our_norm))

    return "\n".join(lines)


def _truncate_telegram_photo_caption(html_caption: str, max_len: int = 1020) -> str:
    """Telegram: підпис до фото до 1024 символів після парсингу сутностей; обрізаємо з запасом."""
    if len(html_caption) <= max_len:
        return html_caption
    tail = "\n<i>…</i>"
    cut = max_len - len(tail)
    s = html_caption[:cut]
    last_open = s.rfind("<")
    last_close = s.rfind(">")
    if last_open > last_close:
        s = s[:last_open]
    return s.rstrip() + tail


def build_rival_clan_detail_html(
    *,
    lang: str,
    clan_display_name: str,
    clan_tag_norm: str,
    week_rows: List[ClanRivalWeekRow],
    current_war_trophies: Optional[int] = None,
) -> str:
    """Детальний звіт по одному клану: середнє + таблиця по тижнях (як у референс-ботів)."""
    lines: List[str] = []
    title = html.escape(clan_display_name.strip() or f"#{clan_tag_norm}")
    if current_war_trophies is not None:
        cup_bit = html.escape(
            tr(
                lang,
                f"· {int(current_war_trophies)} кубків КВ",
                f"· {int(current_war_trophies)} CW tr.",
            )
        )
        lines.append(f"<b>{title} {cup_bit}</b>")
    else:
        lines.append(f"<b>{title}</b>")
    if not week_rows:
        lines.append(
            "<i>"
            + tr(lang, "Немає рядків у логу для цього клану.", "No log rows for this clan.")
            + "</i>"
        )
        return "\n".join(lines)

    n = len(week_rows)
    avg_r = sum(r.rank for r in week_rows) / n
    avg_d = sum(r.decks for r in week_rows) / n

    avg_lbl = tr(lang, "СЕРЕДНЄ-->", "AVG-->")
    col_sz = tr(lang, "Сезон", "Season")
    col_tr = tr(lang, "Трофеї КВ", "CW tr.")
    col_pl = tr(lang, "Місце", "Place")
    col_dk = tr(lang, "Колоди", "Decks")
    col_md = tr(lang, "Медалі", "Medals")

    w_sz = max(
        len(col_sz),
        max((len(f"{river_race_season_id_key(r.season_id)}-{r.week_1based}") for r in week_rows), default=6),
    )
    w_sz = min(max(w_sz, 7), 10)
    trophy_strings = _cw_rivals_trophy_column_chained(week_rows, current_war_trophies)
    w_tr = max(len(col_tr), max((len(s) for s in trophy_strings), default=8))
    w_tr = min(max(w_tr, 8), 16)

    pts_strings = [_cw_rivals_num(r.medals_scaled) for r in week_rows]
    mvals = [r.medals_scaled for r in week_rows if r.medals_scaled is not None]
    avg_pts_str = (
        _cw_rivals_num(int(round(sum(mvals) / len(mvals)))) if mvals else "—"
    )
    w_md = max(
        len(col_md),
        max((len(s) for s in pts_strings), default=6),
        len(avg_pts_str),
    )
    w_md = min(max(w_md, 6), 12)

    hint_ln1 = tr(
        lang,
        f"Місце та колоди — середнє за {n} тиж. цієї таблиці.",
        f"Place & decks — avg over {n} weeks in this table.",
    )
    hint_ln2 = tr(
        lang,
        "Медалі — за бойовий день (сер. × 200); тиждень колізею — за весь тиждень (сер. × 800).",
        "Medals — per battle day (avg × 200); colosseum week — per full week (avg × 800).",
    )
    lines.append(html.escape(hint_ln1))
    lines.append(html.escape(hint_ln2))
    avg_m_str = avg_pts_str
    avg_pre = f"{avg_lbl:<{w_sz}}  {'':<{w_tr}}  {avg_r:5.1f}  {avg_d:6.0f}  {avg_m_str:>{w_md}}"
    lines.append(html.escape(avg_pre))
    lines.append("")

    pre_lines = [
        f"{col_sz:<{w_sz}}  {col_tr:<{w_tr}}  {col_pl:>5}  {col_dk:>6}  {col_md:>{w_md}}",
        "─" * (w_sz + w_tr + 14 + w_md),
    ]
    for r, t_str, p_str in zip(week_rows, trophy_strings, pts_strings):
        sid_k = river_race_season_id_key(r.season_id)
        sz = f"{sid_k}-{r.week_1based}"
        pre_lines.append(
            f"{sz:<{w_sz}}  {t_str:<{w_tr}}  {r.rank:5d}  {r.decks:6d}  {p_str:>{w_md}}"
        )
    lines.append(f"<pre>{html.escape(chr(10).join(pre_lines))}</pre>")
    lines.append(
        "<i>"
        + tr(
            lang,
            "Тижні з riverracelog, де клан був у вашій групі гонки.",
            "Weeks from riverracelog where this clan was in your race group.",
        )
        + "</i>"
    )
    return "\n".join(lines)


def _rivals_clan_callback_payload(season_id: Any, tag_norm: str) -> str:
    """Telegram callback_data ≤ 64 байтів; тег без #."""
    sk = river_race_season_id_key(season_id)
    sk_part = str(sk) if sk is not None else "N"
    return f"cw_rvc{sk_part}|{tag_norm}"


def _cw_rivals_markup_layout_rows(buttons: List[types.InlineKeyboardButton]) -> List[List[types.InlineKeyboardButton]]:
    """Сітка кнопок: 5 кланів — [0,2][1,3][4]; 4 — 2×2; інше — пари + хвіст."""
    n = len(buttons)
    if n == 0:
        return []
    if n == 5:
        return [
            [buttons[0], buttons[2]],
            [buttons[1], buttons[3]],
            [buttons[4]],
        ]
    if n == 4:
        return [
            [buttons[0], buttons[2]],
            [buttons[1], buttons[3]],
        ]
    if n == 3:
        return [[buttons[0], buttons[1]], [buttons[2]]]
    if n == 2:
        return [[buttons[0], buttons[1]]]
    if n == 1:
        return [[buttons[0]]]
    rows: List[List[types.InlineKeyboardButton]] = []
    i = 0
    while i < n:
        rest = n - i
        if rest == 3:
            rows.append([buttons[i], buttons[i + 1]])
            rows.append([buttons[i + 2]])
            break
        if rest >= 2:
            rows.append([buttons[i], buttons[i + 1]])
            i += 2
        else:
            rows.append([buttons[i]])
            i += 1
    return rows


def build_cw_rivals_reply_markup(
    *,
    aggregates: Dict[str, RivalAgg],
    season_id: Any,
    our_tag: str,
    clan_tags_in_table_order: Optional[List[str]] = None,
) -> Optional[types.InlineKeyboardMarkup]:
    """Inline-кнопки по клану; при 5 кланах — дві колонки по 2 + один по центру знизу."""
    markup = types.InlineKeyboardMarkup()
    our_norm = normalize_tag(our_tag)
    if clan_tags_in_table_order is not None:
        ordered_tags = [normalize_tag(t) for t in clan_tags_in_table_order if normalize_tag(t)]
    else:
        ordered_tags = [
            normalize_tag(x[0]) for x in _sorted_rival_rows_for_display(aggregates, our_norm)
        ]
    btn_list: List[types.InlineKeyboardButton] = []
    for tag in ordered_tags:
        agg = aggregates.get(tag)
        if agg is None:
            continue
        name = agg.name
        label = name.strip() or f"#{tag}"
        if len(label) > 18:
            label = label[:17] + "…"
        cd = _rivals_clan_callback_payload(season_id, tag)
        btn_list.append(types.InlineKeyboardButton(label, callback_data=cd))
    for rb in _cw_rivals_markup_layout_rows(btn_list):
        markup.row(*rb)

    return markup if markup.keyboard else None


_CLAN_CB_RE = re.compile(r"^cw_rvc(.+)\|([A-Z0-9]+)$")


def _load_season_payload(our_tag: str, season_id: Any) -> Tuple[Any, List[dict], int]:
    sid, races = get_season_data_for_season(season_id, clan_tag=our_tag)
    races = list(races or [])
    return sid, races, len(races)


def run_cw_rivals_send(
    chat_id: int,
    clan_tag: str,
    clan_name: str,
    conf_for_line: dict,
    lang: str,
    season_id: Any,
    season_races: List[dict],
) -> None:
    our_norm = normalize_tag(clan_tag)
    full_log = get_riverracelog_items(clan_tag=clan_tag) or []
    recent_weeks = _cw_rivals_last_n_weeks_for_our_clan(
        full_log, our_norm, _CW_RIVALS_RECENT_WEEKS_N
    )
    source_races = recent_weeks if recent_weeks else season_races
    aggregates, _warns, unstable = analyze_season_rivals(our_norm, season_id, source_races)

    # Step 1: ONE call to currentriverrace — get clan names AND raw response for seasonId.
    _live_clan_names, _live_rr_raw = _live_race_clan_names_with_raw(clan_tag)
    live_tags = set(_live_clan_names.keys()) - {our_norm}
    agg_tags = set(aggregates.keys()) - {our_norm}
    group_changed = bool(live_tags and agg_tags and live_tags != agg_tags)

    # Step 2: get live week snapshot (medals/decks) — only available outside training days.
    live_snap = _live_week_snapshot(our_norm, None)

    _group_changed_flag = group_changed or (not aggregates and bool(_live_clan_names))
    if _group_changed_flag:
        # Race group has changed (new season / new pool):
        # rebuild aggregates using current API clan list.
        new_agg: Dict[str, RivalAgg] = {}
        for _lt, _ln in _live_clan_names.items():
            if _lt in aggregates:
                new_agg[_lt] = aggregates[_lt]
            elif live_snap and _lt in live_snap:
                _ls_n, _ls_r, _ls_d, _ls_m, _ls_s200 = live_snap[_lt]
                _lagg = RivalAgg(_ls_n)
                _lagg.add(_ls_n, _ls_r, _ls_d, _ls_m, _ls_s200)
                new_agg[_lt] = _lagg
            else:
                # Training days or no live data yet — add placeholder
                _lagg = RivalAgg(_ln)
                new_agg[_lt] = _lagg
        aggregates = new_agg
        unstable = False
        # Extract seasonId from the already-fetched raw response (no extra API call).
        try:
            _new_sid = None
            if isinstance(_live_rr_raw, dict):
                _new_sid = _live_rr_raw.get("seasonId")
                if _new_sid is None:
                    for _rc in (_live_rr_raw.get("clans") or []):
                        _co = _rr_clan_obj(_rc)
                        _new_sid = _co.get("seasonId") or _rc.get("seasonId")
                        if _new_sid is not None:
                            break
            if _new_sid is not None:
                season_id = _new_sid
        except Exception:
            pass
        season_races = []
    elif not aggregates:
        send_temp_message(
            chat_id,
            tr(
                lang,
                "\u26a0\ufe0f \u041d\u0435\u043c\u0430\u0454 \u0434\u0430\u043d\u0438\u0445 \u0434\u043b\u044f \u0446\u044c\u043e\u0433\u043e \u0441\u0435\u0437\u043e\u043d\u0443 \u0456 \u043f\u043e\u0442\u043e\u0447\u043d\u0430 \u0433\u043e\u043d\u043a\u0430 \u043d\u0435\u0434\u043e\u0441\u0442\u0443\u043f\u043d\u0430. \u0421\u043f\u0440\u043e\u0431\u0443\u0439 \u043f\u0456\u0437\u043d\u0456\u0448\u0435.",
                "\u26a0\ufe0f No data for this season and live race is unavailable. Try later.",
            ),
            delay=CW_STATS_MSG_DELAY,
            parse_mode="HTML",
        )
        return

    log_weeks = 0
    for r in source_races:
        snap = _week_snapshot_from_race(r)
        if snap and our_norm in snap:
            log_weeks += 1

    # For rivals that have no historical data (new pool), fetch from their own riverracelog.
    for _rt, _ragg in list(aggregates.items()):
        if _rt == our_norm or _ragg.ranks:
            continue
        _rival_items = _fetch_rival_log_items(_rt, limit=10)
        if _rival_items:
            _rival_recent = _cw_rivals_last_n_weeks_for_our_clan(
                _rival_items, _rt, _CW_RIVALS_RECENT_WEEKS_N
            )
            _fetched = _build_rival_agg_from_log(
                _rival_recent if _rival_recent else _rival_items,
                _rt,
                n=_CW_RIVALS_RECENT_WEEKS_N,
            )
            if _fetched and _fetched.ranks:
                aggregates[_rt] = _fetched

    conf_line = format_clan_db_last_persist_line_html(conf_for_line)

    # Зведена таблиця будується з ВЛАСНОГО логу кожного клану поточного запливу за
    # останні місяці — саме для питання «з ким ми зайшли і хто на що здатен».
    pool_tags = [t for t in _live_clan_names] or list(aggregates.keys())
    if our_norm and our_norm not in pool_tags:
        pool_tags.append(our_norm)
    name_hints: Dict[str, str] = dict(_live_clan_names)
    for _t_hint, _agg_hint in aggregates.items():
        name_hints.setdefault(_t_hint, _agg_hint.name)
    # Сезон ПОТОЧНОЇ гонки, а не останнього завершеного тижня: без нього найсвіжіший
    # сезон у лозі не вважається завершеним, і його колізей не розпізнається.
    try:
        _cur_season_num = int(
            river_race_season_id_key(
                _resolve_cw_season_id(_live_rr_raw, clan_tag=clan_tag) or season_id
            )
        )
    except (TypeError, ValueError):
        _cur_season_num = None
    history = build_rivals_history(
        pool_tags, name_hints, current_season=_cur_season_num
    )
    # Кнопки «деталь по клану» беруть назви з aggregates — доповнюємо тими кланами,
    # яких у логу нашої групи немає (новий заплив).
    for h in history:
        if h.tag not in aggregates:
            aggregates[h.tag] = RivalAgg(h.name)

    war_cups = _cw_rivals_fetch_war_trophies_by_tag([h.tag for h in history])
    caption_photo = build_cw_rivals_caption_html(
        lang=lang,
        clan_name=clan_name,
        clan_tag=clan_tag,
        conf_line_html=conf_line,
        season_id=season_id,
        log_weeks_used=log_weeks,
        unstable_pool=unstable,
        live_snap=live_snap,
        our_tag=our_norm,
        with_live_snap=False,
        history=history,
    )
    caption_photo = _truncate_telegram_photo_caption(caption_photo)
    img = create_cw_rivals_history_image(
        history,
        lang=lang,
        seasons_back=_CW_RIVALS_HISTORY_SEASONS,
        our_norm=our_norm,
        war_trophies_by_tag=war_cups,
    )
    # When the group changed (new season), use None so the callback skips
    # our old log and goes directly to each rival's own riverracelog.
    markup_season_id = None if _group_changed_flag else season_id
    markup = build_cw_rivals_reply_markup(
        aggregates=aggregates,
        season_id=markup_season_id,
        our_tag=our_norm,
        clan_tags_in_table_order=[h.tag for h in history],
    )
    if img:
        # send_photo не приймає disable_web_page_preview — передача ламала виклик (TypeError).
        msg = send_temp_photo(
            chat_id,
            img,
            caption=caption_photo,
            delay=CW_STATS_MSG_DELAY,
            parse_mode="HTML",
            reply_markup=markup,
        )
        if msg is None:
            logger.error("cw_rivals: send_temp_photo failed, sending text fallback")
            full = build_cw_rivals_caption_html(
                lang=lang,
                clan_name=clan_name,
                clan_tag=clan_tag,
                conf_line_html=conf_line,
                season_id=season_id,
                log_weeks_used=log_weeks,
                unstable_pool=unstable,
                live_snap=live_snap,
                our_tag=our_norm,
                with_live_snap=False,
                history=history,
            )
            send_temp_message(
                chat_id,
                full + "\n" + _rivals_history_pre_html(history, lang, our_norm),
                delay=CW_STATS_MSG_DELAY,
                parse_mode="HTML",
                reply_markup=markup,
                disable_web_page_preview=True,
            )
    else:
        fallback = build_cw_rivals_caption_html(
            lang=lang,
            clan_name=clan_name,
            clan_tag=clan_tag,
            conf_line_html=conf_line,
            season_id=season_id,
            log_weeks_used=log_weeks,
            unstable_pool=unstable,
            live_snap=live_snap,
            our_tag=our_norm,
            with_live_snap=False,
            history=history,
        ) + "\n" + _rivals_history_pre_html(history, lang, our_norm)
        send_temp_message(
            chat_id,
            fallback,
            delay=CW_STATS_MSG_DELAY,
            parse_mode="HTML",
            reply_markup=markup,
            disable_web_page_preview=True,
        )


@bot.callback_query_handler(func=lambda c: c.data and str(c.data).startswith("cw_rivals_season_"))
def callback_cw_rivals_season_stale(call):
    """Старі повідомлення з кнопками сезонів — сезони прибрали з UI."""
    conf = get_clan_config_by_chat(call.message.chat.id)
    lang = (conf.get("language") or "uk") if conf else "uk"
    try:
        bot.answer_callback_query(
            call.id,
            tr(lang, "Надішли /rivals знову.", "Send /rivals again."),
            show_alert=False,
        )
    except Exception:
        pass


@bot.callback_query_handler(func=lambda c: c.data and _CLAN_CB_RE.match(c.data or ""))
def callback_cw_rivals_clan(call):
    if not is_admin(call.from_user.id, call.message.chat.id):
        try:
            bot.answer_callback_query(call.id, "⛔️", show_alert=False)
        except Exception:
            pass
        return
    m = _CLAN_CB_RE.match(call.data or "")
    if not m:
        try:
            bot.answer_callback_query(call.id)
        except Exception:
            pass
        return
    sk_raw = m.group(1)
    tag_norm = normalize_tag(m.group(2))
    conf = get_clan_config_by_chat(call.message.chat.id)
    lang = (conf.get("language") or "uk") if conf else "uk"
    if not conf:
        try:
            bot.answer_callback_query(call.id)
        except Exception:
            pass
        return
    clan_tag = conf.get("tag")

    if sk_raw == "N":
        season_pick: Any = None
    else:
        season_pick = sk_raw
        try:
            if sk_raw.isdigit() or (sk_raw.startswith("-") and sk_raw[1:].isdigit()):
                season_pick = int(sk_raw)
        except Exception:
            season_pick = sk_raw

    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass

    try:
        with heavy_command_feedback_ctx(call.message, command_busy_cw_stats(lang)):
            _sid, races, _n = _load_season_payload(clan_tag, season_pick)
            # Карта тижнів колізею: у сезоні буває 4 або 5 тижнів, останній — колізей.
            _cur_season = _cw_rivals_current_season_num(clan_tag)
            _colo = cw_colosseum_sections_from_log(races, _cur_season) if races else {}
            week_rows = (
                collect_clan_rival_week_rows(races, tag_norm, _colo) if races else []
            )

            # Fallback: rival not in our log (new pool) — fetch their own riverracelog
            _rival_own_items: List[dict] = []
            _used_rival_own_log = False
            if not week_rows:
                _rival_own_items = _fetch_rival_log_items(tag_norm, limit=10)
                if _rival_own_items:
                    week_rows = collect_clan_rival_week_rows(
                        _rival_own_items,
                        tag_norm,
                        cw_colosseum_sections_from_log(_rival_own_items, _cur_season),
                    )
                    _used_rival_own_log = True

            if not week_rows:
                bot.send_message(
                    call.message.chat.id,
                    tr(
                        lang,
                        "⚠️ Для цього клану немає даних ні в нашому логу, ні в їх власному API.",
                        "⚠️ No data for this clan in our log or their own API.",
                    ),
                    parse_mode="HTML",
                )
                return
            display_name = week_rows[0].display_name
            cup_now: Optional[int] = None
            try:
                inf = clan_info_request(tag_norm)
                if inf is not None and inf.get("clanWarTrophies") is not None:
                    cup_now = int(inf["clanWarTrophies"])
            except (TypeError, ValueError):
                cup_now = None
            detail_img = create_cw_rivals_clan_weeks_image(
                week_rows,
                lang=lang,
                clan_display_name=display_name,
                current_war_trophies=cup_now,
            )
            if _used_rival_own_log:
                _cap_text = tr(
                    lang,
                    "Тижні з власного riverracelog клану (ще не грали разом у поточному сезоні).",
                    "Weeks from this clan's own riverracelog (no shared race yet this season).",
                )
            else:
                _cap_text = tr(
                    lang,
                    "Тижні з riverracelog, де клан був у вашій групі гонки.",
                    "Weeks from riverracelog where this clan was in your race group.",
                )
            cap = _truncate_telegram_photo_caption("<i>" + _cap_text + "</i>")
            if detail_img:
                sent = send_temp_photo(
                    call.message.chat.id,
                    detail_img,
                    caption=cap,
                    delay=CW_STATS_MSG_DELAY,
                    parse_mode="HTML",
                )
                if sent is None:
                    detail = build_rival_clan_detail_html(
                        lang=lang,
                        clan_display_name=display_name,
                        clan_tag_norm=tag_norm,
                        week_rows=week_rows,
                        current_war_trophies=cup_now,
                )
                    bot.send_message(
                        call.message.chat.id,
                        detail,
                        parse_mode="HTML",
                        disable_web_page_preview=True,
                    )
            else:
                detail = build_rival_clan_detail_html(
                    lang=lang,
                    clan_display_name=display_name,
                    clan_tag_norm=tag_norm,
                    week_rows=week_rows,
                    current_war_trophies=cup_now,
                    )
                bot.send_message(
                    call.message.chat.id,
                    detail,
                    parse_mode="HTML",
                    disable_web_page_preview=True,
                )
    except Exception as e:
        logger.exception("callback_cw_rivals_clan: %s", e)
        if not _is_connection_error(e):
            try:
                notify_cw_stats_exception(conf, e)
            except Exception:
                pass
        try:
            if _is_connection_error(e):
                reply_transport_overload_hint(call.message, log_label="cw_rivals_clan_cb", lang=lang)
            else:
                bot.send_message(
                    call.message.chat.id,
                    tr(lang, "⚠️ Помилка при завантаженні.", "⚠️ Failed to load."),
                    parse_mode="HTML",
                )
        except Exception:
            pass


@admin_required
def cw_rivals_cmd(message):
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
            season_id, season_races = get_season_data(clan_tag=clan_tag)
            if not season_races:
                ids = get_available_season_ids(limit=3, clan_tag=clan_tag)
                if ids:
                    season_id, season_races = get_season_data_for_season(ids[0], clan_tag=clan_tag)
            # Якщо season_races порожній — run_cw_rivals_send сам виявить новий сезон
            # через group_changed (порівняння тегів кланів з currentriverrace).
            run_cw_rivals_send(
                message.chat.id,
                clan_tag,
                clan_name,
                conf,
                lang,
                season_id,
                season_races,
            )
    except Exception as e:
        logger.exception("cw_rivals_cmd: %s", e)
        if not _is_connection_error(e):
            try:
                notify_cw_stats_exception(conf, e)
            except Exception:
                pass
        if _is_connection_error(e):
            reply_transport_overload_hint(message, log_label="cw_rivals_cmd", lang=lang)
        else:
            try:
                bot.reply_to(
                    message,
                    _t(
                        lang,
                        "⚠️ Помилка під час <code>/rivals</code>.",
                        "⚠️ Error during <code>/rivals</code>.",
                    ),
                    parse_mode="HTML",
                )
            except Exception:
                pass
