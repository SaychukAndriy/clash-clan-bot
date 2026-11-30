"""
Накопичувач тижня гонки: слава й колоди тих, хто ВИЙШОВ із клану посеред тижня (борг 1, 17.09.2026).

`currentriverrace.participants` не тримає тих, хто вийшов: разом із людиною зі списку зникають її
слава й колоди. `riverracelog` того ж тижня віддає всіх (124 проти 71), тому після закриття тижня
наші цифри збігаються з RoyaleAPI, а в живому — розходяться до 3%: і середнє «слава на колоду», і
сума слави клану у вкладці «Гонка».

Як лагодимо: кожен такт синхронізації (2 хв, `cw_snapshot_today_played_for_clan`) бот порівнює
список учасників КОЖНОГО клану групи з попереднім. Хто зник — його останні (найбільші) слава й
колоди лягають у `archive/race_week/<наш ТЕГ>.json`. Повернувся в клан — прибираємо: гра знову
показує його цифри сама. Попередній список живе лише в пам'яті: після перезапуску перший такт
тільки запам'ятовує базу (хто вийшов, поки бот лежав, — не спіймаємо; це краще, ніж вигадати).

Файл пишемо лише коли хтось зник або повернувся — тобто рідко. Новий тиждень (інша секція або
запис старший за 6.5 доби) — з нуля. Сезон не звіряємо: `seasonId` гра віддає не завжди.
Читати можуть обидва процеси (`extra`), писати — лише бот (`is_read_only`).
"""
import json
import os
import time

from .logging_config import module_logger

logger = module_logger(__name__)

WEEK_MAX_AGE_SEC = int(6.5 * 86400)
_last = {}          # наш тег → {"section": n, "clans": {тег клану: {тег гравця: [слава, колоди]}}}
_cache = {}         # шлях → (mtime, дані)


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def _dir():
    from .config_runtime import DB_FILE

    return os.path.join(os.path.dirname(os.path.abspath(DB_FILE)) or ".", "archive", "race_week")


def _path(our):
    return os.path.join(_dir(), f"{_norm(our)}.json")


def load(our):
    path = _path(our)
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    hit = _cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:  # noqa: BLE001
        logger.warning("race_week: %s не читається: %s", path, e)
        return {}
    _cache[path] = (mtime, data)
    return data


def _save(our, data):
    from .templates_db import is_read_only

    if is_read_only():
        return
    os.makedirs(_dir(), exist_ok=True)
    path = _path(our)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)
    _cache[path] = (os.path.getmtime(path), data)


def _current_week(data, section, now):
    return (bool(data) and data.get("section") == section
            and now - int(data.get("started_ts") or 0) < WEEK_MAX_AGE_SEC)


def observe(our, section, clans, now=None):
    """
    Один такт. `clans` — {тег клану: {тег гравця: (слава, колоди)}} з живого списку учасників.
    Повертає, скільки людей цього такту зникло або повернулось.
    """
    our, now = _norm(our), int(now or time.time())
    section = int(section or 0)
    data = load(our)
    changed = False
    if not _current_week(data, section, now):
        data = {"section": section, "started_ts": now, "departed": {}}
        changed = bool(load(our))  # старий тиждень на диску — перезаписати, щоб не читали чуже
    departed = data.setdefault("departed", {})

    prev = _last.get(our)
    if prev is None or prev.get("section") != section:
        prev = {"section": section, "clans": {}}
    moves = 0
    clans = {_norm(c): pl for c, pl in (clans or {}).items()}
    for ctag, players in list(clans.items()):
        was = prev["clans"].get(ctag) or {}
        if was and len(players) < len(was) / 2:
            # Пів клану за дві хвилини не виходить — це збій відповіді гри. Такт пропускаємо й
            # тримаємо попередній список, інакше всі «зниклі» лягли б у вибулих.
            logger.info("race_week: %s — у %s раптом %s учасників замість %s, пропускаю такт",
                        our, ctag, len(players), len(was))
            clans[ctag] = was
            continue
        gone = departed.setdefault(ctag, {})
        for ptag in list(gone):
            if ptag in players:          # повернувся — гра знову рахує його сама
                gone.pop(ptag)
                moves += 1
        for ptag, (fame, decks) in was.items():
            if ptag not in players and (int(fame) > 0 or int(decks) > 0):
                old = gone.get(ptag) or [0, 0]
                gone[ptag] = [max(int(old[0]), int(fame)), max(int(old[1]), int(decks))]
                moves += 1
        if not gone:
            departed.pop(ctag, None)
    _last[our] = {"section": section,
                  "clans": {c: {p: (int(v[0]), int(v[1])) for p, v in pl.items()} for c, pl in clans.items()}}
    if moves or changed:
        _save(our, data)
        if moves:
            logger.info("race_week: %s — вийшли/повернулись %s (кланів із вибулими: %s)", our, moves, len(departed))
    return moves


def extra(our, clan_tag, section, now=None):
    """(слава, колоди) тих, хто вийшов із `clan_tag` цього тижня. (0, 0) — нікого або тиждень інший."""
    data = load(our)
    if not _current_week(data, int(section or 0), int(now or time.time())):
        return 0, 0
    gone = (data.get("departed") or {}).get(_norm(clan_tag)) or {}
    return sum(int(v[0]) for v in gone.values()), sum(int(v[1]) for v in gone.values())


def clans_from_race(race_data):
    """{тег клану: {тег гравця: (слава, колоди)}} із відповіді currentriverrace."""
    from .river_race import RiverRaceClanStandingView, river_race_participants_dedupe_by_tag

    out = {}
    for entry in (race_data or {}).get("clans") or []:
        v = RiverRaceClanStandingView.from_api_entry(entry)
        if not v or not v.tag:
            continue
        out[v.tag] = {p.tag: (int(p.fame or 0), int(p.decks_used or 0))
                      for p in river_race_participants_dedupe_by_tag(v.participants) if p.tag}
    return out
