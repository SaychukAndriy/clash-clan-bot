"""
Журнал збоїв: останні помилки бота — під рукою, без доступу до сервера.

Навіщо. Досі єдиним способом дізнатись, що зламалось, було зайти на сервер і
читати logs/bot.log. Власник бачив у панелі лише «останній збій: 18 хв тому,
http_404» — тобто що щось сталося, але не що саме.

Чому читаємо файл, а не тримаємо помилки в пам'яті. Бот і Mini App — різні
процеси. Кільце в пам'яті бота застосунок побачити не може, а два різні джерела
(своє в кожного) розійшлися б назавжди. Файл спільний, уже пишеться, переживає
перезапуск і зберігає тиждень історії — цього досить.

Однакові записи згортаємо в один із лічильником: битий клан, який опитується
щоп'ять хвилин, інакше витіснив би з виду все інше.
"""

import os
import re
import time

LOG_PATH = os.path.join("logs", "bot.log")

# Формат рядка задано в logging_config: час - РІВЕНЬ - логер - текст.
# Рядок, що під нього не підходить, — продовження попереднього (трасування).
_LINE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+"
    r" - (?P<level>[A-Z]+)"
    r" - (?P<logger>[\w.]+)"
    r" - (?P<msg>.*)$"
)

LEVELS = ("WARNING", "ERROR", "CRITICAL")

# Скільки рядків файлу читати з кінця. Доба роботи бота — це тисячі рядків, але
# збої нас цікавлять свіжі, а читати мегабайти на кожне відкриття панелі дарма.
DEFAULT_TAIL_LINES = 4000

# Скільки лишати від трасування: перших рядків досить, щоб зрозуміти, де впало.
MAX_TRACE_LINES = 12


def _parse_ts(text):
    try:
        return int(time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S")))
    except (ValueError, OverflowError):
        return 0


def _tail(path, lines):
    """Останні N рядків файлу, не читаючи його цілком."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return []
    # ~200 байт на рядок з добрячим запасом; для наших логів вистачає з першого разу.
    chunk = min(size, max(64 * 1024, lines * 300))
    try:
        with open(path, "rb") as f:
            f.seek(size - chunk)
            data = f.read()
    except OSError:
        return []
    text = data.decode("utf-8", errors="replace")
    if chunk < size:
        # Перший рядок майже напевно обірваний посередині.
        text = text.split("\n", 1)[-1]
    return text.splitlines()[-lines:]


def recent_errors(limit=50, level=None, tail_lines=DEFAULT_TAIL_LINES):
    """
    Збої з хвоста лога — найсвіжіші першими, однакові згорнуті.

    level: 'ERROR', щоб лишити тільки помилки; None — усе від WARNING і вище.
    """
    groups = {}
    current = None
    # Час у лозі — до секунди, а за секунду збоїв буває десяток. Тому порядок
    # у файлі теж запам'ятовуємо: без нього «найсвіжіше зверху» стає лотереєю.
    for order, raw in enumerate(_tail(LOG_PATH, tail_lines)):
        m = _LINE.match(raw)
        if not m:
            # Продовження попереднього запису — трасування.
            if current is not None and raw.strip():
                if len(current["trace"]) < MAX_TRACE_LINES:
                    current["trace"].append(raw.rstrip())
            continue
        lvl = m.group("level")
        if lvl not in LEVELS or (level and lvl != level):
            current = None
            continue
        msg = m.group("msg")
        ts = _parse_ts(m.group("ts"))
        key = (lvl, msg)
        rec = groups.get(key)
        if rec is None:
            rec = {
                "level": lvl,
                "logger": m.group("logger"),
                "message": msg,
                "trace": [],
                "count": 0,
                "first_ts": ts,
                "last_ts": ts,
                "order": order,
            }
            groups[key] = rec
        rec["count"] += 1
        rec["last_ts"] = max(rec["last_ts"], ts)
        rec["first_ts"] = min(rec["first_ts"] or ts, ts)
        rec["order"] = order
        current = rec

    rows = sorted(groups.values(), key=lambda r: (r["last_ts"], r["order"]), reverse=True)
    for r in rows:
        r["trace"] = "\n".join(r["trace"])
    return rows[:limit]


def error_counts(tail_lines=DEFAULT_TAIL_LINES):
    """Короткий підсумок для панелі."""
    rows = recent_errors(limit=10_000, tail_lines=tail_lines)
    return {
        "unique": len(rows),
        "total": sum(r["count"] for r in rows),
        "error": sum(1 for r in rows if r["level"] in ("ERROR", "CRITICAL")),
        "warning": sum(1 for r in rows if r["level"] == "WARNING"),
        "last_ts": max((r["last_ts"] for r in rows), default=0),
    }


def format_report(limit=80, log_tail_lines=400):
    """
    Текст для вивантаження файлом: згорнутий список збоїв плюс хвіст логів.

    Одне без другого неповне: список каже, що саме ламається і як часто, а хвіст
    показує, що відбувалось довкола.
    """
    counts = error_counts()
    lines = [
        "# Збої бота",
        f"# зібрано: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        f"Різних збоїв: {counts['unique']}, разом спрацювань: {counts['total']} "
        f"(помилок {counts['error']}, попереджень {counts['warning']})",
        "",
    ]
    for i, e in enumerate(recent_errors(limit), 1):
        when = time.strftime("%d.%m %H:%M", time.localtime(e["last_ts"]))
        again = f" ×{e['count']}" if e["count"] > 1 else ""
        lines.append(f"{i}. [{e['level']}] {when}{again} — {e['logger']}")
        lines.append(f"   {e['message']}")
        if e["trace"]:
            lines.extend("   " + t for t in e["trace"].splitlines())
        lines.append("")

    lines += ["", f"# Хвіст {LOG_PATH} ({log_tail_lines} рядків)", ""]
    tail = _tail(LOG_PATH, log_tail_lines)
    lines.extend(tail or [f"(файл логів порожній або недоступний: {LOG_PATH})"])
    return "\n".join(lines)
