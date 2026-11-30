"""
Зміни в гравцях, про які треба знати сорукам (02.10.2026, погоджено з користувачем: варіант 1 + А + «повернення»).

- **Новий нік у грі** — синхронізація складу помічає «був → став», підпис у чаті оновлює `member_tags`, а сюди
  приходить і те, і те: у чат соруків — «✏️ Старий → Новий» і що сталося з підписом.
- **Новий @username** — `handlers_messages.refresh_player_username` ловив його, лише коли людина пише в чат.
  Мовчуна не бачив ніхто. Тепер раз на 2 години кожного прив'язаного тихо перепитуємо (`getChatMember` в
  основному чаті його клану) — ПОРЦІЯМИ на кожному проході синхронізації, а не всіх одним махом: запити
  розтягуються рівномірно (2000 прив'язаних ≈ 0.3 запиту/с при межі Telegram ~30/с).
- **Повернення** — `return_info`: коли гравець востаннє вийшов саме з цього клану (журнал вступів/виходів).
"""
import html
import time

from . import archive_store

SWEEP_EVERY_SEC = 2 * 3600
SWEEP_BATCH = 60
_checked = {}          # uid → коли востаннє перепитали @ (лише в пам'яті: після перезапуску — заново, це дешево)


def _norm(tag):
    return str(tag or "").upper().lstrip("#")


def _tr(lang, uk, en):
    return en if (lang or "uk") == "en" else uk


def tag_outcome_line(lang, uid, report):
    """Рядок «що з підписом» для одного гравця, або "" — якщо підписи в цьому клані не розглядались."""
    if not uid:
        return _tr(lang, "🔗 не прив'язаний — підпису в чаті немає", "🔗 not linked — no chat tag")
    if report.get("no_rights"):
        return _tr(lang, "🏷 підпис не змінено: у бота немає права «Керувати тегами»",
                   "🏷 tag not changed: the bot lacks the “Manage tags” right")
    kind, val = (report.get(int(uid)) or ("", ""))[:2]
    v = html.escape(str(val or ""))
    return {
        "set": _tr(lang, f"🏷 підпис у чаті оновлено: «{v}»", f"🏷 chat tag updated: “{v}”"),
        "same": _tr(lang, f"🏷 підпис у чаті вже «{v}»", f"🏷 chat tag is already “{v}”"),
        "manual": _tr(lang, f"🏷 ручний підпис «{v}» лишили", f"🏷 kept the manual tag “{v}”"),
        "admin": _tr(lang, "🏷 адмін групи — підпис не ставиться", "🏷 group admin — no member tag"),
        "absent": _tr(lang, "🏷 його немає в чаті клану", "🏷 not in the clan chat"),
        "failed": _tr(lang, "🏷 Telegram не дав змінити підпис", "🏷 Telegram refused to change the tag"),
    }.get(kind, "")


def rename_text(lang, rows, report):
    """rows: [(тег, старий нік, новий нік, uid)] → одне повідомлення в чат соруків."""
    parts = []
    for tag, old, new, uid in rows:
        link = f"<a href='https://royaleapi.com/player/{html.escape(tag)}'>{html.escape(str(old))}</a>"
        head = _tr(lang, f"✏️ {link} → <b>{html.escape(str(new))}</b> — новий нік у грі",
                   f"✏️ {link} → <b>{html.escape(str(new))}</b> — new in-game name")
        line = tag_outcome_line(lang, uid, report)
        parts.append(head + (f"\n{line}" if line else ""))
    return "\n\n".join(parts)


def _twin_left(players, uid, was):
    """Старий підпис — нік ІНШОГО акаунта тієї ж людини, якого вже немає в клані? Тоді це не зміна ніку, а
    зміна акаунта (02.10.2026: 暗影❤️lac0mbe вийшов із Defenders, лишився Shadow Wolf на тому ж @lac0mbe)."""
    from .member_tags import clean

    for p in (players or {}).values():
        if p and p.get("telegram_user_id") == uid and was and clean(p.get("name")) == was:
            return p.get("name"), bool(p.get("in_clan"))
    return None


def tag_changes_text(lang, report, skip=(), players=None):
    """Що бот сам зробив із підписами (поставив новому прив'язаному, прибрав відв'язаному), крім `skip` —
    тих, про кого вже сказало «✏️ новий нік». Порожньо — нічого не сталось."""
    lines = []
    for uid, rec in report.items():
        if not isinstance(uid, int) or uid in skip or rec[0] not in ("set", "removed"):
            continue
        nick = html.escape(str(rec[2] or ""))
        who = f"<a href='tg://user?id={uid}'>{nick or uid}</a>"
        tag = html.escape(str(rec[1] or ""))
        if rec[0] == "set":
            twin = _twin_left(players, uid, str(rec[3] or ""))
            was = html.escape(str(rec[3] or ""))
            if twin and twin[0] != rec[2]:
                t = html.escape(str(twin[0]))
                if twin[1]:
                    lines.append(_tr(lang, f"• {who} → «{tag}»: у людини два акаунти в клані, підпис — за "
                                           f"сильнішим (було {t}; обидва видно через reply + /me)",
                                     f"• {who} → “{tag}”: two accounts in the clan, the tag follows the stronger "
                                     f"one (was {t}; reply + /me shows both)"))
                else:
                    lines.append(_tr(lang, f"• {who} → «{tag}»: акаунт {t} вийшов із клану, лишився другий акаунт "
                                           f"цієї ж людини — підпис тепер за ним",
                                     f"• {who} → “{tag}”: the account {t} left the clan; the same person's other "
                                     f"account stayed — the tag now follows it"))
            else:
                lines.append(_tr(lang, f"• {who} → «{tag}»" + (f" (було «{was}»)" if was else ""),
                                 f"• {who} → “{tag}”" + (f" (was “{was}”)" if was else "")))
        else:
            lines.append(_tr(lang, f"• {who}: прибрав «{tag}» — відв'язали або вийшов із клану",
                             f"• {who}: removed “{tag}” — unlinked or left the clan"))
    if not lines:
        return ""
    return _tr(lang, "🏷 <b>Підписи в чаті — бот зробив сам</b>\n\n", "🏷 <b>Chat tags — done by the bot</b>\n\n") + \
        "\n".join(lines)


def send_tag_changes(bot, conf, report, skip=()):
    from .templates_db import db

    where = conf.get("log_chat_id") or conf.get("main_chat_id")
    text = tag_changes_text(conf.get("language") or "uk", report, skip, players=db.get("players"))
    if not text or not where:
        return False
    bot.send_message(where, text, parse_mode="HTML", disable_web_page_preview=True)
    return True


def send_renames(bot, conf, rows, report):
    where = conf.get("log_chat_id") or conf.get("main_chat_id")
    if not rows or not where:
        return False
    bot.send_message(where, rename_text(conf.get("language") or "uk", rows, report),
                     parse_mode="HTML", disable_web_page_preview=True)
    return True


def return_info(clan_tag, tag, before_ts, events=None):
    """Коли гравець востаннє вийшов САМЕ з цього клану: (днів тому, час виходу) або None."""
    norm = _norm(clan_tag)
    evs = events if events is not None else archive_store.member_events()
    last = None
    for e in evs or []:
        ts = int(e.get("ts") or 0)
        if e.get("type") == "leave" and e.get("tag") == tag and _norm(e.get("clan_tag")) == norm and ts < before_ts:
            if last is None or ts > last:
                last = ts
    if last is None:
        return None
    return max(0, int((before_ts - last) // 86400)), last


def return_lines(lang, info, p_rec, new_name, tz=None):
    """Рядки для повідомлення соруку про повернення: коли вийшов, прив'язка, старий нік."""
    from datetime import datetime, timezone

    days, left_ts = info
    when = datetime.fromtimestamp(left_ts, tz or timezone.utc).strftime("%d.%m")
    ago = _tr(lang, "сьогодні" if days == 0 else f"{days} дн. тому", "today" if days == 0 else f"{days} d ago")
    out = [_tr(lang, f"📅 Вийшов {when} ({ago})", f"📅 Left on {when} ({ago})")]
    if p_rec.get("telegram_user_id"):
        tg = p_rec.get("tg")
        who = html.escape(tg) if tg else _tr(lang, "без @username", "no @username")
        out.append(_tr(lang, f"🔗 Прив'язка збереглась: {who}", f"🔗 Link kept: {who}"))
    else:
        out.append(_tr(lang, "🔗 Без прив'язки до Telegram", "🔗 Not linked to Telegram"))
    old = p_rec.get("name")
    if old and old != new_name:
        out.append(_tr(lang, f"✏️ Тоді грав як {html.escape(str(old))}", f"✏️ Played as {html.escape(str(old))} then"))
    return out


def username_sweep(now=None):
    """Порція перевірки @username прив'язаних (бот, кожен прохід синхронізації). Повертає кількість змін."""
    from types import SimpleNamespace

    from telebot import apihelper

    from .config_runtime import bot
    from .handlers_messages import notify_username_changes, refresh_player_username
    from .templates_db import db, save_db

    now = now or time.time()
    chats = {_norm(t): c.get("main_chat_id") for t, c in (db.get("clans") or {}).items()
             if c.get("main_chat_id") and not c.get("paused")}
    due, seen = [], set()
    for p in (db.get("players") or {}).values():
        uid = (p or {}).get("telegram_user_id")
        chat = chats.get(_norm(p.get("clan_tag"))) if p and p.get("in_clan") else None
        if not uid or not chat or uid in seen:
            continue
        seen.add(uid)
        if _checked.get(uid, 0) + SWEEP_EVERY_SEC <= now:
            due.append((uid, chat))
    due.sort(key=lambda x: _checked.get(x[0], 0))
    changes = []
    for uid, chat in due[:SWEEP_BATCH]:
        _checked[uid] = now
        try:
            m = apihelper._make_request(bot.token, "getChatMember", params={"chat_id": chat, "user_id": uid}) or {}
        except Exception:  # noqa: BLE001 — вийшов із чату, Telegram мовчить: спитаємо наступного разу
            continue
        if m.get("status") in ("left", "kicked") or not m.get("user"):
            continue
        user = SimpleNamespace(id=uid, username=(m["user"].get("username") or None),
                               first_name=m["user"].get("first_name"))
        changes += refresh_player_username(SimpleNamespace(from_user=user))
    if changes:
        save_db(db)
        notify_username_changes(changes)
    return len(changes)
