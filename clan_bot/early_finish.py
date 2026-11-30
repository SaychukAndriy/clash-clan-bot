"""
🏁 Клан фінішував гонку раніше 4-го дня (власник і Артем, 19.10.2026).

Що відбувається в грі. Фінішувавши (лодка 10 000), клан на решті бойових днів може грати далі — колоди
рахуються в `decksUsed`, але слави не дають (заміряно: Defenders 137_1 — слава після 3-го дня 93 850, після 4-го
та сама, а колод +89). Через це:
- перевірка 4-го дня бачила «0/4» у всіх і слала список боржників, хоча грати вже не треба;
- рейтинг ділив славу на 16 колод замість 12 (Bil11: 2 500 / 16 = 156 замість 2 500 / 12 = 208).

Тут — дві речі:
- `race_finished(race, clan)` — чи клан фінішував (гра ставить `finishTime`; без нього — лодка ≥ 10 000);
- `effective(...)` — скільки колод гравця «з славою»: точні колоди на кінець 3-го дня з денного знімка
  (`race_overview.record_day_snapshot` пише їх для свого клану з 19.10.2026), а для давніших тижнів —
  не більше 12 (три дні по 4) і не менше, ніж потрібно на таку славу (225 за колоду).
"""
import time
from datetime import datetime, timezone

FINISH_FAME = 10000
DAY3_DECKS = 12
MAX_FAME_PER_DECK = 225


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def race_finished(race, clan_tag):
    """Клан фінішував у цій гонці (currentriverrace / запис журналу). Колізей не враховуємо — там інша шкала."""
    want = _norm(clan_tag)
    for c in (race or {}).get("clans") or [st.get("clan") for st in (race or {}).get("standings") or []] or []:
        c = c or {}
        if _norm(c.get("tag")) != want:
            continue
        ft = str(c.get("finishTime") or "")
        if ft and not ft.startswith("1969"):
            return True
        try:
            return int(c.get("fame") or 0) >= FINISH_FAME and str((race or {}).get("periodType") or "") != "colosseum"
        except (TypeError, ValueError):
            return False
    return False


def finished_by_day3(days, clan_tag):
    """За денними знімками гонки: слава клану після 4-го дня та сама, що після 3-го, а колод більше."""
    c = _norm(clan_tag)
    d3 = ((days or {}).get("3") or {}).get(c)
    d4 = ((days or {}).get("4") or {}).get(c)
    return bool(d3 and d4 and int(d3.get("f") or 0) > 0 and int(d4.get("f") or 0) == int(d3.get("f") or 0)
                and int(d4.get("d") or 0) > int(d3.get("d") or 0))


def _parse_ts(created):
    try:
        return int(datetime.strptime(str(created)[:15], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp())
    except (TypeError, ValueError):
        return None


def week_days_for(clan_tag, section, end_ts=None):
    """Денні знімки тижня (архів + живий) з тим самим `section`, що закінчився біля `end_ts`."""
    from . import archive_store
    from .templates_db import db

    weeks = list(archive_store.race_days_weeks(_norm(clan_tag)) or [])
    live = (db.get("race_days") or {}).get(_norm(clan_tag))
    if live:
        weeks.append(live)
    best = None
    for w in weeks:
        if int(w.get("section") or 0) != int(section or 0):
            continue
        st = int(w.get("started_ts") or 0)
        if end_ts and not (st - 86400 <= end_ts <= st + 9 * 86400):
            continue
        if best is None or st > int(best.get("started_ts") or 0):
            best = w
    return (best or {}).get("days") or None


def effective(fame, decks, day3=None):
    """(слава, колоди «зі славою») гравця для тижня з раннім фінішем."""
    fame, decks = float(fame or 0), int(decks or 0)
    if day3:
        f3, d3 = float(day3[0] or 0), int(day3[1] or 0)
        if d3:
            return max(fame, f3), d3
    floor = -(-int(fame) // MAX_FAME_PER_DECK) if fame > 0 else 0
    return fame, max(floor, min(decks, DAY3_DECKS))


def adjust_log_week(clan_tag, race, week_stats):
    """
    Тиждень журналу гонок: фінішували раніше 4-го дня — колоди гравців → «зі славою». True — тиждень такий
    (тоді далі йому дописують синтетичний 4-й день, як і раніше для «пива за 3 дні»).
    """
    days = week_days_for(clan_tag, race.get("sectionIndex"), _parse_ts(race.get("createdDate")))
    early = finished_by_day3(days, clan_tag) if days else False
    if not early:
        return False
    pl = (((days or {}).get("3") or {}).get(_norm(clan_tag)) or {}).get("pl") or {}
    for tag, v in week_stats.items():
        if tag.startswith("_") or not isinstance(v, dict) or not v.get("fame"):
            continue
        v["fame"], v["decks"] = effective(v.get("fame"), v.get("decks"), pl.get(_norm(tag)))
    return True


def live_early(clan_tag):
    """Живий тиждень: клан уже фінішував раніше 4-го дня (за денними знімками)."""
    from .templates_db import db

    live = (db.get("race_days") or {}).get(_norm(clan_tag)) or {}
    if time.time() - int(live.get("started_ts") or 0) > 7 * 86400:
        return False
    return finished_by_day3(live.get("days"), clan_tag)


def live_day3(clan_tag):
    from .templates_db import db

    live = (db.get("race_days") or {}).get(_norm(clan_tag)) or {}
    return ((((live.get("days") or {}).get("3") or {}).get(_norm(clan_tag))) or {}).get("pl") or {}
