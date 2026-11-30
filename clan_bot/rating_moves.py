"""
Рух у рейтингу ▲▼ (12.10.2026, власник: «2 топ»): на скільки місць гравець піднявся чи опустився за тиждень КВ.

Рейтинг (`/rating`, 5 тижнів, лише теперішній склад) змінюється, коли закривається тиждень КВ: найстаріший
тиждень вікна випадає, новий додається. Тому місця запам'ятовуємо ПО ТИЖНЯХ — ключ = найсвіжіший тиждень вікна
(`period_meta.week_metas[0]`: сезон і секція). Останній знімок тижня (рейтинг перераховується щокілька годин)
і є його підсумком; рух = місце в попередньому тижні − місце зараз (додатне — піднявся).

Файли: `archive/rating_hist/<ТЕГ>.json` — не в базі (append-only, як і решта архівів). Перші стрілки — через
тиждень після запуску: тоді з'явиться попередній тиждень для порівняння.
"""
import json
import os
import time

from . import archive_store

DIR = os.path.join(os.path.dirname(archive_store.RATING_DIR), "rating_hist")
KEEP = 10


def week_key(period_meta):
    wm = (period_meta or {}).get("week_metas") or []
    if not wm or not isinstance(wm[0], dict) or wm[0].get("season_id") is None:
        return None
    return f"{wm[0]['season_id']}_{wm[0].get('section_index', 0)}"


def _norm(t):
    return str(t or "").lstrip("#").strip().upper()


def _path(clan_tag):
    return os.path.join(DIR, f"{_norm(clan_tag)}.json")


def load(clan_tag):
    try:
        with open(_path(clan_tag), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(clan_tag, rows, period_meta, now=None):
    """Знімок місць для тижня `period_meta` (перезаписує знімок того ж тижня). True — записано."""
    key = week_key(period_meta)
    if not key or not rows or archive_store.is_read_only():
        return False
    data = load(clan_tag)
    weeks = data.setdefault("weeks", {})
    weeks[key] = {"ts": int(now or time.time()),
                  "places": {_norm(r.get("tag")): i for i, r in enumerate(rows, 1) if r.get("tag")}}
    for old in sorted(weeks, key=lambda k: weeks[k].get("ts", 0))[:-KEEP]:
        weeks.pop(old, None)
    archive_store._write_json(_path(clan_tag), data, DIR, _norm(clan_tag))
    return True


def moves(clan_tag, rows, period_meta, hist=None):
    """
    {тег: зміна місць (int, + — вгору) або None — новенький} проти попереднього тижня; {} — порівнювати нема з чим.
    """
    key = week_key(period_meta)
    weeks = ((hist if hist is not None else load(clan_tag)) or {}).get("weeks") or {}
    older = [k for k in weeks if k != key]
    if not key or not older or not rows:
        return {}
    prev = (weeks[max(older, key=lambda k: weeks[k].get("ts", 0))] or {}).get("places") or {}
    out = {}
    for i, r in enumerate(rows, 1):
        t = _norm(r.get("tag"))
        out[t] = (int(prev[t]) - i) if t in prev else None
    return out


def label(move):
    """«▲3» / «▼2» / «=» / «нов.»"""
    if move is None:
        return "нов."
    if move > 0:
        return f"▲{move}"
    if move < 0:
        return f"▼{-move}"
    return "="


def attach(clan_tag, rows, period_meta):
    """Дописати кожному рядку `move` (як у moves); нічого не дописує, якщо порівнювати нема з чим."""
    m = moves(clan_tag, rows, period_meta)
    if m:
        for r in rows:
            r["move"] = m.get(_norm(r.get("tag")))
    return rows
