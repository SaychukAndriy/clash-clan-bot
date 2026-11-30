"""
Підключення клану до бота — логіка без кнопок і текстів (їх малює `connect_wizard`).

Погоджено 15.09.2026 (варіанти А + В). Два шляхи, одні правила:

- **майстер у приваті** (основний): людина обирає групу кнопкою Telegram
  «обрати чат» — Telegram сам показує лише групи, де вона адмін, і сам додає
  туди бота адміністратором. Далі тег клану з підтвердженням емблемою;
- **тег у групі** (старий, для тих, хто звик): працює, але лише для
  адміністратора цієї групи в Telegram.

Правила, заради яких модуль і з'явився:

1. **Підключає лише адмін групи в Telegram.** Доти будь-який учасник, що
   написав тег у групі без клану, прив'язував клан.
2. **Ніхто не стає глобальним супер-адміном.** Доти автор тега потрапляв у
   `db["super_admins"]` — роль, що діє в УСІХ чатах бота (так набралось 13
   людей, 5 із них не власники жодного чату). Тепер той, хто підключив, —
   власник саме цього чату (`chat_admins[chat]["owner"]`), і все.
3. **Бот перевіряє свої права.** Без адміна він не бачить звичайних
   повідомлень і не може тегати — і мовчить, тож людина думає, що бот зламаний.
4. **Соруки — з адмінів групи.** Хто адмін чату клану в Telegram, отримує роль
   `admin` у боті для цього чату (без `/addadmin` для кожного). Боти й ті, хто
   вже має роль, не чіпаються.
5. Клан, уже прив'язаний до ІНШОГО чату, не перехоплюється — як і доти.
"""
import time

from .logging_config import module_logger

logger = module_logger(__name__)

TG_ADMIN = ("creator", "administrator")
START_PREFIX = "connect"
FLOW = "connect_flow"
FLOW_TTL_SEC = 24 * 3600
REQ_MAIN, REQ_STAFF = 1, 2
# Права, без яких бот у групі наполовину сліпий: видаляти службові повідомлення
# й закріплювати оголошення. «Керувати чатом» у Telegram є в кожного адміна.
BOT_RIGHTS = ("can_manage_chat", "can_delete_messages", "can_pin_messages")


# --- id чату в посиланні ------------------------------------------------------

def encode_chat(chat_id):
    text = str(chat_id).strip()
    return ("cn" + text[1:]) if text.startswith("-") else ("c" + text)


def decode_chat(raw):
    raw = str(raw or "")
    try:
        if raw.startswith("cn"):
            return -int(raw[2:])
        if raw.startswith("c"):
            return int(raw[1:])
    except ValueError:
        return None
    return None


def start_payload(chat_id=None):
    """`connect` або `connect_cn100…` — Telegram пускає в /start лише [A-Za-z0-9_-]."""
    return START_PREFIX + ("_" + encode_chat(chat_id) if chat_id else "")


def parse_start_payload(payload):
    """(це підключення?, chat_id або None)."""
    payload = str(payload or "")
    if payload == START_PREFIX:
        return True, None
    if payload.startswith(START_PREFIX + "_"):
        return True, decode_chat(payload[len(START_PREFIX) + 1:])
    return False, None


# --- права в Telegram ------------------------------------------------------------

def _status(member):
    return str(getattr(member, "status", "") or "")


def is_tg_admin(bot, chat_id, user_id):
    """Чи адмін людина в цій групі саме в Telegram (а не в ролях бота)."""
    try:
        return _status(bot.get_chat_member(chat_id, user_id)) in TG_ADMIN
    except Exception as e:  # noqa: BLE001 — не змогли спитати = не підтвердили
        logger.debug("connect: get_chat_member %s/%s: %s", chat_id, user_id, e)
        return False


GET_CHAT_TRIES = 4
GET_CHAT_PAUSE_SEC = 1.5


def _migrated_to(err):
    """id супергрупи, якщо Telegram каже «group chat was upgraded to a supergroup chat»."""
    params = (getattr(err, "result_json", None) or {}).get("parameters") or {}
    try:
        return int(params["migrate_to_chat_id"]) if params.get("migrate_to_chat_id") else None
    except (TypeError, ValueError):
        return None


def chat_check(bot, chat_id, user_id, bot_id):
    """
    Стан групи для підключення.

    {"ok", "chat_id", "title", "user_admin", "bot_member", "bot_admin", "bot_missing": [права], "error"}

    `chat_id` у відповіді може відрізнятись від переданого: звичайна група, якій дали
    адміна, стає супергрупою з НОВИМ id, а кнопка «обрати чат» віддає старий.
    Не знайшли чат — пробуємо ще кілька разів: коли групу створюють просто з кнопки
    «обрати чат», Telegram присилає вибір раніше, ніж бот устигає стати учасником
    (15.09.2026 — «Не бачу цей чат» на щойно створеній групі, де бот уже адмін).
    """
    out = {"ok": False, "chat_id": chat_id, "title": "", "user_admin": False, "bot_member": False,
           "bot_admin": False, "bot_missing": [], "error": None}
    chat = None
    for attempt in range(GET_CHAT_TRIES):
        try:
            chat = bot.get_chat(chat_id)
            break
        except Exception as e:  # noqa: BLE001
            new_id = _migrated_to(e)
            if new_id:
                logger.info("connect: група %s стала супергрупою %s", chat_id, new_id)
                chat_id = out["chat_id"] = new_id
                continue
            logger.warning("connect: get_chat %s (спроба %s): %s", chat_id, attempt + 1, e)
            if attempt + 1 < GET_CHAT_TRIES:
                time.sleep(GET_CHAT_PAUSE_SEC)
    if chat is None:
        out["error"] = "no_chat"
        return out
    out["title"] = getattr(chat, "title", "") or str(chat_id)
    if getattr(chat, "type", "") not in ("group", "supergroup"):
        out["error"] = "not_group"
        return out
    out["user_admin"] = is_tg_admin(bot, chat_id, user_id)
    try:
        me = bot.get_chat_member(chat_id, bot_id)
        st = _status(me)
        out["bot_member"] = st in TG_ADMIN or st == "member" or st == "restricted"
        out["bot_admin"] = st in TG_ADMIN
        if out["bot_admin"] and st != "creator":
            out["bot_missing"] = [r for r in BOT_RIGHTS if not getattr(me, r, False)]
    except Exception as e:  # noqa: BLE001
        logger.debug("connect: бот у %s: %s", chat_id, e)
    out["ok"] = out["user_admin"] and out["bot_admin"]
    return out


# --- база -----------------------------------------------------------------------

def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def bound_elsewhere(db, tag, chat_id):
    """Чати, де цей клан уже підключений (крім цього)."""
    tag = _norm(tag)
    return [cid for cid, t in (db.get("bot_instances") or {}).items()
            if _norm(t) == tag and str(cid) != str(chat_id)]


def clan_of_chat(db, chat_id):
    return _norm((db.get("bot_instances") or {}).get(str(chat_id))) or None


def grant(db, chat_id, user_id, role):
    """Роль у ролях бота для чату. True — якщо справді додали."""
    roles = db.setdefault("chat_admins", {}).setdefault(
        str(chat_id), {"owner": [], "super": [], "admin": []})
    for r in ("owner", "super", "admin"):
        roles.setdefault(r, [])
    uid = int(user_id)
    if any(uid in roles[r] for r in ("owner", "super", "admin")):
        # Хто вже має роль — не понижуємо; власника підключення підвищуємо.
        if role == "owner" and uid not in roles["owner"]:
            for r in ("super", "admin"):
                if uid in roles[r]:
                    roles[r].remove(uid)
            roles["owner"].append(uid)
            return True
        return False
    roles[role].append(uid)
    return True


def attach(db, chat_id, tag, info, lang, user_id, now=None, min_cw=None):
    """
    Прив'язати клан до групи й повернути конфіг.

    Те саме, що робив старий шлях «тег у групі», мінус глобальний супер-адмін.
    """
    tag = _norm(tag)
    now = int(now or time.time())
    clans = db.setdefault("clans", {})
    existing = clans.get(tag) or {}
    conf = dict(existing)
    conf.update({
        "tag": tag,
        "name": (info or {}).get("name") or existing.get("name") or f"#{tag}",
        "main_chat_id": chat_id,
        "log_chat_id": existing.get("log_chat_id") or chat_id,
        # Приймальні за замовчуванням немає (17.09.2026): доти нею ставав основний чат, і бот
        # вітав там кожного новачка й відповідав профілем на кожен #тег в обговоренні.
        "reception_chat_id": existing.get("reception_chat_id"),
        "language": lang if lang in ("uk", "en") else (existing.get("language") or "uk"),
        "auto_check_enabled": existing.get("auto_check_enabled", True),
        "auto_defense_enabled": existing.get("auto_defense_enabled", True),
        # Щойно підключений склад — не «50 новачків»: вітання приглушуємо на 6 хв.
        "welcome_suppressed_until": now + 360,
    })
    # Коли й ким підключено — для сповіщення власнику й Панелі власника.
    # Перепідключення наявного клану дату першого підключення не зсуває.
    conf.setdefault("connected_ts", now)
    conf["connected_by"] = int(user_id)
    if min_cw is not None and "min_cw" not in existing:
        conf["min_cw"] = min_cw
    clans[tag] = conf
    db.setdefault("bot_instances", {})[str(chat_id)] = tag
    (db.get("onboarding") or {}).pop(str(chat_id), None)
    grant(db, chat_id, user_id, "owner")
    return conf


def set_staff_chat(db, tag, chat_id, user_id):
    tag = _norm(tag)
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return None
    conf["log_chat_id"] = chat_id
    db.setdefault("bot_instances", {})[str(chat_id)] = tag
    grant(db, chat_id, user_id, "owner")
    return conf


CHAT_ROLE_KEYS = {"staff": "log_chat_id", "reception": "reception_chat_id"}


def assign_chat(db, tag, role, chat_id, user_id):
    """
    Призначити клану чат соруків чи приймальню ПІСЛЯ підключення. (ok, конфіг або причина).

    Причини: no_clan, bad_role, main (це основний чат), other_clan (чат іншого клану).
    Старий чат цієї ролі відв'язуємо від клану, якщо він більше ні для чого не служить —
    інакше бот і далі вважав би його чатом клану. Основний чат не чіпаємо ніколи.
    Роль у боті отримує лише той, хто призначає чат соруків: адміни приймальні — не соруки.
    """
    tag = _norm(tag)
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return False, "no_clan"
    key = CHAT_ROLE_KEYS.get(role)
    if not key:
        return False, "bad_role"
    if str(chat_id) == str(conf.get("main_chat_id")):
        return False, "main"
    other = clan_of_chat(db, chat_id)
    if other and other != tag:
        return False, "other_clan"
    old = conf.get(key)
    conf[key] = chat_id
    inst = db.setdefault("bot_instances", {})
    inst[str(chat_id)] = tag
    if old and str(old) != str(chat_id):
        used = {str(conf.get(k)) for k in ("main_chat_id", "log_chat_id", "reception_chat_id")}
        if str(old) not in used and _norm(inst.get(str(old))) == tag:
            inst.pop(str(old), None)
    if role == "staff":
        grant(db, chat_id, user_id, "owner")
    return True, conf


def assign_main(db, tag, chat_id):
    """
    Змінити ОСНОВНИЙ чат клану з Налаштувань (23.11.2026). (ok, конфіг або причина, старий основний).

    Причини: no_clan, same (це вже основний), other_clan. Якщо новий чат досі був чатом соруків чи
    приймальнею — ту роль знімаємо: один чат — одна роль. Старий основний НЕ відв'язуємо від клану:
    у ньому лежать ролі соруків, і застосунок, відкритий звідти, мусить працювати далі.
    """
    tag = _norm(tag)
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return False, "no_clan", None
    old = conf.get("main_chat_id")
    if str(chat_id) == str(old):
        return False, "same", old
    other = clan_of_chat(db, chat_id)
    if other and other != tag:
        return False, "other_clan", old
    for key in ("log_chat_id", "reception_chat_id"):
        if str(conf.get(key)) == str(chat_id):
            conf[key] = None
    conf["main_chat_id"] = chat_id
    db.setdefault("bot_instances", {})[str(chat_id)] = tag
    return True, conf, old


def clear_chat(db, tag, role):
    """
    Прибрати чат соруків чи приймальню (кнопка «Прибрати», 23.11.2026). (ok, старий чат або причина).

    Чат лишається прив'язаним до клану (ролі соруків у ньому не губляться) — просто бот перестає
    слати туди своє: службові звіти йдуть у основний чат, приймальні немає.
    """
    tag = _norm(tag)
    conf = (db.get("clans") or {}).get(tag)
    if not conf:
        return False, "no_clan"
    key = CHAT_ROLE_KEYS.get(role)
    if not key:
        return False, "bad_role"
    old = conf.get(key)
    if not old:
        return False, "empty"
    conf[key] = None
    return True, old


# Імпорту адмінів групи в Telegram більше НЕМАЄ (власник, 24.11.2026): права в боті — лише ті, що видані
# в боті (/addsuper, /addadmin, «👥 Соруки клану»). Імпорт дав 40 і 48 «адмінів» у двох групах, де адміни
# Telegram майже всі учасники. Права отримує лише той, хто підключав (owner).


# --- стан майстра ------------------------------------------------------------------

def flow_get(db, uid, now=None):
    rec = (db.get(FLOW) or {}).get(str(uid))
    if not rec or (now or time.time()) - rec.get("ts", 0) > FLOW_TTL_SEC:
        return None
    return rec


def flow_set(db, uid, now=None, **fields):
    store = db.setdefault(FLOW, {})
    cutoff = (now or time.time()) - FLOW_TTL_SEC
    for k in [k for k, v in store.items() if v.get("ts", 0) < cutoff]:
        store.pop(k, None)
    rec = dict(store.get(str(uid)) or {})
    rec.update(fields)
    rec["ts"] = int(now or time.time())
    store[str(uid)] = rec
    return rec


def flow_clear(db, uid):
    (db.get(FLOW) or {}).pop(str(uid), None)


# Кроки, на яких клан ЩЕ не підключено. Крок "staff" (вибір чату соруків) і "done" означають, що
# підключення вже відбулось, і чіпати такий майстер не можна — він саме доходить до кінця.
PENDING_FLOW_STEPS = ("chat", "tag", "confirm")


def drop_pending_flows(db, chat_id, now=None):
    """
    Прибрати недороблені приватні майстри, які вели в ЦЕЙ чат. Віддає [(uid, крок), …].

    Шляхів підключення два (приват і група), і вони не знали один про одного: 26.09.2026 клан
    підключили в групі, а приватний майстер тієї ж людини так і лишився висіти на «надішли тег».
    Він уже нічого не зробить (на підтвердженні спрацює `bound_elsewhere`), зате через добу власнику
    пішло б «почали й зупинились» — про підключення, яке насправді відбулось.
    """
    store = db.get(FLOW) or {}
    dropped = []
    for uid, rec in list(store.items()):
        if str(rec.get("chat")) != str(chat_id) or rec.get("step") not in PENDING_FLOW_STEPS:
            continue
        dropped.append((int(uid), rec.get("step")))
        store.pop(uid, None)
    return dropped


def parse_tag(text):
    """Тег із будь-якого вводу: «#qu9ucu28», «QU9UCU28», посилання з гри. None — не схоже."""
    import re

    text = str(text or "").upper()
    # Посилання-запрошення з гри: …/invite/clan/en?tag=QU9UCU28&token=…
    m = re.search(r"TAG=%23?#?([0289PYLQGRJCUV]{3,12})\b", text)
    if not m:
        # У тегах гри лише ці 14 символів — тож «CLAN» чи «HTTPS» тегом не стануть.
        m = re.search(r"(?:^|[^0-9A-Z])#?([0289PYLQGRJCUV]{3,12})(?![0-9A-Z])", text)
    return m.group(1) if m else None
