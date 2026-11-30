"""
📈 Тренди гравців для вкладки «Аналітика» (власник, 15.10.2026: варіант Б — два окремі сигнали).

Аналітика за період — це знімок: «сер. 2 800, явка 100%». Тренд показує, КУДИ людина йде, і видно це
раніше, ніж вона вилетить у пониження. Сигнали окремі, бо й рішення лідера різні:
- 🪫 «грає менше» — падають КОЛОДИ (лінується, зайнятий; з ним говорять);
- 🎯 «грає слабше» — падає СЛАВА НА КОЛОДУ (не тягне; йому радять колоди).

Правило (погоджено): останні RECENT тижнів проти попередніх (до WINDOW − RECENT), різниця ≥ DROP —
«📉 падає», так само вгору — «📈 росте». «🆕 новенький» — перший тиждень у клані серед останніх NEW_WEEKS.
Тижні рахуємо від ПЕРШОЇ появи гравця: до неї його не було в клані, і нулі там — не прогули.
Колізей не беремо: там інша шкала колод (як і в середніх аналітики).

Модуль чистий: на вході рядки архіву тижнів (`cw_week_archive_rows`, від свіжого до старого).
"""

WINDOW = 10          # тижнів історії для тренду
RECENT = 3           # «останні»
DROP = 0.15          # ±15% — уже не шум
NEW_WEEKS = 4
MIN_PRIOR = 2        # менше попередніх тижнів — тренду не рахуємо (порівнювати нема з чим)


def _weeks(rows):
    """Від старого до нового: лише звичайні тижні, де збережено склад."""
    # Порожній список — тиждень, де склад ще не зберігали (архів поіменно ведеться не від початку).
    ws = [r for r in rows if r.get("players") and not r.get("is_colosseum")]
    return list(reversed(ws[:WINDOW]))


def _ratio(new, old):
    if old <= 0:
        return None
    return (new - old) / old


def _sig(r):
    if r is None:
        return 0
    return -1 if r <= -DROP else 1 if r >= DROP else 0


def _median(xs):
    xs = sorted(x for x in xs if x)
    if not xs:
        return 0
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def trends(rows, roster=None):
    """
    {"weeks": [{"s": сезон, "w": тиждень 1..}], "median": {"fame", "fpd"},
     "players": {тег: {"f": [слава|None], "d": [колоди|None], "status": "down"|"up"|"new"|"",
                       "less": -1/0/1, "weaker": -1/0/1, "decks_ch", "fpd_ch", "best", "worst", "fpd"}}}
    None у рядах — тижні до першої появи гравця в клані.
    `roster` — теги ТЕПЕРІШНЬОГО складу: хто вийшов, того не показуємо (його нулі — не падіння, він просто пішов).
    """
    from .clan_api import normalize_tag

    keep = {normalize_tag(t) for t in roster} if roster is not None else None
    ws = _weeks(rows)
    n = len(ws)
    out = {"weeks": [{"s": w.get("season_id"), "w": int(w.get("section") or 0) + 1} for w in ws],
           "players": {}, "median": {"fame": 0, "fpd": 0}}
    if not n:
        return out
    acc = {}
    for i, w in enumerate(ws):
        for p in w.get("players") or []:
            tag = p.get("t")
            if not tag or (keep is not None and normalize_tag(tag) not in keep):
                continue
            rec = acc.setdefault(tag, {"first": i, "f": [None] * n, "d": [None] * n})
            rec["f"][i] = int(p.get("f") or 0)
            rec["d"][i] = int(p.get("d") or 0)
    for tag, rec in acc.items():
        first = rec["first"]
        f = [None if i < first else (rec["f"][i] or 0) for i in range(n)]
        d = [None if i < first else (rec["d"][i] or 0) for i in range(n)]
        span = n - first
        res = {"f": f, "d": d, "status": "", "less": 0, "weaker": 0, "decks_ch": None, "fpd_ch": None}
        played = [(f[i], d[i], i) for i in range(first, n) if d[i]]
        res["fpd"] = round(sum(x[0] for x in played) / sum(x[1] for x in played), 1) if played else 0
        if played:
            best = max(played, key=lambda x: x[0])
            worst = min(played, key=lambda x: x[0])
            res["best"] = {"i": best[2], "f": best[0]}
            res["worst"] = {"i": worst[2], "f": worst[0]}
        if span - RECENT >= MIN_PRIOR:
            rec_i = range(n - RECENT, n)
            old_i = range(first, n - RECENT)
            dk_new = sum(d[i] for i in rec_i) / RECENT
            dk_old = sum(d[i] for i in old_i) / len(old_i)
            res["decks_ch"] = _ratio(dk_new, dk_old)
            fd_new, dd_new = sum(f[i] for i in rec_i), sum(d[i] for i in rec_i)
            fd_old, dd_old = sum(f[i] for i in old_i), sum(d[i] for i in old_i)
            if dd_new and dd_old:
                res["fpd_ch"] = _ratio(fd_new / dd_new, fd_old / dd_old)
            res["less"], res["weaker"] = _sig(res["decks_ch"]), _sig(res["fpd_ch"])
            for k in ("decks_ch", "fpd_ch"):
                if res[k] is not None:
                    res[k] = round(res[k] * 100)
        if res["less"] < 0 or res["weaker"] < 0:
            res["status"] = "down"
        elif res["less"] > 0 or res["weaker"] > 0:
            res["status"] = "up"
        if n > NEW_WEEKS + 1 and first >= n - NEW_WEEKS:
            res["status"] = "new"
        out["players"][tag] = res
    # Половина складу «нова» — це не прихід новачків, а молодий архів (поіменно пишемо не від початку):
    # позначка тоді нічого не каже.
    ps = out["players"].values()
    if ps and sum(1 for v in ps if v["status"] == "new") * 2 > len(ps):
        for v in ps:
            if v["status"] == "new":
                v["status"] = "down" if min(v["less"], v["weaker"]) < 0 else "up" if max(v["less"], v["weaker"]) > 0 else ""
    last = ws[-1].get("players") or []
    out["median"] = {"fame": round(_median([int(p.get("f") or 0) for p in last])),
                     "fpd": round(_median([int(p.get("f") or 0) / int(p["d"]) for p in last if p.get("d")]), 1)}
    return out


def for_clan(clan_tag):
    """Тренди складу клану з архіву тижнів (без звернень до гри)."""
    from .cw_week_archive import cw_week_archive_rows

    from .clan_api import normalize_tag
    from .templates_db import db

    norm = normalize_tag(clan_tag)
    roster = [t for t, p in (db.get("players") or {}).items()
              if p and p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") == norm]
    return trends(cw_week_archive_rows(clan_tag), roster=roster or None)


SEASON_ROWS = 14      # тижнів для КВ-досьє за сезонами: два повні сезони з колізеями


def season_series(rows, tag, limit=SEASON_ROWS):
    """
    Ряди гравця для КВ-досьє «Цей сезон / Минулий» — УСІ тижні, разом із колізеєм (власник, 17.11.2026: «сезон 137
    показує 3 тижні»; тренд свідомо без колізею, а сезон без нього неповний). {"weeks": [{"s", "w", "c"}], "f", "d"},
    від старого до нового; None — тижні до першої появи гравця.
    """
    from .clan_api import normalize_tag

    want = normalize_tag(tag)
    ws = list(reversed([r for r in rows if r.get("players")][:limit]))
    f, d, first = [], [], None
    for i, w in enumerate(ws):
        me = next((p for p in w.get("players") or [] if normalize_tag(p.get("t") or "") == want), None)
        if me is not None and first is None:
            first = i
        f.append(int(me.get("f") or 0) if me else (0 if first is not None else None))
        d.append(int(me.get("d") or 0) if me else (0 if first is not None else None))
    return {"weeks": [{"s": w.get("season_id"), "w": int(w.get("section") or 0) + 1, "c": bool(w.get("is_colosseum"))}
                      for w in ws], "f": f, "d": d}


def for_player(clan_tag, tag):
    """КВ-історія одного гравця для профілю: тижні, його ряди, медіана клану. None — у архіві його немає."""
    from .clan_api import normalize_tag
    from .cw_week_archive import cw_week_archive_rows

    t = for_clan(clan_tag)
    want = normalize_tag(tag)
    p = next((v for k, v in t["players"].items() if normalize_tag(k) == want), None)
    if not p:
        return None
    return {"weeks": t["weeks"], "median": t["median"], **p,
            "all": season_series(cw_week_archive_rows(clan_tag), tag)}
