"""
Анекдоти Clash Royale для тренувальних днів у профілі.

У тренувальні дні колоди КВ не рахуються, і картка «0/4 сьогодні» лише лякала.
Замість неї профіль каже, що зараз тренування, і показує анекдот. Самі тексти —
у файлі `assets/cr_jokes.json`, щоб доповнювати їх, не чіпаючи коду.

Анекдот один на день і на людину: оновив екран — той самий; завтра — інший.
Інакше кнопка «оновити» перетворилась би на рулетку анекдотів.
"""
import hashlib
import json
from pathlib import Path

JOKES_FILE = Path(__file__).resolve().parent / "assets" / "cr_jokes.json"
_cache = {"mtime": None, "items": []}


def jokes():
    """Список {"uk", "en"} з файла; битий або порожній файл — порожньо."""
    try:
        mtime = JOKES_FILE.stat().st_mtime
    except OSError:
        return []
    if _cache["mtime"] != mtime:
        try:
            raw = json.loads(JOKES_FILE.read_text(encoding="utf-8"))
            items = [j for j in (raw.get("jokes") or [])
                     if isinstance(j, dict) and str(j.get("uk") or "").strip()]
        except (OSError, ValueError, AttributeError):
            items = []
        _cache.update(mtime=mtime, items=items)
    return _cache["items"]


def joke_of_day(lang, day, seed=""):
    """Анекдот на цей день для цієї людини або None."""
    items = jokes()
    if not items:
        return None
    n = int(hashlib.sha1(f"{day}|{seed}".encode("utf-8")).hexdigest(), 16) % len(items)
    item = items[n]
    return item.get("en") if lang == "en" and item.get("en") else item.get("uk")
