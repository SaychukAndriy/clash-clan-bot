"""
Обрані колоди й збережені крафтові набори — окремо для кожної людини.

Живуть у файлі на людину (`archive/deck_fav/<user_id>.json`), а не в базі:
`save_db` переписує базу цілком десятки разів на день, і сотні дрібних списків
від кожного, хто натиснув сердечко, сповільнили б усе інше.

Застосунок у файл не пише: зміна йде заявкою `deck_fav` у чергу, як особиста
мова. Тут — лише чиста логіка без диска, щоб її перевіряли без бота.

Ключ колоди має бути ОДНАКОВИЙ тут і в застосунку (`dkFavKey` у index.html):
за ним сердечко знає, чи колода вже в обраних, і за ним же її прибирають.
Розійдуться — сердечко світитиметься не там. Стереже `tests/check_deck_fav.py`.
"""
import time

FAV_DECKS_MAX = 60
FAV_SETS_MAX = 20
_ID_MAX = 2 ** 31


def _int(x):
    # bool — теж int у Python, а True замість номера картки — сміття.
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def clean_deck(d):
    """Перевірена копія колоди {ids, evo, tt} або None."""
    if not isinstance(d, dict):
        return None
    ids = d.get("ids")
    if not isinstance(ids, list) or len(ids) != 8:
        return None
    ids = [_int(i) for i in ids]
    if any(i is None or not 0 < i < _ID_MAX for i in ids) or len(set(ids)) != 8:
        return None
    evo = []
    seen = set()
    for x in d.get("evo") or []:
        if not isinstance(x, (list, tuple)) or len(x) != 2:
            return None
        cid, lvl = _int(x[0]), _int(x[1])
        if cid not in ids or lvl is None or not 0 <= lvl <= 2 or cid in seen:
            return None
        seen.add(cid)
        if lvl:
            evo.append([cid, lvl])
    # Спец-слотів у колоді КВ три — більше еволюцій не буває.
    if len(evo) > 3:
        return None
    tt = _int(d.get("tt") or 0)
    if tt is None or not 0 <= tt < _ID_MAX:
        return None
    return {"ids": ids, "evo": sorted(evo), "tt": tt}


def deck_key(d):
    ids = ",".join(str(i) for i in sorted(d["ids"]))
    evo = ",".join(f"{c}.{lvl}" for c, lvl in sorted(d.get("evo") or []) if lvl)
    return ids + "/" + evo


def set_key(decks):
    return "|".join(sorted(deck_key(d) for d in decks))


SET_MIN_NEW = 3   # нові КВ-сети в «Обраних» — з 3–4 колод (власник, 21.10.2026); старі з 2 лишаються


def clean_set(decks, min_decks=2):
    """Набір із `min_decks`–4 колод без спільних карток або None."""
    if not isinstance(decks, list) or not min_decks <= len(decks) <= 4:
        return None
    out = [clean_deck(d) for d in decks]
    if any(d is None for d in out):
        return None
    cards = [i for d in out for i in d["ids"]]
    if len(cards) != len(set(cards)):
        return None           # правило КВ: чотири колоди — 32 різні картки
    return out


def normalize(state):
    """Прочитане з диска — у робочий вигляд; биті записи відкидаємо."""
    state = state if isinstance(state, dict) else {}
    decks, sets = [], []
    for d in state.get("decks") or []:
        c = clean_deck(d)
        if c:
            c["ts"] = int((d or {}).get("ts") or 0)
            decks.append(c)
    for s in state.get("sets") or []:
        c = clean_set((s or {}).get("decks"))
        if c:
            sets.append({"decks": c, "ts": int((s or {}).get("ts") or 0)})
    return {"decks": decks[:FAV_DECKS_MAX], "sets": sets[:FAV_SETS_MAX]}


def check_request(body):
    """
    Заявка від застосунку в чистому вигляді або None.

    Той самий розбір і в застосунку (щоб сміття не лягало в чергу), і в боті
    (останнє слово за тим, хто застосовує).
    """
    if not isinstance(body, dict):
        return None
    op, kind = body.get("op"), body.get("kind")
    if op not in ("add", "del") or kind not in ("deck", "set"):
        return None
    if op == "del":
        key = body.get("key")
        if not isinstance(key, str) or not 0 < len(key) < 1000:
            return None
        return {"op": op, "kind": kind, "key": key}
    if kind == "deck":
        d = clean_deck(body.get("deck"))
        return {"op": op, "kind": kind, "deck": d} if d else None
    s = clean_set(body.get("decks"), SET_MIN_NEW)
    return {"op": op, "kind": kind, "decks": s} if s else None


def apply(state, req, now=None):
    """
    Застосувати заявку. Повертає (змінено?, пояснення).

    Повторне додавання й прибирання відсутнього — не помилка: людина могла
    натиснути двічі, а заявки з двох пристроїв приходять у довільному порядку.
    """
    now = int(now or time.time())
    if req["kind"] == "deck":
        items = state["decks"]
        key_of = deck_key
    else:
        items = state["sets"]
        key_of = lambda s: set_key(s["decks"])  # noqa: E731
    if req["op"] == "del":
        keep = [x for x in items if key_of(x) != req["key"]]
        if len(keep) == len(items):
            return False, "уже немає"
        items[:] = keep
        return True, "прибрано"
    if req["kind"] == "deck":
        item = dict(req["deck"], ts=now)
        limit = FAV_DECKS_MAX
    else:
        item = {"decks": req["decks"], "ts": now}
        limit = FAV_SETS_MAX
    k = key_of(item)
    if any(key_of(x) == k for x in items):
        return False, "уже є"
    if len(items) >= limit:
        return False, f"досягнуто стелі {limit}"
    items.insert(0, item)           # свіжі — першими
    return True, "додано"
