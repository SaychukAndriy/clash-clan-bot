"""
«Колоди сьогодні» з тижневого лічильника — коли денний лічильник гри збився.

Знайдено 14.09.2026: Sigtÿr (Clash_UA) зіграв у поточний бойовий день дуель і
бій 1 на 1 (журнал боїв гри), тижневий `decksUsed` їх врахував (14), а
`decksUsedToday` віддавав 0 — і бот тегав людину, яка відіграла. Той самий нуль
показувала й сама гра.

Правило: у перший прохід після того, як ГРА змінила день (`periodIndex`), бот
запам'ятовує тижневий лічильник кожного гравця. Далі «сьогодні з тижня» =
тижневий зараз − запам'ятований. Береться більше з двох: лічильник гри або цей.

Чому це не зарахує вчорашнього. База знімається ПІСЛЯ зміни дня грою, тож усе,
що зіграно до неї, уже сидить у базі. Похибка можлива лише в інший бік: колоди,
зіграні між зміною дня й найближчим проходом (≤2 хв), у різницю не потраплять —
тоді просто лишається лічильник гри, як і було. Так само, якщо бот перезапускався
і вперше побачив день посеред нього.

Модуль чистий: без мережі й бази, щоб перевірятись без бота.
"""
import time

BASE_MAX_AGE_SEC = 26 * 3600      # бойовий день — 24 год; старша база вже не про сьогодні


def day_key(race_data):
    """Ключ бойового дня за годинником гри або None (тренування чи незрозумілі поля)."""
    if not isinstance(race_data, dict):
        return None
    try:
        period = int(race_data.get("periodIndex"))
        section = int(race_data.get("sectionIndex"))
    except (TypeError, ValueError):
        return None
    if period < 0 or period // 7 != section or period % 7 < 3:
        return None
    # Лише periodIndex, без seasonId: той у відповіді гри то є, то немає, і ключ
    # «стрибав» би посеред дня. Між сезонами ті самі номери не збіжуться завдяки
    # віку бази (BASE_MAX_AGE_SEC).
    return f"p{period}"


def update(base, race_data, participants, now=None):
    """
    Оновити базу дня й порахувати «сьогодні з тижня».

    `base` — збережене {key, ts, cum}; `participants` — учасники нашого клану з
    currentriverrace (сирі словники API). Повертає (нова база, {тег: 0–4}).
    """
    now = int(now or time.time())
    key = day_key(race_data)
    if key is None:
        return None, {}
    cum_now = {}
    for p in participants or []:
        # Сирий словник API або вже розібраний учасник (river_race) — обидва.
        if isinstance(p, dict):
            raw_tag, raw_used = p.get("tag"), p.get("decksUsed")
        else:
            raw_tag, raw_used = getattr(p, "tag", None), getattr(p, "decks_used", None)
        tag = str(raw_tag or "").strip().upper().lstrip("#")
        if not tag:
            continue
        try:
            cum_now[tag] = max(0, int(raw_used or 0))
        except (TypeError, ValueError):
            continue
    base = base if isinstance(base, dict) else {}
    fresh = base.get("key") == key and now - int(base.get("ts") or 0) < BASE_MAX_AGE_SEC
    if not fresh:
        # Новий день гри (або бази ще не було) — знімаємо базу саме зараз.
        return {"key": key, "ts": now, "cum": cum_now}, {}
    cum_base = base.get("cum") or {}
    # Хто прийшов у клан уже після зміни дня, бази не має — дописуємо його
    # поточним значенням: те, що він зіграв до приходу, не наше «сьогодні».
    added = {t: v for t, v in cum_now.items() if t not in cum_base}
    if added:
        base = dict(base, cum=dict(cum_base, **added))
        cum_base = base["cum"]
    today = {}
    for tag, v in cum_now.items():
        d = v - int(cum_base.get(tag, v) or 0)
        if d > 0:
            today[tag] = min(4, d)
    return base, today
