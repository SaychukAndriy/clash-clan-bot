"""
🛡 «Хто кого б'є» у світовій меті — для рубрики «Контра тижня» (власник, 15.10.2026, рішення Б: «чесні дані
замість контри з малої вибірки»).

Звідки. Нічний прохід мети (`deck_meta_run.collect_world`) і так читає журнали гравців топ-кланів КВ разом із колодою
суперника; бої 1 на 1 з переможцем він тепер віддає списком (`keep_matches`). Кожну колоду зводимо до архетипу
мети (збіг ≥6 карток, `set_rank.match`, лише TOP_ARCH найпопулярніших) і рахуємо пари «архетип A проти B: A виграв
w із n». Нічиї й дуелі сюди не потрапляють (див. `deck_meta.Aggregator`).

Без подвійного рахунку: журнали сусідніх ночей перекриваються (~30 боїв гравця — це кілька днів), тому кожна ніч
бере лише бої, новіші за позначку `ts` попередньої. Зберігаємо по днях (KEEP_DAYS) — так старе саме випадає.
Файл — `archive/deck_meta/world_mu.json` (через `archive_store`).
"""
import time
from datetime import datetime, timezone

KEEP_DAYS = 21
TOP_ARCH = 60
MIN_N = 15            # менше боїв у парі — випадковість
K = 6                 # згладжування до 50%


def arch_key(a):
    return ",".join(str(i) for i in sorted(a.get("ids") or [])[:8])


def _index(arch):
    top = sorted((a for a in arch or [] if len(a.get("ids") or []) == 8), key=lambda a: -a.get("uses", 0))[:TOP_ARCH]
    return [(set(a["ids"]), a) for a in top]


def update(store, matches, arch, now=None):
    """Дописати бої ночі в сховище {"ts", "days": {день: {"A|B": [перемог A, боїв]}}}. Повертає (сховище, додано)."""
    from . import set_rank

    store = dict(store or {})
    days = {k: dict(v) for k, v in (store.get("days") or {}).items()}
    mark = int(store.get("ts") or 0)
    index = _index(arch)
    if not index:
        return store, 0
    day = datetime.fromtimestamp(now or time.time(), timezone.utc).strftime("%Y-%m-%d")
    bucket = days.setdefault(day, {})
    cache = {}

    def key_of(deck):
        deck = tuple(deck)
        if deck not in cache:
            a = set_rank.match(list(deck), index)
            cache[deck] = arch_key(a) if a else None
        return cache[deck]

    added, top = 0, mark
    for m in matches or []:
        try:
            ts, _ta, da, _tb, db_, a_won = m
        except (TypeError, ValueError):
            continue
        ts = int(ts or 0)
        if ts <= mark:
            continue
        top = max(top, ts)
        ka, kb = key_of(da), key_of(db_)
        if not ka or not kb or ka == kb:
            continue
        if ka > kb:                                    # пара завжди в одному порядку
            ka, kb, a_won = kb, ka, not a_won
        rec = bucket.setdefault(f"{ka}|{kb}", [0, 0])
        rec[0] += 1 if a_won else 0
        rec[1] += 1
        added += 1
    keep = sorted(days)[-KEEP_DAYS:]
    store["days"] = {k: days[k] for k in keep}
    store["ts"] = top
    return store, added


def totals(store):
    """{(A, B): [перемог A, боїв]} за всі дні."""
    out = {}
    for bucket in (store or {}).get("days", {}).values():
        for k, (w, n) in bucket.items():
            a, b = k.split("|")
            t = out.setdefault((a, b), [0, 0])
            t[0] += w
            t[1] += n
    return out


def vs(store, target_key):
    """[(архетип-суперник, перемог суперника, боїв)] проти `target_key`."""
    out = []
    for (a, b), (w, n) in totals(store).items():
        if a == target_key:
            out.append((b, n - w, n))
        elif b == target_key:
            out.append((a, w, n))
    return out


def counter(store, arch, target, min_n=MIN_N, exclude=()):
    """
    Найкраща контра на архетип `target` (dict з arch): {"arch", "wins", "n", "wr", "target"} або None.
    Відсоток згладжений до 50% (K боїв), щоб 4 з 4 не перемагали 30 з 45.
    """
    by_key = {arch_key(a): a for a in arch or []}
    best = None
    for k, w, n in vs(store, arch_key(target)):
        if n < min_n or k in exclude or k not in by_key:
            continue
        score = (w + K * 0.5) / (n + K)
        if best is None or score > best[0]:
            best = (score, k, w, n)
    if not best or best[0] <= 0.55:
        return None
    _s, k, w, n = best
    return {"arch": by_key[k], "wins": w, "n": n, "wr": round(100 * w / n), "target": target}


def pick_target(store, arch, recent=()):
    """Мішень тижня: найпопулярніший архетип мети, для якого є контра і який не був мішенню нещодавно."""
    for a in sorted(arch or [], key=lambda a: -a.get("share", 0))[:10]:
        if arch_key(a) in recent:
            continue
        c = counter(store, arch, a)
        if c:
            return c
    return None
