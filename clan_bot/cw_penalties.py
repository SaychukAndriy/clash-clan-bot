"""
Звіт «штрафники»: колоди за тиждень, історія минулих КВ, причина (/причина).
"""

import html

from .clan_api import api_request, normalize_tag
from .cw_excuse import (
    format_excuse_remaining_days_label,
    get_cw_excuse,
    get_cw_excuse_text,
)
from .display_names import escape_player_name_html, normalize_player_display_name
from .i18n import tr
from .river_race import (
    river_race_log_items_same_week,
    river_race_resolved_week_decks_for_misses,
)
from .sync_cw import (
    MAX_CW_PLAYER_WEEK_DECKS,
    _cw_misses_format_tg_cell,
    _cw_race_day_1based_from_race_data,
    _cw_week_today,
    _get_clan_river_race_view,
)
from .templates_db import db


def _penalties_roster(clan_tag):
    norm = normalize_tag(clan_tag)
    if not norm:
        return set(), {}
    members_data = api_request("members", clan_tag=norm)
    roster = set()
    if members_data:
        roster = {
            normalize_tag(m.get("tag", ""))
            for m in (members_data.get("items") or [])
            if m.get("tag")
        }
    if not roster:
        roster = {
            t
            for t, p in (db.get("players") or {}).items()
            if p.get("in_clan") and normalize_tag(p.get("clan_tag", "")) == norm
        }
    names = {}
    if members_data:
        for m in members_data.get("items") or []:
            t = normalize_tag(m.get("tag", ""))
            if t:
                names[t] = m.get("name") or t
    for t in roster:
        if t not in names:
            names[t] = (db.get("players") or {}).get(t, {}).get("name") or t
    return roster, names


def _penalties_current_week_decks(clan_tag, roster):
    """
    (колоди за тиждень по тегу, колоди сьогодні по тегу, бойовий день 1–4).

    Бойовий день потрібен, щоб знати норму «на зараз»: на 1-й день можна було
    відіграти максимум 4 колоди, тож 0/16 там нічого не означає.
    """
    norm = normalize_tag(clan_tag)
    view, rd = _get_clan_river_race_view(norm)
    if not view:
        return {}, {}, None
    day = None
    if rd:
        try:
            day = int(_cw_race_day_1based_from_race_data(rd, clan_tag=norm) or 0) or None
        except Exception:
            day = None
    week, today = {}, {}
    week_today = _cw_week_today(norm, rd, view.participants) if rd else {}
    for p in view.participants:
        if p.tag and p.tag in roster:
            week[p.tag] = int(p.decks_used or 0)
            # Денний лічильник гри буває збитий — див. cw_today.py.
            today[p.tag] = max(min(4, max(0, int(p.decks_used_today or 0))),
                               int(week_today.get(p.tag, 0) or 0))
    return week, today, day


def _penalties_history_weeks(clan_tag, roster, max_weeks=4):
    """Список dict decks_by_tag від найстарішого до найновішого завершеного тижня в логу."""
    norm = normalize_tag(clan_tag)
    log_data = api_request("riverracelog", params={"limit": 25}, clan_tag=norm)
    if not log_data:
        return []
    items = log_data.get("items") or log_data.get("item") or []
    if not isinstance(items, list) or not items:
        return []
    cap = MAX_CW_PLAYER_WEEK_DECKS
    seen = set()
    weeks = []
    for race in items:
        if not isinstance(race, dict):
            continue
        key = (race.get("seasonId"), race.get("sectionIndex"))
        if key in seen:
            continue
        seen.add(key)
        matching = river_race_log_items_same_week(items, race)
        decks = river_race_resolved_week_decks_for_misses(
            matching, norm, roster, cap=cap
        )
        weeks.append(decks)
        if len(weeks) >= max_weeks:
            break
    weeks.reverse()
    return weeks


def _penalties_history_str(tag, history_weeks):
    if not history_weeks:
        return "-"
    parts = []
    for wk in history_weeks:
        du = wk.get(tag)
        parts.append(str(int(du)) if du is not None else "-")
    return "·".join(parts)


def _penalties_short_name(raw_name, max_len=20):
    n = normalize_player_display_name(raw_name or "")
    if len(n) > max_len:
        n = n[: max_len - 1] + "…"
    return html.escape(n)


def _penalties_name_link(tag, raw_name, max_len=20):
    """Ігровий нік — посилання на профіль RoyaleAPI."""
    name_html = _penalties_short_name(raw_name, max_len=max_len)
    t = normalize_tag(tag)
    return f"<a href='https://royaleapi.com/player/{t}'>{name_html}</a>"


def _penalties_norm_now(day):
    """Скільки колод можна було відіграти станом на зараз: 4 × бойовий день."""
    if not day:
        return MAX_CW_PLAYER_WEEK_DECKS
    return max(4, min(MAX_CW_PLAYER_WEEK_DECKS, int(day) * 4))


def _penalties_decks_cell(cur, today, day, lang):
    """
    «14/16 · сьогодні 2/4» — скільки відіграно за тиждень і скільки саме сьогодні.

    Знаменник — норма на ЗАРАЗ (4 × бойовий день), а не завжди 16: інакше на 1-й день
    усі виглядають як «0/16». «Сьогодні» показує, чи гравець уже сідав грати, — без
    цього не відрізнити того, хто пропускає, від того, хто просто грає ввечері.
    """
    norm = _penalties_norm_now(day)
    cell = f"<b>{cur}/{norm}</b>"
    if today is None:
        return cell
    lbl = "сьогодні" if lang == "uk" else "today"
    return f"{cell} · {lbl} <b>{today}/4</b>"


def build_cw_penalties_parts(clan_tag, lang="uk", history_weeks=4):
    """
    Повертає (header_lines, player_lines) для звіту штрафників.
    player_lines — по одному рядку на гравця, окремо від шапки, щоб можна було
    розбити на блоки по N гравців (а не за довжиною символів).
    Якщо клан/склад не знайдено — header_lines містить повідомлення про помилку,
    player_lines порожній.
    """
    norm = normalize_tag(clan_tag)
    if not norm:
        return [], []
    roster, names = _penalties_roster(norm)
    if not roster:
        return [
            tr(
                lang,
                (
                    "⚠️ <b>Штрафники / активність КВ</b>\n\n"
                    "<i>Не вдалося отримати склад клану. Спробуй <code>/sync</code>.</i>"
                ),
                (
                    "⚠️ <b>Penalties / CW activity</b>\n\n"
                    "<i>Could not load clan roster. Try <code>/sync</code>.</i>"
                ),
            )
        ], []

    current, today_map, battle_day = _penalties_current_week_decks(norm, roster)
    history = _penalties_history_weeks(norm, roster, max_weeks=history_weeks)
    cap = MAX_CW_PLAYER_WEEK_DECKS

    rows = []
    for tag in roster:
        cur = int(current.get(tag, 0) or 0)
        today = today_map.get(tag)
        p_db = (db.get("players") or {}).get(tag) or {}
        raw_name = names.get(tag) or tag
        tg_cell = _cw_misses_format_tg_cell(p_db)
        hist = _penalties_history_str(tag, history)
        excuse = get_cw_excuse_text(tag)
        excuse_rec = get_cw_excuse(tag)
        rows.append(
            {
                "tag": tag,
                "cur": cur,
                "today": today,
                "sort_name": raw_name.lower(),
                "name_link": _penalties_name_link(tag, raw_name),
                "tg_cell": tg_cell,
                "hist": hist,
                "excuse": excuse,
                "excuse_rec": excuse_rec,
            }
        )

    rows.sort(key=lambda r: (r["cur"], r["sort_name"]))

    day_note = (
        tr(lang, f" · день {battle_day}/4", f" · day {battle_day}/4") if battle_day else ""
    )
    header_lines = [
        tr(
            lang,
            f"📋 <b>ШТРАФНИКИ</b> · {len(rows)} грав · <b>{_penalties_norm_now(battle_day)}</b> "
            f"кол. на зараз{day_note} · історія {history_weeks} тиж (→)",
            f"📋 <b>PENALTIES</b> · {len(rows)} players · <b>{_penalties_norm_now(battle_day)}</b> "
            f"decks so far{day_note} · last {history_weeks} wks (→)",
        ),
        tr(
            lang,
            "Рядок: TG <b>за тиждень</b> · сьогодні · <a>нік</a> · t1·t2·… · 💬причина",
            "Line: TG <b>this week</b> · today · <a>nick</a> · w1·w2·… · 💬reason",
        ),
    ]

    player_lines = []
    for i, r in enumerate(rows, 1):
        line = (
            f"{i}. {r['tg_cell']} "
            f"{_penalties_decks_cell(r['cur'], r.get('today'), battle_day, lang)} "
            f"{r['name_link']} · {r['hist']}"
        )
        if r["excuse"]:
            short = r["excuse"] if len(r["excuse"]) <= 48 else r["excuse"][:45] + "…"
            line += tr(
                lang,
                f" · 💬{html.escape(short)}",
                f" · 💬{html.escape(short)}",
            )
            line += format_excuse_remaining_days_label(r.get("excuse_rec"), lang)
        player_lines.append(line)

    return header_lines, player_lines


def format_cw_penalties_report(clan_tag, lang="uk", history_weeks=4):
    header_lines, player_lines = build_cw_penalties_parts(clan_tag, lang, history_weeks)
    if not header_lines and not player_lines:
        return None
    return "\n".join(header_lines + player_lines)


def format_cw_excusers_report(clan_tag, lang="uk", history_weeks=4):
    """
    Штрафники (/штрафники): лише гравці з активною причиною (/причина),
    той самий формат рядка + скільки днів до кінця причини.
    """
    norm = normalize_tag(clan_tag)
    if not norm:
        return None
    roster, names = _penalties_roster(norm)
    if not roster:
        return tr(
            lang,
            (
                "⚠️ <b>Штрафники</b>\n\n"
                "<i>Не вдалося отримати склад клану. Спробуй <code>/sync</code>.</i>"
            ),
            (
                "⚠️ <b>Excuse list</b>\n\n"
                "<i>Could not load clan roster. Try <code>/sync</code>.</i>"
            ),
        )

    current, today_map, battle_day = _penalties_current_week_decks(norm, roster)
    history = _penalties_history_weeks(norm, roster, max_weeks=history_weeks)
    cap = MAX_CW_PLAYER_WEEK_DECKS

    rows = []
    for tag in roster:
        rec = get_cw_excuse(tag)
        if not rec:
            continue
        rec_clan = normalize_tag(rec.get("clan_tag"))
        if rec_clan and rec_clan != norm:
            continue
        text = str(rec.get("text") or "").strip()
        if not text:
            continue

        cur = int(current.get(tag, 0) or 0)
        p_db = (db.get("players") or {}).get(tag) or {}
        raw_name = names.get(tag) or tag
        tg_cell = _cw_misses_format_tg_cell(p_db)
        hist = _penalties_history_str(tag, history)
        rows.append(
            {
                "tag": tag,
                "cur": cur,
                "today": today_map.get(tag),
                "sort_name": raw_name.lower(),
                "name_link": _penalties_name_link(tag, raw_name),
                "tg_cell": tg_cell,
                "hist": hist,
                "excuse": text,
                "remaining": format_excuse_remaining_days_label(rec, lang),
            }
        )

    if not rows:
        return tr(
            lang,
            (
                "📋 <b>ШТРАФНИКИ</b>\n\n"
                "<i>Ніхто не подав активну причину пропуску. "
                "Гравці пишуть у ЛС: <code>/причина текст</code></i>"
            ),
            (
                "📋 <b>EXCUSE LIST</b>\n\n"
                "<i>No active skip reasons. Players use PM: <code>/reason text</code></i>"
            ),
        )

    rows.sort(key=lambda r: (r["cur"], r["sort_name"]))

    lines = [
        tr(
            lang,
            f"📋 <b>ШТРАФНИКИ</b> · {len(rows)} з причиною · "
            f"<b>{_penalties_norm_now(battle_day)}</b> кол. на зараз · "
            f"історія {history_weeks} тиж (→)",
            f"📋 <b>EXCUSE LIST</b> · {len(rows)} with reason · "
            f"<b>{_penalties_norm_now(battle_day)}</b> decks so far · "
            f"last {history_weeks} wks (→)",
        ),
        tr(
            lang,
            "Рядок: TG <b>колоди</b> <a>нік</a> · t1·t2·… · 💬причина · ⏳залишилось",
            "Line: TG <b>decks</b> <a>nick</a> · w1·w2·… · 💬reason · ⏳time left",
        ),
    ]

    for i, r in enumerate(rows, 1):
        short = r["excuse"] if len(r["excuse"]) <= 48 else r["excuse"][:45] + "…"
        line = (
            f"{i}. {r['tg_cell']} "
            f"{_penalties_decks_cell(r['cur'], r.get('today'), battle_day, lang)} "
            f"{r['name_link']} · {r['hist']}"
            f" · 💬{html.escape(short)}{r['remaining']}"
        )
        lines.append(line)

    return "\n".join(lines)
