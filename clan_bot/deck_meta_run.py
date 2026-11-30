"""
Запуск збору КВ-колод: одне й те саме для планувальника й для рук.

`deck_meta.py` рахує, `card_catalog.py` малює спрайт, `archive_store` пише —
а зшиває це все воно. Друга копія цього зшивання (одна в скрипті, одна в
планувальнику) розійшлася б у першу ж правку, і розійшлася б мовчки.

Чому в окремому потоці
----------------------

Планувальник бота однопотоковий: `schedule.run_pending()` виконує задачі одну
за одною в тому самому циклі. Прохід топ-50 триває ~11 хвилин — на цей час
зупинились би і синхронізація кланів (кожні 2 хв), і нагадування, і авто-
перевірка КВ. Тому збір іде окремим демон-потоком, а планувальник лише дає
старт і одразу повертається.

Одночасно працює максимум один збір: `_busy`. Інакше рестарт бота біля
призначеної години міг би запустити другий прохід поверх першого — 4800
запитів замість 2400.

Чому не щоразу
--------------

Перед запуском дивимось на вік уже наявного знімка. Автодеплой перезапускає
бота щоразу, коли приїхав коміт; без цієї перевірки перезапуск о 01:29 і
о 01:31 дав би два повні проходи поспіль. Вік беремо з самого файла — окремого
стану в базі заводити не треба.
"""

import threading
import time

from . import archive_store
from . import card_catalog
from . import card_trend
from . import matchups
from . import deck_meta
from .clan_api import _api_get_json
from .logging_config import module_logger
from .templates_db import db

logger = module_logger(__name__)

WORLD_CLANS = 50
SLEEP_SEC = 0.08          # 4 запити/с; без паузи 5.7, але токен спільний з ботом
WORLD_BUDGET_SEC = 25 * 60
OWN_BUDGET_SEC = 10 * 60
# 16.10.2026 (власник: «недавно грав КВ, а колод не знайшло»): журнал гри — лише ~30 боїв, і пару днів івенту
# витісняють з нього всі КВ-бої. Доти кожен прохід перезаписував архів, і колоди зникали. Тепер гравець зі складу,
# у чиєму журналі КВ-боїв зараз немає, зберігає попередні колоди ще OWN_KEEP_DAYS днів.
OWN_KEEP_DAYS = 21
# Скільки топ-гравців світу обходимо заради Ranked. API віддає до 1000, але
# кожен — це окремий запит: 300 це ~75 с при 4 запитах/с, і на 300 гравцях
# уже виходить близько десяти тисяч колод, чого вистачає на сотню архетипів.
# 500, а не 300: серед топ-500 заміряно 48 гравців зі справжнім КВ-сетом
# (>=3 різні КВ-колоди) — цього досить на десяток і більше сетів. На 60
# гравцях було лише 5 тих, хто грає КВ, і висновок «сетів не зібрати» був
# висновком про малу вибірку, а не про гру.
#
# 1000 з 17.09.2026 (погоджено): пробний прохід без збереження — 274 с, 1000 запитів, 15 878 боїв;
# колод від 10 ігор 221 (було 142 на 500), від 5 — 268; знімок 110 КБ.
RANKED_PLAYERS = 1000
RANKED_BUDGET_SEC = 12 * 60
# Від скількох ігор архетип потрапляє в «Топ світу 1000». Поріг 5 (доти 10) — щоб було видно й
# рідкісне; але колоди з 5–9 іграми разом дають лише ~1.4% гри, тож на екрані вони позначені
# «мало ігор» і стоять у кінці списку (RANKED_FEW_USES).
RANKED_MIN_USES = 5
RANKED_FEW_USES = 10

# Скільки годин знімок вважається свіжим. Світова мета міняється повільно;
# свої клани — швидше, бо журнал боїв тримає лише ~2 доби в активного гравця.
#
# 12, а не 20: поріг лише не дає проходу запуститись двічі поспіль. При 20
# ручний прохід удень (13.09.2026 о 15:49 за Києвом) зробив знімок «свіжим» для
# нічного о 01:30 — ніч пропустила і мету, і день в історії руху карток.
WORLD_FRESH_H = 12
RANKED_FRESH_H = 12

# Сезонне вікно для колод. Правило запропонував користувач: поки новий сезон
# молодший за тиждень, беремо звичайне вікно (інакше мета в перші дні
# складалась би з жмені боїв); щойно минув тиждень — лише бої НОВОГО сезону.
SEASON_NEW_AFTER_DAYS = 7
FALLBACK_WINDOW_DAYS = 14
# Скільки справжніх КВ-сетів топ-гравців світу віддаємо в знімок.
WORLD_WAR_SETS = 30
# «Грає КВ регулярно» = повний сет, 4 різні КВ-колоди (погоджено 17.09.2026). Поріг за кількістю
# боїв не ставимо: у всієї тисячі ~228 КВ-боїв, у середньому ~6 на гравця.
WORLD_SET_MIN_DECKS = 4

# КВ-сети «Мети КВ» (погоджено 17.09.2026): справжні сети гравців топ-50 кланів КВ.
# Заміряно того ж дня: у цих кланах 2120 гравців, у живому топ-1000 світу з них лише 10, а в
# Ultimate минулого сезону — третина (52 зі 150 випадкових). Тож порядок — не за рейтингом світу,
# а за надійним відсотком перемог у КВ 1 на 1 (нижня межа Вілсона: «70% з 40» вище за «100% з 3»);
# 🏆 — місце в живому топ-1000, 👑 — Ultimate зараз або минулого сезону (фільтр на екрані).
CLAN_SET_MIN_DECKS = 4
CLAN_SET_MIN_DECIDED = 10
CLAN_SETS_KEEP = 120
ULTIMATE_LEAGUE = 7
OWN_FRESH_H = 8

_busy = threading.Lock()


def stale_enough(generated, fresh_hours, now=None):
    """
    Чи час оновлювати. Немає знімка — так, звісно.

    Окремою чистою функцією, щоб перевірятись без годинника й без мережі:
    саме вона стоїть між «раз на добу» і «двічі поспіль після перезапуску».
    """
    if not generated:
        return True
    now = time.time() if now is None else now
    return (now - float(generated)) >= fresh_hours * 3600


def image_fetch(url):
    """
    Картинка картки. Окремо від запитів до API: інший хост і без токена.

    404 тут не помилка мережі, а факт: в Elite Barbarians адреса еволюційного
    арту є, а картинки за нею немає. Саме тоді ми йдемо на дзеркало
    (`card_catalog.FALLBACK_ART`), тож повторювати цей запит сенсу немає.

    Підписуємось явно: дзеркало ріже клієнтів за підписом (`Python-urllib`
    дістає 403), і покладатись тут на те, яким за замовчуванням підписується
    бібліотека, означало б зламати запасне джерело при її заміні.
    """
    import requests

    for attempt in range(3):
        try:
            r = requests.get(url, timeout=30,
                             headers={"User-Agent": card_catalog.IMAGE_UA})
            if r.status_code == 200:
                return r.content
            if r.status_code == 404:
                return None
        except Exception as e:  # noqa: BLE001
            logger.debug("картинка %s: %s", url, e)
        if attempt < 2:
            time.sleep(1.5)
    return None


def _cards_payload(api_get):
    cards = api_get("cards")
    if not cards or not (cards.get("items") or []):
        # Порожній каталог означає, що API мовчить. Далі йти не можна: знімок
        # без карток затер би робочий, а спрайт зібрався б порожнім.
        logger.error("каталог карток не отримано — збір колод скасовано")
        return None
    return cards


def season_cutoff(now=None):
    """
    (мітка часу, день сезону): з якого моменту рахувати бої в колодах.

    День сезону береться в САМОЇ гри — `periodIndex` у `currentriverrace` це
    наскрізний лічильник днів сезону, і `periodIndex // 7 == sectionIndex`
    (перевірено на трьох кланах 13.09.2026: день 6, тиждень 0, сезон почався
    07.09). Свій календар тут був би здогадкою: сезони бувають із 4 і 5 тижнів.

    Гра не відповіла або інваріант не зійшовся — звичайне вікно без сезону:
    краще трохи старих боїв, ніж мета з нуля.
    """
    from .clan_api import api_request
    now = now or time.time()
    fallback = now - FALLBACK_WINDOW_DAYS * 86400
    for tag in list((db.get("clans") or {}).keys())[:3]:
        try:
            race = api_request("currentriverrace", clan_tag=tag) or {}
            period = int(race.get("periodIndex"))
            section = int(race.get("sectionIndex"))
        except (TypeError, ValueError):
            continue
        except Exception as e:  # noqa: BLE001 — сезон не має валити збір
            logger.debug("сезон з %s не прочитався: %s", tag, e)
            continue
        if period < 0 or period // 7 != section:
            continue
        if period >= SEASON_NEW_AFTER_DAYS:
            return now - period * 86400, period
        return fallback, period
    return fallback, None


def season_key_for(kind, snap):
    """Ключ сезону знімка: КВ — дата старту сезону, Ranked — місяць боїв."""
    gen = int((snap or {}).get("generated") or 0)
    if not gen:
        return None
    if kind == "ranked":
        return time.strftime("%Y-%m", time.gmtime(gen))
    day = (snap or {}).get("season_day")
    if day is None:
        return None
    return time.strftime("%Y-%m-%d", time.gmtime(gen - int(day) * 86400))


def archive_if_season_changed(kind, old, new):
    """
    Покласти в архів ПОПЕРЕДНІЙ знімок, якщо новий — уже з іншого сезону.

    КВ: лічильник днів сезону з гри (`season_day`) скидається на початку нового
    сезону — отже, якщо новий день менший за попередній, попередній знімок був
    останнім у своєму сезоні. Свій календар тут не годиться: сезони бувають із 4
    і 5 тижнів. Ranked: змінився місяць боїв.

    Архівуємо саме попередній, бо новий знімок уже рахує бої нового сезону, а
    попередній — останнє, що маємо з того, що закінчився.
    """
    if not old or not old.get("arch") or not new:
        return None
    if kind == "world":
        od, nd = old.get("season_day"), new.get("season_day")
        if od is None or nd is None or int(nd) >= int(od):
            return None
    elif season_key_for("ranked", old) == season_key_for("ranked", new):
        return None
    key = season_key_for(kind, old)
    if not key:
        return None
    rec = dict(old)
    rec["season_start"] = key if kind == "world" else None
    if archive_store.save_season_snapshot(kind, key, rec):
        logger.info("архів сезону: %s %s покладено", kind, key)
        return key
    return None


def collect_season_tail(api_get=None, clans=WORLD_CLANS, sleep_sec=SLEEP_SEC,
                        cards=None, on_line=None, save=True, lookback_days=28):
    """
    Мета минулого КВ-сезону з ХВОСТА журналів: лише бої до старту нового.

    Навіщо. Архів наповнюється при зміні сезону, тож перший запис зʼявився б лише
    наприкінці поточного. Але `battlelog` тримає ~30 останніх боїв, і в перші дні
    нового сезону в ньому ще лежить хвіст попереднього — ~8-10% КВ-боїв (заміряно
    13.09.2026). Зібрати його можна лише зараз: щодня хвіст коротшає. Знімок
    позначаємо як неповний, щоб не видавати мале за повне.
    """
    api_get = api_get or _api_get_json
    since, day = season_cutoff()
    if day is None:
        logger.error("хвіст сезону: день сезону невідомий — не збираю")
        return None
    start = time.time() - int(day) * 86400
    snap = collect_world(api_get, clans=clans, sleep_sec=sleep_sec, cards=cards,
                         on_line=on_line, save=False,
                         cutoff=(start - lookback_days * 86400, None),
                         max_time=start)
    if not snap or not snap.get("arch"):
        return None
    snap["season_start"] = None
    snap["season_end"] = time.strftime("%Y-%m-%d", time.gmtime(start))
    snap["partial"] = True
    snap["season_day"] = None
    if save:
        # Ключ — день ПЕРЕД стартом нового сезону: так цей запис стане в список
        # як «сезон, що закінчився», і не збіжиться з ключем справжнього архіву.
        key = time.strftime("%Y-%m-%d", time.gmtime(start - 86400))
        archive_store.save_season_snapshot("world", key, snap)
    return snap


def refresh_sprite(cards, on_line=None):
    """Спрайт перезбирається лише коли змінився відбиток набору карток."""
    info = card_catalog.build_sprite(cards, image_fetch)
    if not info:
        logger.warning("спрайт не зібрано — лишаються старі картинки")
        return None
    card_catalog.prune_old_sprites(info["fp"])
    if on_line:
        on_line(f"спрайт: {info['tiles']} плиток, без {len(info['missing'])} "
                f"({', '.join(info['missing'][:5]) or '—'}), файл {info['file']}")
    return info


def collect_world(api_get=None, clans=WORLD_CLANS, sleep_sec=SLEEP_SEC,
                  budget_sec=WORLD_BUDGET_SEC, cards=None, on_progress=None,
                  on_line=None, save=True, sprite_fp=None, cutoff=None, max_time=None):
    """Світова мета: обійти топ-N кланів КВ і зберегти знімок."""
    api_get = api_get or _api_get_json
    cards = cards or _cards_payload(api_get)
    if not cards:
        return None
    catalog = card_catalog.catalog_map(cards)
    champs = card_catalog.champion_ids(cards)
    tags = deck_meta.top_war_clans(clans, api_get)
    if not tags:
        logger.error("рейтинг топ-кланів порожній — знімок не чіпаю")
        return None
    started_at = time.time()
    since, season_day = cutoff or season_cutoff()
    agg, stat = deck_meta.crawl(tags, api_get, sleep_sec=sleep_sec,
                                budget_sec=budget_sec, champion_ids=champs,
                                catalog=catalog, on_progress=on_progress,
                                min_time=since, max_time=max_time, keep_matches=max_time is None)
    snap = agg.snapshot()
    snap["season_day"] = season_day
    snap["clans"] = len(tags)
    # КВ-сети гравців цих кланів. Хвіст минулого сезону (max_time) — без сетів: це архівна мета.
    if max_time is None:
        try:
            snap["war_sets"] = clan_war_sets(agg, stat, api_get, sleep_sec=sleep_sec,
                                             deadline=started_at + budget_sec + 5 * 60)
        except Exception as e:  # noqa: BLE001 — сети не вартні зірваної мети
            logger.error("КВ-сети мети не зібрано: %s", e, exc_info=True)
            snap["war_sets"] = []
        snap["war_sets_rule"] = {"min_decks": CLAN_SET_MIN_DECKS, "min_decided": CLAN_SET_MIN_DECIDED}
    # Адресу спрайта беремо в того, хто його зібрав, а НЕ рахуємо самі:
    # неповна збірка живе за іншою адресою, ніж повна, і власний
    # `fingerprint` вказав би на файл, якого немає.
    snap["cards_fp"] = (sprite_fp
                        or (archive_store.deck_meta() or {}).get("cards_fp")
                        or card_catalog.fingerprint(cards))
    snap["requests"] = stat["requests"]
    snap["secs"] = stat["secs"]
    snap["support"] = card_catalog.support_items(cards)
    snap["catalog"] = {str(i): [c["name"], c["elixirCost"], c["rarity"],
                                c["maxEvolutionLevel"]]
                       for i, c in catalog.items()}
    if snap["illegal_slots"]:
        # Правило спец-слотів витримало 63 тисячі колод. Якщо воно раптом
        # порушилось — або гра змінилась, або ми не так читаємо дані.
        logger.warning("колоди з неможливими спец-слотами: %s", snap["illegal_slots"])
    if on_line:
        on_line(f"боїв {snap['battles']}, колод {snap['obs']}, "
                f"різних {snap['unique']}, з трьома слотами {snap['full_share']}%; "
                f"КВ-сетів {len(snap.get('war_sets') or [])}, "
                f"👑 {sum(1 for r in snap.get('war_sets') or [] if r.get('ult'))}, "
                f"🏆 {sum(1 for r in snap.get('war_sets') or [] if r.get('top_rank'))}")
    if save:
        # Перш ніж перезаписати — чи не закінчився сезон попереднього знімка.
        archive_if_season_changed("world", archive_store.deck_meta(), snap)
        if not archive_store.save_deck_meta(snap):
            return None
        record_card_trend(snap)
        record_world_matchups(agg.matches, snap)
    return snap


def record_world_matchups(matches, snap):
    """🛡 «Хто кого б'є» у світовій меті (clan_bot/world_matchups.py). Збій не валить знімок мети."""
    if not matches:
        return
    try:
        from . import world_matchups

        store, added = world_matchups.update(archive_store.world_mu(), matches, snap.get("arch"))
        archive_store.save_world_mu(store)
        logger.info("світові пари архетипів: +%s боїв", added)
    except Exception as e:  # noqa: BLE001
        logger.error("світові пари архетипів: %s", e, exc_info=True)


def record_card_trend(snap):
    """
    Дописати день в історію часток карток. Збій тут знімок НЕ валить: мета
    вже збережена, а тренд — надбудова над нею.
    """
    try:
        entry = card_trend.day_entry(snap)
        if not entry:
            return False
        return archive_store.save_card_trend(
            card_trend.add_day(archive_store.card_trend(), entry))
    except Exception as e:  # noqa: BLE001
        logger.error("історія часток карток не записалась: %s", e, exc_info=True)
        return False


def wilson_low(wins, n, z=1.96):
    """Нижня межа 95% довірчого інтервалу частки перемог. 0 — боїв немає."""
    import math

    if not n:
        return 0.0
    p = wins / n
    den = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return round((centre - margin) / den, 4)


def live_top_ranks(api_get, limit=1000):
    """{тег: місце} живого рейтингу Path of Legend (поточний сезон). Порожньо — гра не віддала."""
    data = api_get("locations/global/pathoflegend/players", params={"limit": limit}) or {}
    out = {}
    for x in data.get("items") or []:
        t = deck_meta.normalized_tag(x.get("tag"))
        if t and x.get("rank"):
            out[t] = int(x["rank"])
    return out


def clan_war_sets(agg, stat, api_get, sleep_sec=SLEEP_SEC, keep=CLAN_SETS_KEEP, deadline=None):
    """
    Справжні КВ-сети гравців топ-кланів КВ: чотири найуживаніші КВ-колоди кожного, від
    CLAN_SET_MIN_DECKS колод і CLAN_SET_MIN_DECIDED боїв 1 на 1. Порядок — `wilson_low`.

    Позначки лише для тих, хто лишився (`keep`): профіль — окремий запит, і на всі 2120
    гравців це додало б ~9 хв нічному проходу, а на 120 — пів хвилини.
    """
    names = stat.get("names") or {}
    clan_of = stat.get("clan_of") or {}
    rows = []
    for tag, decks in agg.own_decks(only=list(stat.get("scanned") or [])).items():
        if len(decks) < CLAN_SET_MIN_DECKS:
            continue
        top = sorted(decks, key=lambda d: -d.get("uses", 0))[:4]
        wins = sum(d.get("wins", 0) for d in top)
        decided = sum(d.get("decided", 0) for d in top)
        if decided < CLAN_SET_MIN_DECIDED:
            continue
        rows.append({"tag": tag, "name": names.get(tag) or tag, "clan": clan_of.get(tag) or "",
                     "decks": top, "wins": wins, "decided": decided,
                     "uses": sum(d.get("uses", 0) for d in top), "score": wilson_low(wins, decided)})
    rows.sort(key=lambda r: (-r["score"], -r["decided"], r["tag"]))
    rows = rows[:keep]
    ranks = {}
    try:
        ranks = live_top_ranks(api_get)
    except Exception as e:  # noqa: BLE001 — без позначок сети все одно корисні
        logger.warning("КВ-сети мети: живий рейтинг не отримано: %s", e)
    for r in rows:
        r["top_rank"] = ranks.get(r["tag"])
        if deadline and time.time() > deadline:
            r["ult"] = None          # не встигли спитати — «невідомо», а не «ні»
            continue
        p = api_get(f"players/%23{r['tag']}") or {}
        cur = (p.get("currentPathOfLegendSeasonResult") or {}).get("leagueNumber")
        last = (p.get("lastPathOfLegendSeasonResult") or {}).get("leagueNumber")
        r["ult"] = bool(p) and ULTIMATE_LEAGUE in (cur, last)
        if sleep_sec:
            time.sleep(sleep_sec)
    return rows


def world_war_sets(war_agg, names, limit=WORLD_WAR_SETS, ranks=None):
    """
    Справжні КВ-сети топ-гравців світу: ЧИМ вони самі воюють, а не складене нами.

    Сет — чотири найуживаніші КВ-колоди гравця (вікно журналу ширше за один
    бойовий день, тож колод буває більше). Порядок — за надійним відсотком перемог
    1v1 (`wilson_low`), як у КВ-сетах «Мети КВ».
    """
    rows = []
    for tag, decks in war_agg.own_decks(only=list(names)).items():
        if len(decks) < WORLD_SET_MIN_DECKS:
            continue
        top = sorted(decks, key=lambda d: -d.get("uses", 0))[:4]
        wins = sum(d.get("wins", 0) for d in top)
        decided = sum(d.get("decided", 0) for d in top)
        rows.append({"tag": tag, "name": names.get(tag) or tag, "decks": top,
                     # 🏆 місце в рейтингу (14.10.2026): доти тут не писалось зовсім, і позначки «🏆 #N» не було
                     # навіть у сетів самих топ-1000 гравців.
                     "top_rank": (ranks or {}).get(tag),
                     "wins": wins, "decided": decided,
                     "uses": sum(d.get("uses", 0) for d in top),
                     "score": wilson_low(wins, decided)})
    rows.sort(key=lambda r: (-r["score"], -r["decided"], -r["uses"]))
    return rows[:limit]


def collect_ranked(api_get=None, players=RANKED_PLAYERS, sleep_sec=SLEEP_SEC,
                   budget_sec=RANKED_BUDGET_SEC, cards=None, on_line=None,
                   save=True, sprite_fp=None, cutoff=None):
    """
    Мета Ranked: чим грають топ-гравці світу.

    Окремий знімок, а не додаток до КВ-мети. Це різні ігри: у КВ чотири колоди
    без спільних карток і три спец-слоти, у Ranked одна колода й жодних
    обмежень. Спільна популярність по двох вибірках була б числом ні про що.

    Рахуємо колоди ЛИШЕ самих топ-гравців: суперник у їхньому журналі буває
    будь-хто, і без фільтра «топ світу» наполовину складався б із випадкових.
    """
    api_get = api_get or _api_get_json
    cards = cards or _cards_payload(api_get)
    if not cards:
        return None
    season, tags, names = deck_meta.top_ranked_players(players, api_get)
    if not tags:
        logger.error("рейтинг гравців світу порожній — знімок Ranked не чіпаю")
        return None
    since, season_day = cutoff or season_cutoff()
    champs = card_catalog.champion_ids(cards)
    catalog = card_catalog.catalog_map(cards)
    # Другий агрегатор — КВ тих самих гравців. Годується тим самим проходом.
    war_agg = deck_meta.Aggregator(champion_ids=champs, catalog=catalog,
                                   battle_types=deck_meta.WAR_TYPES,
                                   only_owners=tags, min_time=since)
    agg, stat = deck_meta.crawl_players(
        tags, api_get, sleep_sec=sleep_sec, budget_sec=budget_sec,
        champion_ids=champs, catalog=catalog,
        battle_types=deck_meta.RANKED_TYPES,
        only_owners=tags, extra=(war_agg,))
    # Без стелі «топ-N»: усе, що набрало RANKED_MIN_USES ігор.
    snap = agg.snapshot(top=100000, min_uses=RANKED_MIN_USES)
    snap["min_uses"] = RANKED_MIN_USES
    snap["few_uses"] = RANKED_FEW_USES
    ranks = {deck_meta.normalized_tag(t): i + 1 for i, t in enumerate(tags)}   # tags — у порядку рейтингу
    snap["war_sets"] = world_war_sets(war_agg, names, ranks=ranks)
    snap["war_battles"] = war_agg.battles
    snap["season_day"] = season_day
    snap["season"] = season
    snap["players"] = len(tags)
    snap["requests"] = stat["requests"]
    snap["secs"] = stat["secs"]
    snap["cards_fp"] = (sprite_fp
                        or (archive_store.ranked_decks() or {}).get("cards_fp")
                        or card_catalog.fingerprint(cards))
    if on_line:
        on_line(f"Ranked {season}: гравців {len(tags)}, боїв {snap['battles']}, "
                f"колод {snap['obs']}, різних {snap['unique']}; "
                f"КВ-сетів топ-гравців {len(snap['war_sets'])}")
    if save:
        archive_if_season_changed("ranked", archive_store.ranked_decks(), snap)
        if not archive_store.save_ranked_decks(snap):
            return None
    return snap


def collect_own(api_get=None, clan_tags=None, sleep_sec=SLEEP_SEC,
                budget_sec=OWN_BUDGET_SEC, cards=None, on_line=None,
                fresh_hours=None, save=True):
    """
    Колоди гравців своїх кланів — для вкладки «Наші».

    Кожен клан окремим проходом і окремим файлом: так видалення клану чистить
    за собою, а збій на одному не лишає решту без даних.
    """
    api_get = api_get or _api_get_json
    cards = cards or _cards_payload(api_get)
    if not cards:
        return []
    catalog = card_catalog.catalog_map(cards)
    champs = card_catalog.champion_ids(cards)
    tags = list(clan_tags if clan_tags is not None else (db.get("clans") or {}).keys())
    done = []
    for tag in tags:
        if fresh_hours is not None:
            have = archive_store.own_decks_for(tag) or {}
            if not stale_enough(have.get("generated"), fresh_hours):
                continue
        try:
            agg, stat = deck_meta.crawl([tag], api_get, sleep_sec=sleep_sec,
                                        budget_sec=budget_sec,
                                        champion_ids=champs, catalog=catalog,
                                        keep_matches=True)
            # Лише склад клану: колода суперника теж має власника, і без
            # фільтра в «своїх» опиняються десятки чужих людей.
            decks = agg.own_decks(only=stat["scanned"])
            # `scanned` — скільки складу ми справді прочитали. Без нього у
            # вкладці «Наші» не видно, що частини клану там НЕМАЄ: гравець
            # потрапляє в список, лише якщо в його ~30 останніх боях є хоч
            # один КВ-бій, а `battlelog` глибше не сягає. Заміряно на Family
            # Ukraine: 49 у грі, 31 із КВ-боями, у всіх 18 решти в журналі
            # нуль КВ-боїв при повних 30 записах.
            decks, seen = carry_over(archive_store.own_decks_for(tag) or {}, decks, stat["scanned"])
            rec = {"generated": int(time.time()), "battles": agg.battles,
                   "scanned": len(stat["scanned"]), "players": decks, "seen": seen}
            if save:
                archive_store.save_own_decks(tag, rec)
                record_matchups(tag, agg.matches, stat["scanned"])
            done.append((tag, len(decks), agg.battles))
            if on_line:
                four = [d for d in decks.values() if len(d) == 4]
                clean = sum(1 for d in four
                            if len({c for x in d for c in x["ids"]}) == 32)
                on_line(f"  {tag}: гравців {len(decks)}, боїв {agg.battles}, "
                        f"із чотирма колодами {len(four)} (без перетину {clean})")
        except Exception as e:  # noqa: BLE001 — один клан не має валити решту
            logger.error("колоди клану %s не зібрались: %s", tag, e, exc_info=True)
    return done


def carry_over(prev, decks, scanned, now=None, keep_days=OWN_KEEP_DAYS):
    """
    Додати до свіжих колод попередні — тим, хто досі в складі (`scanned`), але КВ-боїв у журналі зараз не має,
    якщо востаннє бачили не раніше ніж `keep_days` тому. Повертає (колоди, {тег: коли бачили востаннє}).
    """
    now = int(now or time.time())
    norm = deck_meta.normalized_tag
    in_clan = {norm(t) for t in scanned or ()}
    old_seen = prev.get("seen") or {}
    out = dict(decks or {})
    seen = {norm(t): now for t in out}
    for t, d in (prev.get("players") or {}).items():
        t = norm(t)
        if t in out or t not in in_clan or not d:
            continue
        last = int(old_seen.get(t) or prev.get("generated") or 0)
        if now - last <= keep_days * 86400:
            out[t] = d
            seen[t] = last
    return out, seen


def record_matchups(tag, matches, scanned):
    """Дописати бої 1 на 1 в архів клану. Збій тут колоди клану не валить."""
    try:
        rec, added = matchups.merge(archive_store.matchups_for(tag), matches or [],
                                    scanned)
        archive_store.save_matchups(tag, rec)
        logger.info("бої проти колод %s: нових %s, у вікні %s", tag, added, len(rec["b"]))
        return added
    except Exception as e:  # noqa: BLE001
        logger.error("бої проти колод %s не записались: %s", tag, e, exc_info=True)
        return 0


# --- 🏆 Топ 100 (власник, 14.10.2026) ---------------------------------------------------------------
# Хто БУДЬ-КОЛИ фінішував у топ-100 світу (Path of Legend): підсумкові рейтинги сезонів, API віддає з 2022-10
# (заміряно 14.10.2026: 48 сезонів, 1 415 гравців). Щоночі — їхні КВ-бої; сет лише за суворих умов: 4 КВ-колоди,
# щонайменше TOP100_MIN_DECIDED боїв 1 на 1 і щонайменше TOP100_MIN_META колоди — метові архетипи.
TOP100_FIRST_SEASON = (2022, 10)
TOP100_MIN_DECIDED = 8
TOP100_MIN_META = 3
TOP100_KEEP = 40
# Власник (14.10.2026): «сетів має бути 10+». Суворих мало (перший збір — 3), тож добираємо до TOP100_MIN_SETS
# сходинками: менше боїв (≥ TOP100_RELAX_DECIDED), ті самі ≥3 метові колоди; такі позначені «мало боїв».
TOP100_MIN_SETS = 10
TOP100_RELAX_DECIDED = 4
TOP100_BUDGET_SEC = 10 * 60
TOP100_FRESH_H = 20


def _closed_seasons(now=None):
    """Місяці від TOP100_FIRST_SEASON до минулого включно — «YYYY-MM»."""
    t = time.gmtime(now or time.time())
    y, m = t.tm_year, t.tm_mon - 1
    if m == 0:
        y, m = y - 1, 12
    out = []
    while (y, m) >= TOP100_FIRST_SEASON:
        out.append(f"{y}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def top100_registry(api_get, have=None, sleep_sec=SLEEP_SEC):
    """Дописати в реєстр сезони, яких ще немає (перший раз — усі 48 запитів, далі — один на місяць)."""
    reg = dict(have or {})
    seasons = set(reg.get("seasons") or [])
    players = dict(reg.get("players") or {})
    for s in _closed_seasons():
        if s in seasons:
            continue
        data = api_get(f"locations/global/pathoflegend/{s}/rankings/players", params={"limit": 100}) or {}
        items = data.get("items") or []
        if sleep_sec:
            time.sleep(sleep_sec)
        if not items:
            continue                      # сезон ще не закрито або API мовчить — спробуємо наступної ночі
        seasons.add(s)
        for x in items:
            t = deck_meta.normalized_tag(x.get("tag"))
            r = int(x.get("rank") or 999)
            if not t:
                continue
            p = players.get(t) or {"best": 999, "season": "", "name": "", "n": 0}
            p["n"] = int(p.get("n") or 0) + 1
            if r < p["best"]:
                p["best"], p["season"] = r, s
            p["name"] = str(x.get("name") or p.get("name") or t)
            players[t] = p
    return {"seasons": sorted(seasons), "players": players}


def top100_sets(war_agg, registry, world_arch, live_ranks=None, extra_sets=()):
    """
    КВ-сети топ-100 у порядку сили (set_rank): спершу суворі (≥ TOP100_MIN_DECIDED боїв), а якщо їх менше
    TOP100_MIN_SETS — добираємо з меншою кількістю боїв (≥ TOP100_RELAX_DECIDED), позначка `few`. Завжди ≥3
    метові колоди. `extra_sets` — сети тих самих гравців, побачені в кланах топ-50 КВ (там буває більше боїв).
    """
    from . import set_rank

    players = registry.get("players") or {}
    by_tag = {}
    for tag, decks in war_agg.own_decks(only=list(players)).items():
        if len(decks) < 4:
            continue
        top = sorted(decks, key=lambda d: -d.get("uses", 0))[:4]
        by_tag[tag] = {"decks": top, "wins": sum(d.get("wins", 0) for d in top),
                       "decided": sum(d.get("decided", 0) for d in top), "uses": sum(d.get("uses", 0) for d in top)}
    for s in extra_sets or ():
        t = deck_meta.normalized_tag(s.get("tag"))
        if t in players and len(s.get("decks") or []) >= 4 and s.get("decided", 0) > by_tag.get(t, {}).get("decided", -1):
            by_tag[t] = {"decks": s["decks"][:4], "wins": s.get("wins", 0), "decided": s.get("decided", 0),
                         "uses": s.get("uses", 0)}
    rows = []
    for tag, x in by_tag.items():
        if x["decided"] < TOP100_RELAX_DECIDED:
            continue
        p = players.get(tag) or {}
        rows.append(dict(x, tag=tag, name=p.get("name") or tag, score=wilson_low(x["wins"], x["decided"]),
                         best=p.get("best"), best_season=p.get("season"), top100_n=p.get("n"),
                         top_rank=(live_ranks or {}).get(tag), few=x["decided"] < TOP100_MIN_DECIDED))
    ranked = [r for r in set_rank.rank(rows, world_arch) if int(r.get("meta_n") or 0) >= TOP100_MIN_META]
    strict = [r for r in ranked if not r["few"]]
    if len(strict) < TOP100_MIN_SETS:
        strict += [r for r in ranked if r["few"]][:TOP100_MIN_SETS - len(strict)]
    return strict[:TOP100_KEEP]


def collect_top100(api_get, cards, cutoff, sleep_sec=SLEEP_SEC, on_line=None):
    have = archive_store.top100() or {}
    reg = top100_registry(api_get, have.get("registry"), sleep_sec=sleep_sec)
    tags = list((reg.get("players") or {}).keys())
    if not tags:
        return None
    champs = card_catalog.champion_ids(cards)
    catalog = card_catalog.catalog_map(cards)
    war_agg, stat = deck_meta.crawl_players(
        tags, api_get, sleep_sec=sleep_sec, budget_sec=TOP100_BUDGET_SEC, champion_ids=champs, catalog=catalog,
        battle_types=deck_meta.WAR_TYPES, only_owners=tags, min_time=cutoff[0])
    try:
        live = live_top_ranks(api_get)
    except Exception:  # noqa: BLE001
        live = {}
    world = archive_store.deck_meta() or {}
    sets = top100_sets(war_agg, reg, world.get("arch"), live, extra_sets=world.get("war_sets") or ())
    # Колоди (архетипи) топ-100 у КВ — для перемикача «колоди», як у «Топ світу 1000».
    snap = war_agg.snapshot(top=80, min_uses=2)
    data = {"generated": int(time.time()), "registry": reg, "sets": sets, "players": len(tags),
            "arch": snap.get("arch") or [], "battles": snap.get("battles"), "obs": snap.get("obs"),
            "requests": stat["requests"], "rule": {"min_decided": TOP100_MIN_DECIDED, "min_meta": TOP100_MIN_META,
                                                   "relax_decided": TOP100_RELAX_DECIDED}}
    if on_line:
        on_line(f"🏆 Топ 100: реєстр {len(tags)} гравців ({len(reg['seasons'])} сезонів), КВ-сетів {len(sets)}")
    archive_store.save_top100(data)
    return data


def run_once(world=True, own=True, force=False, clans=WORLD_CLANS,
             sleep_sec=SLEEP_SEC, on_line=None, on_progress=None):
    """Повний прохід. Повертає True, якщо щось таки зібралось."""
    api_get = _api_get_json
    cards = _cards_payload(api_get)
    if not cards:
        return False
    sprite = refresh_sprite(cards, on_line=on_line)
    # Одна відсічка на весь прохід: мета КВ і сети топ-гравців мусять рахуватись
    # від ТОГО САМОГО моменту, інакше порівнювати їх не можна.
    cutoff = season_cutoff()
    if on_line:
        on_line("день сезону: %s, бої рахуємо з %s"
                % (cutoff[1], time.strftime("%Y-%m-%d %H:%M", time.gmtime(cutoff[0]))))
    did = False
    if world:
        have = archive_store.deck_meta() or {}
        if force or stale_enough(have.get("generated"), WORLD_FRESH_H):
            did = bool(collect_world(api_get, clans=clans, sleep_sec=sleep_sec,
                                     cards=cards, on_progress=on_progress,
                                     on_line=on_line,
                                     sprite_fp=(sprite or {}).get("fp"),
                                     cutoff=cutoff)) or did
        else:
            logger.info("світовий знімок ще свіжий — пропускаю")
    if world:
        have_r = archive_store.ranked_decks() or {}
        if force or stale_enough(have_r.get("generated"), RANKED_FRESH_H):
            did = bool(collect_ranked(api_get, sleep_sec=sleep_sec, cards=cards,
                                      on_line=on_line,
                                      sprite_fp=(sprite or {}).get("fp"),
                                      cutoff=cutoff)) or did
        else:
            logger.info("знімок Ranked ще свіжий — пропускаю")
    if world:
        have_t = archive_store.top100() or {}
        if force or stale_enough(have_t.get("generated"), TOP100_FRESH_H):
            try:
                did = bool(collect_top100(api_get, cards, cutoff, sleep_sec=sleep_sec, on_line=on_line)) or did
            except Exception as e:  # noqa: BLE001 — топ-100 не має валити нічний прохід
                logger.error("топ-100: %s", e, exc_info=True)
    if own:
        got = collect_own(api_get, sleep_sec=sleep_sec, cards=cards,
                          on_line=on_line,
                          fresh_hours=None if force else OWN_FRESH_H)
        did = did or bool(got)
    return did


def run_in_background(world=True, own=True, force=False, clans=WORLD_CLANS):
    """
    Стартувати збір окремим потоком і одразу повернутись.

    Планувальник однопотоковий: якби він чекав тут, на 11 хвилин зупинилась би
    уся решта — синхронізація, нагадування, авто-перевірка КВ.
    """
    if not _busy.acquire(blocking=False):
        logger.info("збір колод уже триває — новий запуск пропускаю")
        return False

    def _work():
        started = time.time()
        try:
            run_once(world=world, own=own, force=force, clans=clans)
            logger.info("збір колод завершено за %.0f с", time.time() - started)
        except Exception as e:  # noqa: BLE001 — потік не має падати мовчки
            logger.error("збір колод впав: %s", e, exc_info=True)
        finally:
            _busy.release()

    threading.Thread(target=_work, name="deck-meta", daemon=True).start()
    return True


def nightly_job():
    """Нічний прохід: світова мета плюс свої клани."""
    return run_in_background(world=True, own=True)


def own_refresh_job():
    """
    Денне оновлення лише своїх кланів.

    Журнал боїв тримає 30 останніх, а наші гравці крім КВ багато грають на
    арені — це приблизно дві доби. Раз на добу вистачало б упритул, тож
    ходимо двічі: пропущений прохід не має коштувати колод цілого дня.
    """
    return run_in_background(world=False, own=True)
