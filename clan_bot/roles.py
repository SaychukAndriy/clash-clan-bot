"""
Права на рівні КЛАНУ (16.09.2026).

Ролі зберігаються як і доти — по чатах (`db["chat_admins"][chat] = {owner, super, admin}`),
але діють на весь клан: роль у будь-якому чаті клану (основний, соруків, приймальня, інші
прив'язані) працює в усіх його чатах. Доти роль в основному чаті не давала нічого в чаті
соруків того ж клану, а «виправляли» це глобальними списками `admins` / `super_admins`,
які діяли в УСІХ чатах бота — зокрема в чужих кланах, що підключаються самі.

Глобальних списків більше немає (міграція v6→v7 зберегла їх у `legacy_global_admins`).

Спільний чат (одна приймальня на кілька кланів) ролей НЕ передає ні в який бік: інакше
роль у приймальні відкривала б усі клани, що її ділять. Там діють лише ролі самого чату.

Анонімний адмін групи пише від імені GroupAnonymousBot. Так писати може лише справжній
адмін саме цієї групи, тож у тому чаті, де він пише, він — супер-адмін (як і доти), але
не деінде.
"""
ROLE_KEYS = ("owner", "super", "admin")
CHAT_FIELDS = ("main_chat_id", "log_chat_id", "reception_chat_id")


def _co_owner(uid):
    from .config_runtime import is_bot_owner

    return is_bot_owner(uid)


def _s(cid):
    return str(cid).strip()


def _clans_of_chat(db, chat_id):
    """Теги кланів, до яких чат має стосунок (через поля конфігу або прив'язку)."""
    c = _s(chat_id)
    tags = set()
    for tag, conf in (db.get("clans") or {}).items():
        if any(_s(conf.get(k)) == c for k in CHAT_FIELDS if conf.get(k)):
            tags.add(str(tag).upper())
    bound = (db.get("bot_instances") or {}).get(c)
    if bound:
        tags.add(str(bound).lstrip("#").upper())
    return tags


def clan_chats(db, chat_id):
    """Чати, чиї ролі діють у `chat_id`: свій клан без спільних чатів, або лише сам чат."""
    c = _s(chat_id)
    tags = _clans_of_chat(db, c)
    if len(tags) != 1:
        return [c]
    tag = next(iter(tags))
    conf = (db.get("clans") or {}).get(tag) or {}
    chats = {_s(conf.get(k)) for k in CHAT_FIELDS if conf.get(k)}
    chats |= {_s(cid) for cid, t in (db.get("bot_instances") or {}).items()
              if str(t).lstrip("#").upper() == tag}
    out = {x for x in chats if _clans_of_chat(db, x) == {tag}}
    out.add(c)
    return sorted(out)


def effective_roles(db, chat_id):
    """{роль: множина uid} — з усіх чатів клану."""
    admins = db.get("chat_admins") or {}
    out = {r: set() for r in ROLE_KEYS}
    for cid in clan_chats(db, chat_id):
        roles = admins.get(cid) or {}
        for r in ROLE_KEYS:
            for uid in roles.get(r) or []:
                try:
                    out[r].add(int(uid))
                except (TypeError, ValueError):
                    continue
    return out


def has_role(db, user_id, chat_id, roles=ROLE_KEYS):
    if not chat_id:
        return False
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    eff = effective_roles(db, chat_id)
    return any(uid in eff[r] for r in roles)


def migrate_v7(data, now=None):
    """Глобальні списки → архів `legacy_global_admins`, самі списки порожні."""
    import time

    admins = list(data.get("admins") or [])
    supers = list(data.get("super_admins") or [])
    if admins or supers:
        data.setdefault("legacy_global_admins", {"ts": int(now or time.time()), "admins": admins,
                                                 "super_admins": supers})
    data["admins"] = []
    data["super_admins"] = []
    return data


# --- «👥 Соруки клану»: список і зміни ---------------------------------------------------------------

RANK = {"owner": 3, "super": 2, "admin": 1}
BOT_OWNER_RANK = 4


def _label(db, chat_id, cid):
    """Роль чату в клані: main / staff / reception / other."""
    for tag in _clans_of_chat(db, chat_id):
        conf = (db.get("clans") or {}).get(tag) or {}
        for key, name in (("main_chat_id", "main"), ("log_chat_id", "staff"), ("reception_chat_id", "reception")):
            if conf.get(key) and _s(conf.get(key)) == _s(cid):
                return name
    return "other"


def clan_staff(db, chat_id, bot_owner_id):
    """
    [{uid, role, chats: [{chat_id, where, role}]}] — усі, хто має роль у чатах клану.
    `role` — найвища з ролей у чатах клану. Сортування: власники, супер, адміни.
    """
    admins = db.get("chat_admins") or {}
    people = {}
    for cid in clan_chats(db, chat_id):
        roles = admins.get(cid) or {}
        for r in ROLE_KEYS:
            for uid in roles.get(r) or []:
                try:
                    uid = int(uid)
                except (TypeError, ValueError):
                    continue
                p = people.setdefault(uid, {"uid": uid, "role": r, "chats": []})
                if RANK[r] > RANK[p["role"]]:
                    p["role"] = r
                p["chats"].append({"chat_id": cid, "where": _label(db, chat_id, cid), "role": r})
    out = list(people.values())
    for p in out:
        p["bot_owner"] = p["uid"] == int(bot_owner_id) or _co_owner(p["uid"])
    return sorted(out, key=lambda p: (-RANK[p["role"]], p["uid"]))


def actor_rank(db, actor, chat_id, bot_owner_id):
    if int(actor) == int(bot_owner_id) or _co_owner(actor):
        return BOT_OWNER_RANK
    eff = effective_roles(db, chat_id)
    return max([RANK[r] for r in ROLE_KEYS if int(actor) in eff[r]] or [0])


def can_manage_staff(db, actor, chat_id, bot_owner_id):
    """Бачити й міняти список можуть власник бота і власники клану."""
    return actor_rank(db, actor, chat_id, bot_owner_id) >= RANK["owner"]


def change_staff(db, actor, chat_id, target, action, role=None, bot_owner_id=0):
    """
    Змінити роль людини В УСЬОМУ клані. (ok, причина або список змінених чатів).

    action: "remove" — зняти з усіх чатів клану; "set" — поставити `role` (у головному чаті клану,
    з інших чатів клану прибрати, щоб роль була одна). Змінювати можна лише тих, чия роль
    НИЖЧА за твою, і ставити роль нижчу за твою; власник бота — будь-кого, крім себе.
    """
    try:
        actor, target = int(actor), int(target)
    except (TypeError, ValueError):
        return False, "невірний користувач"
    mine = actor_rank(db, actor, chat_id, bot_owner_id)
    if mine < RANK["owner"]:
        return False, "змінювати соруків можуть лише власник бота і власники клану"
    if target == int(bot_owner_id) or _co_owner(target):
        return False, "власника бота змінити не можна"
    if target == actor:
        return False, "свою роль змінити не можна"
    staff = {p["uid"]: p for p in clan_staff(db, chat_id, bot_owner_id)}
    cur = staff.get(target)
    if action not in ("remove", "set"):
        return False, "невідома дія"
    if action == "set" and role not in RANK:
        return False, "невідома роль"
    if cur and RANK[cur["role"]] >= mine:
        return False, "змінювати можна лише тих, чия роль нижча за твою"
    if action == "set" and RANK[role] >= mine:
        return False, "ставити можна лише роль, нижчу за твою"
    if action == "remove" and not cur:
        return False, "у цієї людини немає ролі в клані"

    admins = db.setdefault("chat_admins", {})
    changed = []
    for cid in clan_chats(db, chat_id):
        roles = admins.get(cid)
        if not roles:
            continue
        hit = False
        for r in ROLE_KEYS:
            lst = roles.get(r) or []
            if target in lst:
                roles[r] = [u for u in lst if u != target]
                hit = True
        if hit:
            changed.append(cid)
    if action == "set":
        main = _main_chat(db, chat_id)
        roles = admins.setdefault(main, {"owner": [], "super": [], "admin": []})
        roles.setdefault(role, [])
        roles[role].append(target)
        if main not in changed:
            changed.append(main)
    return True, changed


def _main_chat(db, chat_id):
    tags = _clans_of_chat(db, chat_id)
    if len(tags) == 1:
        conf = (db.get("clans") or {}).get(next(iter(tags))) or {}
        if conf.get("main_chat_id"):
            return _s(conf["main_chat_id"])
    return _s(chat_id)
