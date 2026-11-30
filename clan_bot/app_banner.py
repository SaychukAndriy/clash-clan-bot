"""
Банер угорі застосунку — оголошення власника для всіх, хто відкриває застосунок.

Навіщо окремо від розсилок: «бот не працюватиме з 10:00 до 11:00» не варте
повідомлення кожному в приват чи в чат клану. Банер нікого не турбує, але
бачить його кожен, хто зайде, — і сам зникає після терміну.

Задає лише власник бота (панель власника, `_owner_ctx`). Зберігається в базі
(`db["app_banner"]`), пише бот — заявкою з черги, як і все з застосунку.

Мови: два тексти, українською й англійською (необов'язково). Автоперекладу
немає свідомо: оголошення рідкісні, а зовнішній перекладач — ключ, гроші й
криві назви карток. Людина з англійською бачить англійський текст, якщо він є,
інакше український.
"""
import time
import uuid

TEXT_MAX = 300
MAX_DURATION_SEC = 14 * 24 * 3600
LEVELS = ("info", "warn")


def validate(payload, now=None):
    """
    (запис, None) або (None, причина відмови).

    Та сама перевірка і в застосунку (щоб одразу сказати людині), і в черзі
    (останнє слово за тим, хто застосовує).
    """
    now = int(now or time.time())
    p = payload if isinstance(payload, dict) else {}
    text_uk = str(p.get("text_uk") or "").strip()
    text_en = str(p.get("text_en") or "").strip()
    if not text_uk:
        return None, "порожній текст"
    if len(text_uk) > TEXT_MAX or len(text_en) > TEXT_MAX:
        return None, f"текст довший за {TEXT_MAX} символів"
    try:
        until = int(p.get("until_ts") or 0)
    except (TypeError, ValueError):
        return None, "невірний термін"
    if until <= now:
        return None, "термін уже минув"
    if until - now > MAX_DURATION_SEC:
        return None, "термін довший за 14 днів"
    level = p.get("level") if p.get("level") in LEVELS else "info"
    return {
        "id": str(p.get("id") or uuid.uuid4().hex[:12]),
        "text_uk": text_uk,
        "text_en": text_en,
        "until_ts": until,
        "level": level,
        "ts": now,
    }, None


def active(record, now=None):
    """Банер, який зараз треба показувати, або None."""
    now = int(now or time.time())
    if not isinstance(record, dict) or not record.get("text_uk"):
        return None
    try:
        if int(record.get("until_ts") or 0) <= now:
            return None
    except (TypeError, ValueError):
        return None
    return {k: record.get(k) for k in ("id", "text_uk", "text_en", "until_ts", "level")}
