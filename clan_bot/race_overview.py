"""
Гонка очима керівника: хто веде, ЧОМУ веде і як іде сезон.

Навіщо окремо від /cw_rivals. Та команда малює зведення картинкою й відповідає
на питання «скільки в кого медалей». Тут потрібне інше: зрозуміти, кого можна
обігнати й чим саме. Клан буває попереду не тому, що краще грає, а тому, що в
нього більше активних — і ці дві причини вимагають різних дій від керівника.

Тому по кожному клану групи рахуємо три числа, а не одне:
  слава            — результат;
  слава на колоду  — наскільки добре грають, коли грають;
  використання     — скільки з можливих колод відіграли.

Дані на це вже є: currentriverrace і riverracelog віддають учасників УСІХ п'яти
кланів, тож для суперника рахується рівно те саме, що для себе.
"""

import time

from .clan_api import api_request, normalize_tag
from .logging_config import logger
from .river_race import (
    RiverRaceClanStandingView,
    river_race_participants_dedupe_by_tag,
    river_race_season_id_key,
)

# Стеля слави за одну колоду. Понад це гра не дає, тож від неї рахується якість.
MAX_FAME_PER_DECK = 225

# Колод на гравця за бойовий день.
DECKS_PER_DAY = 4

# Стеля складу в грі. Потрібна лише як запасний знаменник для старих денних
# записів, де ще не збережено, скільки людей грало.
MAX_CLAN_MEMBERS = 50


def _int(v):
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError):
        return 0


def _clan_row(view, days, our_tag, gone=(0, 0)):
    """
    Один клан групи. days — скільки бойових днів уже минуло (1–4).

    Використання рахуємо від ТИХ, ХТО ГРАВ, а не від довжини списку учасників.
    Спокуса взяти список цілком велика — здається, що це склад клану, — але це
    не він: `participants` тримає ВСІХ, хто побував у клані за цей тиждень.
    Заміряно на живій гонці: у Family Ukraine 113 учасників при 48 членах і
    53 гравцях, у Siła i Honor 2 — 221. Тобто знаменник роздувався вдвічі-вчетверо,
    і клан, який відіграв усе, показував 30–50%.

    Так само рахує архів тижнів (`cw_week_archive`), і це не збіг: два різні
    знаменники під одним підписом «колод відіграно» — найкоротший шлях до того,
    щоб дві вкладки показували різне про той самий тиждень.

    Скільки людей клан підняв — окреме число (`played`), і воно поруч.
    """
    parts = river_race_participants_dedupe_by_tag(view.participants)
    # `gone` — слава й колоди тих, хто вийшов посеред живого тижня (race_week_acc): гра прибирає
    # їх зі списку разом із цифрами, і без цього сума й «на колоду» розходились з RoyaleAPI.
    fame = sum(_int(p.fame) for p in parts) + _int(gone[0])
    decks = sum(_int(p.decks_used) for p in parts) + _int(gone[1])
    played = sum(1 for p in parts if _int(p.decks_used) > 0)
    roster = len(parts)
    possible = played * DECKS_PER_DAY * max(1, days)
    return {
        "tag": view.tag,
        "name": view.name,
        "is_us": view.tag == our_tag,
        "fame": fame,
        "decks": decks,
        "played": played,
        "roster": roster,
        "trophies": _int(view.clan_score),
        "fame_per_deck": round(fame / decks, 1) if decks else 0.0,
        # Понад 100% буває: склад міняється всередині дня, і той, хто вийшов
        # відігравши, звільняє місце тому, хто відіграє свої чотири. Показувати
        # «104% відіграно» немає сенсу — це вже стеля.
        "usage_pct": min(100, round(decks / possible * 100)) if possible else 0,
    }


def record_day_snapshot(clan_tag, race_data, day):
    """
    Запам'ятовує накопичені слава й колоди КОЖНОГО клану групи на цей бойовий день.

    Навіщо. Офіційний API розбивки по днях не має взагалі: в учасника є fame і
    decksUsed за весь тиждень плюс decksUsedToday за сьогодні. Тобто «день 2
    минулого тижня» нізвідки взяти — його можна лише записати вчасно.

    Пишемо накопичене, а не приріст: приріст рахується відніманням сусідніх днів,
    а накопичене самодостатнє й не ламається, якщо один такт пропущено.

    Викликається зі знімка колод, який і так робиться кожні дві хвилини — тож
    жодного зайвого запиту до API.
    """
    norm = normalize_tag(clan_tag)
    if not norm or not isinstance(race_data, dict) or not day:
        return
    try:
        day = int(day)
    except (TypeError, ValueError):
        return
    if not 1 <= day <= 4:
        return

    # Тренувальні дні — не бойові: слава там нульова, а «день» гра рахує по-своєму. Доти сюди
    # писались нулі за «день 1» і «день 4», і вкладка «Гонка» показувала порожні дні (17.09.2026).
    if str(race_data.get("periodType") or "").lower() == "training":
        return

    from . import archive_store
    from .templates_db import db, save_db

    now = int(time.time())
    sec = _int(race_data.get("sectionIndex"))
    key = f"{river_race_season_id_key(race_data.get('seasonId')) or 'unk'}_{sec}"
    store = db.setdefault("race_days", {}).setdefault(norm, {})
    if store.get("race_key") != key:
        if _same_week(store, sec, now):
            # Той самий тиждень, лише сезон то є, то нема (`seasonId` гра віддає не завжди).
            # Стерти тут означало б втратити дні — саме так ламався трекер колод.
            if not key.startswith("unk_"):
                store["race_key"] = key
        else:
            # Новий тиждень: завершений — в архів, а не в нікуди.
            if store.get("days"):
                archive_store.save_race_days_week(norm, {
                    "race_key": store.get("race_key"),
                    "section": store.get("section", _section_of(store.get("race_key"))),
                    "started_ts": store.get("started_ts"),
                    "archived_ts": now,
                    "days": store.get("days"),
                })
            store.clear()
            store.update({"race_key": key, "section": sec, "started_ts": now})
    store.setdefault("section", sec)
    store.setdefault("started_ts", now)
    snap = store.setdefault("days", {})

    row = {}
    for entry in race_data.get("clans") or []:
        v = RiverRaceClanStandingView.from_api_entry(entry)
        if not v or not v.tag:
            continue
        parts = river_race_participants_dedupe_by_tag(v.participants)
        row[v.tag] = {
            "n": v.name,
            "f": sum(_int(p.fame) for p in parts),
            "d": sum(_int(p.decks_used) for p in parts),
            # Довжина списку учасників. НЕ склад клану: сюди потрапляють усі,
            # хто побував у клані за тиждень (113 при 48 членах). Лишаємо для
            # старих записів, але знаменником більше не служить.
            "r": len(parts),
            # Скільки людей справді грали — оце й дає стелю на день.
            "p": sum(1 for p in parts if _int(p.decks_used) > 0),
        }
        if v.tag == norm:
            # Свій клан — ще й поіменно (19.10.2026, clan_bot/early_finish.py): якщо клан фінішує раніше 4-го дня,
            # колоди 4-го дня славу не дають, і рейтинг має брати колоди саме на кінець 3-го дня.
            row[v.tag]["pl"] = {normalize_tag(p.tag): [_int(p.fame), _int(p.decks_used)]
                                for p in parts if p.tag and _int(p.decks_used) > 0}
    if not row:
        return
    snap[str(day)] = row
    save_db(db)


# Тиждень гонки — 7 днів; із запасом, як у трекера колод (CW_RACE_KEY_MAX_AGE_SEC).
WEEK_MAX_AGE_SEC = int(6.5 * 86400)


def _section_of(race_key):
    try:
        return int(str(race_key or "").rpartition("_")[2])
    except ValueError:
        return None


def _same_week(store, section, now):
    """Той самий тиждень — та сама секція й запис молодший за тиждень. Сезон не звіряємо."""
    if not store.get("race_key"):
        return False
    stored_sec = store.get("section", _section_of(store.get("race_key")))
    started = int(store.get("started_ts") or 0)
    return stored_sec == section and (not started or now - started < WEEK_MAX_AGE_SEC)


def _stored_days(clan_tag, race_key, ended_ts=None):
    """
    Знімки по днях для тижня `race_key`: поточний запис бази або архів завершених тижнів.

    Ключі збігаються не завжди: поки тиждень ішов, сезону могло не бути («unk_1»), а в лозі гри
    він є («136_1»). Тоді беремо архів тієї ж секції, закритий не пізніше ніж за 4 доби від кінця
    того тижня (`ended_ts`, createdDate з лога) — та сама секція повториться лише через сезон.
    """
    from . import archive_store
    from .templates_db import db

    norm = normalize_tag(clan_tag)
    store = (db.get("race_days") or {}).get(norm) or {}
    if not race_key or store.get("race_key") == race_key:
        return store.get("days") or {}
    sec = _section_of(race_key)
    # Поточний тиждень, але один із ключів без сезону: вкладка питає «unk_1», а запис уже «136_1».
    if ("unk_" in str(store.get("race_key")) or race_key.startswith("unk_")) and _same_week(store, sec, time.time()):
        return store.get("days") or {}
    weeks = archive_store.race_days_weeks(norm)
    for w in reversed(weeks):
        if w.get("race_key") == race_key:
            return w.get("days") or {}
    for w in reversed(weeks):
        wkey = str(w.get("race_key") or "")
        if w.get("section", _section_of(wkey)) != sec:
            continue
        if not (wkey.startswith("unk_") or race_key.startswith("unk_")):
            continue
        if ended_ts and abs(int(w.get("archived_ts") or 0) - int(ended_ts)) > 4 * 86400:
            continue
        return w.get("days") or {}
    return {}


def _days_breakdown(clan_tag, race_key, ended_ts=None):
    """
    Приріст по днях із наших знімків: день N мінус день N-1.

    Порожньо, поки бот не встиг записати бодай один день — і це чесніше, ніж
    показувати вигадану розбивку.
    """
    days = _stored_days(clan_tag, race_key, ended_ts)
    if not days:
        return []

    out = []
    prev = {}
    for d in sorted(days, key=lambda x: int(x)):
        cur = days[d] or {}
        clans = []
        for tag, rec in cur.items():
            was = prev.get(tag) or {}
            fame = _int(rec.get("f")) - _int(was.get("f"))
            decks = _int(rec.get("d")) - _int(was.get("d"))
            roster = _int(rec.get("r"))
            # Стеля дня — від тих, хто грав, а не від довжини списку учасників
            # (див. `_clan_row`). У старих записах поля «p» немає: там беремо
            # 50 місць клану, і це ближче до правди, ніж 113 учасників.
            played = _int(rec.get("p")) or MAX_CLAN_MEMBERS
            possible = played * DECKS_PER_DAY
            clans.append(
                {
                    "tag": tag,
                    "name": rec.get("n") or tag,
                    "is_us": tag == normalize_tag(clan_tag),
                    "fame": max(0, fame),
                    "decks": max(0, decks),
                    "roster": roster,
                    "fame_per_deck": round(fame / decks, 1) if decks > 0 else 0.0,
                    # За один день можливо 4 колоди на людину.
                    "usage_pct": (min(100, round(max(0, decks) / possible * 100))
                                  if possible else 0),
                }
            )
        clans.sort(key=lambda c: -c["fame"])
        out.append({"day": int(d), "clans": clans})
        prev = cur
    return out


def race_overview(clan_tag, days_hint=None, section=None):
    """
    Гонка: поточна або будь-який завершений тиждень із лога.

    section=None — те, що йде зараз. Інакше беремо тиждень із riverracelog:
    там ті самі учасники всіх п'яти кланів, тож минулий тиждень рахується тим
    самим кодом, що й поточний. Дивитись назад потрібно саме для розбору — «чому
    ми програли той тиждень» без цифр перетворюється на суперечку.

    Повертає None, якщо офіційний API мовчить — вкладка тоді покаже це станом, а
    не порожнім екраном.
    """
    norm = normalize_tag(clan_tag)
    if not norm:
        return None

    if section is not None:
        return _past_week_overview(norm, int(section))

    race = api_request("currentriverrace", clan_tag=norm)
    if not race:
        logger.info("race_overview: currentriverrace для #%s не отримано", norm)
        return None

    views = []
    for entry in race.get("clans") or []:
        v = RiverRaceClanStandingView.from_api_entry(entry)
        if v:
            views.append(v)
    if not views:
        return None

    days = days_hint if days_hint else _battle_day(race, norm)
    from . import race_week_acc

    sec_now = _int(race.get("sectionIndex"))
    rows = [_clan_row(v, days, norm, race_week_acc.extra(norm, v.tag, sec_now)) for v in views]
    rows.sort(key=lambda r: -r["fame"])
    for i, r in enumerate(rows, 1):
        r["place"] = i

    season_id = race.get("seasonId")
    sec = _int(race.get("sectionIndex"))
    race_key = f"{river_race_season_id_key(season_id) or 'unk'}_{sec}"
    return {
        "days_detail": _days_breakdown(norm, race_key),
        "season_id": season_id,
        "section": sec,
        "day": days,
        "is_colosseum": _is_colosseum(norm, race),
        "is_past": False,
        "clans": rows,
        "season": _season_weeks(norm, season_id),
        "weeks": _past_weeks_index(norm),
        "group": _group_stability(norm),
    }


def _is_colosseum(clan_tag, race):
    """
    Колізей чи звичайний тиждень.

    Різниця не косметична: у колізеї слава накопичується за весь тиждень і човен
    нікуди не пливе, тож «скільки лишилось до фінішу» там питання без змісту.
    Правило «остання секція» хибне — сезон буває і з чотирьох тижнів, і з п'яти,
    тому питаємо лог.
    """
    try:
        from .sync_cw import _cw_colo_sections_for_clan_log, _cw_race_is_colosseum_week_from_log

        log = api_request("riverracelog", params={"limit": 25}, clan_tag=clan_tag)
        items = (log or {}).get("items") or []
        colo = _cw_colo_sections_for_clan_log(items, clan_tag) if items else None
        return bool(_cw_race_is_colosseum_week_from_log(race, colo))
    except Exception as e:  # noqa: BLE001 — без ознаки зріз усе одно має зібратись
        logger.debug("race_overview: колізей не визначено: %s", e)
        return False


def _log_items(clan_tag):
    log = api_request("riverracelog", params={"limit": 25}, clan_tag=clan_tag)
    items = (log or {}).get("items") or []
    return items if isinstance(items, list) else []


def _past_weeks_index(clan_tag):
    """Завершені тижні цього сезону — щоб було що обрати в перемикачі."""
    items = _log_items(clan_tag)
    if not items:
        return []
    seasons = [river_race_season_id_key(r.get("seasonId")) for r in items if isinstance(r, dict)]
    latest = next((s for s in seasons if s is not None), None)
    out = []
    for race in items:
        if not isinstance(race, dict):
            continue
        if latest is not None and river_race_season_id_key(race.get("seasonId")) != latest:
            continue
        out.append({"section": _int(race.get("sectionIndex")), "season_id": race.get("seasonId")})
    out.sort(key=lambda w: w["section"])
    return out


def _past_week_overview(clan_tag, section):
    """Завершений тиждень: ті самі числа, що й для поточного."""
    from .sync_cw import _cw_colo_sections_for_clan_log, _cw_race_is_colosseum_week_from_log

    items = _log_items(clan_tag)
    race = None
    for r in items:
        if isinstance(r, dict) and _int(r.get("sectionIndex")) == section:
            race = r
            break
    if not race:
        return None

    rows, our_rank = [], None
    for st in race.get("standings") or []:
        v = RiverRaceClanStandingView.from_api_entry(st)
        if not v:
            continue
        # Тиждень завершений — усі чотири бойові дні позаду.
        row = _clan_row(v, 4, clan_tag)
        row["rank"] = _int(st.get("rank")) or None
        if row["is_us"]:
            our_rank = row["rank"]
        rows.append(row)
    if not rows:
        return None
    rows.sort(key=lambda r: -r["fame"])
    for i, r in enumerate(rows, 1):
        r["place"] = r.get("rank") or i

    try:
        colo = _cw_colo_sections_for_clan_log(items, clan_tag)
        is_colo = bool(_cw_race_is_colosseum_week_from_log(race, colo))
    except Exception:  # noqa: BLE001
        is_colo = False

    past_key = f"{river_race_season_id_key(race.get('seasonId')) or 'unk'}_{section}"
    return {
        "days_detail": _days_breakdown(clan_tag, past_key, _log_ended_ts(race)),
        "season_id": race.get("seasonId"),
        "section": section,
        "day": 4,
        "is_colosseum": is_colo,
        "is_past": True,
        "our_rank": our_rank,
        "clans": rows,
        "season": _season_weeks(clan_tag, race.get("seasonId")),
        "weeks": _past_weeks_index(clan_tag),
        "group": _group_stability(clan_tag),
    }


def _log_ended_ts(race):
    """createdDate запису лога («20260915T094612.000Z») → unix-час. None — не розібрали."""
    from datetime import datetime, timezone

    raw = str((race or {}).get("createdDate") or "")
    try:
        return int(datetime.strptime(raw[:15], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None


def days_summary_line(clan_tag, race_key, ended_ts=None, lang="uk"):
    """
    Рядок для звіту «минулий тиждень»: слава нашого клану по днях і середнє за день.

    None — знімків того тижня немає (бот їх тоді ще не писав або тиждень стерся до 17.09.2026).
    """
    detail = _days_breakdown(normalize_tag(clan_tag), race_key, ended_ts)
    ours = {}
    for d in detail:
        for c in d["clans"]:
            if c["is_us"]:
                ours[d["day"]] = c
    if not ours:
        return None
    sp = lambda n: f"{n:,}".replace(",", " ")  # noqa: E731
    letter = "D" if lang == "en" else "Д"
    parts = [f"{letter}{day} {sp(ours[day]['fame'])}" if day in ours else f"{letter}{day} —" for day in range(1, 5)]
    fames = [c["fame"] for c in ours.values()]
    decks = sum(c["decks"] for c in ours.values())
    avg = round(sum(fames) / len(fames))
    per_deck = round(sum(fames) / decks) if decks else 0
    if lang == "en":
        return (f"📅 Fame by day: {' · '.join(parts)}\n"
                f"Daily average: <b>{sp(avg)}</b> · fame per deck: <b>{per_deck}</b>")
    return (f"📅 Слава по днях: {' · '.join(parts)}\n"
            f"Середнє за день: <b>{sp(avg)}</b> · слава на колоду: <b>{per_deck}</b>")


def _battle_day(race, clan_tag):
    """Бойовий день 1–4. Пізній імпорт: sync_cw тягне пів пакета."""
    from .sync_cw import _cw_race_day_1based_from_race_data

    try:
        return max(1, min(4, int(_cw_race_day_1based_from_race_data(race, clan_tag=clan_tag) or 1)))
    except Exception as e:  # noqa: BLE001 — без дня зріз усе одно має зібратись
        logger.debug("race_overview: день гонки не визначено: %s", e)
        return 1


def _season_weeks(clan_tag, season_id):
    """Місця нашого клану по тижнях цього сезону — з офіційного лога."""
    log = api_request("riverracelog", params={"limit": 25}, clan_tag=clan_tag)
    items = (log or {}).get("items") or []
    if not isinstance(items, list):
        return []
    want = river_race_season_id_key(season_id)
    out = []
    for race in items:
        if not isinstance(race, dict):
            continue
        if want is not None and river_race_season_id_key(race.get("seasonId")) != want:
            continue
        for st in race.get("standings") or []:
            v = RiverRaceClanStandingView.from_api_entry(st)
            if not v or v.tag != normalize_tag(clan_tag):
                continue
            parts = river_race_participants_dedupe_by_tag(v.participants)
            out.append(
                {
                    "section": _int(race.get("sectionIndex")),
                    "rank": _int(st.get("rank")) or None,
                    "trophy_change": _int(st.get("trophyChange")),
                    "fame": sum(_int(p.fame) for p in parts),
                }
            )
            break
    out.sort(key=lambda r: r["section"])
    return out


def _group_stability(clan_tag):
    """
    Чи та сама п'ятірка тримається весь сезон.

    Питання не пусте: якщо група фіксована, керівник аналізує суперників один раз
    на сезон; якщо її перескладають щотижня — аналіз має сенс лише на цей тиждень.
    Замість здогадів дивимось у лог: скільки разів повторюються ті самі теги.
    """
    log = api_request("riverracelog", params={"limit": 25}, clan_tag=clan_tag)
    items = (log or {}).get("items") or []
    if not isinstance(items, list) or len(items) < 2:
        return {"weeks_seen": len(items) if isinstance(items, list) else 0, "stable": None}

    groups = []
    for race in items[:5]:
        tags = set()
        for st in race.get("standings") or []:
            v = RiverRaceClanStandingView.from_api_entry(st)
            if v and v.tag:
                tags.add(v.tag)
        if tags:
            groups.append(tags)
    if len(groups) < 2:
        return {"weeks_seen": len(groups), "stable": None}

    first = groups[0]
    same = all(g == first for g in groups[1:])
    # Скільки суперників у середньому переходить із тижня в тиждень.
    overlaps = [len(first & g) for g in groups[1:]]
    return {
        "weeks_seen": len(groups),
        "stable": bool(same),
        "avg_overlap": round(sum(overlaps) / len(overlaps), 1) if overlaps else None,
        "size": len(first),
    }
