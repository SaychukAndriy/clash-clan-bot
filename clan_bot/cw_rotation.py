"""
Ротація: /rotation — один клан (чат соруків); /rotation_all — весь альянс (макс. 2↑ / 2↓ на клан).
Аналітика як /del_analytics_curr; мін. 2 тижні КВ; TG; вимоги наступного клану (трофеї + CL).
"""

import html
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from .alliance import ladder_for_clan
from .analytics import get_del_analytics_curr_stats, rating_row_per_week
# Приватні імена — лише явним імпортом: `import *` їх не тягне (див. CLAUDE.md).
from .analytics import _riverracelog_items
from . import archive_store
from .clan_api import (
    _is_collection_level,
    api_request,
    clan_info_request,
    get_player_collection_level,
    get_player_king_level,
    normalize_tag,
)
from .river_race import (
    _rr_clan_obj,
    river_race_participants_dedupe_by_tag,
    river_race_season_id_key,
    river_race_season_ids_equal,
    RiverRaceClanStandingView,
)
from .config_runtime import CLAN_TAG
from .display_names import escape_player_name_html
from .i18n import tr
from .templates_db import db

PROMOTE_MIN_ANALYTICS = 175.0
DEMOTE_PRIMARY_MAX = 150.0   # спочатку ≤150
DEMOTE_FALLBACK_MAX = 155.0  # якщо нікого ≤150 — тоді ≤155
# Якщо й у ≤155 нікого — прогресивно розширюємо: ≤160, потім ≤170.
DEMOTE_FALLBACK_THRESHOLDS = (DEMOTE_PRIMARY_MAX, DEMOTE_FALLBACK_MAX, 160.0, 170.0)
DEMOTE_MAX_CONSIDERED = DEMOTE_FALLBACK_THRESHOLDS[-1]
MIN_WEEKS_PLAYED = 2
LEADERSHIP_ROLES = {"leader", "coleader"}

# Підвищення до старійшини — оцінюється слава за ТИЖДЕНЬ у межах поточного сезону КВ.
# Стеля гравця за тиждень — 16 колод × 225 слави = 3600, тож 3200 це ~89% максимуму.
PROMOTE_ELDER_SINGLE_WEEK_FAME = 3200
PROMOTE_ELDER_REPEAT_WEEK_FAME = 3000
PROMOTE_ELDER_REPEAT_WEEKS_NEEDED = 2
# Кандидат — лише рядовий. Перевіряємо ДОЗВОЛЕНУ роль, а не список заборонених:
# в API Clash Royale старійшина зветься "elder", але в Clash of Clans те саме
# звання — "admin", і якби Supercell колись віддав таку назву, чорний список
# мовчки пропустив би старійшин у список на підвищення.
PROMOTABLE_ROLE = "member"
ALLIANCE_MAX_PROMOTE = 2
ALLIANCE_MAX_DEMOTE = 2
ALLIANCE_SECTION_SEP = "━━━━━━━━━━━━━━━"

_CLAN_ROTATION_EMOJI = {
    normalize_tag(CLAN_TAG): "👑",
    "28UQL8QP": "🔥",
    "LQCVJ899": "⚡",
    "LUCQCYQG": "🦅",
    "LVYCP9J0": "🛡",
}


def _player_king(row, member_m, p_db):
    tag = normalize_tag((row or {}).get("tag") or (p_db or {}).get("tag") or "")
    if not tag and member_m:
        tag = normalize_tag(member_m.get("tag", ""))
    return get_player_king_level(tag, member_dict=member_m, p_db=p_db)


def _clan_rotation_title(tier, members_data=None):
    tag = normalize_tag(tier["tag"])
    emoji = _CLAN_ROTATION_EMOJI.get(tag, "🔗")
    name = tier["name"]
    if tag == normalize_tag(CLAN_TAG):
        name = name.upper()
    count = _clan_member_count_label(members_data)
    return f"{emoji} <b>{html.escape(name)}</b> | {count}"


def _clan_member_count_label(members_data, max_members=50):
    if not members_data:
        return f"?/{max_members}"
    n = len(members_data.get("items") or [])
    return f"{n}/{max_members}"


# Сходинки більше не глобальні: у кожного альянсу свої, тож їх передають
# аргументом. Доти тут читався «єдиний альянс» — і з появою другого ротація
# його кланів мовчки радила б переводити людей у чужі клани.
def _ladder_index_for_tag(clan_tag, ladder):
    norm = normalize_tag(clan_tag)
    for i, tier in enumerate(ladder):
        if normalize_tag(tier["tag"]) == norm:
            return i
    return None


def _group_for_index(idx, ladder):
    return ladder[idx].get("group", idx)


def _tiers_in_adjacent_group(clan_idx, ladder, *, higher):
    """
    Кілька кланів можуть стояти на одній сходинці ("group") — рівні між собою,
    без підвищення/пониження один в одного. Повертає всі клани СУСІДНЬОЇ групи
    (вище, якщо higher=True, інакше нижче) — може бути 0, 1 або кілька кланів.
    """
    if clan_idx < 0 or clan_idx >= len(ladder):
        return []
    cur_group = _group_for_index(clan_idx, ladder)
    groups = {t.get("group", i) for i, t in enumerate(ladder)}
    if higher:
        candidates = sorted(g for g in groups if g > cur_group)
    else:
        candidates = sorted((g for g in groups if g < cur_group), reverse=True)
    if not candidates:
        return []
    target_group = candidates[0]
    return [t for i, t in enumerate(ladder) if t.get("group", i) == target_group]


def _pick_target_tier(tiers):
    """Якщо на сходинці кілька кланів — береться той, де зараз більше вільних місць."""
    if not tiers:
        return None
    if len(tiers) == 1:
        return tiers[0]
    best, best_count = None, None
    for t in tiers:
        md = api_request("members", clan_tag=normalize_tag(t["tag"]))
        count = len((md or {}).get("items") or [])
        if best_count is None or count < best_count:
            best, best_count = t, count
    return best or tiers[0]


def _royaleapi_clan_link(tag, label="RA"):
    t = normalize_tag(tag)
    return f"<a href='https://royaleapi.com/clan/{t}'>{html.escape(label)}</a>"


def _royaleapi_player_name_link(tag, name_html):
    t = normalize_tag(tag)
    return f"<a href='https://royaleapi.com/player/{t}'>{name_html}</a>"


def _player_tg_handle(p_db):
    tg_raw = (p_db or {}).get("tg")
    if not tg_raw:
        return None
    m = re.search(r"@([a-zA-Z0-9_]+)", str(tg_raw))
    handle = m.group(1) if m else str(tg_raw).strip().lstrip("@").split()[0].rstrip("(")
    if not handle:
        return None
    return f"@{handle}"


def _members_map(members_data):
    if not members_data:
        return {}
    return {
        normalize_tag(m.get("tag", "")): m
        for m in members_data.get("items", []) or []
        if m.get("tag")
    }


def _member_trophies(tag, members_map):
    m = members_map.get(normalize_tag(tag)) or {}
    return int(m.get("trophies", 0) or 0)


def _promote_requirements(tier, next_tier):
    """
    Вимоги для підвищення з `tier` — лише Collection Level.

    Рівень короля і кубки не перевіряємо:
    - рівень (expLevel) у Clash — 70, це майже максимум, і він відсікав гравців,
      яких за грою давно час підвищувати; орієнтуємось на CL, як і соруки;
    - кубки з /members — це арені-трофеї (5000–9000) проти порогу 2650, тобто
      фільтр, який не відсіює взагалі нікого.

    Планку CL можна перевизначити для конкретного клану полем
    rotation_promote_min_mastery (Defenders і Black Eagles — 1750, бо після
    зрівняння цих двох кланів між ними й Clash не лишилось проміжної сходинки).
    Вимоги приймальні це все не зачіпає — там свої константи.
    """
    if not next_tier:
        return None
    min_cl = next_tier.get("min_mastery")
    override = tier.get("rotation_promote_min_mastery") if tier else None
    if override is not None:
        min_cl = override
    try:
        min_cl = int(min_cl or 0)
    except (TypeError, ValueError):
        min_cl = 0
    return {"min_mastery": min_cl, "min_trophies": 0, "min_king": 0}


def _meets_tier(trophies, king, collection_level, tier):
    min_tr = int(tier.get("min_trophies") or 0)
    if min_tr and trophies < min_tr:
        return False
    min_k = int(tier.get("min_king") or 0)
    if min_k and king < min_k:
        return False
    min_m = int(tier.get("min_mastery") or 0)
    if min_m and _is_collection_level(collection_level) and collection_level < min_m:
        return False
    return True


def _format_player_line(r, lang):
    """
    Клан-призначення в рядку не пишемо: сходинки з кількох рівних кланів роблять
    його неоднозначним, та й рішення «кого куди» все одно за соруками. Лишається
    те, за чим це рішення ухвалюють.

    «анал» — слава на колоду (як грає, коли грає), «за тижд.» — слава на один
    зіграний тиждень (скільки реально приносить клану). Це різні числа: гравець
    може мати відмінну аналітику й водночас недограні колоди.
    """
    name_link = _royaleapi_player_name_link(r["tag"], r["name"])
    cl = int(r.get("cl") or 0)
    cl_txt = f"CL {cl}" if cl > 0 else "CL ?"
    anal_lbl = tr(lang, "анал", "avg")
    week_lbl = tr(lang, "за тижд.", "per week")
    per_week = int(round(float(r.get("per_week") or 0)))
    return (
        f"- {r['tg']} {name_link} · {anal_lbl} <b>{r['analytics']:.1f}</b>"
        f" · {week_lbl} <b>{per_week}</b> · {cl_txt}"
    )


def _rotation_rules_line(lang, *, alliance=False):
    demote_rule = tr(
        lang,
        f"↓ ≤{DEMOTE_PRIMARY_MAX:.0f} (розширюється до ≤{DEMOTE_MAX_CONSIDERED:.0f}, якщо нікого нижче)",
        f"↓ ≤{DEMOTE_PRIMARY_MAX:.0f} (widens up to ≤{DEMOTE_MAX_CONSIDERED:.0f} if nobody lower)",
    )
    rules = (
        f"↑ ≥{PROMOTE_MIN_ANALYTICS:.0f} · {demote_rule} · "
        f"{tr(lang, f'мін. {MIN_WEEKS_PLAYED} тиж.', f'min {MIN_WEEKS_PLAYED} weeks')} · TG"
    )
    if alliance:
        cap = tr(lang, "макс. 2↑ / 2↓ на клан", "max 2↑ / 2↓ per clan")
        rules = f"{rules} · {cap}"
    return rules


def _rotation_header(lang, *, alliance=False, single_clan=False):
    rules = _rotation_rules_line(lang, alliance=alliance)
    if alliance:
        return (
            f"⚔️ <b>{tr(lang, 'РОТАЦІЯ АЛЬЯНСУ', 'ALLIANCE ROTATION')}</b>\n"
            f"<i>{rules}</i>\n"
        )
    if single_clan:
        return (
            f"🔄 <b>{tr(lang, 'РОТАЦІЯ КЛАНУ', 'CLAN ROTATION')}</b>\n"
            f"<i>{rules}</i>\n"
        )
    return (
        f"🔄 <b>{tr(lang, 'РОТАЦІЯ', 'ROTATION')}</b>\n"
        f"<i>{rules}</i>\n"
    )


def _pick_demote_rows(candidates, max_demote=None):
    """
    Прогресивне розширення порогу: спочатку ≤150; якщо нікого — ≤155; потім ≤160; потім ≤170.
    Зупиняємось на першому порозі, де є хоч один кандидат.
    candidates: уже відфільтровані (TG, тижні), analytics <= DEMOTE_MAX_CONSIDERED.
    """
    pool = []
    for threshold in DEMOTE_FALLBACK_THRESHOLDS:
        pool = [c for c in candidates if c["analytics"] <= threshold]
        if pool:
            break
    pool.sort(key=lambda x: (x["analytics"], x["name"].lower()))
    if max_demote is not None:
        pool = pool[:max_demote]
    return pool


def _clan_section_lines(tier, members_data=None, *, with_separators=True):
    """
    Перший клан сходинки відкриває блок розділювачем; наступні клани тієї ж
    сходинки йдуть просто назвою — так видно, що вони рівні між собою.
    """
    title = _clan_rotation_title(tier, members_data)
    if with_separators:
        return [ALLIANCE_SECTION_SEP, title, ""]
    return [title]


def _clan_rotation_rows(clan_idx, tier, ladder, max_promote=None, max_demote=None):
    """
    Кандидати на ↑/↓ для клану: (promote_rows, demote_rows, members_data, next_tier).

    Винесено з _build_clan_rotation_block, щоб чернетка тексту ротації показувала
    рівно тих самих людей, що й сам звіт, а не рахувала їх за власною копією правил.
    members_data = None означає, що API не віддало склад.
    """
    tag = normalize_tag(tier["tag"])
    next_tier = _pick_target_tier(_tiers_in_adjacent_group(clan_idx, ladder, higher=True))
    promote_req = _promote_requirements(tier, next_tier)

    members_data = api_request("members", clan_tag=tag)
    if tier.get("skip_cw"):
        return [], [], members_data, next_tier
    stats, _ = get_del_analytics_curr_stats(tag, skip_current_race=False)
    if not stats:
        return None, None, members_data, next_tier

    members_by_tag = _members_map(members_data)
    promote_rows = []
    demote_candidates = []

    for row in stats:
        ptag = normalize_tag(row.get("tag", ""))
        if not ptag:
            continue
        weeks = int(row.get("weeks_played") or 0)
        if weeks < MIN_WEEKS_PLAYED:
            continue
        p_db = (db.get("players") or {}).get(ptag) or {}
        tg = _player_tg_handle(p_db)
        if not tg:
            continue
        member_m = members_by_tag.get(ptag)
        role = str((member_m or {}).get("role") or "").lower()
        if role in LEADERSHIP_ROLES:
            continue  # соруків/главу не пропонуємо на ротацію
        analytics = float(row.get("analytics") or 0)
        base_row = {
            "tag": ptag,
            "name": escape_player_name_html(row.get("name") or p_db.get("name") or ptag),
            "tg": tg,
            "analytics": analytics,
            "per_week": rating_row_per_week(row),
            "cl": get_player_collection_level(ptag, member_dict=member_m, p_db=p_db),
            "weeks": weeks, "weeks_total": int(row.get("weeks_total") or 5),   # явка — для приймальні-автомата
            "member_m": member_m,
            "p_db": p_db,
        }
        if analytics >= PROMOTE_MIN_ANALYTICS:
            if not next_tier:
                continue
            king = _player_king(row, member_m, p_db)
            trophies = _member_trophies(ptag, members_by_tag)
            if not _meets_tier(trophies, king, base_row["cl"], promote_req):
                continue
            promote_rows.append(base_row)
        elif analytics <= DEMOTE_MAX_CONSIDERED:
            demote_candidates.append(base_row)

    promote_rows.sort(key=lambda x: (-x["analytics"], x["name"].lower()))
    demote_rows = _pick_demote_rows(demote_candidates, max_demote)
    if max_promote is not None:
        promote_rows = promote_rows[:max_promote]
    return promote_rows, demote_rows, members_data, next_tier


def _build_clan_rotation_block(
    clan_idx, tier, lang, ladder, max_promote=None, max_demote=None, *, with_separators=True
):
    promote_rows, demote_rows, members_data, next_tier = _clan_rotation_rows(
        clan_idx, tier, ladder, max_promote, max_demote
    )
    if tier.get("skip_cw"):
        lines = _clan_section_lines(tier, members_data, with_separators=with_separators)
        lines.append(tr(lang, "<i>без КВ</i>", "<i>no CW</i>"))
        lines.append("")
        return "\n".join(lines)
    if promote_rows is None:
        lines = _clan_section_lines(tier, members_data, with_separators=with_separators)
        lines.append(tr(lang, "<i>немає даних</i>", "<i>no data</i>"))
        lines.append("")
        return "\n".join(lines)

    lines = _clan_section_lines(tier, members_data, with_separators=with_separators)

    if next_tier and promote_rows:
        lines.append(tr(lang, "⬆️ Підвищення:", "⬆️ Promote:"))
        for r in promote_rows:
            lines.append(_format_player_line(r, lang))
    elif next_tier:
        lines.append(
            tr(lang, "⬆️ Підвищення: немає кандидатів", "⬆️ Promote: no candidates")
        )
    else:
        lines.append(tr(lang, "⬆️ Підвищення: верхня сходинка", "⬆️ Promote: top tier"))

    lines.append("")

    if demote_rows:
        lines.append(tr(lang, "⬇️ Пониження:", "⬇️ Demote:"))
        for r in demote_rows:
            lines.append(_format_player_line(r, lang))
    else:
        lines.append(
            tr(lang, "⬇️ Пониження: немає кандидатів", "⬇️ Demote: no candidates")
        )

    lines.append("")
    return "\n".join(lines)


def format_clan_rotation_report(clan_tag, clan_name=None, lang="uk"):
    """Ротація лише для одного клану (чат соруків) — той самий візуал, що альянс."""
    ladder = ladder_for_clan(clan_tag)
    idx = _ladder_index_for_tag(clan_tag, ladder)
    norm = normalize_tag(clan_tag)
    if idx is None:
        tier = {
            "name": clan_name or norm,
            "tag": norm,
            "req_uk": tr(lang, "Клан не в сходинках альянсу", "Clan not in alliance ladder"),
            "req_en": "Clan not in alliance ladder",
            "min_trophies": 0,
        }
        block = _build_clan_rotation_block(-1, tier, lang, ladder, with_separators=False)
        return _rotation_header(lang, single_clan=True) + "\n" + block

    tier = ladder[idx]
    block = _build_clan_rotation_block(idx, tier, lang, ladder, with_separators=False)
    return _rotation_header(lang, single_clan=True) + "\n" + block


def format_alliance_rotation_report(clan_tag, lang="uk"):
    """
    Ротація по всіх кланах альянсу — не більше 2↑ і 2↓ на клан (зверху вниз).

    Клан у аргументі — це не «про кого звіт», а «чий альянс показувати»:
    команду дають у чаті конкретного клану, і сходинки беруться його.
    """
    header = _rotation_header(lang, alliance=True)
    ladder = ladder_for_clan(clan_tag)
    cw_indices = [
        i
        for i, tier in enumerate(ladder)
        if not tier.get("skip_cw")
    ]
    cw_indices.reverse()
    # Клани однієї сходинки йдуть одним блоком: розділювач і рамка — лише у першого
    # клану групи, решта просто продовжують той самий блок. Так видно, що вони рівні.
    group_head = {}
    seen_groups = set()
    for i in cw_indices:
        g = _group_for_index(i, ladder)
        group_head[i] = g not in seen_groups
        seen_groups.add(g)
    blocks = [None] * len(cw_indices)
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {
            pool.submit(
                _build_clan_rotation_block,
                i,
                ladder[i],
                lang,
                ladder,
                ALLIANCE_MAX_PROMOTE,
                ALLIANCE_MAX_DEMOTE,
                with_separators=group_head[i],
            ): pos
            for pos, i in enumerate(cw_indices)
        }
        for fut in as_completed(futures):
            blocks[futures[fut]] = fut.result()
    return header + "\n".join(blocks).rstrip()


def _cw_season_weeks_fame(clan_tag):
    """
    Слава по тижнях ПОТОЧНОГО сезону КВ.

    Повертає (season_id, weeks), де weeks — від першого тижня сезону до останнього:
    [{"section": 0, "fame": {tag: fame}, "live": False}, …].

    riverracelog віддає лише ЗАВЕРШЕНІ тижні, тому живий тиждень доклеюємо з
    currentriverrace: інакше гравець, який набив норму цього тижня, потрапив би в
    список аж після закриття тижня. Слава за тиждень лише зростає, тож живий тиждень
    може додати гравця в список, але ніколи не викине звідти вже заслуженого.
    """
    from .sync_cw import _resolve_cw_season_id  # локально: sync_cw тягне пів пакета

    norm = normalize_tag(clan_tag)
    race_data = api_request("currentriverrace", clan_tag=norm) or {}
    season_id = _resolve_cw_season_id(race_data, clan_tag=norm)
    items = _riverracelog_items(clan_tag=norm) or []
    if season_id is None and items:
        # Сезон не резолвиться — беремо сезон найсвіжішого запису логу.
        season_id = items[0].get("seasonId")

    by_section = {}

    def _merge(section, fame_by_tag, live):
        if not fame_by_tag:
            return
        cur = by_section.setdefault(
            section, {"section": section, "fame": {}, "live": live}
        )
        cur["live"] = cur["live"] or live
        for t, f in fame_by_tag.items():
            # Для одного тижня в логу трапляється кілька знімків — беремо кращий.
            cur["fame"][t] = max(int(cur["fame"].get(t, 0)), int(f))

    def _fame_from_participants(participants):
        out = {}
        for p in participants or []:
            t = normalize_tag((p or {}).get("tag", ""))
            if not t:
                continue
            try:
                f = int(float(p.get("fame") or p.get("Fame") or 0))
            except (TypeError, ValueError):
                f = 0
            out[t] = max(out.get(t, 0), max(0, f))
        return out

    for race in items:
        if season_id is not None and not river_race_season_ids_equal(
            race.get("seasonId"), season_id
        ):
            continue
        try:
            sec = int(race.get("sectionIndex") or 0)
        except (TypeError, ValueError):
            continue
        for standing in race.get("standings") or []:
            clan_obj = _rr_clan_obj(standing)
            if normalize_tag(clan_obj.get("tag", "")) != norm:
                continue
            _merge(sec, _fame_from_participants(clan_obj.get("participants")), False)
            break

    if race_data:
        try:
            live_sec = int(race_data.get("sectionIndex") or 0)
        except (TypeError, ValueError):
            live_sec = None
        if live_sec is not None and live_sec not in by_section:
            for c in race_data.get("clans") or []:
                clan_obj = _rr_clan_obj(c)
                if normalize_tag(clan_obj.get("tag", "")) != norm:
                    continue
                _merge(
                    live_sec,
                    _fame_from_participants(clan_obj.get("participants")),
                    True,
                )
                break

    weeks = [by_section[k] for k in sorted(by_section)]
    return season_id, weeks


def _elder_candidate_rows(members_data, weeks):
    """
    Рядові гравці, які за поточний сезон заслужили старійшину.

    Повертає (рядки, скільки рядових перевірено, скільки пропущено як уже підвищених).
    Роль береться з офіційного /clans/{tag}/members, тому старійшини, співкерівники
    й лідер у список не потрапляють.

    Дві незалежні умови (достатньо будь-якої):
      • разовий рекорд >= PROMOTE_ELDER_SINGLE_WEEK_FAME;
      • >= PROMOTE_ELDER_REPEAT_WEEKS_NEEDED тижнів по PROMOTE_ELDER_REPEAT_WEEK_FAME+
        (не обов'язково поспіль).
    """
    rows = []
    checked = 0
    skipped_promoted = 0
    for m in (members_data or {}).get("items", []) or []:
        tag = normalize_tag(m.get("tag", ""))
        if not tag:
            continue
        role = str(m.get("role", "") or "").strip().lower()
        if role and role != PROMOTABLE_ROLE:
            skipped_promoted += 1
            continue
        checked += 1
        hist = [int(w["fame"].get(tag, 0)) for w in weeks]
        if not any(hist):
            continue
        best = max(hist)
        repeats = sum(1 for f in hist if f >= PROMOTE_ELDER_REPEAT_WEEK_FAME)
        by_single = best >= PROMOTE_ELDER_SINGLE_WEEK_FAME
        by_repeat = repeats >= PROMOTE_ELDER_REPEAT_WEEKS_NEEDED
        if not (by_single or by_repeat):
            continue
        rows.append(
            {
                "tag": tag,
                "name": escape_player_name_html(m.get("name", "") or tag),
                "hist": hist,
                "best": best,
                "repeats": repeats,
                "by_single": by_single,
                "by_repeat": by_repeat,
            }
        )
    rows.sort(key=lambda r: (-r["best"], -r["repeats"], r["name"]))
    return rows, checked, skipped_promoted


def _elder_reason_text(row, lang):
    if row["by_single"]:
        return tr(
            lang,
            f"разово <b>{row['best']}</b> (норма {PROMOTE_ELDER_SINGLE_WEEK_FAME}+)",
            f"single week <b>{row['best']}</b> (bar {PROMOTE_ELDER_SINGLE_WEEK_FAME}+)",
        )
    return tr(
        lang,
        f"{PROMOTE_ELDER_REPEAT_WEEK_FAME}+ у <b>{row['repeats']}</b> тижнях",
        f"{PROMOTE_ELDER_REPEAT_WEEK_FAME}+ in <b>{row['repeats']}</b> weeks",
    )


def _elder_hist_text(row, weeks):
    """Слава по тижнях сезону: жирним — ті, що дали підвищення, ⏳ — тиждень ще йде."""
    parts = []
    for w, f in zip(weeks, row["hist"]):
        cell = str(f) if f else "—"
        if f >= PROMOTE_ELDER_REPEAT_WEEK_FAME:
            cell = f"<b>{cell}</b>"
        if w["live"]:
            cell += "⏳"
        parts.append(cell)
    return " · ".join(parts)


def format_promote_to_elder_report(clan_tag, clan_name=None, lang="uk"):
    """
    Список рядових, яких за результатами поточного сезону КВ час підвищити до старійшини.

    Повертає None, якщо API не віддало склад клану (викликач покаже помилку транспорту).
    """
    norm = normalize_tag(clan_tag)
    members_data = api_request("members", clan_tag=norm)
    if not members_data:
        return None

    season_id, weeks = _cw_season_weeks_fame(norm)
    title = tr(
        lang,
        "⬆️ <b>ПІДВИЩЕННЯ ДО СТАРІЙШИНИ</b>",
        "⬆️ <b>PROMOTE TO ELDER</b>",
    )
    rules = tr(
        lang,
        f"<i>Норма: <b>{PROMOTE_ELDER_SINGLE_WEEK_FAME}+</b> слави за тиждень "
        f"АБО <b>{PROMOTE_ELDER_REPEAT_WEEK_FAME}+</b> у "
        f"{PROMOTE_ELDER_REPEAT_WEEKS_NEEDED} тижнях (не обов'язково поспіль)</i>",
        f"<i>Bar: <b>{PROMOTE_ELDER_SINGLE_WEEK_FAME}+</b> fame in one week "
        f"OR <b>{PROMOTE_ELDER_REPEAT_WEEK_FAME}+</b> in "
        f"{PROMOTE_ELDER_REPEAT_WEEKS_NEEDED} weeks (not necessarily in a row)</i>",
    )
    if not weeks:
        return f"{title}\n{rules}\n\n" + tr(
            lang,
            "⚠️ Немає даних по тижнях цього сезону КВ (офіційний лог порожній).",
            "⚠️ No CW week data for this season (river race log is empty).",
        )

    sid_disp = html.escape(str(season_id if season_id is not None else "?"))
    live_note = ""
    if any(w["live"] for w in weeks):
        live_note = tr(lang, " (останній ще йде ⏳)", " (last one still running ⏳)")
    period = tr(
        lang,
        f"<i>Сезон <b>{sid_disp}</b> · тижнів у сезоні: <b>{len(weeks)}</b>{live_note}</i>",
        f"<i>Season <b>{sid_disp}</b> · weeks in season: <b>{len(weeks)}</b>{live_note}</i>",
    )
    head = f"{title}\n{period}\n{rules}\n"

    rows, checked, skipped_promoted = _elder_candidate_rows(members_data, weeks)
    scope = tr(
        lang,
        f"<i>Перевірено рядових: <b>{checked}</b> · уже старійшина або вище: "
        f"<b>{skipped_promoted}</b> (у списку їх немає)</i>",
        f"<i>Members checked: <b>{checked}</b> · already elder or above: "
        f"<b>{skipped_promoted}</b> (not listed)</i>",
    )
    head = f"{head}{scope}\n"
    if not rows:
        return head + "\n" + tr(
            lang,
            "✅ Нікого підвищувати: цього сезону жоден рядовий не дотягнув до норми.",
            "✅ Nobody to promote: no member met the bar this season.",
        )

    lines = [head]
    for i, r in enumerate(rows, start=1):
        name_link = _royaleapi_player_name_link(r["tag"], r["name"])
        p_db = (db.get("players") or {}).get(r["tag"]) or {}
        tg = _player_tg_handle(p_db) or tr(lang, "без TG", "no TG")
        lines.append(
            f"{i}. {html.escape(tg)} {name_link} — {_elder_reason_text(r, lang)}"
        )
        lines.append(
            f"   <i>{tr(lang, 'тижні', 'weeks')}: {_elder_hist_text(r, weeks)}</i>"
        )
    return "\n".join(lines)


# --- Чернетка тексту ротації (кнопка «Приблизний текст ротації» під /rotation) ---
#
# 06.10.2026 — переписано за ручними дописами соруків (Black Eagles, Clash_UA, Family Ukraine, Defenders):
# результат угорі; у «прийшли/пішли» лише справжні зміни (технічні перевходи й «туристи» — одним рядком);
# біля людей контекст, який бот знає сам; пропуски — за нормою цілих бойових днів у клані (week_presence);
# порожні розділи не друкуємо; «✍️ …» лише там, де соруки справді дописують (гонка, пішли, пропуски, ключове).

# Скільки гравців з пропусками показувати рядком: повний список — у /penalties і щотижневому табелі.
ROTATION_DRAFT_MAX_PENALTY_ROWS = 5
# Кандидатів на підвищення/пониження в дописі — не більше стількох (у ручних дописах 1–3); решта — у /rotation.
ROTATION_DRAFT_MAX_CANDIDATES = 5
# Колоди клану за повний тиждень гонки: 50 гравців × 16.
ROTATION_DRAFT_CLAN_WEEK_DECKS = 800
ROTATION_DRAFT_MEMBER_EVENTS_WINDOW_SEC = 7 * 24 * 3600
# Вийшов і повернувся швидше — технічний перевхід; пробув менше — «турист». Обидва не в списках, а числом.
ROTATION_DRAFT_SHORT_SEC = 24 * 3600
# «Раніше: …» — наші клани, з яких гравець пішов не раніше стількох днів до приходу.
ROTATION_DRAFT_PREV_CLANS_DAYS = 60
ROTATION_DRAFT_BLANK = "✍️ …"


def _draft_blank():
    return f"<i>{ROTATION_DRAFT_BLANK}</i>"


def _num_sp(v):
    return f"{int(v):,}".replace(",", " ")


def _uk_plural(n, one, few, many):
    """1 колода · 2 колоди · 5 колод (і 11–14 — «колод»)."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _rotation_draft_last_week(clan_tag):
    """
    Підсумок останнього ЗАВЕРШЕНОГО тижня гонки одним запитом riverracelog.

    Повертає dict або None. Звідси ж беруться колоди гравців для пропусків і середнє на колоду всієї групи
    (порівняння із суперниками), щоб не ходити в лог удруге.
    """
    from datetime import datetime, timezone

    from .sync_cw import (
        _cw_colo_sections_for_clan_log,
        _cw_race_is_colosseum_week_from_log,
    )

    norm = normalize_tag(clan_tag)
    log = api_request("riverracelog", params={"limit": 25}, clan_tag=norm)
    items = (log or {}).get("items") or (log or {}).get("item") or []
    if not isinstance(items, list) or not items:
        return None
    race = items[0]
    if not isinstance(race, dict):
        return None

    def _int(v):
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0

    standing, view, group = None, None, []
    for st in race.get("standings") or []:
        v = RiverRaceClanStandingView.from_api_entry(st)
        if not v:
            continue
        fame, decks = max(0, _int(v.sum_participant_fame_only())), max(0, _int(v.decks_used_total()))
        group.append({"rank": _int((st or {}).get("rank")) or None, "tag": v.tag,
                      "name": str(((st or {}).get("clan") or {}).get("name") or v.tag),
                      "avg": (fame / decks) if decks else 0.0})
        if v.tag == norm:
            standing, view = st, v
    if not view:
        return None
    try:
        section = int(race.get("sectionIndex") or 0)
    except (TypeError, ValueError):
        section = 0
    decks_by_tag = {}
    for p in river_race_participants_dedupe_by_tag(view.participants):
        if p.tag:
            decks_by_tag[p.tag] = _int(p.decks_used)
    # Кубки КВ — актуальні на момент запиту (clanWarTrophies з профілю клану),
    # тобто вже З урахуванням trophyChange за цей тиждень.
    info = clan_info_request(norm)
    cw_trophies = _int((info or {}).get("clanWarTrophies")) if info else 0
    try:
        created_ts = int(datetime.strptime(str(race.get("createdDate") or "")[:15], "%Y%m%dT%H%M%S")
                         .replace(tzinfo=timezone.utc).timestamp())
    except (TypeError, ValueError):
        created_ts = 0

    colo_sections = _cw_colo_sections_for_clan_log(items, norm)
    season_key = river_race_season_id_key(race.get("seasonId"))
    colo_section = colo_sections.get(season_key) if colo_sections else None
    weeks_in_season = (int(colo_section) + 1) if colo_section is not None else None
    group.sort(key=lambda g: g["rank"] or 99)
    # Місце за КУБКАМИ, а не за порядком у журналі (власник, 13.10.2026: «+15 = 1–2 місце, фінішували 2 клани»):
    # кілька кланів, що фінішували в ту саму секунду, гра ставить 1 і 2, але кубки дає однакові. Тож місце =
    # 1 + скільки кланів отримали БІЛЬШЕ кубків; з тими, хто отримав стільки ж, — спільне.
    ours_tc = _int((standing or {}).get("trophyChange"))
    tcs = [(_int(st.get("trophyChange")), str(((st or {}).get("clan") or {}).get("name") or ""),
            normalize_tag(((st or {}).get("clan") or {}).get("tag") or ""),
            str(((st or {}).get("clan") or {}).get("finishTime") or ""))
           for st in race.get("standings") or []]
    place = 1 + sum(1 for tc, _n, _t, _f in tcs if tc > ours_tc)
    shared = [n for tc, n, t, _f in tcs if tc == ours_tc and t != norm]
    finished = not str(((standing or {}).get("clan") or {}).get("finishTime") or "1969").startswith("1969")
    return {
        "place": place,
        "shared_with": shared,
        "finished": finished,
        "season_id": race.get("seasonId"),
        "section": section,
        "week_num": section + 1,
        "rank": _int((standing or {}).get("rank")) or None,
        "trophy_change": _int((standing or {}).get("trophyChange")),
        "cw_trophies": cw_trophies,
        "medals": max(0, _int(view.sum_participant_fame_only())),
        "decks": max(0, _int(view.decks_used_total())),
        "decks_by_tag": decks_by_tag,
        "group": group,
        "created_ts": created_ts,
        "is_colosseum": bool(
            _cw_race_is_colosseum_week_from_log(race, colo_sections)
        ),
        "weeks_in_season": weeks_in_season,
    }


def _rotation_draft_moves(clan_tag, lang):
    """
    Хто прийшов / хто пішов / кого ротували за 7 днів — з власного журналу бота
    (той самий, що /history). Записи — кортежі (ts, name_html, cycles, tag, dest).
    """
    # Пізній імпорт: handlers_commands тягне cw_rotation, тому вгору його не винести.
    from .handlers_commands import _member_history_group_by_player

    norm = normalize_tag(clan_tag)
    cutoff = int(time.time()) - ROTATION_DRAFT_MEMBER_EVENTS_WINDOW_SEC
    events = [
        e
        for e in (archive_store.member_events())
        if normalize_tag(e.get("clan_tag")) == norm and int(e.get("ts") or 0) >= cutoff
    ]
    events.sort(key=lambda e: int(e.get("ts") or 0))
    buckets, _short = _member_history_group_by_player(events, norm)
    return buckets["new"], buckets["returned"], buckets["left"], buckets["rotated"]


def _tag_events(all_events, clan_tag, tag):
    return sorted((e for e in all_events if normalize_tag(e.get("clan_tag")) == clan_tag
                   and normalize_tag(e.get("tag")) == tag), key=lambda e: int(e.get("ts") or 0))


def arrival_kind(evs, cutoff, short_sec=ROTATION_DRAFT_SHORT_SEC):
    """
    Чим був вхід у клан за вікно: ("new", ts) — уперше; ("back", ts, днів_не_було) — повернувся після
    щонайменше short_sec; ("tech", ts) — вийшов і зайшов швидше (перевхід, не зміна складу).
    evs — усі події гравця в ЦЬОМУ клані за весь журнал, за часом.
    """
    best = None
    rank = {"tech": 0, "back": 1, "new": 2}
    for i, e in enumerate(evs):
        ts = int(e.get("ts") or 0)
        if e.get("type") not in ("join", "return") or ts < cutoff:
            continue
        prev_leave = next((int(x.get("ts") or 0) for x in reversed(evs[:i]) if x.get("type") == "leave"), None)
        if prev_leave is None and e.get("type") == "join":
            cur = ("new", ts)
        elif prev_leave is None:
            cur = ("back", ts, None)    # «return» без виходу в журналі — пішов ще до 30.07, тобто давно
        elif ts - prev_leave >= short_sec:
            cur = ("back", ts, int((ts - prev_leave) // 86400))
        else:
            cur = ("tech", ts)
        if best is None or rank[cur[0]] >= rank[best[0]]:
            best = cur
    return best


def stint_before_leave(evs, leave_ts):
    """Скільки секунд гравець пробув у клані перед цим виходом; None — вхід раніше за журнал."""
    entry = next((int(e.get("ts") or 0) for e in reversed(evs)
                  if e.get("type") in ("join", "return") and int(e.get("ts") or 0) <= leave_ts), None)
    return None if entry is None else max(0, leave_ts - entry)


def _prev_our_clans(all_events, tag, clan_tag, before_ts, days=ROTATION_DRAFT_PREV_CLANS_DAYS):
    """Назви наших кланів, з яких гравець пішов за `days` днів до приходу сюди (свіжіші перші, до двох)."""
    clans_cfg = db.get("clans") or {}
    out = []
    for e in sorted(all_events, key=lambda e: -int(e.get("ts") or 0)):
        ct = normalize_tag(e.get("clan_tag"))
        ts = int(e.get("ts") or 0)
        if (normalize_tag(e.get("tag")) != tag or e.get("type") != "leave" or ct == clan_tag
                or not before_ts - days * 86400 <= ts <= before_ts):
            continue
        name = str((clans_cfg.get(ct) or {}).get("name") or f"#{ct}")
        if name not in out:
            out.append(name)
    return out[:2]


def _stay_text(sec, lang):
    if sec is None:
        return tr(lang, "давно в клані", "long-time member")
    days = int(sec // 86400)
    if days >= 14:
        return tr(lang, f"у клані {days // 7} тиж.", f"{days // 7} wks in the clan")
    return tr(lang, f"у клані {max(1, days)} дн.", f"{max(1, days)} d in the clan")


def _rotation_draft_person_line(tag, name_html):
    """
    «- @tg Ім'я (RoyaleAPI)» — той самий вигляд, що й у рядках ↑/↓.
    name_html має бути ВЖЕ екранованим (buckets із /history віддають саме такий).
    """
    p_db = (db.get("players") or {}).get(normalize_tag(tag)) or {}
    handle = _player_tg_handle(p_db)
    name_link = _royaleapi_player_name_link(tag, name_html or html.escape(str(tag)))
    prefix = f"{html.escape(handle)} " if handle else ""
    return f"- {prefix}{name_link}"


def draft_misses(members_data, last_week, events, clan_tag):
    """
    Пропуски минулого тижня за нормою цілих бойових днів у клані (та сама week_presence, що звіт пропусків):
    [(пропущено, норма, ім'я, тег)] — найбільші перші; лише теперішній склад, хто був у гонці того тижня.
    """
    from . import week_presence
    from .sync_cw import MAX_CW_PLAYER_WEEK_DECKS

    cap = MAX_CW_PLAYER_WEEK_DECKS
    if not last_week or not last_week.get("decks_by_tag"):
        return []
    end = int(last_week.get("created_ts") or 0)
    roster = {normalize_tag(m.get("tag", "")): m for m in (members_data or {}).get("items", []) or []}
    rows = []
    for tag, m in roster.items():
        if not tag or tag not in last_week["decks_by_tag"]:
            continue  # минулого тижня його не було в гонці — це не пропуск
        used = min(cap, max(0, int(last_week["decks_by_tag"][tag])))
        pr = week_presence.presence(events, clan_tag, tag, True, end - 7 * 86400, end) if end else None
        expected = cap if pr is None else min(cap, 4 * pr["full_days"])
        if expected - used > 0:
            rows.append((expected - used, expected, m.get("name") or tag, tag))
    rows.sort(key=lambda r: (-r[0], str(r[2]).lower()))
    return rows


PLACE_EMOJI = {1: "🥇", 2: "🥈", 3: "🥉", 4: "4️⃣", 5: "5️⃣"}
_DAY_ROW = re.compile(r"^\d+\.\s+(.+?)\s+\|\s+(.+?)\s+\|\s+відіграно <b>(\d)/4</b>(.*)$")


def draft_day_misses(clan_tag, last_week):
    """
    Пропуски минулого тижня ПО ДНЯХ — з архіву бота (той самий, що табель «День 1 / 2 / 3»), разом із тими,
    хто вже пішов з клану (власник, 13.10.2026: «не зарахував штрафників, яких немає в клані … важливо, щоб
    було розписано всі пропуски»). (усього пропущено, [(день, [(ім'я, рядок)])], скільки днів з даними) або
    None — архіву того тижня немає (тоді — сумарний рядок, як доти).
    """
    from .sync_cw import (_clan_conf_by_normalized_tag, _cw_format_day_miss_entries, _cw_race_keys_match,
                          _cw_race_tracker_key, _cw_roster_tags)

    norm = normalize_tag(clan_tag)
    archive = archive_store.deck_archive_for(norm) or None
    if not archive or not archive.get("daily") or not last_week:
        return None
    if not _cw_race_keys_match(archive.get("race_key"),
                               _cw_race_tracker_key(last_week.get("season_id"), last_week.get("section")),
                               archive.get("race_started_ts")):
        return None
    conf = _clan_conf_by_normalized_tag(norm)
    roster = _cw_roster_tags(norm)
    total, days, n_days = 0, [], 0
    for day in range(1, 5):
        played = (archive.get("daily") or {}).get(str(day)) or {}
        if not played:
            continue
        n_days += 1
        rows = []
        for ln in _cw_format_day_miss_entries(played, None, day, conf, norm, archive.get("race_key"), archive, 4,
                                              current_roster=roster):
            m = _DAY_ROW.match(ln)
            if not m:
                continue
            name, tg, n, rest = m.group(1), m.group(2), int(m.group(3)), m.group(4)
            total += 4 - n
            tg_part = f" ({tg})" if tg.startswith("@") else ""
            rows.append((name, f"- {name}{tg_part} — {n}/4{rest}"))
        if rows:
            days.append((day, rows))
    return total, days, n_days


_SUM_ROW = re.compile(r"^- (.*) — (\d)/4(.*)$")


def draft_misses_summary(by_day, misses, lang="uk"):
    """
    Пропуски підсумком на гравця, а не по днях (власник, 20.10.2026: «верли пропустив 3 — значить 13/16»).
    by_day — з `draft_day_misses`; misses — тижневий підсумок гри (`draft_misses`): що він бачить понад дні
    (бот лежав, архів неповний) — теж зараховуємо. → (усього, гравців, [рядки]), найбільше пропусків — вгорі.
    """
    _total, days, n_days = by_day
    exp_week = 4 * (n_days or 4)
    people = {}                                   # ім'я → [заголовок, пропущено, сподівано, [примітки]]
    for _d, rows in days:
        for nm, line in rows:
            m = _SUM_ROW.match(line)
            if not m:
                continue
            p = people.setdefault(nm, [m.group(1), 0, exp_week, []])
            p[1] += 4 - int(m.group(2))
            note = m.group(3).strip()
            if note and note not in p[3]:
                p[3].append(note)
    for miss, exp, n, _t in misses or []:
        nm = escape_player_name_html(n)
        p = people.get(nm)
        if p is None:
            people[nm] = [nm, int(miss), int(exp), []]
        elif miss > p[1]:
            p[1], p[2] = int(miss), int(exp)
    rows = sorted(people.values(), key=lambda p: (-p[1], p[0].lower()))
    rows = [p for p in rows if p[1] > 0]
    lines = [f"- {head} — {max(0, exp - miss)}/{exp}" + (" " + " ".join(notes) if notes else "")
             for head, miss, exp, notes in rows]
    return sum(p[1] for p in rows), len(rows), lines


def format_rotation_draft_text(clan_tag, clan_name=None, lang="uk"):
    """
    Чернетка допису про ротацію: бот заповнює факти, сорук дописує рішення.

    Свідомо НЕ вигадує коментарів («чому пішов», «що робимо далі») — там стоїть «✍️ …». Числа беруться з
    останнього ЗАВЕРШЕНОГО тижня гонки, бо допис пишеться саме після КВ.
    """
    norm = normalize_tag(clan_tag)
    ladder = ladder_for_clan(norm)
    idx = _ladder_index_for_tag(norm, ladder)
    tier = (
        ladder[idx]
        if idx is not None
        else {"name": clan_name or norm, "tag": norm, "min_trophies": 0}
    )
    promote_rows, demote_rows, members_data, next_tier = _clan_rotation_rows(
        idx if idx is not None else -1, tier, ladder
    )
    if members_data is None:
        return None

    last_week = _rotation_draft_last_week(norm)
    all_events = list(archive_store.member_events() or [])
    title = html.escape(clan_name or tier.get("name") or f"#{norm}")
    count = len((members_data or {}).get("items", []) or [])
    # Склад — поруч із назвою (власник, 13.10.2026: «з емодзі біля Clash Team, а не окремою командою»).
    lines = [f"<b>{title}</b> 👥 {count}/50 · " + tr(lang, "підсумок КВ", "war summary")]

    # Шапка: тип тижня, сезон, місце, кубки — як «Зайняли 5 місце −100» у ручних дописах, першим рядком.
    if last_week:
        kind = tr(lang, "Колізей" if last_week["is_colosseum"] else "Гонка",
                  "Colosseum" if last_week["is_colosseum"] else "River race")
        wk = "" if last_week["is_colosseum"] else tr(lang, f", тиждень {last_week['week_num']}",
                                                       f", week {last_week['week_num']}")
        head = ("🏛 " if last_week["is_colosseum"] else "🚤 ") + f"{kind}, " + tr(lang, "сезон", "season") \
            + f" {html.escape(str(last_week['season_id'] or '?'))}{wk}"
        lines.append(head)
        place = last_week.get("place") or last_week["rank"]
        head = ""
        if place:
            medal = PLACE_EMOJI.get(place, f"{place}.")
            head = f"{medal} " + tr(lang, f"<b>{place} місце</b>", f"<b>place {place}</b>")
            if last_week.get("shared_with"):
                who = html.escape(", ".join(last_week["shared_with"]))
                head += tr(lang, f" — спільне з {who}", f" — shared with {who}")
                if last_week.get("finished"):
                    head += tr(lang, " (фінішували одночасно)", " (finished together)")
            elif last_week.get("finished"):
                head += tr(lang, " · 🏁 фініш", " · 🏁 finished")
        tc = last_week["trophy_change"]
        tc_str = f"+{tc}" if tc > 0 else (f"−{abs(tc)}" if tc < 0 else "±0")
        if last_week.get("cw_trophies"):
            _cups = last_week["cw_trophies"]
            head += (" · " if head else "") + "🏆 " + tr(
                lang, f"<b>{_num_sp(_cups)}</b> {_uk_plural(_cups, 'кубок', 'кубки', 'кубків')} КВ ({tc_str})",
                f"<b>{_num_sp(last_week['cw_trophies'])}</b> war trophies ({tc_str})")
        if head:
            lines.append(head)
    lines.append("")

    # 🏁 Гонка: медалі, колоди і середнє на колоду проти суперників — те, що соруки порівнюють руками.
    lines.append(tr(lang, "🏁 <b>Гонка</b>", "🏁 <b>Race</b>"))
    if last_week:
        lines.append(tr(lang, f"- {_num_sp(last_week['medals'])} "
                              f"{_uk_plural(last_week['medals'], 'медаль', 'медалі', 'медалей')} · "
                              f"{last_week['decks']}/{ROTATION_DRAFT_CLAN_WEEK_DECKS} колод",
                        f"- {_num_sp(last_week['medals'])} medals · "
                        f"{last_week['decks']}/{ROTATION_DRAFT_CLAN_WEEK_DECKS} decks"))
        group = [g for g in last_week.get("group") or [] if g["avg"]]
        ours = next((g for g in group if g["tag"] == norm), None)
        if ours and len(group) > 1:
            others = [g for g in group if g["tag"] != norm]
            best = others[0]
            parts = [tr(lang, f"переможець {html.escape(best['name'])} — {best['avg']:.0f}",
                        f"winner {html.escape(best['name'])} — {best['avg']:.0f}")
                     if best["rank"] == 1 else
                     tr(lang, f"{best['rank']} місце — {best['avg']:.0f}", f"#{best['rank']} — {best['avg']:.0f}")]
            above = next((g for g in others if ours["rank"] and g["rank"] == ours["rank"] - 1 and g is not best), None)
            if above:
                parts.append(tr(lang, f"{above['rank']} місце — {above['avg']:.0f}",
                                f"#{above['rank']} — {above['avg']:.0f}"))
            lines.append(tr(lang, f"- Середнє на колоду <b>{ours['avg']:.0f}</b> · ",
                            f"- Average per deck <b>{ours['avg']:.0f}</b> · ") + ", ".join(parts))
    else:
        lines.append(tr(lang, "- журнал тижня недоступний", "- the week log is unavailable"))
    lines.append(_draft_blank())
    lines.append("")

    # 🔼 Прийшли / ↩️ Повернулись — технічні перевходи (вийшов і зайшов за добу) лише числом.
    joins, returns, leaves, rotated = _rotation_draft_moves(norm, lang)
    cutoff = int(time.time()) - ROTATION_DRAFT_MEMBER_EVENTS_WINDOW_SEC
    new_lines, back_lines, tech = [], [], 0
    for _ts, name_html, _cycles, ptag, _dest in list(joins) + list(returns):
        evs = _tag_events(all_events, norm, normalize_tag(ptag))
        kind = arrival_kind(evs, cutoff) if evs else ("new", _ts)
        if not kind or kind[0] == "tech":
            tech += 1
            continue
        line = _rotation_draft_person_line(ptag, name_html)
        if kind[0] == "back":
            if kind[2] is not None:
                line += tr(lang, f" (не було {max(1, kind[2])} дн.)", f" (away {max(1, kind[2])} d)")
            back_lines.append(line)
            continue
        prev = _prev_our_clans(all_events, normalize_tag(ptag), norm, kind[1])
        if prev:
            line += tr(lang, " — раніше: ", " — before: ") + html.escape(", ".join(prev))
        new_lines.append(line)
    lines.append(tr(lang, f"🔼 <b>Прийшли ({len(new_lines)})</b>", f"🔼 <b>Joined ({len(new_lines)})</b>"))
    lines.extend(new_lines or ["-"])
    if back_lines:
        lines.append(tr(lang, "↩️ Повернулись:", "↩️ Came back:"))
        lines.extend(back_lines)
    if tech:
        lines.append(tr(lang, "<i>ще " + (f"{tech} вийшов і зайшов" if tech == 1 else f"{tech} виходили й заходили")
                        + " за добу — не показуємо</i>",
                        f"<i>{tech} more left and rejoined within a day — not shown</i>"))
    lines.append("")

    # 🔽 Пішли — з контекстом (скільки пробув, аналітика); одна людина з кількома акаунтами — одним рядком.
    rating = {normalize_tag(r.get("tag")): r for r in (archive_store.rating_for(norm) or {}).get("rows") or []}
    players = db.get("players") or {}
    left_groups, tourists = {}, 0
    for ts, name_html, _cycles, ptag, _dest in leaves:
        t = normalize_tag(ptag)
        stay = stint_before_leave(_tag_events(all_events, norm, t), int(ts))
        if stay is not None and stay < ROTATION_DRAFT_SHORT_SEC:
            tourists += 1
            continue
        uid = (players.get(t) or {}).get("telegram_user_id")
        left_groups.setdefault(f"u{uid}" if uid else f"t{t}", []).append((t, name_html, stay))
    lines.append(tr(lang, f"🔽 <b>Пішли ({len(left_groups)})</b>", f"🔽 <b>Left ({len(left_groups)})</b>"))
    for accs in left_groups.values():
        t0, name0, stay0 = accs[0]
        line = _rotation_draft_person_line(t0, name0)
        if len(accs) > 1:
            line += " + " + ", ".join(_royaleapi_player_name_link(t, n) for t, n, _s in accs[1:])
            line += tr(lang, f" (одна людина, {len(accs)} акаунти)", f" (one person, {len(accs)} accounts)")
        else:
            bits = [_stay_text(stay0, lang)]
            r = rating.get(t0)
            if r and r.get("analytics"):
                bits.append(tr(lang, "анал ", "avg ") + f"{float(r['analytics']):.1f}".removesuffix(".0"))
            line += " — " + ", ".join(bits)
        lines.append(line)
    if not left_groups:
        lines.append("-")
    if tourists:
        lines.append(tr(lang, "<i>ще " + (f"{tourists} заходив" if tourists == 1 else f"{tourists} заходили")
                        + " на кілька годин</i>",
                        f"<i>{tourists} more stayed only a few hours</i>"))
    lines.append(_draft_blank())
    lines.append("")

    # 🔄 Ротації в альянсі — згруповані за кланом-призначенням.
    if rotated:
        lines.append(tr(lang, "🔄 <b>Ротації в альянсі</b>", "🔄 <b>Alliance rotations</b>"))
        clans_cfg = db.get("clans") or {}
        by_dest = {}
        for _ts, name_html, _cycles, ptag, dest in rotated:
            by_dest.setdefault(dest, []).append(_royaleapi_player_name_link(ptag, name_html))
        for dest, names in by_dest.items():
            dest_name = html.escape(str((clans_cfg.get(dest) or {}).get("name") or f"#{dest}"))
            lines.append(f"- {rotation_direction_arrow(norm, dest)} <b>{dest_name}</b>: " + ", ".join(names))
        lines.append("")

    # ⬆️/⬇️ Кандидати — розділ підвищення в верхньої сходинки не друкуємо зовсім.
    def _candidates(rows):
        out = [_format_player_line(r, lang) for r in rows[:ROTATION_DRAFT_MAX_CANDIDATES]]
        if len(rows) > ROTATION_DRAFT_MAX_CANDIDATES:
            more = len(rows) - ROTATION_DRAFT_MAX_CANDIDATES
            out.append(tr(lang, f"<i>ще {more} — повний список у /rotation</i>", f"<i>{more} more — full list in /rotation</i>"))
        return out or [tr(lang, "- немає", "- none")]

    if next_tier:
        lines.append(tr(lang, "⬆️ <b>Кандидати на підвищення</b>", "⬆️ <b>Promotion candidates</b>"))
        lines.extend(_candidates(promote_rows))
        lines.append("")
    lines.append(tr(lang, "⬇️ <b>Кандидати на пониження</b>", "⬇️ <b>Demotion candidates</b>"))
    lines.extend(_candidates(demote_rows))
    lines.append("")

    # 🅿️ Пропуски — сума й найбільші одним рядком; повний список — /penalties і щотижневий табель.
    by_day = draft_day_misses(norm, last_week) if last_week else None
    misses = draft_misses(members_data, last_week, all_events, norm)
    if by_day and by_day[0]:
        # Підсумком на гравця: «вēрли — 13/16» (зіграно з можливих за тиждень), а не розписом по днях.
        # Пропуски, яких не видно по днях (бот лежав), добирає тижневий підсумок гри — жоден не губиться.
        total, players_n, sum_lines = draft_misses_summary(by_day, misses, lang)
        lines.append(tr(lang, f"🅿️ <b>Пропуски: {total} {_uk_plural(total, 'колода', 'колоди', 'колод')} у "
                              f"{players_n} {_uk_plural(players_n, 'гравця', 'гравців', 'гравців')}</b>",
                        f"🅿️ <b>Missed: {total} decks by {players_n} players</b>"))
        lines.extend(sum_lines)
    elif misses:
        total = sum(m[0] for m in misses)
        lines.append(tr(lang, f"🅿️ <b>Пропуски: {total} {_uk_plural(total, 'колода', 'колоди', 'колод')} у "
                              f"{len(misses)} {_uk_plural(len(misses), 'гравця', 'гравців', 'гравців')}</b>",
                        f"🅿️ <b>Missed: {total} decks by {len(misses)} players</b>"))
        shown = misses[:ROTATION_DRAFT_MAX_PENALTY_ROWS]
        row = " · ".join(f"{escape_player_name_html(n)} {miss}/{exp}" for miss, exp, n, _t in shown)
        if len(misses) > len(shown):
            row += tr(lang, f" · ще {len(misses) - len(shown)}", f" · {len(misses) - len(shown)} more")
        lines.append("- " + row)
    elif last_week:
        lines.append(tr(lang, "🅿️ <b>Пропусків немає</b> — усі відіграли свої колоди",
                        "🅿️ <b>No missed decks</b> — everyone played"))
    lines.append(_draft_blank())
    lines.append("")

    lines.append(tr(lang, "🔑 <b>Ключове:</b> ", "🔑 <b>Key point:</b> ") + _draft_blank())
    return "\n".join(lines)


def rotation_direction_arrow(from_tag, to_tag):
    """
    Куди саме перевели гравця: ↑ вгору, ↓ вниз, → на рівну сходинку.

    Порівнюємо ГРУПИ, а не позиції: кілька кланів можуть стояти на одній
    сходинці й перехід між ними — не підвищення.
    """
    # Сходинки беремо альянсу того клану, ЗВІДКИ переводять. Клан призначення з
    # іншого альянсу там просто не знайдеться — і стрілка чесно скаже «→», бо
    # порівнювати сходинки різних альянсів безглуздо.
    ladder = ladder_for_clan(from_tag)
    i_from = _ladder_index_for_tag(from_tag, ladder)
    i_to = _ladder_index_for_tag(to_tag, ladder)
    if i_from is None or i_to is None:
        return "→"
    g_from = _group_for_index(i_from, ladder)
    g_to = _group_for_index(i_to, ladder)
    if g_to > g_from:
        return "⬆️"
    if g_to < g_from:
        return "⬇️"
    return "→"
