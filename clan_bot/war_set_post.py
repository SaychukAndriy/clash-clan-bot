"""
🎯 Середа, 13:00 — «План на війну» (war_plan.py; з 08.10.2026, рішення власника).

Кому: УСІМ прив'язаним гравцям кланів (не лише підписникам «📬 Тижневого підсумку»), останнім 10 за рейтингом
/rating — з рядком «⚠️ Ти N з M» (за тими самими правилами, що bottom_push). Не пишемо: клан на паузі або з
вимкненим перемикачем клану `war_plan_post`, людина недосяжна в приваті (`dm_unreachable`), або сама натиснула
«🔕 Не надсилати план» (`db["war_plan_off"]`, повернути — «🔔»). Слідом — «⏰ Нагадування КВ під тебе».

(Доти — «🎯 Твій сет на війну», лише підписникам; нижче лишились його `build/message/keyboard` для тестів.)

Що: з класичної мети (clan_bot/my_set.py — та сама логіка, що в застосунку) три колоди, які тобі
найшвидше викачати, і ціна найдешевшого сету; кнопка веде в «Колоди → Мета КВ → 🎯 мій сет».
Навіщо в середу: сет вирішують ДО війни, а понеділковий підсумок приходить уже після неї.
"""
import html
import threading
import time
from datetime import datetime, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

POST_WEEKDAY = 2        # середа — останній день тренування
POST_HOUR = 13          # після поста мети тижня в чаті клану (12:00)
POST_WINDOW_MIN = 60
FIRED = "war_set_fired"
PAUSE_SEC = 0.1


OFF = "war_plan_off"
SETTING = "war_plan_post"


def due_users(db, now_utc, tz_fn):
    """[(uid, акаунти, ключ позначки)] — кому саме зараз час: усі прив'язані (див. докстрінг модуля)."""
    from . import weekly_digest as wd
    from .clan_api import setting_enabled

    fired = db.get(FIRED) or {}
    unreachable = db.get("dm_unreachable") or {}
    off = db.get(OFF) or {}
    clans = db.get("clans") or {}
    uids = sorted({str(p.get("telegram_user_id")) for p in (db.get("players") or {}).values()
                   if p and p.get("in_clan") and p.get("telegram_user_id")})
    out = []
    for key in uids:
        if key in unreachable or off.get(key):      # той самий список, що й «🔕» під «Тижнем гравця»
            continue

        def ok(conf):
            return conf and not conf.get("paused") and setting_enabled(conf, SETTING)

        accounts = [a for a in wd.linked_accounts(db, key)
                    if ok(clans.get(str(a[1].get("clan_tag") or "").lstrip("#").upper()))]
        if not accounts:
            continue
        local = wd._local_now(db, accounts, now_utc, tz_fn)
        mins = local.hour * 60 + local.minute
        if local.weekday() != POST_WEEKDAY or not (POST_HOUR * 60 <= mins < POST_HOUR * 60 + POST_WINDOW_MIN):
            continue
        fkey = f"{key}|{local.date().isoformat()}|warset"
        if fkey not in fired:
            out.append((int(key), accounts, fkey))
    return out


def deck_name(a, catalog):
    """Як у застосунку (dkName): дві найдорожчі картки — ними колоду й упізнають."""
    def cost(i):
        c = catalog.get(str(i)) or []
        return c[1] if len(c) > 1 and c[1] is not None else -1  # у Mirror ціни немає — у кінець

    def name(i):
        return (catalog.get(str(i)) or [str(i)])[0]

    xs = sorted(a.get("ids") or [], key=lambda i: -cost(i))
    return f"{name(xs[0])} + {name(xs[1])}" if len(xs) >= 2 else "?"


def _num(n):
    return f"{int(n):,}".replace(",", " ")


def message(name, plan, arch, catalog, lang, insight=None):
    """Текст повідомлення або None — коли з класичної мети нічого не вийшло (мети немає тощо).
    `insight` — готові HTML-рядки особистої аналітики (war_insights), ідуть перед сетом."""
    uk = lang != "en"
    if not plan.get("decks"):
        return None
    lines = [("🎯 <b>Твій сет на війну</b> · " if uk else "🎯 <b>Your war set</b> · ") + html.escape(name), ""]
    if insight:
        lines += list(insight) + [""]
    lines += [(f"Завтра починається КВ. З класичної мети тобі найближче (до {plan['target']} рівня):" if uk else
              f"The war starts tomorrow. From the classic meta, closest to you (to level {plan['target']}):")]
    for n, d in enumerate(plan["decks"], 1):
        title = html.escape(deck_name(arch[d["i"]], catalog))
        cost = ("✅ уже готова" if uk else "✅ ready") if not (d["gold"] or d["cards"]) else \
            f"💰 {_num(d['gold'])} · 🃏 {_num(d['cards'])}"
        lines.append(f"{n}. <b>{title}</b> — {cost}")
    if plan.get("sets"):
        s = plan["sets"][0]
        lines += ["", (f"Найдешевший сет із чотирьох колод: 💰 {_num(s['gold'])} · 🃏 {_num(s['cards'])}." if uk else
                       f"The cheapest set of four decks: 💰 {_num(s['gold'])} · 🃏 {_num(s['cards'])}.")
                  if s["gold"] or s["cards"] else
                  ("Цілий сет із чотирьох колод у тебе вже готовий — обирай у застосунку." if uk else
                   "A full set of four decks is already ready for you — pick it in the app.")]
    lines += ["", ("<i>Що саме качати і кнопки «скопіювати в гру» — у застосунку.</i>" if uk else
                   "<i>What exactly to upgrade and the “copy to game” buttons are in the app.</i>")]
    return "\n".join(lines)


def keyboard(lang, main_chat_id, bot_username, tag=None):
    if not (main_chat_id and bot_username):
        return None
    from telebot import types

    from .handlers_commands import build_miniapp_button, build_startapp_param

    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(
        "🎯 Відкрити мій сет" if lang != "en" else "🎯 Open my set",
        url=f"https://t.me/{bot_username}?startapp={build_startapp_param(main_chat_id, 'decks', 'MY')}"))
    prof = build_miniapp_button(main_chat_id, lang, label="👤 Мій профіль" if lang != "en" else "👤 My profile",
                                private=True, tab="profile", player=tag) if tag else None
    if prof:
        kb.add(prof)
    return kb


def insight_lines(db, tag, p, lang, catalog):
    """Особиста аналітика КВ для середи: минулий тиждень, тренд, свої колоди, одна порада (HTML-безпечно)."""
    from . import archive_store
    from . import war_insights as wi
    from .analytics import analytics_thresholds
    from .cw_week_archive import cw_week_archive_rows

    ctag = str(p.get("clan_tag") or "").lstrip("#").upper()
    if not ctag:
        return []
    rows = cw_week_archive_rows(ctag, limit=10)
    thr = analytics_thresholds((db.get("clans") or {}).get(ctag) or {})
    weeks = wi.player_weeks(rows, tag)
    out = [html.escape(x) for x in [wi.last_week_line(rows, tag, lang)] + wi.trend_lines(weeks, thr, lang) if x]
    own = ((archive_store.own_decks_for(ctag) or {}).get("players") or {}).get(tag)
    review = wi.deck_review_lines(own, catalog, lang)
    if review:
        out += [""] + [html.escape(review[0])] + review[1:]
    tip = wi.advice(weeks, thr, lang, wednesday=True) if wi.last_week_line(rows, tag, lang) else None
    if tip:
        out += ["", html.escape(tip)]
    return out


def build(db, tag, p, lang, profile_fn, meta=None):
    """(текст, розмітка-аргументи) або None."""
    from . import archive_store, my_set

    profile = profile_fn(tag)
    if not profile or not profile.get("cards"):
        return None
    if meta is None:
        snap = archive_store.deck_meta() or {}
        past = [archive_store.season_snapshot("world", s["key"]).get("arch") or []
                for s in archive_store.season_list("world")]
        meta = ((snap.get("arch") or [])[:60], past, snap.get("catalog") or {})
    arch, past, catalog = meta
    if not arch:
        return None
    plan = my_set.plan(arch, past, my_set.own_from_profile(profile),
                       rarity_of=lambda c: str((catalog.get(str(c)) or [0, 0, "common"])[2] or "common"))
    try:
        insight = insight_lines(db, tag, p, lang, catalog)
    except Exception as e:  # noqa: BLE001 — без аналітики сет однаково корисний
        logger.debug("war_set_post: аналітика %s: %s", tag, e)
        insight = []
    text = message(p.get("name") or tag, plan, arch, catalog, lang, insight)
    ctag = str(p.get("clan_tag") or "").lstrip("#").upper()
    return (text, ((db.get("clans") or {}).get(ctag) or {}).get("main_chat_id")) if text else None


def run_due(bot, db, save_db, now_utc=None, tz_fn=None, background=True):
    """Для планувальника (кожні 30 с). Позначки — ДО надсилання: перезапуск не дасть повідомлення двічі."""
    from .clan_api import get_private_chat_ui_lang, player_api_request, setting_enabled
    from .handlers_commands import _bot_username
    from .logging_config import _get_timezone

    now_utc = now_utc or datetime.now(timezone.utc)
    due = due_users(db, now_utc, tz_fn or _get_timezone)
    if not due:
        return 0
    fired = db.setdefault(FIRED, {})
    # Позначки старші за два тижні вже нічого не стережуть — прибираємо, щоб словник не ріс вічно.
    old = (now_utc.date().toordinal() - 14)
    for k in [k for k in fired if k.count("|") == 2 and _ord(k.split("|")[1]) < old]:
        fired.pop(k, None)
    for _uid, _acc, fkey in due:
        fired[fkey] = True
    save_db(db)

    def _work():
        # З 08.10.2026 — «🎯 План на війну» (war_plan.py) + «⏰ Нагадування КВ під тебе» слідом, раз на людину.
        from .week_card import rating_rows

        username = _bot_username()
        _ratings = {}

        def rating(ctag):
            if ctag not in _ratings:
                _ratings[ctag] = rating_rows(ctag)
            return _ratings[ctag]

        sent = 0
        for uid, accounts, _fkey in due:
            lang = get_private_chat_ui_lang(uid)
            accs = accounts[:2]  # твінів більше двох — на решту вистачить застосунку
            for n, (tag, _p) in enumerate(accs):
                try:
                    # Підписник, який сам у нижній десятці, — план о 13:00 одразу з «⚠️ Ти N з M» (о 14:00 йому
                    # другого вже не шлемо, тож інакше свого місця він не побачив би; 08.10.2026, власник).
                    ctag = str((_p or {}).get("clan_tag") or "").lstrip("#").upper()
                    bottom = None
                    if ctag and setting_enabled((db.get("clans") or {}).get(ctag) or {}, "bottom_push"):
                        bottom = bottom_place(tag, (rating(ctag) or ([], None))[0])
                    if send_plan(bot, db, uid, tag, lang, player_api_request, username, rating_fn=rating,
                                 bottom=bottom, note=(n == len(accs) - 1)):
                        sent += 1
                except Exception as e:  # noqa: BLE001
                    logger.info("war_set_post: %s (%s) не отримав: %s", uid, tag, e)
                time.sleep(PAUSE_SEC)
        logger.info("war_set_post: надіслано %s", sent)

    if background:
        threading.Thread(target=_work, name="war_set_post", daemon=True).start()
    else:
        _work()
    return len(due)



def send_plan(bot, db, uid, tag, lang, profile_fn, username, bottom=None, rating_fn=None, note=True):
    """
    «🎯 План на війну» одній людині (clan_bot/war_plan.py, реліз 08.10.2026) + слідом «⏰ Нагадування КВ під
    тебе». True — пішло. Помилку Telegram віддає нагору.
    """
    import io as _io

    from . import war_plan as wp
    from . import weekly_digest as wd
    from .telegraph import page_url

    data = wp.collect(db, tag, profile_fn, lang, bottom=bottom, rating_fn=rating_fn)
    if not data:
        return False
    data["off_button"] = True
    png, index = wd._sprite()
    img = None
    if png:
        try:
            from PIL import Image

            img = Image.open(_io.BytesIO(png)).convert("RGBA")
        except Exception:  # noqa: BLE001
            img = None
    pic = wp.render(data, lang, img, index if img is not None else None)
    try:                                   # JPEG: ~4× менше за PNG — план іде всім гравцям, а не двадцятьом
        from PIL import Image

        buf = _io.BytesIO()
        Image.open(_io.BytesIO(pic)).convert("RGB").save(buf, "JPEG", quality=88, optimize=True)
        pic = buf.getvalue()
    except Exception:  # noqa: BLE001
        pass
    bot.send_photo(uid, _io.BytesIO(pic), caption=wp.caption(data, lang, status=True)[:1024], parse_mode="HTML",
                   reply_markup=wp.keyboard(data, lang, username, lambda k: page_url(db, k)))
    if note:
        text, kb = wp.reminders_note(lang)
        bot.send_message(uid, text, parse_mode="HTML", reply_markup=kb)
    return True


# Кнопка-перемикач під «Тижнем гравця» (wdg_*) і «Планом на війну» (wpl_*): червона «🔕» / зелена «🔔». Після
# натискання міняємо ЛИШЕ її, решта кнопок повідомлення лишається (08.10.2026, власник).
TOGGLE_CB = {"wdg_off": "wdg", "wdg_on": "wdg", "wpl_off": "wpl", "wpl_on": "wpl"}


def toggle_button(family, now_off, lang):
    from telebot import types

    from .button_style import DANGER, SUCCESS, styled
    from .i18n import tr

    if now_off:
        label = (tr(lang, "🔔 Надсилати звіт", "🔔 Send the report") if family == "wdg" else
                 tr(lang, "🔔 Надсилати план", "🔔 Send the plan"))
        return styled(types.InlineKeyboardButton(label, callback_data=f"{family}_on"), SUCCESS)
    label = (tr(lang, "🔕 Вимкнути", "🔕 Turn off") if family == "wdg" else
             tr(lang, "🔕 Не надсилати план", "🔕 Stop the war plan"))
    return styled(types.InlineKeyboardButton(label, callback_data=f"{family}_off"), DANGER)


def swap_toggle(markup, family, now_off, lang):
    """Та сама клавіатура, але кнопка-перемикач — у новому стані. Немає її — додаємо рядком унизу."""
    from telebot import types

    kb = types.InlineKeyboardMarkup()
    done = False
    for row in (getattr(markup, "keyboard", None) or []):
        new = []
        for b in row:
            if TOGGLE_CB.get(getattr(b, "callback_data", None) or ""):
                new.append(toggle_button(family, now_off, lang))
                done = True
            else:
                new.append(types.InlineKeyboardButton.de_json(b.to_dict()))
        if new:
            kb.row(*new)
    if not done:
        kb.row(toggle_button(family, now_off, lang))
    return kb


ON_MARK, OFF_MARK = " · ✅", " · ❌"


def swap_status(caption_html, now_off):
    """Перший рядок підпису закінчується « · ✅» / « · ❌» — стан тижневих повідомлень. Немає позначки — None."""
    if not caption_html:
        return None
    first, sep, rest = caption_html.partition("\n")
    old, new = (ON_MARK, OFF_MARK) if now_off else (OFF_MARK, ON_MARK)
    if first.endswith(old):
        return first[: -len(old)] + new + sep + rest
    if first.endswith(new):
        return caption_html
    return None


def apply_toggle(bot, call, family, now_off, lang):
    """Після «🔕» / «🔔»: підпис із ✅/❌ і кнопка-перемикач — одним редагуванням; решта кнопок лишається."""
    kb = swap_toggle(call.message.reply_markup, family, now_off, lang)
    cap = swap_status(getattr(call.message, "html_caption", None), now_off)
    try:
        if cap is not None:
            bot.edit_message_caption(cap, call.message.chat.id, call.message.message_id, parse_mode="HTML",
                                     reply_markup=kb)
        else:
            bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=kb)
    except Exception as e:  # noqa: BLE001 — «message is not modified» тощо
        logger.debug("toggle %s: %s", family, e)


def set_off(db, uid, off=True):
    """«🔕 Не надсилати план» / «🔔 Повернути» — особистий вибір людини."""
    store = db.setdefault(OFF, {})
    if off:
        store[str(uid)] = int(time.time())
    else:
        store.pop(str(uid), None)


def bottom_place(tag, rows):
    """(місце, всього), якщо гравець — у нижній десятці за тими самими правилами, що й bottom_push; інакше None."""
    from .bottom_push import pick_bottom
    from .cw_excuse import get_cw_excuse

    for place, total, r in pick_bottom(rows, excused=lambda t: bool(get_cw_excuse(t))):
        if str(r.get("tag") or "").lstrip("#").upper() == tag:
            return place, total
    return None


def got_plan_today(db, uid, now_utc=None):
    """Людина вже отримала план у цю середу о 13:00 (підписник) — нижня десятка о 14:00 не дублює."""
    now_utc = now_utc or datetime.now(timezone.utc)
    days = {now_utc.date().isoformat(), (now_utc.date().fromordinal(now_utc.date().toordinal() - 1)).isoformat()}
    return any(f"{uid}|{d}|warset" in (db.get(FIRED) or {}) for d in days)


def _ord(iso_date):
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").date().toordinal()
    except ValueError:
        return 0
