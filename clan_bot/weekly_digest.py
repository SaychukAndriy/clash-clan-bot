"""
Особистий тижневий підсумок у приват (варіант Б, узгоджено 14.09.2026).

Що: щопонеділка, щойно закінчиться КВ (кінець бойового дня клану + 1,5 год), людина отримує від бота
картинку свого тижня й «Твій тиждень КВ» у підписі (колоди, слава, слава на колоду проти клану, місце,
🔥 вогник). Доти підсумок ішов о 10:00 — раніше, ніж закінчувалась війна, тож КВ у ньому була б
позаминулого тижня (27.09.2026). На картинці — боїв, % перемог, кубки, три корони,
донати — і найкраща колода з останніх боїв із кнопкою «скопіювати в гру».

Головне правило — **лише за згодою**. Типово вимкнено; вмикає сама людина у
застосунку (Профіль → «Тижневий підсумок у приват»), вимикає там само або
кнопкою під самим підсумком. Бот пише в приват без запиту — це те, за що
блокують, тому ні «увімкнути всім», ні «увімкнено за замовчуванням» тут немає.

Звідки цифри:
- тиждень — різниця щоденних знімків профілю (`player_history`), а не журнал
  боїв: журнал тримає ~30 боїв, активний гравець робить їх за день;
- найкраща колода — з журналу боїв (інакше колод не дізнатись), тому й підпис
  чесно каже «з останніх боїв», а не «за тиждень»;
- історії менше за 6 днів (новий гравець, бот лежав) — підсумку по цьому
  акаунту немає: половина тижня під словом «тиждень» була б неправдою.

Людина з кількома акаунтами отримує по повідомленню на кожен, де є дані.
Сховище — `db["weekly_digest"]` (`{uid: {"on": 1, "ts": …}}`), позначки —
`db["weekly_digest_fired"]` (чистить `prune_fired_flags`).
"""
import io
import os
import threading
import time
from datetime import datetime, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

STORE = "weekly_digest"
FIRED = "weekly_digest_fired"
POST_WEEKDAY = 0          # понеділок
POST_HOUR = 10
POST_WINDOW_MIN = 60
MIN_SPAN_DAYS = 6
PAUSE_SEC = 0.1
BEST_DECK_MIN_BATTLES = 3
CB_OFF = "wdg_off"

W = 1000
BG = (23, 33, 43)
CARD = (35, 46, 60)
TEXT = (255, 255, 255)
HINT = (141, 154, 168)
GOLD = (240, 195, 90)
OK = (75, 208, 122)
BAD = (240, 100, 100)

# Порядок полів знімка — player_history.FIELDS.
_I = {k: i for i, k in enumerate(("d", "tr", "best", "w", "l", "bc", "three", "cl", "don", "wdw",
                                  "poln", "polt"))}


# --- згода ----------------------------------------------------------------------
# З 08.10.2026 (рішення власника): «📬 Тиждень гравця» в понеділок і «🎯 План на війну» в середу — ОДИН пакет, який
# отримують УСІ прив'язані гравці; вимикає людина сама — «🔕» під будь-яким із двох або перемикачем у профілі.
# Тож зберігаємо не «хто ввімкнув», а «хто вимкнув» — спільний список із war_set_post (`war_plan_off`).
# Старий список згоди (`weekly_digest`) більше не читається: хто був підписаний, той і так отримує.
OFF_STORE = "war_plan_off"


def is_enabled(db, uid):
    return not (db.get(OFF_STORE) or {}).get(str(uid))


def set_enabled(db, uid, on, now=None):
    """Увімкнути/вимкнути обидва тижневі повідомлення. Повертає True, якщо стан справді змінився."""
    store = db.setdefault(OFF_STORE, {})
    key = str(int(uid))
    was = not store.get(key)
    if on:
        store.pop(key, None)
    else:
        store[key] = int(now or time.time())
    return was != bool(on)


# --- формат: таблиці чи картинка (24.11.2026, власник) ---------------------------------
# «rich» — повідомлення з таблицями (з 17.11.2026, типово), «img» — картка-фото, як було до того. Обирає людина:
# кнопкою під самим підсумком («🖼 Картинкою» / «📋 Таблицею») або в Профілі застосунку.
FMT_STORE = "weekly_digest_fmt"
FMTS = ("rich", "img")
CB_FMT = "wdf:"
CB_SHARE = "wds:"
CARD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "weekly_digest")
CARD_TTL_SEC = 14 * 86400


def get_fmt(db, uid):
    v = (db.get(FMT_STORE) or {}).get(str(uid))
    return v if v in FMTS else "rich"


def set_fmt(db, uid, fmt):
    """True — якщо змінилось. Типовий («rich») не зберігаємо: менше записів."""
    if fmt not in FMTS:
        raise ValueError(fmt)
    store = db.setdefault(FMT_STORE, {})
    was = get_fmt(db, uid)
    if fmt == "rich":
        store.pop(str(int(uid)), None)
    else:
        store[str(int(uid))] = fmt
    return was != fmt


def _card_path(uid, tag):
    return os.path.join(CARD_DIR, f"{int(uid)}_{str(tag).lstrip('#').upper()}.json")


def save_card(uid, tag, data):
    """Дані надісланого підсумку — щоб «Поділитися» й зміна формату показали ТОЙ САМИЙ тиждень, а не перерахунок."""
    import json

    try:
        os.makedirs(CARD_DIR, exist_ok=True)
        with open(_card_path(uid, tag), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, default=str)
    except (OSError, TypeError, ValueError) as e:
        logger.info("weekly_digest: картку %s/%s не збережено: %s", uid, tag, e)


def load_card(uid, tag, now=None):
    import json

    path = _card_path(uid, tag)
    try:
        if (now or time.time()) - os.path.getmtime(path) > CARD_TTL_SEC:
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def send_card(bot, db, uid, data, lang, fmt, sprite=None, bot_username=None):
    """Один підсумок у потрібному форматі з повною клавіатурою. Повертає надіслане повідомлення."""
    from . import rich
    from . import week_card as wc

    img, index = None, None
    if sprite and sprite[0]:
        try:
            from PIL import Image

            img, index = Image.open(io.BytesIO(sprite[0])).convert("RGBA"), sprite[1]
        except Exception:  # noqa: BLE001 — без спрайта картка однаково малюється
            img = None
    kb = wc.keyboard(data, lang, off_button=True, bot_username=bot_username, fmt=fmt)
    if not is_enabled(db, uid):
        from .war_set_post import swap_toggle

        kb = swap_toggle(kb, "wdg", True, lang)

    def _photo():
        png = wc.render(data, lang, img, index if img is not None else None)
        return bot.send_photo(uid, io.BytesIO(png), caption=wc.caption(data, lang, status=True)[:1024],
                              parse_mode="HTML", reply_markup=kb)

    if fmt == "img" or not rich.enabled(db):
        return _photo()
    deck_url = _deck_image(data.get("best"), img, index if img is not None else None, lang)
    return rich.send(bot, uid, wc.rich_html(data, lang, deck_url), reply_markup=kb, fallback=_photo, db=db)[1]


# --- коли й кому ----------------------------------------------------------------

def linked_accounts(db, uid):
    """[(TAG, player)] — акаунти людини в складі кланів бота, стабільним порядком."""
    out = []
    for tag, p in (db.get("players") or {}).items():
        if p and p.get("in_clan") and str(p.get("telegram_user_id")) == str(uid):
            out.append((str(tag).lstrip("#").upper(), p))
    # ⭐ Обрано основний акаунт (clan_bot/main_account.py) — звіт і план лише по ньому.
    from . import main_account

    main = main_account.get(db, uid)
    if main:
        out = [a for a in out if a[0] == main]
    return sorted(out, key=lambda x: x[0])


# Скільки хвилин після кінця бойового дня чекаємо: гра віддає завершену гонку в журнал не миттєво.
AFTER_WAR_MIN = 90


def post_minute(conf):
    """Хвилина доби (за часом клану), коли йде підсумок: кінець бойового дня + AFTER_WAR_MIN."""
    try:
        from .cw_rollover import cw_day_end_local_hm

        h, m = cw_day_end_local_hm(conf or {})
        return min(int(h) * 60 + int(m) + AFTER_WAR_MIN, 22 * 60)
    except Exception:  # noqa: BLE001 — немає налаштувань клану: як доти
        return POST_HOUR * 60


def _first_conf(db, accounts):
    clans = db.get("clans") or {}
    for _tag, p in accounts:
        conf = clans.get(str(p.get("clan_tag") or "").lstrip("#").upper())
        if conf:
            return conf
    return {}


def _local_now(db, accounts, now_utc, tz_fn):
    clans = db.get("clans") or {}
    for _tag, p in accounts:
        conf = clans.get(str(p.get("clan_tag") or "").lstrip("#").upper())
        if conf:
            return now_utc.astimezone(tz_fn(conf.get("timezone") or "Europe/Kyiv"))
    return now_utc.astimezone(tz_fn("Europe/Kyiv"))


def due_users(db, now_utc, tz_fn):
    """
    [(uid, акаунти, ключ позначки)] — кому саме зараз час підсумку.

    Час — за годинником клану першого акаунта: людина живе там, де її клан.
    Хто заблокував бота, не пробуємо: знаємо заздалегідь, що не дійде.
    """
    from .clan_api import setting_enabled

    fired = db.get(FIRED) or {}
    unreachable = db.get("dm_unreachable") or {}
    clans = db.get("clans") or {}
    uids = sorted({str(p.get("telegram_user_id")) for p in (db.get("players") or {}).values()
                   if p and p.get("in_clan") and p.get("telegram_user_id")})
    out = []
    for key in uids:
        if not is_enabled(db, key) or key in unreachable:      # вимкнув сам / Telegram не дасть написати
            continue
        accounts = [a for a in linked_accounts(db, key)
                    if not (clans.get(str(a[1].get("clan_tag") or "").lstrip("#").upper()) or {}).get("paused")]
        accounts = [a for a in accounts
                    if setting_enabled(clans.get(str(a[1].get("clan_tag") or "").lstrip("#").upper()) or {},
                                       "war_plan_post")]
        if not accounts:
            continue
        local = _local_now(db, accounts, now_utc, tz_fn)
        mins = local.hour * 60 + local.minute
        start = post_minute(_first_conf(db, accounts))
        if local.weekday() != POST_WEEKDAY or not (start <= mins < start + POST_WINDOW_MIN):
            continue
        fkey = f"{key}|{local.date().isoformat()}|digest"
        if fkey in fired:
            continue
        out.append((int(key), accounts, fkey))
    return out


# --- цифри ------------------------------------------------------------------------

def _gap(a, b):
    try:
        return (datetime.strptime(b, "%Y-%m-%d") - datetime.strptime(a, "%Y-%m-%d")).days
    except (TypeError, ValueError):
        return 0


def _delta(last, base, name):
    a, b = last[_I[name]], base[_I[name]]
    return None if a is None or b is None else a - b


def week_stats(record):
    """
    Тиждень із щоденних знімків: останній знімок мінус найближчий, що старший
    за 7 днів (або найдавніший, якщо історії 6 днів). None — даних замало.
    """
    days = [r for r in ((record or {}).get("days") or []) if isinstance(r, list) and len(r) >= len(_I)]
    if len(days) < 2:
        return None
    last = days[-1]
    older = [r for r in days[:-1] if _gap(r[0], last[0]) >= 7]
    base = older[-1] if older else days[0]
    span = _gap(base[0], last[0])
    if span < MIN_SPAN_DAYS:
        return None
    battles = _delta(last, base, "bc")
    wins, losses = _delta(last, base, "w"), _delta(last, base, "l")
    if battles is None or battles < 0 or (wins is not None and wins < 0):
        return None
    return {
        "from": base[0], "to": last[0], "span": span,
        "battles": battles, "wins": wins, "losses": losses,
        "trophies": last[_I["tr"]], "trophies_delta": _delta(last, base, "tr"),
        "three": _delta(last, base, "three"), "donations": _delta(last, base, "don"),
        "cl": last[_I["cl"]], "cl_delta": _delta(last, base, "cl"),
    }


def best_deck(battles):
    """
    Найкраща колода з журналу: серед зіграних ≥3 разів — найвищий % перемог
    (нічиї не рахуються), далі більше боїв. Таких немає — найзіграніша.
    """
    from .player_profile import my_decks

    rows = my_decks(battles, top=20)
    if not rows:
        return None

    def pct(g):
        dec = g["n"] - g["d"]
        return g["w"] / dec if dec else 0

    solid = [g for g in rows if g["n"] >= BEST_DECK_MIN_BATTLES]
    g = max(solid, key=lambda g: (pct(g), g["n"])) if solid else rows[0]
    return {"ids": g["ids"], "evo": g["evo"], "n": g["n"], "w": g["w"], "d": g["d"],
            "pct": round(pct(g) * 100)}


def deck_link(ids, evo):
    """Посилання «скопіювати колоду в гру» — те саме, що dkLink у застосунку."""
    lv = {int(a): int(b) for a, b in (evo or [])}
    return ("https://link.clashroyale.com/deck/en/?deck=" + ";".join(str(i) for i in ids)
            + "&slots=" + ";".join(str(lv.get(int(i), 0)) for i in ids))


# --- текст і картинка ---------------------------------------------------------------

def _num(v):
    return "—" if v is None else f"{int(v):,}".replace(",", " ")


def _signed(v):
    return "—" if v is None else ("+" if v > 0 else "−" if v < 0 else "±") + _num(abs(v))


def _dm(day):
    try:
        return datetime.strptime(day, "%Y-%m-%d").strftime("%d.%m")
    except (TypeError, ValueError):
        return "?"


def _battles_uk(n):
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return f"{n} бій"
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return f"{n} бої"
    return f"{n} боїв"


def _wr(stats):
    dec = (stats.get("wins") or 0) + (stats.get("losses") or 0)
    return round((stats.get("wins") or 0) / dec * 100) if dec else None


# Скільки може бути найсвіжішому тижню в архіві, щоб вважати його ЩОЙНО завершеним. Старший — гра
# ще не віддала нову гонку в журнал: блок КВ тоді краще не показувати, ніж показати минулий тиждень.
CW_WEEK_FRESH_SEC = 3 * 86400


def cw_week_block(db, tag, p, lang, now=None):
    """
    «Твій тиждень КВ» — рядки для підпису або [] (не грав, тижня ще немає в архіві).

    Дані — наш архів тижнів (clan_bot/cw_week_archive.py): колоди, слава, місце серед тих, хто грав,
    слава на колоду проти середньої в клані, і 🔥 вогник.
    """
    import time

    from . import cw_streak
    from .cw_week_archive import cw_week_archive_rows

    uk = lang != "en"
    ctag = str(p.get("clan_tag") or "").lstrip("#").upper()
    rows = cw_week_archive_rows(ctag, limit=10) if ctag else []
    row = rows[0] if rows else None
    if not row or row.get("players") is None:
        return []
    if (now or time.time()) - int(row.get("saved_ts") or 0) > CW_WEEK_FRESH_SEC:
        return []
    me = next((x for x in row["players"] if x.get("t") == tag), None)
    if not me:
        return []
    d, f = int(me.get("d") or 0), int(me.get("f") or 0)
    ranked = sorted(row["players"], key=lambda x: -int(x.get("f") or 0))
    place = next((i for i, x in enumerate(ranked, 1) if x.get("t") == tag), None)
    mine = round(f / d, 1) if d else 0
    clan_avg = row.get("fame_per_deck") or 0
    colo = " (Колізей)" if uk and row.get("is_colosseum") else (" (Colosseum)" if row.get("is_colosseum") else "")
    lines = [("⚔️ Твій тиждень КВ" if uk else "⚔️ Your war week") + colo,
             (f"Колоди: {d}/16 · слава: {_num(f)}" if uk else f"Decks: {d}/16 · fame: {_num(f)}")]
    if d:
        cmp = "вище за клан" if mine > clan_avg else ("як у клану" if mine == clan_avg else "нижче за клан")
        cmp_en = "above the clan" if mine > clan_avg else ("same as the clan" if mine == clan_avg else "below the clan")
        lines.append(f"Слава на колоду: {mine} — {cmp} ({clan_avg})" if uk else
                     f"Fame per deck: {mine} — {cmp_en} ({clan_avg})")
    if place:
        lines.append(f"Місце в клані: {place} з {len(ranked)}" if uk else f"Place in the clan: {place} of {len(ranked)}")
    n, best = cw_streak.get(db, tag), cw_streak.best(db, tag)
    if n:
        lines.append((f"🔥 Вогник: {cw_streak.days_uk(n)} поспіль" if uk else f"🔥 Streak: {n} days in a row")
                     + ((f" · рекорд {best}" if uk else f" · best {best}") if best > n else ""))
    # Персональне (02.10.2026): тренд за тижні, оцінка за межами клану, пропущене, одна порада.
    try:
        from . import war_insights as wi
        from .analytics import analytics_thresholds

        thr = analytics_thresholds((db.get("clans") or {}).get(ctag) or {})
        weeks = wi.player_weeks(rows, tag)
        extra = wi.trend_lines(weeks, thr, lang)
        if d:                       # тоді weeks[0] — саме цей, щойно завершений тиждень
            extra += [x for x in (wi.missed_line(weeks, lang), wi.advice(weeks, thr, lang)) if x]
        if extra:
            lines += [""] + extra
    except Exception as e:  # noqa: BLE001 — без аналітики блок КВ однаково має сенс
        logger.debug("weekly_digest: аналітика КВ %s: %s", tag, e)
    return lines


def caption(name, stats, deck, lang, cw_lines=None):
    from .profile_card import clean_text

    uk = lang != "en"
    wr = _wr(stats)
    lines = [
        ("📬 Твій тиждень · " if uk else "📬 Your week · ") + (clean_text(name) or "?"),
        f"{_dm(stats['from'])}–{_dm(stats['to'])}",
        "",
    ]
    # КВ — першою: заради неї бот і існує, а бої на кубки гравець бачить і в самій грі.
    if cw_lines:
        lines += list(cw_lines) + [""]
    if not stats["battles"]:
        lines.append("Цього тижня боїв не було. Гра чекає! ⚔️" if uk else
                     "No battles this week. The arena is waiting! ⚔️")
    else:
        lines.append((f"⚔️ Боїв: {_num(stats['battles'])}" if uk else f"⚔️ Battles: {_num(stats['battles'])}")
                     + (f" · {wr}% перемог" if uk else f" · {wr}% won") * (wr is not None))
    lines.append((f"🏆 Кубки: {_signed(stats['trophies_delta'])} (зараз {_num(stats['trophies'])})" if uk else
                  f"🏆 Trophies: {_signed(stats['trophies_delta'])} (now {_num(stats['trophies'])})"))
    if stats.get("three"):
        lines.append(f"👑 Три корони: {_num(stats['three'])}" if uk else f"👑 Three crowns: {_num(stats['three'])}")
    if stats.get("donations"):
        lines.append(f"🎁 Донати: {_signed(stats['donations'])}" if uk else f"🎁 Donations: {_signed(stats['donations'])}")
    if deck:
        lines += ["", (f"🃏 Найкраща колода з останніх боїв: {_battles_uk(deck['n'])}, {deck['pct']}% — "
                       "кнопка нижче копіює її в гру." if uk else
                       f"🃏 Best deck of your recent battles: {deck['n']} battles, {deck['pct']}% — "
                       "the button below copies it into the game.")]
    return "\n".join(lines)


def render(name, clan_name, stats, deck, lang, sprite_png=None, sprite_index=None):
    """PNG: шапка, шість плиток цифр, найкраща колода в один ряд."""
    from PIL import Image, ImageDraw

    from .profile_card import _font, _tile, clean_text

    uk = lang != "en"
    sprite = None
    if deck and sprite_png and sprite_index:
        try:
            sprite = Image.open(io.BytesIO(sprite_png)).convert("RGBA")
        except Exception:  # noqa: BLE001
            sprite = None
    pad = 40
    tile = (W - 2 * pad - 7 * 10) // 8
    tile_h = int(tile * (sprite_index or {}).get("h", 6) / max(1, (sprite_index or {}).get("w", 5)))
    H = 560 + ((tile_h + 90) if sprite else 0)
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    d.text((pad, 32), "Тиждень у Clash Royale" if uk else "Your week in Clash Royale", font=_font(24), fill=HINT)
    d.text((pad, 66), clean_text(name)[:24] or "?", font=_font(50, True), fill=TEXT)
    sub = f"{_dm(stats['from'])} – {_dm(stats['to'])}" + (f" · {clean_text(clan_name)}" if clan_name else "")
    d.text((pad, 132), sub, font=_font(24), fill=HINT)

    wr = _wr(stats)
    boxes = [
        ("Боїв" if uk else "Battles", _num(stats["battles"]), TEXT),
        ("Перемог" if uk else "Win rate", "—" if wr is None else f"{wr}%",
         OK if (wr or 0) >= 50 else BAD if wr is not None else TEXT),
        ("Кубки" if uk else "Trophies", _signed(stats["trophies_delta"]),
         OK if (stats["trophies_delta"] or 0) > 0 else BAD if (stats["trophies_delta"] or 0) < 0 else TEXT),
        ("Три корони" if uk else "Three crowns", _num(stats["three"]), GOLD),
        ("Донати" if uk else "Donations", _num(stats["donations"]), TEXT),
        ("Рівень колекції" if uk else "Collection level", _num(stats["cl"])
         + (f" ({_signed(stats['cl_delta'])})" if stats.get("cl_delta") else ""), TEXT),
    ]
    bw, bh, gap = (W - 2 * pad - 2 * 20) // 3, 150, 20
    for i, (label, value, color) in enumerate(boxes):
        x, y = pad + (i % 3) * (bw + gap), 190 + (i // 3) * (bh + gap)
        d.rounded_rectangle((x, y, x + bw, y + bh), radius=18, fill=CARD)
        d.text((x + 22, y + 22), label, font=_font(22), fill=HINT)
        d.text((x + 22, y + 62), value, font=_font(46, True), fill=color)

    if sprite:
        y = 190 + 2 * (bh + gap) + 20
        d.text((pad, y), (f"Найкраща колода · {_battles_uk(deck['n'])} · {deck['pct']}%" if uk else
                          f"Best deck · {deck['n']} battles · {deck['pct']}%"), font=_font(28, True), fill=GOLD)
        evo = {int(a): int(b) for a, b in (deck.get("evo") or [])}
        for i, cid in enumerate(deck["ids"]):
            t = _tile(sprite, sprite_index, cid, evo.get(int(cid), 0), tile)
            if t is not None:
                img.paste(t, (pad + i * (tile + 10), y + 50), t)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def keyboard(lang, deck, main_chat_id, tag):
    from telebot import types

    from .handlers_commands import build_miniapp_button

    uk = lang != "en"
    kb = types.InlineKeyboardMarkup()
    if deck:
        kb.row(types.InlineKeyboardButton("📋 Скопіювати колоду" if uk else "📋 Copy the deck",
                                          url=deck_link(deck["ids"], deck["evo"])))
    app = build_miniapp_button(main_chat_id, lang, label="👤 Мій профіль" if uk else "👤 My profile",
                               private=True, tab="profile", player=tag) if main_chat_id else None
    decks = build_miniapp_button(main_chat_id, lang, label="🃏 КВ-колоди" if uk else "🃏 War decks",
                                 private=True, tab="decks") if main_chat_id else None
    if app or decks:
        kb.row(*[b for b in (app, decks) if b])
    kb.row(types.InlineKeyboardButton("🔕 Вимкнути" if uk else "🔕 Turn off", callback_data=CB_OFF))
    return kb


# --- надсилання ----------------------------------------------------------------------

def _sprite():
    from . import archive_store
    from .card_catalog import load_index, sprite_path

    fp = ((archive_store.ranked_decks() or {}).get("cards_fp")
          or (archive_store.deck_meta() or {}).get("cards_fp") or "")
    index = load_index(fp) if fp else None
    if not index:
        return None, None
    try:
        with open(sprite_path(fp), "rb") as fh:
            return fh.read(), index
    except OSError:
        return None, None


def build_for_account(db, tag, p, lang, history_fn, battlelog_fn, sprite=(None, None)):
    """(png, caption, markup) або None — коли по акаунту немає тижня історії."""
    from .player_profile import battles_payload

    stats = week_stats(history_fn(tag))
    if not stats:
        return None
    deck = None
    if stats["battles"]:
        try:
            log = battlelog_fn(tag)
            deck = best_deck(battles_payload(log, tag)) if isinstance(log, list) else None
        except Exception as e:  # noqa: BLE001 — без колоди підсумок усе одно має сенс
            logger.debug("weekly_digest: журнал %s: %s", tag, e)
    ctag = str(p.get("clan_tag") or "").lstrip("#").upper()
    conf = (db.get("clans") or {}).get(ctag) or {}
    name = p.get("name") or tag
    png = render(name, conf.get("name"), stats, deck, lang, *sprite)
    try:
        cw_lines = cw_week_block(db, tag, p, lang)
    except Exception as e:  # noqa: BLE001 — без КВ-блоку підсумок усе одно має сенс
        logger.debug("weekly_digest: КВ-блок %s: %s", tag, e)
        cw_lines = []
    return png, caption(name, stats, deck, lang, cw_lines), (deck, conf.get("main_chat_id"))


def send_to_user(bot, db, uid, accounts, lang, history_fn, battlelog_fn, sprite=(None, None),
                 rating_fn=None, bot_username=None):
    """
    Скільки повідомлень пішло людині. Помилку Telegram віддає нагору.

    З 08.10.2026 (реліз «варіант 1») — «📬 Тиждень гравця» (clan_bot/week_card.py): картка з КВ тижня, рейтингом
    як у /rating, трендом, ціллю й кнопкою «🌍 Топові КВ-сети». `rating_fn` — рейтинг клану (розсилка кешує його
    на прохід); не дали — без рейтингу (тести).
    """
    from . import week_card as wc

    sent = 0
    fmt = get_fmt(db, uid)
    for tag, p in accounts:
        data = wc.collect(db, tag, history_fn, battlelog_fn, lang,
                          rating_fn=rating_fn or (lambda _c: ([], None)))
        if not data:
            continue
        # 17.11.2026: rich-повідомлення з нативними таблицями (clan_bot/rich.py); Telegram відмовив — картка-фото.
        # 24.11.2026: людина може обрати картинку завжди (`get_fmt`).
        send_card(bot, db, uid, data, lang, fmt, sprite, bot_username)
        save_card(uid, tag, data)
        sent += 1
        time.sleep(PAUSE_SEC)
    return sent


def _deck_image(best, sprite_img, index, lang):
    """Найкраща колода картинкою для rich-підсумку → публічна адреса (застосунок роздає /share/<токен>.png) або None."""
    if not best or sprite_img is None or not index:
        return None
    try:
        from . import archive_store, rich, set_card

        catalog = (archive_store.deck_meta() or {}).get("catalog") or {}
        uk = lang != "en"
        name = (f"{best.get('w', 0)} з {best.get('n', 0)} · {best.get('pct', 0)}%" if uk else
                f"{best.get('w', 0)} of {best.get('n', 0)} · {best.get('pct', 0)}%")
        png = set_card.render([{"ids": best["ids"], "evo": best.get("evo") or [], "name": name}], lang, sprite_img,
                              index, catalog, title=("НАЙКРАЩА КОЛОДА · CR CLAN HELPER" if uk else
                                                     "BEST DECK · CR CLAN HELPER"), sub="")
        return rich.share_png(png, "wd")
    except Exception as e:  # noqa: BLE001 — без картинки підсумок однаково повний
        logger.info("weekly_digest: картинка колоди: %s", e)
        return None


def run_due(bot, db, save_db, now_utc=None, tz_fn=None, background=True):
    """
    Для планувальника (кожні 30 с). Позначки ставимо ДО надсилання й одразу
    зберігаємо: перезапуск посеред розсилки не має дати людині підсумок двічі.
    Повертає кількість людей у проході.
    """
    from . import archive_store
    from .clan_api import get_private_chat_ui_lang, player_battlelog_request
    from .dm_reminders import _classify_send_error, clear_dm_unreachable, mark_dm_unreachable
    from .logging_config import _get_timezone

    now_utc = now_utc or datetime.now(timezone.utc)
    due = due_users(db, now_utc, tz_fn or _get_timezone)
    if not due:
        return 0
    fired = db.setdefault(FIRED, {})
    for _uid, _acc, fkey in due:
        fired[fkey] = True
    save_db(db)

    def _work():
        # Завершену щойно гонку — в архів ДО підсумку: звичайна синхронізація буває раз на 6 год,
        # і «твій тиждень КВ» інакше показав би позаминулий тиждень. Один запит на клан.
        from .cw_week_archive import cw_week_archive_sync

        for ctag in {str(p.get("clan_tag") or "").lstrip("#").upper() for _u, acc, _k in due for _t, p in acc}:
            try:
                cw_week_archive_sync(ctag, force=True)
            except Exception as e:  # noqa: BLE001
                logger.info("weekly_digest: архів тижня %s: %s", ctag, e)
        sprite = _sprite()
        from .week_card import rating_rows
        from .handlers_commands import _bot_username

        username = _bot_username()
        _ratings = {}

        def rating(ctag):                      # один рейтинг на клан за прохід
            if ctag not in _ratings:
                _ratings[ctag] = rating_rows(ctag)
            return _ratings[ctag]

        ok = empty = failed = 0
        for uid, accounts, _fkey in due:
            lang = get_private_chat_ui_lang(uid)
            try:
                n = send_to_user(bot, db, uid, accounts, lang, archive_store.player_history_for,
                                 player_battlelog_request, sprite, rating_fn=rating, bot_username=username)
                ok, empty = ok + (n > 0), empty + (n == 0)
                if n and (db.get("dm_unreachable") or {}).get(str(uid)):
                    clear_dm_unreachable(uid)
            except Exception as e:  # noqa: BLE001
                failed += 1
                # «Не дійшло» ставимо лише на відмову Telegram; наша власна
                # помилка (малювання, дані) не робить людину недосяжною.
                if getattr(e, "error_code", None) in (400, 403):
                    mark_dm_unreachable(uid, _classify_send_error(e), accounts[0][0])
                logger.warning("weekly_digest: %s не отримав: %s", uid, e)
        save_db(db)
        logger.info("weekly_digest: отримали %s, без даних %s, не дійшло %s", ok, empty, failed)

    if background:
        threading.Thread(target=_work, name="weekly_digest", daemon=True).start()
    else:
        _work()
    return len(due)

