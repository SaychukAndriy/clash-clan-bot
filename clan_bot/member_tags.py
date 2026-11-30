"""
Підпис (тег) учасника в чаті клану = нік у грі, ставить бот (Bot API 9.5, `setChatMemberTag`; 02.10.2026).

Доти соруки ставили підписи руками — у Family Ukraine на 02.10 так підписано 38 із 39 звичайних учасників,
ніки почищені від емодзі й значків («❤️☢️Sergo☢️❤️» → «Sergo»). Погоджено з користувачем (варіант 2 + уточнення):
- підпису немає або його ставив бот — бот ставить/оновлює нік;
- підпис ручний — не чіпаємо… доки гравець не ЗМІНИТЬ нік у грі: тоді оновлюємо навіть ручний (нік, що був
  на момент першого огляду, запам'ятовуємо);
- відв'язали чи вийшов із клану — прибираємо, але лише підпис, поставлений ботом;
- адмінам групи підпис цим методом не ставиться (у них «титул адміна») — пропускаємо;
- у чаті, де в бота немає права «Керувати тегами», нічого не робимо.

Запитів до Telegram мало: стан `db["member_tags"][чат][uid] = {"nick", "bot"}` — якщо нік той самий, що й при
останньому огляді, бот нікого не питає. Новий гравець чи новий нік — один getChatMember і один setChatMemberTag.
"""
import time
import unicodedata

from .logging_config import module_logger  # noqa: E402

STORE = "member_tags"
MAX_LEN = 16                 # точної межі в документації не знайшли; довше — пробуємо обрізаним
RIGHTS_TTL = 3600
NO_RIGHTS = "no_rights"
_rights = {}                 # чат → (до коли вірити, чи можна ставити теги)


def clean(nick):
    """Нік для підпису: без емодзі й значків (як ставили соруки), пробіли стиснуті, ≤ MAX_LEN."""
    out = "".join(ch for ch in unicodedata.normalize("NFC", str(nick or ""))
                  if unicodedata.category(ch)[0] in ("L", "N", "P", "Z") and unicodedata.category(ch) != "Zl")
    out = " ".join(out.split()).strip(" _-.")
    return out[:MAX_LEN].strip()


def _call(api, method, **params):
    return api(method, params)


def can_tag(api, chat_id, bot_id, now=None):
    """Чи має бот у чаті право «Керувати тегами». Пам'ятаємо годину: права міняють рідко."""
    now = now or time.time()
    hit = _rights.get(str(chat_id))
    if hit and hit[0] > now:
        return hit[1]
    try:
        r = _call(api, "getChatMember", chat_id=chat_id, user_id=bot_id) or {}
        ok = r.get("status") == "administrator" and bool(r.get("can_manage_tags"))
    except Exception:  # noqa: BLE001 — бота немає в чаті чи Telegram мовчить
        ok = False
    _rights[str(chat_id)] = (now + RIGHTS_TTL, ok)
    return ok


def _set(api, chat_id, uid, tag):
    """Поставити підпис; Telegram відмовив (задовгий/недозволений) — ще раз коротшим. Повертає поставлене або None."""
    for cand in dict.fromkeys([tag, tag[:12].strip()]):
        if cand is None:
            continue
        try:
            _call(api, "setChatMemberTag", chat_id=chat_id, user_id=uid, tag=cand)
            return cand
        except Exception:  # noqa: BLE001
            continue
    return None


def reconcile(db, api, chat_id, bot_id, wanted, log=None, report=None):
    """
    Звести підписи чату до бажаних. `wanted` — {uid: нік у грі} прив'язаних гравців цього клану.
    Повертає кількість змін (поставлено/оновлено/прибрано). Нічого не робить без права «Керувати тегами».
    `report` (словник) — що сталося з кожним, кого цей прохід справді розглядав: uid → ("set"|"same"|
    "manual"|"admin"|"absent"|"failed", підпис, …); поставлено — ("set", підпис, нік, що було); прибрано
    при відв'язці/виході — ("removed", підпис, нік); без права — report[NO_RIGHTS] = True.
    """
    if report is None:
        report = {}
    if not can_tag(api, chat_id, bot_id):
        report[NO_RIGHTS] = True
        return 0
    state = db.setdefault(STORE, {}).setdefault(str(chat_id), {})
    changes = 0
    for uid, w in wanted.items():
        # Значення — нік (старий формат) або {"nick", "acc": тег акаунта, "here": теги людини в клані,
        # "names": {тег: нік} усіх її акаунтів} — щоб відрізнити ЗМІНУ НІКУ від ІНШОГО АКАУНТА.
        w = w if isinstance(w, dict) else {"nick": w}
        nick, acc = w.get("nick"), w.get("acc")
        key = str(uid)
        want = clean(nick)
        if not want:
            continue
        rec = state.get(key)
        if rec and rec.get("nick") == nick and (not acc or rec.get("acc") in (None, acc)):
            if acc and not rec.get("acc"):
                rec["acc"] = acc                   # дописали, за яким акаунтом стежимо (без запиту)
            continue                               # нік не мінявся — нікого не питаємо
        try:
            m = _call(api, "getChatMember", chat_id=chat_id, user_id=uid) or {}
        except Exception:  # noqa: BLE001
            continue
        status = m.get("status")
        if status not in ("member", "restricted"):
            state[key] = {"nick": nick, "acc": acc, "bot": None}   # адмін/не в чаті — лише запам'ятати
            report[int(uid)] = ("admin" if status in ("administrator", "creator") else "absent", "")
            continue
        current = str(m.get("tag") or "")
        ours = bool(rec) and rec.get("bot") and current == rec.get("bot")
        # Хто був «попереднім» акаунтом: записаний тег, а для старих записів (без тегу) — акаунт із тим ніком.
        prev_acc = (rec or {}).get("acc") or next(
            (t for t, n in (w.get("names") or {}).items() if rec and n == rec.get("nick")), None)
        same_account = bool(rec) and (prev_acc == acc if (acc and prev_acc) else True)
        renamed = same_account and bool(rec) and rec.get("nick") != nick
        # Інший акаунт тієї ж людини (02.10.2026, KARAYA/танкист): ручний підпис не чіпаємо НІКОЛИ; свій —
        # лише коли попереднього акаунта в клані вже немає (інакше підпис скакав би між двійниками).
        prev_left = bool(prev_acc) and prev_acc not in (w.get("here") or ())
        may_change = (not current) or renamed or (ours and (same_account or prev_left))
        if current and current != want and not may_change:
            state[key] = {"nick": nick, "acc": acc, "bot": rec.get("bot") if ours else None}
            report[int(uid)] = ("manual", current)
            continue
        if current == want:
            # Збігся з ніком сам (сорук поставив) — не наш: при відв'язці такий не прибираємо.
            state[key] = {"nick": nick, "acc": acc, "bot": want if ours else None}
            report[int(uid)] = ("same", want)
            continue
        put = _set(api, chat_id, uid, want)
        state[key] = {"nick": nick, "acc": acc, "bot": put}
        report[int(uid)] = ("set", put, nick, current) if put else ("failed", current)
        if put:
            changes += 1
            if log:
                log(f"member_tags: {chat_id} {uid} «{current}» → «{put}»")
    # Відв'язали чи вийшов із клану: прибрати лише свій підпис.
    for key in [k for k in state if int(k) not in {int(u) for u in wanted}]:
        rec = state.pop(key)
        if not rec.get("bot"):
            continue
        try:
            m = _call(api, "getChatMember", chat_id=chat_id, user_id=int(key)) or {}
            if m.get("status") in ("member", "restricted") and str(m.get("tag") or "") == rec["bot"]:
                _call(api, "setChatMemberTag", chat_id=chat_id, user_id=int(key), tag="")
                changes += 1
                report[int(key)] = ("removed", rec["bot"], rec.get("nick"))
                if log:
                    log(f"member_tags: {chat_id} {key} підпис «{rec['bot']}» прибрано")
        except Exception:  # noqa: BLE001
            continue
    return changes


def tag_from_tag_post(db, api, chat_id, bot_id, user_id, nick, acc):
    """
    Приймальня (05.10.2026): людина сама кинула свій ігровий тег — мовчки ставимо їй підпис = нік із гри.
    Лише якщо підпису немає або його ставив бот (той самий запис); ручний не чіпаємо, адмінів пропускаємо,
    без права «Керувати тегами» — нічого. Повертає поставлене або None.
    """
    want = clean(nick)
    if not want or not can_tag(api, chat_id, bot_id):
        return None
    state = db.setdefault(STORE, {}).setdefault(str(chat_id), {})
    rec = state.get(str(user_id)) or {}
    try:
        m = _call(api, "getChatMember", chat_id=chat_id, user_id=user_id) or {}
    except Exception:  # noqa: BLE001
        return None
    if m.get("status") not in ("member", "restricted"):
        return None
    current = str(m.get("tag") or "")
    ours = bool(rec.get("bot")) and current == rec.get("bot")
    if (current and not ours) or current == want:
        return None
    put = _set(api, chat_id, user_id, want)
    if put:
        state[str(user_id)] = {"nick": nick, "acc": acc, "bot": put}
    return put


def reception_tag(message, nick, acc):
    """Обгортка для маршрутизатора: та сама точка запитів, що й у sync_clan. True — підпис поставлено."""
    from telebot import apihelper

    from .config_runtime import bot
    from .templates_db import db, save_db

    if "id" not in _bot_id:
        _bot_id["id"] = bot.get_me().id
    api = lambda method, params: apihelper._make_request(bot.token, method, params=params, method="post")  # noqa: E731
    put = tag_from_tag_post(db, api, message.chat.id, _bot_id["id"], message.from_user.id, nick, acc)
    if put:
        save_db(db)
        module_logger(__name__).info("member_tags: приймальня %s %s → «%s»", message.chat.id,
                                     message.from_user.id, put)
    return bool(put)


def wanted_for_clan(db, clan_tag):
    """
    {uid: нік} прив'язаних гравців, які зараз у клані. Два акаунти в одному клані — нік НАЙСИЛЬНІШОГО:
    більший рівень колекції, далі кубки (рішення користувача 02.10.2026; доти — перший за тегом, тобто
    випадковий). Обидва акаунти сорук бачить через reply + /me.
    """
    norm = str(clan_tag or "").upper().lstrip("#")
    best, here, names = {}, {}, {}
    for tag in sorted(db.get("players") or {}):
        p = db["players"][tag] or {}
        uid = p.get("telegram_user_id")
        if not uid:
            continue
        if p.get("name"):
            names.setdefault(int(uid), {})[tag] = p["name"]
        if not p.get("in_clan") or str(p.get("clan_tag") or "").upper().lstrip("#") != norm or not p.get("name"):
            continue
        here.setdefault(int(uid), set()).add(tag)
        rank = (int(p.get("collection_level") or 0), int(p.get("trophies") or 0))
        if int(uid) not in best or rank > best[int(uid)][0]:
            best[int(uid)] = (rank, p["name"], tag)
    return {uid: {"nick": name, "acc": tag, "here": here.get(uid, set()), "names": names.get(uid, {})}
            for uid, (_rank, name, tag) in best.items()}


_bot_id = {}


def sync_clan(conf, report=None):
    """Крок синхронізації клану (бот, раз на прохід): звести підписи в основному чаті клану."""
    chat = conf.get("main_chat_id")
    if not chat or conf.get("paused"):
        return 0
    from telebot import apihelper

    from .config_runtime import bot
    from .logging_config import module_logger
    from .templates_db import db, save_db

    if "id" not in _bot_id:
        _bot_id["id"] = bot.get_me().id
    api = lambda method, params: apihelper._make_request(bot.token, method, params=params, method="post")  # noqa: E731
    log = module_logger(__name__).info
    before = repr((db.get(STORE) or {}).get(str(chat)))
    n = reconcile(db, api, chat, _bot_id["id"], wanted_for_clan(db, conf.get("tag")), log=log, report=report)
    if repr((db.get(STORE) or {}).get(str(chat))) != before:
        save_db(db)                                  # лише коли стан змінився — не на кожному проході
    return n
