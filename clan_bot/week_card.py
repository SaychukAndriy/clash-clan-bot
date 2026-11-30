"""
📬 «Тиждень гравця» — нова картка понеділка (07.10.2026, варіант 1; поки лише тестом `/test_week`).

Взяли найкраще з конкурентів (цифри тижня, останні 15 боїв, вердикт, частіші картки, найкраща колода,
«наступний крок») і додали те, чого в них немає: КВ тижня проти клану, тренд слави на колоду за 5 тижнів з
межами клану, ціль у цифрах («+51 слави — і ти 22-й»). Дані — лише те, що бот уже збирає: щоденні знімки
профілю, журнал боїв, архів тижнів КВ, вогник. Нових запитів до гри немає.

`collect` — словник даних (без мережі: джерела параметрами), `render` — PNG 1200×1290, `caption` — текст,
`keyboard` — кнопки.
"""
import html
import io
from collections import Counter

W, H = 1200, 1180
BG = (13, 19, 28)
PANEL = (22, 31, 44)
PANEL2 = (28, 39, 55)
LINE = (44, 58, 78)
TEXT = (240, 244, 250)
HINT = (128, 142, 160)
ACC = (88, 166, 255)
OK = (52, 208, 140)
BAD = (240, 96, 110)
WARN = (245, 196, 80)
GOLD = (240, 195, 90)
GOLD_LINE = (196, 150, 52)
PAD = 40
TREND_WEEKS = 5
TREND_STEP = 8           # на стільки слави на колоду тиждень має відрізнятись від свого середнього — «зростання»/«спад»
LAST_N = 15
WAR_BEST_MIN = 3          # КВ-боїв колодою за архів (28 днів), щоб назвати її найкращою
WAR_DAYS = 28
RATING_WEEKS = 5


def _font(size, bold=False):
    from .profile_card import _font as f

    return f(size, bold)


def _num(v):
    return "—" if v is None else f"{int(v):,}".replace(",", " ")


def _signed(v):
    return "—" if v is None else ("+" if v > 0 else "−" if v < 0 else "±") + _num(abs(v))


def _uk(lang):
    return lang != "en"


# --- дані ------------------------------------------------------------------------------------------------

def cw_part(rows, tag, thresholds, streak=0):
    """КВ останнього тижня архіву й тренд. None — гравця в останньому тижні немає."""
    row = rows[0] if rows else None
    if not row or not row.get("players"):
        return None
    me = next((x for x in row["players"] if x.get("t") == tag), None)
    if not me:
        return None
    rank = sorted(row["players"], key=lambda x: -int(x.get("f") or 0))
    place = next(i for i, x in enumerate(rank, 1) if x.get("t") == tag)
    prev = None
    if len(rows) > 1 and rows[1].get("players"):
        rk1 = sorted(rows[1]["players"], key=lambda x: -int(x.get("f") or 0))
        prev = next((i for i, x in enumerate(rk1, 1) if x.get("t") == tag), None)
    d, f = int(me.get("d") or 0), int(me.get("f") or 0)
    low, high = thresholds
    above = rank[place - 2] if place > 1 else None
    # Ранній фініш клану (clan_bot/early_finish.py): кільце — скільки СПРАВДІ зіграв (16/16), а слава на колоду —
    # лише на колоди, що дали славу (Bil11: 2500 / 12 = 208, а не 2500 / 16 = 156).
    played = int(me.get("d_raw") or d)
    return {"decks": played, "fame": f, "per_deck": f / d if d else 0.0, "early_finish": bool(row.get("early_finish")),
            "clan_avg": float(row.get("fame_per_deck") or 0), "place": place, "of": len(rank),
            "place_delta": (prev - place) if prev else 0, "streak": int(streak or 0), "low": low, "high": high,
            "colosseum": bool(row.get("is_colosseum")),
            "need_up": (int(above.get("f") or 0) - f + 1) if above else 0}


def trend_part(weeks, thresholds, lang):
    """weeks — war_insights.player_weeks (від свіжого). Вердикт за останнім тижнем проти свого середнього."""
    uk = _uk(lang)
    vals = [w[0] for w in reversed(weeks[:TREND_WEEKS])]
    if not vals:
        return None
    low, high = thresholds
    avg = sum(vals) / len(vals)
    prev = sum(vals[:-1]) / (len(vals) - 1) if len(vals) > 1 else vals[-1]
    diff = vals[-1] - prev
    if avg <= low:
        v = ("ЗОНА РИЗИКУ" if uk else "RISK ZONE", BAD,
             f"середнє {avg:.0f} — не вище {low:.0f}" if uk else f"average {avg:.0f} — not above {low:.0f}")
    elif len(vals) > 1 and diff >= TREND_STEP:
        v = ("ЗРОСТАННЯ" if uk else "RISING", OK, f"+{diff:.0f} до свого середнього" if uk else f"+{diff:.0f} vs your average")
    elif len(vals) > 1 and diff <= -TREND_STEP:
        v = ("СПАД" if uk else "DROPPING", BAD,
             f"−{abs(diff):.0f} до свого середнього" if uk else f"−{abs(diff):.0f} vs your average")
    else:
        v = ("СТАБІЛЬНО" if uk else "STEADY", OK if avg >= high else WARN,
             f"середнє {avg:.0f} за {len(vals)} тиж." if uk else f"average {avg:.0f} over {len(vals)} wks")
    return {"values": vals, "verdict": v[0], "color": v[1], "sub": v[2]}


def usage_part(battles, catalog, lang):
    """
    («ЧАСТІШЕ ЗА ВСЕ В КОЛОДАХ», [(id, назва, %)]). Грав однією колодою (усі по 100%) — це нічого не каже,
    тоді «ПРОТИ ЧОГО ПРОГРАЄШ»: картки суперників у програних боях.
    """
    from .player_profile import DECK_STAT_KINDS

    uk = _uk(lang)
    dk = [b for b in battles or [] if b.get("kind") in DECK_STAT_KINDS and b.get("ids")]
    name = lambda c: str((catalog.get(str(c)) or ["?"])[0])  # noqa: E731
    cnt = Counter(c for b in dk for c in b["ids"])
    top = [(c, name(c), round(n / max(1, len(dk)) * 100)) for c, n in cnt.most_common(5)]
    if top and all(x[2] >= 100 for x in top):
        lost = [b for b in dk if b.get("res") == -1 and b.get("oids")]
        oc = Counter(c for b in lost for c in b["oids"])
        if lost and oc:
            return ("ПРОТИ ЧОГО ПРОГРАЄШ" if uk else "WHAT BEATS YOU",
                    [(c, name(c), round(n / len(lost) * 100)) for c, n in oc.most_common(5)])
    return ("ЧАСТІШЕ ЗА ВСЕ В КОЛОДАХ" if uk else "MOST USED CARDS", top)


def game_order(ids, evo, catalog):
    """
    Порядок карток як у грі (те саме, що `dkOrder` у застосунку): перший слот — еволюція, другий — герой або
    чемпіон, далі решта еволюцій і героїв, потім звичайні. API віддає вісімку в довільному порядку, і без цього
    колода на картинці не схожа на ту, що людина бачить у клієнті (07.10.2026, власник).
    """
    m = {int(a): int(b) for a, b in (evo or [])}

    def champ(i):
        return str((catalog.get(str(i)) or [0, 0, ""])[2] or "") == "champion"

    ids = [int(i) for i in ids or []]
    evos = [i for i in ids if m.get(i) == 1]
    hero = [i for i in ids if m.get(i, 0) >= 2 or champ(i)]
    rest = [i for i in ids if m.get(i) != 1 and not (m.get(i, 0) >= 2) and not champ(i)]
    head = []
    if evos:
        head.append(evos.pop(0))
    if hero:
        head.append(hero.pop(0))
    return head + evos + hero + rest


def war_decks(matchups_rec, tag, own_decks=None):
    """
    КВ-колоди гравця за ~місяць (07.10.2026, власник: «щоб писало не 1 бій із 1, а 8 чи більше»): бот уже
    складає КВ-бої 1 на 1 своїх кланів в архів `matchups` (28 днів, ключ — час і пара тегів), тож журнал гри
    з його ~30 боями тут не межа. [{ids, evo, uses, wins, decided}] від найзіграніших — того ж виду, що
    знімок «Наших». Еволюцій архів не тримає — беремо зі знімка «Наших» для тієї самої вісімки.
    """
    rec = matchups_rec if isinstance(matchups_rec, dict) else {}
    decks = rec.get("decks") or []
    stats = {}
    for b in (rec.get("b") or {}).values():
        try:
            ts, t, mine, _theirs, win = b
            ids = decks[mine]
        except (ValueError, TypeError, IndexError):
            continue
        if str(t).lstrip("#").upper() != tag or len(ids or []) != 8:
            continue
        st = stats.setdefault(tuple(sorted(int(i) for i in ids)), [list(ids), 0, 0, 0])
        st[1] += 1
        st[2] += 1 if win else 0
        st[3] = max(st[3], int(ts or 0))
    evo = {tuple(sorted(int(i) for i in (d.get("ids") or []))): d.get("evo") or [] for d in own_decks or []}
    out = [{"ids": ids, "evo": evo.get(k, []), "uses": n, "wins": w, "decided": n, "last": last}
           for k, (ids, n, w, last) in stats.items()]
    out.sort(key=lambda d: (-d["decided"], -d["wins"]))
    return out


def best_war_deck(war, min_battles=None):
    """Найкраща КВ-колода за архівом: від `min_battles` боїв і з перемогою — найвищий % (далі більше боїв)."""
    need = WAR_BEST_MIN if min_battles is None else min_battles
    ok = [d for d in war or [] if d["decided"] >= need and d["wins"] >= 1]
    if not ok:
        return None
    d = max(ok, key=lambda d: (d["wins"] / d["decided"], d["decided"]))
    return {"ids": d["ids"], "evo": d["evo"], "n": d["decided"], "w": d["wins"], "d": 0,
            "pct": round(d["wins"] / d["decided"] * 100), "war": True}


def rating_rows(clan_tag):
    """
    Рейтинг клану як у /rating: спершу порахований наперед (`archive/rating`, rating_cache — з нього малюється
    сама /rating), лише якщо його немає — рахуємо (`get_del_analytics_curr_stats`). 08.10.2026: рахунок з нуля в
    застосунку займав ~30 с («📤 Мій тиждень»), готовий читається миттєво й збігається з /rating до цифри.
    """
    from . import archive_store

    rec = archive_store.rating_for(clan_tag) or {}
    rows = rec.get("rows") or []
    if rows:
        return rows, rec.get("period_meta")
    from .analytics import get_del_analytics_curr_stats

    return get_del_analytics_curr_stats(clan_tag)


def move_label(move):
    from .rating_moves import label

    return label(move)


def rating_part(rating_rows, tag, weeks):
    """
    Місце й показник — ТІ САМІ, що в /rating (`get_del_analytics_curr_stats`: слава на колоду за 5 тижнів, лише
    теперішній склад). 07.10.2026 (власник: «не правильно показує стату»): доти місце рахувалось за славою
    одного тижня серед усіх із журналу гонки, і виходило «23 з 55» проти справжнього «11 з 49».

    `need` — скільки слави за колоду треба цього тижня (16 колод), щоб показник став вищим за сусіда згори:
    найстаріший тиждень із п'яти випадає, новий додається, у сусіда вважаємо без змін. None — недосяжно (>225).
    `weeks` — war_insights.player_weeks (від свіжого): (слава на колоду, колоди, слава, …).
    """
    rows = list(rating_rows or [])
    place = next((i for i, r in enumerate(rows, 1) if str(r.get("tag") or "").lstrip("#").upper() == tag), None)
    if not place:
        return None
    me = rows[place - 1]
    a = float(me.get("analytics") or 0)
    total = float(me.get("total_sum") or 0)
    out = {"place": place, "of": len(rows), "analytics": a, "weeks": int(me.get("weeks_played") or 0),
           "above": None, "need": None}
    if place > 1 and a > 0:
        above = rows[place - 2]
        target = float(above.get("analytics") or 0)
        decks = total / a
        old = weeks[RATING_WEEKS - 1] if len(weeks) >= RATING_WEEKS else None
        keep_f, keep_d = (total - old[2], decks - old[1]) if old else (total, decks)
        need = (target * (keep_d + 16) - keep_f) / 16 + 1
        out["above"] = {"name": above.get("name") or "", "analytics": target}
        out["need"] = max(0, int(need) + (0 if need == int(need) else 1)) if need <= 225 else None
    return out


def goal_part(cw, lang, rating=None):
    """
    Ціль одним коротким рядком (07.10.2026: «менше тексту») — у цифрах і лише те, що справді змінює місце в
    рейтингу клану (/rating). Повертає (рядок, None); друге місце лишилось для сумісності.
    """
    uk = _uk(lang)
    if not cw and not rating:
        return ("Зіграй усі 16 колод КВ" if uk else "Play all 16 war decks"), None
    low = (cw or {}).get("low", 150)
    if rating and rating["analytics"] and rating["analytics"] <= low:
        return ((f"16 колод по {low + 1:.0f}+ слави — вихід із зони ризику" if uk else
                 f"16 decks at {low + 1:.0f}+ fame — out of the risk zone"), None)
    if rating and rating["place"] > 1 and rating["need"] is not None:
        p = rating["place"] - 1
        return ((f"16 колод по {rating['need']}+ слави → місце {p}" if uk else
                 f"16 decks at {rating['need']}+ fame → place {p}"), None)
    if rating and rating["place"] == 1:
        return ("Утримай 1-ше місце в клані" if uk else "Keep the #1 spot in the clan"), None
    return ("Усі 16 колод КВ — і показник росте" if uk else "All 16 war decks — and your score grows"), None


def collect(db, tag, history_fn, battlelog_fn, lang="uk", rows_fn=None, catalog=None, rating_fn=None,
            matchups_fn=None, own_fn=None):
    """Дані картки або None — немає тижня знімків профілю (новий гравець, бот лежав)."""
    from . import cw_streak
    from . import war_insights as wi
    from . import weekly_digest as wd
    from .analytics import analytics_thresholds
    from .player_profile import battles_payload

    p = (db.get("players") or {}).get(tag) or {}
    stats = wd.week_stats(history_fn(tag))
    if not stats:
        return None
    ctag = str(p.get("clan_tag") or "").lstrip("#").upper()
    conf = (db.get("clans") or {}).get(ctag) or {}
    thr = analytics_thresholds(conf)
    if rows_fn is None:
        from .cw_week_archive import cw_week_archive_rows as rows_fn
    rows = rows_fn(ctag, limit=10) if ctag else []
    if catalog is None:
        from . import archive_store

        catalog = (archive_store.deck_meta() or {}).get("catalog") or {}
    battles = []
    try:
        log = battlelog_fn(tag)
        battles = battles_payload(log, tag) if isinstance(log, list) else []
    except Exception:  # noqa: BLE001 — без журналу картка однаково має сенс
        battles = []
    cw = cw_part(rows, tag, thr, cw_streak.get(db, tag))
    if rating_fn is None:
        rating_fn = rating_rows
    try:
        rr = (rating_fn(ctag) or ([], None)) if ctag else ([], None)
        rating = rating_part(rr[0], tag, wi.player_weeks(rows, tag)) if ctag else None
        # ▲▼ на скільки місць змінився за тиждень (clan_bot/rating_moves.py); немає з чим порівняти — без стрілки.
        if rating and len(rr) > 1:
            from . import rating_moves

            mv = rating_moves.moves(ctag, rr[0], rr[1])
            if mv and mv.get(tag) is not None:
                rating["move"] = mv[tag]
    except Exception:  # noqa: BLE001 — без рейтингу картка однаково має сенс
        rating = None
    # Найкраща колода — з КВ-боїв 1 на 1, якщо вони є в журналі (картка про КВ); інакше зі звичайних боїв,
    # і тоді назва блоку це прямо каже (07.10.2026: «чому пропонуєш ту, якою я грав у глобал?»).
    # КВ-колода — з архіву КВ-боїв 1 на 1 за 28 днів (≥3 бої й перемога: «найкраща» з 0% чи з одного бою —
    # неправда); немає — з журналу гри зі звичайних боїв, і назва блоку це прямо каже.
    from . import archive_store

    try:
        own = (((own_fn or archive_store.own_decks_for)(ctag) or {}).get("players") or {}).get(tag) if ctag else None
        war = war_decks((matchups_fn or archive_store.matchups_for)(ctag), tag, own) if ctag else []
    except Exception:  # noqa: BLE001
        war = []
    best = best_war_deck(war)
    if not best:
        best = wd.best_deck(battles) if battles else None
    if best:
        best["ids"] = game_order(best["ids"], best.get("evo"), catalog)
        el = [(catalog.get(str(c)) or [0, 0])[1] or 0 for c in best["ids"]]
        best["elixir"] = sum(el) / len(el) if el else 0
    last = [b["res"] for b in battles if b.get("kind") != "boat"][:LAST_N][::-1]
    goal, _ = goal_part(cw, lang, rating)
    utitle, usage = usage_part(battles, catalog, lang)
    return {
        "tag": tag, "name": p.get("name") or tag, "clan": conf.get("name") or ctag,
        "main_chat_id": conf.get("main_chat_id"),
        "period": f"{wd._dm(stats['from'])}–{wd._dm(stats['to'])}",
        "battles": stats["battles"], "wr": wd._wr(stats), "tr_delta": stats["trophies_delta"], "cl": stats["cl"],
        "cw": cw, "rating": rating, "trend": trend_part(wi.player_weeks(rows, tag), thr, lang),
        "war_decks": war, "last": last, "usage_title": utitle, "usage": usage, "best": best, "goal": goal,
    }


# --- картинка ----------------------------------------------------------------------------------------------

def _panel(d, box, title=None, right=None):
    d.rounded_rectangle(box, radius=24, fill=PANEL)
    if title:
        d.text((box[0] + 28, box[1] + 24), title, font=_font(19, True), fill=HINT)
    if right:
        w = d.textlength(right, font=_font(17))
        d.text((box[2] - 28 - w, box[1] + 26), right, font=_font(17), fill=HINT)


def _center(d, cx, y, text, font, fill):
    d.text((cx - d.textlength(text, font=font) / 2, y), text, font=font, fill=fill)


def _trend(d, tr, low, high, x0, x1, y0, uk):
    """Вердикт і стовпчики слави за колоду (останній — яскравий), пунктир — межі клану."""
    d.text((x0, y0), tr["verdict"], font=_font(30, True), fill=tr["color"])
    d.text((x0, y0 + 40), tr["sub"], font=_font(16), fill=HINT)
    vals = tr["values"]
    by0, by1 = y0 + 96, y0 + 236
    lo, hi = 100, 225

    def ys(v):
        return by1 - (by1 - by0) * (max(lo, min(hi, v)) - lo) / (hi - lo)

    for thv, c in ((low, BAD), (high, OK)):
        yy = ys(thv)
        for xx in range(int(x0), int(x1), 12):
            d.line((xx, yy, xx + 6, yy), fill=c, width=2)
    n = len(vals)
    bw = (x1 - x0 - (n - 1) * 12) / max(1, n)
    for i, v in enumerate(vals):
        x = x0 + i * (bw + 12)
        c = OK if v >= high else BAD if v <= low else WARN
        d.rounded_rectangle((x, ys(v), x + bw, by1), radius=8, fill=c if i == n - 1 else tuple(int(k * .55) for k in c))
        _center(d, x + bw / 2, ys(v) - 24, f"{v:.0f}", _font(17, True), TEXT if i == n - 1 else HINT)
    d.text((x0, by1 + 8), ("слава за колоду · " if uk else "fame per deck · ") + (f"{n} тиж." if uk else f"{n} wks"),
           font=_font(14), fill=HINT)
    t = "цей" if uk else "this"
    d.text((x1 - d.textlength(t, font=_font(14)), by1 + 8), t, font=_font(14), fill=HINT)


def fire_icon(size):
    """🔥 справжнім емодзі (Twemoji, clan_bot/assets/emoji_fire.png): у шрифті DejaVu кольорових емодзі немає
    (власник, 19.10.2026: «замість слова «вогник» — реальний вогник і цифру»). None — файла немає."""
    import os

    from PIL import Image

    try:
        return Image.open(os.path.join(os.path.dirname(__file__), "assets", "emoji_fire.png")).convert("RGBA") \
            .resize((size, size), Image.LANCZOS)
    except Exception:  # noqa: BLE001
        return None


def render(data, lang="uk", sprite=None, index=None):
    """
    07.10.2026 (відгук власника): КВ — головне, тож блок «КВ ТИЖНЯ» на всю ширину, по центру й золотий; тренд —
    усередині нього. Нижче — звичайні бої (останні 15, картки) і найкраща колода; ціль — один рядок.
    """
    from PIL import Image, ImageDraw

    from .profile_card import _tile, clean_text

    uk = _uk(lang)
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    d.text((PAD, 34), "ТИЖДЕНЬ ГРАВЦЯ" if uk else "PLAYER'S WEEK", font=_font(20, True), fill=ACC)
    d.text((PAD, 64), clean_text(data["name"])[:20] or "?", font=_font(56, True), fill=TEXT)
    d.text((PAD, 134), f"#{data['tag']} · {data['period']} · {clean_text(data['clan'])}"[:58], font=_font(21), fill=HINT)
    wr = data["wr"]
    trd = data["tr_delta"] or 0
    kpis = [("БОЇВ" if uk else "BATTLES", _num(data["battles"]), TEXT),
            ("ПЕРЕМОГ" if uk else "WIN RATE", "—" if wr is None else f"{wr}%", OK if (wr or 0) >= 50 else BAD),
            ("КУБКИ" if uk else "TROPHIES", _signed(data["tr_delta"]), OK if trd > 0 else BAD if trd < 0 else TEXT),
            ("CL", _num(data["cl"]), TEXT)]
    kw = 130
    for i, (lab, val, col) in enumerate(kpis):
        x = W - PAD - (4 - i) * kw - (3 - i) * 10
        d.rounded_rectangle((x, 40, x + kw, 150), radius=16, fill=PANEL)
        d.text((x + 16, 54), lab, font=_font(16, True), fill=HINT)
        d.text((x + 16, 88), val, font=_font(32 if len(val) < 7 else 26, True), fill=col)

    # КВ тижня — головний блок: на всю ширину, золотий
    y0, y1 = 190, 570
    cw = data["cw"]
    d.rounded_rectangle((PAD, y0, W - PAD, y1), radius=26, fill=PANEL, outline=GOLD_LINE, width=3)
    d.text((PAD + 30, y0 + 24), "КВ ТИЖНЯ" if uk else "WAR WEEK", font=_font(24, True), fill=GOLD)
    if cw and cw["colosseum"]:
        t = "Колізей" if uk else "Colosseum"
        d.text((W - PAD - 30 - d.textlength(t, font=_font(18, True)), y0 + 28), t, font=_font(18, True), fill=GOLD)
    if cw:
        cx, cy, r = PAD + 150, y0 + 210, 100
        col = OK if cw["decks"] >= 16 else WARN if cw["decks"] >= 12 else BAD
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=LINE, width=22)
        if cw["decks"]:
            d.arc((cx - r, cy - r, cx + r, cy + r), start=-90, end=-90 + 360 * min(1, cw["decks"] / 16), fill=col, width=22)
        _center(d, cx, cy - 34, f"{cw['decks']}/16", _font(40, True), TEXT)
        _center(d, cx, cy + 16, "колод" if uk else "decks", _font(20), HINT)
        pd = cw["per_deck"]
        rt = data.get("rating")
        place_cell = (("МІСЦЕ В РЕЙТИНГУ" if uk else "CLAN RANK"),
                      ((f"{rt['place']} з {rt['of']}" if uk else f"{rt['place']} of {rt['of']}")
                       + (f" {move_label(rt['move'])}" if rt.get("move") else "")) if rt else "—", TEXT,
                      ((f"показник {rt['analytics']:.1f} · 5 тиж." if uk else f"score {rt['analytics']:.1f} · 5 wks"), HINT)
                      if rt else None)
        cells = [("СЛАВА ЗА ТИЖДЕНЬ" if uk else "FAME THIS WEEK", _num(cw["fame"]), TEXT, None),
                 ("СЛАВИ ЗА КОЛОДУ" if uk else "FAME PER DECK", f"{pd:.0f}",
                  OK if pd >= cw["high"] else BAD if pd <= cw["low"] else WARN,
                  ((f"в середньому в клані — {cw['clan_avg']:.0f}" if uk else f"clan average — {cw['clan_avg']:.0f}"), HINT)),
                 place_cell,
                 ("ВОГНИК" if uk else "STREAK", (f"{cw['streak']} дн." if uk else f"{cw['streak']} d") if cw["streak"] else "—",
                  WARN if cw["streak"] else HINT, ((("бойових днів 4/4 поспіль" if uk else "4/4 battle days in a row"), HINT)
                                                   if cw["streak"] else None))]
        fire = fire_icon(44) if cw["streak"] else None
        for i, (lab, val, c, under) in enumerate(cells):
            x, y = PAD + 300 + (i % 2) * 215, y0 + 92 + (i // 2) * 135
            d.text((x, y), lab, font=_font(16, True), fill=HINT)
            if i == 3 and fire is not None:          # 🔥 + число замість голого «71 дн.»
                img.paste(fire, (x, y + 24), fire)
                d.text((x + 52, y + 26), val, font=_font(42 if len(val) < 8 else 34, True), fill=c)
            else:
                d.text((x, y + 26), val, font=_font(42 if len(val) < 8 else 34, True), fill=c)
            if under:
                d.text((x, y + 80), under[0], font=_font(15, True), fill=under[1])
        if data["trend"]:
            _trend(d, data["trend"], cw["low"], cw["high"], 820, W - PAD - 30, y0 + 80, uk)
    else:
        d.text((PAD + 30, y0 + 150), "Минулої КВ тебе немає в журналі клану." if uk else
               "You are not in the clan's last war log.", font=_font(26, True), fill=TEXT)
        d.text((PAD + 30, y0 + 196), "Зіграй цього тижня — тут з'явиться твій тиждень КВ." if uk else
               "Play this week — your war week will show up here.", font=_font(20), fill=HINT)

    # звичайні бої
    y2 = y1 + 20
    last = data["last"]
    _panel(d, (PAD, y2, 700, y2 + 400), (f"ОСТАННІ {len(last)} БОЇВ" if uk else f"LAST {len(last)} BATTLES"),
           f"{last.count(1)}W / {last.count(-1)}L" if last else None)
    sq = 32
    for i, r_ in enumerate(last):
        x = PAD + 28 + i * (sq + 6)
        h = sq + (8 if i >= len(last) - 5 else 0)
        d.rounded_rectangle((x, y2 + 76 + (sq - h), x + sq, y2 + 76 + sq), radius=7,
                            fill=OK if r_ == 1 else BAD if r_ == -1 else HINT)
    d.text((PAD + 28, y2 + 130), data["usage_title"], font=_font(17, True), fill=HINT)
    for i, (cid, name, pct) in enumerate(data["usage"][:5]):
        y = y2 + 168 + i * 46
        t = _tile(sprite, index, cid, 0, 34) if sprite is not None and index else None
        if t is not None:
            img.paste(t, (PAD + 28, y - 6), t)
        d.text((PAD + 76, y), name[:16].upper(), font=_font(18, True), fill=TEXT)
        bx = PAD + 300
        d.rounded_rectangle((bx, y + 8, bx + 240, y + 16), radius=4, fill=LINE)
        d.rounded_rectangle((bx, y + 8, bx + 240 * min(100, pct) / 100, y + 16), radius=4, fill=ACC)
        d.text((bx + 256, y), f"{pct}%", font=_font(18, True), fill=TEXT)

    # найкраща колода — КВ, якщо була; інакше зі звичайних боїв, і це видно з назви
    bd = data["best"]
    btitle = ((f"НАЙКРАЩА КВ-КОЛОДА · {WAR_DAYS} ДН." if uk else f"BEST WAR DECK · {WAR_DAYS} DAYS") if bd and bd.get("war") else
              ("НАЙКРАЩА КОЛОДА (НЕ КВ)" if uk else "BEST DECK (NOT WAR)"))
    _panel(d, (720, y2, W - PAD, y2 + 400), btitle)
    if bd and sprite is not None and index:
        evo = {int(a): int(b) for a, b in (bd.get("evo") or [])}
        tw = 92
        for i, cid in enumerate(bd["ids"]):
            t = _tile(sprite, index, cid, evo.get(int(cid), 0), tw)
            if t is not None:
                img.paste(t, (748 + (i % 4) * (tw + 8), y2 + 66 + (i // 4) * (int(tw * 1.2) + 8)), t)
        blab = ("КВ-БОЇВ" if uk else "WAR BATTLES") if bd.get("war") else ("БОЇВ" if uk else "BATTLES")
        for j, (lab, val, c) in enumerate(((blab, str(bd["n"]), TEXT),
                                           ("ПЕРЕМОГ" if uk else "WIN RATE", f"{bd['pct']}%", OK if bd["pct"] >= 50 else BAD),
                                           ("ЕЛІКСИР" if uk else "ELIXIR", f"{bd.get('elixir', 0):.1f}", TEXT))):
            x = 748 + j * 135
            d.text((x, y2 + 316), lab, font=_font(15, True), fill=HINT)
            d.text((x, y2 + 338), val, font=_font(30, True), fill=c)
    elif not bd:
        d.text((748, y2 + 180), "Боїв цього тижня не було." if uk else "No battles this week.", font=_font(20), fill=HINT)

    # ціль — один рядок
    y3 = y2 + 420
    d.rounded_rectangle((PAD, y3, W - PAD, y3 + 120), radius=24, fill=PANEL2)
    d.rectangle((PAD, y3 + 22, PAD + 6, y3 + 98), fill=GOLD)
    d.text((PAD + 34, y3 + 22), "ЦІЛЬ НА ТИЖДЕНЬ" if uk else "GOAL FOR THE WEEK", font=_font(18, True), fill=GOLD)
    goal = data["goal"] if isinstance(data["goal"], str) else " · ".join(data["goal"])
    d.text((PAD + 34, y3 + 54), goal, font=_font(32 if len(goal) < 50 else 26, True), fill=TEXT)
    d.text((PAD, H - 46), "CR Clan Helper · " + ("твій тиждень щопонеділка після КВ" if uk else
                                               "your week every Monday after the war"), font=_font(17), fill=HINT)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


# --- текст і кнопки ---------------------------------------------------------------------------------------

def caption(data, lang="uk", status=False):
    """Підпис — ті самі цифри словами, без скорочень: «208 слави за колоду (у середньому в клані 164)»."""
    uk = _uk(lang)
    name = html.escape(data["name"])
    lines = [(f"📬 <b>Тиждень гравця</b> · {name} · {data['period']}" if uk else
              f"📬 <b>Player's week</b> · {name} · {data['period']}") + (" · ✅" if status else "")]
    cw = data["cw"]
    if cw:
        lines.append((f"⚔️ КВ: {cw['decks']} з 16 колод · {cw['per_deck']:.0f} слави за колоду" if uk else
                      f"⚔️ War: {cw['decks']} of 16 decks · {cw['per_deck']:.0f} fame per deck"))
    rt = data.get("rating")
    if rt:
        mv = rt.get("move")
        mv_txt = ((f" ({move_label(mv)} за тиждень)" if uk else f" ({move_label(mv)} this week)") if mv else
                  ((" (без змін)" if uk else " (no change)") if mv == 0 else ""))
        lines.append((f"🏅 Рейтинг клану: {rt['place']} з {rt['of']}{mv_txt} · показник {rt['analytics']:.1f} за 5 тижнів" if uk else
                      f"🏅 Clan rank: {rt['place']} of {rt['of']}{mv_txt} · score {rt['analytics']:.1f} over 5 weeks"))
    if data["trend"]:
        lines.append(f"📈 {data['trend']['verdict'].capitalize()}: {data['trend']['sub']}")
    goal = data["goal"] if isinstance(data["goal"], str) else " · ".join(data["goal"])
    if goal:
        lines.append("🎯 " + ("Ціль: " if uk else "Goal: ") + html.escape(goal))
    return "\n".join(lines)


def rich_html(data, lang="uk", deck_img=None):
    """
    «📬 Тиждень гравця» як rich-повідомлення (17.11.2026): нативні таблиці Telegram замість картинки — КВ тижня,
    рейтинг клану, тренд по тижнях смужками, інші бої, найкраща колода картинкою (`deck_img` — публічна адреса)
    і ціль. Ті самі дані, що й у картці (collect), тож цифри збігаються з /rating до знака.
    """
    from . import rich
    from . import weekly_digest as wd

    uk = _uk(lang)
    e = rich.esc
    out = [f"<h3>📬 {'Тиждень гравця' if uk else 'Player’s week'} · {e(data['name'])}</h3>",
           f"<p>{e(data['clan'])} · {e(data['period'])}</p>"]
    cw = data.get("cw")
    if cw:
        mv = cw.get("place_delta") or 0
        mv_txt = f" ▲{mv}" if mv > 0 else (f" ▼{-mv}" if mv < 0 else "")
        tone = "🟢" if cw["per_deck"] >= cw["high"] else ("🔴" if cw["per_deck"] <= cw["low"] else "🟡")
        rows = [
            ["Колоди" if uk else "Decks", f"<b>{cw['decks']}/16</b> {rich.bar(cw['decks'], 16)}"],
            ["Слава" if uk else "Fame", f"<b>{_num(cw['fame'])}</b>"],
            ["На колоду" if uk else "Per deck",
             f"{tone} <b>{cw['per_deck']:.0f}</b> · " + (f"у клані {cw['clan_avg']:.0f}" if uk else f"clan {cw['clan_avg']:.0f}")],
            ["Місце за тиждень" if uk else "Week place", f"<b>{cw['place']}</b> з {cw['of']}{mv_txt}" if uk else
             f"<b>{cw['place']}</b> of {cw['of']}{mv_txt}"],
        ]
        if cw.get("streak"):
            rows.append(["Стрік" if uk else "Streak", f"🔥 {cw['streak']} " + ("тиж. без пропусків" if uk else "wks, no misses")])
        if cw.get("need_up") and cw["place"] > 1:
            rows.append(["До місця вище" if uk else "To next place", f"+{_num(cw['need_up'])} " + ("слави" if uk else "fame")])
        cap = ("⚔️ КВ тижня" + (" · колізей" if cw.get("colosseum") else "")) if uk else \
            ("⚔️ War week" + (" · colosseum" if cw.get("colosseum") else ""))
        out.append(rich.table(None, rows, caption=cap))
    else:
        out.append("<p>⚔️ " + ("Минулого тижня КВ без тебе — 16 колод цього тижня, і тут з'являться цифри."
                              if uk else "No war for you last week — play 16 decks and the numbers show up here.")
                   + "</p>")
    rt = data.get("rating")
    if rt:
        mv = rt.get("move")
        mv_txt = (f" {move_label(mv)}" if mv else "")
        rows = [["Місце" if uk else "Place", f"<b>{rt['place']}</b> з {rt['of']}{mv_txt}" if uk else
                 f"<b>{rt['place']}</b> of {rt['of']}{mv_txt}"],
                ["Показник" if uk else "Score", f"<b>{rt['analytics']:.1f}</b> " + ("за 5 тижнів" if uk else "over 5 weeks")]]
        if rt.get("above"):
            need = rt.get("need")
            rows.append(["Вище тебе" if uk else "Above you", f"{e(rt['above']['name'])} · {rt['above']['analytics']:.1f}"
                         + ((f" — треба {need}+ за колоду" if uk else f" — need {need}+ per deck") if need else "")])
        out.append(rich.table(None, rows, caption="🏅 Рейтинг клану (/rating)" if uk else "🏅 Clan rating (/rating)"))
    tr = data.get("trend")
    if tr and tr.get("values"):
        vals = tr["values"]
        top = max(225, max(vals))
        n = len(vals)
        rows = [[("цей" if uk else "this") if i == n - 1 else f"−{n - 1 - i}", f"<b>{v:.0f}</b>", rich.bar(v, top)]
                for i, v in enumerate(vals)]
        out.append(rich.table(["Тиждень" if uk else "Week", "На колоду" if uk else "Per deck", ""], rows,
                              caption=f"📈 {e(tr['verdict'].capitalize())}: {e(tr['sub'])}", align={1: "right"}))
    if data.get("battles"):
        last = "".join("🟩" if r == 1 else "🟥" if r == -1 else "⬜" for r in (data.get("last") or []))
        rows = [["Боїв" if uk else "Battles", f"<b>{data['battles']}</b>" + (f" · {e(data['wr'])}" if data.get("wr") else "")],
                ["Кубки" if uk else "Trophies", e(_signed(data.get("tr_delta")))]]
        if data.get("cl"):
            rows.append(["CL", f"<b>{data['cl']}</b>"])
        if last:
            rows.append(["Останні" if uk else "Recent", last])
        out.append(rich.table(None, rows, caption="🎮 Інші бої тижня" if uk else "🎮 Other battles this week"))
    best = data.get("best")
    if best:
        title = ("🃏 Найкраща КВ-колода" if best.get("war") else "🃏 Найкраща колода тижня") if uk else \
            ("🃏 Best war deck" if best.get("war") else "🃏 Best deck of the week")
        sub = f"{best.get('w', 0)} з {best.get('n', 0)} · {best.get('pct', 0)}%" if uk else \
            f"{best.get('w', 0)} of {best.get('n', 0)} · {best.get('pct', 0)}%"
        if best.get("elixir"):
            sub += f" · 💧{best['elixir']:.1f}"
        out.append(f"<h4>{title}</h4><p>{sub}</p>")
        if deck_img:
            out.append(f'<img src="{e(deck_img)}"/>')
        out.append(f'<p><a href="{e(wd.deck_link(best["ids"], best.get("evo")))}">'
                   + ("📋 Скопіювати колоду в гру" if uk else "📋 Copy the deck to the game") + "</a></p>")
    goal = data["goal"] if isinstance(data.get("goal"), str) else " · ".join(data.get("goal") or [])
    if goal:
        out.append(f"<blockquote>🎯 <b>{'Ціль' if uk else 'Goal'}:</b> {e(goal)}</blockquote>")
    out.append("<footer>" + ("Щопонеділка · вимкнути — кнопкою 🔕 нижче" if uk else "Every Monday · turn off with 🔕 below")
               + "</footer>")
    return "".join(out)


def keyboard(data, lang="uk", off_button=True, bot_username=None, fmt=None):
    from telebot import types

    from . import weekly_digest as wd
    from .handlers_commands import build_miniapp_button

    uk = _uk(lang)
    kb = types.InlineKeyboardMarkup()
    # Замість «скопіювати найкращу колоду» — топові сети «Мети КВ» у застосунку (07.10.2026, власник).
    chat = data.get("main_chat_id")
    if chat and bot_username:
        from .handlers_commands import build_startapp_param

        kb.row(types.InlineKeyboardButton("🌍 Топові КВ-сети" if uk else "🌍 Top war sets",
                                          url=f"https://t.me/{bot_username}?startapp="
                                              f"{build_startapp_param(chat, 'decks', 'M1')}"))
    prof = build_miniapp_button(chat, lang, label="👤 Мій профіль" if uk else "👤 My profile", private=True,
                                tab="profile", player=data["tag"]) if chat else None
    if prof:
        kb.row(prof)
    if fmt:
        # 24.11.2026: «📤 Поділитися» (бот шле картку окремим фото — переслати в чат) і зміна формату цього ж
        # підсумку; вибір формату бот пам'ятає на наступні тижні.
        other = ("🖼 Картинкою" if uk else "🖼 As a picture") if fmt == "rich" else \
            ("📋 Таблицею" if uk else "📋 As a table")
        kb.row(types.InlineKeyboardButton("📤 Поділитися" if uk else "📤 Share", callback_data=f"wds:{data['tag']}"),
               types.InlineKeyboardButton(other, callback_data=f"wdf:{data['tag']}"))
    if off_button:
        from .war_set_post import toggle_button

        kb.row(toggle_button("wdg", False, "uk" if uk else "en"))       # червона; після натискання — зелена «🔔»
    return kb
