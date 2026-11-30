"""
Тижневий звіт альянсу PROSTIR | UA: результати КВ за останній завершений тиждень.
Медалі — у масштабі RoyaleAPI (сума fame учасників, напр. 139.550).
Місце в Україні — за загальними кубками КВ (офіційний рейтинг locations/…/rankings/clanwars).
"""

from __future__ import annotations

import html
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .alliance import display_name as alliance_display_name, ladder_for_clan
from .clan_api import _api_get_json, api_request, clan_info_request, normalize_tag
from .display_names import escape_player_name_html
from .i18n import tr
from .river_race import (
    RiverRaceClanStandingView,
    river_race_participants_dedupe_by_tag,
)
from .sync_cw import (
    _cw_colo_sections_for_clan_log,
    _cw_race_is_colosseum_week_from_log,
)

ALLIANCE_WEEKLY_MAX_DECKS = 800
UKRAINE_LOCATION_ID = 57000246
UKRAINE_CW_RANK_MAX_PAGES = 8  # до ~400 кланів у рейтингу КВ України

_RANK_EMOJI = ("1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟")

_CLAN_EMOJI = {
    "GQ9VJUCU": "👑",
    "28UQL8QP": "🔥",
    "LQCVJ899": "⚡",
    "LUCQCYQG": "🦅",
    "LVYCP9J0": "🛡",
}


def alliance_cw_clans(clan_tag):
    """Клани з КВ у альянсі ЦЬОГО клану (академія без КВ не рахується)."""
    out = []
    for tier in ladder_for_clan(clan_tag):
        if tier.get("skip_cw"):
            continue
        out.append(tier)
    return out


def _fmt_dot_thousands(n: int) -> str:
    """139550 → 139.550 (як у RoyaleAPI / зведеннях CR)."""
    n = int(n or 0)
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    groups: List[str] = []
    while s:
        groups.insert(0, s[-3:])
        s = s[:-3]
    return sign + ".".join(groups)


def _trophy_change_str(tc) -> str:
    try:
        v = int(tc or 0)
    except (TypeError, ValueError):
        return "+0"
    return f"+{v}" if v > 0 else str(v)


def _rank_trend_icon(cur_rank: Optional[int], prev_rank: Optional[int]) -> str:
    if cur_rank is None or prev_rank is None:
        return "➖"
    if cur_rank < prev_rank:
        return "🔼"
    if cur_rank > prev_rank:
        return "🔽"
    return "➖"


def _alliance_rank_by_trophies(
    rows: List["AllianceClanWeekRow"],
    *,
    cur_by_tag: Optional[Dict[str, "AllianceClanWeekRow"]] = None,
) -> dict:
    """tag → місце 1..N серед кланів альянсу за кубками КВ (ієрархія в Україні)."""
    def _trophies(r: AllianceClanWeekRow) -> int:
        if cur_by_tag is not None:
            cur = cur_by_tag.get(r.tag)
            if cur is not None and cur is not r:
                return int(cur.cw_trophies or 0) - int(cur.trophy_change or 0)
        return int(r.cw_trophies or 0)

    ordered = sorted(
        rows,
        key=lambda r: (
            -_trophies(r),
            r.ukraine_rank if r.ukraine_rank is not None else 9999,
            r.name.lower(),
        ),
    )
    return {r.tag: i + 1 for i, r in enumerate(ordered)}


def _medals_from_week_view(view) -> int:
    """Золоті медалі тижня (RoyaleAPI) = сума fame учасників без ×8."""
    return max(0, int(view.sum_participant_fame_only() or 0))


@dataclass
class AllianceClanWeekRow:
    tag: str
    name: str
    medals: int = 0
    decks_used: int = 0
    cw_trophies: int = 0
    members: Optional[int] = None  # гравців у клані зараз (07.10.2026: «кількість гравців після назви»)
    trophy_change: int = 0
    ukraine_rank: Optional[int] = None
    race_rank: Optional[int] = None
    top_players: List[tuple] = field(default_factory=list)  # (name, score) — усі з макс. результатом тижня
    season_id: Optional[int] = None
    section_index: Optional[int] = None
    is_colosseum: bool = False
    error: Optional[str] = None


def _standing_for_clan(race: dict, clan_norm: str):
    for st in race.get("standings") or []:
        v = RiverRaceClanStandingView.from_api_entry(st)
        if v and v.tag == clan_norm:
            return st, v
    return None, None


def _top_players_from_view(view) -> List[tuple]:
    """Усі гравці з найвищим результатом тижня (нічиї на 1-му місці)."""
    parts = river_race_participants_dedupe_by_tag(view.participants)
    if not parts:
        return []
    best_score = max(p.contribution_points() for p in parts)
    if best_score <= 0:
        return []
    tops = []
    for p in parts:
        sc = p.contribution_points()
        if sc == best_score:
            tops.append((p.name or p.tag or "?", sc))
    tops.sort(key=lambda x: x[0].lower())
    return tops


def _last_week_view_for_clan(clan_norm: str, *, week_offset: int = 0):
    """
    Повертає (race, standing, view, items). items потрібні, щоб визначити, який
    тиждень сезону був колізеєм: його номер плаває (4-й або 5-й тиждень), і без
    усього логу сезону це не порахувати. Ліміт 25 — API все одно віддає ~10.
    """
    log = api_request("riverracelog", params={"limit": 25}, clan_tag=clan_norm)
    items = (log or {}).get("items") or (log or {}).get("item") or []
    if not isinstance(items, list) or len(items) <= week_offset:
        return None, None, None, []
    race = items[week_offset]
    if not isinstance(race, dict):
        return None, None, None, items
    st, view = _standing_for_clan(race, clan_norm)
    if not view:
        return None, None, None, items
    return race, st, view, items


def build_ukraine_cw_trophy_ranks(required_tags: set) -> Dict[str, int]:
    """
    Місце в Україні за кубками КВ (clanScore) — офіційний API rankings/clanwars.
    Пагінує, поки не знайде всі required_tags або не вичерпає ліміт сторінок.
    """
    need = {normalize_tag(t) for t in (required_tags or set()) if normalize_tag(t)}
    if not need:
        return {}
    ranks: Dict[str, int] = {}
    after = None
    for _ in range(UKRAINE_CW_RANK_MAX_PAGES):
        params = {"limit": 50}
        if after:
            params["after"] = after
        data = _api_get_json(
            f"locations/{UKRAINE_LOCATION_ID}/rankings/clanwars",
            params=params,
            log_context="ukraine_clanwar_rankings",
        )
        if not data:
            break
        for it in data.get("items") or []:
            t = normalize_tag(it.get("tag", ""))
            if t not in need or t in ranks:
                continue
            try:
                r = int(it.get("rank") or 0)
            except (TypeError, ValueError):
                r = 0
            if r > 0:
                ranks[t] = r
        if need.issubset(ranks.keys()):
            break
        after = (data.get("paging") or {}).get("cursors", {}).get("after")
        if not after:
            break
    return ranks


# Рейтинг України міняється повільно, а приймальня шле привітання при кожному вході —
# без кешу це до 8 сторінок API на кожного новачка.
_UA_RANKS_CACHE: Dict[str, object] = {"ts": 0.0, "ranks": {}}
_UA_RANKS_CACHE_TTL = 1800  # 30 хв


def ukraine_cw_trophy_ranks_cached(required_tags: set) -> Dict[str, int]:
    """Місця в Україні за кубками КВ із кешем; при помилці віддає останні відомі."""
    need = {normalize_tag(t) for t in (required_tags or set()) if normalize_tag(t)}
    cached = dict(_UA_RANKS_CACHE.get("ranks") or {})
    fresh = (time.time() - float(_UA_RANKS_CACHE.get("ts") or 0)) < _UA_RANKS_CACHE_TTL
    if fresh and need.issubset(cached.keys()):
        return cached
    try:
        ranks = build_ukraine_cw_trophy_ranks(need)
    except Exception:
        return cached
    if ranks:
        merged = {**cached, **ranks}
        _UA_RANKS_CACHE["ranks"] = merged
        _UA_RANKS_CACHE["ts"] = time.time()
        return merged
    return cached


def fetch_alliance_clan_week_row(
    tier: dict,
    *,
    week_offset: int = 0,
    ukraine_ranks: Optional[Dict[str, int]] = None,
) -> AllianceClanWeekRow:
    """
    week_offset=0 — останній завершений тиждень у riverracelog;
    week_offset=1 — попередній (для тренду місця в альянсі).
    """
    tag = normalize_tag(tier.get("tag"))
    name = tier.get("name") or tag
    row = AllianceClanWeekRow(tag=tag, name=name)
    if not tag:
        row.error = "no_tag"
        return row

    race, st, view, log_items = _last_week_view_for_clan(tag, week_offset=week_offset)
    if not view or not race:
        row.error = "no_log" if not race else "not_in_race"
        return row

    row.medals = _medals_from_week_view(view)
    row.decks_used = int(view.decks_used_total() or 0)
    info = clan_info_request(tag)
    row.cw_trophies = int((info or {}).get("clanWarTrophies") or 0)
    if (info or {}).get("members") is not None:
        row.members = int(info["members"])
    if st:
        try:
            row.trophy_change = int(st.get("trophyChange") or 0)
        except (TypeError, ValueError):
            row.trophy_change = 0
        try:
            row.race_rank = int(st.get("rank") or 0) or None
        except (TypeError, ValueError):
            row.race_rank = None
    row.season_id = race.get("seasonId")
    try:
        row.section_index = int(race.get("sectionIndex") or 0)
    except (TypeError, ValueError):
        row.section_index = 0
    row.is_colosseum = _cw_race_is_colosseum_week_from_log(
        race, _cw_colo_sections_for_clan_log(log_items, tag)
    )
    row.top_players = _top_players_from_view(view)
    if week_offset == 0 and ukraine_ranks:
        row.ukraine_rank = ukraine_ranks.get(tag)
    return row


def _fetch_alliance_week_rows(clan_tag) -> tuple:
    tiers = alliance_cw_clans(clan_tag)
    extra = {normalize_tag(t["tag"]) for t in tiers}
    ukraine_ranks = build_ukraine_cw_trophy_ranks(extra)

    cur_rows: List[AllianceClanWeekRow] = []
    prev_rows: List[AllianceClanWeekRow] = []

    def _job_cur(tier):
        return fetch_alliance_clan_week_row(tier, week_offset=0, ukraine_ranks=ukraine_ranks)

    def _job_prev(tier):
        return fetch_alliance_clan_week_row(tier, week_offset=1)

    with ThreadPoolExecutor(max_workers=min(6, len(tiers) or 1)) as ex:
        futs_cur = {ex.submit(_job_cur, t): t for t in tiers}
        futs_prev = {ex.submit(_job_prev, t): t for t in tiers}
        for fut in as_completed(futs_cur):
            cur_rows.append(fut.result())
        for fut in as_completed(futs_prev):
            prev_rows.append(fut.result())

    return cur_rows, prev_rows, ukraine_ranks


def format_alliance_weekly_report(clan_tag, *, lang: str = "uk") -> Optional[str]:
    """
    HTML-звіт у стилі тижневого зведення альянсу (медалі, колоди, MVP, місце в UA).

    Клан у аргументі каже, ЧИЙ альянс зводимо: команду дають у чаті клану.
    """
    cur_rows, prev_rows, _ukr = _fetch_alliance_week_rows(clan_tag)
    ok_rows = [r for r in cur_rows if not r.error and r.medals > 0]
    if not ok_rows:
        return None

    meta = ok_rows[0]
    week_num = int(meta.section_index or 0) + 1
    sid = meta.season_id if meta.season_id is not None else "?"
    week_kind_label = (
        tr(lang, "Колізей", "Colosseum")
        if meta.is_colosseum
        else tr(lang, "Річкова гонка", "River Race")
    )
    week_kind_emoji = "🏛️" if meta.is_colosseum else "⚔️"

    cur_ranks = _alliance_rank_by_trophies(ok_rows)
    prev_ok = [r for r in prev_rows if not r.error and r.medals > 0]
    cur_by_tag = {r.tag: r for r in ok_rows}
    prev_ranks = (
        _alliance_rank_by_trophies(prev_ok, cur_by_tag=cur_by_tag) if prev_ok else {}
    )

    ordered = sorted(
        ok_rows,
        key=lambda r: (
            cur_ranks.get(r.tag, 99),
            r.ukraine_rank if r.ukraine_rank is not None else 9999,
        ),
    )

    alliance_name = html.escape(alliance_display_name())
    title = tr(
        lang,
        f"🇺🇦 <b>{alliance_name}</b> — підсумок тижня",
        f"🇺🇦 <b>{alliance_name}</b> — weekly summary",
    )
    sub = tr(
        lang,
        f"{week_kind_emoji} {week_kind_label} · Сезон {html.escape(str(sid))}, тиждень {week_num}",
        f"{week_kind_emoji} {week_kind_label} · Season {html.escape(str(sid))}, week {week_num}",
    )
    lines = [title, sub, ""]

    for i, row in enumerate(ordered):
        rank_emoji = _RANK_EMOJI[i] if i < len(_RANK_EMOJI) else f"{i + 1}."
        emoji = _CLAN_EMOJI.get(row.tag, "🔗")
        trend = _rank_trend_icon(
            cur_ranks.get(row.tag),
            prev_ranks.get(row.tag),
        )
        display_name = html.escape(row.name)
        if row.tag == normalize_tag("GQ9VJUCU"):
            display_name = display_name.upper()

        count = f" · 👥 {row.members}/50" if row.members is not None else ""
        lines.append(f"{trend}{rank_emoji} {emoji} <b>{display_name}</b>{count}")
        trophy_line = f"🏆 {row.cw_trophies}({_trophy_change_str(row.trophy_change)})"
        if row.ukraine_rank:
            trophy_line += tr(
                lang,
                f"  ·  🇺🇦 <b>#{row.ukraine_rank}</b> в Україні",
                f"  ·  🇺🇦 <b>#{row.ukraine_rank}</b> in Ukraine",
            )
        lines.append(trophy_line)
        lines.append(f"🥇 {_fmt_dot_thousands(row.medals)}")
        lines.append(f"🃏 {row.decks_used}/{ALLIANCE_WEEKLY_MAX_DECKS}")
        if row.top_players:
            for pname, score in row.top_players:
                safe = escape_player_name_html(pname)
                lines.append(f"👤 {safe} — {_fmt_dot_thousands(score)}")
        else:
            lines.append(
                tr(lang, "👤 <i>немає даних по гравцях</i>", "👤 <i>no player data</i>")
            )
        lines.append("")

    failed = [r for r in cur_rows if r.error]
    if failed:
        lines.append(
            tr(
                lang,
                "<i>⚠️ Без даних з API:</i> "
                + ", ".join(html.escape(r.name) for r in failed),
                "<i>⚠️ No API data:</i> "
                + ", ".join(html.escape(r.name) for r in failed),
            )
        )

    return "\n".join(lines).rstrip()
