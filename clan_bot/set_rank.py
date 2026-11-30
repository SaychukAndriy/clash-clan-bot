"""
Порядок справжніх КВ-сетів: сила колод у меті + їх актуальність + результат гравця (28.09.2026).

Доти сети йшли лише за особистим рахунком гравця (`wilson_low`). У «Топ світу 1000» це 2–6 боїв
1 на 1 на сет — і нагорі стояли самоклепки з «6 з 6», про силу яких це не каже нічого
(скарга користувача 28.09.2026). Тепер кожна колода сету звіряється з архетипами «Мети КВ»
(збіг ≥6 карток із 8), а там її відсоток перемог — із сотень боїв усіх гравців топ-кланів.

Сила сету — 0…100, місце серед сетів ЦЬОГО списку:
- 45% — сила колод: середній відсоток перемог їхніх архетипів у меті (підтягнутий до середнього
  на малій вибірці); колода поза метою — власний рахунок, підтягнутий до середнього мінус OFF_META;
- 35% — гравець: його рахунок 1 на 1, підтягнутий до сили колод (K_PLAYER умовних боїв);
- 20% — актуальність: скільки з чотирьох колод зараз є в меті.
Відсотки для перших двох — процентилі в списку: сирі числа мають різний розкид, і гравець із 14 з
14 інакше перекрикував би все.

Порядок рахується на ЧИТАННІ знімка, а не вночі: так він діє одразу й для архівних сезонів.
`wi` — місце сету в самому знімку: на нього ведуть кнопки «Сет N» у пості середи.
"""

K_ARCH = 30          # умовних боїв «середнього» в архетипу
K_PLAYER = 20        # умовних боїв «як сила колод» у гравця
OFF_META = 0.04      # колода поза метою вважається трохи слабшою за середню
MIN_OVERLAP = 6      # збіг із архетипом — як у самій меті
W_DECK, W_PLAYER, W_META = 0.45, 0.35, 0.20

_cache = {}


def _avg(arch):
    w = sum(a.get("wins", 0) for a in arch)
    d = sum(a.get("decided", 0) for a in arch)
    return w / d if d else 0.5


def match(ids, index):
    """Архетип мети з найбільшим збігом карток (≥ MIN_OVERLAP), рівні — популярніший. None — поза метою."""
    s = set(ids or [])
    best, key = None, None
    for st, a in index:
        n = len(s & st)
        if n >= MIN_OVERLAP and (key is None or (n, a.get("uses", 0)) > key):
            best, key = a, (n, a.get("uses", 0))
    return best


def deck_power(deck, index, avg):
    """(оцінка відсотка перемог 0..1, архетип або None)."""
    a = match(deck.get("ids"), index)
    if a:
        return (a.get("wins", 0) + K_ARCH * avg) / (a.get("decided", 0) + K_ARCH), a
    return ((deck.get("wins", 0) + K_ARCH * (avg - OFF_META))
            / (deck.get("decided", 0) + K_ARCH)), None


def _pct(vals):
    """Процентиль кожного значення в списку 0..1; рівні — однаковий."""
    if len(vals) < 2:
        return [1.0 for _ in vals]
    srt = sorted(vals)
    out = []
    for v in vals:
        below = sum(1 for x in srt if x < v)
        same = srt.count(v)
        out.append((below + 0.5 * (same - 1)) / (len(vals) - 1))
    return out


def rank(sets, arch):
    """Копії сетів у порядку сили: `power` 0..100, `meta_n` 0..4, `wi`; у колодах `m` = {wr, n} або None."""
    sets = list(sets or [])
    arch = [a for a in (arch or []) if len(a.get("ids") or []) == 8]
    index = [(set(a["ids"]), a) for a in arch]
    avg = _avg(arch)
    rows = []
    for i, s in enumerate(sets):
        decks, powers, n_meta = [], [], 0
        for d in s.get("decks") or []:
            p, a = deck_power(d, index, avg)
            powers.append(p)
            n_meta += 1 if a else 0
            m = ({"wr": round(100 * a.get("wins", 0) / a["decided"]), "n": a["decided"]}
                 if a and a.get("decided") else ({"wr": None, "n": 0} if a else None))
            decks.append(dict(d, m=m))
        prior = sum(powers) / len(powers) if powers else avg - OFF_META
        player = (s.get("wins", 0) + K_PLAYER * prior) / (s.get("decided", 0) + K_PLAYER)
        rows.append((i, dict(s, decks=decks, wi=i, meta_n=n_meta), prior, player, len(powers) or 4))
    dp = _pct([r[2] for r in rows])
    pp = _pct([r[3] for r in rows])
    out = []
    for k, (i, s, _prior, _player, nd) in enumerate(rows):
        s["power"] = round(100 * (W_DECK * dp[k] + W_PLAYER * pp[k] + W_META * min(1.0, s["meta_n"] / nd)))
        out.append(s)
    out.sort(key=lambda s: (-s["power"], s["wi"]))
    return out


def ranked_cached(sets, arch, key):
    """`rank` з пам'яттю на ключ знімків (generated): один і той самий список не перераховуємо."""
    if key in _cache:
        return _cache[key]
    res = rank(sets, arch)
    if len(_cache) > 8:
        _cache.clear()
    _cache[key] = res
    return res
