"""
Власний архів тижнів КВ.

Навіщо: офіційний riverracelog віддає лише ~10 останніх тижнів незалежно від
limit. Усе старше зникає назавжди. Раз на кілька годин переписуємо звідти
підсумки в свою БД — і через рік у клану є історія за рік, а не за два місяці.

Записуємо ПІДСУМКИ, а не сирий лог: кілька кілобайт на тиждень замість мегабайтів.
Ключ тижня — той самий "сезон_секція", що й у решті проєкту, щоб не з'явилось
третє визначення того самого (див. CLAUDE.md про розбіжні ключі гонки).
"""

import json
import time

from .clan_api import api_request, normalize_tag
from .logging_config import logger
from .river_race import (
    RiverRaceClanStandingView,
    river_race_participants_dedupe_by_tag,
    river_race_season_id_key,
)
from .templates_db import db, save_db

# Як часто перевіряти лог на нові завершені тижні. Тиждень триває 7 днів, тож
# частіше немає сенсу — це лише зайві запити до API.
WEEK_ARCHIVE_MIN_SYNC_INTERVAL_SEC = 6 * 3600
# Скільки тижнів тримаємо на клан. 260 — це п'ять років; впиратись у це нікому
# не доведеться, але й безмежно рости словник не буде.
WEEK_ARCHIVE_MAX_WEEKS = 260

# Поіменні результати важать у сотні разів більше за підсумок тижня, тож
# тримаємо їх лише за пів року. Підсумки по клану лишаються за всі роки —
# вони копійчані, а тренд по них будується той самий.
WEEK_ARCHIVE_PLAYER_WEEKS = 26


def _week_key(season_id, section):
    sid = river_race_season_id_key(season_id)
    return f"{sid if sid is not None else 'unk'}_{int(section or 0)}"


def _summarize(view, standing, race, is_colosseum):
    """Підсумок тижня по клану — те, з чого потім будуються середні й тренд."""

    def _int(v):
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0

    parts = river_race_participants_dedupe_by_tag(view.participants)
    fame = sum(_int(p.fame) for p in parts)
    decks = sum(_int(p.decks_used) for p in parts)
    played = [p for p in parts if _int(p.decks_used) > 0]
    top = max(parts, key=lambda p: _int(p.fame), default=None)
    return {
        "season_id": race.get("seasonId"),
        "section": _int(race.get("sectionIndex")),
        "rank": _int((standing or {}).get("rank")) or None,
        "trophy_change": _int((standing or {}).get("trophyChange")),
        "fame": fame,
        "decks": decks,
        # Скільки людей узагалі грало: 140 000 слави силами 30 гравців і силами
        # 50 — це різні клани, а за самою сумою вони однакові.
        "participants": len(parts),
        "played": len(played),
        "fame_per_deck": round(fame / decks, 1) if decks else 0.0,
        "top_name": (top.name if top else None),
        "top_fame": _int(top.fame) if top else 0,
        # Поіменно — лише ті, хто грав. Ключі короткі навмисно: цей список
        # лежить у БД, яка переписується цілком на кожне збереження.
        "players": [
            {"t": p.tag, "n": p.name, "f": _int(p.fame), "d": _int(p.decks_used)}
            for p in played
        ],
        "is_colosseum": bool(is_colosseum),
        "saved_ts": int(time.time()),
    }


def cw_week_archive_sync(clan_tag, *, force=False):
    """
    Дописує в архів усі завершені тижні, яких там ще немає.

    Ідемпотентна: наявні тижні не переписує, тож можна кликати як завгодно часто.
    Перший запуск забирає одразу всі ~10 тижнів, що лежать у лозі.
    Повертає скільки тижнів додано (0 — нових немає або ще рано).
    """
    from .sync_cw import (  # пізній імпорт: sync_cw тягне пів пакета
        _cw_colo_sections_for_clan_log,
        _cw_race_is_colosseum_week_from_log,
    )

    norm = normalize_tag(clan_tag)
    if not norm:
        return 0

    # Архів живе у власному файлі клану, а не в загальній базі: він
    # дописується раз на тиждень і більше не міняється, а `save_db` переписує
    # базу цілком десятки разів на день (див. clan_bot/archive_store.py).
    from . import archive_store

    # Знімок «як було» — щоб наприкінці точно знати, чи є що писати.
    # Лічильників added/upgraded/trimmed для цього замало: обрізання зайвих
    # тижнів теж міняє архів, а в них не потрапляє.
    loaded = json.loads(json.dumps(archive_store.weeks_for(norm)))
    clan_store = dict(loaded)
    meta = db.setdefault("cw_week_archive_meta", {}).setdefault(norm, {})
    now = int(time.time())
    if not force and now - int(meta.get("last_sync_ts") or 0) < WEEK_ARCHIVE_MIN_SYNC_INTERVAL_SEC:
        return 0

    log = api_request("riverracelog", params={"limit": 25}, clan_tag=norm)
    items = (log or {}).get("items") or (log or {}).get("item") or []
    if not isinstance(items, list) or not items:
        # API мовчить — час останньої спроби НЕ оновлюємо, щоб спробувати знову
        # раніше, ніж через шість годин.
        return 0

    colo_sections = _cw_colo_sections_for_clan_log(items, norm)
    added = 0
    upgraded = 0
    for race in items:
        if not isinstance(race, dict):
            continue
        standing, view = None, None
        for st in race.get("standings") or []:
            v = RiverRaceClanStandingView.from_api_entry(st)
            if v and v.tag == norm:
                standing, view = st, v
                break
        if not view:
            continue
        try:
            section = int(race.get("sectionIndex") or 0)
        except (TypeError, ValueError):
            section = 0
        key = _week_key(race.get("seasonId"), section)
        existing = clan_store.get(key)
        # Тиждень, збережений до появи поіменних результатів, доповнюємо один
        # раз — інакше аналітика по гравцях почалась би з нуля, хоча дані ще
        # лежать в офіційному лозі.
        if existing is not None and "players" in existing:
            continue
        clan_store[key] = _summarize(
            view,
            standing,
            race,
            _cw_race_is_colosseum_week_from_log(race, colo_sections),
        )
        if existing is None:
            added += 1
        else:
            upgraded += 1

    if len(clan_store) > WEEK_ARCHIVE_MAX_WEEKS:
        # Лишаємо найсвіжіші: ключ "сезон_секція" сортується правильно лише
        # числами, тому спираємось на збережені поля, а не на рядок ключа.
        newest = sorted(
            clan_store.items(),
            key=lambda kv: (
                river_race_season_id_key(kv[1].get("season_id")) or 0,
                kv[1].get("section") or 0,
            ),
            reverse=True,
        )[:WEEK_ARCHIVE_MAX_WEEKS]
        # Раніше тут же клали назад у db["cw_week_archive"]; тепер архів живе
        # у власному файлі й записується наприкінці, разом з рештою змін.
        clan_store = dict(newest)

    # Поіменні результати лишаємо лише в найсвіжіших тижнях.
    ordered = sorted(
        clan_store.values(),
        key=lambda r: (
            river_race_season_id_key(r.get("season_id")) or 0,
            r.get("section") or 0,
        ),
        reverse=True,
    )
    trimmed = 0
    for row in ordered[WEEK_ARCHIVE_PLAYER_WEEKS:]:
        if row.pop("players", None) is not None:
            trimmed += 1

    meta["last_sync_ts"] = now
    meta["weeks"] = len(clan_store)
    if clan_store != loaded:
        # Спершу архів у власний файл, і лише потім базу з метаданими. Якщо
        # архів не записався, `last_sync_ts` не має відсунутись: інакше бот
        # вирішить, що вже все зробив, і повернеться до цього лише за шість
        # годин — а тиждень тим часом випаде з логу гри назавжди.
        if not archive_store.save_weeks(norm, clan_store):
            logger.error("cw_week_archive: #%s НЕ збережено — метадані не чіпаю", norm)
            return 0
        logger.info(
            "cw_week_archive: #%s додано %s, доповнено %s, згорнуто %s, усього %s",
            norm, added, upgraded, trimmed, len(clan_store),
        )
    save_db(db)
    return added


def _early_adjusted(clan_tag, row):
    """
    Тиждень, де клан фінішував раніше 4-го дня (clan_bot/early_finish.py): колоди 4-го дня славу не дають, тож
    гравцям і клану рахуємо колоди «зі славою». Збережене в архіві НЕ міняємо — лише копію для читання.
    """
    if not row or row.get("is_colosseum") or not row.get("players"):
        return row
    try:
        from . import early_finish

        days = early_finish.week_days_for(clan_tag, row.get("section"), int(row.get("saved_ts") or 0) or None)
        if not days or not early_finish.finished_by_day3(days, clan_tag):
            return row
        pl = ((days.get("3") or {}).get(normalize_tag(clan_tag)) or {}).get("pl") or {}
        players = []
        for p in row["players"]:
            f, d = early_finish.effective(p.get("f"), p.get("d"), pl.get(normalize_tag(p.get("t"))))
            players.append(dict(p, d=d, d_raw=int(p.get("d") or 0)))   # d_raw — скільки справді зіграв
        decks = sum(int(p.get("d") or 0) for p in players)
        return dict(row, players=players, decks=decks, early_finish=True,
                    fame_per_deck=round(int(row.get("fame") or 0) / decks, 1) if decks else 0.0)
    except Exception:  # noqa: BLE001 — збій поправки не має ламати архів
        return row


def cw_week_archive_rows(clan_tag, limit=None):
    """Тижні клану від найсвіжішого до найстарішого — для панелі й звітів."""
    norm = normalize_tag(clan_tag)
    from . import archive_store

    rows = [_early_adjusted(norm, r) for r in archive_store.weeks_for(norm).values()]
    rows.sort(
        key=lambda r: (
            river_race_season_id_key(r.get("season_id")) or 0,
            r.get("section") or 0,
        ),
        reverse=True,
    )
    return rows[:limit] if limit else rows


def cw_week_archive_stats(clan_tag, weeks=4):
    """
    Середні за останні N тижнів — те, за чим порівнюють клани.

    Колізей рахуємо окремо: там інша шкала колод, і змішувати його зі звичайними
    тижнями означає отримати середнє, якого не існує в природі.

    Кубки — виняток: вони однакові в будь-якому тижні, тож беруться з УСІХ.
    """
    all_rows = cw_week_archive_rows(clan_tag, weeks)
    rows = [r for r in all_rows if not r.get("is_colosseum")]
    if not rows:
        return None
    n = len(rows)
    decks = sum(int(r.get("decks") or 0) for r in rows)
    fame = sum(int(r.get("fame") or 0) for r in rows)
    return {
        "weeks": n,
        "avg_fame": round(fame / n),
        "avg_decks": round(decks / n),
        "fame_per_deck": round(fame / decks, 1) if decks else 0.0,
        "avg_played": round(sum(int(r.get("played") or 0) for r in rows) / n, 1),
        "best_rank": min((r["rank"] for r in rows if r.get("rank")), default=None),
        # З усіх тижнів вікна, а не лише з тих, що лишились після відсіву.
        "trophy_change": sum(int(r.get("trophy_change") or 0) for r in all_rows),
    }


# Скільки колод один гравець може відіграти за тиждень: чотири бойові дні по
# чотири. Від цього рахується «використання» — головне число тижня.
DECKS_PER_PLAYER_WEEK = 16


def cw_week_archive_period(clan_tag, weeks=8, with_colosseum=False):
    """
    Зріз за період: підсумки по клану плюс поіменні результати.

    Усе з власного архіву, без жодного звернення до API гри. Тому вкладка
    аналітики працює й тоді, коли Supercell мовчить — а мовчить він регулярно.

    Колізей за замовчуванням не беремо: там інша шкала колод, і середнє з ним
    описує тиждень, якого не існує в природі.

    **Але кубки рахуються з УСІХ тижнів вікна, зокрема колізейних.** Слава й
    колоди в колізеї міряються інакше — кубки ні: вони однакові в будь-якому
    тижні й нікуди не діваються. Доти виходило «0 кубків за 4 тижні» у клану,
    який за ці тижні втратив 50 — рівно тому, що втратив їх у колізеї, а той
    із підрахунку випадав.
    """
    all_rows = cw_week_archive_rows(clan_tag)
    all_rows = all_rows[:weeks] if weeks else all_rows
    if not all_rows:
        return None
    # Колізей лишається у тренді, але не в середніх: побачити його на графіку
    # корисно, а домішувати в середнє — ні, там інша шкала колод.
    rows = all_rows if with_colosseum else [r for r in all_rows if not r.get("is_colosseum")]
    if not rows:
        rows = all_rows

    n = len(rows)
    fame = sum(int(r.get("fame") or 0) for r in rows)
    decks = sum(int(r.get("decks") or 0) for r in rows)
    played = sum(int(r.get("played") or 0) for r in rows)
    ranks = [r["rank"] for r in rows if r.get("rank")]
    # Скільки з можливого клан узяв: рахуємо від тих, хто взагалі грав, а не від
    # 50 місць. Інакше клан із неповним складом виглядає провальним, хоча ті,
    # хто є, відіграли все.
    possible = played * DECKS_PER_PLAYER_WEEK
    usage = round(decks / possible * 100, 1) if possible else 0.0

    # Тренд: від старішого до новішого, щоб стовпчики читались зліва направо.
    trend = [
        {
            "key": _week_key(r.get("season_id"), r.get("section")),
            "season_id": r.get("season_id"),
            "section": r.get("section"),
            "fame": int(r.get("fame") or 0),
            "rank": r.get("rank"),
            "decks": int(r.get("decks") or 0),
            "played": int(r.get("played") or 0),
            "trophy_change": int(r.get("trophy_change") or 0),
            "is_colosseum": bool(r.get("is_colosseum")),
        }
        for r in reversed(all_rows)
    ]

    return {
        "weeks": n,
        "weeks_total": len(all_rows),
        "weeks_with_players": sum(1 for r in rows if r.get("players") is not None),
        "avg_fame": round(fame / n),
        "avg_decks": round(decks / n),
        "avg_played": round(played / n, 1),
        "fame_per_deck": round(fame / decks, 1) if decks else 0.0,
        "usage_pct": usage,
        "best_rank": min(ranks, default=None),
        "avg_rank": round(sum(ranks) / len(ranks), 1) if ranks else None,
        # З усіх тижнів вікна, а не лише з тих, що лишились після відсіву.
        "trophy_change": sum(int(r.get("trophy_change") or 0) for r in all_rows),
        "trend": trend,
        "players": _players_over_weeks(rows),
    }


def _players_over_weeks(rows):
    """
    Поіменний підсумок за ті тижні зрізу, де збережено склад.

    Головне тут — ЯВКА. Гравець із 3500 слави за один тиждень із восьми і
    гравець із 3000 щотижня в сумі виглядають схоже, а це різні люди; саме на
    цьому раніше й помилялися рейтинги.
    """
    weeks = [r for r in rows if r.get("players") is not None]
    if not weeks:
        return []
    total_weeks = len(weeks)
    # Від старішого до новішого — щоб історія читалась як графік.
    ordered = list(reversed(weeks))

    acc = {}
    for idx, week in enumerate(ordered):
        for p in week.get("players") or []:
            tag = p.get("t")
            if not tag:
                continue
            rec = acc.setdefault(
                tag,
                {"tag": tag, "name": p.get("n") or tag, "fame": 0, "decks": 0,
                 "weeks": 0, "best": 0, "hist": [0] * total_weeks},
            )
            f = int(p.get("f") or 0)
            rec["name"] = p.get("n") or rec["name"]
            rec["fame"] += f
            rec["decks"] += int(p.get("d") or 0)
            rec["weeks"] += 1
            rec["best"] = max(rec["best"], f)
            rec["hist"][idx] = f

    out = []
    for rec in acc.values():
        w = rec["weeks"]
        out.append(
            {
                **rec,
                "total_weeks": total_weeks,
                # Середнє рахуємо за тижні, коли людина грала: ділити на всі
                # означало б карати двічі — і явкою, і середнім.
                "avg_fame": round(rec["fame"] / w) if w else 0,
                "fame_per_deck": round(rec["fame"] / rec["decks"], 1) if rec["decks"] else 0.0,
                "attendance": round(w / total_weeks * 100),
                "usage_pct": round(rec["decks"] / (w * DECKS_PER_PLAYER_WEEK) * 100)
                if w else 0,
            }
        )
    out.sort(key=lambda r: (-r["fame"], r["name"].lower()))
    return out
