"""
Причини пропуску КВ (/причина, /reason) — зберігання у БД з TTL (1–5 днів на вибір гравця).
"""

import html
import math
import re
import time
from datetime import datetime, timezone

from telebot import types
from telebot.util import extract_command

from .clan_api import normalize_tag
from .templates_db import db, save_db
from .i18n import tr

CW_EXCUSE_LEGACY_TTL_SEC = 14 * 24 * 3600
CW_EXCUSE_MAX_LEN = 500
CW_EXCUSE_MIN_LEN = 3  # текст причини довільний, обмежена лише довжина
CW_EXCUSE_DAYS_MIN = 1
CW_EXCUSE_DAYS_MAX = 5
CW_EXCUSE_PENDING_TTL_SEC = 3600

PRICHINA_COMMANDS = ("/причина", "/reason", "/prichina")
PRICHINA_COMMAND_NAMES = tuple(cmd.lstrip("/") for cmd in PRICHINA_COMMANDS)
CW_EXCUSE_DAYS_CALLBACK_RE = re.compile(r"^cw_excuse_d_(\d+)_(.+)$")


def is_prichina_command_message(message):
    """True для /причина, /reason, /prichina (з або без @BotName)."""
    text = (getattr(message, "text", None) or "").strip()
    if not text:
        return False
    cmd = extract_command(text)
    return bool(cmd and cmd.lower() in PRICHINA_COMMAND_NAMES)


def excuse_ttl_sec(rec):
    """TTL запису: ttl_days (1–5) або 14 днів для старих записів без поля."""
    if not rec:
        return CW_EXCUSE_LEGACY_TTL_SEC
    days = rec.get("ttl_days")
    if days is None:
        return CW_EXCUSE_LEGACY_TTL_SEC
    try:
        d = int(days)
    except (TypeError, ValueError):
        return CW_EXCUSE_LEGACY_TTL_SEC
    if CW_EXCUSE_DAYS_MIN <= d <= CW_EXCUSE_DAYS_MAX:
        return d * 24 * 3600
    return CW_EXCUSE_LEGACY_TTL_SEC


def format_excuse_days_label(days, lang="uk"):
    d = int(days)
    if lang == "en":
        return f"{d} day" if d == 1 else f"{d} days"
    if d == 1:
        return "1 день"
    if 2 <= d <= 4:
        return f"{d} дні"
    return f"{d} днів"


def cw_excuse_days_remaining(rec, now_ts=None):
    """Скільки днів залишилось до закінчення причини (округлення вгору)."""
    if not rec:
        return None
    now_ts = float(now_ts if now_ts is not None else time.time())
    ts = int(rec.get("ts") or 0)
    expires = ts + excuse_ttl_sec(rec)
    remaining_sec = expires - now_ts
    if remaining_sec <= 0:
        return 0

    return max(1, int(math.ceil(remaining_sec / 86400.0)))


def format_excuse_remaining_days_label(rec, lang="uk"):
    """Суфікс «ще N днів/год/хв» для списку штрафників."""
    if not rec:
        return ""
    now_ts = time.time()
    ts = int(rec.get("ts") or 0)
    remaining_sec = ts + excuse_ttl_sec(rec) - now_ts
    if remaining_sec <= 0:
        return ""

    days = int(remaining_sec // 86400)
    hours = int((remaining_sec % 86400) // 3600)
    mins = int((remaining_sec % 3600) // 60)

    if lang == "en":
        if days >= 1:
            d = f"{days} day" if days == 1 else f"{days} days"
            extra = f" {hours}h" if hours else ""
            return f" · ⏳ {d}{extra} left"
        if hours >= 1:
            return f" · ⏳ {hours}h left"
        return f" · ⏳ {max(1, mins)}m left"

    if days >= 1:
        if days == 1:
            base = "ще 1 день"
        elif 2 <= days <= 4:
            base = f"ще {days} дні"
        else:
            base = f"ще {days} днів"
        if hours > 0:
            base += f" {hours} год"
        return f" · ⏳ {base}"
    if hours >= 1:
        return f" · ⏳ ще {hours} год"
    return f" · ⏳ ще {max(1, mins)} хв"


def _purge_expired_pending(now_ts=None):
    now_ts = int(now_ts or time.time())
    pending = db.get("cw_excuse_pending") or {}
    if not pending:
        return False
    expired = [
        uid
        for uid, rec in pending.items()
        if now_ts - int((rec or {}).get("ts") or 0) > CW_EXCUSE_PENDING_TTL_SEC
    ]
    if not expired:
        return False
    for uid in expired:
        pending.pop(uid, None)
    db["cw_excuse_pending"] = pending
    save_db(db)
    return True


def purge_expired_cw_excuses(now_ts=None):
    now_ts = int(now_ts or time.time())
    excuses = db.get("cw_excuses") or {}
    if not excuses:
        return False
    expired = [
        tag
        for tag, rec in excuses.items()
        if now_ts - int((rec or {}).get("ts") or 0) > excuse_ttl_sec(rec)
    ]
    if not expired:
        return False
    for tag in expired:
        excuses.pop(tag, None)
    db["cw_excuses"] = excuses
    save_db(db)
    return True


def find_linked_players_for_user(user):
    """
    Усі ігрові акаунти людини в складі кланів бота: [(tag, player_dict), …].

    Спершу за `telegram_user_id`. За @юзернеймом — лише якщо за id не знайшлось
    жодного: нік людина міняє, а звільнений Telegram віддає комусь іншому, тож
    змішувати «точно мій» і «схоже на мій» в одному списку не можна.

    Акаунтів буває кілька (12 людей зі 213, заміряно 13.09.2026). Поки брався
    лише перший, `/причина` в приваті мовчки лягала на нього — навіть коли
    боргував другий, а кнопки днів відмовляли другому «це не твій профіль».
    """
    if not user:
        return []
    uid = user.id
    uname = (getattr(user, "username", None) or "").strip().lstrip("@").lower()
    by_id, by_name = [], []
    for tag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan"):
            continue
        if p.get("telegram_user_id") == uid:
            by_id.append((tag, p))
            continue
        tg_raw = p.get("tg")
        if uname and tg_raw and str(tg_raw).strip().lstrip("@").lower() == uname:
            by_name.append((tag, p))
    return by_id or by_name


def find_linked_player_for_user(user):
    """
    Перший прив'язаний акаунт людини: (tag, player_dict) або (None, None).

    Для рішення «котрий із них» не годиться — див. `find_linked_players_for_user`
    і `user_owns_player`.
    """
    found = find_linked_players_for_user(user)
    return found[0] if found else (None, None)


def user_owns_player(user, player_tag):
    """Чи цей ігровий акаунт — один із прив'язаних до людини."""
    tag = normalize_tag(player_tag or "")
    return bool(tag) and any(normalize_tag(t) == tag for t, _p in find_linked_players_for_user(user))


def build_cw_excuse_account_markup(accounts, lang="uk", used_today=None):
    """
    Кнопки «для якого акаунта причина». На кнопці — нік і колоди сьогодні,
    якщо вони відомі: людина одразу бачить, котрий із акаунтів боргує.
    """
    used_today = used_today or {}
    markup = types.InlineKeyboardMarkup()
    for tag, p in accounts:
        norm = normalize_tag(tag)
        label = str(p.get("name") or norm)
        if norm in used_today:
            label += f" · {used_today[norm]}/4"
        markup.row(types.InlineKeyboardButton(label[:60], callback_data=f"cw_excuse_acc_{norm}"))
    markup.row(types.InlineKeyboardButton(
        tr(lang, "✖️ Скасувати", "✖️ Cancel"), callback_data="cw_excuse_acc_"))
    return markup


def parse_prichina_args(message_text):
    text = (message_text or "").strip()
    cmd = extract_command(text)
    if not cmd or cmd.lower() not in PRICHINA_COMMAND_NAMES:
        return ""
    parts = text.split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


PRICHINA_TAG_PREFIX_RE = re.compile(r"^#([A-Za-z0-9]+)\s*(.*)$", re.DOTALL)


def parse_prichina_tag_and_reason(trailing_text):
    """
    Адмінський сценарій "/причина #TAG текст": якщо текст після команди починається
    з #TAG — повертає (TAG, решта_тексту); інакше (None, весь_текст).
    """
    text = (trailing_text or "").strip()
    m = PRICHINA_TAG_PREFIX_RE.match(text)
    if not m:
        return None, text
    return normalize_tag(m.group(1)), m.group(2).strip()


# Будь-який @токен вважаємо ціллю, навіть закороткий для справжнього username:
# краще сказати «такого гравця немає», ніж мовчки записати «@user відпустка»
# причиною самому соруку, який набрав команду.
PRICHINA_USERNAME_PREFIX_RE = re.compile(r"^@([A-Za-z0-9_]+)\s*(.*)$", re.DOTALL)


def parse_prichina_username_and_reason(trailing_text):
    """
    Адмінський сценарій "/причина @user текст": якщо текст після команди починається
    з @username — повертає (username_без_@, решта_тексту); інакше (None, весь_текст).
    """
    text = (trailing_text or "").strip()
    m = PRICHINA_USERNAME_PREFIX_RE.match(text)
    if not m:
        return None, text
    return m.group(1), m.group(2).strip()


def find_player_by_tg_username(username, prefer_clan_tag=None):
    """
    Гравець складу за @username → (tag, player) або (None, None).

    Спершу поле players[].tg, потім users_cache → telegram_user_id: гравця могли
    прив'язати реплаєм (/link #TAG), і тоді tg лишається порожнім, а id відомий.
    """
    uname = str(username or "").strip().lstrip("@").lower()
    if not uname:
        return None, None
    prefer = normalize_tag(prefer_clan_tag) if prefer_clan_tag else None
    uid = (db.get("users_cache") or {}).get(uname)
    candidates = []
    for tag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan"):
            continue
        stored = str(p.get("tg") or "").strip().lstrip("@").lower()
        if stored == uname:
            rank = 0
        elif uid and p.get("telegram_user_id") == uid:
            rank = 1
        else:
            continue
        # Гравець із клану цього чату важливіший: один акаунт Telegram буває
        # прив'язаний до кількох ігрових акаунтів у різних кланах альянсу.
        same_clan = bool(prefer) and normalize_tag(p.get("clan_tag") or "") == prefer
        candidates.append((0 if same_clan else 1, rank, tag, p))
    if not candidates:
        return None, None
    candidates.sort(key=lambda x: (x[0], x[1], x[2]))
    return candidates[0][2], candidates[0][3]


def set_cw_excuse_pending(user_id, player_tag, reason_text, clan_tag=None):
    _purge_expired_pending()
    uid = str(user_id)
    db["cw_excuse_pending"] = db.get("cw_excuse_pending") or {}
    db["cw_excuse_pending"][uid] = {
        "player_tag": normalize_tag(player_tag),
        "text": reason_text.strip(),
        "clan_tag": normalize_tag(clan_tag) if clan_tag else None,
        "ts": int(time.time()),
    }
    save_db(db)


def get_cw_excuse_pending(user_id):
    _purge_expired_pending()
    return (db.get("cw_excuse_pending") or {}).get(str(user_id))


def clear_cw_excuse_pending(user_id):
    pending = db.get("cw_excuse_pending") or {}
    if str(user_id) in pending:
        pending.pop(str(user_id), None)
        db["cw_excuse_pending"] = pending
        save_db(db)


def build_cw_excuse_days_markup(player_tag, lang="uk"):
    tag = normalize_tag(player_tag)
    markup = types.InlineKeyboardMarkup()
    buttons = [
        types.InlineKeyboardButton(
            str(d),
            callback_data=f"cw_excuse_d_{d}_{tag}",
        )
        for d in range(CW_EXCUSE_DAYS_MIN, CW_EXCUSE_DAYS_MAX + 1)
    ]
    markup.row(*buttons)
    # Передумати теж треба вміти. Доти єдиним виходом було не тиснути нічого —
    # і тоді питання висіло в чаті, а причина лишалась у стані «очікує днів»,
    # поки не протухне сама.
    #
    # Тут причина ЩЕ НЕ збережена, тож це «не ставити», а не «зняти наявну» —
    # для другого є окрема кнопка в build_cw_excuse_manage_markup.
    markup.row(
        types.InlineKeyboardButton(
            tr(lang, "✖️ Скасувати", "✖️ Cancel"),
            callback_data=f"cw_excuse_abort_{tag}",
        )
    )
    return markup


def build_cw_excuse_manage_markup(player_tag, lang="uk"):
    """Кнопки для управління існуючою причиною: продовжити (1-5 днів) + скасувати."""
    tag = normalize_tag(player_tag)
    markup = types.InlineKeyboardMarkup()
    buttons = [
        types.InlineKeyboardButton(
            str(d),
            callback_data=f"cw_excuse_d_{d}_{tag}",
        )
        for d in range(CW_EXCUSE_DAYS_MIN, CW_EXCUSE_DAYS_MAX + 1)
    ]
    markup.row(*buttons)
    markup.row(
        types.InlineKeyboardButton(
            tr(lang, "❌ Скасувати причину", "❌ Cancel reason"),
            callback_data=f"cw_excuse_self_cancel_{tag}",
        )
    )
    return markup


def parse_cw_excuse_days_callback(data):
    m = CW_EXCUSE_DAYS_CALLBACK_RE.match(data or "")
    if not m:
        return None, None
    try:
        days = int(m.group(1))
    except ValueError:
        return None, None
    tag = normalize_tag(m.group(2))
    if not tag or not (CW_EXCUSE_DAYS_MIN <= days <= CW_EXCUSE_DAYS_MAX):
        return None, None
    return days, tag


def save_cw_excuse(player_tag, reason_text, user, clan_tag=None, ttl_days=None):
    player_tag = normalize_tag(player_tag)
    if not player_tag:
        return False
    purge_expired_cw_excuses()
    rec = {
        "text": reason_text.strip(),
        "ts": int(time.time()),
        "clan_tag": normalize_tag(clan_tag) if clan_tag else None,
        "telegram_user_id": user.id if user else None,
    }
    if ttl_days is not None:
        d = int(ttl_days)
        if CW_EXCUSE_DAYS_MIN <= d <= CW_EXCUSE_DAYS_MAX:
            rec["ttl_days"] = d
    excuses = db.get("cw_excuses") or {}
    excuses[player_tag] = rec
    db["cw_excuses"] = excuses
    save_db(db)
    return True


def get_cw_excuse(player_tag):
    player_tag = normalize_tag(player_tag)
    if not player_tag:
        return None
    purge_expired_cw_excuses()
    rec = (db.get("cw_excuses") or {}).get(player_tag)
    if not rec:
        return None
    ts = int(rec.get("ts") or 0)
    if time.time() - ts > excuse_ttl_sec(rec):
        excuses = db.get("cw_excuses") or {}
        excuses.pop(player_tag, None)
        db["cw_excuses"] = excuses
        save_db(db)
        return None
    return rec


def delete_cw_excuse(player_tag):
    """
    Прибрати причину достроково. Повертає прибраний запис або None.

    Потрібно, коли причина втратила сенс раніше строку: людина повернулась із
    відпустки, або її поставили помилково. Доти єдиним способом було дочекатися,
    поки спливе саме собою.
    """
    player_tag = normalize_tag(player_tag)
    if not player_tag:
        return None
    excuses = db.get("cw_excuses") or {}
    rec = excuses.pop(player_tag, None)
    if rec is None:
        return None
    db["cw_excuses"] = excuses
    save_db(db)
    return rec


def get_cw_excuse_text(player_tag):
    rec = get_cw_excuse(player_tag)
    if not rec:
        return None
    text = str(rec.get("text") or "").strip()
    return text or None


def format_cw_excuse_line_suffix(player_tag, lang="uk"):
    """
    Рядок причини під гравцем у /check.

    Показуємо СКІЛЬКИ ЛИШИЛОСЬ, а не на скільки днів причину подавали: раніше тут
    стояло ttl_days, тобто вихідні «5 днів» висіли незмінно до кінця строку, і
    здавалося, що причина не спливає. У /penalties уже рахувався залишок — тепер
    обидві команди показують те саме число.
    """
    rec = get_cw_excuse(player_tag)
    if not rec:
        return ""
    text = str(rec.get("text") or "").strip()
    if not text:
        return ""
    label = tr(lang, "причина", "reason")
    short = text if len(text) <= 120 else text[:117] + "…"
    remaining = format_excuse_remaining_days_label(rec, lang)
    return f"\n   💬 <i>{html.escape(label)}</i>: {html.escape(short)}{remaining}"


def cw_excuse_applies_to_battle_day(rec, battle_day, conf, clan_tag):
    """
    Чи причина покриває конкретний бойовий день гонки (1–4).
    ttl_days = N → дні submit_day … submit_day+N−1; якщо гравець відіграв — його немає в списку пропусків.
    """
    if not rec or battle_day is None:
        return False
    try:
        day_num = int(battle_day)
    except (TypeError, ValueError):
        return False
    if not (CW_EXCUSE_DAYS_MIN <= day_num <= 4):
        return False

    rec_clan = normalize_tag(rec.get("clan_tag"))
    norm = normalize_tag(clan_tag)
    if rec_clan and norm and rec_clan != norm:
        return False

    ts = int(rec.get("ts") or 0)
    if ts and time.time() - ts > excuse_ttl_sec(rec):
        return False

    ttl_days = rec.get("ttl_days")
    if ttl_days is None:
        return True

    try:
        n = int(ttl_days)
    except (TypeError, ValueError):
        return True
    if not (CW_EXCUSE_DAYS_MIN <= n <= CW_EXCUSE_DAYS_MAX):
        return True

    from .cw_rollover import cw_battle_day_at

    submit_day = cw_battle_day_at(conf, norm, at_ts=ts)
    if submit_day is None:
        return True
    end_day = min(4, submit_day + n - 1)
    return submit_day <= day_num <= end_day


def format_cw_excuse_miss_suffix(player_tag, battle_day, conf, clan_tag, lang="uk"):
    """Короткий суфікс причини для рядка пропусків колод (лише якщо покриває цей день)."""
    rec = get_cw_excuse(player_tag)
    if not cw_excuse_applies_to_battle_day(rec, battle_day, conf, clan_tag):
        return ""
    text = str((rec or {}).get("text") or "").strip()
    if not text:
        return ""
    short = text if len(text) <= 48 else text[:45] + "…"
    return f" · 💬 <i>{html.escape(short)}</i>"


def clear_cw_excuse(player_tag):
    """Видалити активну причину гравця (адмін або сам гравець)."""
    player_tag = normalize_tag(player_tag)
    if not player_tag:
        return False
    excuses = db.get("cw_excuses") or {}
    if player_tag not in excuses:
        return False
    excuses.pop(player_tag)
    db["cw_excuses"] = excuses
    save_db(db)
    return True


def get_excuse_rows_for_clan(clan_tag):
    """Список (tag, name) гравців клану з активною причиною. Без API-запитів."""
    norm = normalize_tag(clan_tag)
    if not norm:
        return []
    purge_expired_cw_excuses()
    excuses = db.get("cw_excuses") or {}
    players = db.get("players") or {}
    rows = []
    now_ts = time.time()
    for tag, rec in excuses.items():
        if not rec:
            continue
        ts = int(rec.get("ts") or 0)
        if now_ts - ts > excuse_ttl_sec(rec):
            continue
        if not str(rec.get("text") or "").strip():
            continue
        rec_clan = normalize_tag(rec.get("clan_tag") or "")
        if rec_clan and rec_clan != norm:
            continue
        p_db = players.get(tag) or {}
        if not p_db.get("in_clan"):
            continue
        p_clan = normalize_tag(p_db.get("clan_tag") or "")
        if p_clan and p_clan != norm:
            continue
        rows.append((tag, p_db.get("name") or tag))
    return rows
