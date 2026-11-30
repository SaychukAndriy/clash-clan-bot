"""
Історія гравців: щоденний знімок профілю гри — звідси прогрес і активність.

**Чому знімок, а не журнал боїв.** Гра віддає лише ~30 останніх боїв, а
графіка «за місяці» заднім числом не буває. Зате в профілі є лічильники за
все життя акаунта: `battleCount`, `wins`, `losses`, `totalDonations`… Різниця
двох сусідніх знімків — це і є активність за день, без жодного журналу.
Один запит на гравця на добу: ~210 гравців наших кланів — хвилина-півтори.

Заднім числом історії немає: перша точка — день, коли бот почав писати. Екран
про це каже прямо.

Файл на гравця (`archive/player_history/<ТЕГ>.json`), а не розділ бази: дані
append-only, а `save_db` переписує базу цілком. Пише лише бот.

Модуль має дві частини: чисті функції (знімок, злиття, розбір для екрана,
частки «вищий, ніж у X%») і прохід планувальника внизу.
"""
import threading
import time
from datetime import datetime, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

# Порядок полів у рядку знімка. Рядок — список, а не словник: 400 днів на
# гравця × 210 гравців, і назви полів у кожному рядку роздували б файли вдесятеро.
FIELDS = ("d", "tr", "best", "w", "l", "bc", "three", "cl", "don", "wdw", "poln", "polt")
KEEP_DAYS = 400
DAILY_ON_SCREEN = 30
SERIES_ON_SCREEN = 120

# Прохід стартує щогодини, але знімає лише тих, у кого знімка за сьогодні ще
# немає, і не раніше за цю годину UTC (06:00 за Києвом): інакше після кожного
# перезапуску бота «день» починався б у випадковий час і денні різниці були б
# то за 20 годин, то за 28.
DAY_STARTS_UTC_HOUR = 3
PAUSE_SEC = 0.2


def _int(d, k):
    try:
        v = (d or {}).get(k)
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def today_utc(now=None):
    return datetime.fromtimestamp(now or time.time(), tz=timezone.utc).strftime("%Y-%m-%d")


def snapshot_row(profile, day):
    """Рядок знімка з профілю гри або None, якщо профіль порожній."""
    p = profile or {}
    if not p.get("tag"):
        return None
    pol = p.get("currentPathOfLegendSeasonResult") or {}
    return [day, _int(p, "trophies"), _int(p, "bestTrophies"), _int(p, "wins"),
            _int(p, "losses"), _int(p, "battleCount"), _int(p, "threeCrownWins"),
            _int(p, "collectionLevel"), _int(p, "totalDonations"), _int(p, "warDayWins"),
            _int(pol, "leagueNumber"), _int(pol, "trophies")]


def merge(record, row, keep_days=KEEP_DAYS):
    """Дописати знімок дня. Той самий день — замінити (свіжіший правдивіший)."""
    record = record if isinstance(record, dict) else {}
    days = [r for r in (record.get("days") or []) if isinstance(r, list) and r]
    if row:
        days = [r for r in days if r[0] != row[0]] + [row]
    days.sort(key=lambda r: r[0])
    days = days[-keep_days:]
    return {"fields": list(FIELDS), "days": days,
            "first": days[0][0] if days else None}


def _col(name):
    return FIELDS.index(name)


def _day_gap(a, b):
    try:
        return (datetime.strptime(b, "%Y-%m-%d") - datetime.strptime(a, "%Y-%m-%d")).days
    except (TypeError, ValueError):
        return 0


def daily_activity(days):
    """
    [[день, боїв, перемог, днів_у_проміжку]] — різниці сусідніх знімків.

    Проміжок довший за день (бот лежав, API мовчало) не розмазуємо по днях —
    невідомо, коли саме грали. Кладемо на день знімка й кажемо, за скільки
    днів це. Лічильник, що зменшився (так буває після перенесення акаунта),
    не дає «мінус боїв» — такий день пропускаємо.
    """
    out = []
    bc, w = _col("bc"), _col("w")
    for prev, cur in zip(days, days[1:]):
        if prev[bc] is None or cur[bc] is None:
            continue
        battles = cur[bc] - prev[bc]
        wins = (cur[w] - prev[w]) if (cur[w] is not None and prev[w] is not None) else None
        if battles < 0 or (wins is not None and wins < 0):
            continue
        out.append([cur[0], battles, wins, _day_gap(prev[0], cur[0]) or 1])
    return out


def monthly_activity(days):
    """
    [[місяць, боїв, перемог, днів_покрито]] — із денних різниць.

    «Днів покрито» поруч обов'язково: перший місяць історії неповний, і 40 боїв
    за три дні спостереження — не те саме, що 40 за місяць.
    """
    months = {}
    for day, battles, wins, gap in daily_activity(days):
        m = months.setdefault(day[:7], [0, 0, 0])
        m[0] += battles
        m[1] += wins or 0
        m[2] += gap
    return [[k, v[0], v[1], v[2]] for k, v in sorted(months.items())]


def form(days, span):
    """
    «Форма» за останні `span` днів спостереження: [боїв, перемог, днів_покрито].

    Чесна заміна «skill score» конкурента: відсоток перемог за період, а не бал
    за формулою, якої ніхто не бачив. None — даних ще менше за половину періоду.
    """
    daily = daily_activity(days)
    if not daily:
        return None
    last = daily[-1][0]
    battles = wins = covered = 0
    for day, b, w, gap in reversed(daily):
        if _day_gap(day, last) >= span:
            break
        battles += b
        wins += w or 0
        covered += gap
    if covered * 2 < span:
        return None
    return [battles, wins, covered]


def form_series(days, span=7):
    """[[день, % перемог за 7 днів до нього включно]] — для графіка форми."""
    daily = daily_activity(days)
    out = []
    for i, (day, _b, _w, _g) in enumerate(daily):
        battles = wins = 0
        for d2, b, w, _gap in daily[: i + 1][::-1]:
            if _day_gap(d2, day) >= span:
                break
            battles += b
            wins += w or 0
        out.append([day, round(wins / battles * 100) if battles else None])
    return out


def history_payload(record):
    """Для екрана профілю: ряд значень, денна й місячна активність."""
    days = (record or {}).get("days") or []
    if not days:
        return {"first": None, "points": 0}
    tr, cl, polt, poln, best = _col("tr"), _col("cl"), _col("polt"), _col("poln"), _col("best")
    series = [[r[0], r[tr], r[cl], r[poln], r[polt]] for r in days[-SERIES_ON_SCREEN:]]
    daily = daily_activity(days)
    return {
        "first": days[0][0],
        "last": days[-1][0],
        "points": len(days),
        # [день, кубки, CL, ліга, рейтинг]
        "series": series,
        "best_now": days[-1][best],
        "daily": daily[-DAILY_ON_SCREEN:],
        "months": monthly_activity(days),
        "form7": form(days, 7),
        "form30": form(days, 30),
        "form_series": form_series(days)[-SERIES_ON_SCREEN:],
    }


# ------------------------------------------------ «Вищий, ніж у X% гравців»

def last_week_battles(days, today=None):
    """Боїв за останні 7 днів спостереження — або None, якщо історії замало."""
    daily = daily_activity(days)
    if not daily:
        return None
    last = daily[-1][0]
    total = covered = 0
    for day, battles, _w, gap in reversed(daily):
        if _day_gap(day, last) >= 7:
            break
        total += battles
        covered += gap
    return total if covered >= 6 else None


def build_index(records):
    """
    Відсортовані значення по всіх гравцях наших кланів — для часток.

    Рахуємо раз після проходу, а не на кожен профіль: інакше кожне відкриття
    читало б двісті файлів.
    """
    cl, tr, wr, week = [], [], [], []
    icl, itr, iw, il = _col("cl"), _col("tr"), _col("w"), _col("l")
    for rec in records:
        days = (rec or {}).get("days") or []
        if not days:
            continue
        r = days[-1]
        if r[icl]:
            cl.append(r[icl])
        if r[itr] is not None:
            tr.append(r[itr])
        if r[iw] is not None and r[il] is not None and (r[iw] + r[il]) >= 100:
            wr.append(round(r[iw] / (r[iw] + r[il]) * 100, 1))
        wb = last_week_battles(days)
        if wb is not None:
            week.append(wb)
    return {"generated": int(time.time()), "players": len([r for r in records if r]),
            "cl": sorted(cl), "tr": sorted(tr), "wr": sorted(wr), "week": sorted(week)}


def share_below(sorted_values, value):
    """Скільки відсотків значень СТРОГО нижчі за value; None — порівнювати ні з чим."""
    import bisect

    if value is None or len(sorted_values or []) < 10:
        return None
    return round(bisect.bisect_left(sorted_values, value) / len(sorted_values) * 100)


def ranks_payload(index, record):
    """Частки для одного гравця за його останнім знімком."""
    days = (record or {}).get("days") or []
    if not index or not days:
        return None
    r = days[-1]
    w, l = r[_col("w")], r[_col("l")]
    wr = round(w / (w + l) * 100, 1) if (w is not None and l is not None and w + l >= 100) else None
    return {
        "players": index.get("players"),
        "cl": share_below(index.get("cl"), r[_col("cl")]),
        "tr": share_below(index.get("tr"), r[_col("tr")]),
        "wr": share_below(index.get("wr"), wr),
        "week": share_below(index.get("week"), last_week_battles(days)),
        "week_battles": last_week_battles(days),
    }


# ------------------------------------------------------------ Прохід бота

_busy = threading.Lock()


def _our_player_tags():
    from .clan_api import normalize_tag
    from .templates_db import db

    clans = set((db.get("clans") or {}).keys())
    out = []
    for tag, p in (db.get("players") or {}).items():
        if p and p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") in clans:
            out.append(normalize_tag(tag))
    return sorted(set(out))


def _cl_badge_key(profile):
    """Ключ бейджа «CollectionLevel» з профілю гри (або '') — як у профілі застосунку."""
    from .player_profile import pbadge_key

    for b in (profile or {}).get("badges") or []:
        if isinstance(b, dict) and b.get("name") == "CollectionLevel":
            return pbadge_key((b.get("iconUrls") or {}).get("large"))
    return ""


def _linked_player_tags():
    """Гравці, ЗАРЕЄСТРОВАНІ в боті (прив'язали Telegram), — база для «вищий, ніж у X%» у Прогресі
    (власник, 16.10.2026: «не серед учасників кланів, а серед зареєстрованих у боті»)."""
    from .clan_api import normalize_tag
    from .templates_db import db

    return sorted({normalize_tag(t) for t, p in (db.get("players") or {}).items()
                   if p and p.get("telegram_user_id")})


def rebuild_index():
    from . import archive_store

    idx = build_index([archive_store.player_history_for(t) for t in _linked_player_tags()])
    idx["basis"] = "linked"
    archive_store.save_player_ranks(idx)
    return idx


def refresh_clans(now=None):
    """Зняти всіх, у кого сьогоднішнього знімка ще немає. Повертає (знято, пропущено, збоїв)."""
    from . import archive_store
    from .clan_api import player_api_request

    day = today_utc(now)
    done = skipped = failed = 0
    started = time.time()
    for tag in _our_player_tags():
        rec = archive_store.player_history_for(tag)
        days = rec.get("days") or []
        if days and days[-1][0] == day:
            skipped += 1
            continue
        try:
            _prof = player_api_request(tag)
            row = snapshot_row(_prof, day)
            _cli = _cl_badge_key(_prof)
        except Exception as e:  # noqa: BLE001 — один гравець не валить прохід
            logger.debug("історія %s: %s", tag, e)
            row = None
        if not row:
            failed += 1
            continue
        new = merge(rec, row)
        if _cli:
            new["cli"] = _cli                 # бейдж «CollectionLevel» гравця — значок біля CL у «Складі»
        archive_store.save_player_history(tag, new)
        done += 1
        time.sleep(PAUSE_SEC)
    if done or (archive_store.player_ranks() or {}).get("basis") != "linked":
        rebuild_index()
    logger.info("історія гравців: знято %s, уже були %s, без відповіді %s, %.0f с",
                done, skipped, failed, time.time() - started)
    return done, skipped, failed


def refresh_job():
    """Для планувальника: окремий потік, не раніше за DAY_STARTS_UTC_HOUR."""
    if datetime.now(timezone.utc).hour < DAY_STARTS_UTC_HOUR:
        return False
    if not _busy.acquire(blocking=False):
        return False

    def _work():
        try:
            refresh_clans()
        except Exception as e:  # noqa: BLE001
            logger.error("історія гравців: прохід упав: %s", e, exc_info=True)
        finally:
            _busy.release()

    threading.Thread(target=_work, name="player-history", daemon=True).start()
    return True
