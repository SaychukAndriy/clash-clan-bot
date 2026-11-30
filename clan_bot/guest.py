"""
Гостьовий режим застосунку (етап 2, 15.09.2026).

Людина, якої немає в системі (не прив'язана, клан не підключений), вводить свій
ігровий тег і бачить ПУБЛІЧНІ дані гри: профіль, бої, колекцію, колоди. Те саме
й так видно на RoyaleAPI кожному.

Чому «гостьовий тег» — не прив'язка. Тег публічний: ввести можна будь-чий, і
перевірити за тегом, що акаунт твій, неможливо. Тому він не дає нічого з
кланового: ні нагадувань, ні тегів у чаті, ні причини, ні даних клану. Справжня
прив'язка — як і доти, через сорука (`/link`), або колодою (окремий крок).

- до `MAX_TAGS` акаунтів на людину, перший — «поточний»;
- зберігаємо за людиною в Telegram (`db["guest_tags"][uid]`), не за пристроєм;
  пише бот із черги (`guest_tag_set`), застосунок у базу не пише;
- ліміт на пошук і перегляд: кожен запит — звернення до API гри з НАШИМ
  токеном, тож без ліміту бот став би безкоштовним посередником до гри.
"""
import re
import threading
import time

KEY = "guest_tags"
MAX_TAGS = 3
TAG_RE = re.compile(r"^[0289PYLQGRJCUV]{3,12}$")

LOOKUP_LIMIT = (30, 3600)    # пошуків тегу на людину за годину
PROFILE_LIMIT = (120, 3600)  # відкриттів гостьового профілю за годину (кеш гри 60 с)


def norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def get_tags(db, uid):
    return [t for t in ((db.get(KEY) or {}).get(str(uid)) or []) if TAG_RE.match(t)][:MAX_TAGS]


def apply(db, uid, action, tag="", old=""):
    """
    Змінити список гостьових тегів. (ok, список або причина).

    add — на початок (стає поточним), без повторів, не більше MAX_TAGS;
    remove — прибрати; replace — замінити `old` на `tag` на тому ж місці;
    select — зробити поточним (перенести на початок).
    """
    tag, old = norm(tag), norm(old)
    tags = get_tags(db, uid)
    if action in ("add", "replace", "select") and not TAG_RE.match(tag):
        return False, "невірний тег"
    if action == "add":
        if tag not in tags and len(tags) >= MAX_TAGS:
            return False, f"не більше {MAX_TAGS} акаунтів"
        tags = [tag] + [t for t in tags if t != tag]
    elif action == "select":
        if tag not in tags:
            return False, "такого акаунта в списку немає"
        tags = [tag] + [t for t in tags if t != tag]
    elif action == "remove":
        tags = [t for t in tags if t != tag]
    elif action == "replace":
        if old not in tags:
            return False, "старого акаунта в списку немає"
        tags = [tag if t == old else t for t in tags if t != tag or t == old]
    else:
        return False, "невідома дія"
    store = db.setdefault(KEY, {})
    if tags:
        store[str(uid)] = tags
    else:
        store.pop(str(uid), None)
    return True, tags


def card(profile):
    """Коротка картка акаунта для «Це ти?» — лише публічні поля гри."""
    p = profile or {}
    clan = p.get("clan") or {}
    pol = p.get("currentPathOfLegendSeasonResult") or {}
    return {
        "tag": norm(p.get("tag")),
        "name": p.get("name") or "",
        "cl": p.get("collectionLevel"),
        "trophies": p.get("trophies"),
        "best": p.get("bestTrophies"),
        "clan": clan.get("name") or "",
        "clan_tag": norm(clan.get("tag")),
        "league": pol.get("leagueNumber"),
        "arena": (p.get("arena") or {}).get("name") or "",
    }


class RateLimit:
    """Ковзне вікно на людину, у пам'яті процесу застосунку (він один)."""

    def __init__(self, limit, window):
        self.limit, self.window = limit, window
        self._hits = {}
        self._lock = threading.Lock()

    def allow(self, uid, now=None):
        now = now or time.time()
        with self._lock:
            hits = [t for t in self._hits.get(uid, []) if now - t < self.window]
            if len(hits) >= self.limit:
                self._hits[uid] = hits
                return False
            hits.append(now)
            self._hits[uid] = hits
            if len(self._hits) > 5000:
                for k in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window]:
                    self._hits.pop(k, None)
            return True
