"""
🔥 Вогник — бойові дні КВ поспіль із 4/4 (погоджено 27.09.2026).

Правила, коротко:
- кінець бойового дня (знімок `sync_cw.capture_cw_end_of_day_decks`): відіграв 4/4 → вогник +1;
  менше → згас (0);
- `/причина`, що покриває цей день, — «заморозка»: вогник не росте, але й не гасне;
- хто не мав грати того дня (прийшов у клан посеред тижня) — день пропускаємо, нічого не міняємо;
- тренувальні дні не рахуються взагалі (знімок у них не робиться).

Стартове значення — з власного архіву тижнів (`cw_week_archive`): кожен повний тиждень 16/16 підряд
від найсвіжішого — +4, плюс бойові дні поточного тижня, які вже минули. Інакше в сумлінного гравця
після релізу стояв би нуль, і перший тиждень вогник нічого б не значив.

Сховище — `db["cw_streak"][тег] = {"n", "best", "key", "base", "played", "ts"}`. `key` — останній
врахований бойовий день («сезон_секція:день»): знімок того самого дня буває двічі (12:55 і перед
«пропусками»), а в гравця альянсу — ще й з двох кланів. Тоді день перераховується від `base`
(вогника ДО нього) з більшим із «відіграно».
"""
import time

from .logging_config import module_logger

logger = module_logger(__name__)

STORE = "cw_streak"
DAY_DECKS = 4
WEEK_DECKS = 16


def day_key(race_key, day):
    return f"{race_key}:{int(day)}"


def get(db, tag):
    rec = (db.get(STORE) or {}).get(str(tag or "").lstrip("#").upper()) or {}
    return int(rec.get("n") or 0)


def best(db, tag):
    rec = (db.get(STORE) or {}).get(str(tag or "").lstrip("#").upper()) or {}
    return int(rec.get("best") or 0)


def seed_from_archive(weeks_by_key):
    """
    Стартовий вогник із архіву: {ключ_тижня: відіграно_колод} → 4 × повні тижні підряд від найсвіжішого.

    `weeks_by_key` — у порядку від найсвіжішого до старішого. Тиждень без запису (гравця не було чи
    не грав) — кінець серії.
    """
    n = 0
    for decks in weeks_by_key:
        if int(decks or 0) < WEEK_DECKS:
            break
        n += DAY_DECKS
    return n


def apply_day(db, tag, key, played, excused=False, seed=None, now=None):
    """
    Врахувати один бойовий день гравця. Повертає новий вогник.

    `seed()` — стартове значення для гравця, якого ще немає в сховищі (кличемо лише тоді).
    """
    store = db.setdefault(STORE, {})
    tag = str(tag or "").lstrip("#").upper()
    rec = store.get(tag)
    if rec is None:
        rec = store[tag] = {"n": int(seed() if seed else 0), "best": 0}
        rec["best"] = rec["n"]
    played = int(played or 0)
    if rec.get("key") == key:
        # Той самий день удруге (другий знімок чи другий клан альянсу) — рахуємо заново від вогника до нього.
        base = int(rec.get("base") or 0)
        played = max(played, int(rec.get("played") or 0))
    else:
        base = int(rec.get("n") or 0)
    if played >= DAY_DECKS:
        n = base + 1
    elif excused:
        n = base  # заморозка: попередив через /причина
    else:
        n = 0
    rec.update(n=n, base=base, key=key, played=played, ts=int(now or time.time()),
               best=max(int(rec.get("best") or 0), n))
    return n


def _archive_seed(clans_tags, tag, exclude_key=None):
    """Стартове значення з архівів усіх кланів (гравця могли ротувати між кланами альянсу)."""
    from . import archive_store
    from .clan_api import normalize_tag
    from .river_race import river_race_season_id_key

    per_week = {}
    for ct in clans_tags:
        for wkey, row in (archive_store.weeks_for(normalize_tag(ct)) or {}).items():
            if wkey == exclude_key or row.get("players") is None:
                continue
            order = (river_race_season_id_key(row.get("season_id")) or 0, int(row.get("section") or 0))
            d = sum(int(p.get("d") or 0) for p in row["players"] if p.get("t") == tag)
            prev = per_week.get(wkey)
            per_week[wkey] = (order, (prev[1] if prev else 0) + d)
    ordered = [d for _o, d in sorted(per_week.values(), key=lambda x: x[0], reverse=True)]
    return seed_from_archive(ordered)


def record_day(db, clan_norm, conf, race_key, day, day_played, eligible, prior_daily=None, now=None):
    """
    Кінець бойового дня клану: оновити вогник кожному, хто мав грати.

    `eligible(tag)` — чи мав гравець грати цього дня. `prior_daily` — {день: {тег: відіграно}} поточного
    тижня: для гравця, якого бачимо вперше, минулі дні тижня теж врахуємо (інакше перший тиждень після
    релізу загубив би вже зіграні дні). Повертає, скільки гравців оновлено.
    """
    from .cw_excuse import cw_excuse_applies_to_battle_day, get_cw_excuse

    clans_tags = list((db.get("clans") or {}).keys())
    store = db.get(STORE) or {}
    updated = 0
    for tag, played in (day_played or {}).items():
        if not eligible(tag):
            continue
        is_new = tag not in store

        def _seed(tag=tag):
            n = _archive_seed(clans_tags, tag, exclude_key=race_key)
            # Минулі бойові дні ЦЬОГО тижня — по порядку, так само як рахувались би щодня.
            for d in range(1, int(day)):
                p = int(((prior_daily or {}).get(str(d)) or {}).get(tag) or 0)
                n = n + 1 if p >= DAY_DECKS else 0
            return n

        excused = cw_excuse_applies_to_battle_day(get_cw_excuse(tag), int(day), conf, clan_norm)
        apply_day(db, tag, day_key(race_key, day), played, excused=excused,
                  seed=_seed if is_new else None, now=now)
        store = db.get(STORE) or {}
        updated += 1
    return updated


def backfill(db, now=None):
    """
    Заповнити вогник усім гравцям складу, яких ще немає в сховищі: архів + уже минулі бойові дні
    поточного тижня. Кличемо при старті бота: інакше до найближчого кінця бойового дня в усіх стояв би
    нуль, хоч історія вже лежить у базі. Тих, хто вже є, не чіпаємо — повторний запуск нічого не міняє.
    Повертає, скільки гравців заповнено.
    """
    from .clan_api import normalize_tag
    from .cw_excuse import cw_excuse_applies_to_battle_day, get_cw_excuse
    from .sync_cw import _cw_player_eligible_for_battle_day

    store = db.setdefault(STORE, {})
    clans = db.get("clans") or {}
    clans_tags = list(clans.keys())
    players = db.get("players") or {}
    done = 0
    for ctag, conf in clans.items():
        norm = normalize_tag(ctag)
        dbt = (db.get("cw_deck_tracker") or {}).get(norm) or {}
        race_key = dbt.get("race_key")
        daily = dbt.get("daily") or {}
        days = sorted(int(d) for d in daily if str(d).isdigit() and 1 <= int(d) <= 4)
        for tag, p in players.items():
            if not p or not p.get("in_clan") or normalize_tag(p.get("clan_tag") or "") != norm:
                continue
            tag = normalize_tag(tag)
            if tag in store:
                continue
            n = _archive_seed(clans_tags, tag, exclude_key=race_key)
            rec = store[tag] = {"n": n, "best": n, "ts": int(now or time.time())}
            for d in days:
                if tag not in (daily.get(str(d)) or {}):
                    continue
                if race_key and not _cw_player_eligible_for_battle_day(tag, d, p, race_key, dbt, day_cur=days[-1]):
                    continue
                excused = cw_excuse_applies_to_battle_day(get_cw_excuse(tag), d, conf, norm)
                apply_day(db, tag, day_key(race_key or "?", d), (daily.get(str(d)) or {}).get(tag),
                          excused=excused, now=now)
            done += 1 if rec is not None else 0
    if done:
        logger.info("cw_streak: заповнено вогник %s гравцям", done)
    return done


def plural(n, one, few, many):
    """Українське відмінювання: 1 день, 2–4 дні, 5–20 днів, 21 день, 23 дні, 111 днів."""
    n = abs(int(n or 0))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def days_uk(n, battle=False):
    """«23 дні» / «23 бойові дні» — число разом зі словом."""
    if battle:
        return f"{n} " + plural(n, "бойовий день", "бойові дні", "бойових днів")
    return f"{n} " + plural(n, "день", "дні", "днів")


def label(n):
    """«🔥 23» — або порожньо, коли вогника немає (0 не показуємо: це не досягнення)."""
    return f"🔥 {int(n)}" if int(n or 0) > 0 else ""
