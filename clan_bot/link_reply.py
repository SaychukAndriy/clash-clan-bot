"""
Прив'язка відповіддю: сорук відповідає «лінк» на повідомлення гравця з тегом (погоджено 17.09.2026).

Доти `/link #ТЕГ` у відповідь уже прив'язував надійно (за id), але: тег треба було переписати
руками, команда мовчки ПЕРЕЗАПИСУВАЛА чужу прив'язку й не перевіряла, що тег зі складу саме цього
клану, а відв'язати міг лише сорук командою з тегом.

Тепер (варіант 3 + підтвердження):
- **«лінк»** (або «link», «прив'язати») — ВСЕ повідомлення, у відповідь на повідомлення гравця, від
  сорука. Тег бот бере з того повідомлення: `#ТЕГ`, голий тег або посилання-запрошення з гри.
  Тег мусить бути в складі клану цього чату.
- **Звичайний випадок** — прив'язує одразу, з кнопкою «↩️ Скасувати» на 10 хв (повертає
  ПОПЕРЕДНІЙ стан, а не просто стирає).
- **Підозрілий** — тег уже прив'язаний до іншої людини, або в людини вже є інший акаунт — чекає
  підтвердження: натиснути «✅ Підтвердити» може сам гравець АБО будь-який сорук клану (зокрема
  той, хто просив: це свідоме «так, заміни» після попередження). Доба, потім заявка згасає.
- **«анлінк»** (або «unlink», «відв'язати») у відповідь — відв'язати людину: один акаунт одразу з
  «↩️ Скасувати», кілька — кнопками, який саме.
- Кожна зміна — рядком у чат соруків (якщо він окремий): помилку видно одразу, а не через тиждень.
- Гравець відв'язує СВІЙ акаунт сам — у застосунку (Профіль), заявка `self_unlink`.
"""
import html
import re
import time
import uuid

from .logging_config import module_logger

logger = module_logger(__name__)

LINK_WORDS = {"лінк", "link", "прив'язати", "привязати", "прив’язати"}
UNLINK_WORDS = {"анлінк", "unlink", "відв'язати", "відвязати", "відв’язати"}
_STRIP = " \t.,!?:;-—–«»\"'()[]"
PENDING = "link_pending"
UNDO_TTL_SEC = 600
CONFIRM_TTL_SEC = 86400


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def word_kind(text):
    """«link» / «unlink» — якщо ВСЕ повідомлення є цим словом, інакше None."""
    w = str(text or "").strip().lower().strip(_STRIP)
    if w in LINK_WORDS:
        return "link"
    if w in UNLINK_WORDS:
        return "unlink"
    return None


def tag_from_text(text):
    """Тег гравця з повідомлення: #ТЕГ, посилання-запрошення (tag=…) або голий тег. None — не знайшли."""
    up = str(text or "").upper()
    m = re.search(r"TAG=(?:%23|#)?([0289PYLQGRJCUV]{3,12})\b", up)
    if m:
        return m.group(1)
    m = re.search(r"#([0289PYLQGRJCUV]{3,12})\b", up)
    if m:
        return m.group(1)
    tokens = re.findall(r"\b[0289PYLQGRJCUV]{6,12}\b", up)
    # Голий тег — лише якщо він один і схожий на тег (є цифра): «PLAYER» чи «GG» тегами не вважаємо.
    tokens = [t for t in tokens if re.search(r"[0289]", t)]
    return tokens[0] if len(tokens) == 1 else None


def roster_tag(db, clan_tag, tag):
    p = (db.get("players") or {}).get(_norm(tag))
    return bool(p) and p.get("in_clan") and _norm(p.get("clan_tag")) == _norm(clan_tag)


def accounts_of(db, uid, clan_tag=None):
    """[(тег, гравець)] прив'язані за id; з `clan_tag` — лише в складі цього клану."""
    out = []
    for tag, p in (db.get("players") or {}).items():
        if not p or str(p.get("telegram_user_id") or "") != str(uid):
            continue
        if clan_tag is not None and not (p.get("in_clan") and _norm(p.get("clan_tag")) == _norm(clan_tag)):
            continue
        out.append((_norm(tag), p))
    return out


def plan_link(db, clan_tag, tag, uid):
    """
    Що робити з «прив'язати `tag` до `uid`». (вид, деталі):
    not_roster — тега немає в складі клану; same — вже прив'язано саме так;
    conflict — прив'язаний до іншої людини ({"old_uid", "old_tg"}); extra — у людини вже є
    інші акаунти ({"others": [теги]}); ok — можна одразу.
    """
    tag = _norm(tag)
    if not roster_tag(db, clan_tag, tag):
        return "not_roster", {}
    p = db["players"][tag]
    old = p.get("telegram_user_id")
    if old and str(old) == str(uid):
        return "same", {}
    if old:
        return "conflict", {"old_uid": int(old), "old_tg": p.get("tg")}
    others = [t for t, _p in accounts_of(db, uid) if t != tag]
    if others:
        return "extra", {"others": others}
    return "ok", {}


def apply_link(db, tag, uid, username=None):
    """Прив'язати. Повертає попередній стан ({"uid", "tg"}) для «Скасувати»."""
    p = db["players"][_norm(tag)]
    prev = {"uid": p.get("telegram_user_id"), "tg": p.get("tg")}
    p["telegram_user_id"] = int(uid)
    if username:
        p["tg"] = f"@{username}"
        db.setdefault("users_cache", {})[str(username).lower()] = int(uid)
    return prev


def apply_unlink(db, tag):
    p = db["players"][_norm(tag)]
    prev = {"uid": p.get("telegram_user_id"), "tg": p.get("tg")}
    p["tg"] = None
    p.pop("telegram_user_id", None)
    return prev


def restore(db, tag, prev):
    p = (db.get("players") or {}).get(_norm(tag))
    if not p:
        return False
    if prev.get("uid"):
        p["telegram_user_id"] = int(prev["uid"])
    else:
        p.pop("telegram_user_id", None)
    p["tg"] = prev.get("tg")
    return True


def pending_put(db, rec, now=None):
    now = int(now or time.time())
    store = db.setdefault(PENDING, {})
    for k in [k for k, v in store.items() if now - int(v.get("ts", 0)) > CONFIRM_TTL_SEC]:
        store.pop(k, None)
    pid = uuid.uuid4().hex[:10]
    store[pid] = dict(rec, ts=now)
    return pid


def pending_get(db, pid, ttl, now=None):
    rec = (db.get(PENDING) or {}).get(str(pid))
    if not rec or int(now or time.time()) - int(rec.get("ts", 0)) > ttl:
        return None
    return rec


def pending_pop(db, pid):
    return (db.get(PENDING) or {}).pop(str(pid), None)


def may_confirm(rec, uid, is_staff):
    """
    Підтвердити/скасувати заявку може сам гравець або будь-який сорук клану.

    Виняток — заявка, яку гравець подав САМ на себе (`self`, 26.09.2026). Там «підтверджує сам
    гравець» означало б, що чужий уже прив'язаний тег можна просто забрати, натиснувши дві кнопки
    поспіль, — і вся перевірка зводиться до нуля. Спірний випадок вирішує лише сорук.
    """
    if rec.get("self"):
        return bool(is_staff)
    return bool(is_staff) or str(uid) == str(rec.get("uid"))


def self_unlink(db, uid, tag):
    """Гравець відв'язує СВІЙ акаунт (застосунок). (ok, попередній стан або причина)."""
    tag = _norm(tag)
    p = (db.get("players") or {}).get(tag)
    if not p or str(p.get("telegram_user_id") or "") != str(uid):
        return False, "це не твій прив'язаний акаунт"
    return True, apply_unlink(db, tag)


def who(uid, username=None, name=None):
    if username:
        return "@" + html.escape(str(username).lstrip("@"))
    return f"<a href='tg://user?id={int(uid)}'>{html.escape(name or str(uid))}</a>"


def player_label(db, tag):
    p = (db.get("players") or {}).get(_norm(tag)) or {}
    return f"<b>{html.escape(p.get('name') or '?')}</b> <code>#{_norm(tag)}</code>"
