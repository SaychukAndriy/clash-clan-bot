"""
Альянс: склад і сходинки ротації — з бази, а не з коду.

Доти все це лежало в `alliance_config.py` звичайним Python-списком, і додати
клан в альянс означало правку коду з деплоєм. Тепер файл — лише **джерело
засіву**: один раз при міграції з нього роблять запис у `db["alliances"]`, і
далі правда живе в базі, звідки її можна міняти з телефона.

Порядок кланів у списку **значущий**, тому склад зберігається саме списком:

- ротація шукає СУСІДНЮ сходинку, а `group` у кількох кланів збігається
  (Defenders і Black Eagles рівні між собою);
- приймальня показує альянс у зворотному порядку — від найсильнішого клану до
  академії.

**Усі місця виклику питають `ladder_for_clan(tag)`** — ротація, тижневий звіт,
історія гравця, приймальня. `alliance_ladder()` лишився тільки як запасний
варіант усередині цього модуля: він віддає єдиний альянс, і якщо покластись на
нього ззовні, клани другого альянсу почали б читати сходинки першого. Помилки
не буде — буде неправильна порада, і виявиться вона не одразу.
"""


from .logging_config import module_logger
from .alliance_config import ALLIANCE_SEED_ID, seed_alliance_record
from .clan_api import normalize_tag
from .templates_db import db

logger = module_logger(__name__)

DEFAULT_ALLIANCE_ID = ALLIANCE_SEED_ID

# Стеля складу. Не технічна: сходинки ротації й тижневий звіт при більшій
# кількості перестають читатись з екрана телефона.
MAX_ALLIANCE_CLANS = 10


def alliances():
    """Усі альянси. Порожньо — база ще не мігрувала."""
    store = db.get("alliances")
    return store if isinstance(store, dict) else {}


def alliance_by_id(alliance_id):
    return alliances().get(str(alliance_id))


def default_alliance_id():
    """Єдиний альянс, поки їх один. None — альянсів у базі немає взагалі."""
    store = alliances()
    if DEFAULT_ALLIANCE_ID in store:
        return DEFAULT_ALLIANCE_ID
    for aid in store:
        return aid
    return None


def alliance_for_clan(tag):
    """(id, запис) альянсу, у якому цей клан. (None, None) — ні в якому."""
    norm = normalize_tag(tag)
    if not norm:
        return None, None
    # Спершу пряма позначка на клані — вона дешева й однозначна.
    conf = (db.get("clans") or {}).get(norm) or {}
    aid = conf.get("alliance_id")
    if aid and str(aid) in alliances():
        return str(aid), alliances()[str(aid)]
    # Позначки немає — шукаємо по складу. Так працює клан, доданий іншим
    # шляхом, і так само переживається втрачена позначка.
    for aid, rec in alliances().items():
        for tier in rec.get("clans") or []:
            if normalize_tag(tier.get("tag")) == norm:
                return aid, rec
    return None, None


def ladder_for_alliance(alliance_id):
    """Сходинки альянсу в порядку від слабшого клану до сильнішого."""
    rec = alliance_by_id(alliance_id) or {}
    tiers = rec.get("clans")
    return list(tiers) if isinstance(tiers, list) else []


def ladder_for_clan(tag):
    """Сходинки альянсу, у якому цей клан. Порожньо — клан сам по собі."""
    aid, _rec = alliance_for_clan(tag)
    return ladder_for_alliance(aid) if aid else []


def alliance_ladder():
    """
    Сходинки єдиного альянсу.

    Тимчасова зручність на час, поки альянс один: місця виклику ще не знають,
    про який саме альянс питають. Із появою другого — замінюється на
    `ladder_for_clan(tag)`, і саме тому воно тут одне, а не розповзлось.

    Якщо база чомусь без альянсів (стара копія, ручна правка) — віддаємо засів
    із файла: краще працювати за старим списком, ніж тихо втратити ротацію.
    """
    aid = default_alliance_id()
    if aid:
        tiers = ladder_for_alliance(aid)
        if tiers:
            return tiers
    logger.warning("alliance: у базі немає складу — беру засів із alliance_config")
    return [dict(t) for t in seed_alliance_record()["clans"]]


def display_name(alliance_id=None):
    rec = alliance_by_id(alliance_id or default_alliance_id()) or {}
    return rec.get("name") or seed_alliance_record()["name"]


def reception_entries_for_clan(clan_tag):
    """Приймальня очима конкретного клану — тобто його альянсу."""
    aid, _ = alliance_for_clan(clan_tag)
    return reception_entries(aid) if aid else reception_entries()


def reception_entries(alliance_id=None):
    """
    Клани для приймальні: від найсильнішого до академії.

    Це просто сходинки навпаки — саме в такому порядку приймальня їх і
    показувала, коли список був зашитий у код. Академія (`skip_cw`) стоїть
    останньою сама собою, бо в неї найнижча сходинка, і кубки КВ для неї не
    показуємо: вона в них не грає.
    """
    tiers = (ladder_for_alliance(alliance_id) if alliance_id else alliance_ladder())
    out = []
    for tier in reversed(tiers):
        out.append({
            "name": tier.get("name") or f"#{tier.get('tag')}",
            "tag": normalize_tag(tier.get("tag")),
            "req_uk": tier.get("req_uk") or "",
            "req_en": tier.get("req_en") or "",
            "show_cw": not tier.get("skip_cw"),
        })
    return out


# --------------------------------------------------------- зміна сходинок

def steps_from_ladder(tiers):
    """
    Сходинки як список списків, від слабшої до сильнішої.

    Сам список кланів пласкій, а сходинка — це група з однаковим `group`.
    Тут вона стає видимою структурою, з якою можна працювати не пам'ятаючи
    про номери.
    """
    steps = []
    for tier in tiers:
        step = tier.get("group", 0)
        if steps and steps[-1][0] == step:
            steps[-1][1].append(tier)
        else:
            steps.append((step, [tier]))
    return [clans for _g, clans in steps]


def ladder_from_steps(steps):
    """
    Назад у пласкій список — із ЩІЛЬНОЮ перенумерацією (0, 1, 2…).

    Перенумерація не прибирання, а частина операції. На порядку й номерах
    тримаються дві речі: ротація шукає СУСІДНЮ сходинку (а «сусідня» — це
    найближчий більший номер), і приймальня йде цим списком навпаки. Лишити
    діри в номерах означає, що після кількох перенесень «сусідня сходинка»
    почне означати не те, що видно на екрані.
    """
    out = []
    for i, clans in enumerate(s for s in steps if s):
        for tier in clans:
            tier = dict(tier)
            tier["group"] = i
            out.append(tier)
    return out


def move_clan_in_ladder(tiers, clan_tag, mode, anchor_tag):
    """
    Переносить клан на іншу сходинку. Повертає (новий_список, помилка).

    `mode`:
      join  — на ту саму сходинку, що й `anchor_tag` (стають рівними);
      above — окремою сходинкою ВИЩЕ за сходинку anchor;
      below — окремою сходинкою НИЖЧЕ за сходинку anchor.

    Опорою служить КЛАН, а не номер сходинки: номери перенумеровуються після
    кожної зміни, а клан лишається собою. Інакше застосунок надсилав би номер,
    який устиг означати вже іншу сходинку.
    """
    clan_tag = normalize_tag(clan_tag)
    anchor_tag = normalize_tag(anchor_tag)
    if mode not in ("join", "above", "below"):
        return None, f"невідомий спосіб перенесення {mode!r}"
    if not clan_tag or not anchor_tag:
        return None, "не вказано клан або опору"
    if clan_tag == anchor_tag:
        return None, "клан не може бути опорою сам собі"

    tags = {normalize_tag(t.get("tag")) for t in tiers}
    if clan_tag not in tags:
        return None, f"{clan_tag} не в цьому альянсі"
    if anchor_tag not in tags:
        return None, f"{anchor_tag} не в цьому альянсі"

    steps = steps_from_ladder(tiers)
    moving = None
    for clans in steps:
        for tier in list(clans):
            if normalize_tag(tier.get("tag")) == clan_tag:
                moving = tier
                clans.remove(tier)
    if moving is None:
        return None, f"{clan_tag} не знайдено"
    steps = [s for s in steps if s]          # спорожніла сходинка зникає сама

    idx = None
    for i, clans in enumerate(steps):
        if any(normalize_tag(t.get("tag")) == anchor_tag for t in clans):
            idx = i
            break
    if idx is None:
        return None, f"опора {anchor_tag} зникла зі сходинок"

    if mode == "join":
        steps[idx].append(moving)
    elif mode == "above":
        steps.insert(idx + 1, [moving])
    else:
        steps.insert(idx, [moving])

    out = ladder_from_steps(steps)
    if len(out) != len(tiers):
        return None, "після перенесення змінилась кількість кланів"
    return out, ""


def attach_clan(alliance_id, clan_tag):
    """
    Приєднати клан до альянсу — окремою сходинкою В НИЗУ. (ok, повідомлення).

    Новачок не стає нікому рівним сам собою: «рівні» — це рішення, а не
    наслідок додавання. Куди його поставити насправді, вирішать перенесенням.

    Одна функція на два шляхи: власник додає СВІЙ клан із застосунку, і чужий
    клан заходить по запрошенню через бота. Шляхи різні, а правила мусять бути
    ті самі — інакше запрошення тихо обходило б і стелю складу, і перевірку
    «клан уже в іншому альянсі».
    """
    from .templates_db import db, save_db

    aid = str(alliance_id or "")
    rec = alliances().get(aid)
    if not rec:
        return False, "альянсу не знайдено"
    tag = normalize_tag(clan_tag)
    if not tag:
        return False, "не вказано клан"

    clans = db.get("clans") or {}
    conf = clans.get(tag)
    if not conf:
        return False, f"клану {tag} немає в боті"

    for other_id, other in alliances().items():
        for tier in other.get("clans") or []:
            if normalize_tag(tier.get("tag")) == tag:
                return False, (f"{tag} уже в альянсі {other_id}"
                               if other_id != aid else f"{tag} уже в цьому альянсі")

    tiers = rec.get("clans") or []
    if len(tiers) >= MAX_ALLIANCE_CLANS:
        return False, f"в альянсі вже {len(tiers)} кланів — це стеля"

    steps = steps_from_ladder(tiers)
    steps.insert(0, [{"tag": tag, "name": conf.get("name") or tag, "group": 0}])
    rec["clans"] = ladder_from_steps(steps)
    db["alliances"][aid] = rec
    conf["alliance_id"] = aid
    db["clans"] = clans
    save_db(db)
    return True, f"{tag} додано в альянс {aid}"
