"""
Моделі та парсинг River Race (currentriverrace / riverracelog).

Відповідає REST Clash Royale API v1 (ті самі ресурси, що в документації RoyaleAPI), зокрема:
  GET /clans/{clanTag}/currentriverrace  → CurrentRiverRace
  GET /clans/{clanTag}/riverracelog      → items[] як RiverRaceLog / RiverRaceLogEntry

RiverRaceLog (запис логу): standings (RiverRaceStanding[]), seasonId (integer), createdDate,
sectionIndex (тиждень сезону 0…). RiverRaceStanding: rank, trophyChange, clan (RiverRaceClan).

Окремо від гонки річки: GET /clans/{tag}/currentwar → CurrentClanWar (класична КВ клану);
GET /players/{tag} → Player; battlelog → BattleList — інші моделі схеми API.
"""

from .clan_api import *

def _rr_clan_obj(entry):
    """
    Нормалізує форму clan-об'єкта для River Race.
    Деякі відповіді мають вкладений "clan", деякі — поля безпосередньо в entry.
    """
    if not isinstance(entry, dict):
        return {}
    c = entry.get("clan")
    return c if isinstance(c, dict) else entry


def _rr_nonneg_int(v):
    try:
        return max(0, int(v or 0))
    except Exception:
        return 0


def river_race_season_id_key(sid: Any) -> Any:
    """
    Ключ для порівняння seasonId між відповідями API (у схемі RiverRaceLog — integer;
    у JSON інколи прилітає рядок). None / "" → None.
    """
    if sid is None or sid == "":
        return None
    try:
        return int(sid)
    except (TypeError, ValueError):
        return str(sid)


def river_race_season_ids_equal(a: Any, b: Any) -> bool:
    return river_race_season_id_key(a) == river_race_season_id_key(b)


# Відомі поля учасника river race (офіційний API + сумісність). Нові ключі логуються при CW_STATS_DEBUG.
KNOWN_RIVER_RACE_PARTICIPANT_KEYS = frozenset(
    {
        "tag",
        "name",
        "fame",
        "Fame",
        "repairPoints",
        "boatAttacks",
        "decksUsed",
        "decksUsedToday",
        "boatBattleWonPoints",
        "boatBattlePoints",
        "battleBoatPoints",
    }
)
# Додаткові очки учасника (окрім fame), що входять у суму для fallback, якщо кланові поля нулі.
PARTICIPANT_EXTRA_POINT_KEYS = (
    "boatBattleWonPoints",
    "boatBattlePoints",
    "battleBoatPoints",
)


def _pick_clan_race_medals(period_points, clan_score, clan_fame, sum_participant_contrib):
    """
    Одиниці бойової слави (до ×8 для «медалей» у боті). Fallback, коли немає ані fame клану,
    ані суми учасників у _cw_clan_battle_fame_units_and_medals: fame → periodPoints → clanScore
    → сума учасників.
    """
    candidates = (
        _rr_nonneg_int(clan_fame),
        _rr_nonneg_int(period_points),
        _rr_nonneg_int(clan_score),
        _rr_nonneg_int(sum_participant_contrib),
    )
    return next((v for v in candidates if v > 0), 0)


@dataclass
class RiverRaceParticipantView:
    tag: str
    name: str
    fame: int
    decks_used: int
    decks_used_today: int
    extra_points: int
    repair_points: int = 0
    boat_attacks: int = 0

    def contribution_points(self) -> int:
        return self.fame + self.extra_points

    @staticmethod
    def from_api_dict(d: Any) -> Optional["RiverRaceParticipantView"]:
        if not isinstance(d, dict):
            return None
        tag = normalize_tag(d.get("tag", "") or "")
        name = str(d.get("name", "") or "")
        fame = _rr_nonneg_int(d.get("fame") or d.get("Fame"))
        du = _rr_nonneg_int(d.get("decksUsed"))
        dut = _rr_nonneg_int(d.get("decksUsedToday"))
        rep = _rr_nonneg_int(d.get("repairPoints"))
        boat_n = _rr_nonneg_int(d.get("boatAttacks"))
        extra = 0
        for k in PARTICIPANT_EXTRA_POINT_KEYS:
            if k in d:
                extra += _rr_nonneg_int(d.get(k))
        return RiverRaceParticipantView(
            tag=tag,
            name=name,
            fame=fame,
            decks_used=du,
            decks_used_today=dut,
            extra_points=extra,
            repair_points=rep,
            boat_attacks=boat_n,
        )


def river_race_participants_dedupe_by_tag(participants):
    """
    Один запис на гравця (за нормалізованим tag).

    У currentriverrace/логу інколи прилітають дублікати одного й того ж тега в participants[];
    тоді len(participants) може сильно перевищувати розмір клану (наприклад 285 замість ≤50),
    а суми fame/decksUsed подвоюються. Для статистики лишаємо «найкращий» рядок на тег
    (більший decksUsed; при рівності — більший decksUsedToday).
    """
    if not participants:
        return []
    best = {}
    for p in participants:
        if not p.tag:
            continue
        cur = best.get(p.tag)
        if cur is None:
            best[p.tag] = p
            continue
        du = int(p.decks_used or 0)
        cdu = int(cur.decks_used or 0)
        if du > cdu:
            best[p.tag] = p
        elif du == cdu and int(p.decks_used_today or 0) >= int(cur.decks_used_today or 0):
            best[p.tag] = p
    return list(best.values())


# Оцінка «мінімум слави на колоду» для fallback, коли decksUsed=0, а внесок у гонку є.
_RR_CONTRIB_PER_DECK_EST = 160


def river_race_week_decks_by_tag_from_participants(participants, *, cap: int) -> dict:
    """
    Відіграні колоди за тиждень на гравця (пропуски, нижня таблиця «минулий тиждень»).

    Для одного тега кілька рядків participants[]: дублікати з однаковим decksUsed → один модуль;
    різні decksUsed (вихід/повернення) → сума, обмежено cap.

    Якщо після цього decksUsed лишається 0, але є fame/extra (contribution_points), оцінюємо
    колоди з макс. внеску по рядках тега — API інколи лишає 0 колод при ненульовій славі.
    """
    rows_by_tag: dict = {}
    for p in participants:
        if not p.tag:
            continue
        rows_by_tag.setdefault(p.tag, []).append(p)
    out: dict = {}
    for t, rows in rows_by_tag.items():
        vals = [_rr_nonneg_int(p.decks_used) for p in rows]
        if not vals:
            du = 0
        elif len(vals) == 1:
            du = min(cap, vals[0])
        elif len(set(vals)) == 1:
            du = min(cap, vals[0])
        else:
            du = min(cap, sum(vals))
        if du <= 0:
            mc = max((p.contribution_points() for p in rows), default=0)
            if mc > 0:
                du = min(cap, max(1, (mc + 80) // _RR_CONTRIB_PER_DECK_EST))
        raw_mx = max(vals, default=0)
        out[t] = min(cap, max(du, raw_mx))
    return out


def river_race_log_items_same_week(items: Any, race: Any) -> list:
    """
    Усі елементи items[] riverracelog з тим самим seasonId і sectionIndex, що й race.
    Інколи для одного тижня прилітає кілька знімків — беремо макс. колод по гравцю між ними.
    """
    if not isinstance(race, dict):
        return []
    sk = river_race_season_id_key(race.get("seasonId"))
    try:
        sec = int(race.get("sectionIndex") or 0)
    except (TypeError, ValueError):
        sec = 0
    out: list = []
    if not isinstance(items, list):
        return [race]
    for it in items:
        if not isinstance(it, dict):
            continue
        if river_race_season_id_key(it.get("seasonId")) != sk:
            continue
        try:
            si = int(it.get("sectionIndex") or 0)
        except (TypeError, ValueError):
            continue
        if si != sec:
            continue
        out.append(it)
    return out if out else [race]


def river_race_participants_for_clan_in_race(race: Any, clan_tag_norm: str):
    """Сирий список participants[] нашого клану з одного запису гонки (standings)."""
    if not isinstance(race, dict) or not clan_tag_norm:
        return []
    for st in race.get("standings") or []:
        v = RiverRaceClanStandingView.from_api_entry(st)
        if v and v.tag == clan_tag_norm:
            return list(v.participants)
    return []


def river_race_max_raw_decks_for_tag_in_race_group(race: Any, tag_norm: str) -> int:
    """
    Максимум decksUsed для тега серед усіх кланів standings цього тижня.
    Якщо гравець тимчасово був в іншому клані тієї ж гонки, фінальний знімок «нашого» клану
    може мати 0 колод, а інший клан у тому ж race — ненульові (рідко, але для пропусків це важливо).
    """
    if not isinstance(race, dict) or not tag_norm:
        return 0
    mx = 0
    for st in race.get("standings") or []:
        v = RiverRaceClanStandingView.from_api_entry(st)
        if not v:
            continue
        for p in v.participants:
            if p.tag == tag_norm:
                mx = max(mx, _rr_nonneg_int(p.decks_used))
    return mx


def river_race_resolved_week_decks_for_misses(
    races: list,
    clan_tag_norm: str,
    roster_tags: Any,
    *,
    cap: int,
) -> dict:
    """
    Оцінка відіграних колод за тиждень на гравця для звіту пропусків:
    між знімками одного тижня — max; плюс max(raw decksUsed) по всій групі гонки на тег.
    """
    roster = roster_tags if isinstance(roster_tags, set) else set(roster_tags or [])
    best: dict = {}
    for r in races:
        parts = river_race_participants_for_clan_in_race(r, clan_tag_norm)
        if parts:
            loc = river_race_week_decks_by_tag_from_participants(parts, cap=cap)
            for t, du in loc.items():
                best[t] = max(best.get(t, 0), du)
    for r in races:
        for t in roster:
            mxg = river_race_max_raw_decks_for_tag_in_race_group(r, t)
            if mxg > 0:
                best[t] = max(best.get(t, 0), min(cap, mxg))
    return best


@dataclass
class RiverRaceClanStandingView:
    """
    Клан у гонці річки: або елемент currentriverrace.clans[], або clan всередині
    riverracelog.standings[] (RiverRaceStanding: rank, trophyChange, clan).
    """

    raw_outer: Dict[str, Any]
    clan_obj: Dict[str, Any]
    name: str
    tag: str
    period_points: Any
    clan_score: Any
    clan_fame: Any
    repair_points: int
    participants: List[RiverRaceParticipantView]
    first_participant_raw_keys: Optional[Tuple[str, ...]] = None

    @staticmethod
    def from_api_entry(entry: Any) -> Optional["RiverRaceClanStandingView"]:
        if not isinstance(entry, dict):
            return None
        clan_obj = _rr_clan_obj(entry)
        name = clan_obj.get("name", entry.get("name", "?"))
        tag = normalize_tag(clan_obj.get("tag", entry.get("tag", "")))
        participants_raw = clan_obj.get("participants", entry.get("participants", [])) or []
        fp_keys: Optional[Tuple[str, ...]] = None
        if participants_raw and isinstance(participants_raw[0], dict):
            fp_keys = tuple(sorted(participants_raw[0].keys()))
        pviews: List[RiverRaceParticipantView] = []
        for p in participants_raw:
            pv = RiverRaceParticipantView.from_api_dict(p)
            if pv is not None:
                pviews.append(pv)
        period_points = clan_obj.get("periodPoints", entry.get("periodPoints"))
        clan_score = clan_obj.get("clanScore", entry.get("clanScore"))
        clan_fame = (
            clan_obj.get("fame")
            or clan_obj.get("Fame")
            or entry.get("fame")
            or entry.get("Fame")
        )
        repair_pts = _rr_nonneg_int(clan_obj.get("repairPoints", entry.get("repairPoints", 0)))
        return RiverRaceClanStandingView(
            raw_outer=entry,
            clan_obj=clan_obj,
            name=name,
            tag=tag,
            period_points=period_points,
            clan_score=clan_score,
            clan_fame=clan_fame,
            repair_points=repair_pts,
            participants=pviews,
            first_participant_raw_keys=fp_keys,
        )

    def sum_participant_contribution(self) -> int:
        return sum(p.contribution_points() for p in self.participants)

    def sum_participant_fame_only(self) -> int:
        """Сума лише fame учасників (без boatBattle*), для /cw_stats — ближче до рядка «середнє» у клієнті."""
        return sum(int(p.fame or 0) for p in self.participants)

    def sum_participant_extra(self) -> int:
        return sum(p.extra_points for p in self.participants)

    def sum_participant_repair_points(self) -> int:
        return sum(p.repair_points for p in self.participants)

    def decks_used_total(self) -> int:
        return sum(p.decks_used for p in self.participants)

    def decks_used_today_total(self) -> int:
        return sum(p.decks_used_today for p in self.participants)


def _cw_stats_debug_dump_focus_clan_json(race_data: Any, focus_tag_norm: str) -> None:
    """Фрагмент сирого JSON одного клану з currentriverrace (без токенів)."""
    if not CW_STATS_DEBUG or not isinstance(race_data, dict) or not focus_tag_norm:
        return
    for c in race_data.get("clans") or []:
        if not isinstance(c, dict):
            continue
        co = _rr_clan_obj(c)
        if normalize_tag(co.get("tag", c.get("tag", ""))) != focus_tag_norm:
            continue
        try:
            snippet = json.dumps(c, ensure_ascii=False)[:2000]
            logger.info("cw_stats raw clan JSON (truncated): %s", snippet)
        except Exception as e:
            logger.info("cw_stats raw clan JSON dump failed: %s", e)
        return


# --- АНАЛІТИКА З ДВОМА ПОКАЗНИКАМИ: ANALYTICS ТА PAYOUT ---
