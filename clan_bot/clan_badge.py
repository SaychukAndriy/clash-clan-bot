"""
Емблеми кланів — картинка за `badgeId`, у рамці своєї ліги війни.

Офіційного CDN для емблем у Supercell немає: `cdn.clashroyale.com` не
резолвиться взагалі, `api-assets.clashroyale.com/badges/<id>.png` віддає 404.
Живі два дзеркала RoyaleAPI, і обидва адресують емблему НАЗВОЮ, а не номером —
тому спершу треба перекласти `badgeId` у назву за їхньою ж таблицею.

Через це в `sync_cw._load_badge_image` емблеми не з'являлись у картинках
статистики роками: список адрес там складався з двох мертвих і двох
неправильних. Тепер адреси живуть в одному місці, і перевірити їх можна одним
запуском `tests/check_badge.py`.

## Рамки ліг

У грі ліг чотири — бронза, срібло, золото, легенда, — а дзеркало має лише два
готові малюнки: звичайний і «legendary». Бронзової та срібної рамки в мережі
немає ніде, тож решту робимо самі.

Це можливо, бо рамка в усіх емблем однакова — відрізняється тільки символ
усередині. Її маска (`assets/badge_frame_mask.png`) порахована один раз
порівнянням шести різних емблем: пікселі, однакові в усіх, і є рамкою. Маска
лежить у репозиторії файлом, а не рахується на льоту: так сервер не залежить
ні від мережі, ні від того, які саме емблеми трапились першими.

Далі беремо «legendary»-малюнок (200×200 — єдиний розмір, під який зроблено
маску) і перефарбовуємо КОЛЬОРОВІ пікселі рамки в потрібний відтінок. Темна
обводка лишається темною в усіх ліг, тому сірі пікселі не чіпаємо.

Усе кешується на диску (`cache/badges/`): емблема клану не змінюється місяцями,
а таблиця назв — узагалі рідко. Без диска кожен перезапуск сервісу знову ходив
би в мережу, і кожен збій GitHub був би видимий у застосунку.
"""

import json
import threading
import time
from pathlib import Path

import requests

from .logging_config import module_logger

logger = module_logger(__name__)

CACHE_DIR = Path(__file__).resolve().parent.parent / "cache" / "badges"
NAMES_FILE = CACHE_DIR / "names.json"
FRAME_MASK_FILE = Path(__file__).resolve().parent / "assets" / "badge_frame_mask.png"
NAMES_URL = "https://royaleapi.github.io/cr-api-data/json/alliance_badges.json"

# Порядок має значення: перше дзеркало віддає більший файл (23 КБ проти 21 КБ),
# друге лишається запасним на випадок, коли GitHub Pages недоступні.
IMAGE_URLS = (
    "https://royaleapi.github.io/cr-api-assets/badges/{name}.png",
    "https://cdn.royaleapi.com/static/img/badge/{name}.png",
)

# Фіолетова рамка — єдина готова, і лише на одному дзеркалі.
IMAGE_URLS_LEGENDARY = (
    "https://cdn.royaleapi.com/static/img/badge/legendary/{name}.png",
)

# Ліги Кланової війни та їхня нижня межа у трофеях (екран «Clan War Leagues»).
# Порядок — від найвищої: перша, чия межа пройдена, і є лігою клану.
TIERS = (
    ("legendary", 3000),
    ("gold", 1500),
    ("silver", 600),
    ("bronze", 0),
)
TIER_NAMES = tuple(name for name, _ in TIERS)

# Сяйво фону на вкладках клану — кольором його ліги війни, як рамка емблеми.
# Дві барви, як і в профілі гравця: головна вгорі, друга внизу. «Легенда» —
# фіолетова, бо така в грі рамка legendary.
TIER_GLOW = {
    "bronze": ("#c27a45", "#fabf7c"),
    "silver": ("#a9b4bf", "#6f7f93"),
    "gold": ("#e0a33a", "#fde762"),
    "legendary": ("#9a52c8", "#6d47a1"),
}

# Відтінок, насиченість і яскравість рамки кожної ліги. «legendary» тут немає:
# її малюнок беремо готовим, а не фарбуємо.
#              відтінок°  насиченість  яскравість  добавка до насиченості
TIER_COLORS = {
    "bronze": (22, 0.95, 0.66, 0.0),
    "silver": (205, 0.14, 0.90, 0.03),
    "gold": (42, 1.00, 1.00, 0.0),
}

# Розмір, під який порахована маска рамки. Малюнок іншого розміру нею
# фарбувати не можна — краще віддати звичайну емблему.
FRAME_SIZE = (200, 200)

# Сірі пікселі рамки — це темна обводка, однакова в усіх ліг.
FRAME_MIN_SATURATION = 0.25

# Таблицю назв перечитуємо раз на добу: нові емблеми в грі з'являються з
# оновленнями, а не щогодини.
NAMES_TTL_SEC = 24 * 3600

# Менший файл — це майже напевно сторінка помилки, а не PNG.
MIN_PNG_BYTES = 500

_lock = threading.Lock()
_names = None          # {id: "Flame_01"}
_names_loaded_at = 0.0
_frame_mask = None     # numpy bool 200×200, або False якщо взяти не вдалося


def tier_for(clan_info):
    """Ліга клану за трофеями війни: bronze / silver / gold / legendary."""
    try:
        trophies = int((clan_info or {}).get("clanWarTrophies") or 0)
    except (TypeError, ValueError):
        trophies = 0
    for name, floor in TIERS:
        if trophies >= floor:
            return name
    return "bronze"


def _read_names_file():
    try:
        raw = json.loads(NAMES_FILE.read_text(encoding="utf-8"))
        return {int(k): v for k, v in raw.items()}
    except Exception:  # noqa: BLE001 — немає кешу або він битий: не біда
        return None


def _fetch_names():
    r = requests.get(NAMES_URL, timeout=8)
    if r.status_code != 200:
        raise RuntimeError(f"alliance_badges.json: HTTP {r.status_code}")
    out = {}
    for b in r.json():
        if isinstance(b, dict) and "id" in b and "name" in b:
            out[int(b["id"])] = str(b["name"])
    if not out:
        raise RuntimeError("alliance_badges.json порожній")
    return out


def _names_map():
    """Таблиця badgeId → назва. Мережа, потім диск, потім те, що вже в пам'яті."""
    global _names, _names_loaded_at
    with _lock:
        fresh = _names is not None and time.time() - _names_loaded_at < NAMES_TTL_SEC
        if fresh:
            return _names
        if _names is None:
            from_disk = _read_names_file()
            if from_disk:
                _names = from_disk
                _names_loaded_at = time.time()
                return _names
        try:
            _names = _fetch_names()
            _names_loaded_at = time.time()
            try:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                NAMES_FILE.write_text(
                    json.dumps({str(k): v for k, v in _names.items()}),
                    encoding="utf-8",
                )
            except Exception as e:  # noqa: BLE001
                logger.debug(f"clan_badge: не зберіг таблицю назв: {e}")
        except Exception as e:  # noqa: BLE001
            # Мережа мовчить — краще стара таблиця, ніж жодної: назви емблем,
            # які вже є, від цього не міняються.
            logger.debug(f"clan_badge: таблиця назв недоступна: {e}")
            if _names is None:
                _names = _read_names_file() or {}
        return _names


def badge_name(badge_id):
    """Назва емблеми за номером, або None."""
    try:
        return _names_map().get(int(badge_id))
    except (TypeError, ValueError):
        return None


def _download(urls, name):
    """Перший малюнок, який справді PNG. Порожньо — жодне дзеркало не дало."""
    for pattern in urls:
        url = pattern.format(name=name)
        try:
            r = requests.get(url, timeout=8)
            if r.status_code != 200 or len(r.content or b"") < MIN_PNG_BYTES:
                continue
            # Дзеркала на помилку віддають HTML із кодом 404, але перевірити
            # підпис файлу дешевше, ніж довіряти коду відповіді.
            if not r.content.startswith(b"\x89PNG"):
                continue
            return r.content
        except Exception as e:  # noqa: BLE001
            logger.debug(f"clan_badge: {url}: {e}")
    return None


def _mask():
    """Маска рамки як numpy-масив. False — перефарбувати не вийде."""
    global _frame_mask
    if _frame_mask is not None:
        return _frame_mask
    try:
        import numpy as np
        from PIL import Image

        img = Image.open(FRAME_MASK_FILE).convert("L")
        if img.size != FRAME_SIZE:
            raise RuntimeError(f"маска не того розміру: {img.size}")
        _frame_mask = np.array(img) > 127
    except Exception as e:  # noqa: BLE001
        logger.warning(f"clan_badge: маска рамки недоступна ({e}) — рамки ліг вимкнено")
        _frame_mask = False
    return _frame_mask


def _repaint(png_bytes, tier):
    """Перефарбовує рамку «legendary»-малюнка в колір ліги. None — не вдалося."""
    color = TIER_COLORS.get(tier)
    mask = _mask()
    if not color or mask is False:
        return None
    try:
        import io

        import numpy as np
        from PIL import Image

        img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
        if img.size != FRAME_SIZE:
            return None
        out = np.array(img)
        rgb = out[:, :, :3].astype(np.float32) / 255.0
        mx = rgb.max(axis=2)
        mn = rgb.min(axis=2)
        sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
        sel = mask & (sat > FRAME_MIN_SATURATION)
        if not sel.any():
            return None

        hue_deg, sat_scale, val_scale, sat_floor = color
        s = np.clip(sat[sel] * sat_scale + sat_floor, 0.0, 1.0)
        v = np.clip(mx[sel] * val_scale, 0.0, 1.0)
        # HSV → RGB для ОДНОГО відтінку: сектор і його частка сталі, тож
        # звичайних формул досить і жодних циклів по пікселях не потрібно.
        h6 = (hue_deg % 360) / 60.0
        sector = int(h6) % 6
        frac = h6 - int(h6)
        p, q, t = v * (1 - s), v * (1 - frac * s), v * (1 - (1 - frac) * s)
        channels = {
            0: (v, t, p), 1: (q, v, p), 2: (p, v, t),
            3: (p, q, v), 4: (t, p, v), 5: (v, p, q),
        }[sector]
        for i, ch in enumerate(channels):
            out[:, :, i][sel] = np.clip(ch * 255.0, 0, 255).astype(np.uint8)

        buf = io.BytesIO()
        Image.fromarray(out, "RGBA").save(buf, format="PNG")
        return buf.getvalue()
    except Exception as e:  # noqa: BLE001
        logger.debug(f"clan_badge: не перефарбував рамку в {tier}: {e}")
        return None


def badge_png(badge_id, tier="gold"):
    """
    PNG емблеми за номером у рамці своєї ліги — байти або None.

    Раз завантажене лежить на диску: емблема клану міняється раз на кілька
    місяців, а сторінку застосунку відкривають десятки разів на день. Кожна
    ліга кешується окремим файлом — це різні картинки, і плутати їх не можна.

    Якщо перефарбувати не вдалося (немає PIL, зіпсута маска, дзеркало віддало
    інший розмір) — повертаємо звичайну емблему. Не той відтінок рамки краще,
    ніж порожнє місце в шапці.
    """
    try:
        bid = int(badge_id)
    except (TypeError, ValueError):
        return None
    if tier not in TIER_NAMES:
        tier = "gold"

    cached = CACHE_DIR / f"{bid}_{tier}.png"
    try:
        if cached.is_file() and cached.stat().st_size >= MIN_PNG_BYTES:
            return cached.read_bytes()
    except Exception as e:  # noqa: BLE001
        logger.debug(f"clan_badge: кеш {bid} не читається: {e}")

    name = badge_name(bid)
    if not name:
        return None

    data = _download(IMAGE_URLS_LEGENDARY, name)
    if data and tier != "legendary":
        data = _repaint(data, tier)
    if not data:
        # Фіолетового малюнка немає або фарбування не вдалося — беремо
        # звичайний. Він золотий, тож для золотої ліги це рівно те, що треба.
        data = _download(IMAGE_URLS, name)
    if not data:
        return None

    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(data)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"clan_badge: не зберіг {bid} ({tier}): {e}")
    return data
