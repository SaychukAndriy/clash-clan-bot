"""
📬 Запросити в приват тих, кому «Тиждень гравця» не дійшов (12.10.2026, власник: «давай спробуємо»).

12.10.2026 перший справжній «Тиждень гравця»: у трьох кланах отримали 53, не дійшло 30 — майже всі «bot can't
initiate conversation»: людина жодного разу не натискала «Старт», а писати першим Telegram ботові забороняє.
Такі люди не отримують нічого особистого — ні нагадувань про КВ, ні звіту, ні плану на війну.

Як (і чому це не спам):
- одне повідомлення на клан раз на тиждень — у понеділок, через пів години після «Тижня гравця»;
- усі, кому не дійшло, — тегом в ОДНОМУ повідомленні; понад MAX_MENTIONS — «і ще N»;
- кожного тегаємо щонайбільше MAX_TIMES разів, потім не чіпаємо;
- хто ЗАБЛОКУВАВ бота — не тегаємо взагалі (це його вибір);
- перемикач клану `dm_invite_post` у Налаштуваннях.
Кнопка веде на `/start cw_remind`: «Старт» знімає позначку, і з наступного разу все особисте доходить.
"""
import html
import time
from datetime import datetime, timezone

from telebot import types

from .logging_config import module_logger

logger = module_logger(__name__)

SETTING = "dm_invite_post"
KEY = "dm_invite"
MAX_TIMES = 2
MAX_MENTIONS = 20
TAG_CHUNK = 7              # «📢 Тегнути всіх»: по 7 тегів в одному повідомленні (власник, 19.10.2026)
CB_TAG = "dmi_tag"
AFTER_DIGEST_MIN = 30
WINDOW_MIN = 30


def _norm(t):
    return str(t or "").lstrip("#").strip().upper()


def targets(dbx, clan_tag):
    """[(user_id, нік)] — прив'язані гравці клану, яким бот не може написати першим і яких ще можна тегнути."""
    unreach = dbx.get("dm_unreachable") or {}
    counts = (dbx.get(KEY) or {}).get("count") or {}
    out, seen = [], set()
    for ptag, p in (dbx.get("players") or {}).items():
        if not p or not p.get("in_clan") or _norm(p.get("clan_tag")) != _norm(clan_tag):
            continue
        uid = p.get("telegram_user_id")
        if not uid or uid in seen:
            continue
        rec = unreach.get(str(uid)) or {}
        if rec.get("reason") != "no_dialog" or int(counts.get(str(uid), 0)) >= MAX_TIMES:
            continue
        seen.add(uid)
        out.append((int(uid), p.get("name") or _norm(ptag)))
    out.sort(key=lambda x: str(x[1]).lower())
    return out


def message(people, lang, bot_username):
    uk = lang != "en"
    shown = people[:MAX_MENTIONS]
    mentions = ", ".join(f'<a href="tg://user?id={uid}">{html.escape(str(name))}</a>' for uid, name in shown)
    more = len(people) - len(shown)
    if more > 0:
        mentions += f" {'і ще' if uk else 'and'} {more}" + ("" if uk else " more")
    text = (("📬 <b>«Тиждень гравця» прийшов не всім.</b>\n"
             "Бот не може написати першим тим, хто ще не відкривав його в приваті:\n" + mentions + "\n\n"
             "Натисни кнопку й «Старт» — і щопонеділка тобі прийде твій звіт, у середу — план на війну, "
             "а в бойові дні — нагадування про КВ.") if uk else
            ("📬 <b>Not everyone got their “Player’s week”.</b>\n"
             "The bot can’t message first those who haven’t opened it in private yet:\n" + mentions + "\n\n"
             "Tap the button and “Start” — you’ll get your report every Monday, the war plan on Wednesday "
             "and war reminders on battle days."))
    kb = None
    if bot_username:
        from .dm_reminders import DM_START_PAYLOAD

        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("🤖 Відкрити бота" if uk else "🤖 Open the bot",
                                          url=f"https://t.me/{bot_username}?start={DM_START_PAYLOAD}"))
    if len(people) > 0:
        kb = kb or types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("📢 Тегнути всіх" if uk else "📢 Tag everyone", callback_data=CB_TAG))
    return text, kb


def tag_messages(people, lang, bot_username=None):
    """Тексти «тегнути всіх»: усі, кому не дійшло, по TAG_CHUNK у повідомленні; у кожному — що натиснути."""
    uk = lang != "en"
    out = []
    for i in range(0, len(people), TAG_CHUNK):
        chunk = people[i:i + TAG_CHUNK]
        names = "\n".join(f'<a href="tg://user?id={uid}">{html.escape(str(name))}</a>' for uid, name in chunk)
        out.append(("📬 <b>Відкрий бота й натисни «Старт»</b> — і тобі прийде твій «Тиждень гравця»:\n" if uk else
                    "📬 <b>Open the bot and tap “Start”</b> to get your “Player’s week”:\n") + names)
    return out


def tag_all(bot, dbx, chat_id, clan_tag, lang, bot_username=None):
    """Кнопка «📢 Тегнути всіх»: ті самі люди, що й у запрошенні (лише ті, кому досі не дійшло). Повертає кількість."""
    people = [p for p in targets_all(dbx, clan_tag)]
    if not people:
        return 0
    kb = None
    if bot_username:
        from .dm_reminders import DM_START_PAYLOAD

        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("🤖 Відкрити бота" if lang != "en" else "🤖 Open the bot",
                                          url=f"https://t.me/{bot_username}?start={DM_START_PAYLOAD}"))
    msgs = tag_messages(people, lang, bot_username)
    for n, text in enumerate(msgs, 1):
        try:
            bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb if n == len(msgs) else None,
                             disable_web_page_preview=True)
        except Exception as e:  # noqa: BLE001
            logger.warning("dm_invite: тег не надіслано: %s", e)
        time.sleep(1)
    return len(people)


def targets_all(dbx, clan_tag):
    """Як `targets`, але без ліміту MAX_TIMES: кнопку тисне сорук свідомо."""
    unreach = dbx.get("dm_unreachable") or {}
    out, seen = [], set()
    for ptag, p in (dbx.get("players") or {}).items():
        if not p or not p.get("in_clan") or _norm(p.get("clan_tag")) != _norm(clan_tag):
            continue
        uid = p.get("telegram_user_id")
        if not uid or uid in seen or (unreach.get(str(uid)) or {}).get("reason") != "no_dialog":
            continue
        seen.add(uid)
        out.append((int(uid), p.get("name") or _norm(ptag)))
    out.sort(key=lambda x: str(x[1]).lower())
    return out


def is_due(conf, now_local):
    """Понеділок, пів години після «Тижня гравця» цього клану (weekly_digest.post_minute)."""
    from .weekly_digest import post_minute

    if now_local.weekday() != 0:
        return False
    start = post_minute(conf) + AFTER_DIGEST_MIN
    mins = now_local.hour * 60 + now_local.minute
    return start <= mins < start + WINDOW_MIN


def run_tick(bot, dbx, save, bot_username, now_utc=None, tz_fn=None):
    """Тік планувальника. Повертає кількість надісланих повідомлень."""
    from .clan_api import setting_enabled

    if tz_fn is None:
        from .logging_config import _get_timezone as tz_fn
    now_utc = now_utc or datetime.now(timezone.utc)
    st = dbx.setdefault(KEY, {})
    fired = st.setdefault("fired", {})
    counts = st.setdefault("count", {})
    sent = 0
    for ctag, conf in list((dbx.get("clans") or {}).items()):
        if not conf or conf.get("paused") or not conf.get("main_chat_id") or not setting_enabled(conf, SETTING):
            continue
        now_local = now_utc.astimezone(tz_fn(conf.get("timezone", "Europe/Kyiv")))
        key = f"{_norm(ctag)}|{now_local.date().isoformat()}"
        if key in fired or not is_due(conf, now_local):
            continue
        fired[key] = int(time.time())          # позначка ДО надсилання: збій не повторює тег щопівхвилини
        people = targets(dbx, ctag)
        if not people:
            save(dbx)
            continue
        text, kb = message(people, conf.get("language") or "uk", bot_username)
        try:
            bot.send_message(conf["main_chat_id"], text, parse_mode="HTML", reply_markup=kb,
                             disable_web_page_preview=True)
            for uid, _n in people[:MAX_MENTIONS]:
                counts[str(uid)] = int(counts.get(str(uid), 0)) + 1
            sent += 1
            logger.info("dm_invite: %s — запрошено %s", ctag, len(people))
        except Exception as e:  # noqa: BLE001 — один клан не зупиняє решту
            logger.warning("dm_invite: %s не надіслано: %s", ctag, e)
        save(dbx)
    for k in [k for k, ts in fired.items() if time.time() - ts > 30 * 86400]:
        fired.pop(k, None)
    return sent
