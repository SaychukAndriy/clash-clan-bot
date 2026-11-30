"""
Запрошення в альянс: єдине, що впускає в нього сторонній клан.

Свій клан власник додає сам — він і так має роль у його чаті. Чужий додати не
можна навіть за тегом: тег клану публічний, і згоду за керівника ніхто дати не
може. Тому запрошення — це не зручність, а межа: по один її бік згода є, по
інший немає.

Звідси всі правила:

- **одноразове.** Посилання летить у Telegram, а там усе пересилають.
  Багаторазове означало б, що в альянс заходить будь-хто, кому переслали, — і
  дізнався б про це власник з екрана;
- **сім днів.** Забуте посилання перестає бути ключем само собою;
- **відкликуване** — бо передумати можна раніше, ніж мине тиждень;
- **приймає лише той, у кого є роль у чаті клану**, і лише якщо цей клан ще ні
  в якому альянсі;
- **прийняття вмикає модуль «Альянс»** тому клану. Модуль тут і є згодою: доки
  він вимкнений, клан у спільних звітах і ротації не бере участі, тож
  приєднання без нього було б приєднанням на папері.

Код зберігаємо ЦІЛИМ і шукаємо за ним напряму: `db["alliance_invites"]` — це
словник код → запис, а не список усередині альянсу. Інакше кожен `/start` із
запрошенням перебирав би всі альянси, а перебір по чужих даних — саме те місце,
де колись протікали права.
"""

import secrets
import time

from .logging_config import module_logger
from .alliance import alliance_by_id, attach_clan
from .clan_api import normalize_tag
from .templates_db import db, save_db

logger = module_logger(__name__)

INVITE_TTL_SEC = 7 * 24 * 3600
# Скільки ключів від альянсу може гуляти одночасно. Стеля не від жадібності:
# двадцять невідкликаних запрошень означають, що власник давно втратив нитку.
MAX_ACTIVE_INVITES = 20

# Префікс у deep link. Telegram дозволяє в payload лише [A-Za-z0-9_-], і саме
# тому код робимо token_urlsafe — інші кодування довелось би ще й перекодовувати.
START_PREFIX = "ally_"
CODE_BYTES = 9


def new_code():
    return secrets.token_urlsafe(CODE_BYTES)


def store():
    s = db.get("alliance_invites")
    if not isinstance(s, dict):
        s = {}
        db["alliance_invites"] = s
    return s


def find(code):
    return store().get(str(code or ""))


def state(rec, now=None):
    """'ok' | 'used' | 'revoked' | 'expired' | 'gone' — одна відповідь на всі перевірки."""
    if not rec:
        return "gone"
    if rec.get("used_at"):
        return "used"
    if rec.get("revoked_at"):
        return "revoked"
    if float(rec.get("expires_at") or 0) <= (now or time.time()):
        return "expired"
    return "ok"


def active_for_alliance(alliance_id, now=None):
    """Живі запрошення цього альянсу — те, що показує застосунок."""
    now = now or time.time()
    out = []
    for code, rec in store().items():
        if str(rec.get("alliance_id")) != str(alliance_id):
            continue
        if state(rec, now) != "ok":
            continue
        out.append({
            "code": code,
            "created_at": rec.get("created_at"),
            "expires_at": rec.get("expires_at"),
            "created_by": rec.get("created_by"),
        })
    out.sort(key=lambda r: r.get("created_at") or 0, reverse=True)
    return out


def _forget_dead(now):
    """
    Прибирає протухлі й давно використані. Викликається при створенні — саме
    тоді список і росте, а окремий прибиральник заради цього не потрібен.
    """
    s = store()
    for code in list(s):
        rec = s[code]
        st = state(rec, now)
        if st == "ok":
            continue
        # Використане лишаємо на тиждень: по ньому видно, хто кого впустив.
        stamp = rec.get("used_at") or rec.get("revoked_at") or rec.get("expires_at") or 0
        if now - float(stamp) > INVITE_TTL_SEC:
            s.pop(code, None)


def create(alliance_id, code, created_by, now=None):
    """
    Записати запрошення. (ok, помилка).

    Код придумує застосунок і надсилає готовим — тільки так посилання
    з'являється на екрані одразу, а не через дві секунди, коли бот розбере
    чергу. Але остаточне слово однаково тут: перевіряємо і альянс, і права, і
    що код не збігся з чужим.
    """
    now = now or time.time()
    aid = str(alliance_id or "")
    rec = alliance_by_id(aid)
    if not rec:
        return False, "альянсу не знайдено"
    if not _is_owner(created_by, rec):
        return False, "запрошувати може лише власник альянсу"

    code = str(code or "").strip()
    if not code or not all(c.isalnum() or c in "-_" for c in code) or len(code) > 64:
        return False, "непридатний код запрошення"

    _forget_dead(now)
    s = store()
    if code in s:
        return False, "такий код уже є"
    if len(active_for_alliance(aid, now)) >= MAX_ACTIVE_INVITES:
        return False, f"вже {MAX_ACTIVE_INVITES} чинних запрошень — спершу відклич зайві"

    s[code] = {
        "alliance_id": aid,
        "created_by": int(created_by),
        "created_at": now,
        "expires_at": now + INVITE_TTL_SEC,
        "used_at": None,
        "used_by": None,
        "used_clan": None,
        "revoked_at": None,
    }
    save_db(db)
    return True, f"альянс {aid}: створено запрошення {code[:5]}…"


def revoke(code, by_user_id, now=None):
    now = now or time.time()
    rec = find(code)
    st = state(rec, now)
    if st == "gone":
        return False, "запрошення не знайдено"
    if st != "ok":
        return False, "це запрошення вже не чинне"
    if not _is_owner(by_user_id, alliance_by_id(rec.get("alliance_id"))):
        return False, "відкликати може лише власник альянсу"
    rec["revoked_at"] = now
    save_db(db)
    return True, f"запрошення {str(code)[:5]}… відкликано"


def _is_owner(uid, rec):
    """
    Власники альянсу плюс власник бота.

    Свідомо НЕ глобальні адміни: саме на них уже обпеклись, коли одна роль
    відкривала дані всіх кланів. Права на альянс — явний список у ньому.
    """
    from .config_runtime import OWNER_ID
    from .config_runtime import is_bot_owner

    try:
        if is_bot_owner(uid):
            return True
    except (TypeError, ValueError):
        pass
    return any(str(uid) == str(o) for o in ((rec or {}).get("owners") or []))


def can_speak_for_clan(user_id, clan_tag):
    """
    Чи може ця людина вирішувати за цей клан — роль хоч в одному його чаті.

    Перевірка живе ТУТ, а не лише в кнопці, яка її показала. Кнопка висить у
    приваті скільки завгодно довго, а роль у чаті за цей час могли забрати; і
    та сама перевірка знадобиться наступному місцю, звідки приймуть запрошення.
    Право те саме, що й у застосунку, — не глобальні списки адмінів.
    """
    from .clan_api import has_clan_chat_role

    tag = normalize_tag(clan_tag)
    for cid, ctag in (db.get("bot_instances") or {}).items():
        if normalize_tag(ctag) != tag:
            continue
        try:
            if has_clan_chat_role(int(user_id), int(cid)):
                return True
        except (TypeError, ValueError):
            continue
    return False


def _refresh_clan_menus(tag):
    """
    Команди альянсу мають з'явитись у меню «/» одразу, а не після перезапуску.
    Інакше клан у альянсі, а `/rotation_all` у списку немає — і виглядає це як
    «приєднання не спрацювало».
    """
    try:
        from .handlers_commands import sync_chat_command_menu

        for cid, ctag in (db.get("bot_instances") or {}).items():
            if normalize_tag(ctag) != tag:
                continue
            try:
                sync_chat_command_menu(int(cid))
            except Exception as e:  # noqa: BLE001 — меню не має валити приєднання
                logger.debug("меню чату %s після приєднання: %s", cid, e)
    except Exception as e:  # noqa: BLE001 — те саме про сам імпорт
        logger.debug("оновлення меню після приєднання: %s", e)


def redeem(code, clan_tag, user_id, now=None):
    """
    Прийняти запрошення від імені клану. (ok, повідомлення).

    Усе перевіряється ТУТ, ще раз, навіть те, що вже перевіряли кнопки. Між
    натисканням «прийняти» і цим рядком може минути скільки завгодно часу:
    запрошення встигають відкликати, а клан — приєднати іншим шляхом.
    """
    now = now or time.time()
    rec = find(code)
    st = state(rec, now)
    if st != "ok":
        return False, {
            "gone": "Такого запрошення немає.",
            "used": "Це запрошення вже використали.",
            "revoked": "Це запрошення відкликали.",
            "expired": "Термін дії запрошення минув.",
        }[st]

    tag = normalize_tag(clan_tag)
    if not tag:
        return False, "Не вказано клан."
    if not can_speak_for_clan(user_id, tag):
        return False, "Немає ролі в чаті цього клану."

    ok, msg = attach_clan(rec.get("alliance_id"), tag)
    if not ok:
        return False, msg

    # Модуль вмикаємо ПІСЛЯ приєднання: якби приєднання не вдалось, клан лишився
    # б із увімкненим модулем альянсу, якого в нього немає.
    conf = (db.get("clans") or {}).get(tag) or {}
    enabled = conf.get("modules_enabled")
    if not isinstance(enabled, dict):
        enabled = {}
    enabled["alliance"] = True
    conf["modules_enabled"] = enabled
    _refresh_clan_menus(tag)

    rec["used_at"] = now
    rec["used_by"] = int(user_id)
    rec["used_clan"] = tag
    save_db(db)
    logger.info("альянс %s: клан %s приєднався по запрошенню (uid=%s)",
                rec.get("alliance_id"), tag, user_id)
    return True, msg
