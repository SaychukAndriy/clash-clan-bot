"""
🎯 «Мій сет»: що з класичної мети КВ тобі найшвидше викачати (погоджено 27.09.2026).

Одна логіка на Python для двох місць: застосунок («Колоди → Мета КВ → 🎯 мій сет», `/api/myset`) і
середове повідомлення «Твій сет на війну». Друга копія в JS розійшлась би з цією.

Три кроки:
1. **Класична мета** (`stable`) — архетипи з повними спец-слотами, що в топі поточного знімка І в топі
   КОЖНОГО з останніх сезонів в архіві. Точні сети майже не повторюються (180 різних на 191 гравця),
   тож «стабільне» — це архетипи, а сети складаємо з них. Архів росте — фільтр стає суворішим сам.
2. **Ціна колоди** для гравця — сума `upgrade_cost.cost` по восьми картках до цільового рівня: золото й
   копії, яких бракує. Цільовий рівень типово — рівень твоєї восьмої найкращої картки (на ньому ти вже
   маєш цілу колоду), межі 11–16.
3. **Сети** — від кожної з найдешевших колод добираємо три найдешевші, що не мають із нею й між собою
   спільних карток (правило КВ: чотири колоди = 32 різні картки).
"""
from . import upgrade_cost as uc

TOP_NOW = 60        # скільки поточних архетипів узагалі розглядаємо
# Якість понад ціну (скарга користувача 27.09.2026: найдешевші колоди виявились рідкісними — 0.2% гри).
# Найдешевше шукаємо лише серед QUALITY_TOP найпопулярніших стабільних; у світовій меті це ~1% гри й вище.
QUALITY_TOP = 20
ANCHORS_WITH_CARD = 5   # скільки найкращих колод із обраною карткою беремо за основу сетів
TOP_PAST = 60       # у скількох перших архетипах минулого сезону шукаємо «той самий»
SAME_CARDS = 6      # спільних карток, щоб дві колоди вважались одним архетипом (як у мети)
SEASONS_BACK = 3
MIN_TARGET, MAX_TARGET = 11, uc.MAX_LEVEL


def _same(a, b):
    return len(set(a.get("ids") or []) & set(b.get("ids") or [])) >= SAME_CARDS


def stable_indices(arch, past_seasons):
    """Індекси «класичної мети» в `arch`. Минулих сезонів немає — просто топ повних за популярністю."""
    out = []
    for i, a in enumerate((arch or [])[:TOP_NOW]):
        if not a.get("full"):
            continue
        if all(any(_same(a, b) for b in (past or [])[:TOP_PAST]) for past in past_seasons[:SEASONS_BACK]):
            out.append(i)
    return out


def own_from_profile(profile):
    """{id картки: (ігровий рівень, копій, рідкість)} — з профілю гри. Картки немає → її й тут немає."""
    own = {}
    for c in (profile or {}).get("cards") or []:
        try:
            cid = int(c.get("id"))
        except (TypeError, ValueError):
            continue
        top = int(c.get("maxLevel") or 0)
        level = int(c.get("level") or 0)
        game = level + (uc.MAX_LEVEL - top) if top else level
        own[cid] = (game, int(c.get("count") or 0), uc.rarity(top))
    return own


def default_target(own):
    """Рівень восьмої найкращої картки: на ньому в тебе вже є ціла колода. Межі 11–16."""
    levels = sorted((v[0] for v in own.values()), reverse=True)
    lvl = levels[7] if len(levels) >= 8 else (levels[-1] if levels else MIN_TARGET)
    return max(MIN_TARGET, min(MAX_TARGET, lvl))


def deck_cost(ids, own, target, rarity_of=None):
    """
    (золото, копій бракує, [(id, з рівня, до рівня, золото, копій)]) — підняти всі 8 карток до `target`.

    Картки немає в акаунті — рахуємо від відкриття; рідкість тоді беремо з `rarity_of(id)` (каталог),
    бо профіль про невідкриті картки нічого не каже.
    """
    gold = cards = 0
    missing = []
    for cid in ids or []:
        lvl, cnt, rar = own.get(cid, (0, 0, (rarity_of(cid) if rarity_of else "common")))
        g, c = uc.cost(rar, lvl, cnt, target)
        if g or c:
            gold += g
            cards += c
            missing.append((cid, lvl, target, g, c))
    missing.sort(key=lambda x: -x[3])
    return gold, cards, missing


def build_sets(arch, pool, costs, n=5, anchors=None):
    """
    До `n` сетів: якір — кожна з найдешевших колод пулу (або задані `anchors` — колоди з обраною
    карткою), далі по три найдешевші з пулу без спільних карток.
    `costs` — {індекс: (золото, копії, …)}. Повертає [(індекси чотирьох, золото, копії)], найдешевші першими.
    """
    order = sorted(pool, key=lambda i: (costs[i][0], costs[i][1], i))
    seen, out = set(), []
    for anchor in (anchors if anchors is not None else order):
        chosen, used = [anchor], set(arch[anchor]["ids"])
        for j in order:
            if j in chosen or used & set(arch[j]["ids"]):
                continue
            chosen.append(j)
            used |= set(arch[j]["ids"])
            if len(chosen) == 4:
                break
        if len(chosen) < 4:
            continue
        key = frozenset(chosen)
        if key in seen:
            continue
        seen.add(key)
        out.append((chosen, sum(costs[i][0] for i in chosen), sum(costs[i][1] for i in chosen)))
    out.sort(key=lambda s: (s[1], s[2]))
    return out[:n]


def quality_pool(arch, stable, ban=()):
    """Найпопулярніші QUALITY_TOP зі стабільних, без колод із забороненими картками."""
    ban = set(ban or ())
    ok = [i for i in stable if not ban & set(arch[i].get("ids") or [])]
    return sorted(ok, key=lambda i: -(arch[i].get("share") or 0))[:QUALITY_TOP]


VARIANT_MIN = 15   # % гри варіантом (геройським/ево), щоб колода рахувалась «з ним» — як DK_VARIANT_MIN
SET_BEAM = 300     # скільки часткових сетів тримаємо на кожному кроці пошуку
SET_CAND = 40      # скільки колод з обраними картками розглядаємо (найбільше обраних, потім популярніші)
SET_FILL = 6       # скільки найдешевших якісних колод пробуємо як «добір» на кожному кроці


def picks_of(include):
    """{(id, сходинка)} із {id} або {(id, сходинка)} — старі виклики передають лише номери."""
    out = set()
    for x in include or ():
        out.add((int(x[0]), int(x[1])) if isinstance(x, (tuple, list)) else (int(x), 0))
    return out


def has_pick(a, cid, art):
    """Чи є в архетипі картка `cid` у вигляді не нижче `art` (0 — будь-яка, 1 — ево, 2 — герой)."""
    if cid not in (a.get("ids") or []):
        return False
    if not art:
        return True
    if dict((int(k), int(v)) for k, v in (a.get("evo") or [])).get(cid, 0) >= art:
        return True
    # Найчастіша комбінація варіанта не має — але ним могли грати помітно часто (як dkHasOne).
    v = (a.get("ev") or {}).get(str(cid)) or (a.get("ev") or {}).get(cid)
    return bool(v and v[1 if art >= 2 else 0] >= VARIANT_MIN)


def cover_sets(arch, cand, fill, costs, picks, n=5):
    """
    Сети з 4 колод без спільних карток, що покривають НАЙБІЛЬШЕ обраних карток (28.09.2026).

    Обрані — на весь СЕТ, а не на одну колоду: 8 еволюцій і 4 герої розходяться по чотирьох колодах.
    Пошук променем (SET_BEAM): на кожному кроці додаємо колоду, що покриває ще не покриті, або одну з
    SET_FILL найдешевших якісних. Порядок: більше покрито → дешевше тобі → популярніші колоди.
    Повертає [(індекси, покрито, золото, копії)].
    """
    picks = list(picks)
    cover = {i: frozenset(k for k, p in enumerate(picks) if has_pick(arch[i], *p)) for i in set(cand) | set(fill)}
    ids = {i: set(arch[i].get("ids") or []) for i in cover}
    share = lambda st: sum(arch[i].get("share") or 0 for i in st)  # noqa: E731
    states = [((), frozenset(), frozenset())]
    for _step in range(4):
        nxt = {}
        for chosen, used, got in states:
            adds = [j for j in cand if j not in chosen and cover[j] - got and not used & ids[j]]
            adds += [j for j in fill if j not in chosen and not used & ids[j]][:SET_FILL]
            for j in adds:
                key = frozenset(chosen + (j,))
                if key not in nxt:
                    nxt[key] = (chosen + (j,), used | ids[j], got | cover[j])
        states = sorted(nxt.values(), key=lambda s: (-len(s[2]), sum(costs[i][0] for i in s[0]),
                                                     -share(s[0])))[:SET_BEAM]
        if not states:
            return []
    full = [s for s in states if len(s[0]) == 4]
    full.sort(key=lambda s: (-len(s[2]), sum(costs[i][0] for i in s[0]), -share(s[0])))
    out = []
    for chosen, _used, got in full[:n]:
        order = sorted(chosen, key=lambda i: (-len(cover[i]), costs[i][0]))
        out.append((order, len(got), sum(costs[i][0] for i in chosen), sum(costs[i][1] for i in chosen)))
    return out


def plan(arch, past_seasons, own, target=None, rarity_of=None, top_decks=3, sets=5, include=(), ban=()):
    """
    Усе для екрана й повідомлення одним викликом.

    `include` — картки, які гравець хоче бачити в СЕТІ (фільтр «🔎 Картки»; номери або (номер,
    сходинка)): бот шукає чотири колоди без спільних карток, що разом тримають якомога більше обраних
    (`cover_sets`). Усі не вмістились — «найближчі» з позначкою, скільки з обраних є (`partial`).
    `ban` — картки, яких бути не повинно.
    """
    target = max(MIN_TARGET, min(MAX_TARGET, int(target))) if target else default_target(own)
    picks, ban = picks_of(include), set(ban or ())
    stable = stable_indices(arch, past_seasons)
    costs = {i: deck_cost(a.get("ids"), own, target, rarity_of) for i, a in enumerate(arch or []) if a.get("full")}
    pool = quality_pool(arch, stable, ban)
    matches = None
    partial = None
    set_rows = None
    if picks:
        plist = list(picks)
        allowed = [i for i in costs if not ban & set(arch[i].get("ids") or [])]
        hits = {i: sum(1 for p in plist if has_pick(arch[i], *p)) for i in allowed}
        cand = sorted((i for i in allowed if hits[i]),
                      key=lambda i: (-hits[i], -(arch[i].get("share") or 0), costs[i][0]))[:SET_CAND]
        fill = sorted(pool, key=lambda i: (costs[i][0], costs[i][1], i))
        found = cover_sets(arch, cand, fill, costs, plist, sets) if cand else []
        matches = sum(1 for s in found if s[1] == len(plist))
        best = max((s[1] for s in found), default=0)
        if found and best < len(plist):
            partial = {"have": best, "of": len(plist)}
        set_rows = [{"decks": s, "gold": g, "cards": c, "covered": k} for s, k, g, c in found]
        ready = cand[:top_decks]
    else:
        ready = sorted(pool, key=lambda i: (costs[i][0], costs[i][1], i))
        set_rows = [{"decks": s, "gold": g, "cards": c} for s, g, c in build_sets(arch, pool, costs, sets)]
    return {
        "target": target,
        "stable": stable,
        "pool": len(pool),
        # Скільки знайдених сетів тримають УСІ обрані картки (None — фільтра немає).
        "matches": matches,
        # Жоден сет не вмістив усі — {"have": скільки обраних у найкращому, "of": скільки обрано}.
        "partial": partial,
        "picked": len(picks),
        "decks": [{"i": i, "gold": costs[i][0], "cards": costs[i][1],
                   "missing": [list(m) for m in costs[i][2]]} for i in ready[:top_decks]],
        "sets": set_rows,
        # Для «⬆ Моя прокачка»: ціна КОЖНОЇ колоди мети до того самого рівня.
        "gold_by_arch": [[i, costs[i][0], costs[i][1]] for i in sorted(costs)],
    }
