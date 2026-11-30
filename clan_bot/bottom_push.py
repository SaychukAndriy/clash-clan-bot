"""
⚠️ «Нижня десятка КВ» — особисте повідомлення в приват останнім 10 гравцям клану (02.10.2026, варіант 1).

Кому: останні 10 місць рейтингу `/del_analytics_curr` (5 тижнів, лише теперішній склад — та сама функція
`get_del_analytics_curr_stats`, тож місце в повідомленні збігається з картинкою). З цих десяти НЕ пишемо:
- хто подав /причина (активна причина — `cw_excuse.get_cw_excuse`);
- новачкам — менше двох тижнів КВ у рейтингу: судити ще нема з чого;
- не прив'язаним і тим, кому Telegram не дає писати (заблокував бота).
Місця в десятці не «добираються» іншими: «ти 48 з 50» має бути правдою.

Що: місце й слава на колоду проти клану, прохання переглянути КВ-колоди, 3 сети з «Мети КВ», 3 сети під
картки гравця (`my_set.plan` — той самий розрахунок, що «🎯 Мій сет» у застосунку), короткий гайд і кнопки.

Коли: середа (останній день тренування), 14:00–15:00 за часом клану — після поста мети в чаті (12:00) і
«Твого сету» (13:00). Позначка на клан і дату ставиться ДО розсилки. Перемикач клану `bottom_push`
(Налаштування → «⚠️ Нижня десятка КВ»), типово увімкнений — так погоджено з користувачем.
"""
import html
import threading
import time
from datetime import datetime, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

SETTING = "bottom_push"
FIRED = "bottom_push_fired"
POST_WEEKDAY = 2
POST_HOUR = 14
POST_WINDOW_MIN = 60
BOTTOM_N = 10
MIN_WEEKS = 2
SETS_N = 3
PAUSE_SEC = 0.2


def _num(n):
    return f"{int(n):,}".replace(",", " ")


def _fmt(x):
    return f"{x:.0f}" if float(x) == int(x) else f"{x:.1f}"


def pick_bottom(rows, n=BOTTOM_N, excused=lambda tag: False, min_weeks=MIN_WEEKS):
    """[(місце, всього, рядок)] — кому писати з останніх n місць рейтингу (рядки вже від кращого до гіршого)."""
    total = len(rows or [])
    out = []
    for place, r in enumerate(rows or [], 1):
        if place <= total - n:
            continue
        if int(r.get("weeks_played") or 0) < min_weeks or excused(r.get("tag")):
            continue
        out.append((place, total, r))
    return out


def clan_average(rows):
    vals = [float(r.get("analytics") or 0) for r in rows or [] if int(r.get("weeks_played") or 0) > 0]
    return round(sum(vals) / len(vals), 1) if vals else 0.0


def _set_line(n, ids_list, catalog, tail):
    from .war_insights import deck_name

    names = " · ".join(html.escape(deck_name(ids, catalog)) for ids in ids_list)
    return f"{n}. {names} — {tail}"


def message(name, place, total, mine, clan_avg, meta_sets, own_plan, arch, catalog, lang):
    """HTML-текст повідомлення."""
    uk = lang != "en"
    lines = [
        (f"⚠️ <b>Твоє місце в КВ: {place} з {total}</b> · " if uk else
         f"⚠️ <b>Your war rank: {place} of {total}</b> · ") + html.escape(name),
        "",
        (f"За останні 5 тижнів КВ ти серед останніх {BOTTOM_N} у клані: слава на колоду "
         f"<b>{_fmt(mine)}</b>, а в середньому по клану — {_fmt(clan_avg)}." if uk else
         f"Over the last 5 war weeks you are in the clan's bottom {BOTTOM_N}: fame per deck "
         f"<b>{_fmt(mine)}</b>, the clan average is {_fmt(clan_avg)}."),
        ("<b>Наполегливо просимо переглянути свої колоди КВ.</b> Сильніші колоди — це більше слави за ті самі "
         "4 бої на день, і для тебе, і для клану. Нижче — що варто спробувати." if uk else
         "<b>We strongly ask you to review your war decks.</b> Stronger decks mean more fame for the same 4 "
         "battles a day — for you and for the clan. Here is what to try."),
    ]
    if meta_sets:
        lines += ["", "🌍 <b>3 сети з мети</b> — найсильніші зараз:" if uk else
                  "🌍 <b>3 meta sets</b> — the strongest right now:"]
        from .weekly_meta import power_text

        for n, s in enumerate(meta_sets[:SETS_N], 1):
            lines.append(_set_line(n, [d.get("ids") for d in s["decks"]], catalog, power_text(s, uk)))
    sets = (own_plan or {}).get("sets") or []
    if sets:
        lines += ["", (f"🎯 <b>3 сети під твій акаунт</b> — з твоїх карток (до {own_plan.get('target')} рівня):" if uk
                       else f"🎯 <b>3 sets for your account</b> — from your cards (to level {own_plan.get('target')}):")]
        for n, s in enumerate(sets[:SETS_N], 1):
            tail = (("✅ уже готовий" if uk else "✅ ready") if not (s["gold"] or s["cards"])
                    else f"💰 {_num(s['gold'])} · 🃏 {_num(s['cards'])}")
            lines.append(_set_line(n, [arch[i].get("ids") for i in s["decks"]], catalog, tail))
    lines += ["", "📖 <b>Як цим користуватися</b>" if uk else "📖 <b>How to use this</b>"]
    lines += ([
        "1. «🎯 Мій сет» нижче — відкриє КВ-колоди з сетами під твої картки.",
        "2. Обери сет: «📋» біля кожної колоди копіює її прямо в гру — збережи в колоди війни.",
        "3. «🪙 Прокачка сету» покаже, які картки качати першими й скільки це коштує.",
        "4. «🌍 Мета КВ» — найсильніші сети світу, якщо хочеш грати як топ-клани.",
    ] if uk else [
        "1. “🎯 My set” below opens war decks with sets for your cards.",
        "2. Pick a set: “📋” next to each deck copies it straight into the game — save it as a war deck.",
        "3. “🪙 Set upgrade” shows which cards to level first and what it costs.",
        "4. “🌍 War meta” — the world's strongest sets, if you want to play like the top clans.",
    ])
    lines += ["", ("<i>Якщо тебе не буде на КВ — подай /причина в чаті клану, і бот не турбуватиме.</i>" if uk else
                   "<i>If you'll miss the war, send /причина in the clan chat and the bot won't bother you.</i>")]
    return "\n".join(lines)


def keyboard(lang, main_chat_id, bot_username, tag):
    from telebot import types

    from .handlers_commands import build_miniapp_button, build_startapp_param

    uk = lang != "en"
    kb = types.InlineKeyboardMarkup()
    if main_chat_id and bot_username:
        base = f"https://t.me/{bot_username}?startapp="
        kb.row(types.InlineKeyboardButton("🎯 Мій сет" if uk else "🎯 My set",
                                          url=base + build_startapp_param(main_chat_id, "decks", "MY")),
               types.InlineKeyboardButton("🌍 Мета КВ" if uk else "🌍 War meta",
                                          url=base + build_startapp_param(main_chat_id, "decks", "M1")))
        kb.row(types.InlineKeyboardButton("📖 Гайд: КВ-сети" if uk else "📖 Guide: war sets",
                                          url=base + "g_guide_decks-warsets"))
    prof = build_miniapp_button(main_chat_id, lang, label="👤 Мій профіль" if uk else "👤 My profile",
                                private=True, tab="profile", player=tag) if main_chat_id else None
    if prof:
        kb.row(prof)
    return kb


def due_clans(db, now_utc, tz_fn):
    """[(тег клану, конфіг, ключ позначки)] — де зараз середа 14:00–15:00 і розсилки ще не було."""
    from .clan_api import setting_enabled

    fired = db.get(FIRED) or {}
    out = []
    for ctag, conf in (db.get("clans") or {}).items():
        if not conf or conf.get("paused") or not setting_enabled(conf, SETTING):
            continue
        local = now_utc.astimezone(tz_fn(conf.get("timezone") or "Europe/Kyiv"))
        mins = local.hour * 60 + local.minute
        if local.weekday() != POST_WEEKDAY or not (POST_HOUR * 60 <= mins < POST_HOUR * 60 + POST_WINDOW_MIN):
            continue
        key = f"{ctag}|{local.date().isoformat()}"
        if key not in fired:
            out.append((ctag, conf, key))
    return out


def _meta():
    from . import archive_store
    from .weekly_meta import meta_sets

    snap = archive_store.deck_meta() or {}
    past = [archive_store.season_snapshot("world", s["key"]).get("arch") or []
            for s in archive_store.season_list("world")]
    return meta_sets(snap), (snap.get("arch") or [])[:60], past, snap.get("catalog") or {}


def send_clan(bot, db, ctag, conf, stats_fn, profile_fn, username, meta=None):
    """Розсилка одного клану. Повертає скільки повідомлень пішло."""
    from . import my_set
    from .clan_api import get_private_chat_ui_lang
    from .cw_excuse import get_cw_excuse

    rows, _meta_info = stats_fn(ctag)
    targets = pick_bottom(rows, excused=lambda t: bool(get_cw_excuse(t)))
    if not targets:
        return 0
    msets, arch, past, catalog = meta or _meta()
    avg = clan_average(rows)
    unreachable = db.get("dm_unreachable") or {}
    sent = 0
    for place, total, r in targets:
        p = (db.get("players") or {}).get(r.get("tag")) or {}
        uid = p.get("telegram_user_id")
        if not uid or (unreachable.get(str(uid)) or {}).get("reason") == "blocked":
            continue
        lang = get_private_chat_ui_lang(uid)
        # З 08.10.2026 — «🎯 План на війну» з рядком «ти N з M» (war_plan.py). Хто вже отримав план о 13:00 як
        # підписник — не дублюємо.
        from . import war_set_post

        if war_set_post.got_plan_today(db, uid):
            continue
        try:
            if war_set_post.send_plan(bot, db, int(uid), r["tag"], lang, profile_fn, username,
                                      bottom=(place, total), rating_fn=lambda _c: (rows, None)):
                sent += 1
                time.sleep(PAUSE_SEC)
                continue
        except Exception as e:  # noqa: BLE001
            logger.info("bottom_push: план %s (%s) не пішов: %s — шлю текстом", uid, r.get("tag"), e)
        plan = None
        try:
            prof = profile_fn(r["tag"])
            if prof and prof.get("cards") and arch:
                plan = my_set.plan(arch, past, my_set.own_from_profile(prof),
                                   rarity_of=lambda c: str((catalog.get(str(c)) or [0, 0, "common"])[2] or "common"))
        except Exception as e:  # noqa: BLE001 — без сетів під акаунт повідомлення однаково має сенс
            logger.debug("bottom_push: сети під %s: %s", r.get("tag"), e)
        text = message(p.get("name") or r.get("name") or r["tag"], place, total, float(r.get("analytics") or 0),
                       avg, msets, plan, arch, catalog, lang)
        try:
            bot.send_message(int(uid), text, parse_mode="HTML", disable_web_page_preview=True,
                             reply_markup=keyboard(lang, conf.get("main_chat_id"), username, r["tag"]))
            sent += 1
        except Exception as e:  # noqa: BLE001
            logger.info("bottom_push: %s (%s) не отримав: %s", uid, r.get("tag"), e)
        time.sleep(PAUSE_SEC)
    logger.info("bottom_push: клан %s — нижня десятка %s, надіслано %s", ctag, len(targets), sent)
    return sent


def run_due(bot, db, save_db, now_utc=None, tz_fn=None, background=True):
    """Для планувальника (кожні 30 с)."""
    from .analytics import get_del_analytics_curr_stats
    from .clan_api import player_api_request
    from .handlers_commands import _bot_username
    from .logging_config import _get_timezone

    now_utc = now_utc or datetime.now(timezone.utc)
    due = due_clans(db, now_utc, tz_fn or _get_timezone)
    if not due:
        return 0
    fired = db.setdefault(FIRED, {})
    cutoff = (now_utc.date().toordinal() - 21)
    for k in [k for k in fired if _ord(k.split("|")[-1]) < cutoff]:
        fired.pop(k, None)
    for _t, _c, key in due:
        fired[key] = True
    save_db(db)

    def _work():
        username = _bot_username()
        for ctag, conf, _key in due:
            try:
                send_clan(bot, db, ctag, conf, get_del_analytics_curr_stats, player_api_request, username)
            except Exception as e:  # noqa: BLE001
                logger.warning("bottom_push: клан %s: %s", ctag, e)

    if background:
        threading.Thread(target=_work, name="bottom_push", daemon=True).start()
    else:
        _work()
    return len(due)


def _ord(iso_date):
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").date().toordinal()
    except ValueError:
        return 0
