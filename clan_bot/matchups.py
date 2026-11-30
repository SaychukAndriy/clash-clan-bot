"""
Проти яких колод клан виграє й програє — накопиченням КВ-боїв 1 на 1.

Чому накопиченням. `battlelog` віддає ~30 останніх боїв гравця (усіх типів), і
КВ-боїв 1 на 1 там кілька: з одного знімка «проти цієї колоди 2–1» — випадок.
Проходи колод своїх кланів (нічний і денні) і так читають ці журнали разом із
колодою суперника, тож кожен бій складаємо в архів клану
(`archive/deck_meta/matchups/<ТЕГ>.json`) і тримаємо 28 днів — приблизно
сезон. Той самий бій приходить у кількох проходах; ключ — час і пара тегів.

Дуелі не йдуть у рахунок: гра склеює раунди в один запис із підсумованими
коронами, результату по окремій колоді там немає (див. CLAUDE.md). Нічиї теж.

Суперника групуємо за УДАРНОЮ карткою — тим, чим колода б'є вежу: «проти
Хогу», «проти Голема». Спершу пробували архетипи мети КВ (збіг ≥6 карток):
заміряно 13.09.2026 на 1 605 боях наших кланів — суперники майже всі грають
власними колодами, і групу з 5+ боїв набирали 1–4 колоди на клан, решта
250–360 боїв ішла в «інші». За ударною карткою ті самі бої дають 18–20 груп
на клан і покривають ~92%.

Список ударних карток — упорядкований: у колоді їх буває кілька (Lava Hound
+ Balloon, Mortar + Skeleton Barrel), і групою стає перша за списком — та, що
визначає колоду. Нова ударна картка, якої тут немає, потрапить у групу за
іншою своєю карткою або в «інші» — список треба доповнювати, коли вона
з'явиться. Назви англійські, як у каталозі API.

Модуль чистий, без диска й мережі.
"""
import time

WINDOW_DAYS = 28
MIN_ARCH_BATTLES = 5        # менше — рядок архетипу не показуємо
MIN_PLAYER_BATTLES = 3      # менше — гравця в «краще/гірше» не ставимо
MAX_ARCH = 30


def battle_key(ts, tag_a, tag_b):
    a, b = sorted([str(tag_a), str(tag_b)])
    return f"{int(ts or 0)}|{a}|{b}"


def merge(record, matches, clan_tags, now=None, window_days=WINDOW_DAYS):
    """
    Дописати нові бої до архіву клану.

    `matches` — [(час, тег1, колода1, тег2, колода2, чи виграв тег1)] з
    агрегатора; `clan_tags` — склад, чиї журнали прочитано. Наш бік — той, чий
    тег у складі; бій, де обидва або жоден наші, пропускаємо.
    """
    now = int(now or time.time())
    oldest = now - window_days * 86400
    record = record if isinstance(record, dict) else {}
    decks = [tuple(d) for d in (record.get("decks") or [])]
    battles = {}
    for key, b in (record.get("b") or {}).items():
        try:
            ts, tag, mine, theirs, win = b
            battles[key] = (int(ts), str(tag), decks[mine], decks[theirs], 1 if win else 0)
        except (ValueError, TypeError, IndexError):
            continue
    ours = {str(t) for t in clan_tags}
    added = 0
    for ts, tag1, deck1, tag2, deck2, win1 in matches:
        if not ts or len(deck1) != 8 or len(deck2) != 8:
            continue
        if (tag1 in ours) == (tag2 in ours):
            continue
        if tag1 in ours:
            row = (int(ts), tag1, tuple(deck1), tuple(deck2), 1 if win1 else 0)
        else:
            row = (int(ts), tag2, tuple(deck2), tuple(deck1), 0 if win1 else 1)
        key = battle_key(ts, tag1, tag2)
        if key not in battles:
            added += 1
        battles[key] = row
    battles = {k: v for k, v in battles.items() if v[0] >= oldest}
    # Таблицю колод будуємо наново з живих боїв: інакше колоди боїв, що
    # випали з вікна, лежали б у файлі вічно.
    table, index, out = [], {}, {}
    for key in sorted(battles, key=lambda k: battles[k][0]):
        ts, tag, mine, theirs, win = battles[key]
        refs = []
        for d in (mine, theirs):
            if d not in index:
                index[d] = len(table)
                table.append(list(d))
            refs.append(index[d])
        out[key] = [ts, tag, refs[0], refs[1], win]
    first = record.get("first") or (now if out else None)
    return {"generated": now, "first": first, "window_days": window_days,
            "decks": table, "b": out}, added


WIN_CONDITIONS = (
    # важкі «бити в лоб»
    "Golem", "Lava Hound", "Electro Giant", "Goblin Giant", "Giant", "Royal Giant",
    "Elixir Golem", "Rune Giant", "Three Musketeers",
    # облога
    "X-Bow", "Mortar",
    # швидкі й «через голову»
    "Graveyard", "Balloon", "Hog Rider", "Royal Hogs", "Ram Rider", "Battle Ram",
    "Goblin Drill", "Goblin Barrel", "Miner", "Wall Breakers", "Skeleton Barrel",
    "Sparky", "Giant Skeleton", "Goblin Machine", "Boss Bandit", "Goblinstein",
    "Suspicious Bush",
    # коли нічого з переліченого немає — ударна те, що лишилось
    "Mega Knight", "P.E.K.K.A", "Royal Recruits", "Rocket", "Bandit", "Mighty Miner",
    "Lumberjack", "Prince", "Dark Prince", "Monk",
)


def player_decks(record, tag, top=4):
    """
    КВ-колоди гравця з архіву боїв 1 на 1 (вікно WINDOW_DAYS) — запасний шлях для профілю, коли в журналі
    гри КВ-боїв уже немає (16.10.2026). Колоди без спільних карток, від найзіграніших; еволюцій тут немає —
    архів зберігає лише склад колоди. [{ids, evo: [], uses, wins, decided}].
    """
    want = str(tag or "").strip().upper().lstrip("#")
    table = (record or {}).get("decks") or []
    acc = {}
    for b in ((record or {}).get("b") or {}).values():
        try:
            ts, t, mine, _theirs, win = b
        except (TypeError, ValueError):
            continue
        if str(t).upper().lstrip("#") != want or mine >= len(table):
            continue
        a = acc.setdefault(mine, {"ids": list(table[mine]), "evo": [], "uses": 0, "wins": 0, "decided": 0, "last": 0})
        a["uses"] += 1
        a["decided"] += 1
        a["wins"] += 1 if win else 0
        a["last"] = max(a["last"], int(ts or 0))
    out, used = [], set()
    for a in sorted(acc.values(), key=lambda a: (-a["uses"], -a["last"])):
        ids = set(a["ids"])
        if len(ids) != 8 or ids & used:
            continue
        out.append(a)
        used |= ids
        if len(out) == top:
            break
    return out


def win_order(catalog):
    """Номери ударних карток у порядку списку — з каталогу знімка {id: [назва, …]}."""
    by_name = {}
    for cid, row in (catalog or {}).items():
        try:
            by_name[row[0]] = int(cid)
        except (TypeError, ValueError, IndexError):
            continue
    return [by_name[n] for n in WIN_CONDITIONS if n in by_name]


def summary(record, catalog, names=None, now=None):
    """
    Для екрана: рядок на ударну картку суперника з рахунком клану й гравцями.

    `catalog` — каталог карток зі знімка мети ({id: [назва, ціна, …]}).
    """
    record = record if isinstance(record, dict) else {}
    names = names or {}
    decks = record.get("decks") or []
    order = win_order(catalog)
    group_of = {}
    rows = {}
    players = {}
    total = wins = 0
    for b in (record.get("b") or {}).values():
        try:
            _ts, tag, _mine, theirs, win = b
            deck = decks[theirs]
        except (ValueError, TypeError, IndexError):
            continue
        if theirs not in group_of:
            have = set(deck)
            group_of[theirs] = next((c for c in order if c in have), 0)
        g = group_of[theirs]
        r = rows.setdefault(g, {"n": 0, "w": 0, "pl": {}, "decks": {}})
        r["n"] += 1
        r["w"] += win
        r["decks"][theirs] = r["decks"].get(theirs, 0) + 1
        p = r["pl"].setdefault(tag, [0, 0])
        p[0] += 1
        p[1] += win
        tp = players.setdefault(tag, [0, 0])
        tp[0] += 1
        tp[1] += win
        total += 1
        wins += win

    def person(tag, st):
        return {"tag": tag, "name": names.get(tag) or tag, "n": st[0], "w": st[1]}

    out = []
    small_n = small_w = 0
    for g, r in rows.items():
        if not g or r["n"] < MIN_ARCH_BATTLES:
            small_n += r["n"]
            small_w += r["w"]
            continue
        pl = [(t, st) for t, st in r["pl"].items() if st[0] >= MIN_PLAYER_BATTLES]
        # «Краще» — лише ті, хто проти цієї колоди виграє хоча б половину, «гірше» —
        # хто менше половини: один гравець не опиниться в обох списках.
        best = sorted((x for x in pl if x[1][1] * 2 >= x[1][0]),
                      key=lambda x: (-x[1][1] / x[1][0], -x[1][0]))[:2]
        worst = sorted((x for x in pl if x[1][1] * 2 < x[1][0]),
                       key=lambda x: (x[1][1] / x[1][0], -x[1][0]))[:2]
        # Приклад — найчастіша точна колода групи: так видно, що саме за
        # «Хогом» стоїть у суперників цього клану.
        top = max(r["decks"].items(), key=lambda kv: (kv[1], -kv[0]))[0]
        out.append({"card": g, "ids": decks[top], "n": r["n"], "w": r["w"],
                    "kinds": len(r["decks"]),
                    "best": [person(t, st) for t, st in best],
                    "worst": [person(t, st) for t, st in worst]})
    out.sort(key=lambda x: -x["n"])
    return {"first": record.get("first"), "generated": record.get("generated"),
            "window_days": record.get("window_days") or WINDOW_DAYS,
            "battles": total, "wins": wins, "players": len(players),
            "arch": out[:MAX_ARCH],
            "other": {"n": small_n, "w": small_w},
            "min_arch": MIN_ARCH_BATTLES, "min_player": MIN_PLAYER_BATTLES}


# Особистий розбір: у однієї людини за 28 днів 20–60 КВ-боїв 1 на 1, тож
# кланова межа «5 боїв на групу» лишила б порожній екран. Дві — найменше, що
# вже не «один бій».
MIN_PERSONAL_BATTLES = 2


def personal(record, catalog, tag, min_arch=MIN_PERSONAL_BATTLES):
    """Те саме, що `summary`, але лише бої одного гравця й без «краще/гірше»."""
    record = record if isinstance(record, dict) else {}
    tag = str(tag or "").lstrip("#").upper()
    decks = record.get("decks") or []
    order = win_order(catalog)
    rows = {}
    total = wins = 0
    for b in (record.get("b") or {}).values():
        try:
            _ts, btag, _mine, theirs, win = b
            deck = decks[theirs]
        except (ValueError, TypeError, IndexError):
            continue
        if str(btag).lstrip("#").upper() != tag:
            continue
        have = set(deck)
        g = next((c for c in order if c in have), 0)
        r = rows.setdefault(g, {"n": 0, "w": 0, "decks": {}})
        r["n"] += 1
        r["w"] += win
        r["decks"][theirs] = r["decks"].get(theirs, 0) + 1
        total += 1
        wins += win
    out = []
    small_n = small_w = 0
    for g, r in rows.items():
        if not g or r["n"] < min_arch:
            small_n += r["n"]
            small_w += r["w"]
            continue
        top = max(r["decks"].items(), key=lambda kv: (kv[1], -kv[0]))[0]
        out.append({"card": g, "ids": decks[top], "n": r["n"], "w": r["w"],
                    "kinds": len(r["decks"])})
    out.sort(key=lambda x: (-x["n"], x["w"] - x["n"]))
    return {"first": record.get("first"), "generated": record.get("generated"),
            "window_days": record.get("window_days") or WINDOW_DAYS,
            "battles": total, "wins": wins,
            "arch": out[:MAX_ARCH],
            "other": {"n": small_n, "w": small_w},
            "min_arch": min_arch}
