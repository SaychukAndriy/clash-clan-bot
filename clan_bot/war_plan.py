"""
🎯 «План на війну» — нове повідомлення середи (07.10.2026, варіант 1; поки лише тестом `/test_plan`).

Одне повідомлення замість двох («Твій сет» о 13:00 і «Нижня десятка» о 14:00). Картинка (07.10.2026, другий
підхід власника):
- угорі — кількість колод минулого тижня, показник (рейтинг на колоду за 5 тижнів, як у /rating) і місце;
- «Твій КВ-сет зараз» — 4 колоди, якими гравець грав останніми, без жодної спільної картки (так і в грі), з
  результатом кожної за 28 днів боїв 1 на 1. Доти тут стояли просто найзіграніші колоди за місяць — і вони
  ділили картки, бо колоди за місяць міняються;
- «Під твою прокачку» — 2 сети, що найближчі до його карток (`my_set.plan`, як «🎯 Мій сет» у застосунку);
- «Найсильніші в меті» — 2 топ-сети «Мети КВ» (як пост мети в середу) і що для них треба вкачати.
Кнопки — у застосунок на ці сети й на гайди telegra.ph. Окремим повідомленням слідом — як налаштувати години
нагадувань КВ і не отримувати тегів у чаті (кнопка відкриває налаштування).
Нижній десятці — той самий план з рядком «ти 47 з 49» на початку, без «наполегливо просимо».
"""
import html
import io

from .week_card import ACC, BAD, BG, GOLD, HINT, OK, PAD, PANEL, PANEL2, TEXT, WARN, _font, _num, _uk, game_order

W = 1200
TILE = 48                  # картка в сеті 2×2
OWN_TILE = 50
WEAK_MIN, WEAK_WR, GOOD_WR = 3, 40, 60
SETS_EACH = 2


def _rarity(catalog):
    return lambda c: str((catalog.get(str(c)) or [0, 0, "common"])[2] or "common")


def current_set(war):
    """
    Теперішній КВ-сет: колоди від найсвіжішої гри, жадібно без спільних карток, до 4. У грі чотири КВ-колоди
    не ділять жодної картки — колода, що перетинається зі свіжішою, лишилась у минулому сеті.
    """
    out, used = [], set()
    for d in sorted(war or [], key=lambda d: -int(d.get("last") or 0)):
        ids = {int(i) for i in d.get("ids") or []}
        if len(ids) != 8 or ids & used:
            continue
        out.append(d)
        used |= ids
        if len(out) == 4:
            break
    return out


def own_rows(decks, catalog, lang):
    """[{ids, evo, line, mark}] — у тому самому порядку (теперішній сет). Позначка лише від 3 боїв."""
    from .war_insights import deck_name

    uk = _uk(lang)
    out = []
    for dk in decks or []:
        dec, wins = int(dk.get("decided") or 0), int(dk.get("wins") or 0)
        if not dk.get("ids"):
            continue
        mark = None
        if dec:
            wr = round(wins / dec * 100)
            res = f"{wins} з {dec} ({wr}%)" if uk else f"{wins} of {dec} ({wr}%)"
            if dec >= WEAK_MIN and wr < WEAK_WR:
                mark = ("варто замінити" if uk else "worth replacing", BAD)
            elif dec >= WEAK_MIN and wr >= GOOD_WR:
                mark = ("тягне" if uk else "strong", OK)
        else:
            res = "без боїв 1 на 1" if uk else "no 1v1 battles"
        out.append({"ids": game_order(dk["ids"], dk.get("evo"), catalog), "evo": dk.get("evo") or [], "mark": mark,
                    "line": f"{deck_name(dk['ids'], catalog)[:24]} — {res}"})
    return out


def readiness(missing, evo, own_evo, catalog, own):
    """
    Готовність колоди кольором (08.10.2026, власник): «ok» — усе на рівні; «warn» — підкачати 1–2 картки або бракує
    однієї еволюції / героя / чемпіона; «bad» — бракує 3+ або більше одного особливого слота.
    `missing` — з my_set.deck_cost (картки нижче цільового рівня, зокрема невідкриті).
    """
    special = 0
    for cid, lvl in evo or []:
        if int((own_evo or {}).get(int(cid), 0)) < int(lvl):
            special += 1
    for cid, *_ in missing or []:
        if str((catalog.get(str(cid)) or [0, 0, ""])[2] or "") == "champion" and int(cid) not in (own or {}):
            special += 1
    n = len(missing or [])
    if not n and not special:
        return "ok"
    if n <= 2 and special <= 1:
        return "warn"
    return "bad"


def _set_row(title, sub, decks, own, target, rarity, catalog, own_evo=None):
    """Сет для картинки: 4 колоди (з готовністю кожної), назва, підпис і що вкачати (золото й карти до рівня)."""
    from . import my_set

    gold = cards = 0
    rows = []
    for dk in decks:
        g, c, miss = my_set.deck_cost(dk["ids"], own, target, rarity)
        gold, cards = gold + g, cards + c
        rows.append({"ids": game_order(dk["ids"], dk.get("evo"), catalog), "evo": dk.get("evo") or [],
                     "st": readiness(miss, dk.get("evo"), own_evo, catalog, own)})
    return {"title": title, "sub": sub, "decks": rows, "gold": gold, "cards": cards}


def collect(db, tag, profile_fn, lang="uk", bottom=None, meta=None, rows_fn=None, own_fn=None, matchups_fn=None,
            rating_fn=None, world=None):
    """
    Дані плану або None (немає профілю з картками чи мети). `bottom` — (місце, всього) для нижньої десятки.
    `meta` — (arch, past, catalog), `world` — знімок «Мети КВ»: розсилка рахує їх раз на прохід.
    """
    from . import archive_store, my_set
    from . import war_insights as wi
    from .analytics import analytics_thresholds
    from .weekly_meta import meta_sets
    from .week_card import rating_part, war_decks

    uk = _uk(lang)
    p = (db.get("players") or {}).get(tag) or {}
    prof = profile_fn(tag)
    if not prof or not prof.get("cards"):
        return None
    if world is None:
        world = archive_store.deck_meta() or {}
    if meta is None:
        past = [archive_store.season_snapshot("world", s["key"]).get("arch") or []
                for s in archive_store.season_list("world")]
        meta = ((world.get("arch") or [])[:60], past, world.get("catalog") or {})
    arch, past, catalog = meta
    if not arch:
        return None
    own = my_set.own_from_profile(prof)
    own_evo = {}
    for c in prof.get("cards") or []:
        try:
            own_evo[int(c.get("id"))] = int(c.get("evolutionLevel") or 0)
        except (TypeError, ValueError):
            continue
    rarity = _rarity(catalog)
    plan = my_set.plan(arch, past, own, rarity_of=rarity)
    target = plan["target"]
    mine_sets = []
    for n, s in enumerate((plan.get("sets") or [])[:SETS_EACH], 1):
        mine_sets.append(_set_row((f"ПІД ТВОЮ ПРОКАЧКУ · СЕТ {n}" if uk else f"FOR YOUR CARDS · SET {n}"), "",
                                  [arch[i] for i in s["decks"]], own, target, rarity, catalog, own_evo))
    top_sets = []
    for n, s in enumerate(meta_sets(world)[:SETS_EACH], 1):
        who = str(s.get("name") or "")[:14]
        power = s.get("power")
        top_sets.append(_set_row((f"НАЙСИЛЬНІШИЙ У МЕТІ · СЕТ {n}" if uk else f"STRONGEST IN META · SET {n}"),
                                 (f"сила {power} · {who}" if uk else f"power {power} · {who}") if power is not None else who,
                                 s["decks"][:4], own, target, rarity, catalog, own_evo))
    if not (mine_sets or top_sets):
        return None

    ctag = str(p.get("clan_tag") or "").lstrip("#").upper()
    conf = (db.get("clans") or {}).get(ctag) or {}
    low, high = analytics_thresholds(conf)
    if rows_fn is None:
        from .cw_week_archive import cw_week_archive_rows as rows_fn
    rows = rows_fn(ctag, limit=10) if ctag else []
    last = None
    if rows and rows[0].get("players"):
        me = next((x for x in rows[0]["players"] if x.get("t") == tag), None)
        if rating_fn is None:
            from .week_card import rating_rows as rating_fn
        try:
            rt = rating_part((rating_fn(ctag) or ([], None))[0], tag, wi.player_weeks(rows, tag)) if ctag else None
        except Exception:  # noqa: BLE001
            rt = None
        if me or rt:
            last = {"decks": int((me or {}).get("d") or 0) if me else None,
                    "score": rt["analytics"] if rt else None, "weeks": rt["weeks"] if rt else None,
                    "place": rt["place"] if rt else None, "of": rt["of"] if rt else None, "low": low, "high": high}
    if own_fn is None:
        own_fn = archive_store.own_decks_for
    snap = ((own_fn(ctag) or {}).get("players") or {}).get(tag) if ctag else None
    try:
        war = war_decks((matchups_fn or archive_store.matchups_for)(ctag), tag, snap) if ctag else []
    except Exception:  # noqa: BLE001
        war = []
    cur = current_set(war) or current_set(snap)
    return {"tag": tag, "name": p.get("name") or tag, "clan": conf.get("name") or ctag,
            "main_chat_id": conf.get("main_chat_id"), "target": target, "last": last,
            "war_start": str(conf.get("cw_day_end") or "").strip()[:5] or None,
            "own": own_rows(cur, catalog, lang), "mine_sets": mine_sets, "top_sets": top_sets, "bottom": bottom}


def _set_panel(d, img, box, s, target, uk, sprite, index, accent):
    from .profile_card import _tile

    x0, y0, x1, _y1 = box
    d.rounded_rectangle(box, radius=22, fill=PANEL)
    d.text((x0 + 22, y0 + 18), s["title"], font=_font(16, True), fill=accent)
    if s["sub"]:
        from .profile_card import clean_text

        d.text((x0 + 22, y0 + 42), clean_text(s["sub"]), font=_font(15), fill=HINT)   # без емодзі ніків — квадратики
    th = int(TILE * index["h"] / index["w"]) if index else int(TILE * 1.2)
    for n, dk in enumerate(s["decks"][:4]):
        yy = y0 + 70 + n * (th + 8)
        # Смужка готовності ліворуч від колоди: зелена / жовта / червона.
        d.rounded_rectangle((x0 + 8, yy + 4, x0 + 13, yy + th - 4), radius=3,
                            fill={"ok": OK, "warn": WARN, "bad": BAD}.get(dk.get("st"), HINT))
        evo = {int(a): int(b) for a, b in (dk.get("evo") or [])}
        for i, cid in enumerate(dk["ids"]):
            t = _tile(sprite, index, cid, evo.get(int(cid), 0), TILE) if sprite is not None and index else None
            if t is not None:
                img.paste(t, (x0 + 22 + i * (TILE + 12), yy), t)
    sts = [dk.get("st") for dk in s["decks"][:4]]
    ready = not (s["gold"] or s["cards"]) and all(x == "ok" for x in sts)
    if ready:
        txt, col = ("готовий — грай" if uk else "ready — play it"), OK
    else:
        txt = (f"вкачати: {_num(s['gold'])} золота · {_num(s['cards'])} карт" if uk else
               f"to upgrade: {_num(s['gold'])} gold · {_num(s['cards'])} cards")
        col = BAD if "bad" in sts else WARN
    d.text((x0 + 22, y0 + 70 + 4 * (th + 8) + 4), txt, font=_font(17, True), fill=col)


def render(data, lang="uk", sprite=None, index=None):
    from PIL import Image, ImageDraw

    from .profile_card import _tile, clean_text

    uk = _uk(lang)
    own = data["own"]
    oth = int(OWN_TILE * index["h"] / index["w"]) if index else int(OWN_TILE * 1.2)
    own_h = (70 + len(own) * (oth + 12) + 10) if own else 0
    th = int(TILE * index["h"] / index["w"]) if index else int(TILE * 1.2)
    set_h = 70 + 4 * (th + 8) + 40
    rows_n = max(len(data["mine_sets"][:SETS_EACH]), len(data["top_sets"][:SETS_EACH]))
    sets_h = rows_n * set_h + (rows_n - 1) * 20 if rows_n else 0
    H = 190 + (own_h + 20 if own else 0) + sets_h + 100
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    d.text((PAD, 34), "ПЛАН НА ВІЙНУ" if uk else "WAR PLAN", font=_font(20, True), fill=ACC)
    d.text((PAD, 64), clean_text(data["name"])[:18] or "?", font=_font(52, True), fill=TEXT)
    sub = (("Завтра КВ" if uk else "War starts tomorrow") + " · " + clean_text(data["clan"]))[:34]
    d.text((PAD, 130), sub, font=_font(21), fill=HINT)
    last = data["last"]
    if last:
        kp = []
        if last.get("decks") is not None:
            kp.append(("КОЛОДИ · МИН. ТИЖД." if uk else "DECKS · LAST WEEK", f"{last['decks']}/16",
                       OK if last["decks"] >= 16 else WARN))
        if last.get("score") is not None:
            sc = last["score"]
            wk = last.get("weeks") or 5
            kp.append(("РЕЙТИНГ НА КОЛОДУ" if uk else "SCORE PER DECK", f"{sc:.1f}",
                       OK if sc >= last["high"] else BAD if sc <= last["low"] else WARN,
                       (f"за {wk} тиж." if uk else f"over {wk} wk" + ("s" if wk != 1 else ""))))
        if last.get("place"):
            kp.append(("МІСЦЕ В РЕЙТИНГУ" if uk else "CLAN RANK",
                       f"{last['place']} з {last['of']}" if uk else f"{last['place']} of {last['of']}", TEXT))
        for i, (lab, val, col, *under) in enumerate(kp):
            kw = 190
            x = W - PAD - (len(kp) - i) * kw - (len(kp) - 1 - i) * 10
            d.rounded_rectangle((x, 40, x + kw, 150), radius=16, fill=PANEL)
            d.text((x + 16, 54), lab, font=_font(13, True), fill=HINT)
            d.text((x + 16, 80), val, font=_font(32 if len(val) < 8 else 27, True), fill=col)
            if under:
                d.text((x + 16, 122), under[0], font=_font(13), fill=HINT)

    y = 190
    if own:
        d.rounded_rectangle((PAD, y, W - PAD, y + own_h), radius=24, fill=PANEL)
        d.text((PAD + 28, y + 24), ("ТВІЙ КВ-СЕТ ЗАРАЗ · РЕЗУЛЬТАТ ЗА 28 ДНІВ, БОЇ 1 НА 1" if uk else
                                    "YOUR WAR SET NOW · 28-DAY RESULT, 1V1 BATTLES"), font=_font(19, True), fill=HINT)
        for n, o in enumerate(own):
            yy = y + 66 + n * (oth + 12)
            oevo = {int(a): int(b) for a, b in (o.get("evo") or [])}
            for i, cid in enumerate(o["ids"]):
                t = _tile(sprite, index, cid, oevo.get(int(cid), 0), OWN_TILE) if sprite is not None and index else None
                if t is not None:
                    img.paste(t, (PAD + 28 + i * (OWN_TILE + 3), yy), t)
            x = PAD + 28 + 8 * (OWN_TILE + 3) + 24
            d.text((x, yy + 6), o["line"], font=_font(20, True), fill=TEXT)
            if o["mark"]:
                d.text((x, yy + 36), o["mark"][0], font=_font(18, True), fill=o["mark"][1])
        y += own_h + 20

    half = (W - 2 * PAD - 20) // 2
    for col, (sets, accent) in enumerate(((data["mine_sets"], ACC), (data["top_sets"], GOLD))):
        for r, s in enumerate(sets[:SETS_EACH]):
            x0 = PAD + col * (half + 20)
            yy = y + r * (set_h + 20)
            _set_panel(d, img, (x0, yy, x0 + half, yy + set_h), s, data["target"], uk, sprite, index, accent)

    lx = PAD
    for col, label in ((OK, "готова" if uk else "ready"),
                       (WARN, "підкачати 1–2 / 1 ево, героя чи чемпіона" if uk else "upgrade 1–2 / 1 evo, hero or champion"),
                       (BAD, "бракує 3+" if uk else "3+ missing")):
        d.rounded_rectangle((lx, H - 66, lx + 5, H - 50), radius=3, fill=col)
        d.text((lx + 12, H - 70), label, font=_font(16), fill=HINT)
        lx += 24 + d.textlength(label, font=_font(16)) + 20
    d.text((PAD, H - 40), ("Сети — у застосунку кнопками нижче: там кожну колоду копіюють у гру · CR Clan Helper" if uk else
                           "The sets are in the app via the buttons below — copy each deck into the game there · CR Clan Helper"),
           font=_font(15), fill=HINT)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def caption(data, lang="uk", status=False):
    """
    Текст — від власника (07.10.2026): коли КВ, що таке дві пари сетів, побажання. `status` — « · ✅» у кінці
    першого рядка: стан тижневих повідомлень, кнопка «🔕/🔔» міняє його на ❌/✅ (08.10.2026).
    """
    uk = _uk(lang)
    name = html.escape(data["name"])
    lines = [(f"🎯 <b>План на війну</b> · {name}" if uk else f"🎯 <b>War plan</b> · {name}")
             + (" · ✅" if status else ""), ""]
    b = data.get("bottom")
    if b:
        lines += [(f"⚠️ Ти {b[0]} з {b[1]} у клані за 5 тижнів КВ — ці сети допоможуть піднятись." if uk else
                   f"⚠️ You are {b[0]} of {b[1]} in the clan over 5 war weeks — these sets will help you climb."), ""]
    at = data.get("war_start")
    lines += [
        ((f"<b>Уже завтра о {at} розпочинається КВ</b>" if at else "<b>Уже завтра розпочинається КВ</b>") if uk else
         (f"<b>The war starts tomorrow at {at}</b>" if at else "<b>The war starts tomorrow</b>")),
        ("1️⃣ Сети під твою прокачку — те, що найшвидше можна прокачати, і воно є метовим!" if uk else
         "1️⃣ Sets for your cards — the fastest to upgrade, and they are meta!"),
        ("2️⃣ Найсильніші сети за ефективністю перемог! Спробуй знайти той, що найбільше підходить під твій стиль "
         "гри, і прокачуй його!" if uk else
         "2️⃣ The strongest sets by win efficiency! Find the one that fits your play style best and upgrade it!"),
        "",
        "Нехай щастить на полі поєдинку!" if uk else "Good luck on the battlefield!",
    ]
    if b:
        lines.append(("<i>Не будеш на КВ — подай /причина в чаті клану, і бот не турбуватиме.</i>" if uk else
                      "<i>Missing the war? Send /причина in the clan chat and the bot won't bother you.</i>"))
    return "\n".join(lines)


def keyboard(data, lang="uk", bot_username=None, guide_url=None):
    """Сети — у застосунок (там кожну колоду копіюють у гру); гайди — сторінки telegra.ph."""
    from telebot import types

    uk = _uk(lang)
    kb = types.InlineKeyboardMarkup()
    chat = data.get("main_chat_id")
    if chat and bot_username:
        from .handlers_commands import build_startapp_param

        base = f"https://t.me/{bot_username}?startapp="
        kb.row(types.InlineKeyboardButton("🎯 Сети під мою прокачку" if uk else "🎯 Sets for my cards",
                                          url=base + build_startapp_param(chat, "decks", "MY")),
               types.InlineKeyboardButton("🌍 Найсильніші сети" if uk else "🌍 Strongest sets",
                                          url=base + build_startapp_param(chat, "decks", "M1")))
    links = [(k, (guide_url or (lambda _k: None))(k)) for k in ("decks", "player")]
    gl = [types.InlineKeyboardButton(("📖 Що таке КВ-сети" if uk else "📖 About war sets") if k == "decks"
                                     else ("📖 Гайд по боту" if uk else "📖 Bot guide"), url=u) for k, u in links if u]
    if gl:
        kb.row(*gl)
    if data.get("off_button"):
        from .war_set_post import toggle_button

        kb.row(toggle_button("wpl", False, "uk" if uk else "en"))
    return kb


def reminders_note(lang="uk"):
    """
    Друге повідомлення середи, слідом за планом (07.10.2026, власник): години нагадувань КВ під себе і без
    тегів у чаті — лише в приват; плюс перевірити, що сповіщення від бота увімкнені. (текст, клавіатура)
    """
    from telebot import types

    from .dm_reminders import DM_KIND_CW

    uk = _uk(lang)
    text = ("⏰ <b>Нагадування КВ під тебе</b>\n"
            "Можеш налаштувати години нагадувань про колоди КВ під себе і зробити так, щоб бот не тегав тебе в чаті "
            "клану, а писав лише сюди, в приват.\n\n"
            "🔔 Перевір, чи увімкнені сповіщення від бота в Telegram — інакше нагадування прийде беззвучно."
            if uk else
            "⏰ <b>War reminders your way</b>\n"
            "You can set the hours for war deck reminders and make the bot stop tagging you in the clan chat — it "
            "will write only here, in private.\n\n"
            "🔔 Check that notifications from the bot are on in Telegram — otherwise the reminder arrives silently.")
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⏰ Налаштувати нагадування КВ" if uk else "⏰ Set up war reminders",
                                      callback_data=f"dmp_open_{DM_KIND_CW}"))
    return text, kb
