"""
Рух популярності карток: хто злітає, хто падає за тиждень.

Навіщо окрема історія. Нічний знімок мети — це частки карток «на сьогодні», і
вкладка «Картки» від ночі до ночі майже не мінялась: сусідні зрізи здебільшого
складаються з тих самих боїв (API віддає ~30 останніх боїв гравця), а мета
топ-кланів ще й справді стабільна. Щоденна різниця — десяті відсотка, тобто шум.
Тижнева показує справжні зрушення — наприклад, як заходить нова картка.

Заднім числом історії немає: гра старих боїв не віддає. Тому щоночі
дописуємо один день (`archive/deck_meta/card_trend.json`, 30 днів), а
застосунок порівнює сьогодні з тим, що було тиждень тому, — або з
найстарішим днем, поки тижня ще не набралось, і чесно пише, за скільки днів.

Модуль чистий, без диска: запис робить `archive_store`, прохід —
`deck_meta_run`.
"""
import time

KEEP_DAYS = 30
SPAN_DAYS = 7
POINTS = 14            # скільки днів у міні-графіку
MOVE_MIN = 0.3         # менший зсув (у відсоткових пунктах) — не «злітає»
MOVERS = 5
NOISE_SHARE = 0.5      # картки рідші за це і тоді, і тепер — хвіст, не показуємо


ARCH_KEEP = 80
ARCH_MOVE_MIN = 0.2     # менший зсув архетипу (п.п.) — «•», без стрілки


def arch_key(a):
    return ",".join(str(i) for i in sorted(a.get("ids") or [])[:8])


def arch_moves(history, arch, now=None, span_days=SPAN_DAYS):
    """
    {ключ архетипу: {"d": зсув частки в п.п.} або {"new": True}} — порівняння з днем ≈ тиждень тому того САМОГО
    сезону. Без такого дня (історії менше 5 днів чи сезон щойно почався) — {}: стрілок нема, ніж вигадані.
    """
    now = now or time.time()
    hist = [h for h in (history or []) if isinstance(h, dict) and isinstance(h.get("arch"), dict)]
    if not hist or not arch:
        return {}
    cur = hist[-1]
    base = [h for h in hist if h.get("since") == cur.get("since") and h["generated"] <= now - (span_days - 2) * 86400]
    if not base:
        return {}
    b = min(base, key=lambda h: abs(h["generated"] - (now - span_days * 86400)))
    out = {}
    for a in arch:
        k = arch_key(a)
        if k in b["arch"]:
            d = round(float(a.get("share") or 0) - b["arch"][k], 1)
            out[k] = {"d": d if abs(d) >= ARCH_MOVE_MIN else 0}
        elif len(b["arch"]) >= ARCH_KEEP:          # у базі був повний топ — отже, справді новачок у ньому
            out[k] = {"new": True}
    return out


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def day_entry(snap):
    """
    Один день історії зі знімка мети.

    `complete` — у знімку частки ВСІХ карток (`cards_all`). У старших знімках
    лише топ-40, і там відсутня картка означає «невідомо», а не «нуль»:
    сплутати — отримати фальшиве «злітає з нуля».
    """
    snap = snap if isinstance(snap, dict) else {}
    gen = int(snap.get("generated") or 0)
    if not gen or not snap.get("obs"):
        return None
    full_c, full_e = snap.get("cards_all"), snap.get("evo_all")
    if isinstance(full_c, dict) and isinstance(full_e, dict):
        cards = {str(k): float(v) for k, v in full_c.items()}
        evo = {str(k): float(v) for k, v in full_e.items()}
        complete = True
    else:
        cards = {str(c["id"]): float(c["share"]) for c in snap.get("cards") or []}
        evo = {str(c["id"]): float(c["share"]) for c in snap.get("evo") or []}
        complete = False
    return {"day": _day(gen), "generated": gen, "obs": snap.get("obs"),
            "complete": complete, "cards": cards, "evo": evo,
            # частки архетипів (24.11.2026) — для ▲/▼ біля колод; `since` — початок сезону знімка: через межу
            # сезону не порівнюємо (новий знімок рахує з нуля)
            "since": snap.get("since"),
            "arch": {arch_key(a): float(a.get("share") or 0) for a in (snap.get("arch") or [])[:ARCH_KEEP]}}


def add_day(history, entry, keep_days=KEEP_DAYS):
    """Дописати день. Той самий день замінюється (повторний прохід свіжіший)."""
    hist = [h for h in (history or [])
            if isinstance(h, dict) and h.get("generated") and h.get("day") != entry["day"]]
    hist.append(entry)
    hist.sort(key=lambda h: h["generated"])
    # Пів доби допуску: прохід стартує не секунда в секунду, і день на межі не
    # мусить то випадати, то повертатись.
    oldest = entry["generated"] - keep_days * 86400 - 43200
    return [h for h in hist if h["generated"] >= oldest]


def _share(entry, kind, cid):
    part = entry.get(kind) or {}
    if cid in part:
        return part[cid]
    return 0.0 if entry.get("complete") else None


def payload(history, span_days=SPAN_DAYS, points=POINTS):
    """
    Готове для екрана: зміна кожної картки, ряд для графіка, лідери руху.

    {"days": днів в історії, "now", "base", "span": днів між ними,
     "cards"/"evo": {id: {"d": зміна або None, "s": [частки по днях]}},
     "cards_rise"/"cards_fall"/"evo_rise"/"evo_fall": [id]}
    """
    hist = sorted((h for h in (history or []) if isinstance(h, dict) and h.get("generated")),
                  key=lambda h: h["generated"])
    if not hist:
        return {"days": 0}
    now = hist[-1]
    if len(hist) < 2:
        return {"days": 1, "now": now["day"]}
    older = hist[:-1]
    # Беремо день, найближчий до «тиждень тому», але не свіжіший за нього
    # (пів доби допуску: прохід щоночі стартує не секунда в секунду). Тижня ще
    # немає — найстаріший, і `span` чесно скаже, за скільки днів різниця.
    target = now["generated"] - span_days * 86400 + 43200
    fit = [h for h in older if h["generated"] <= target]
    base = fit[-1] if fit else older[0]
    tail = hist[-points:]
    out = {"days": len(hist), "now": now["day"], "base": base["day"],
           "span": max(1, round((now["generated"] - base["generated"]) / 86400)),
           "points": [h["day"] for h in tail]}
    for kind in ("cards", "evo"):
        rows = {}
        for cid in set(now.get(kind) or {}) | set(base.get(kind) or {}):
            n, b = _share(now, kind, cid), _share(base, kind, cid)
            if n is None or max(n, b or 0.0) < NOISE_SHARE:
                continue
            rows[cid] = {"d": None if b is None else round(n - b, 2),
                         "s": [_share(h, kind, cid) for h in tail]}
        out[kind] = rows
        moved = [(cid, r["d"]) for cid, r in rows.items() if r["d"] is not None]
        out[kind + "_rise"] = [c for c, d in sorted(moved, key=lambda x: -x[1])
                               if d >= MOVE_MIN][:MOVERS]
        out[kind + "_fall"] = [c for c, d in sorted(moved, key=lambda x: x[1])
                               if d <= -MOVE_MIN][:MOVERS]
    return out
