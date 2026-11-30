"""
🌍 Рейтинги кланів КВ: «Світ 5K» і «🇺🇦 Україна» з динамікою, плюс порівняння з сусідами (власник, 15.10.2026:
«порівнювати з кланами на лізі 5К … або український топ, як вони сунуться»).

Звідки. Офіційний API віддає два рейтинги за кубками КВ (`clanScore`): світовий
(`locations/global/rankings/clanwars`, до 1000 кланів одним запитом) і по країні (Україна — 57000246). Історії
рейтингу гра не тримає, тож раз на добу пишемо знімок сами (`archive/rankings.json`) — динаміка «▲3 за тиждень»
з'являється з другого дня. Заміряно 15.10.2026: у світі 5000+ кубків мають 211 кланів (поріг топ-200 ≈ 5005),
Family Ukraine — №74 світу й №1 України.

Порівняння з сусідами (щотижня, `peers_job`): для кожного нашого клану — по PEER_SIDE кланів вище й нижче в
рейтингу (світовому, а коли нас там немає — українському), і їхні останні звичайні тижні з журналу гонок:
слава на колоду, колод за тиждень, гравців, місце в гонці. Так видно, ЧИМ сусіди вище відрізняються: явкою чи
силою. Плюс переможці НАШИХ гонок (1–2 місце) з нашого ж журналу — без жодного зайвого запиту.

Модуль майже чистий: мережа лише в `snapshot_job` / `peers_job` (передається `api`).
"""
import time
from datetime import datetime, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

UA_LOCATION = 57000246
KEEP_DAYS = 60
GLOBAL_KEEP = 500          # 5K-ліга (211 кланів) + запас для «сусідів»
UA_KEEP = 300
LEAGUE_5K = 5000
LEAGUE_4K = 4000           # «Світ 4K» — 4000–4999 (світовий рейтинг тримає 1000 кланів, нижня межа ~4400)
COUNTRY_KEEP = 300
MOVE_DAYS = 7              # «за тиждень»
PEER_SIDE = 3              # сусідів вище і нижче
PEER_WEEKS = 6             # звичайних тижнів журналу для середніх
FULL_WEEK_DECKS = 600      # менше — клан того тижня не грав (як у cw_rivals)


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


# ------------------------------------------------------------------ знімок
def snapshot(g_items, ua_items, store=None, today=None, countries=None):
    """
    Дописати знімок дня в сховище {"meta", "days"} (той самий день — заміна). Повертає сховище.
    `countries` — {id країни: items} для країн наших кланів, крім України (вона — `ua_items`, ключ "ua").
    """
    store = dict(store or {})
    meta = dict(store.get("meta") or {})
    day = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def pack(items, keep):
        out = []
        for it in sorted(items or [], key=lambda x: int(x.get("rank") or 10 ** 6))[:keep]:
            tag = _norm(it.get("tag"))
            if not tag:
                continue
            loc = it.get("location") or {}
            meta[tag] = [it.get("name") or tag, int(it.get("badgeId") or 0), int(it.get("members") or 0),
                         loc.get("countryCode") or ""]
            out.append([tag, int(it.get("clanScore") or 0)])
        return out

    rec = {"d": day, "g": pack(g_items, GLOBAL_KEEP), "ua": pack(ua_items, UA_KEEP)}
    if countries:
        rec["c"] = {str(k): pack(v, COUNTRY_KEEP) for k, v in countries.items() if v}
    if not rec["g"] and not rec["ua"]:
        return store
    days = [x for x in (store.get("days") or []) if x.get("d") != day] + [rec]
    days.sort(key=lambda x: x["d"])
    store["days"] = days[-KEEP_DAYS:]
    store["meta"] = meta
    return store


def _list(day, kind):
    """[[тег, кубки]] у порядку місць: "g"/"g4" — світ, "ua" — Україна, "c<id>" — країна."""
    if not day:
        return []
    if kind in ("g", "g4"):
        return day.get("g") or []
    if kind == "ua" or kind == f"c{UA_LOCATION}":
        return day.get("ua") or []
    if str(kind).startswith("c"):
        return (day.get("c") or {}).get(str(kind)[1:]) or []
    return []


def league_of(score):
    return "g" if (score or 0) >= LEAGUE_5K else "g4" if (score or 0) >= LEAGUE_4K else None


def _day_before(days, day, back):
    """Знімок щонайменше `back` днів тому (найсвіжіший з таких), або найстаріший, що є."""
    from datetime import date

    d0 = date.fromisoformat(day)
    best = None
    for x in days:
        if (d0 - date.fromisoformat(x["d"])).days >= back:
            best = x
    return best


def view(store, kind, ours=(), limit=None, back=MOVE_DAYS):
    """
    Список для екрана: [{"r", "tag", "name", "badge", "members", "cc", "score", "dr", "ds", "ours"}].
    `dr` — на скільки місць піднявся (+) / впав (−) за `back` днів (None — тоді його в рейтингу не було).
    """
    days = (store or {}).get("days") or []
    if not days:
        return {"rows": [], "day": None, "since": None}
    cur = days[-1]
    old = _day_before(days[:-1], cur["d"], back)
    old_pos = {t: (i + 1, s) for i, (t, s) in enumerate(_list(old, kind))}
    meta = store.get("meta") or {}
    ours = {_norm(t) for t in ours}
    rows = []
    for i, (tag, score) in enumerate(_list(cur, kind)):
        if kind == "g" and score < LEAGUE_5K:                          # світ — ліга 5K
            continue
        if kind == "g4" and not LEAGUE_4K <= score < LEAGUE_5K:        # світ — ліга 4K
            continue
        m = meta.get(tag) or [tag, 0, 0, ""]
        prev = old_pos.get(tag)
        rows.append({"r": i + 1, "tag": tag, "name": m[0], "badge": m[1], "members": m[2], "cc": m[3],
                     "score": score, "dr": (prev[0] - (i + 1)) if prev else None,
                     "ds": (score - prev[1]) if prev else None, "ours": tag in ours})
    if limit:
        keep = rows[:limit]
        keep += [r for r in rows[limit:] if r["ours"]]
        rows = keep
    return {"rows": rows, "day": cur["d"], "since": (old or {}).get("d")}


def movers(rows, n=3):
    """🚀 хто піднявся найбільше і 📉 хто впав (за `dr`)."""
    moved = [r for r in rows if r.get("dr")]
    up = sorted((r for r in moved if r["dr"] > 0), key=lambda r: (-r["dr"], r["r"]))[:n]
    down = sorted((r for r in moved if r["dr"] < 0), key=lambda r: (r["dr"], r["r"]))[:n]
    return {"up": up, "down": down}


def position(store, tag, country=None):
    """
    Де наш клан: {"g": {місце у світі, Δ}, "league": "g"|"g4"|None, "c": {місце в країні, Δ}, "score"}.
    `country` — вид країни ("ua" / "c<id>"); не дали — Україна.
    """
    out = {}
    for key, kind in (("g", "g"), ("g", "g4"), ("c", country or "ua"), ("ua", "ua")):
        v = view(store, kind, ours=[tag])
        r = next((x for x in v["rows"] if x["tag"] == _norm(tag)), None)
        if r and key not in out:
            out[key] = {"r": r["r"], "dr": r["dr"]}
            out["score"] = r["score"]
    out["league"] = league_of(out.get("score"))
    return out


# ------------------------------------------------------------------ сусіди
def week_stats(items, tag, current_season=None):
    """Середні клану за останні звичайні тижні журналу гонок (без колізею й «відпусток»)."""
    from .sync_cw import cw_colosseum_sections_from_log

    want = _norm(tag)
    colo = cw_colosseum_sections_from_log(items, current_season)
    weeks = []
    for race in items or []:
        sid, sec = race.get("seasonId"), race.get("sectionIndex")
        if sid is not None and colo.get(sid) == sec:
            continue
        for st in race.get("standings") or []:
            c = st.get("clan") or {}
            if _norm(c.get("tag")) != want:
                continue
            parts = c.get("participants") or []
            fame = sum(int(p.get("fame") or 0) for p in parts)
            decks = sum(int(p.get("decksUsed") or 0) for p in parts)
            if decks < FULL_WEEK_DECKS:
                continue
            weeks.append({"fame": fame, "decks": decks, "played": sum(1 for p in parts if p.get("decksUsed")),
                          "rank": int(st.get("rank") or 0), "tc": int(st.get("trophyChange") or 0)})
        if len(weeks) >= PEER_WEEKS:
            break
    if not weeks:
        return None
    n = len(weeks)
    fame, decks = sum(w["fame"] for w in weeks), sum(w["decks"] for w in weeks)
    return {"weeks": n, "fpd": round(fame / decks, 1) if decks else 0, "decks": round(decks / n),
            "played": round(sum(w["played"] for w in weeks) / n, 1), "fame": round(fame / n),
            "rank": round(sum(w["rank"] for w in weeks) / n, 1), "tc": sum(w["tc"] for w in weeks)}


def race_winners(items, our_tag, current_season=None):
    """Середні переможців (1–2 місце) НАШИХ гонок, крім нас самих, — з нашого ж журналу."""
    from .sync_cw import cw_colosseum_sections_from_log

    want = _norm(our_tag)
    colo = cw_colosseum_sections_from_log(items, current_season)
    acc = []
    for race in (items or [])[:PEER_WEEKS + 2]:
        if race.get("seasonId") is not None and colo.get(race.get("seasonId")) == race.get("sectionIndex"):
            continue
        for st in race.get("standings") or []:
            c = st.get("clan") or {}
            if _norm(c.get("tag")) == want or int(st.get("rank") or 9) > 2:
                continue
            parts = c.get("participants") or []
            decks = sum(int(p.get("decksUsed") or 0) for p in parts)
            if decks >= FULL_WEEK_DECKS:
                acc.append((sum(int(p.get("fame") or 0) for p in parts), decks))
    if not acc:
        return None
    fame, decks = sum(a[0] for a in acc), sum(a[1] for a in acc)
    return {"weeks": len(acc), "fpd": round(fame / decks, 1), "decks": round(decks / len(acc)),
            "fame": round(fame / len(acc))}


def neighbors(store, tag, side=PEER_SIDE, kinds=("g", "ua")):
    """Сусіди в рейтингу — у першому зі списків `kinds`, де клан є. ([теги вище], [нижче], вид)."""
    days = (store or {}).get("days") or []
    if not days:
        return [], [], None
    want = _norm(tag)
    for kind in kinds:
        lst = [t for t, _ in _list(days[-1], kind)]
        if want in lst:
            i = lst.index(want)
            return lst[max(0, i - side):i], lst[i + 1:i + 1 + side], kind
    return [], [], None


def _decks_uk(n):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return "колоду"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "колоди"
    return "колод"


def gap_line(us, above, lang="uk"):
    """
    Висновок одним реченням: чого бракує до сусідів вище. Різницю в славі за тиждень розкладаємо на
    «бо менше колод» і «бо слабше грає»: якби ми грали стільки колод, як вони, зі своєю силою — скільки б мали.
    """
    if not us or not above:
        return None
    uk = lang != "en"
    gap = above["fame"] - us["fame"]
    if gap <= 0:
        return ("Ви вже на рівні сусідів вище — тримайте темп." if uk
                else "You are already level with the clans above — keep the pace.")
    by_decks = round((above["decks"] - us["decks"]) * us["fpd"])
    by_power = gap - by_decks
    dk, fp = above["decks"] - us["decks"], round(above["fpd"] - us["fpd"], 1)

    def num(v):
        return f"{max(0, int(v)):,}".replace(",", " ")

    if by_power <= 0:          # на колоду ми не слабші — уся різниця в колодах
        return (f"Сусіди вище набирають ~{num(gap)} медалей за тиждень більше лише тому, що грають на {dk} {_decks_uk(dk)} "
                f"більше. На колоду ви {'навіть сильніші — на ' + str(abs(fp)) + ' слави' if fp < 0 else 'не слабші'}. Резерв — у явці."
                if uk else
                f"The clans above make ~{num(gap)} more medals a week only because they play {dk} more decks. Per "
                f"deck you are {'even stronger — by ' + str(abs(fp)) if fp < 0 else 'just as strong'}. The reserve is attendance.")
    if by_decks <= 0:          # колод не менше — уся різниця в силі
        return (f"Сусіди вище набирають ~{num(gap)} медалей за тиждень більше, бо сильніші на {fp} слави на колоду. "
                f"Колод ви граєте не менше — резерв у силі: колоди під мету й прокачку."
                if uk else
                f"The clans above make ~{num(gap)} more medals a week because they are {fp} fame per deck stronger. "
                f"You play as many decks — the reserve is power: meta decks and levels.")
    main = ("явці (більше колод)" if by_decks >= by_power else "силі (слава на колоду)") if uk else         ("attendance" if by_decks >= by_power else "power")
    if not uk:
        return (f"The clans above make ~{num(gap)} more medals a week: {num(by_decks)} from decks ({dk:+d}/week) "
                f"and {num(by_power)} from power ({fp:+} per deck). The biggest reserve is in {main}.")
    return (f"Сусіди вище набирають ~{num(gap)} медалей за тиждень більше: {num(by_decks)} — бо грають більше "
            f"колод ({dk:+d} за тиждень), {num(by_power)} — бо сильніше ({fp:+} на колоду). Найбільший резерв — "
            f"у {main}.")


def _avg(stats):
    stats = [s for s in stats if s]
    if not stats:
        return None
    n = len(stats)
    return {"fame": round(sum(s["fame"] for s in stats) / n), "decks": round(sum(s["decks"] for s in stats) / n),
            "fpd": round(sum(s["fpd"] for s in stats) / n, 1), "played": round(sum(s["played"] for s in stats) / n, 1),
            "n": n}


def compare(store, tag, lang="uk", scope="g"):
    """
    Порівняння для екрана: ми, сусіди вище й нижче, переможці наших гонок і висновок.
    `scope` — "g" (світ) або "c" (країна клану): на вкладці країни сусіди — з рейтингу країни (власник, 20.10.2026:
    «якщо топ України — то конкуренти з України»).
    """
    peers = (store or {}).get("peers") or {}
    stats = peers.get("clans") or {}
    nb_all = (peers.get("neighbors") or {}).get(_norm(tag)) or {}
    if "above" in nb_all:                     # старий формат (до PEERS_VERSION 2) — одні сусіди на все
        nb = nb_all
    else:
        nb = nb_all.get(scope) or nb_all.get("g") or {}
    us = stats.get(_norm(tag))
    if not us:
        return None
    meta = store.get("meta") or {}
    above = [dict(stats[t], tag=t, name=(meta.get(t) or [t])[0]) for t in nb.get("above") or [] if stats.get(t)]
    below = [dict(stats[t], tag=t, name=(meta.get(t) or [t])[0]) for t in nb.get("below") or [] if stats.get(t)]
    a = _avg(above)
    # 16.10.2026 (власник): «показуй не сусідів, а клан вище і клан нижче — назву і результати»
    near_above = above[-1] if above else None
    near_below = below[0] if below else None
    return {"us": us, "above": above, "below": below, "above_avg": a, "below_avg": _avg(below),
            "near_above": near_above, "near_below": near_below,
            "winners": (peers.get("winners") or {}).get(_norm(tag)), "kind": nb.get("kind"),
            "line": _named(gap_line(us, near_above or a, lang), near_above), "generated": peers.get("generated")}


def _named(line, clan):
    """«Сусіди вище набирають» → «Crystal набирає» — висновок про конкретний клан вище."""
    if not line or not clan:
        return line
    return (line.replace("Сусіди вище набирають", f"«{clan['name']}» набирає")
                .replace("The clans above make", f"“{clan['name']}” makes")
                .replace("Ви вже на рівні сусідів вище", f"Ви вже на рівні «{clan['name']}»"))


# ------------------------------------------------------------------ задачі бота
def snapshot_job(api, now=None, countries=()):
    """Раз на добу: світ, Україна й країни наших кланів → знімок. api(path, params) → dict."""
    from . import archive_store

    g = (api("locations/global/rankings/clanwars", {"limit": 1000}) or {}).get("items") or []
    ua = (api(f"locations/{UA_LOCATION}/rankings/clanwars", {"limit": 1000}) or {}).get("items") or []
    if not g and not ua:
        logger.warning("рейтинги: API не віддав жодного рейтингу")
        return False
    extra = {}
    for loc in sorted({int(c) for c in countries or () if c and int(c) != UA_LOCATION}):
        extra[loc] = (api(f"locations/{loc}/rankings/clanwars", {"limit": COUNTRY_KEEP}) or {}).get("items") or []
    store = snapshot(g, ua, archive_store.rankings(), countries=extra)
    archive_store.save_rankings(store)
    logger.info("рейтинги: знімок %s — світ %s, Україна %s", store["days"][-1]["d"], len(g), len(ua))
    return True


PEERS_VERSION = 2          # 2 — окремо сусіди у світі ("g") і в країні клану ("c")


def peers_job(api_log, our_tags, now=None, country_of=None):
    """
    Раз на тиждень: журнали гонок наших кланів і їхніх сусідів → середні. api_log(тег) → items.
    `country_of` — {тег: вид країни ("ua" / "c<id>")}; не дали — Україна.
    """
    from . import archive_store

    store = archive_store.rankings()
    if not store.get("days"):
        return False
    want, nb, winners = set(), {}, {}
    for tag in our_tags:
        rec = {}
        for scope, kinds in (("g", ("g", "ua")), ("c", ((country_of or {}).get(_norm(tag)) or "ua",))):
            above, below, kind = neighbors(store, tag, kinds=kinds)
            if kind:
                rec[scope] = {"above": above, "below": below, "kind": kind}
                want |= {_norm(tag), *above, *below}
        if rec:
            nb[_norm(tag)] = rec
    clans = {}
    for tag in sorted(want):
        try:
            items = api_log(tag) or []
        except Exception as e:  # noqa: BLE001 — один клан не валить прохід
            logger.warning("рейтинги: журнал %s: %s", tag, e)
            continue
        st = week_stats(items, tag)
        if st:
            clans[tag] = st
        if tag in nb:
            winners[tag] = race_winners(items, tag)
        time.sleep(0.25)
    store["peers"] = {"generated": int(now or time.time()), "clans": clans, "neighbors": nb, "winners": winners,
                      "v": PEERS_VERSION}
    archive_store.save_rankings(store)
    logger.info("рейтинги: сусіди — %s кланів для %s наших", len(clans), len(nb))
    return True


# ------------------------------------------------------------------ картка клану
def clan_weeks(items, tag, n=4):
    """Останні `n` тижнів клану з журналу гонок (від свіжого): місце, медалі, колоди, гравці, кубки, колізей."""
    from .sync_cw import cw_colosseum_sections_from_log

    want = _norm(tag)
    colo = cw_colosseum_sections_from_log(items)
    out = []
    for race in items or []:
        for st in race.get("standings") or []:
            c = st.get("clan") or {}
            if _norm(c.get("tag")) != want:
                continue
            parts = c.get("participants") or []
            fame = sum(int(p.get("fame") or 0) for p in parts)
            decks = sum(int(p.get("decksUsed") or 0) for p in parts)
            sid, sec = race.get("seasonId"), race.get("sectionIndex")
            out.append({"season": sid, "w": int(sec or 0) + 1, "rank": int(st.get("rank") or 0),
                        "fame": fame, "decks": decks, "played": sum(1 for p in parts if p.get("decksUsed")),
                        "fpd": round(fame / decks, 1) if decks else 0, "tc": int(st.get("trophyChange") or 0),
                        "colo": sid is not None and colo.get(sid) == sec})
        if len(out) >= n:
            break
    return out


def weeks_summary(weeks):
    reg = [w for w in weeks if not w["colo"] and w["decks"]]
    if not weeks:
        return None
    dk = sum(w["decks"] for w in reg)
    return {"fpd": round(sum(w["fame"] for w in reg) / dk, 1) if dk else None,
            "decks": round(dk / len(reg)) if reg else None,
            "rank": round(sum(w["rank"] for w in weeks) / len(weeks), 1),
            "wins": sum(1 for w in weeks if w["rank"] == 1), "tc": sum(w["tc"] for w in weeks)}
