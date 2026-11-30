"""
@юзернейм → id через MTProto від імені самого бота (24.11.2026).

Bot API шукати за @юзернеймом не вміє, тож `/link #ТЕГ @нік` давав лише «крихку» прив'язку: без id
не працює ні /all, ні нагадування. Через MTProto бот (тим самим токеном) може викликати
contacts.resolveUsername і отримати id будь-якого публічного юзернейму.

Потрібні TG_API_ID і TG_API_HASH у .env (my.telegram.org → API development tools). Їх немає або
не встановлено telethon — модуль просто вимкнений (`resolve` → None), усе працює як раніше.

Telegram обмежує такі пошуки, тож: стеля DAILY_CAP на добу, кеш і невдалих відповідей,
FloodWait — пауза на скільки скажуть. Масово перебирати всіх так не можна і не треба.
"""
import asyncio
import os
import threading
import time

from .logging_config import module_logger

logger = module_logger(__name__)

DAILY_CAP = 150
NEG_TTL_SEC = 24 * 3600
TIMEOUT_SEC = 15
SESSION = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "tg_resolve")

_lock = threading.Lock()
_state = {"loop": None, "client": None, "day": "", "used": 0, "pause_until": 0.0, "neg": {}, "broken": False}


def _keys():
    try:
        return int(os.environ.get("TG_API_ID") or 0), (os.environ.get("TG_API_HASH") or "").strip()
    except ValueError:
        return 0, ""


def enabled():
    api_id, api_hash = _keys()
    if not api_id or not api_hash or _state["broken"]:
        return False
    try:
        import telethon  # noqa: F401
    except ImportError:
        return False
    return True


def _loop():
    if _state["loop"] is None:
        loop = asyncio.new_event_loop()
        threading.Thread(target=loop.run_forever, name="tg_resolve", daemon=True).start()
        _state["loop"] = loop
    return _state["loop"]


async def _client():
    if _state["client"] is None:
        from telethon import TelegramClient

        from .config_runtime import BOT_TOKEN

        api_id, api_hash = _keys()
        os.makedirs(os.path.dirname(SESSION), exist_ok=True)
        c = TelegramClient(SESSION, api_id, api_hash, receive_updates=False)
        await c.start(bot_token=BOT_TOKEN)
        _state["client"] = c
    return _state["client"]


async def _resolve(uname):
    from telethon.tl.functions.contacts import ResolveUsernameRequest

    c = await _client()
    res = await c(ResolveUsernameRequest(uname))
    for u in getattr(res, "users", None) or []:
        if (getattr(u, "username", "") or "").lower() == uname.lower() or len(res.users) == 1:
            if getattr(u, "bot", False):
                return "bot"
            return int(u.id)
    return None


def resolve(username, now=None):
    """
    id людини за @юзернеймом; None — не знайшли або пошук недоступний; "bot" — це бот.
    Блокує до TIMEOUT_SEC: викликати з обробника команди можна, з циклу по всіх — лише порціями.
    """
    uname = str(username or "").strip().lstrip("@").lower()
    if not uname or not enabled():
        return None
    now = now or time.time()
    with _lock:
        if now < _state["pause_until"]:
            return None
        if uname in _state["neg"] and now - _state["neg"][uname] < NEG_TTL_SEC:
            return None
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        if _state["day"] != day:
            _state["day"], _state["used"] = day, 0
        if _state["used"] >= DAILY_CAP:
            logger.info("tg_resolve: денна стеля %s вичерпана", DAILY_CAP)
            return None
        _state["used"] += 1
        try:
            fut = asyncio.run_coroutine_threadsafe(_resolve(uname), _loop())
            uid = fut.result(TIMEOUT_SEC)
        except Exception as e:  # noqa: BLE001
            name = type(e).__name__
            secs = getattr(e, "seconds", None)
            if secs:
                _state["pause_until"] = now + int(secs) + 5
                logger.warning("tg_resolve: FloodWait %s с", secs)
            elif name in ("UsernameNotOccupiedError", "UsernameInvalidError"):
                _state["neg"][uname] = now
            elif name in ("ApiIdInvalidError", "AccessTokenInvalidError", "AuthKeyError"):
                _state["broken"] = True
                logger.error("tg_resolve: ключі не підходять (%s) — вимкнено до перезапуску", name)
            else:
                logger.info("tg_resolve: @%s: %s %s", uname, name, e)
            return None
        if uid is None:
            _state["neg"][uname] = now
        logger.info("tg_resolve: @%s → %s", uname, uid)
        return uid


def remember(db, username, uid):
    """Знайдений id — у пам'ять бота, як ніби людина написала в чаті."""
    if isinstance(uid, int) and username:
        db.setdefault("users_cache", {})[str(username).strip().lstrip("@").lower()] = uid
