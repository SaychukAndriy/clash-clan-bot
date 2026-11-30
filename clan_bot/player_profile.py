"""
«Мій профіль» у застосунку: профіль і журнал боїв гри, стиснуті для екрана,
плюс ліга гравця — від неї світиться фон.

**Ліга.** Номер дає офіційний API у трьох полях профілю:
`currentPathOfLegendSeasonResult`, `lastPathOfLegendSeasonResult` і
`bestPathOfLegendSeasonResult`, у кожному `leagueNumber`. Ліг зараз сім
(Master I–III, Champion, Grand, Royal, Ultimate), старі сезони — за десятьма;
як номер перетворюється на значок — див. `league_icon_index`. Заміряно
14.09.2026 на 50 гравцях двох наших кланів: поточний сезон МАЙЖЕ В УСІХ
низький (16 із 50 на 1-й лізі, кубки понад нуль лише в одного) — сезон
починається зі скидання, і хто ще не грав рейтинг, стоїть унизу. Минулий
сезон — здебільшого 5–7. Тому сяйво бере БІЛЬШУ з поточної й минулої:
інакше в першій половині місяця профіль світився б найнижчою лігою в кожного
чемпіона. Самі три сезони профіль показує окремо, як є.

**Значки ліг** — оригінали з RoyaleAPI, `league{N}` для N = 1…10 за старою
шкалою (`league0` — копія 10-ї). Своїх не малюємо. Качаємо стиснуті 128×128 (7–9 КБ) і кладемо в
кеш на диску, щоб екран не залежав від чужого сервера.

**Кольори сяйва** зняті з пікселів самих значків: дві найчастіші насичені
барви кожного (бронза, срібло, золото, червоний, фіолетовий, синій…) і трохи
висвітлені, бо на темному тлі Telegram темна бронза просто не видна. Сяйво —
два CSS-градієнти, браузер малює їх один раз, як звичайний колір.

**Бейджі гравця** гра віддає лише 512×512 (~170 КБ кожен, заміряно; 256/128/64
— 404). Сорок таких на екрані — це 7 МБ, тож сервер зменшує їх до 96 px і
кешує. Не вдалось зменшити — віддаємо оригінал: важкий значок краще, ніж
порожнє місце.
"""
import io
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from .logging_config import module_logger

logger = module_logger(__name__)

CACHE_ROOT = Path(__file__).resolve().parent.parent / "cache"
LEAGUE_CACHE = CACHE_ROOT / "leagues"
PBADGE_CACHE = CACHE_ROOT / "pbadges"

LEAGUE_MIN, LEAGUE_MAX = 1, 10
LEAGUE_ICON_URLS = (
    "https://cdns3.royaleapi.com/static/img/arenas-fs8/128x128/league{n}-fs8.png",
    "https://royaleapi.github.io/cr-api-assets/arenas/league{n}.png",
)

# Дві барви на ЗНАЧОК (стара шкала 1–10): головна (кут угорі) і друга (низ).
# Зняті з пікселів значків 14.09.2026, див. докстрінг модуля.
LEAGUE_GLOW = {
    1: ("#c27a45", "#fabf7c"),   # Challenger I — бронзовий меч
    2: ("#a9b4bf", "#6f7f93"),   # Challenger II — срібні мечі (майже без насиченості)
    3: ("#e0a33a", "#fde762"),   # Challenger III — золоті мечі
    4: ("#d8453a", "#df1862"),   # Master I — мішень
    5: ("#8d82b4", "#c07a3e"),   # Master II — молот: приглушений фіолетовий і руків'я
    6: ("#2f86d0", "#3f6fb8"),   # Master III — синя пляшка
    7: ("#3f73c0", "#d1a04e"),   # Champion — шолом на синьому щиті в золоті
    8: ("#c0344f", "#d4a244"),   # Grand Champion — червона корона
    9: ("#3a9ad6", "#d3a045"),   # Royal Champion — синя корона
    10: ("#9a52c8", "#6d47a1"),  # Ultimate Champion — фіолетовий кристал
}

# Менший файл — майже напевно сторінка помилки, а не PNG.
MIN_PNG_BYTES = 300
PNG_MAGIC = b"\x89PNG"

PBADGE_URL = "https://api-assets.clashroyale.com/playerbadges/512/{key}.png"
PBADGE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{16,96}$")
PBADGE_SIZE = 96

# Тег гри складається лише з цих символів.
TAG_RE = re.compile(r"^[0289PYLQGRJCUV]{3,15}$")

_img_lock = threading.Lock()


# ---------------------------------------------------------------------- Ліга

# Зараз у рейтингу СІМ ліг, і API нумерує їх 1–7. До того їх було десять (три
# Challenger перед Master), і старі сезони в `bestPathOfLegendSeasonResult`
# досі приходять за старою шкалою — там трапляється 10. Значки RoyaleAPI
# пронумеровані за СТАРОЮ шкалою: `league4` — Master I, `league10` — Ultimate.
#
# Звірено 14.09.2026 трьома незалежними способами: кубки (рейтинг) у 50 наших
# гравців є лише на лізі 7 — отже, 7 і є верхня; RoyaleAPI показує Aristochka
# `league6` при поточній 3 (3 + 3); у грі в неї минулий і найкращий сезон —
# Ultimate Champion, а API каже 7. Спершу ми брали значок за номером як є — і
# показували шолом (старий Champion) замість фіолетового кристала.
LEAGUES_NOW = 7
LEAGUE_ICON_SHIFT = 3
LEAGUE_NAMES = {
    4: "Master I", 5: "Master II", 6: "Master III", 7: "Champion",
    8: "Grand Champion", 9: "Royal Champion", 10: "Ultimate Champion",
    1: "Challenger I", 2: "Challenger II", 3: "Challenger III",
}


def _int_or_none(d, k):
    try:
        v = (d or {}).get(k)
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _league_n(result):
    n = _int_or_none(result, "leagueNumber") or 0
    return n if LEAGUE_MIN <= n <= LEAGUE_MAX else 0


def league_icon_index(n, trophies=None):
    """
    Номер значка (1–10, стара шкала) для ліги з API.

    Більше за 7 — це вже стара шкала, беремо як є. 7 без кубків — теж стара
    (Champion): у нинішній сьомій, Ultimate, рейтинг є завжди. Решта — нинішня
    шкала, зсув на три. Лише «найкращий сезон» із давніх часів на лігах 1–6
    лишається нерозрізненним — інших полів, щоб його відрізнити, API не дає.
    """
    if not n:
        return 0
    if n > LEAGUES_NOW:
        return n
    if n == LEAGUES_NOW and not trophies:
        return n
    return n + LEAGUE_ICON_SHIFT


def _pol(result):
    """Один рядок рейтингу для екрана або None."""
    n = _league_n(result)
    if not n:
        return None
    trophies = _int_or_none(result, "trophies")
    icon = league_icon_index(n, trophies)
    # Місце у світі буває лише в Ultimate, де є рейтинг. Нижче гра віддає в
    # `rank` число з минулого сезону (у Aristochka поточна Master III і те саме
    # «місце 9 636», що в минулому Ultimate) — показати його означало б збрехати.
    rank = _int_or_none(result, "rank") if trophies else None
    return {"n": n, "icon": icon, "name": LEAGUE_NAMES.get(icon, ""),
            "trophies": trophies, "rank": rank}


def glow_league(profile):
    """
    (рядок ліги для сяйва, звідки він) або (None, "").

    Більша з поточної й минулої — чому саме так, див. докстрінг модуля.
    Порівнюємо значки, а не номери: вони на одній шкалі.
    """
    cur = _pol((profile or {}).get("currentPathOfLegendSeasonResult"))
    last = _pol((profile or {}).get("lastPathOfLegendSeasonResult"))
    if not cur and not last:
        return None, ""
    if cur and (not last or cur["icon"] >= last["icon"]):
        return cur, "current"
    return last, "last"


def league_payload(profile):
    top, source = glow_league(profile)
    p = profile or {}
    icon = top["icon"] if top else None
    return {
        "n": top["n"] if top else None,
        "icon": icon,
        "name": top["name"] if top else "",
        "source": source,
        "glow": list(LEAGUE_GLOW.get(icon) or ()),
        "current": _pol(p.get("currentPathOfLegendSeasonResult")),
        "last": _pol(p.get("lastPathOfLegendSeasonResult")),
        "best": _pol(p.get("bestPathOfLegendSeasonResult")),
    }


def _get_png(url, ua):
    try:
        r = requests.get(url, timeout=8, headers={"User-Agent": ua})
    except Exception as e:  # noqa: BLE001
        logger.debug(f"player_profile: {url}: {e}")
        return None
    data = r.content or b""
    if r.status_code != 200 or len(data) < MIN_PNG_BYTES or not data.startswith(PNG_MAGIC):
        return None
    return data


def _shrink(data, size):
    """PNG, зменшений до size×size. Не вийшло — None."""
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(data)).convert("RGBA")
        if im.width <= size and im.height <= size:
            return data
        im.thumbnail((size, size), Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, format="PNG", optimize=True)
        return out.getvalue()
    except Exception as e:  # noqa: BLE001
        logger.debug(f"player_profile: не зменшив картинку: {e}")
        return None


def _cached(path, fetch):
    """Файл із кешу або щойно здобутий (і покладений у кеш)."""
    try:
        if path.exists() and path.stat().st_size >= MIN_PNG_BYTES:
            return path.read_bytes()
    except OSError:
        pass
    # Мережа — поза блокуванням: інакше сорок бейджів першого відкриття
    # вантажились би по одному (заміряно на значках ліг — екран чекав секунди).
    # Двічі скачати той самий файл у рідкісному збігу дешевше.
    data = fetch()
    if data:
        with _img_lock:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
                tmp.write_bytes(data)
                tmp.replace(path)
            except OSError as e:
                logger.debug(f"player_profile: не зберіг {path.name}: {e}")
    return data


def league_icon_png(n):
    """Оригінальний значок ліги N (1–10) або None."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return None
    if not LEAGUE_MIN <= n <= LEAGUE_MAX:
        return None
    from .card_catalog import IMAGE_UA

    def fetch():
        for pattern in LEAGUE_ICON_URLS:
            data = _get_png(pattern.format(n=n), IMAGE_UA)
            if data:
                # Велике дзеркало віддає ~200 КБ — зменшуємо до розміру першого.
                return _shrink(data, 128) or data
        return None

    return _cached(LEAGUE_CACHE / f"league{n}.png", fetch)


def pbadge_key(url):
    """Ключ бейджа з його адреси в API або ''. Інших адрес не пропускаємо."""
    m = re.match(r"^https://api-assets\.clashroyale\.com/playerbadges/\d+/([A-Za-z0-9_-]+)\.png$",
                 str(url or ""))
    return m.group(1) if m and PBADGE_KEY_RE.match(m.group(1)) else ""


def pbadge_png(key):
    """Бейдж гравця, зменшений до 96 px, або None."""
    if not PBADGE_KEY_RE.match(str(key or "")):
        return None
    from .card_catalog import IMAGE_UA

    def fetch():
        data = _get_png(PBADGE_URL.format(key=key), IMAGE_UA)
        if not data:
            return None
        return _shrink(data, PBADGE_SIZE) or data

    return _cached(PBADGE_CACHE / f"{key}.png", fetch)


# ---------------------------------------------------------------- Профіль

GAME_MAX_CARD_LEVEL = 16


def _game_level(card):
    lvl = int((card or {}).get("level", 0) or 0)
    if not lvl:
        return 0
    top = int((card or {}).get("maxLevel", 0) or 0) or GAME_MAX_CARD_LEVEL
    return lvl + GAME_MAX_CARD_LEVEL - top


def _i(d, k):
    try:
        v = (d or {}).get(k)
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def catalog_card_count(catalog):
    """Скільки бойових карток у грі — з каталогу знімка мети, без веж (`support`)."""
    n = 0
    for row in (catalog or {}).values():
        if isinstance(row, (list, tuple)) and len(row) > 2 and row[2] == "support":
            continue
        n += 1
    return n


def collection_progress(cards, towers, cards_total=None):
    """
    Наскільки колекція викачана (07.10.2026, ідея з tryazgaming): % — частка золота, вже вкладеного від рівня
    відкриття до 16-го (ціни — `upgrade_cost`, ті самі, що в «🎯 мій сет»); скільки карток на максимумі; скільки
    можна покращити вже зараз (копій вистачає на наступний рівень); золото до максимуму; ще не відкрито.
    """
    from . import upgrade_cost as uc

    maxed = ready = gold_left = gold_all = levels_left = 0
    rows = [c for c in list(cards or []) + list(towers or []) if isinstance(c, dict)]
    for c in rows:
        lvl = _game_level(c)
        if not lvl:
            continue
        rar = uc.rarity(int(c.get("maxLevel") or 0))
        start = uc.START_LEVEL.get(rar, 1)
        gold_all += sum(uc.GOLD.get(lv, 0) for lv in range(start + 1, uc.MAX_LEVEL + 1))
        if lvl >= uc.MAX_LEVEL:
            maxed += 1
            continue
        gold_left += uc.cost(rar, lvl, int(c.get("count") or 0), uc.MAX_LEVEL)[0]
        levels_left += uc.MAX_LEVEL - lvl
        need = (uc.CARDS.get(rar) or uc.CARDS["common"]).get(lvl + 1)
        if need and int(c.get("count") or 0) >= need:
            ready += 1
    return {
        "pct": round((1 - gold_left / gold_all) * 100, 2) if gold_all else None,
        "maxed": maxed, "owned": len(rows), "ready": ready, "gold_left": gold_left, "levels_left": levels_left,
        "missing": max(0, int(cards_total) - len([c for c in cards or [] if isinstance(c, dict)]))
        if cards_total else None,
    }


def collection_payload(profile, catalog_cards=0):
    """Колекція: скільки карток, на яких рівнях, еволюції, герої, чемпіони, вежі."""
    cards = [c for c in ((profile or {}).get("cards") or []) if isinstance(c, dict)]
    towers = [c for c in ((profile or {}).get("supportCards") or []) if isinstance(c, dict)]
    levels = {}
    for c in cards:
        lv = _game_level(c)
        levels[lv] = levels.get(lv, 0) + 1
    # Еволюція й герой — різні речі, і картка має те, на що в неї є арт:
    # `evolutionMedium` — еволюція, `heroMedium` — герой. Спершу еволюціями
    # рахувались усі зі сходинкою ≥1, тобто разом із героями: 53 замість 41 у
    # грі (заміряно на #2PVYGP8R2, де гра й конкурент показують 41 і 14).
    def _art(c, key):
        return key in ((c.get("iconUrls") or {}))

    def _lvl(c):
        return int(c.get("evolutionLevel", 0) or 0)

    evo_open = sum(1 for c in cards if _art(c, "evolutionMedium") and _lvl(c) >= 1)
    evo_can = sum(1 for c in cards if _art(c, "evolutionMedium"))
    hero_open = sum(1 for c in cards if _art(c, "heroMedium") and _lvl(c) >= 2)
    hero_can = sum(1 for c in cards if _art(c, "heroMedium"))
    champs = sum(1 for c in cards if str(c.get("rarity") or "").lower() == "champion")
    return {
        "cards": len(cards),
        # Скільки карток у грі взагалі — з каталогу нічного знімка мети. Профіль
        # віддає лише відкриті, тож іншого джерела «зі скількох» немає. Знімок
        # нічний, а нова картка виходить удень: тоді в людини карток більше, ніж
        # у каталозі, і «123 з 122» виглядало б як баг.
        "cards_total": max(int(catalog_cards or 0), len(cards)) if catalog_cards else None,
        # Рівні в ігровій шкалі, від найвищого: [[16, 90], [15, 20], …].
        "levels": sorted(([lv, n] for lv, n in levels.items() if lv), reverse=True),
        "evo": evo_open, "evo_can": evo_can,
        "heroes": hero_open, "heroes_can": hero_can,
        "champions": champs,
        "towers": [[_i(t, "id"), _game_level(t)] for t in towers],
        "progress": collection_progress(cards, towers,
                                        max(int(catalog_cards or 0), len(cards)) if catalog_cards else None),
    }


def badge_label(name):
    """
    «Classic12Wins» → «Classic 12 Wins». Перекладу назв гра не віддає, а
    вигадувати свої — означало б розійтись із тим, що людина бачить у грі.
    """
    s = str(name or "").replace("_", " ")
    s = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Za-z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def badges_payload(profile):
    """Бейджі без «майстерності карток» — тих понад сотню, їх рахуємо окремо."""
    out, mastery, mastery_max = [], 0, 0
    for b in (profile or {}).get("badges") or []:
        if not isinstance(b, dict):
            continue
        name = str(b.get("name") or "")
        lvl, top = _i(b, "level"), _i(b, "maxLevel")
        if name.startswith("Mastery"):
            mastery += 1
            if lvl and top and lvl >= top:
                mastery_max += 1
            continue
        key = pbadge_key(((b.get("iconUrls") or {}).get("large")))
        out.append({"name": name, "label": badge_label(name), "level": lvl, "max": top,
                    "progress": _i(b, "progress"), "target": _i(b, "target"),
                    "icon": f"/pbadge/{key}.png" if key else ""})
    return {"list": out, "mastery": mastery, "mastery_max": mastery_max}


def _seasonal_road(profile):
    """Сезонна дорога кубків (`progress.seasonal-trophy-road-…`) або None."""
    for key, v in ((profile or {}).get("progress") or {}).items():
        if str(key).startswith("seasonal-trophy-road") and isinstance(v, dict):
            return {"arena": ((v.get("arena") or {}).get("name")),
                    "trophies": _i(v, "trophies"), "best": _i(v, "bestTrophies")}
    return None


def card_payload(profile, name_fn=None):
    """Шапка й статистика профілю."""
    p = profile or {}
    name_fn = name_fn or (lambda s: s)
    clan = p.get("clan") or {}
    fav = p.get("currentFavouriteCard") or {}
    wins, losses = _i(p, "wins") or 0, _i(p, "losses") or 0
    road = _seasonal_road(p)
    trophies, best = _i(p, "trophies"), _i(p, "bestTrophies")
    # Після 14 000 гра рахує кубки в сезонній дорозі, а `trophies` стоїть на стелі
    # (26.09.2026: 14000 проти 15000 у сезонній). Хто на неї ще не вийшов, має там
    # заглушку 14000 з рекордом 0 — тому беремо лише з рекордом.
    if road and (road.get("best") or 0) > 0:
        trophies = max(trophies or 0, road.get("trophies") or 0)
        best = max(best or 0, road.get("best") or 0)
    return {
        "tag": str(p.get("tag") or "").lstrip("#").upper(),
        "name": name_fn(str(p.get("name") or "")),
        "clan": {"tag": str(clan.get("tag") or "").lstrip("#"),
                 "name": name_fn(str(clan.get("name") or ""))} if clan else None,
        "role": str(p.get("role") or "").lower() or None,
        "trophies": trophies, "best": best,
        "arena": ((p.get("arena") or {}).get("name")),
        "road": road,
        "legacy_best": _i(p, "legacyTrophyRoadHighScore"),
        "cl": _i(p, "collectionLevel"),
        # Значок мастерства колекції — оригінал із бейджа гри, як біля CL у самій
        # грі й у конкурента, а не наше «CL» текстом.
        "cl_icon": next((f"/pbadge/{k}.png" for b in (p.get("badges") or [])
                         if isinstance(b, dict) and b.get("name") == "CollectionLevel"
                         for k in [pbadge_key((b.get("iconUrls") or {}).get("large"))] if k), ""),
        # Колода, яка зараз стоїть у грі. Вежа — окремим полем: у посиланні на
        # колоду вона йде параметром tt, а не дев'ятою карткою.
        "deck": dict(zip(("ids", "evo"), _deck({"cards": p.get("currentDeck") or []})),
                     tt=next((_i(t, "id") for t in (p.get("currentDeckSupportCards") or [])), None))
        if p.get("currentDeck") else None,
        "tower": _i(p, "kingTowerLevel"),
        # Вежа іконкою (власник, 20.10.2026): арт вежового війська, яке зараз стоїть у грі (Tower Princess,
        # Cannoneer…), з адреси самого API гри; немає — застосунок покаже 👑 з рівнем.
        "tower_icon": next((str((t.get("iconUrls") or {}).get("medium") or "")
                            for t in (p.get("currentDeckSupportCards") or [])
                            if str((t.get("iconUrls") or {}).get("medium") or "").startswith(
                                "https://api-assets.clashroyale.com/")), ""),
        "fav": {"id": _i(fav, "id"), "name": fav.get("name")} if fav else None,
        "stats": {
            "wins": wins, "losses": losses, "battles": _i(p, "battleCount"),
            "three": _i(p, "threeCrownWins"),
            # Серія: плюс — перемоги поспіль, мінус — поразки.
            "streak": _i(p, "currentWinLoseStreak"),
            "donations": _i(p, "donations"), "received": _i(p, "donationsReceived"),
            "total_donations": _i(p, "totalDonations"),
            "war_wins": _i(p, "warDayWins"),
            "clan_cards": _i(p, "clanCardsCollected"),
            "challenge_max": _i(p, "challengeMaxWins"),
        },
    }


# Вид бою -> те, як його назвати на екрані. Невідомий тип гра додасть будь-коли,
# тож він не губиться, а йде в «інше».
BATTLE_KINDS = {
    "riverRacePvP": "cw",
    "riverRaceDuel": "duel",
    "riverRaceDuelColosseum": "duel",
    "boatBattle": "boat",
    "pathOfLegend": "ranked",
    "PvP": "ladder",
    "trail": "event",
    "challenge": "event",
    "tournament": "event",
    "clanMate": "friendly",
    "friendly": "friendly",
}

# Бої, у яких одна колода — один результат: за ними й рахуємо «мої колоди».
# Дуель склеєна в один запис на 2–3 колоди, човен — це напад на чужу оборону.
DECK_STAT_KINDS = ("cw", "ranked", "ladder")


def _battle_ts(raw):
    try:
        return int(datetime.strptime(str(raw), "%Y%m%dT%H%M%S.%fZ")
                   .replace(tzinfo=timezone.utc).timestamp())
    except (TypeError, ValueError):
        return 0


def _deck(side):
    ids, evo = [], []
    for c in (side or {}).get("cards") or []:
        cid = _i(c, "id")
        if cid is None:
            continue
        ids.append(cid)
        lvl = int((c or {}).get("evolutionLevel", 0) or 0)
        if lvl > 0:
            evo.append([cid, lvl])
    return ids, evo


def _leak(side):
    try:
        v = (side or {}).get("elixirLeaked")
        return round(float(v), 2) if v is not None else None
    except (TypeError, ValueError):
        return None


def battles_payload(battlelog, me_tag, name_fn=None, limit=40):
    """Останні бої гравця: хто, з ким, рахунок, колоди, втрачений еліксир."""
    name_fn = name_fn or (lambda s: s)
    me = "#" + str(me_tag or "").lstrip("#").upper()
    out = []
    for b in (battlelog or [])[:limit]:
        if not isinstance(b, dict):
            continue
        team = [x for x in (b.get("team") or []) if isinstance(x, dict)]
        opp = [x for x in (b.get("opponent") or []) if isinstance(x, dict)]
        if not team or not opp:
            continue
        mine = next((x for x in team if str(x.get("tag") or "").upper() == me), team[0])
        mc, oc = _i(team[0], "crowns") or 0, _i(opp[0], "crowns") or 0
        ids, evo = _deck(mine)
        oids, oevo = _deck(opp[0])
        kind = BATTLE_KINDS.get(str(b.get("type") or ""), "other")
        # Бої на кубки гра тепер віддає як `trail` з режимом «Ladder», а не `PvP`
        # (26.09.2026: 18 таких у журналі, вкладка «Кубки» стояла порожня). Той самий
        # `trail` мають івенти й 2 на 2 — тому лише за режимом.
        if b.get("type") == "trail" and (b.get("gameMode") or {}).get("name") == "Ladder":
            kind = "ladder"
        if kind == "event" and len(team) > 1:
            kind = "2v2"
        leaked = _leak(mine)
        oleaks = [x for x in (_leak(o) for o in opp) if x is not None]

        def tower(x):
            sc = (x or {}).get("supportCards") or []
            return _i(sc[0], "id") if sc and isinstance(sc[0], dict) else None

        def person(x):
            pids, pevo = _deck(x)
            return {"name": name_fn(str(x.get("name") or "")),
                    "tag": str(x.get("tag") or "").lstrip("#").upper(),
                    "clan": name_fn(str((x.get("clan") or {}).get("name") or "")),
                    "ids": pids, "evo": pevo}

        out.append({
            "ts": _battle_ts(b.get("battleTime")),
            "kind": kind,
            "mode": ((b.get("gameMode") or {}).get("name")),
            "res": 1 if mc > oc else (-1 if mc < oc else 0),
            "c": [mc, oc],
            "tc": _i(mine, "trophyChange"),
            # Для картки бою як у tryazgaming (08.10.2026): кубки до бою, зміна в суперника, вежове військо.
            "tr": _i(mine, "startingTrophies"), "otr": _i(opp[0], "startingTrophies"),
            "otc": _i(opp[0], "trophyChange"), "tt": tower(mine), "ott": tower(opp[0]),
            "leaked": leaked,
            "opp": name_fn(str(opp[0].get("name") or "")),
            "opp_tag": str(opp[0].get("tag") or "").lstrip("#").upper(),
            "opp_clan": name_fn(str((opp[0].get("clan") or {}).get("name") or "")),
            "ids": ids, "evo": evo,
            "oids": oids, "oevo": oevo,
            "oleaked": round(sum(oleaks) / len(oleaks), 2) if oleaks else None,
            # 2 на 2: напарник і обидва суперники зі своїми колодами. Доти бій
            # показувався як 1 на 1 проти першого суперника — без напарника й
            # без другого, тож рахунок і колоди не сходились із тим, що в грі.
            "mates": [person(x) for x in team if x is not mine],
            "opps": [person(x) for x in opp] if len(opp) > 1 or len(team) > 1 else [],
            "league": _i(b, "leagueNumber"),
        })
    return out


def my_decks(battles, top=5):
    """
    Чим гравець грає і як: колода (8 карток) -> боїв, перемог, нічиїх.

    Лише бої «одна колода — один результат» (`DECK_STAT_KINDS`). Кількість
    боїв поруч із відсотком обов'язкова: «100%» з одного бою — не колода, а
    випадок, і без числа їх не відрізнити.
    """
    groups = {}
    for b in battles or []:
        if b.get("kind") not in DECK_STAT_KINDS or len(b.get("ids") or []) != 8:
            continue
        key = tuple(sorted(b["ids"]))
        g = groups.setdefault(key, {"ids": b["ids"], "evo": b["evo"], "n": 0, "w": 0, "d": 0,
                                     "last": 0, "kinds": {}, "_lk": []})
        if b.get("leaked") is not None:
            g["_lk"].append(b["leaked"])
        g["n"] += 1
        g["w"] += 1 if b["res"] == 1 else 0
        g["d"] += 1 if b["res"] == 0 else 0
        g["kinds"][b["kind"]] = g["kinds"].get(b["kind"], 0) + 1
        if b["ts"] >= g["last"]:
            g["last"], g["ids"], g["evo"] = b["ts"], b["ids"], b["evo"]
    rows = sorted(groups.values(), key=lambda g: (-g["n"], -g["last"]))[:top]
    for g in rows:
        lk = g.pop("_lk")
        g["leaked"] = round(sum(lk) / len(lk), 2) if lk else None
    return rows


# Звідки брати «останню колоду» і в якому порядку показувати: спершу рейтинг,
# потім кубки — так попросив користувач (14.09.2026).
RECENT_DECK_KINDS = ("ranked", "ladder")


def recent_decks(battles):
    """Остання колода з рейтингу, з боїв на кубки і — якщо людина грала івент — з івенту (власник, 16.10.2026)."""
    out = []
    for kind in RECENT_DECK_KINDS + ("event",):
        b = next((x for x in battles or [] if x.get("kind") == kind and len(x.get("ids") or []) == 8), None)
        if b:
            out.append({"kind": kind, "ids": b["ids"], "evo": b["evo"], "ts": b["ts"], "mode": b.get("mode"),
                        "n": sum(1 for x in battles if x.get("kind") == kind)})
        elif kind != "event":
            out.append({"kind": kind, "ids": None})
    return out


def missed_wins(battles):
    """
    Номери боїв, програних рівно на одну корону (0:1, 1:2, 2:3).

    Чесна версія «Missed victories» конкурента: не вгадуємо, чи «могли» виграти,
    а показуємо факт із журналу — бій, де бракувало однієї вежі. Човен не
    рахуємо: там напад на чужу оборону, а не бій двох гравців.
    """
    return [i for i, b in enumerate(battles or [])
            if b.get("res") == -1 and b.get("kind") != "boat"
            and (b.get("c") or [0, 0])[1] - (b.get("c") or [0, 0])[0] == 1]


def battles_summary(battles):
    n = len(battles or [])
    w = sum(1 for b in battles or [] if b["res"] == 1)
    d = sum(1 for b in battles or [] if b["res"] == 0)
    leaks = [b["leaked"] for b in battles or []
             if b.get("leaked") is not None and b.get("kind") in DECK_STAT_KINDS]
    return {"n": n, "w": w, "d": d, "l": n - w - d,
            "leaked_avg": round(sum(leaks) / len(leaks), 2) if leaks else None,
            "since": min((b["ts"] for b in battles or [] if b["ts"]), default=None)}


def game_payload(profile, battlelog, catalog_cards=0, name_fn=None):
    """Усе, що профіль показує з гри, одним словником."""
    card = card_payload(profile, name_fn)
    battles = battles_payload(battlelog, card["tag"], name_fn) if battlelog is not None else None
    return {
        "card": card,
        "league": league_payload(profile),
        "collection": collection_payload(profile, catalog_cards),
        "badges": badges_payload(profile),
        "battles": battles,
        "battles_summary": battles_summary(battles) if battles is not None else None,
        "my_decks": my_decks(battles) if battles is not None else None,
        "recent_decks": recent_decks(battles) if battles is not None else None,
        "missed": missed_wins(battles) if battles is not None else None,
        "fetched": int(time.time()),
    }


def rating_place(rating_rows, tag):
    """Місце гравця в «Таблиці аналітики»: {place, of, row} або None."""
    rows = [r for r in (rating_rows or []) if isinstance(r, dict)]
    tag = str(tag or "").lstrip("#").upper()
    ordered = sorted(rows, key=lambda r: (-float(r.get("analytics") or 0),
                                          -int(r.get("total_sum") or 0)))
    for i, r in enumerate(ordered):
        if str(r.get("tag") or "").lstrip("#").upper() == tag:
            return {"place": i + 1, "of": len(ordered), "row": r}
    return None
