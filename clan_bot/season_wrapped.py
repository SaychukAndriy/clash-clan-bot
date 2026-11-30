"""
🏆 Підсумок сезону клану — «Wrapped» (власник, 15.10.2026: «доробити /season, і щоб бот видавав у чат клану після
колізею, з вимикачем»).

Що на картці: медалі за сезон, кубки КВ на старті й фініші, місця по тижнях, і шість номінацій —
♛ MVP (найбільше слави), ▲ найбільший ріст (середня слава за тиждень проти минулого сезону), ✓ залізна людина
(усі колоди всіх тижнів), ◎ снайпер (найкраща слава на колоду серед тих, хто грав майже все), ★ рекордний тиждень,
✦ найкращий новачок (уперше в клані цього сезону). Усе — з власного архіву тижнів (`cw_week_archive`), без API гри.
Поіменно по ДНЯХ даних немає, тож «рекордний день» — лише тиждень.

Коли: щойно в архіві з'явився тиждень КОЛІЗЕЮ (останній тиждень сезону) — протягом POST_WINDOW_SEC після його
збереження, за часом клану з POST_FROM_HOUR. Куди: основний чат клану з перемикачем `season_wrapped_post`
(типово увімкнений). **Перший раз — лише власнику на перегляд** (власник 15.10.2026): доки він не натисне
«✅ Розсилати», у клани не йде нічого (`db["season_wrapped"]["approved"]`). Вручну — кнопка під /season.
"""
import io
import time

from .logging_config import module_logger

logger = module_logger(__name__)

SETTING = "season_wrapped_post"
POST_WINDOW_SEC = 4 * 86400
POST_FROM_HOUR = 12
FULL_DECKS = 16
MIN_WEEKS = 3
STATE = "season_wrapped"


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def _season_weeks(rows, sid):
    return sorted((r for r in rows if r.get("season_id") == sid and r.get("players")),
                  key=lambda r: int(r.get("section") or 0))


def finished_season(rows, now=None):
    """Сезон, що щойно закінчився (найсвіжіший тиждень архіву — колізей, збережений нещодавно), або None."""
    if not rows:
        return None
    top = rows[0]
    if not top.get("is_colosseum"):
        return None
    if (now or time.time()) - int(top.get("saved_ts") or 0) > POST_WINDOW_SEC:
        return None
    return top.get("season_id")


def last_finished_season(rows):
    """Найсвіжіший сезон архіву, що має тиждень колізею (для кнопки під /season)."""
    for r in rows or []:
        if r.get("is_colosseum"):
            return r.get("season_id")
    return None


def compute(rows, sid, war_trophies=None):
    """
    Підсумок сезону `sid` з рядків архіву (від свіжого до старого). None — даних замало.
    `war_trophies` — кубки КВ клану ЗАРАЗ: фініш сезону = зараз мінус зміни всіх пізніших тижнів.
    """
    weeks = _season_weeks(rows, sid)
    if len(weeks) < MIN_WEEKS:
        return None
    later = [r for r in rows if (r.get("season_id") or 0) > (sid or 0)]
    tc = sum(int(r.get("trophy_change") or 0) for r in weeks)
    end = start = None
    if war_trophies:
        end = int(war_trophies) - sum(int(r.get("trophy_change") or 0) for r in later)
        start = end - tc
    acc = {}
    for i, w in enumerate(weeks):
        for p in w.get("players") or []:
            t = _norm(p.get("t"))
            if not t:
                continue
            a = acc.setdefault(t, {"tag": t, "name": p.get("n") or t, "fame": 0, "decks": 0, "weeks": 0, "full": 0,
                                   "fame_n": 0, "decks_n": 0, "best": (0, 0), "per_week": []})
            f, d = int(p.get("f") or 0), int(p.get("d") or 0)
            a["name"] = p.get("n") or a["name"]
            a["fame"] += f
            a["decks"] += d
            a["weeks"] += 1 if d else 0
            a["full"] += 1 if d >= FULL_DECKS else 0
            a["per_week"].append([int(w.get("section") or 0) + 1, f, d, bool(w.get("is_colosseum"))])
            if not w.get("is_colosseum"):
                a["fame_n"] += f
                a["decks_n"] += d
                if f > a["best"][0]:
                    a["best"] = (f, int(w.get("section") or 0) + 1)
    ps = list(acc.values())
    if not ps:
        return None
    n = len(weeks)
    aw = {}
    mvp = max(ps, key=lambda a: a["fame"])
    aw["mvp"] = {"name": mvp["name"], "tag": mvp["tag"], "value": mvp["fame"]}
    iron = sorted((a for a in ps if a["full"] == n), key=lambda a: -a["fame"])
    if iron:
        aw["iron"] = {"names": [a["name"] for a in iron], "tags": [a["tag"] for a in iron], "value": len(iron)}
    max_dn = max(a["decks_n"] for a in ps) or 1
    snipers = [a for a in ps if a["decks_n"] >= 0.75 * max_dn]
    if snipers:
        s = max(snipers, key=lambda a: a["fame_n"] / a["decks_n"])
        aw["sniper"] = {"name": s["name"], "tag": s["tag"], "value": round(s["fame_n"] / s["decks_n"], 1)}
    rec = max(ps, key=lambda a: a["best"][0])
    if rec["best"][0]:
        aw["record"] = {"name": rec["name"], "tag": rec["tag"], "value": rec["best"][0], "week": rec["best"][1]}
    prev = _season_weeks(rows, (sid or 0) - 1)
    if prev:
        pacc = {}
        for w in prev:
            for p in w.get("players") or []:
                if int(p.get("d") or 0):
                    x = pacc.setdefault(_norm(p.get("t")), [0, 0])
                    x[0] += int(p.get("f") or 0)
                    x[1] += 1
        grow = []
        for a in ps:
            pr = pacc.get(a["tag"])
            if pr and pr[1] >= 2 and a["weeks"] >= 2:
                grow.append((a["fame"] / a["weeks"] - pr[0] / pr[1], a))
        if grow:
            g, a = max(grow, key=lambda x: x[0])
            if g > 0:
                aw["growth"] = {"name": a["name"], "tag": a["tag"], "value": round(g)}
        seen = {_norm(p.get("t")) for r in rows if (r.get("season_id") or 0) < (sid or 0)
                for p in (r.get("players") or [])}
        new = [a for a in ps if a["tag"] not in seen and a["weeks"] >= 2]
        if new:
            b = max(new, key=lambda a: a["fame"])
            aw["rookie"] = {"name": b["name"], "tag": b["tag"], "value": b["fame"], "weeks": b["weeks"]}
    ranks = [r.get("rank") for r in weeks if r.get("rank")]
    return {
        "season": sid,
        "weeks": [{"w": int(r.get("section") or 0) + 1, "rank": r.get("rank"), "colo": bool(r.get("is_colosseum")),
                   "fame": int(r.get("fame") or 0), "tc": int(r.get("trophy_change") or 0)} for r in weeks],
        "fame": sum(int(r.get("fame") or 0) for r in weeks),
        "decks": sum(int(r.get("decks") or 0) for r in weeks),
        "avg_rank": round(sum(ranks) / len(ranks), 1) if ranks else None,
        "wins": sum(1 for r in ranks if r == 1),
        "tc": tc, "start": start, "end": end,
        "players": len([a for a in ps if a["weeks"]]),
        "awards": aw,
        # поіменно, від найбільшої слави — для «🏆 Твій сезон» (clan_bot/season_personal.py)
        "table": sorted(ps, key=lambda a: -a["fame"]),
        "n_weeks": n,
    }


def for_clan(tag, sid=None):
    from .cw_week_archive import cw_week_archive_rows
    from .templates_db import db

    rows = cw_week_archive_rows(tag)
    sid = sid if sid is not None else last_finished_season(rows)
    if sid is None:
        return None
    head = (((db.get("clans") or {}).get(_norm(tag)) or {}).get("head") or {})
    return compute(rows, sid, head.get("war_trophies"))


# ------------------------------------------------------------------ тексти
AWARDS = (  # (ключ, гліф, uk, en)
    ("mvp", "♛", "MVP сезону", "Season MVP"),
    ("growth", "▲", "Найбільший ріст", "Biggest growth"),
    ("iron", "✓", "Залізна людина", "Iron man"),
    ("sniper", "◎", "Снайпер", "Sniper"),
    ("record", "★", "Рекордний тиждень", "Record week"),
    ("rookie", "✦", "Найкращий новачок", "Best rookie"),
)


def _num(v):
    return f"{int(v):,}".replace(",", " ")


def award_value(key, a, uk=True):
    if key == "mvp":
        return f"{_num(a['value'])} {'медалей' if uk else 'medals'}"
    if key == "growth":
        return f"+{_num(a['value'])} {'за тиждень' if uk else 'a week'}"
    if key == "iron":
        n = a["value"]
        return (f"{n} · усі колоди всіх тижнів" if uk else f"{n} · every deck, every week")
    if key == "sniper":
        return f"{a['value']} {'на колоду' if uk else 'per deck'}"
    if key == "record":
        return f"{_num(a['value'])} · W{a['week']}"
    if key == "rookie":
        return f"{_num(a['value'])} {'за' if uk else 'in'} {a['weeks']} {'тиж.' if uk else 'wks'}"
    return ""


def _clean(name):
    import re

    return re.sub(r"</?c\d*>", "", str(name or ""))


def award_names(key, a, limit=3):
    if key == "iron":
        names = [_clean(x) for x in a["names"]]
        more = len(names) - limit
        return ", ".join(names[:limit]) + (f" +{more}" if more > 0 else "")
    return _clean(a["name"])


def caption(s, clan_name, lang="uk"):
    import html

    uk = lang != "en"
    medal = {1: "🥇", 2: "🥈", 3: "🥉"}
    places = " ".join(f"{'🏛' if w['colo'] else 'W' + str(w['w'])}{medal.get(w['rank'], '·' + str(w['rank'] or '—'))}"
                      for w in s["weeks"])
    out = [f"🏆 <b>{'Підсумок сезону' if uk else 'Season wrap-up'} {s['season']}</b> · {html.escape(clan_name)}", "",
           f"🎖 {'Медалей' if uk else 'Medals'}: <b>{_num(s['fame'])}</b> · {'місця' if uk else 'places'}: {places}"]
    if s.get("start") is not None:
        out.append(f"🏆 {'Кубки КВ' if uk else 'War trophies'}: {_num(s['start'])} → <b>{_num(s['end'])}</b> "
                   f"({s['tc']:+d})")
    out.append("")
    emo = {"mvp": "👑", "growth": "📈", "iron": "🛡", "sniper": "🎯", "record": "🔥", "rookie": "🆕"}
    for key, _g, t_uk, t_en in AWARDS:
        a = s["awards"].get(key)
        if a:
            out.append(f"{emo[key]} <b>{t_uk if uk else t_en}</b> — {html.escape(award_names(key, a, 5))} "
                       f"({award_value(key, a, uk)})")
    out += ["", ("Дякуємо всім, хто грав! Новий сезон — нові рекорди 💪" if uk
                 else "Thanks to everyone who played! New season — new records 💪")]
    return "\n".join(out)


# ------------------------------------------------------------------ картинка
def canvas(W, H):
    """Фон карток сезону: нічне небо → фіолет і золоте сяйво вгорі праворуч. (img RGB, draw з RGBA-змішуванням)."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (W, H), (16, 20, 44))
    d = ImageDraw.Draw(img)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=(int(16 + 30 * k), int(20 + 4 * k), int(44 + 34 * k)))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for r in range(420, 0, -12):
        a = int(70 * (1 - r / 420) ** 2)
        gd.ellipse([W - 160 - r, 120 - r, W - 160 + r, 120 + r], fill=(255, 190, 70, a))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
    # RGBA-малювання по RGB-картинці — напівпрозорі плитки змішуються з фоном, а не затирають його
    return img, ImageDraw.Draw(img, "RGBA")


def render(s, clan_name, clan_tag, badge_png=None, lang="uk", bot_name=None):
    from PIL import Image

    from .profile_card import GOLD, HINT, TEXT, _font, clean_text

    uk = lang != "en"
    W, H = 1080, 1350
    img, d = canvas(W, H)

    x0 = 70
    hx = x0                                              # де починається текст шапки (без емблеми — від краю)
    if badge_png:
        try:
            b = Image.open(io.BytesIO(badge_png)).convert("RGBA").resize((150, 150))
            img.paste(b, (x0 - 10, 60), b)
            hx = x0 + 160
        except Exception:  # noqa: BLE001
            pass
    d.text((hx, 78), ("ПІДСУМОК СЕЗОНУ" if uk else "SEASON WRAP-UP") + f" {s['season']}",
           font=_font(30, True), fill=GOLD)
    name = clean_text(clan_name) or f"#{clan_tag}"
    f = _font(62, True)
    while d.textlength(name, font=f) > W - hx - 60 and f.size > 34:
        f = _font(f.size - 4, True)
    d.text((hx, 116), name, font=f, fill=TEXT)
    d.text((hx, 192), f"#{_norm(clan_tag)}", font=_font(26), fill=HINT)

    # три плитки
    def tile(x, y, w, h, cap, val, sub=None, accent=GOLD):
        d.rounded_rectangle([x, y, x + w, y + h], 26, fill=(255, 255, 255, 18), outline=(255, 255, 255, 40), width=2)
        d.text((x + 26, y + 22), cap, font=_font(22, True), fill=HINT)
        fv = _font(52, True)
        while d.textlength(val, font=fv) > w - 50 and fv.size > 28:
            fv = _font(fv.size - 3, True)
        d.text((x + 26, y + 58), val, font=fv, fill=accent)
        if sub:
            d.text((x + 26, y + h - 44), sub, font=_font(22), fill=HINT)

    y = 270
    tw = (W - 2 * x0 - 2 * 24) // 3
    tile(x0, y, tw, 170, "МЕДАЛІ" if uk else "MEDALS", _num(s["fame"]),
         f"{_num(s['decks'])} {'колод' if uk else 'decks'}")
    if s.get("end") is not None:
        tile(x0 + tw + 24, y, tw, 170, "КУБКИ КВ" if uk else "WAR TROPHIES", _num(s["end"]),
             f"{'старт' if uk else 'start'} {_num(s['start'])} · {s['tc']:+d}", accent=(120, 220, 150) if s["tc"] >= 0 else (255, 120, 120))
    else:
        tile(x0 + tw + 24, y, tw, 170, "КУБКИ КВ" if uk else "WAR TROPHIES", f"{s['tc']:+d}")
    tile(x0 + 2 * (tw + 24), y, tw, 170, "СЕР. МІСЦЕ" if uk else "AVG PLACE",
         str(s["avg_rank"] or "—"), (f"{s['wins']} × 1-ше місце" if uk else f"{s['wins']} × 1st") if s["wins"] else None)

    # місця по тижнях
    y = 476
    d.text((x0, y), "МІСЦЯ ПО ТИЖНЯХ" if uk else "PLACES BY WEEK", font=_font(24, True), fill=HINT)
    medal = {1: (255, 205, 80), 2: (205, 215, 230), 3: (222, 150, 95)}
    n = len(s["weeks"])
    step = min(180, (W - 2 * x0) // max(1, n))
    for i, w in enumerate(s["weeks"]):
        cx, cy = x0 + 50 + i * step, y + 95
        col = medal.get(w["rank"], (110, 120, 150))
        d.ellipse([cx - 46, cy - 46, cx + 46, cy + 46], fill=col + (255,))
        rk = str(w["rank"] or "—")
        fr = _font(44, True)
        d.text((cx - d.textlength(rk, font=fr) / 2, cy - 28), rk, font=fr, fill=(20, 22, 40))
        lab = ("КОЛІЗЕЙ" if uk else "COLOSSEUM") if w["colo"] else f"W{w['w']}"
        fl = _font(20, True)
        d.text((cx - d.textlength(lab, font=fl) / 2, cy + 56), lab, font=fl, fill=GOLD if w["colo"] else HINT)

    # номінації 2 × 3
    y = 690
    d.text((x0, y), "НОМІНАЦІЇ СЕЗОНУ" if uk else "SEASON AWARDS", font=_font(24, True), fill=HINT)
    cw, ch, gap = (W - 2 * x0 - 24) // 2, 170, 22
    k = 0
    for key, glyph, t_uk, t_en in AWARDS:
        a = s["awards"].get(key)
        if not a:
            continue
        cx = x0 + (k % 2) * (cw + 24)
        cy = y + 44 + (k // 2) * (ch + gap)
        d.rounded_rectangle([cx, cy, cx + cw, cy + ch], 26, fill=(255, 255, 255, 16), outline=(255, 196, 64, 70), width=2)
        d.ellipse([cx + 22, cy + 30, cx + 102, cy + 110], fill=(255, 196, 64, 255))
        fg = _font(46, True)
        d.text((cx + 62 - d.textlength(glyph, font=fg) / 2, cy + 40), glyph, font=fg, fill=(30, 24, 50))
        d.text((cx + 124, cy + 26), t_uk if uk else t_en, font=_font(22, True), fill=GOLD)
        if key == "iron":
            nms = [clean_text(_clean(x)) for x in a["names"]]
            nm = ", ".join(nms[:2]) + (f" +{len(nms) - 2}" if len(nms) > 2 else "")
        else:
            nm = clean_text(award_names(key, a, 2)) or "—"
        fn = _font(34, True)
        while d.textlength(nm, font=fn) > cw - 140 and fn.size > 20:
            fn = _font(fn.size - 2, True)
        d.text((cx + 124, cy + 60), nm, font=fn, fill=TEXT)
        d.text((cx + 124, cy + 112), award_value(key, a, uk), font=_font(22), fill=HINT)
        k += 1
        if k >= 6:
            break

    foot = f"CR Clan Helper{' · @' + bot_name if bot_name else ''}"
    ff = _font(24, True)
    d.text(((W - d.textlength(foot, font=ff)) / 2, H - 60), foot, font=ff, fill=HINT)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    out.seek(0)
    return out


def _badge(tag):
    from .clan_badge import badge_png
    from .templates_db import db

    head = (((db.get("clans") or {}).get(_norm(tag)) or {}).get("head") or {})
    if not head.get("badge_id"):
        return None
    wt = int(head.get("war_trophies") or 0)
    tier = "legendary" if wt >= 3000 else "gold" if wt >= 1500 else "silver" if wt >= 600 else "bronze"
    try:
        return badge_png(head["badge_id"], tier=tier)
    except Exception:  # noqa: BLE001
        return None


def send(bot, chat_id, tag, conf, sid=None, bot_name=None, reply_markup=None):
    """Картинка + підпис у чат. True — надіслано."""
    s = for_clan(tag, sid)
    if not s:
        return False
    lang = (conf or {}).get("language") or "uk"
    name = (conf or {}).get("name") or f"#{_norm(tag)}"
    png = render(s, name, tag, _badge(tag), lang, bot_name)
    bot.send_photo(chat_id, png, caption=caption(s, name, lang)[:1024], parse_mode="HTML", reply_markup=reply_markup)
    return True


# ------------------------------------------------------------------ розклад
def _state(db):
    return db.setdefault(STATE, {})


def run_tick(bot, db, save, owner_id, now=None, bot_name=None):
    """
    Щогодини: у кого щойно закінчився сезон — пост у чат клану (якщо розсилку погоджено), інакше —
    один перегляд власнику з кнопкою «✅ Розсилати».
    """
    from telebot import types

    from .clan_api import setting_enabled
    from .cw_week_archive import cw_week_archive_rows
    from .logging_config import _get_timezone

    st = _state(db)
    sent = st.setdefault("sent", {})
    now = now or time.time()
    changed = False
    for tag, conf in list((db.get("clans") or {}).items()):
        if not conf or conf.get("paused") or not conf.get("main_chat_id"):
            continue
        sid = finished_season(cw_week_archive_rows(tag), now)
        if sid is None or sent.get(tag) == sid:
            continue
        if not setting_enabled(conf, SETTING):
            continue
        from datetime import datetime, timezone

        local = datetime.fromtimestamp(now, timezone.utc).astimezone(_get_timezone(conf.get("timezone") or "Europe/Kyiv"))
        if local.hour < POST_FROM_HOUR or local.hour >= 22:
            continue
        if not st.get("approved"):
            if st.get("preview") != sid and owner_id:
                st["preview"] = sid
                save(db)
                kb = types.InlineKeyboardMarkup()
                kb.row(types.InlineKeyboardButton("✅ Розсилати в чати кланів", callback_data="swr_ok"),
                       types.InlineKeyboardButton("✖️ Ні", callback_data="swr_no"))
                try:
                    bot.send_message(owner_id, "🏆 Сезон закінчився — ось як виглядатимуть «Підсумок сезону» в чаті "
                                               "клану і «Твій сезон» у приват кожному прив'язаному гравцю. Натисни "
                                               "«✅», і бот розсилатиме їх сам після кожного колізею (у клану є "
                                               "вимикач у Налаштуваннях, у гравця — кнопка «🔕»).")
                    _owner_personal_preview(bot, db, owner_id, sid, bot_name)
                    send(bot, owner_id, tag, conf, sid, bot_name, reply_markup=kb)
                except Exception as e:  # noqa: BLE001
                    logger.warning("season_wrapped: перегляд власнику: %s", e)
            continue
        sent[tag] = sid                         # ДО надсилання: збій не повторює пост щогодини
        save(db)
        changed = True
        try:
            if send(bot, conf["main_chat_id"], tag, conf, sid, bot_name):
                logger.info("season_wrapped: %s сезон %s — у чаті", tag, sid)
        except Exception as e:  # noqa: BLE001
            logger.warning("season_wrapped: %s: %s", tag, e)
        try:                                     # 🏆 «Твій сезон» — у приват складу (clan_bot/season_personal.py)
            from . import season_personal

            season_personal.send_clan(bot, db, save, tag, sid, bot_name)
        except Exception as e:  # noqa: BLE001
            logger.warning("season_personal: %s: %s", tag, e)
    return changed


def _owner_personal_preview(bot, db, owner_id, sid, bot_name):
    """«Твій сезон» власника (перший його акаунт, що грав цей сезон) — щоб побачив, що отримають гравці."""
    from . import archive_store, season_personal
    from .weekly_digest import linked_accounts

    catalog = (archive_store.deck_meta() or {}).get("catalog") or {}
    vals = season_personal.bot_wide_fpd(db, sid)
    for tag, _p in linked_accounts(db, owner_id):
        if season_personal.send_one(bot, db, owner_id, tag, sid, "uk", catalog, vals, bot_name):
            return True
    return False


def on_callback(bot, call, db, save, owner_id):
    """swr_ok / swr_no — рішення власника щодо розсилки."""
    from .config_runtime import is_bot_owner

    if call.from_user.id != owner_id and not is_bot_owner(call.from_user.id):
        bot.answer_callback_query(call.id)
        return
    st = _state(db)
    st["approved"] = call.data == "swr_ok"
    save(db)
    bot.answer_callback_query(call.id, "✅ Розсилаю після кожного колізею" if st["approved"] else "Добре, не розсилаю")
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
