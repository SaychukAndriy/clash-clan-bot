"""
🆕 «Що нового в боті» для соруків (24.11.2026, власник: «щоб адмінам приходило, що вийшло в патчі, поради,
виправлення»).

Джерело одне — те, що вже пишемо для каналу: `news/*.json` (новинки й «💡 Фішки тижня») плюс
`news/staff/*.json` — лише для соруків: виправлення, які гравцям у каналі не цікаві. Нічого другий раз не пишемо.

Куди:
- щонеділі 19:00 за часом клану — одне повідомлення в ОКРЕМИЙ чат соруків клану (немає окремого — не шлемо:
  в основному чаті це шум для гравців). Перемикач клану `staff_news_post`, типово увімкнений;
- картка «🆕 Що нового» вгорі Налаштувань застосунку для соруків — той самий тиждень (`week_payload`), поки
  людина її не закриє.

Тиждень — 7 днів до моменту поста. Новина належить дню з `after` або, якщо його немає, з дати в імені файлу.
Тиждень без новин — поста немає.
"""
import json
import re
import threading
from datetime import datetime, timedelta, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

SETTING = "staff_news_post"
FIRED = "staff_news_fired"
POST_WEEKDAY = 6          # неділя
POST_HOUR = 19
POST_WINDOW_MIN = 60
WINDOW_DAYS = 7
BODY_MAX = 230
CHANNEL_URL = "https://t.me/crclanhelper_news"


def _staff_dir():
    from .news_channel import NEWS_DIR

    return NEWS_DIR / "staff"


def _when(name, item):
    """Коли новина вийшла (aware, Київ) — з `after` або з дати на початку імені файлу."""
    from zoneinfo import ZoneInfo

    from .news_channel import news_at

    at = news_at(item)
    if at:
        return at
    m = re.match(r"(\d{4}-\d{2}-\d{2})", name)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d").replace(hour=12, tzinfo=ZoneInfo("Europe/Kyiv"))
    except ValueError:
        return None


def _plain(html_text):
    return re.sub(r"<[^>]+>", "", html_text or "").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _title_body(text):
    """(заголовок без «🆕» і «· N з M», перший абзац після нього — коротко)."""
    parts = [p.strip() for p in _plain(text).split("\n\n") if p.strip()]
    if not parts:
        return "", ""
    title = re.sub(r"\s*·\s*\d+\s*з\s*\d+\s*$", "", parts[0].split("\n")[0]).strip()
    title = re.sub(r"^🆕\s*", "", title)
    body = " ".join(p.replace("\n", " ") for p in parts[1:2]).strip()
    if len(body) > BODY_MAX:
        body = body[:BODY_MAX].rsplit(" ", 1)[0].rstrip(",.;:—") + "…"
    return title, body


def _load_dir(path):
    out = []
    for f in sorted(path.glob("*.json")) if path.is_dir() else []:
        try:
            item = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(item, dict) and item.get("text"):
            out.append((f.stem, item))
    return out


def week_items(now=None):
    """
    {"news": [...], "tips": [...], "fixes": [...], "from": date, "to": date} за 7 днів до `now`.
    news/tips — {"title", "body"}; fixes — рядки.
    """
    from .news_channel import news_items

    now = now or datetime.now(timezone.utc)
    start = now - timedelta(days=WINDOW_DAYS)
    news, tips, fixes = [], [], []
    for name, item in news_items():
        at = _when(name, item)
        if not at or not (start < at <= now):
            continue
        title, body = _title_body(item["text"])
        if item.get("staff"):            # коротко для соруків — без «раніше було так» із поста для гравців
            body = _plain(str(item["staff"]))
        if not title:
            continue
        (tips if "фішка" in str(item.get("tags") or "") else news).append({"title": title, "body": body})
    for name, item in _load_dir(_staff_dir()):
        at = _when(name, item)
        if not at or not (start < at <= now):
            continue
        fixes += [ln.strip(" •-") for ln in _plain(item["text"]).split("\n") if ln.strip(" •-")]
    return {"news": news, "tips": tips, "fixes": fixes, "from": start, "to": now}


def has_items(week):
    return bool(week["news"] or week["tips"] or week["fixes"])


def message_html(week):
    """Текст повідомлення в чат соруків (HTML, ≤ 4096)."""
    import html

    def e(x):
        return html.escape(x, quote=False)
    out = [f"🆕 <b>Що нового в боті</b> · {week['from']:%d.%m}–{week['to']:%d.%m}"]
    if week["news"]:
        out.append("")
        for it in week["news"]:
            out.append(f"• <b>{e(it['title'])}</b>" + (f"\n{e(it['body'])}" if it["body"] else ""))
    if week["tips"]:
        out.append("")
        out.append("💡 <b>Порада тижня</b>")
        for it in week["tips"]:
            out.append(f"• <b>{e(it['title'])}</b>" + (f" — {e(it['body'])}" if it["body"] else ""))
    if week["fixes"]:
        out.append("")
        out.append("🛠 <b>Виправлено</b>")
        out += [f"• {e(x)}" for x in week["fixes"]]
    out.append("")
    out.append("<i>Докладно — у каналі новин і гайді. Вимкнути — Налаштування → «Що нового для соруків».</i>")
    text = "\n".join(out)
    return text if len(text) <= 4000 else text[:3990].rsplit("\n", 1)[0] + "\n…"


def keyboard(bot_username):
    from telebot import types

    kb = types.InlineKeyboardMarkup()
    row = []
    if bot_username:
        row.append(types.InlineKeyboardButton("📖 Гайд", url=f"https://t.me/{bot_username}?startapp=g_guide_intro"))
    row.append(types.InlineKeyboardButton("📢 Канал", url=CHANNEL_URL))
    kb.row(*row)
    return kb


def week_payload(now=None):
    """Для картки в застосунку: None — тиждень без новин."""
    week = week_items(now)
    if not has_items(week):
        return None
    return {"id": f"{week['to']:%Y-%m-%d}", "period": f"{week['from']:%d.%m}–{week['to']:%d.%m}",
            "news": week["news"], "tips": week["tips"], "fixes": week["fixes"]}


# --- розклад -------------------------------------------------------------------------------------------

def due_clans(db, now_utc, tz_fn):
    from .clan_api import setting_enabled
    from .weekly_misses_post import staff_chat

    fired = db.get(FIRED) or {}
    out = []
    for ctag, conf in (db.get("clans") or {}).items():
        if not conf or conf.get("paused") or not setting_enabled(conf, SETTING) or not staff_chat(conf):
            continue
        local = now_utc.astimezone(tz_fn(conf.get("timezone") or "Europe/Kyiv"))
        mins = local.hour * 60 + local.minute
        if local.weekday() != POST_WEEKDAY or not (POST_HOUR * 60 <= mins < POST_HOUR * 60 + POST_WINDOW_MIN):
            continue
        key = f"{ctag}|{local.date().isoformat()}"
        if key not in fired:
            out.append((ctag, conf, key))
    return out


def run_due(bot, db, save_db, now_utc=None, tz_fn=None, background=True):
    """Для планувальника. Позначка — ДО надсилання; тиждень без новин — позначка є, поста немає."""
    from .logging_config import _get_timezone
    from .weekly_misses_post import staff_chat

    now_utc = now_utc or datetime.now(timezone.utc)
    due = due_clans(db, now_utc, tz_fn or _get_timezone)
    if not due:
        return 0
    fired = db.setdefault(FIRED, {})
    cutoff = (now_utc - timedelta(days=30)).date().isoformat()
    for k in [k for k in fired if k.split("|")[-1] < cutoff]:
        fired.pop(k, None)
    for _t, _c, key in due:
        fired[key] = True
    save_db(db)
    week = week_items(now_utc)
    if not has_items(week):
        logger.info("staff_news: тиждень без новин — поста немає")
        return 0
    text = message_html(week)

    def _work():
        from .handlers_commands import _bot_username

        kb = keyboard(_bot_username())
        for ctag, conf, _key in due:
            try:
                bot.send_message(int(staff_chat(conf)), text, parse_mode="HTML", reply_markup=kb,
                                 disable_web_page_preview=True)
                logger.info("staff_news: «Що нового» → клан %s", ctag)
            except Exception as e:  # noqa: BLE001
                logger.warning("staff_news: клан %s: %s", ctag, e)

    if background:
        threading.Thread(target=_work, name="staff_news", daemon=True).start()
    else:
        _work()
    return len(due)
