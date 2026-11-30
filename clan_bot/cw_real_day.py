"""
Колоди за бойовий день — за СПРАВЖНІМ кінцем дня гри (30.09.2026).

Чому. Останній знімок колод бот робив за 10–5 хв до заданого в Налаштуваннях кінця дня, а гра закриває
день щоразу трохи інакше: заміряно по `riverracelog.createdDate` за 6 тижнів — у Family Ukraine задано
12:25, а гра закривала о 12:30–12:38; у Defenders 12:45 проти 12:53–13:03; раз на кілька тижнів день
зсувався на 20–25 хв. Усі, хто грав у цю щілину, потрапляли в «не відіграв».

Як. У кожному такті синхронізації бот і так читає поточну гонку. У ній є:
- `periodIndex` — номер дня сезону; він міняється рівно тоді, коли гра перемикає день;
- `decksUsed` гравця — колоди за ВЕСЬ тиждень, не обнуляються щодня; `decksUsedToday` — за сьогодні.

Для поточного дня тримаємо початок (max з decksUsed − decksUsedToday) і найбільший decksUsed. Коли
`periodIndex` змінився, старий день чекає SETTLE_SEC, а тоді закривається: кінець = max(його найбільший
decksUsed, початок нового дня), зіграно = кінець − початок (≤ 4). Максимуми й очікування — бо в мить зміни
дня гра ще кілька хвилин віддає вчорашній decksUsedToday, і різниця вийшла б меншою за правду.

Знімок за 5 хв до кінця лишається: він фіксує склад дня й працює, якщо зміну дня бот проґавив
(перезапуск, збій API). Точне число з цього модуля лише ДОПИСУЄ його вгору — див. `merge_day`.
"""
import time

STORE = "cw_real_day"
BATTLE_TYPES = ("warday", "colosseum")
KEEP_DONE = 12
SETTLE_SEC = 15 * 60   # скільки чекаємо після зміни дня, поки decksUsedToday гри стане свіжим


def participants(race_data, clan_norm, norm_tag):
    """{тег: (decksUsed, decksUsedToday)} нашого клану з відповіді currentriverrace."""
    out = {}
    for c in (race_data or {}).get("clans") or []:
        if not isinstance(c, dict) or norm_tag(c.get("tag") or "") != clan_norm:
            continue
        for p in c.get("participants") or []:
            tag = norm_tag((p or {}).get("tag") or "")
            if not tag:
                continue
            try:
                du = max(0, int(p.get("decksUsed") or 0))
                dut = max(0, int(p.get("decksUsedToday") or 0))
            except (TypeError, ValueError):
                continue
            out[tag] = (du, dut)
    return out


def observe(db, clan_norm, race_data, game_day, parts, now=None):
    """
    Один такт. Повертає {"section", "day", "played": {тег: 0–4}, "ts"} для дня, що закрився, або None.
    `game_day` — бойовий день за лічильником гри (sync_cw.cw_race_day_by_game_clock), None — тренування чи
    невідомо; `parts` — `participants(...)`.

    День закриваємо не в першому такті після зміни `periodIndex`, а через SETTLE_SEC: у мить зміни гра ще
    віддає вчорашній decksUsedToday, і «початок нового дня» (= кінець старого) виходить заниженим. За
    15 хв він устаткувався, тож кінець старого дня = max(його найбільший decksUsed, початок нового).
    Новий тиждень (інший sectionIndex) — тижневий лічильник обнулився, закриваємо одразу за останнім
    побаченим.
    """
    now = int(now or time.time())
    try:
        pi = int((race_data or {}).get("periodIndex"))
        section = int((race_data or {}).get("sectionIndex"))
    except (TypeError, ValueError):
        return None
    if not parts:
        return None          # гра не віддала учасників — не чіпаємо, щоб не закрити день порожнечею
    st = db.setdefault(STORE, {}).setdefault(clan_norm, {})
    cur = st.get("cur")
    if cur and cur.get("pi") != pi:
        if cur.get("day"):
            st["prev"] = cur                     # день скінчився — чекаємо, доки новий устаткується
        cur = None
    ptype = str((race_data or {}).get("periodType") or "").lower()
    if cur is None:
        cur = {"pi": pi, "section": section, "day": game_day if ptype in BATTLE_TYPES and game_day else None,
               "start": {}, "top": {}, "since": now}
    for tag, (du, dut) in parts.items():
        cur["start"][tag] = max(int(cur["start"].get(tag, 0)), du - dut)
        if cur.get("day"):
            cur["top"][tag] = max(int(cur["top"].get(tag, 0)), du)
    st["cur"] = cur

    prev = st.get("prev")
    if not prev:
        return None
    same_week = prev.get("section") == section
    if same_week and now - int(cur.get("since") or now) < SETTLE_SEC:
        return None
    end = dict(prev.get("top") or {})
    if same_week:
        for tag, v in (cur.get("start") or {}).items():
            end[tag] = max(int(end.get(tag, 0)), int(v))
    start = prev.get("start") or {}
    played = {t: min(4, max(0, int(v) - int(start.get(t, 0)))) for t, v in end.items() if t in start}
    closed = {"section": prev.get("section"), "day": int(prev["day"]), "played": played, "ts": now}
    st.pop("prev", None)
    done = st.setdefault("done", [])
    done.append({"section": closed["section"], "day": closed["day"], "ts": now})
    del done[:-KEEP_DONE]
    return closed


def merge_day(day_map, played, roster_day=None, current_roster=None):
    """
    Дописати точні числа в кошик дня. Повертає список тегів, яким число ЗБІЛЬШИЛИ.

    Лише вгору: знімок може недорахувати останні хвилини, але не переплюсувати. Нових людей додаємо,
    лише якщо вони були в складі того дня (`roster_day`), а коли знімка того дня не було зовсім — у
    поточному складі: у participants гри лишаються й ті, кого давно ротували.
    """
    raised = []
    allowed = set(roster_day or ()) or (set(current_roster or ()) if not day_map else set())
    for tag, v in (played or {}).items():
        v = int(v)
        if tag in day_map:
            if v > int(day_map[tag] or 0):
                day_map[tag] = v
                raised.append(tag)
        elif tag in allowed:
            day_map[tag] = v
            raised.append(tag)
    return raised
