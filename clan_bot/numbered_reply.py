"""
🔢 Номери з таблиці → «Успішність гравців» (06.10.2026).

Сорук відповідає на картинку /season чи /rating або на текст /list числами («22» чи «22 1 43 12») — бот пише
окремим повідомленням рядок на кожного: @username, нік-посилання на RoyaleAPI, аналітика, слава за тиждень і
CL, від найкращої аналітики до найгіршої.

Номери ті самі, що на екрані: команда, надсилаючи таблицю, запам'ятовує теги в ТОМУ Ж порядку
(`remember`, `db["numbered_lists"]`, 7 днів, до 300 повідомлень). Аналітика й «за тиждень» — з порахованого
наперед рейтингу (`archive/rating`, як у /rating і застосунку), CL — з нього ж або з бази.
"""
import html
import re
import time

STORE = "numbered_lists"
KEEP_SEC = 7 * 86400
MAX_KEEP = 300
MAX_PICK = 50
_ONLY_NUMBERS = re.compile(r"^\s*\d{1,3}(?:[\s,;.]+\d{1,3})*[\s,;.]*$")


def _key(chat_id, message_id):
    return f"{chat_id}:{message_id}"


def remember(db, chat_id, messages, clan_tag, tags, now=None, stats=None):
    """
    Запам'ятати номери для надісланих повідомлень (Message або id; None пропускаємо).
    stats — {тег: [аналітика, за тиждень, CL]} саме з цієї таблиці (/rating): числа збігаються з картинкою.
    """
    now = int(now or time.time())
    store = db.setdefault(STORE, {})
    tags = [str(t or "").lstrip("#").upper() for t in tags or [] if t]
    if not tags:
        return False
    added = False
    for m in messages or []:
        mid = getattr(m, "message_id", m)
        if not mid:
            continue
        store[_key(chat_id, mid)] = {"ts": now, "clan": str(clan_tag or "").lstrip("#").upper(), "tags": tags}
        if stats:
            store[_key(chat_id, mid)]["stats"] = stats
        added = True
    for k in [k for k, v in store.items() if now - int((v or {}).get("ts") or 0) > KEEP_SEC]:
        store.pop(k, None)
    if len(store) > MAX_KEEP:
        for k, _v in sorted(store.items(), key=lambda kv: int((kv[1] or {}).get("ts") or 0))[:len(store) - MAX_KEEP]:
            store.pop(k, None)
    return added


def parse_numbers(text):
    """«22 1 43 12» → [22, 1, 43, 12] (без повторів, у тому ж порядку); не лише числа — None."""
    if not text or not _ONLY_NUMBERS.match(text):
        return None
    out = []
    for n in re.findall(r"\d+", text):
        n = int(n)
        if n not in out:
            out.append(n)
    return out[:MAX_PICK]


def lookup(db, chat_id, reply_to_message_id):
    return ((db.get(STORE) or {}).get(_key(chat_id, reply_to_message_id))) or None


def player_rows(db, rec, numbers, rating_rows):
    """[(аналітика, рядок-дані)] для обраних номерів; номер поза списком — пропускаємо."""
    by_tag = {str(r.get("tag") or "").lstrip("#").upper(): r for r in rating_rows or []}
    players = db.get("players") or {}
    out, bad = [], []
    for n in numbers:
        if not 1 <= n <= len(rec["tags"]):
            bad.append(n)
            continue
        tag = rec["tags"][n - 1]
        r = by_tag.get(tag) or {}
        p = players.get(tag) or {}
        weeks = int(r.get("weeks_played") or 0)
        snap = (rec.get("stats") or {}).get(tag)
        per_week = None
        if snap:
            r = {"analytics": snap[0], "level": snap[2]}
            per_week = snap[1]          # «За тижд.» — саме те число, що на картинці /rating
            weeks = 1 if snap[1] is not None else 0
        elif weeks:
            per_week = float(r.get("analytics") or 0) * 16   # слава на колоду × 16 (як у /rating, 20.10.2026)
        out.append({
            "tag": tag,
            "name": p.get("name") or r.get("name") or tag,
            "tg": p.get("tg") or "",
            "analytics": float(r["analytics"]) if r.get("analytics") is not None else None,
            "per_week": float(per_week) if per_week is not None else None,
            "cl": int(r.get("level") or p.get("level") or p.get("cl") or 0) or None,
        })
    out.sort(key=lambda x: -(x["analytics"] if x["analytics"] is not None else -1))
    return out, bad


def message(rows, bad, lang="uk"):
    uk = lang != "en"
    if not rows:
        return None
    head = ("📈 <b>Успішність гравця</b>" if len(rows) == 1 else "📈 <b>Успішність гравців</b>") if uk else \
        ("📈 <b>Player performance</b>" if len(rows) == 1 else "📈 <b>Players' performance</b>")
    lines = [head, ""]
    for i, r in enumerate(rows, 1):
        tg = r["tg"] if str(r["tg"]).startswith("@") or not r["tg"] else "@" + r["tg"]
        name = f"<a href='https://royaleapi.com/player/{r['tag']}'>{html.escape(str(r['name']))}</a>"
        an = f"{r['analytics']:.1f}".removesuffix(".0") if r["analytics"] is not None else "—"   # 150.0 → 150
        bits = [("анал " if uk else "analytics ") + an,
                ("за тижд. " if uk else "per week ") + (f"{r['per_week']:.0f}" if r["per_week"] is not None else "—"),
                f"CL {r['cl']}" if r["cl"] else "CL —"]
        lines.append(f"{i}. " + (f"{html.escape(tg)} " if tg else "") + name + " · " + " · ".join(bits))
    if bad:
        lines.append("")
        lines.append((f"<i>Немає в списку: {', '.join(map(str, bad))}</i>" if uk else
                      f"<i>Not in the list: {', '.join(map(str, bad))}</i>"))
    return "\n".join(lines)


# «67» замість номера (мем «six seven»; попросив користувач 06.10.2026) — жарт замість таблиці.
JOKE_67 = "видали тік ток, ютуб, інстаграм, клеш рояль, знайди роботу і помагай батькам, зумер"


def handle(bot, db, message_obj, is_admin_fn, lang="uk"):
    """True — це була відповідь числами на запам'ятовану таблицю, і ми відповіли."""
    from . import archive_store

    rt = getattr(message_obj, "reply_to_message", None)
    if not rt or not getattr(rt, "from_user", None) or not rt.from_user.is_bot:
        return False
    nums = parse_numbers(getattr(message_obj, "text", None))
    if not nums:
        return False
    rec = lookup(db, message_obj.chat.id, rt.message_id)
    if not rec:
        return False
    if not is_admin_fn(message_obj.from_user.id, message_obj.chat.id):
        return False
    if nums == [67] and len(rec["tags"]) < 67:
        bot.send_message(message_obj.chat.id, JOKE_67, reply_to_message_id=message_obj.message_id,
                         allow_sending_without_reply=True)
        return True
    rows, bad = player_rows(db, rec, nums, (archive_store.rating_for(rec["clan"]) or {}).get("rows"))
    text = message(rows, bad, lang)
    if not text:
        return False
    bot.send_message(message_obj.chat.id, text, parse_mode="HTML", disable_web_page_preview=True,
                     reply_to_message_id=message_obj.message_id, allow_sending_without_reply=True)
    return True
