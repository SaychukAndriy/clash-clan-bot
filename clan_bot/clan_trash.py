"""
Кошик кланів: видалення на 7 днів замість одразу назавжди (16.09.2026).

16.09.2026 у Панелі власника випадково видалили Clash_UA. Базу вдалось підняти з
погодинної копії, але архіви (3 найстаріші тижні КВ, 184 події складу, історія колод
по днях) лежали у файлах, яких копія не мала, і пропали назавжди.

Тепер «видалити» = перенести в кошик:
- конфіг клану, прив'язки чатів, текст захисту, гравці, службові розділи й події
  складу — у файл `archive/_trash/<ТЕГ>/clan.json`;
- архівні файли клану (тижні, колоди, свої колоди, розбір, рейтинг) — туди ж, поруч;
- у базі лише короткий запис `db["clan_trash"][ТЕГ]` (назва, коли, скільки гравців) —
  база не важчає на сотню гравців;
- «↩️ Повернути» в Панелі власника кладе все назад; через `KEEP_DAYS` днів кошик
  прибирається сам (`purge_expired`, щогодини).

Ролі соруків (`chat_admins`) і тариф (`subscriptions`) видалення й доти не чіпало —
тож і повертати їх не треба. Пише лише бот.
"""
import json
import os
import shutil
import time

from .logging_config import module_logger

logger = module_logger(__name__)

KEY = "clan_trash"
KEEP_DAYS = 7
FIRED_SECTIONS = ("auto_check_fired", "auto_defense_fired", "cw_end_snapshot_fired",
                  "cw_finish_by_3_state", "cw_finish_by_3_sent")


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def trash_dir(tag=None):
    from . import archive_store

    base = os.path.join(os.path.dirname(archive_store.ARCHIVE_DIR), "_trash")
    return os.path.join(base, _norm(tag)) if tag else base


def clan_files(tag):
    """{вид: шлях} — архівні файли клану."""
    from . import archive_store as a

    tag = _norm(tag)
    return {"weeks": a._path(tag), "decks": a._decks_path(tag), "own": a._own_path(tag),
            "matchups": a._match_path(tag), "rating": a._rating_path(tag)}


def _drop_caches(tag):
    from . import archive_store as a

    for cache in (a._cache, a._decks_cache, a._own_cache, a._match_cache, a._rating_cache):
        cache.pop(tag, None)


def _keyed_sections():
    from .handlers_commands import CLAN_KEYED_SECTIONS

    return CLAN_KEYED_SECTIONS


def move_to_trash(db, tag, by=None, now=None):
    """
    Перенести клан у кошик. {players, events, misc} або None, якщо клану немає.

    Порядок: спершу записати й ПЕРЕЧИТАТИ файл кошика, лише потім прибрати з бази —
    не записався кошик, то й нічого не видаляємо.
    """
    from . import archive_store

    tag = _norm(tag)
    clans = db.get("clans") or {}
    if tag not in clans:
        return None
    now = int(now or time.time())
    players = {t: p for t, p in (db.get("players") or {}).items() if p and _norm(p.get("clan_tag")) == tag}
    events_all = archive_store.member_events()
    events = [e for e in events_all if _norm(e.get("clan_tag")) == tag]
    sections = {s: db[s][tag] for s in _keyed_sections() if isinstance(db.get(s), dict) and tag in db[s]}
    fired = {s: {k: v for k, v in (db.get(s) or {}).items() if str(k).split("|")[0].upper() == tag}
             for s in FIRED_SECTIONS if isinstance(db.get(s), dict)}
    record = {
        "tag": tag, "ts": now, "by": by,
        "conf": clans[tag],
        "bot_instances": {cid: t for cid, t in (db.get("bot_instances") or {}).items() if _norm(t) == tag},
        "defense_text": (db.get("defense_text_by_clan") or {}).get(tag),
        "players": players, "events": events, "sections": sections, "fired": fired,
    }
    folder = trash_dir(tag)
    if os.path.isdir(folder):
        shutil.rmtree(folder, ignore_errors=True)  # старий кошик того ж тегу — новий важливіший
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "clan.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".tmp", path)
    with open(path, encoding="utf-8") as f:
        if json.load(f).get("tag") != tag:
            raise RuntimeError("кошик не перечитався — клан не видаляю")

    moved = 0
    for kind, src in clan_files(tag).items():
        if os.path.isfile(src):
            shutil.move(src, os.path.join(folder, kind + ".json"))
            moved += 1
    _drop_caches(tag)

    clans.pop(tag, None)
    for cid in record["bot_instances"]:
        (db.get("bot_instances") or {}).pop(cid, None)
    (db.get("defense_text_by_clan") or {}).pop(tag, None)
    for t in players:
        db["players"].pop(t, None)
    if events:
        archive_store.save_member_events([e for e in events_all if _norm(e.get("clan_tag")) != tag])
    for s in sections:
        db[s].pop(tag, None)
    for s, keys in fired.items():
        for k in keys:
            db[s].pop(k, None)
    db.setdefault(KEY, {})[tag] = {"name": record["conf"].get("name") or tag, "ts": now, "by": by,
                                   "players": len(players)}
    stats = {"players": len(players), "events": len(events),
             "misc": moved + len(sections) + sum(len(v) for v in fired.values())}
    logger.warning("clan_trash: #%s у кошику — гравців %s, подій %s, службових %s", tag, stats["players"],
                   stats["events"], stats["misc"])
    return stats


def restore(db, tag):
    """(ok, опис). Повертає клан із кошика; чати, які вже зайняв інший клан, не відбирає."""
    from . import archive_store

    tag = _norm(tag)
    if tag not in (db.get(KEY) or {}):
        return False, "клану немає в кошику"
    if tag in (db.get("clans") or {}):
        return False, "клан уже підключено заново — спершу видали новий запис"
    folder = trash_dir(tag)
    try:
        with open(os.path.join(folder, "clan.json"), encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError) as e:
        return False, f"файл кошика не читається: {e}"

    db.setdefault("clans", {})[tag] = rec["conf"]
    inst = db.setdefault("bot_instances", {})
    skipped = []
    for cid, t in (rec.get("bot_instances") or {}).items():
        if cid in inst and _norm(inst[cid]) != tag:
            skipped.append(cid)
            continue
        inst[cid] = t
    if rec.get("defense_text") is not None:
        db.setdefault("defense_text_by_clan", {})[tag] = rec["defense_text"]
    players = db.setdefault("players", {})
    back = 0
    for t, p in (rec.get("players") or {}).items():
        if t not in players:  # гравець устиг перейти в інший клан бота — його свіжий запис головніший
            players[t] = p
            back += 1
    for s, v in (rec.get("sections") or {}).items():
        db.setdefault(s, {}).setdefault(tag, v)
    for s, keys in (rec.get("fired") or {}).items():
        for k, v in keys.items():
            db.setdefault(s, {}).setdefault(k, v)
    if rec.get("events"):
        events = archive_store.member_events() + rec["events"]
        events.sort(key=lambda e: e.get("ts") or 0)
        archive_store.save_member_events(events)
    for kind, dst in clan_files(tag).items():
        src = os.path.join(folder, kind + ".json")
        if os.path.isfile(src) and not os.path.isfile(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(src, dst)
    _drop_caches(tag)
    db[KEY].pop(tag, None)
    shutil.rmtree(folder, ignore_errors=True)
    logger.warning("clan_trash: #%s повернуто — гравців %s, чатів пропущено %s", tag, back, len(skipped))
    note = f"гравців {back}" + (f", чатів уже зайнятих іншим кланом: {len(skipped)}" if skipped else "")
    return True, note


def list_trash(db, now=None):
    now = now or time.time()
    out = []
    for tag, rec in (db.get(KEY) or {}).items():
        left = KEEP_DAYS - int((now - (rec.get("ts") or 0)) // 86400)
        out.append({"tag": tag, "name": rec.get("name") or tag, "ts": rec.get("ts"),
                    "players": rec.get("players") or 0, "days_left": max(0, left)})
    return sorted(out, key=lambda r: -(r["ts"] or 0))


def purge_expired(db, now=None):
    """Прибрати з кошика те, що лежить довше за KEEP_DAYS. Повертає скільки прибрано."""
    now = now or time.time()
    store = db.get(KEY) or {}
    gone = [t for t, r in store.items() if now - (r.get("ts") or 0) > KEEP_DAYS * 86400]
    for tag in gone:
        shutil.rmtree(trash_dir(tag), ignore_errors=True)
        store.pop(tag, None)
        logger.warning("clan_trash: #%s прибрано з кошика назавжди", tag)
    return len(gone)
