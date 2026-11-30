"""
Нагадування в особисті повідомлення (концепція — docs/reminders-concept.md).

Крок 1: разова розсилка від сорука — команда /remind і кнопка під /check.
Персональних розкладів гравців тут ще немає, вони будуть окремо.

Головне обмеження: бот НЕ МОЖЕ написати першим тому, хто не відкривав із ним
діалог. Це правило Telegram, обійти нічим не можна. Тому «кому не дійшло» —
не додаткова зручність, а обов'язкова частина звіту: без неї сорук думає, що
нагадування отримали всі.
"""

import html
import time

from telebot import types
from .button_style import DANGER, PRIMARY, SUCCESS, styled
from telebot.apihelper import ApiTelegramException

from .clan_api import is_module_enabled, normalize_tag
from .config_runtime import bot
from .cw_rollover import cw_day_end_local_hm, format_cw_time_left
from .display_names import escape_player_name_html, normalize_player_display_name
from .i18n import tr
from .logging_config import is_cw_training_effective, logger
from .sync_cw import get_cw_race_stats_data, get_debtors_info
from .templates_db import db, save_db

# Пауза між повідомленнями: Telegram тримає ~30 на секунду, беремо із запасом.
DM_SEND_PAUSE_SEC = 0.05
# Скільки імен недосяжних показувати списком, решта — числом.
DM_REPORT_NAMES_LIMIT = 8
# Не турбувати одного гравця частіше — захист від подвійного натискання кнопки.
DM_MIN_RESEND_SEC = 15 * 60

# Причини недоставки. no_dialog виправляється запрошенням, решта — ні.
DM_FAIL_NO_DIALOG = "no_dialog"
DM_FAIL_BLOCKED = "blocked"
DM_FAIL_OTHER = "other"

# Payload для deep link: t.me/<бот>?start=cw_remind
DM_START_PAYLOAD = "cw_remind"


def _classify_send_error(e):
    """
    Чому не вдалося написати в ЛС.

    Telegram не має окремих кодів для «не починав діалог» і «заблокував» —
    обидва прилітають як 403/400 з різним description, тому дивимось текст.
    """
    desc = str(getattr(e, "description", "") or e).lower()
    if "blocked" in desc or "user is deactivated" in desc:
        return DM_FAIL_BLOCKED
    if "chat not found" in desc or "can't initiate conversation" in desc:
        return DM_FAIL_NO_DIALOG
    if "bot can't send messages to bots" in desc:
        return DM_FAIL_OTHER
    return DM_FAIL_OTHER


def mark_dm_unreachable(user_id, reason, player_tag=None):
    """Запам'ятати, що гравцю не вдалося написати — щоб не довбати його щоразу."""
    if not user_id:
        return
    store = db.setdefault("dm_unreachable", {})
    store[str(user_id)] = {
        "reason": reason,
        "ts": int(time.time()),
        "player_tag": normalize_tag(player_tag) if player_tag else None,
    }


def clear_dm_unreachable(user_id):
    """Гравець відкрив діалог — знімаємо позначку."""
    if not user_id:
        return False
    store = db.get("dm_unreachable") or {}
    if str(user_id) in store:
        store.pop(str(user_id), None)
        db["dm_unreachable"] = store
        save_db(db)
        return True
    return False


def dm_unreachable_reason(user_id):
    rec = (db.get("dm_unreachable") or {}).get(str(user_id))
    return (rec or {}).get("reason")


def _sent_keys(user_id, player_tags):
    """
    Ключі паузи «вже писали» — людина І ігровий акаунт, а не лише людина.

    Доти пауза стояла на людину, і в того, хто має два акаунти (12 людей зі 213,
    заміряно 13.09.2026), друге нагадування тихо з'їдалось: той самий Telegram
    уже «отримав» перше. У звіті твін виглядав «пропущеним», а людина так і не
    дізнавалась про його борг. Так само, коли акаунти в РІЗНИХ кланах: у кланів
    ті самі години перевірки, і розсилка другого клану приходила в паузу.
    """
    if isinstance(player_tags, (list, tuple, set)):
        tags = [normalize_tag(t) for t in player_tags if t]
    else:
        tags = [normalize_tag(player_tags)] if player_tags else []
    return [f"{user_id}|{t}" for t in tags] or [str(user_id)]


def _recently_sent(user_id, player_tags=None):
    """Уже писали про ВСІ ці акаунти за останні 15 хв."""
    store = db.get("dm_last_sent") or {}
    now = int(time.time())
    return all(now - int(store.get(k) or 0) < DM_MIN_RESEND_SEC
               for k in _sent_keys(user_id, player_tags))


def _mark_sent(user_id, player_tags=None):
    store = db.setdefault("dm_last_sent", {})
    now = int(time.time())
    # Позначка потрібна рівно на 15 хвилин — старші викидаємо тут же, інакше
    # ключ на кожен акаунт ріс би в базі вічно.
    for k in [k for k, ts in store.items() if now - int(ts or 0) >= DM_MIN_RESEND_SEC]:
        store.pop(k, None)
    for k in _sent_keys(user_id, player_tags):
        store[k] = now


def link_player_by_username(user):
    """
    Прив'язати гравця за @username, коли він відкрив діалог по запрошенню.

    Без цього той, у кого взагалі немає прив'язки, лишався б недосяжним і ПІСЛЯ
    натискання запрошення: діалог відкрито, а бот не знає, котрий це гравець.
    Наявний backfill сюди не годиться — він працює лише в груповому чаті, де є
    прив'язка чат→клан, а тут приват.

    Один акаунт Telegram буває власником кількох ігрових — прив'язуємо всі збіги.
    """
    uname = (getattr(user, "username", "") or "").strip().lstrip("@").lower()
    if not uname or not getattr(user, "id", None):
        return 0
    uid = int(user.id)
    db.setdefault("users_cache", {})[uname] = uid
    linked = 0
    for p in (db.get("players") or {}).values():
        if not p or not p.get("in_clan"):
            continue
        if str(p.get("tg") or "").strip().lstrip("@").lower() != uname:
            continue
        if p.get("telegram_user_id") != uid:
            p["telegram_user_id"] = uid
            linked += 1
    if linked:
        save_db(db)
    return linked


def bot_deep_link(payload=DM_START_PAYLOAD):
    """Посилання, що відкриває діалог із ботом одним дотиком. None, якщо API мовчить."""
    try:
        username = (bot.get_me().username or "").strip()
    except Exception as e:
        logger.debug("bot_deep_link: get_me не вдався: %s", e)
        return None
    if not username:
        return None
    return f"https://t.me/{username}?start={payload}"


def cw_is_training_now(clan_tag, conf):
    """
    Чи зараз тренувальні дні. None — API не відповів.

    Перевірка обов'язкова: у тренувальні дні decksUsedToday у ВСІХ нулі, тому
    без неї боржниками виглядає весь клан і розсилка йде всім підряд.
    """
    try:
        _, _, is_training_api, _, _, _, is_colosseum_week = get_cw_race_stats_data(
            clan_tag=normalize_tag(clan_tag)
        )
    except Exception as e:
        logger.debug("cw_is_training_now: %s", e)
        return None
    return bool(is_cw_training_effective(is_training_api, is_colosseum_week, conf))


def _dedupe_keep_order(names):
    """Один Telegram-акаунт буває прив'язаний до кількох ігрових — у звіті це дублі."""
    seen, out = set(), []
    for n in names:
        key = str(n).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(n)
    return out


def remind_audience(clan_tag):
    """
    Кому бот може написати, а кому ні — за тим, що вже відомо, БЕЗ жодної відправки.

    Точні дані про недосяжність з'являються лише після реальної спроби, тому
    поки гравця не пробували — він рахується досяжним. Тобто це оцінка, і
    називати її в тексті треба саме так.
    """
    norm = normalize_tag(clan_tag)
    unreach = db.get("dm_unreachable") or {}
    out = {"reachable": [], "no_dialog": [], "blocked": [], "no_link": []}
    for tag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan"):
            continue
        if normalize_tag(p.get("clan_tag") or "") != norm:
            continue
        # Ім'я — без кольорової розмітки гри: «<c2>Trotil» потрапляв у запрошення як є.
        who = str(p.get("tg") or "").strip() or normalize_player_display_name(p.get("name") or tag)
        if who and not who.startswith("@") and p.get("tg"):
            who = f"@{who}"
        uid = p.get("telegram_user_id")
        if not uid:
            out["no_link"].append(who)
            continue
        reason = (unreach.get(str(uid)) or {}).get("reason")
        if reason == DM_FAIL_BLOCKED:
            out["blocked"].append(who)
        elif reason == DM_FAIL_NO_DIALOG:
            out["no_dialog"].append(who)
        else:
            out["reachable"].append(who)
    for k in out:
        out[k] = _dedupe_keep_order(out[k])
    return out


def format_remind_preview(audience, lang, is_training):
    """Екран /remind: скільки бот дістане, скільки ні — і тільки потім кнопки."""
    unreachable = len(audience["no_dialog"]) + len(audience["no_link"])
    lines = [
        tr(lang, "📩 <b>НАГАДУВАННЯ В ЛС</b>", "📩 <b>DM REMINDERS</b>"),
        "",
        tr(
            lang,
            f"✅ Бот може написати: <b>{len(audience['reachable'])}</b>",
            f"✅ The bot can message: <b>{len(audience['reachable'])}</b>",
        ),
        tr(
            lang,
            f"📵 Не почали діалог або без прив'язки: <b>{unreachable}</b>",
            f"📵 No chat with the bot or not linked: <b>{unreachable}</b>",
        ),
    ]
    if audience["blocked"]:
        lines.append(
            tr(
                lang,
                f"🚫 Заблокували бота: <b>{len(audience['blocked'])}</b>",
                f"🚫 Blocked the bot: <b>{len(audience['blocked'])}</b>",
            )
        )
    lines.append("")
    if is_training:
        lines.append(
            tr(
                lang,
                "🗓️ <b>Зараз тренувальні дні</b> — нагадувати про колоди нема про що, "
                "кнопка КВ вимкнена. Захист поставити можна вже зараз.",
                "🗓️ <b>Training days are on</b> — nothing to remind about decks, the CW "
                "button is off. Defense can already be set.",
            )
        )
    elif is_training is None:
        lines.append(
            tr(
                lang,
                "⚠️ API не відповів — не видно, чи йде КВ. Кнопка КВ вимкнена.",
                "⚠️ The API did not respond — CW state unknown. The CW button is off.",
            )
        )
    lines.append(
        tr(
            lang,
            "<i>Це оцінка за наявними даними: чи дійшло насправді, видно лише після "
            "відправки.</i>",
            "<i>This is an estimate from known data: real delivery is only visible after "
            "sending.</i>",
        )
    )
    return "\n".join(lines)


def build_defense_reminder_text(idx, player, conf, clan_tag, lang):
    """Нагадування про захист. Головна цінність — номер у списку."""
    name = escape_player_name_html(player.get("name") or player.get("tag") or "")
    clan_name = html.escape(str((conf or {}).get("name") or f"#{clan_tag}"))
    head = tr(
        lang,
        f"🛡 <b>{name}</b>, постав захист на корабель клану <b>{clan_name}</b>.",
        f"🛡 <b>{name}</b>, set boat defense for <b>{clan_name}</b>.",
    )
    place = tr(
        lang,
        f"Ти <b>№{idx}</b> у списку захисту.",
        f"You are <b>#{idx}</b> in the defense list.",
    )
    note = tr(
        lang,
        "Не знаєш, що ставити — тисни <b>Приклад захисту</b> нижче, і бот скине "
        "готовий шаблон сюди.\n"
        "<i>Якщо щось незрозуміло — питай сорука в чаті клану.</i>",
        "Not sure what to place — tap <b>Defense sample</b> below and the bot will "
        "send a ready template here.\n"
        "<i>Still unclear — ask the staff in the clan chat.</i>",
    )
    return "\n".join((head, place, "", note))


def build_defense_reminder_markup(lang):
    """Та сама кнопка, що під /defense у чаті — гайд приходить у ці ж особисті."""
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "🛡 Приклад захисту", "🛡 Defense sample"),
            callback_data="defense_guide",
        )
    )
    return markup


def build_cw_reminder_text(row, conf, clan_tag, lang):
    """
    Текст нагадування конкретному гравцю.

    Персональний, а не загальний: людина має бачити свій стан, інакше це нічим
    не краще за черговий тег у групі.
    """
    name = escape_player_name_html(row.get("name") or row.get("tag") or "")
    used = int(row.get("used") or 0)
    left = max(0, 4 - used)
    clan_name = html.escape(str((conf or {}).get("name") or f"#{clan_tag}"))
    try:
        rh, rm = cw_day_end_local_hm(conf, clan_tag)
        deadline = f"{int(rh):02d}:{int(rm):02d}"
    except Exception:
        deadline = None

    head = tr(
        lang,
        f"⚔️ <b>{name}</b>, у клані <b>{clan_name}</b> йде КВ.",
        f"⚔️ <b>{name}</b>, clan war is on in <b>{clan_name}</b>.",
    )
    body = tr(
        lang,
        f"Відіграно колод: <b>{used}/4</b>. Залишилось: <b>{left}</b>.",
        f"Decks played: <b>{used}/4</b>. Left: <b>{left}</b>.",
    )
    tail, note = _cw_reminder_tail(conf, clan_tag, lang, deadline)
    return "\n".join(x for x in (head, body, _streak_line(row.get("tag"), left, lang), tail, "", note) if x)


def _streak_line(tag, left, lang):
    """
    🔥 у нагадуванні (clan_bot/cw_streak.py): страх загубити серію мотивує сильніше за будь-яке
    «не забудь». Немає вогника — рядка немає: «у тебе 0» нікого не мотивує.
    """
    from . import cw_streak

    n = cw_streak.get(db, tag)
    if n <= 0:
        return ""
    return tr(lang, f"🔥 Твій вогник: <b>{cw_streak.days_uk(n, battle=True)}</b> поспіль — ще {left}, і він не згасне!",
              f"🔥 Your streak: <b>{n}</b> battle days in a row — {left} more and it stays alive!")


def build_cw_reminder_text_multi(rows, conf, clan_tag, lang):
    """
    Одне нагадування на людину з кількома акаунтами-боржниками в клані.

    Окремими повідомленнями це було б два майже однакові тексти поспіль, і з
    першого не видно, що є другий. Тут кожен акаунт — рядком зі своїм рахунком.
    """
    clan_name = html.escape(str((conf or {}).get("name") or f"#{clan_tag}"))
    try:
        rh, rm = cw_day_end_local_hm(conf, clan_tag)
        deadline = f"{int(rh):02d}:{int(rm):02d}"
    except Exception:
        deadline = None
    head = tr(
        lang,
        f"⚔️ У клані <b>{clan_name}</b> йде КВ. Твої акаунти ще не відіграли:",
        f"⚔️ Clan war is on in <b>{clan_name}</b>. Your accounts still have decks:",
    )
    lines = []
    for row in rows:
        name = escape_player_name_html(row.get("name") or row.get("tag") or "")
        used = int(row.get("used") or 0)
        from . import cw_streak

        fire = cw_streak.label(cw_streak.get(db, row.get("tag")))
        lines.append(tr(
            lang,
            f"• <b>{name}</b> — <b>{used}/4</b>, лишилось {max(0, 4 - used)}",
            f"• <b>{name}</b> — <b>{used}/4</b>, {max(0, 4 - used)} left",
        ) + (f" · {fire}" if fire else ""))
    tail, note = _cw_reminder_tail(conf, clan_tag, lang, deadline, multi=True)
    return "\n".join(x for x in (head, "\n".join(lines), tail, "", note) if x)


def _cw_reminder_tail(conf, clan_tag, lang, deadline, multi=False):
    """Кінець бойового дня й підказка про /причина — спільні для обох текстів."""
    # Час кінця плюс скільки лишилось. Сам по собі «12:30» людина мусить
    # перерахувати в голові, ще й памʼятаючи часовий пояс клану, — а
    # нагадування пишуться саме для того, щоб вона пішла грати, а не звірялась.
    try:
        left = format_cw_time_left(conf, clan_tag, lang)
    except Exception:  # noqa: BLE001
        left = None
    tail = (
        tr(
            lang,
            f"Бойовий день закінчується о <b>{deadline}</b>"
            + (f" — лишилось <b>{left}</b>." if left else "."),
            f"The battle day ends at <b>{deadline}</b>"
            + (f" — <b>{left}</b> left." if left else "."),
        )
        if deadline
        else ""
    )
    note = tr(
        lang,
        "<i>Не можеш відіграти — напиши сюди <code>/причина</code> і вкажи, чому.</i>"
        + (" <i>Бот спитає, для якого акаунта.</i>" if multi else ""),
        "<i>Can't play — send <code>/reason</code> here and say why.</i>"
        + (" <i>The bot will ask which account.</i>" if multi else ""),
    )
    return tail, note


# --- rich-версії нагадувань (17.11.2026, clan_bot/rich.py) --------------------------------------------------
# Ті самі дані, що в текстах вище, але нативною табличкою: колоди смужкою, кінець дня — <tg-time>, тож Telegram
# показує його в годиннику самої людини й рахує «через 3 год». Telegram відмовив — іде звичайний текст.

def _deadline_unix(conf, clan_tag):
    try:
        from .cw_rollover import cw_time_left_minutes

        return int(time.time() // 60 * 60 + int(cw_time_left_minutes(conf, clan_tag)) * 60)
    except Exception:  # noqa: BLE001
        return None


def _deadline_cell(conf, clan_tag, lang):
    ts = _deadline_unix(conf, clan_tag)
    if not ts:
        return None
    try:
        rh, rm = cw_day_end_local_hm(conf, clan_tag)
        hm = f"{int(rh):02d}:{int(rm):02d}"
    except Exception:  # noqa: BLE001
        hm = ""
    left = ""
    try:
        left = format_cw_time_left(conf, clan_tag, lang)
    except Exception:  # noqa: BLE001
        pass
    return (f'<b><tg-time unix="{ts}" format="t">{hm}</tg-time></b> · '
            f'<tg-time unix="{ts}" format="r">{tr(lang, "лишилось", "left")} {left}</tg-time>')


def build_cw_reminder_rich(rows, conf, clan_tag, lang):
    """Нагадування про колоди КВ як rich-повідомлення: один акаунт — табличка стану, кілька — рядок на акаунт."""
    from . import cw_streak, rich

    clan_name = html.escape(str((conf or {}).get("name") or f"#{clan_tag}"))
    dl = _deadline_cell(conf, clan_tag, lang)
    if len(rows) == 1:
        row = rows[0]
        name = escape_player_name_html(row.get("name") or row.get("tag") or "")
        used = int(row.get("used") or 0)
        left = max(0, 4 - used)
        out = [f"<h3>⚔️ {name}, {tr(lang, 'йде КВ', 'war is on')}</h3>", f"<p>{clan_name}</p>"]
        trs = [[tr(lang, "Колоди сьогодні", "Decks today"), f"<b>{used}/4</b> {rich.bar(used, 4, 4)}"],
               [tr(lang, "Лишилось", "Left"), f"<b>{left}</b>"]]
        if dl:
            trs.append([tr(lang, "Кінець дня", "Day ends"), dl])
        n = cw_streak.get(db, row.get("tag"))
        if n > 0:
            trs.append([tr(lang, "Вогник", "Streak"),
                        tr(lang, f"🔥 <b>{cw_streak.days_uk(n, battle=True)}</b> поспіль — ще {left}, і не згасне",
                           f"🔥 <b>{n}</b> days in a row — {left} more keeps it alive")])
        out.append(rich.table(None, trs))
    else:
        out = [f"<h3>⚔️ {tr(lang, 'Йде КВ', 'War is on')} · {clan_name}</h3>",
               f"<p>{tr(lang, 'Твої акаунти ще не відіграли:', 'Your accounts still have decks:')}</p>"]
        trs = []
        for row in rows:
            used = int(row.get("used") or 0)
            fire = cw_streak.label(cw_streak.get(db, row.get("tag")))
            trs.append([f"<b>{escape_player_name_html(row.get('name') or row.get('tag') or '')}</b>",
                        f"<b>{used}/4</b> {rich.bar(used, 4, 4)}", fire or ""])
        out.append(rich.table([tr(lang, "Акаунт", "Account"), tr(lang, "Колоди", "Decks"), "🔥"], trs))
        if dl:
            out.append(f"<p>{tr(lang, 'Кінець дня', 'Day ends')}: {dl}</p>")
    out.append("<footer>" + tr(lang, "Не можеш відіграти — напиши сюди /причина і вкажи, чому."
                                     + (" Бот спитає, для якого акаунта." if len(rows) > 1 else ""),
                               "Can't play — send /reason here and say why."
                               + (" The bot will ask which account." if len(rows) > 1 else "")) + "</footer>")
    return "".join(out)


def build_defense_reminder_rich(idx, player, conf, clan_tag, lang):
    """Нагадування про захист як rich: номер у списку — головне, крупно."""
    from . import rich

    name = escape_player_name_html(player.get("name") or player.get("tag") or "")
    clan_name = html.escape(str((conf or {}).get("name") or f"#{clan_tag}"))
    trs = [[tr(lang, "Клан", "Clan"), f"<b>{clan_name}</b>"],
           [tr(lang, "Твоє місце в списку", "Your place in the list"), f"<b>№{idx}</b>"]]
    try:
        from .handlers_commands import defense_slot_points

        pts = defense_slot_points(idx)
        if pts:
            trs.append([tr(lang, "Очки за місце", "Points for the slot"), f"<b>{pts}</b>"])
    except Exception:  # noqa: BLE001
        pass
    return (f"<h3>🛡 {name}, {tr(lang, 'постав захист на корабель', 'set the boat defense')}</h3>"
            + rich.table(None, trs)
            + "<p>" + tr(lang, "Не знаєш, що ставити — тисни <b>🛡 Приклад захисту</b> нижче, і бот скине готовий шаблон.",
                         "Not sure what to place — tap <b>🛡 Defense sample</b> below for a ready template.") + "</p>"
            + "<footer>" + tr(lang, "Щось незрозуміло — питай сорука в чаті клану.",
                              "Still unclear — ask the staff in the clan chat.") + "</footer>")


def send_cw_reminders(clan_tag, conf, lang, only=None):
    """
    Пише боржникам КВ в особисті. Повертає звіт для сорука.

    `only` — теги, яких обрав сорук галочками в застосунку. Решта правил та
    сама: боржник має бути боржником на мить розсилки (відіграв, поки заявка
    йшла, — не пишемо), причина й 15 хвилин так само пропускають.

    Кого пропускаємо і чому:
    - хто подав /причина — він уже попередив, друге нагадування зайве;
    - хто не прив'язаний до Telegram — писати нікому;
    - кому писали останні 15 хв — захист від подвійного натискання кнопки.
    Хто відіграв 3/4 — нагадуємо: недограна колода це недограна колода.
    """
    norm = normalize_tag(clan_tag)
    # Друга лінія оборони: навіть якщо кнопку якось натиснули в тренувальний день,
    # розсилка не піде. У тренувальні дні decksUsedToday нульові у всіх, і без цієї
    # перевірки боржниками виглядає весь клан.
    if cw_is_training_now(norm, conf) is not False:
        return "training"
    _, _, _, _, _, _, rows = get_debtors_info(clan_tag=norm)
    if rows is None:
        return None

    report = _new_report()
    wanted = {normalize_tag(t) for t in only} if only is not None else None

    def _who(row):
        handle = str(row.get("tg") or "").strip()
        if handle:
            return handle if handle.startswith("@") else f"@{handle}"
        return normalize_player_display_name(row.get("name") or row.get("tag") or "?")

    # Людина з кількома акаунтами-боржниками отримує ОДНЕ повідомлення про всі.
    # Порядок — як у списку боржників; людину ставимо туди, де її перший акаунт.
    by_user, order = {}, []
    for row in rows:
        if wanted is not None and normalize_tag(row.get("tag")) not in wanted:
            continue
        if row.get("has_excuse"):
            report["skipped_excuse"] += 1
            continue
        uid = row.get("telegram_user_id")
        if not uid:
            _deliver(report, None, _who(row), row.get("tag"), "")
            continue
        from . import main_account

        if main_account.is_secondary(db, uid, row.get("tag")):
            report["skipped_secondary"] = report.get("skipped_secondary", 0) + 1
            continue  # ⭐ людина обрала інший акаунт основним (clan_bot/main_account.py)
        if uid not in by_user:
            by_user[uid] = []
            order.append(uid)
        by_user[uid].append(row)

    for uid in order:
        mine = by_user[uid]
        if len(mine) == 1:
            text = build_cw_reminder_text(mine[0], conf, norm, lang)
        else:
            text = build_cw_reminder_text_multi(mine, conf, norm, lang)
        _deliver(report, uid, _who(mine[0]), [r.get("tag") for r in mine], text,
                 rich_html=build_cw_reminder_rich(mine, conf, norm, lang))

    _finish_report(report)
    return report


def _new_report():
    return {
        "sent": 0,
        "skipped_excuse": 0,
        "skipped_recent": 0,
        "no_link": [],
        "failed": {DM_FAIL_NO_DIALOG: [], DM_FAIL_BLOCKED: [], DM_FAIL_OTHER: []},
    }


def _deliver(report, uid, who, player_tag, text, markup=None, rich_html=None):
    """
    Одне повідомлення в ЛС із класифікацією збою.

    Спільна для КВ і захисту: якби кожна розсилка мала власну обробку помилок,
    вони б розійшлися, і звіти показували б різне для тієї самої причини.
    """
    if not uid:
        report["no_link"].append(who)
        return
    if _recently_sent(uid, player_tag):
        report["skipped_recent"] += 1
        return
    try:
        if rich_html:
            # rich-повідомлення; Telegram відмовив (400) — той самий текст звичайним; 403 — як і доти, нижче.
            from . import rich

            rich.send(bot, int(uid), rich_html, reply_markup=markup, db=db,
                      fallback=lambda: bot.send_message(int(uid), text, parse_mode="HTML", reply_markup=markup))
        else:
            bot.send_message(int(uid), text, parse_mode="HTML", reply_markup=markup)
    except ApiTelegramException as e:
        reason = _classify_send_error(e)
        report["failed"][reason].append(who)
        first_tag = player_tag[0] if isinstance(player_tag, (list, tuple)) and player_tag else player_tag
        mark_dm_unreachable(uid, reason, first_tag)
        logger.info(
            "dm_reminders: %s не отримав нагадування (%s): %s",
            player_tag,
            reason,
            getattr(e, "description", e),
        )
    except Exception as e:
        report["failed"][DM_FAIL_OTHER].append(who)
        logger.warning("dm_reminders: несподівана помилка для %s: %s", player_tag, e)
    else:
        report["sent"] += 1
        _mark_sent(uid, player_tag)
        clear_dm_unreachable(uid)
    time.sleep(DM_SEND_PAUSE_SEC)


def _finish_report(report):
    report["no_link"] = _dedupe_keep_order(report["no_link"])
    for k in report["failed"]:
        report["failed"][k] = _dedupe_keep_order(report["failed"][k])
    try:
        save_db(db)
    except Exception as e:
        logger.warning("dm_reminders: save_db не вдався: %s", e)


def send_defense_reminders(clan_tag, conf, lang):
    """
    Пише в ЛС тим, хто в списку захисту клану — з їхнім номером у списку.

    Беремо той самий залочений топ-15, що показує /defense: номер у нагадуванні
    мусить збігатися з номером у чаті, інакше гравець не зрозуміє, про що мова.
    Пишемо всьому списку: хто вже поставив захист, бот напевно не знає — позначки
    в меню відбору ставлять руками й не завжди.
    """
    from .handlers_commands import _get_locked_defense_roster  # пізній: цикл імпорту

    norm = normalize_tag(clan_tag)
    roster, _week_key = _get_locked_defense_roster(norm)
    if roster is None:
        return None
    report = _new_report()
    players = db.get("players") or {}
    for idx, player in enumerate(roster, 1):
        ptag = normalize_tag(player.get("tag") or "")
        p_db = players.get(ptag) or {}
        who = player.get("tg_handle") or player.get("name") or ptag
        _deliver(
            report,
            p_db.get("telegram_user_id"),
            who,
            ptag,
            build_defense_reminder_text(idx, player, conf, norm, lang),
            markup=build_defense_reminder_markup(lang),
            rich_html=build_defense_reminder_rich(idx, player, conf, norm, lang),
        )
    _finish_report(report)
    return report


def _names_line(names, lang, limit=DM_REPORT_NAMES_LIMIT):
    """
    Імена рядком. `limit=None` — усі, без скорочення.

    У звіті соруку обрізаємо: там це довідка «кого не дістали», і півсотні імен
    зробили б її нечитабельною. У запрошенні в чат — навпаки, показуємо всіх:
    сенс того повідомлення саме в тому, щоб кожен @юзернейм став справжньою
    згадкою й людина отримала сповіщення. «…ще 14» означало рівно те, що ті
    14 нічого не побачать і кликати їх доведеться вдруге.
    """
    shown = [html.escape(str(n))
             for n in (names if limit is None else names[:limit])]
    line = ", ".join(shown)
    rest = len(names) - len(shown)
    if rest > 0:
        line += tr(lang, f", ще {rest}", f", and {rest} more")
    return line


def format_reminder_report(report, lang, invite_possible, kind="cw"):
    """Звіт соруку: що сталося і, головне, з ким він може щось зробити."""
    title = (
        tr(lang, "🛡 <b>НАГАДУВАННЯ ПРО ЗАХИСТ</b>", "🛡 <b>DEFENSE REMINDERS</b>")
        if kind == "defense"
        else tr(lang, "⚔️ <b>НАГАДУВАННЯ ПРО КОЛОДИ КВ</b>", "⚔️ <b>CW DECK REMINDERS</b>")
    )
    lines = [title, ""]
    lines.append(
        tr(lang, f"✅ Дійшло: <b>{report['sent']}</b>", f"✅ Delivered: <b>{report['sent']}</b>")
    )
    if report["skipped_excuse"]:
        lines.append(
            tr(
                lang,
                f"📝 Пропущено з причиною: <b>{report['skipped_excuse']}</b>",
                f"📝 Skipped (have a reason): <b>{report['skipped_excuse']}</b>",
            )
        )
    if report["skipped_recent"]:
        lines.append(
            tr(
                lang,
                f"⏳ Уже писали останні 15 хв: <b>{report['skipped_recent']}</b>",
                f"⏳ Already messaged in the last 15 min: <b>{report['skipped_recent']}</b>",
            )
        )

    no_dialog = report["failed"][DM_FAIL_NO_DIALOG]
    blocked = report["failed"][DM_FAIL_BLOCKED]
    other = report["failed"][DM_FAIL_OTHER]
    no_link = report["no_link"]

    # Недосяжні через відсутній діалог і через відсутню прив'язку — різні проблеми,
    # але лагодяться однаково: людина має відкрити діалог із ботом.
    unreachable = list(no_dialog) + list(no_link)
    if unreachable:
        lines.append("")
        lines.append(
            tr(
                lang,
                f"📵 Не дійшло — ще не починали діалог із ботом: <b>{len(unreachable)}</b>",
                f"📵 Not delivered — never started a chat with the bot: <b>{len(unreachable)}</b>",
            )
        )
        lines.append(f"   {_names_line(unreachable, lang)}")
    if blocked:
        lines.append("")
        lines.append(
            tr(
                lang,
                f"🚫 Заблокували бота: <b>{len(blocked)}</b>",
                f"🚫 Blocked the bot: <b>{len(blocked)}</b>",
            )
        )
        lines.append(f"   {_names_line(blocked, lang)}")
    if other:
        lines.append("")
        lines.append(
            tr(
                lang,
                f"⚠️ Не вдалося з інших причин: <b>{len(other)}</b>",
                f"⚠️ Failed for other reasons: <b>{len(other)}</b>",
            )
        )
        lines.append(f"   {_names_line(other, lang)}")

    if unreachable and invite_possible:
        lines.append("")
        lines.append(
            tr(
                lang,
                "<i>Кнопка нижче кине в чат запрошення — їм достатньо тицьнути по ньому.</i>",
                "<i>The button below posts an invite in the chat — one tap is enough for them.</i>",
            )
        )
    return "\n".join(lines)


def build_invite_markup(lang, deep_link):
    markup = types.InlineKeyboardMarkup()
    markup.add(styled(
        types.InlineKeyboardButton(
            tr(lang, "🎮 Це я — прив'язати акаунт", "🎮 That's me — link my account"),
            url=deep_link,
        ), PRIMARY))
    return markup


# Скільки людей тегаємо одним повідомленням запрошення (так хоче користувач, 26.09.2026):
# коротке повідомлення з 7 згадками читають, а стіну з 25 — гортають.
INVITE_CHUNK = 7


def build_invite_messages(unreachable_names, blocked_names, lang):
    """
    Запрошення в чат для тих, кого бот не дістає: [(текст, чи ставити кнопку «Це я»), …].

    По INVITE_CHUNK згадок на повідомлення, у кожному свій заклик: людина бачить сповіщення
    саме про те повідомлення, де її тегнули, і кнопка має бути під ним. Заблокованим — інший
    заклик: їм треба не почати діалог, а розблокувати бота.

    @юзернейм у тексті Telegram сам робить справжньою згадкою — людина отримає сповіщення,
    навіть якщо бот не знає її числового id. А в кого @юзернейма немає, стоїть ІГРОВЕ ім'я:
    воно нікого не сповістить. Тому їх — окремим рядком «покликати нічим», наприкінці:
    інакше сорук вважав би, що покликано всіх.
    """
    def split(names):
        names = list(names or [])
        return ([n for n in names if str(n).startswith("@")],
                [n for n in names if not str(n).startswith("@")])

    tagged, untagged = split(unreachable_names)
    btagged, buntagged = split(blocked_names)
    heads = (
        (tr(lang,
            "🔔 <b>Напишіть боту — сам він вам написати не може</b>\n"
            "Тицьніть «🎮 Це я — прив'язати акаунт» нижче: бот відкриє з вами діалог і попросить "
            "ваш тег із гри. Покаже акаунт — підтвердіть «✅ Так, це я». Після цього зможете "
            "налаштувати, о котрій бот нагадуватиме про КВ особисто, а не тегом у чаті.",
            "🔔 <b>Message the bot — it can't message you first</b>\n"
            "Tap “🎮 That's me — link my account” below: the bot opens a chat with you and asks for "
            "your in-game tag. It shows the account — confirm with “✅ Yes, that's me”. Then you can "
            "set when the bot reminds you about CW privately instead of tagging you here."), tagged),
        (tr(lang,
            "🚫 <b>Ви заблокували бота</b>\n"
            "Відкрийте його кнопкою нижче й натисніть «Розблокувати» — інакше він не зможе "
            "нагадати вам про КВ.",
            "🚫 <b>You blocked the bot</b>\n"
            "Open it with the button below and tap “Unblock” — otherwise it can't remind you "
            "about CW."), btagged),
    )
    out = []
    for head, group in heads:
        for i in range(0, len(group), INVITE_CHUNK):
            out.append((head + "\n\n" + _names_line(group[i:i + INVITE_CHUNK], lang, limit=None), True))
    plain = untagged + buntagged
    if plain:
        who = _names_line(plain, lang, limit=None)
        out.append((tr(
            lang,
            "⚠️ Цих покликати нічим — у них немає @юзернейма в Telegram, тож шукати доведеться "
            "вручну: " + who,
            "⚠️ These cannot be pinged — they have no Telegram @username, so you will have to "
            "find them by hand: " + who,
        ), False))
    return out


# --- Персональні нагадування: гравець налаштовує собі сам (концепція, розділ 2B) ---

DM_KIND_CW = "cw"
DM_KIND_DEFENSE = "defense"
DM_PREF_KINDS = (DM_KIND_CW, DM_KIND_DEFENSE)
# Години цілі, тому будь-які дві різні вже розділені щонайменше годиною —
# правило «мінімум година між нагадуваннями» виконується саме вибором сітки.
DM_PREF_MIN_PER_DAY = 2
DM_PREF_MAX_PER_DAY = 6


def get_dm_prefs(user_id):
    """Налаштування гравця. Відсутні = все вимкнено (нікого не турбуємо без згоди)."""
    rec = (db.get("dm_prefs") or {}).get(str(user_id)) or {}
    out = {}
    # rec міг прийти з нашою ж службовою міткою — читаємо лише відомі ключі.
    for kind in DM_PREF_KINDS:
        part = rec.get(kind) or {}
        hours = sorted({int(h) for h in (part.get("hours") or []) if 0 <= int(h) <= 23})
        out[kind] = {
            "enabled": bool(part.get("enabled")),
            "hours": hours,
            # Гравець попросив не чіпати його тегом у спільному чаті. Типово
            # False: мовчазна відмова від чату — не те, що вмикають за людину.
            "no_chat_tag": bool(part.get("no_chat_tag")),
        }
    return out


def _save_dm_prefs(user_id, prefs):
    store = db.setdefault("dm_prefs", {})
    store[str(user_id)] = {
        kind: {
            "enabled": bool(prefs[kind]["enabled"]),
            "hours": list(prefs[kind]["hours"]),
            "no_chat_tag": bool(prefs[kind].get("no_chat_tag")),
        }
        for kind in DM_PREF_KINDS
    }
    save_db(db)


def toggle_dm_pref_no_chat_tag(user_id, kind, value):
    """Перемикає «не тегати в чаті» для цього виду нагадувань."""
    prefs = get_dm_prefs(user_id)
    prefs[kind]["no_chat_tag"] = bool(value)
    _save_dm_prefs(user_id, prefs)
    return prefs


def dm_pref_skips_chat_tag(user_id, kind):
    """
    Чи просив цей гравець не тегати його в спільному чаті.

    Має сенс, лише коли нагадування в приват справді працюють: інакше людина
    прибрала б себе і з чату, і з привату — тобто просто зникла б із поля зору.
    Тому перевіряємо і те, і те.
    """
    if not user_id:
        return False
    prefs = get_dm_prefs(user_id)
    part = prefs.get(kind) or {}
    return bool(part.get("no_chat_tag")) and dm_pref_is_active(prefs, kind)


def dm_pref_is_active(prefs, kind):
    """
    Нагадування працює, лише коли увімкнене І обрано щонайменше 2 години.

    Одна година на добу — це не нагадування, а випадковість: пропустив — і все.
    Тому нижня межа не блокує збереження, а просто не вмикає розсилку, поки
    гравець не додасть другу.
    """
    part = prefs.get(kind) or {}
    return bool(part.get("enabled")) and len(part.get("hours") or []) >= DM_PREF_MIN_PER_DAY


# Якщо клан не має свого розкладу — беремо ці. Ранок і вечір: більшість грає
# або перед роботою, або після неї.
DM_PREF_DEFAULT_HOURS = {DM_KIND_CW: [10, 19], DM_KIND_DEFENSE: [12, 20]}


def _clan_hours_for(user_id, kind):
    """Години з розкладу клану — людині вони звичніші за будь-які інші."""
    field = "cw_check_hours" if kind == DM_KIND_CW else "defense_hours"
    for _tag, p in dm_prefs_player_entries(user_id):
        conf = (db.get("clans") or {}).get(normalize_tag(p.get("clan_tag") or "")) or {}
        hours = set()
        for slot in conf.get(field) or []:
            try:
                h = int(str(slot).split(":")[0])
            except (TypeError, ValueError):
                continue
            if 0 <= h <= 23:
                hours.add(h)
        if len(hours) >= DM_PREF_MIN_PER_DAY:
            return sorted(hours)[:DM_PREF_MAX_PER_DAY]
    return []


def set_dm_pref_enabled(user_id, kind, enabled):
    """
    Вмикає/вимикає нагадування. При вмиканні без годин підставляє розклад клану
    (або типовий), щоб воно запрацювало одразу.

    Без цього виникає стан «увімкнено, але мовчить»: у боті це виглядає як
    поломка, а насправді просто не обрані години. У перші ж дні в нього впали
    обидва користувачі, які спробували команду.
    """
    prefs = get_dm_prefs(user_id)
    prefs[kind]["enabled"] = bool(enabled)
    seeded = False
    if enabled and len(prefs[kind]["hours"]) < DM_PREF_MIN_PER_DAY:
        prefs[kind]["hours"] = _clan_hours_for(user_id, kind) or list(
            DM_PREF_DEFAULT_HOURS[kind]
        )
        seeded = True
    _save_dm_prefs(user_id, prefs)
    prefs["_seeded"] = seeded
    return prefs


def migrate_clan_dm_toggle_to_personal_prefs():
    """
    Разова міграція (26.09.2026): клановий перемикач «приват ЗАМІНЯЄ тег»
    (`auto_dm_on_cw_reminder` / `auto_dm_on_defense_reminder`) прибрано з
    Налаштувань — тепер це вмикає собі кожен гравець сам, через DM_PREF_KINDS
    вище. Клан, що вже мав перемикач увімкненим, інакше тихо втратив би приват
    і почав тегати в чат знову, хоча сорук цього не просив і не натискав.

    Прив'язаним гравцям такого клану вмикаємо особисте нагадування з тим самим
    ефектом (`no_chat_tag`) і пишемо в чат соруків, що саме сталось. Себе гасить
    прапорцем у базі — другий прохід нічого не робить.
    """
    if db.get("dm_toggle_migrated_2026_09_26"):
        return
    affected = []
    for tag, conf in (db.get("clans") or {}).items():
        kinds_on = [
            kind
            for kind, field in ((DM_KIND_CW, "auto_dm_on_cw_reminder"), (DM_KIND_DEFENSE, "auto_dm_on_defense_reminder"))
            if conf.get(field)
        ]
        if not kinds_on:
            continue
        norm = normalize_tag(tag)
        uids = {
            p.get("telegram_user_id")
            for p in (db.get("players") or {}).values()
            if p and p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") == norm and p.get("telegram_user_id")
        }
        for uid in uids:
            for kind in kinds_on:
                set_dm_pref_enabled(uid, kind, True)
                toggle_dm_pref_no_chat_tag(uid, kind, True)
        if uids:
            affected.append((conf, kinds_on, len(uids)))

    for conf, kinds_on, n in affected:
        target = conf.get("log_chat_id") or conf.get("main_chat_id")
        if not target:
            continue
        lang = conf.get("language") or "uk"
        what = " і ".join(tr(lang, "КВ", "CW") if k == DM_KIND_CW else tr(lang, "захисту", "defense") for k in kinds_on)
        text = tr(
            lang,
            f"ℹ️ Клановий перемикач «приват замість тегу» ({what}) прибрано з Налаштувань — тепер "
            "кожен гравець вмикає це собі сам (команда /reminders у приваті з ботом). Щоб нічого "
            f"не загубилось, {n} прив'язаним гравцям вашого клану це ввімкнено автоматично, з тим "
            "самим ефектом — тегу в чаті вони не отримають. Змінити години чи вимкнути кожен може собі сам.",
            f"ℹ️ The clan-wide “DM instead of chat tag” switch ({what}) was removed from Settings — "
            "now each player turns it on for themselves (/reminders in a private chat with the bot). So nothing "
            f"gets lost, {n} linked players in your clan got it enabled automatically, with the same "
            "effect — no chat tag for them. Everyone can change hours or turn it off for themselves.",
        )
        try:
            bot.send_message(target, text, parse_mode="HTML")
        except Exception as e:
            logger.warning("dm_toggle_migration: чат %s: %s", target, e)

    db["dm_toggle_migrated_2026_09_26"] = True
    save_db(db)
    if affected:
        logger.info("dm_toggle_migration: перенесено кланів: %d", len(affected))


def toggle_dm_pref_hour(user_id, kind, hour):
    """Додає/прибирає годину. Повертає (prefs, помилка або None)."""
    hour = int(hour)
    prefs = get_dm_prefs(user_id)
    hours = set(prefs[kind]["hours"])
    if hour in hours:
        hours.discard(hour)
    else:
        if len(hours) >= DM_PREF_MAX_PER_DAY:
            return prefs, "max"
        hours.add(hour)
    prefs[kind]["hours"] = sorted(hours)
    _save_dm_prefs(user_id, prefs)
    return prefs, None


def dm_prefs_player_entries(user_id):
    """
    Ігрові акаунти цього Telegram-акаунта: [(tag, player_dict), …].

    Один Telegram буває власником кількох акаунтів у різних кланах — нагадування
    має приходити по кожному, інакше твінк тихо лишається без нагадувань.
    """
    uid = int(user_id)
    out = []
    for tag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan"):
            continue
        if p.get("telegram_user_id") == uid:
            out.append((normalize_tag(tag), p))
    return out


def dm_prefs_blockers(user_id):
    """
    Клани цього гравця, де особисті нагадування НЕ підуть, хоч би що він налаштував:
    [(назва клану, "module"), …].

    Та сама умова, що перевіряє розклад (`scheduler.run_personal_dm_reminders`). Без цього
    рядка в меню людина вмикала нагадування, бачила «увімкнено» — і не отримувала нічого.
    """
    out, seen = [], set()
    for _tag, p in dm_prefs_player_entries(user_id):
        norm = normalize_tag(p.get("clan_tag") or "")
        conf = (db.get("clans") or {}).get(norm)
        if not conf or norm in seen:
            continue
        seen.add(norm)
        name = str(conf.get("name") or f"#{norm}")
        if not is_module_enabled(conf, "cw_check"):
            out.append((name, "module"))
    return out


def format_hours_list(hours, lang):
    if not hours:
        return tr(lang, "не обрано", "not set")
    return ", ".join(f"{int(h):02d}:00" for h in sorted(hours))


def dm_prefs_player_names(user_id):
    """Ігрові ніки цього Telegram-акаунта — щоб було видно, чиї це налаштування."""
    return [str((p or {}).get("name") or tag) for tag, p in dm_prefs_player_entries(user_id)]


def _blockers_lines(blockers, lang):
    lines = []
    for name, why in blockers or []:
        name = html.escape(name)
        lines.append(tr(
            lang,
            f"⚠️ <b>{name}</b>: соруки вимкнули в клані перевірку КВ — поки вона вимкнена, "
            "особисті нагадування теж мовчать.",
            f"⚠️ <b>{name}</b>: the staff turned off the CW check for the clan — while it is off, "
            "private reminders stay silent too.",
        ))
    return lines


def format_dm_prefs_menu(prefs, lang, player_names=None, blockers=None):
    def _state(kind):
        part = prefs[kind]
        if not part["enabled"]:
            return tr(lang, "вимкнено", "off")
        if len(part["hours"]) < DM_PREF_MIN_PER_DAY:
            need = DM_PREF_MIN_PER_DAY - len(part["hours"])
            return tr(
                lang,
                f"увімкнено, але обери ще {need} год — інакше не працює",
                f"on, but pick {need} more hour(s) — otherwise inactive",
            )
        return tr(lang, "увімкнено", "on")

    # Нік показуємо, бо один Telegram буває власником кількох акаунтів, і без
    # імені незрозуміло, чиї саме години зараз налаштовуються.
    who = ""
    if player_names:
        who = tr(
            lang,
            f"Нагадування гравця: <b>{html.escape(', '.join(player_names))}</b>",
            f"Reminders for: <b>{html.escape(', '.join(player_names))}</b>",
        )

    return "\n".join(
        [
            tr(lang, "🔔 <b>МОЇ НАГАДУВАННЯ</b>", "🔔 <b>MY REMINDERS</b>"),
            *([who] if who else []),
            *([""] + _blockers_lines(blockers, lang) if blockers else []),
            "",
            tr(
                lang,
                f"⚔️ <b>Колоди КВ:</b> {_state(DM_KIND_CW)}",
                f"⚔️ <b>CW decks:</b> {_state(DM_KIND_CW)}",
            ),
            f"   {format_hours_list(prefs[DM_KIND_CW]['hours'], lang)}",
            "",
            tr(
                lang,
                f"🛡 <b>Захист корабля:</b> {_state(DM_KIND_DEFENSE)}",
                f"🛡 <b>Boat defense:</b> {_state(DM_KIND_DEFENSE)}",
            ),
            f"   {format_hours_list(prefs[DM_KIND_DEFENSE]['hours'], lang)}",
            "",
            tr(
                lang,
                "<i>Про колоди бот пише, лише якщо ти ще не відіграв усі 4 і йде "
                "бойовий день. Відіграв — не турбує.</i>",
                "<i>The bot only writes about decks if you still owe some and it is a "
                "battle day. Played them all — no message.</i>",
            ),
        ]
    )


def format_dm_pref_kind_screen(prefs, kind, lang):
    part = prefs[kind]
    title = (
        tr(lang, "⚔️ <b>Нагадування про колоди КВ</b>", "⚔️ <b>CW deck reminders</b>")
        if kind == DM_KIND_CW
        else tr(lang, "🛡 <b>Нагадування про захист</b>", "🛡 <b>Defense reminders</b>")
    )
    state = tr(lang, "увімкнено", "on") if part["enabled"] else tr(lang, "вимкнено", "off")
    lines = [
        title,
        "",
        tr(lang, f"Стан: <b>{state}</b>", f"State: <b>{state}</b>"),
        tr(
            lang,
            f"Години: <b>{format_hours_list(part['hours'], lang)}</b>",
            f"Hours: <b>{format_hours_list(part['hours'], lang)}</b>",
        ),
        "",
        tr(
            lang,
            f"Обери від {DM_PREF_MIN_PER_DAY} до {DM_PREF_MAX_PER_DAY} годин — "
            "натисни на годину, щоб додати або прибрати.",
            f"Pick {DM_PREF_MIN_PER_DAY} to {DM_PREF_MAX_PER_DAY} hours — tap an hour to "
            "add or remove it.",
        ),
    ]
    if part["enabled"] and len(part["hours"]) < DM_PREF_MIN_PER_DAY:
        lines.append(
            tr(
                lang,
                "⚠️ Поки годин менше двох, нагадування не працюють.",
                "⚠️ Reminders stay inactive while fewer than two hours are set.",
            )
        )
    lines.append("")
    if part.get("no_chat_tag"):
        lines.append(
            tr(
                lang,
                "🔇 <b>У чаті не тегати: увімкнено.</b>\n"
                "Бот нагадуватиме тобі лише тут, у приваті. У спільному чаті тебе не "
                "тегатимуть: нік у списку лишиться (соруки мають бачити, хто не відіграв), "
                "але сповіщення з чату не буде.\n"
                "<i>Діє, лише поки нагадування тут увімкнені й обрано хоча б дві години — "
                "інакше бот тегатиме, як усіх, щоб ти не зник із поля зору.</i>\n"
                "<i>Радимо все ж лишати тег у чаті теж — там нагадування помітніше, "
                "і його важче проґавити.</i>",
                "🔇 <b>Do not tag me in chat: on.</b>\n"
                "The bot will remind you only here, in private. You will not be tagged in "
                "the shared chat: your name stays on the list (the staff must see who has "
                "not played), but the chat will not ping you.\n"
                "<i>Works only while reminders here are on with at least two hours picked — "
                "otherwise the bot tags you like everyone, so you do not drop out of sight.</i>\n"
                "<i>We still suggest keeping the chat tag on — it is harder to miss.</i>",
            )
        )
    else:
        lines.append(
            tr(
                lang,
                "🔔 <b>У чаті не тегати: вимкнено.</b>\n"
                "Бот нагадує і тут, і тегом у спільному чаті. Так рекомендуємо: "
                "приват легко проґавити, а в чаті видно одразу.",
                "🔔 <b>Do not tag me in chat: off.</b>\n"
                "The bot reminds you here and by tagging you in the chat. That is what "
                "we recommend: a private message is easy to miss.",
            )
        )
    return "\n".join(lines)


def build_dm_prefs_menu_markup(prefs, lang):
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "⚔️ Колоди КВ", "⚔️ CW decks"), callback_data=f"dmp_open_{DM_KIND_CW}"
        )
    )
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "🛡 Захист корабля", "🛡 Boat defense"),
            callback_data=f"dmp_open_{DM_KIND_DEFENSE}",
        )
    )
    return markup


def build_dm_pref_kind_markup(prefs, kind, lang):
    part = prefs[kind]
    markup = types.InlineKeyboardMarkup()
    # «Увімкнути» — зелена: це той крок, до якого екран і веде. «Вимкнути» — без кольору.
    markup.add(styled(
        types.InlineKeyboardButton(
            tr(lang, "🔕 Вимкнути", "🔕 Turn off")
            if part["enabled"]
            else tr(lang, "🔔 Увімкнути", "🔔 Turn on"),
            callback_data=f"dmp_en_{kind}_{0 if part['enabled'] else 1}",
        ), None if part["enabled"] else SUCCESS))
    chosen = set(part["hours"])
    for start in range(0, 24, 6):
        row = [
            types.InlineKeyboardButton(
                f"{'✅' if h in chosen else ''}{h:02d}",
                callback_data=f"dmp_h_{kind}_{h}",
            )
            for h in range(start, start + 6)
        ]
        markup.row(*row)
    on = bool(part.get("no_chat_tag"))
    markup.add(
        types.InlineKeyboardButton(
            tr(lang, "🔔 Тегати мене й у чаті", "🔔 Tag me in chat too")
            if on
            else tr(lang, "🔇 Не тегати мене в чаті", "🔇 Do not tag me in chat"),
            callback_data=f"dmp_tag_{kind}_{0 if on else 1}",
        )
    )
    markup.add(
        types.InlineKeyboardButton(tr(lang, "← Назад", "← Back"), callback_data="dmp_back")
    )
    return markup


def _dm_pref_clan_conf(player):
    """Конфіг клану цього ігрового акаунта — звідти часовий пояс і мова."""
    norm = normalize_tag((player or {}).get("clan_tag") or "")
    if not norm:
        return None
    return (db.get("clans") or {}).get(norm)


def _dm_pref_decks_today(clan_tag, player_tag):
    """
    Скільки колод відіграв гравець сьогодні — зі знімка, який sync_all_clans
    оновлює кожні 5 хв. Свідомо НЕ ходимо в Clash API: інакше персональні
    нагадування коштували б запит на кожного гравця щогодини.
    None — знімка ще немає, тоді краще не турбувати.
    """
    dbt = (db.get("cw_deck_tracker") or {}).get(normalize_tag(clan_tag)) or {}
    cache = dbt.get("today_played_cache") or {}
    if not cache:
        return None
    return int(cache.get(normalize_tag(player_tag), 0) or 0)


def personal_reminder_due(user_id, kind, now_local_hour, prefs=None):
    """Чи припадає ця година на слот гравця."""
    prefs = prefs or get_dm_prefs(user_id)
    if not dm_pref_is_active(prefs, kind):
        return False
    return int(now_local_hour) in set(prefs[kind]["hours"])


def send_personal_cw_reminder(user_id, player_tag, player, conf, lang):
    """
    Персональне нагадування про колоди. Повертає True, якщо надіслано.

    Мовчить, якщо гравець уже відіграв 4/4 або подав причину — саме це відрізняє
    персональні нагадування від чергового спаму.
    """
    from .cw_excuse import get_cw_excuse

    clan_tag = normalize_tag(conf.get("tag") or player.get("clan_tag") or "")
    used = _dm_pref_decks_today(clan_tag, player_tag)
    if used is None or used >= 4:
        return False
    if get_cw_excuse(player_tag):
        return False
    row = {
        "tag": player_tag,
        "name": player.get("name") or player_tag,
        "used": used,
    }
    report = _new_report()
    _deliver(report, user_id, player.get("tg") or player_tag, player_tag,
             build_cw_reminder_text(row, conf, clan_tag, lang),
             rich_html=build_cw_reminder_rich([row], conf, clan_tag, lang))
    _finish_report(report)
    return bool(report["sent"])


def send_personal_defense_reminder(user_id, player_tag, player, conf, lang):
    """Персональне нагадування про захист — із номером гравця в списку клану."""
    from .handlers_commands import _get_locked_defense_roster  # пізній: цикл імпорту

    clan_tag = normalize_tag(conf.get("tag") or player.get("clan_tag") or "")
    roster, _wk = _get_locked_defense_roster(clan_tag)
    if not roster:
        return False
    idx = None
    for i, p in enumerate(roster, 1):
        if normalize_tag(p.get("tag") or "") == normalize_tag(player_tag):
            idx = i
            break
    if idx is None:
        return False  # не в топ-15 — нагадувати нема про що
    report = _new_report()
    _deliver(
        report,
        user_id,
        player.get("tg") or player_tag,
        player_tag,
        build_defense_reminder_text(idx, roster[idx - 1], conf, clan_tag, lang),
        markup=build_defense_reminder_markup(lang),
        rich_html=build_defense_reminder_rich(idx, roster[idx - 1], conf, clan_tag, lang),
    )
    _finish_report(report)
    return bool(report["sent"])
