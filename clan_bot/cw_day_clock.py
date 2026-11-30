"""
Час кінця бойового дня — сам, за спостереженням гри (08.10.2026, рішення власника: «для кожного клану»).

Чому. Від `cw_day_end` клану залежать нагадування й «лишилось N хв», пінг останнім, попередній знімок колод,
рядок «Уже завтра о HH:MM» у плані на війну й час підсумку тижня. Гра ж закриває день у кожного клану
по-своєму (12:30, 12:42, 12:53…), момент гуляє на кілька хвилин, а з новим сезоном може зсунутись на 20+.
Вручну за цим не встежити: на 08.10.2026 у трьох кланах час не був заданий зовсім, у двох стояв пізніший
за справжній — «лишилось 5 хв» приходило, коли день уже закрився.

Як. Бот і так раз на кілька хвилин читає поточну гонку; в ній `periodIndex` — номер дня сезону, і він
міняється рівно тоді, коли гра перемикає день (щодня, і в тренувальні дні теж). Запам'ятовуємо останній такт
зі старим номером і перший з новим: справжня зміна — між ними. Беремо ранню межу («from»): нагадування
краще на хвилину-дві раніше, ніж запізно. Якщо між тактами минуло більше MAX_GAP_SEC (перезапуск, збій
API) — момент невідомий, не записуємо.

Ставимо найраніший із USE_LAST останніх перемикань: день гуляє на кілька хвилин, і «найраніший» означає, що
нагадування не запізниться. Зсув на новий сезон підхоплюється за 1 день (якщо раніше) або за USE_LAST днів
(якщо пізніше). Пропуски й аналітика від цього не залежать — вони йдуть за лічильником гри (cw_real_day).

Вимкнути можна перемикачем `cw_day_end_auto` (Налаштування / `/set_cw_day_end ГГ:ХХ`) — тоді діє ручний час.
"""
import time
from datetime import datetime, timezone

STORE = "cw_day_clock"
KEEP = 14
USE_LAST = 3
MIN_SWITCHES = 2          # одне перемикання може бути випадковим — чекаємо хоча б двох
MAX_GAP_SEC = 6 * 60
SETTING = "cw_day_end_auto"


def tick(db, clan_norm, race_data, now=None):
    """
    Один такт синхронізації. Повертає {"from", "to"} (unix), якщо саме зараз побачили зміну дня, інакше None.
    Номер дня рухається лише вперед; відкат на 1 (застаріла відповідь API) ігноруємо, щоб не записати
    «зміну» двічі. Новий сезон — лічильник падає до 0–3 після великого числа.
    """
    now = int(now or time.time())
    try:
        pi = int((race_data or {}).get("periodIndex"))
    except (TypeError, ValueError):
        return None
    st = db.setdefault(STORE, {}).setdefault(clan_norm, {})
    last_pi, last_ts = st.get("pi"), st.get("ts")
    if last_pi is None or last_ts is None:
        st["pi"], st["ts"] = pi, now
        return None
    last_pi, last_ts = int(last_pi), int(last_ts)
    if pi == last_pi:
        st["ts"] = now
        return None
    new_season = pi < last_pi and pi <= 3 and last_pi >= 10
    if pi < last_pi and not new_season:
        return None                                   # застаріла відповідь — нічого не міняємо
    st["pi"], st["ts"] = pi, now
    if not (pi == last_pi + 1 or new_season) or now - last_ts > MAX_GAP_SEC:
        return None                                   # пропустили день або довго не дивились — момент невідомий
    sw = {"from": last_ts, "to": now}
    hist = st.setdefault("switches", [])
    hist.append(sw)
    del hist[:-KEEP]
    return sw


def recent_times(db, clan_norm, tz, n=USE_LAST):
    """Останні `n` перемикань у часі клану «ГГ:ХХ», найсвіжіші першими (за ранньою межею)."""
    hist = ((db.get(STORE) or {}).get(clan_norm) or {}).get("switches") or []
    out = []
    for sw in reversed(hist[-n:]):
        local = datetime.fromtimestamp(int(sw["from"]), tz=timezone.utc).astimezone(tz)
        out.append(f"{local.hour:02d}:{local.minute:02d}")
    return out


def suggest(db, clan_norm, tz):
    """Найраніший із останніх USE_LAST перемикань або None, поки їх менше за MIN_SWITCHES."""
    times = recent_times(db, clan_norm, tz)
    if len(times) < MIN_SWITCHES:
        return None
    return min(times, key=lambda s: int(s[:2]) * 60 + int(s[3:]))


def apply(db, clan_norm, conf, tz):
    """Поставити клану час із спостережень, якщо автоматичний режим не вимкнено. Повертає (було, стало) або None."""
    from .clan_api import setting_enabled

    if not conf or not setting_enabled(conf, SETTING):
        return None
    new = suggest(db, clan_norm, tz)
    old = conf.get("cw_day_end")
    if not new or new == old:
        return None
    conf["cw_day_end"] = new
    return old, new
