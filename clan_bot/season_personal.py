"""
🏆 «Твій сезон» — особистий підсумок сезону КВ у приват (власник, 15.10.2026: «великий пост аналітики: як КВ в тебе
йшло, якими колодами грав, який рейтинг… приходить у приватні після колізею»).

Що в ньому (картинка + підпис):
- медалі, колоди «64/64», слава на колоду; місце в клані й «краще за X% гравців усіх кланів бота» (за славою на
  колоду серед тих, хто відіграв щонайменше половину колод сезону);
- проти минулого сезону — середня слава за тиждень;
- по тижнях — слава й колоди (колізей позначено);
- 🔥 рекорд вогника (`cw_streak`), КВ-колоди з відсотком перемог (архів колод свого клану, бої 1 на 1 за ~28 днів);
- номінації сезону, якщо людина їх узяла, і одна порада на новий сезон за найслабшим місцем.

Кому: прив'язаним гравцям кланів, де увімкнено `season_wrapped_post`, і лише після того, як власник погодив
розсилку (`season_wrapped.approved`). Людина вимикає собі кнопкою «🔕» (`db["season_dm_off"]`). Хто заблокував
бота (`dm_unreachable`) — пропускаємо. Позначка на людину й сезон ставиться ДО надсилання; між людьми пауза.
"""
import html
import io
import threading
import time

from .logging_config import module_logger

logger = module_logger(__name__)

OFF = "season_dm_off"
CB_OFF = "sdm_off"
PAUSE_SEC = 1.0
MIN_SHARE = 0.5          # для «серед усіх кланів бота» — хто відіграв щонайменше половину колод сезону


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def _num(v):
    return f"{int(v):,}".replace(",", " ")


def bot_wide_fpd(db, sid):
    """Слава на колоду за сезон усіх гравців усіх кланів бота (звичайні тижні), відсортовано."""
    from . import season_wrapped
    from .cw_week_archive import cw_week_archive_rows

    vals = []
    for tag in (db.get("clans") or {}):
        s = season_wrapped.compute(cw_week_archive_rows(tag), sid)
        if not s:
            continue
        full = 16 * sum(1 for w in s["weeks"] if not w["colo"])
        for a in s["table"]:
            if a["decks_n"] and a["decks_n"] >= MIN_SHARE * full:
                vals.append(a["fame_n"] / a["decks_n"])
    return sorted(vals)


def _deck_rows(clan_tag, tag, catalog):
    from . import archive_store
    from .war_insights import deck_name

    own = (archive_store.own_decks_for(clan_tag) or {}).get("players") or {}
    decks = next((v for k, v in own.items() if _norm(k) == _norm(tag)), None) or []
    out = []
    for d in sorted(decks, key=lambda d: -int(d.get("uses") or 0))[:4]:
        dec, w = int(d.get("decided") or 0), int(d.get("wins") or 0)
        out.append({"name": deck_name(d.get("ids"), catalog), "wins": w, "decided": dec,
                    "wr": round(100 * w / dec) if dec else None,
                    "ids": list(d.get("ids") or []), "evo": d.get("evo") or []})
    return out


def _signed(v):
    """+3 650 / −120 — з пробілом тисяч, як решта чисел."""
    return ("+" if v >= 0 else "−") + _num(abs(v))


def _catalog():
    from . import archive_store

    return (archive_store.deck_meta() or {}).get("catalog") or {}


def _prev_txt(d, uk):
    """«11 238 · 4 тиж. → +912» — медалі минулого сезону; різниця лише за однакової кількості тижнів."""
    if d.get("prev_fame") is None:
        return None
    t = f"{_num(d['prev_fame'])} · {d['prev_weeks']} {'тиж.' if uk else 'wks'}"
    return t + (f" → {_signed(d['diff'])}" if d.get("diff") is not None else "")


def build(db, tag, sid, catalog=None, bot_vals=None):
    """Дані для однієї людини-акаунта або None (у сезоні не грав / даних замало)."""
    from . import cw_streak, season_wrapped
    from .cw_week_archive import cw_week_archive_rows

    p = (db.get("players") or {}).get(_norm(tag)) or (db.get("players") or {}).get("#" + _norm(tag)) or {}
    clan_tag = _norm(p.get("clan_tag"))
    if not clan_tag:
        return None
    rows = cw_week_archive_rows(clan_tag)
    s = season_wrapped.compute(rows, sid)
    if not s:
        return None
    me = next((a for a in s["table"] if a["tag"] == _norm(tag)), None)
    if not me or not me["decks"]:
        return None
    # Місце — серед ТЕПЕРІШНЬОГО складу (власник, 17.11.2026: «4 з 67 — притримуйся актуальної 50-ки»): за сезон
    # у таблиці набирається й тих, хто вже пішов. Сам гравець вийшов — рахуємо, як було.
    roster = {_norm(t) for t, pp in (db.get("players") or {}).items()
              if pp and pp.get("in_clan") and _norm(pp.get("clan_tag")) == clan_tag}
    table = [a for a in s["table"] if a["tag"] in roster] if _norm(tag) in roster else list(s["table"])
    place = table.index(me) + 1
    fpd = round(me["fame_n"] / me["decks_n"], 1) if me["decks_n"] else None
    pct = None
    if fpd and bot_vals:
        below = sum(1 for v in bot_vals if v < fpd)
        pct = round(100 * below / len(bot_vals))
    prev = season_wrapped.compute(rows, (sid or 0) - 1)
    prev_me = next((a for a in (prev or {}).get("table") or [] if a["tag"] == _norm(tag)), None)
    growth = None
    if prev_me and prev_me["weeks"] and me["weeks"]:
        growth = round(me["fame"] / me["weeks"] - prev_me["fame"] / prev_me["weeks"])
    # Минулий сезон цілими числами (власник, 17.11.2026: «+912 за тиждень» — незрозуміло): медалі за сезон і
    # різниця — лише коли тижнів однаково, інакше «за 4 тиж.» проти «за 5 тиж.» нечесно віднімати.
    prev_fame = int(prev_me["fame"]) if prev_me and prev_me["weeks"] else None
    prev_weeks = int(prev_me["weeks"]) if prev_me else 0
    diff = int(me["fame"]) - prev_fame if prev_fame is not None and prev_weeks == int(me["weeks"]) else None
    awards = []
    for key, glyph, t_uk, t_en in season_wrapped.AWARDS:
        a = s["awards"].get(key)
        if a and (a.get("tag") == _norm(tag) or _norm(tag) in (a.get("tags") or [])):
            awards.append((key, t_uk, t_en))
    full = 16 * s["n_weeks"]
    conf = (db.get("clans") or {}).get(clan_tag) or {}
    return {
        "season": sid, "tag": _norm(tag), "name": me["name"], "clan": conf.get("name") or f"#{clan_tag}",
        "clan_tag": clan_tag, "main_chat_id": conf.get("main_chat_id"),
        "fame": me["fame"], "decks": me["decks"], "full": full, "fpd": fpd, "place": place, "of": len(table),
        "pct": pct, "bot_n": len(bot_vals or []), "growth": growth,
        "prev_fame": prev_fame, "prev_weeks": prev_weeks, "diff": diff,
        "weeks": me["per_week"], "streak": cw_streak.best(db, tag),
        "decks_list": _deck_rows(clan_tag, tag, catalog if catalog is not None else _catalog()), "awards": awards,
        "median_fpd": _median([a["fame_n"] / a["decks_n"] for a in s["table"] if a["decks_n"]]),
    }


def _median(xs):
    xs = sorted(xs)
    if not xs:
        return None
    m = len(xs) // 2
    return round(xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2, 1)


def advice(d, lang="uk"):
    """Одна порада на новий сезон — за найслабшим місцем."""
    uk = lang != "en"
    miss = d["full"] - d["decks"]
    if miss >= 8:
        return (f"Ти пропустив {miss} колод — це ~{_num(miss * (d['fpd'] or 150))} медалей клану. Увімкни нагадування "
                f"в боті, і ні одна колода не згорить." if uk else
                f"You missed {miss} decks — about {_num(miss * (d['fpd'] or 150))} clan medals. Turn on reminders in "
                f"the bot so no deck burns out.")
    if d["fpd"] and d["median_fpd"] and d["fpd"] < d["median_fpd"] - 5:
        return ("Колоди ти граєш усі — тепер сила: глянь «🎯 Мій сет» у застосунку, він складе сет під твою прокачку."
                if uk else "You play every deck — now power: check “🎯 My set” in the app, it builds a set for your levels.")
    if d["growth"] is not None and d["growth"] < -200:
        return ("Сезон вийшов слабшим за минулий — почни новий з колод мети: «Колоди → Мета КВ»." if uk else
                "This season was weaker than the last — start the new one with meta decks: “Decks → War meta”.")
    return ("Сильний сезон! Тримай темп — і спробуй потрапити в номінації наступного підсумку." if uk else
            "A strong season! Keep the pace — and aim for an award in the next wrap-up.")


def caption(d, lang="uk"):
    uk = lang != "en"
    from .season_wrapped import _clean

    name = html.escape(_clean(d["name"]))
    out = [f"🏆 <b>{'Твій сезон' if uk else 'Your season'} {d['season']}</b> · {name} ({html.escape(d['clan'])})", ""]
    out.append(f"🎖 {'Медалі' if uk else 'Medals'}: <b>{_num(d['fame'])}</b> · {'колоди' if uk else 'decks'} "
               f"<b>{d['decks']}/{d['full']}</b>" + (f" · <b>{d['fpd']}</b> {'на колоду' if uk else 'per deck'}"
                                                     if d["fpd"] else ""))
    line = f"📊 {'Місце в клані' if uk else 'Clan place'}: <b>#{d['place']}</b> {'з' if uk else 'of'} {d['of']}"
    if d["pct"] is not None and d["bot_n"] >= 20:
        line += (f" · {'краще за' if uk else 'better than'} <b>{d['pct']}%</b> "
                 f"{'гравців усіх кланів бота' if uk else 'of players in all bot clans'}")
    out.append(line)
    if _prev_txt(d, uk):
        out.append(f"🗂 {'Минулий сезон' if uk else 'Last season'}: <b>{_prev_txt(d, uk)}</b>")
    if d["streak"]:
        out.append(f"🔥 {'Рекорд вогника' if uk else 'Best streak'}: <b>{d['streak']}</b> "
                   f"{'бойових днів поспіль із 4/4' if uk else 'battle days in a row with 4/4'}")
    wk = " · ".join(f"{'🏛' if c else 'W' + str(w)} {_num(f)} ({dd})" for w, f, dd, c in d["weeks"])
    out += ["", f"🗓 {'По тижнях' if uk else 'By week'}: {wk}"]
    if d["decks_list"]:
        out += ["", f"🃏 <b>{'Твої КВ-колоди' if uk else 'Your war decks'}</b>"]
        for k, x in enumerate(d["decks_list"], 1):
            wr = (f" — {x['wins']}/{x['decided']} {'перемог' if uk else 'wins'}" if x["decided"] else "")
            out.append(f"{k}. {html.escape(x['name'])}{wr}")
    if d["awards"]:
        out += ["", "🏅 " + ", ".join(f"<b>{a[1] if uk else a[2]}</b>" for a in d["awards"]) + "!"]
    out += ["", "💡 " + advice(d, lang)]
    return "\n".join(out)


def render(d, lang="uk", bot_name=None):
    from .profile_card import GOLD, HINT, TEXT, _font, clean_text
    from .season_wrapped import _clean, canvas

    uk = lang != "en"
    W, H = 1080, 1350
    img, dr = canvas(W, H)
    x0 = 70
    dr.text((x0, 70), ("ТВІЙ СЕЗОН" if uk else "YOUR SEASON") + f" {d['season']}", font=_font(30, True), fill=GOLD)
    nm = clean_text(_clean(d["name"])) or d["tag"]
    f = _font(66, True)
    while dr.textlength(nm, font=f) > W - 2 * x0 and f.size > 34:
        f = _font(f.size - 4, True)
    dr.text((x0, 108), nm, font=f, fill=TEXT)
    dr.text((x0, 190), clean_text(d["clan"]), font=_font(28), fill=HINT)

    def tile(x, y, w, h, cap, val, sub=None, accent=GOLD):
        dr.rounded_rectangle([x, y, x + w, y + h], 26, fill=(255, 255, 255, 18), outline=(255, 255, 255, 40), width=2)
        dr.text((x + 24, y + 20), cap, font=_font(21, True), fill=HINT)
        fv = _font(50, True)
        while dr.textlength(val, font=fv) > w - 44 and fv.size > 26:
            fv = _font(fv.size - 3, True)
        dr.text((x + 24, y + 54), val, font=fv, fill=accent)
        if sub:
            dr.text((x + 24, y + h - 42), sub, font=_font(21), fill=HINT)

    tw = (W - 2 * x0 - 2 * 22) // 3
    y = 260
    tile(x0, y, tw, 160, "МЕДАЛІ" if uk else "MEDALS", _num(d["fame"]))
    tile(x0 + tw + 22, y, tw, 160, "КОЛОДИ" if uk else "DECKS", f"{d['decks']}/{d['full']}",
         accent=(120, 220, 150) if d["decks"] >= d["full"] else GOLD)
    tile(x0 + 2 * (tw + 22), y, tw, 160, "НА КОЛОДУ" if uk else "PER DECK", str(d["fpd"] or "—"),
         (f"{'медіана' if uk else 'median'} {d['median_fpd']}" if d["median_fpd"] else None))
    y = 444
    tile(x0, y, tw, 160, "МІСЦЕ В КЛАНІ" if uk else "CLAN PLACE", f"#{d['place']}", f"{'з' if uk else 'of'} {d['of']}")
    if d["pct"] is not None and d["bot_n"] >= 20:
        tile(x0 + tw + 22, y, tw, 160, "СЕРЕД УСІХ" if uk else "AMONG ALL", f"{d['pct']}%",
             "краще за стількох" if uk else "you beat this many")
    else:
        tile(x0 + tw + 22, y, tw, 160, "МИНУЛИЙ СЕЗОН" if uk else "LAST SEASON",
             _signed(d["diff"]) if d.get("diff") is not None else (_num(d["prev_fame"]) if d.get("prev_fame") is not None
                                                                   else "—"),
             (f"{_num(d['prev_fame'])} {'медалей' if uk else 'medals'}" if d.get("diff") is not None else
              (f"{d['prev_weeks']} {'тиж.' if uk else 'wks'}" if d.get("prev_fame") is not None else None)))
    tile(x0 + 2 * (tw + 22), y, tw, 160, "ВОГНИК" if uk else "STREAK", "    " + str(d["streak"] or 0),
         "днів 4/4 поспіль" if uk else "4/4 days in a row", accent=(255, 150, 70))
    from .week_card import fire_icon

    fi = fire_icon(48)
    if fi is not None:                          # 🔥 справжнім емодзі перед числом
        img.paste(fi, (x0 + 2 * (tw + 22) + 24, y + 56), fi)

    # тижні стовпчиками
    y = 640
    dr.text((x0, y), "ПО ТИЖНЯХ" if uk else "BY WEEK", font=_font(23, True), fill=HINT)
    n = len(d["weeks"]) or 1
    bw = min(150, (W - 2 * x0 - 20 * (n - 1)) // n)
    top, base = y + 50, y + 250
    mx = max([f for _w, f, _d, _c in d["weeks"]] + [1])
    for i, (w, fm, dk, colo) in enumerate(d["weeks"]):
        x = x0 + i * (bw + 20)
        h = max(6, int((base - top) * fm / mx))
        col = (255, 196, 64) if colo else ((75, 208, 122) if dk >= 16 else (255, 176, 32) if dk >= 12 else (255, 92, 92))
        dr.rounded_rectangle([x, base - h, x + bw, base], 14, fill=col + (235,))
        lab = _num(fm)
        fl = _font(22, True)
        dr.text((x + (bw - dr.textlength(lab, font=fl)) / 2, base - h - 30), lab, font=fl, fill=TEXT)
        cap = (("КОЛІЗЕЙ" if uk else "COLO") if colo else f"W{w}") + f" · {dk}"
        fc = _font(19, True)
        dr.text((x + (bw - dr.textlength(cap, font=fc)) / 2, base + 10), cap, font=fc, fill=GOLD if colo else HINT)

    # колоди + номінації
    y = 940
    if d["decks_list"]:
        dr.text((x0, y), "ТВОЇ КВ-КОЛОДИ" if uk else "YOUR WAR DECKS", font=_font(23, True), fill=HINT)
        for k, x in enumerate(d["decks_list"][:4]):
            yy = y + 44 + k * 52
            dr.rounded_rectangle([x0, yy, W - x0, yy + 44], 14, fill=(255, 255, 255, 14))
            dr.text((x0 + 18, yy + 9), clean_text(x["name"])[:40], font=_font(24, True), fill=TEXT)
            if x["decided"]:
                wr = f"{x['wins']}/{x['decided']}"
                fw = _font(24, True)
                dr.text((W - x0 - 18 - dr.textlength(wr, font=fw), yy + 9), wr, font=fw,
                        fill=(120, 220, 150) if x["wr"] >= 50 else (255, 140, 140))
        y += 44 + 52 * min(4, len(d["decks_list"])) + 16
    if d["awards"]:
        txt = " · ".join((a[1] if uk else a[2]) for a in d["awards"])
        dr.rounded_rectangle([x0, y, W - x0, y + 64], 20, fill=(255, 196, 64, 230))
        ft = _font(28, True)
        dr.text(((W - dr.textlength("★ " + txt, font=ft)) / 2, y + 15), "★ " + txt, font=ft, fill=(30, 24, 50))
    foot = f"CR Clan Helper{' · @' + bot_name if bot_name else ''}"
    ff = _font(24, True)
    dr.text(((W - dr.textlength(foot, font=ff)) / 2, H - 60), foot, font=ff, fill=HINT)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    out.seek(0)
    return out


def keyboard(d, lang="uk"):
    from telebot import types

    from .handlers_commands import build_miniapp_button

    uk = lang != "en"
    kb = types.InlineKeyboardMarkup()
    if d.get("main_chat_id"):
        b1 = build_miniapp_button(d["main_chat_id"], lang, label="👤 Мій профіль" if uk else "👤 My profile",
                                  private=True, tab="profile", player=d["tag"])
        b2 = build_miniapp_button(d["main_chat_id"], lang, label="🎯 Мій сет" if uk else "🎯 My set",
                                  private=True, tab="decks")
        btns = [b for b in (b1, b2) if b]
        if btns:
            kb.row(*btns)
    kb.row(types.InlineKeyboardButton("🔕 Не надсилати підсумок сезону" if uk else "🔕 Stop season wrap-ups",
                                      callback_data=CB_OFF))
    return kb


def rich_html(d, lang="uk", img_url=None, decks_img=None):
    """
    «Твій сезон» як rich-повідомлення (17.11.2026): інфографіка зверху (та сама картинка), під нею ті самі цифри
    нативними таблицями — підсумок, тижні зі смужками, КВ-колоди, нагороди й порада.
    """
    from . import rich
    from .season_wrapped import _clean

    uk = lang != "en"
    e = rich.esc
    out = [f"<h3>🏆 {'Твій сезон' if uk else 'Your season'} {e(d['season'])} · {e(_clean(d['name']))}</h3>",
           f"<p>{e(d['clan'])}</p>"]
    if img_url:
        out.append(f'<img src="{e(img_url)}"/>')
    rows = [["Медалі" if uk else "Medals", f"<b>{_num(d['fame'])}</b>"],
            ["Колоди" if uk else "Decks", f"<b>{d['decks']}/{d['full']}</b> {rich.bar(d['decks'], d['full'])}"]]
    if d["fpd"]:
        rows.append(["На колоду" if uk else "Per deck", f"<b>{d['fpd']}</b>"
                     + (f" · {'медіана клану' if uk else 'clan median'} {d['median_fpd']}" if d.get("median_fpd") else "")])
    pl = f"<b>#{d['place']}</b> {'з' if uk else 'of'} {d['of']}"
    if d["pct"] is not None and d["bot_n"] >= 20:
        pl += f" · {'краще за' if uk else 'better than'} <b>{d['pct']}%</b> {'гравців бота' if uk else 'of bot players'}"
    rows.append(["Місце в клані" if uk else "Clan place", pl])
    if _prev_txt(d, uk):
        rows.append(["Минулий сезон" if uk else "Last season", f"<b>{e(_prev_txt(d, uk))}</b>"])
    if d["streak"]:
        rows.append(["Рекорд вогника" if uk else "Best streak",
                     f"🔥 <b>{d['streak']}</b> {'днів поспіль із 4/4' if uk else 'days in a row with 4/4'}"])
    out.append(rich.table(None, rows, caption="🎖 Підсумок" if uk else "🎖 Summary"))
    if d["weeks"]:
        top = max([f for _w, f, _d, _c in d["weeks"]] + [1])
        wr = [[("🏛 " + ("колізей" if uk else "colosseum")) if c else f"W{w}", f"<b>{_num(f)}</b>", f"{dd}/16",
               rich.bar(f, top)] for w, f, dd, c in d["weeks"]]
        out.append(rich.table(["Тиждень" if uk else "Week", "Медалі" if uk else "Medals",
                               "Колоди" if uk else "Decks", ""], wr, caption="🗓 По тижнях" if uk else "🗓 By week",
                              align={1: "right", 2: "center"}))
    if d["decks_list"]:
        # Колоди картинкою — картки, а не назви (власник, 17.11.2026); не вийшло — таблиця назв, як запасний варіант.
        if decks_img:
            out.append(f"<h4>{'🃏 Твої КВ-колоди' if uk else '🃏 Your war decks'}</h4>" + f'<img src="{e(decks_img)}"/>')
        else:
            dr = [[str(k), e(x["name"]), (f"{x['wins']}/{x['decided']}" if x["decided"] else "—")]
                  for k, x in enumerate(d["decks_list"], 1)]
            out.append(rich.table(["#", "Колода" if uk else "Deck", "Перемоги" if uk else "Wins"], dr,
                                  caption="🃏 Твої КВ-колоди" if uk else "🃏 Your war decks", align={2: "center"}))
    if d["awards"]:
        out.append("<p>🏅 " + ", ".join(f"<b>{e(a[1] if uk else a[2])}</b>" for a in d["awards"]) + "!</p>")
    out.append(f"<blockquote>💡 {e(advice(d, lang))}</blockquote>")
    return "".join(out)


def _decks_image(d, lang, catalog=None):
    """КВ-колоди сезону картинкою (clan_bot/set_card.py) → адреса або None."""
    decks = [x for x in d.get("decks_list") or [] if len(x.get("ids") or []) == 8]
    if not decks:
        return None
    try:
        from PIL import Image

        from . import rich, set_card
        from .weekly_digest import _sprite

        raw, index = _sprite()
        if not raw or not index:
            return None
        uk = lang != "en"
        rows = [{"ids": x["ids"], "evo": x.get("evo") or [],
                 "name": x["name"] + (f" · {x['wins']}/{x['decided']}" if x.get("decided") else "")} for x in decks]
        png = set_card.render(rows, lang, Image.open(io.BytesIO(raw)).convert("RGBA"), index,
                              catalog if catalog is not None else _catalog(),
                              title=("ТВОЇ КВ-КОЛОДИ · CR CLAN HELPER" if uk else "YOUR WAR DECKS · CR CLAN HELPER"),
                              sub="")
        return rich.share_png(png, "spd")
    except Exception as e:  # noqa: BLE001
        logger.info("season_personal: картинка колод: %s", e)
        return None


def send_one(bot, db, uid, tag, sid, lang, catalog=None, bot_vals=None, bot_name=None):
    d = build(db, tag, sid, catalog, bot_vals)
    if not d:
        return False
    from . import rich

    png = render(d, lang, bot_name)
    raw = png.getvalue()
    kb = keyboard(d, lang)

    def _photo():
        return bot.send_photo(uid, io.BytesIO(raw), caption=caption(d, lang)[:1024], parse_mode="HTML",
                              reply_markup=kb)

    # 17.11.2026: rich (картинка + таблиці); Telegram відмовив — фото з підписом, як доти.
    url = rich.share_png(raw, "sp") if rich.enabled(db) else None
    dimg = _decks_image(d, lang, catalog) if url else None
    rich.send(bot, uid, rich_html(d, lang, url, dimg), reply_markup=kb, fallback=_photo, db=db)
    return True


def recipients(db, clan_tag, sid):
    """[(uid, тег)] — прив'язані гравці клану, які ще не отримали цей сезон і не вимикали."""
    from .clan_api import setting_enabled

    conf = (db.get("clans") or {}).get(_norm(clan_tag)) or {}
    if not conf or conf.get("paused") or not setting_enabled(conf, "season_wrapped_post"):
        return []
    off = db.get(OFF) or {}
    unreachable = db.get("dm_unreachable") or {}
    done = (db.get("season_wrapped") or {}).get("dm") or {}
    out = []
    for tag, p in (db.get("players") or {}).items():
        if not p or not p.get("in_clan") or _norm(p.get("clan_tag")) != _norm(clan_tag):
            continue
        uid = p.get("telegram_user_id")
        if not uid or str(uid) in off or str(uid) in unreachable:
            continue
        if done.get(f"{uid}|{_norm(tag)}") == sid:
            continue
        out.append((int(uid), _norm(tag)))
    return out


def send_clan(bot, db, save, clan_tag, sid, bot_name=None, background=True):
    """Розсилка «Твій сезон» складу одного клану. Позначки — ДО надсилання."""
    from . import archive_store
    from .clan_api import get_private_chat_ui_lang

    rec = recipients(db, clan_tag, sid)
    if not rec:
        return 0
    done = db.setdefault("season_wrapped", {}).setdefault("dm", {})
    for uid, tag in rec:
        done[f"{uid}|{tag}"] = sid
    save(db)

    def work():
        catalog = (archive_store.deck_meta() or {}).get("catalog") or {}
        vals = bot_wide_fpd(db, sid)
        sent = 0
        for uid, tag in rec:
            try:
                if send_one(bot, db, uid, tag, sid, get_private_chat_ui_lang(uid), catalog, vals, bot_name):
                    sent += 1
            except Exception as e:  # noqa: BLE001 — одна людина не валить розсилку
                logger.info("season_personal: %s (%s): %s", uid, tag, e)
            time.sleep(PAUSE_SEC)
        logger.info("season_personal: клан %s сезон %s — надіслано %s", clan_tag, sid, sent)

    if background:
        threading.Thread(target=work, name="season_personal", daemon=True).start()
    else:
        work()
    return len(rec)


def on_off(bot, call, db, save):
    db.setdefault(OFF, {})[str(call.from_user.id)] = int(time.time())
    save(db)
    try:
        bot.answer_callback_query(call.id, "🔕 Більше не надсилатиму підсумок сезону")
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
