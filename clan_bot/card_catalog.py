"""
Довідник карток і спрайт із їхніми картинками.

Єдине джерело правди — офіційний `/cards`. Списку карток руками тут немає й
бути не може: гра додає картки щосезону, відкриває нові сходинки еволюції, і
будь-який зашитий перелік застаріє мовчки.

Три види арту
-------------

`iconUrls` у картці має до трьох адрес, і правило, яку з них показувати,
виведено вимірюванням на 921 зіграній еволюції — без жодного винятку:

| `evolutionLevel` у бою | яка картинка      | скільки карток |
|------------------------|-------------------|----------------|
| 0                      | `medium`          | 68 без еволюції|
| 1                      | `evolutionMedium` | 42             |
| 2                      | `heroMedium`      | 16             |

Тобто «герой» — це друга сходинка еволюції, а не окремий тип картки: у
Barbarian Barrel стоїть `maxEvolutionLevel: 2` і ЛИШЕ геройський арт, без
проміжного. Чемпіони — інше, це рідкість `champion`.

Одна картинка на все
--------------------

На екрані мети до двадцяти колод по вісім карток — півтори сотні картинок.
Окремими запитами це помітно гальмує на телефоні, тому всі варіанти зшиваються
в ОДИН PNG, а верстка бере потрібну плитку зсувом тла. 183 плитки важать 2 МБ
одним файлом.

Ім'я файла містить відбиток набору карток. Тому нову картинку браузер забирає
сам, щойно змінився вміст, — і при цьому старий файл можна кешувати вічно.
Сторінку застосунку віддають із `Cache-Control: no-store` саме через те, що
інакше вона застрягає; з картинками цей фокус повторювати не треба.

Що ламається на живому API (обидва випадки спіймані, обидва тут враховані)
--------------------------------------------------------------------------

- **Elite Barbarians**: API дає адресу еволюційної картинки, яка віддає **404**.
  Одна картка зі 122. Без запобіжника збірка спрайта падає цілком — і вкладка
  лишається без ЖОДНОЇ картинки через одну биту адресу. Тому кожна плитка
  необов'язкова: не завантажилась — її просто немає в покажчику, а верстка
  показує звичайний арт із позначкою.

  Сама картинка при цьому ІСНУЄ — на дзеркалі RoyaleAPI, під іншим іменем:
  `cdn.royaleapi.com/static/img/cards/<назва-через-дефіс>-ev<сходинка>.png`.
  Тому биту адресу ми не приймаємо як вирок, а пробуємо дзеркало (`FALLBACK_ART`),
  тим самим, звідки беремо емблеми кланів. Порядок саме такий: офіційне джерело
  перше, дзеркало — коли офіційне мовчить.
- **Mirror**: у неї немає поля `elixirCost` ЗОВСІМ, бо ціна залежить від
  дзеркаленої картки. Будь-яка арифметика по еліксиру мусить це пережити
  (див. `deck_meta.avg_elixir`).
"""

import hashlib
import io
import json
import os
import time

from .logging_config import module_logger

logger = module_logger(__name__)

TILE_W = 84
TILE_H = 101
COLUMNS = 14

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cache", "cards")

# Порядок важливий: він задає, який арт відповідає якій сходинці еволюції.
ART_BY_LEVEL = (("medium", 0), ("evolutionMedium", 1), ("heroMedium", 2))

# Запасне джерело для еволюційного арту, чию офіційну адресу гра віддає з 404.
# Адресує картку НАЗВОЮ, а не номером — як і емблеми кланів на тому ж дзеркалі.
FALLBACK_ART = "https://cdn.royaleapi.com/static/img/cards/{slug}-ev{level}.png"

# Чим підписуємось, коли йдемо по картинку. Явно, а не як вийде: дзеркало
# ріже за підписом — `Python-urllib` дістає 403, `python-requests` проходить
# (заміряно). Тобто зміна HTTP-клієнта мовчки зламала б запасне джерело.
IMAGE_UA = "clan-bot/1.0 (+https://prostir-clan.duckdns.org)"

# Версія збирача. Входить у відбиток, тому правка самого збирача (нове запасне
# джерело, інший розмір плитки) перезбирає спрайт навіть при незмінному наборі
# карток. Без цього виправлення битої плитки не доїхало б до людей: набір той
# самий, відбиток той самий, файл на диску вже є.
# Версія збірки в відбитку. Піднімається, коли треба ПРИМУСОВО перезібрати
# спрайт усім: 3 — бо збірка від 07.09.2026 лежала без двох плиток
# (26000023:2 Ice Wizard-герой і 26000107:0 Minion Giant), а адреса в неї
# була та сама, що й у повної. Перезаписати її на місці не можна: PNG
# віддається як immutable на рік, і в того, хто вже відкривав застосунок,
# лишився б старий малюнок із новим покажчиком, тобто каша з чужих картинок.
SPRITE_BUILD = 3

# Через скільки пробувати зібрати спрайт наново, якщо чогось бракує.
# Картинки нових карток зʼявляються на CDN із запізненням відносно /cards:
# 07.09.2026 обидві згадані плитки не завантажились, а 12.09 качались уже
# нормально. Без повтору вони не доїхали б ніколи — відбиток збігався, тож
# збірка не запускалась.
SPRITE_RETRY_SEC = 6 * 3600


def card_slug(name):
    """«Elite Barbarians» -> «elite-barbarians»; «P.E.K.K.A» -> «pekka»."""
    out = []
    for ch in (name or "").lower():
        if ch.isalnum():
            out.append(ch)
        elif ch in " _-":
            out.append("-")
        # крапки й апострофи просто зникають: у дзеркала їх немає
    slug = "".join(out)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-")


def fallback_tiles(cards_payload):
    """{"<номер>:<сходинка>": запасна адреса} для еволюційного арту."""
    out = {}
    for c in ((cards_payload or {}).get("items") or []):
        slug = card_slug(c.get("name"))
        if not slug or c.get("id") is None:
            continue
        for _field, level in ART_BY_LEVEL:
            if level:
                out[f"{int(c['id'])}:{level}"] = FALLBACK_ART.format(slug=slug, level=level)
    return out


def catalog_map(cards_payload):
    """{номер: {name, elixirCost, rarity, maxEvolutionLevel}} з відповіді /cards."""
    out = {}
    for c in (cards_payload or {}).get("items") or []:
        try:
            cid = int(c["id"])
        except (KeyError, TypeError, ValueError):
            continue
        out[cid] = {
            "name": c.get("name") or str(cid),
            # У Mirror поля немає — лишаємо None, а не підставляємо нуль:
            # нуль виглядав би як безкоштовна картка й псував середній еліксир.
            "elixirCost": c.get("elixirCost"),
            "rarity": c.get("rarity"),
            "maxEvolutionLevel": int(c.get("maxEvolutionLevel") or 0),
        }
    for s in (cards_payload or {}).get("supportItems") or []:
        try:
            sid = int(s["id"])
        except (KeyError, TypeError, ValueError):
            continue
        out[sid] = {"name": s.get("name") or str(sid), "elixirCost": None,
                    "rarity": "support", "maxEvolutionLevel": 0}
    return out


def champion_ids(cards_payload):
    """Номери чемпіонів. Рідкість, а не окремий список — тому рахуємо самі."""
    return {int(c["id"]) for c in ((cards_payload or {}).get("items") or [])
            if c.get("rarity") == "champion" and c.get("id") is not None}


def support_items(cards_payload):
    """Вежові війська: [{id, name}]. У КВ-боях API їх не віддає — це для вибору."""
    return [{"id": int(s["id"]), "name": s.get("name") or ""}
            for s in ((cards_payload or {}).get("supportItems") or [])
            if s.get("id") is not None]


def tile_list(cards_payload):
    """
    Усі плитки майбутнього спрайта: [("<номер>:<сходинка>", адреса), ...].

    Порядок стабільний (за номером картки), щоб однаковий набір карток давав
    однаковий спрайт — інакше кожна збірка міняла б файл без причини.
    """
    tiles = []
    items = sorted(((cards_payload or {}).get("items") or []),
                   key=lambda x: int(x.get("id") or 0))
    for c in items:
        urls = c.get("iconUrls") or {}
        for field, level in ART_BY_LEVEL:
            url = urls.get(field)
            if url:
                tiles.append((f"{int(c['id'])}:{level}", url))
    for s in sorted(((cards_payload or {}).get("supportItems") or []),
                    key=lambda x: int(x.get("id") or 0)):
        url = (s.get("iconUrls") or {}).get("medium")
        if url:
            tiles.append((f"{int(s['id'])}:0", url))
    return tiles


def fingerprint(cards_payload):
    """
    Короткий відбиток набору карток.

    Рахується з номерів і АДРЕС картинок, а не з кількості: коли гра перемалює
    існуючу картку, кількість не зміниться, а адреса зміниться. Змінився
    відбиток — спрайт треба перезбирати, ні — не чіпати нічого.
    """
    src = [[k, u] for k, u in tile_list(cards_payload)]
    raw = json.dumps([SPRITE_BUILD, src], sort_keys=True,
                     ensure_ascii=False).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def sprite_path(fp, directory=None):
    return os.path.join(directory or CACHE_DIR, f"cards_{fp}.png")


def index_path(fp, directory=None):
    return os.path.join(directory or CACHE_DIR, f"cards_{fp}.json")


def load_index(fp, directory=None):
    """Покажчик уже зібраного спрайта або None. Читає рівно те, що просять."""
    path = index_path(fp, directory)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("index"):
            return data
    except Exception:  # noqa: BLE001 — немає або побите, зберемо наново
        return None
    return None


def _partial_fp(src_fp, missing):
    """
    Адреса НЕПОВНОЇ збірки — окрема від адреси повної.

    Це не косметика. PNG віддається з `immutable` на рік, тобто обіцяє, що за
    цією адресою вміст ніколи не зміниться. Якби неповна збірка займала ту саму
    адресу, що й повна, то повторна збірка (уже з усіма плитками) переписала б
    файл під старим іменем — і в кожного, хто встиг його закешувати, покажчик
    став би новий, а малюнок старий. Кожна картка показувала б чужу картинку.
    """
    tail = hashlib.sha1(json.dumps(sorted(missing)).encode("utf-8")).hexdigest()[:6]
    return f"{src_fp}-{tail}"


def _cached_build(src_fp, directory=None, retry_after_sec=SPRITE_RETRY_SEC):
    """
    Готова збірка для цього набору карток, якщо нею можна користуватись.

    Повна — годиться завжди. Неповну беремо теж (184 плитки краще за нуль), але
    лише поки вона свіжа: далі треба спробувати ще раз, бо картинка могла
    зʼявитись на CDN уже після збірки.
    """
    full = load_index(src_fp, directory)
    if full:
        return full
    directory = directory or CACHE_DIR
    best = None
    try:
        names = [n for n in os.listdir(directory)
                 if n.startswith(f"cards_{src_fp}-") and n.endswith(".json")]
    except OSError:
        names = []
    for n in names:
        path = os.path.join(directory, n)
        try:
            age = time.time() - os.path.getmtime(path)
        except OSError:
            continue
        if retry_after_sec and age > retry_after_sec:
            continue
        data = load_index(n[len("cards_"):-len(".json")], directory)
        if data and (best is None or data.get("tiles", 0) > best.get("tiles", 0)):
            best = data
    return best


def build_sprite(cards_payload, fetch, directory=None, force=False):
    """
    Зшити всі картинки в один PNG. Повертає покажчик або None.

    `fetch(url) -> bytes | None` віддає вміст картинки; окремою функцією, щоб
    модуль не залежав від конкретного HTTP-клієнта й перевірявся без мережі.

    Нічого не робить, якщо спрайт для цього відбитка вже лежить на диску:
    щоденний запуск при незмінному наборі карток коштує один запит до /cards.
    """
    src_fp = fingerprint(cards_payload)
    if not force:
        have = _cached_build(src_fp, directory)
        if have:
            return have

    tiles = tile_list(cards_payload)
    if not tiles:
        logger.error("порожній /cards — спрайт не чіпаю")
        return None

    try:
        from PIL import Image
    except Exception as e:  # noqa: BLE001
        logger.error("немає PIL — спрайт не зібрати: %s", e)
        return None

    rows = (len(tiles) + COLUMNS - 1) // COLUMNS
    sheet = Image.new("RGBA", (COLUMNS * TILE_W, rows * TILE_H), (0, 0, 0, 0))
    index = {}
    missing = []
    placed = 0
    spare = fallback_tiles(cards_payload)
    rescued = []
    for key, url in tiles:
        img = None
        # Офіційна адреса перша, дзеркало — коли вона мовчить або віддає не
        # картинку (404-сторінка теж «завантажилась», тому перевіряємо саме
        # відкриттям). Саме сюди приходить Elite Barbarians.
        for src, mirrored in ((url, False), (spare.get(key), True)):
            if not src:
                continue
            try:
                raw = fetch(src)
            except Exception as e:  # noqa: BLE001
                logger.debug("картинка %s не завантажилась: %s", key, e)
                continue
            if not raw:
                continue
            try:
                img = Image.open(io.BytesIO(raw)).convert("RGBA")
            except Exception as e:  # noqa: BLE001
                logger.debug("картинка %s не відкрилась: %s", key, e)
                continue
            if mirrored:
                rescued.append(key)
            break
        if img is None:
            missing.append(key)
            continue
        img.thumbnail((TILE_W, TILE_H), Image.LANCZOS)
        x = (placed % COLUMNS) * TILE_W
        y = (placed // COLUMNS) * TILE_H
        sheet.paste(img, (x + (TILE_W - img.width) // 2,
                          y + (TILE_H - img.height) // 2), img)
        index[key] = placed
        placed += 1

    if not index:
        logger.error("жодна картинка не завантажилась — спрайт не зберігаю")
        return None
    if rescued:
        logger.info("плиток узято з дзеркала: %s (%s)",
                    len(rescued), ", ".join(rescued[:8]))
    if missing:
        logger.warning("спрайт зібрано без %s плиток: %s",
                       len(missing), ", ".join(missing[:8]))

    directory = directory or CACHE_DIR
    os.makedirs(directory, exist_ok=True)
    # Неповна збірка живе за ВЛАСНОЮ адресою: див. `_partial_fp`.
    fp = src_fp if not missing else _partial_fp(src_fp, missing)
    # Обрізаємо порожній хвіст: пропущені плитки могли лишити цілий ряд ні з чим.
    used_rows = (placed + COLUMNS - 1) // COLUMNS
    if used_rows < rows:
        sheet = sheet.crop((0, 0, COLUMNS * TILE_W, used_rows * TILE_H))
    sheet.save(sprite_path(fp, directory), "PNG", optimize=True)
    info = {"fp": fp, "src_fp": src_fp, "w": TILE_W, "h": TILE_H, "cols": COLUMNS,
            "rows": used_rows, "tiles": placed, "missing": missing,
            "rescued": rescued,
            "file": os.path.basename(sprite_path(fp, directory)), "index": index}
    with open(index_path(fp, directory), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False)
    logger.info("спрайт карток зібрано: %s плиток, відбиток %s%s", placed, fp,
                " (неповний, спробую ще раз пізніше)" if missing else "")
    return info


def prune_old_sprites(keep_fp, directory=None, keep=1):
    """
    Прибрати спрайти попередніх наборів карток.

    Не одразу: у когось відкритий застосунок ще тягне стару картинку, а знімки мети до нічного проходу
    посилаються на попередній набір. Тому лишаємо `keep` попередніх наборів ЦІЛИМИ — з усіма файлами.

    06.10.2026: доти рахувалось «по два файли на набір» (.png і .json), а з появою .webp їх стало три —
    і прибирання видаляло PNG попереднього набору, на який ще посилались знімки. Без PNG сервер не віддає
    й WebP, тож у «Колодах» зникли всі картки. Тепер групуємо за відбитком.
    """
    directory = directory or CACHE_DIR
    try:
        names = [n for n in os.listdir(directory) if n.startswith("cards_") and f"cards_{keep_fp}" not in n]
    except OSError:
        return 0
    newest = {}
    for n in names:
        fp = n[len("cards_"):].split(".", 1)[0]
        try:
            newest[fp] = max(newest.get(fp, 0), os.path.getmtime(os.path.join(directory, n)))
        except OSError:
            pass
    keep_set = set(sorted(newest, key=lambda f: -newest[f])[:keep])
    removed = 0
    for n in names:
        if n[len("cards_"):].split(".", 1)[0] in keep_set:
            continue
        try:
            os.remove(os.path.join(directory, n))
            removed += 1
        except OSError:
            pass
    return removed
