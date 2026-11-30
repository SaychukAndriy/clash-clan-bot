"""
Публікація довгих сторінок у telegra.ph (погоджено 18.09.2026).

Навіщо. Гайд у застосунку — короткий і по ділу: людина відкрила, зробила, закрила. Але клану
потрібне й інше — велике посилання «ось бот від А до Я», яке кидають у чат, пересилають знайомому
лідеру й читають ДО того, як щось підключати. Гайд для цього завузький, а писати те саме руками в
редакторі означало б дві правди, що розійдуться за місяць.

Тому тексти лежать у репозиторії (`longread.py`), а сюди приходять лише по дорозі в telegra.ph:
правка → `/telegraph` → сторінка оновилась за ТІЄЮ САМОЮ адресою.

Факти про їхній API, на які спираємось:
- **токен не треба просити в людини**: `createAccount` віддає його будь-кому, тож бот заводить
  обліковий запис сам. Токен лягає в `db["telegraph"]["token"]` і назовні не світиться;
- сторінка, створена ботом, редагується ЛИШЕ цим токеном (веб-редактор її не відкриє) — тому
  «Цінності та правила» користувача ми не чіпаємо, вони лишаються його;
- `content` — дерево вузлів, не HTML: {"tag": "p", "children": [...]}. Дозволені теги обмежені
  (`ALLOWED_TAGS`), і зайвий тег API просто відкидає, тож малюємо тільки ними.
"""
import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request

from .logging_config import module_logger

logger = module_logger(__name__)

API = "https://api.telegra.ph"
KEY = "telegraph"
SHORT_NAME = "CR Clan Helper"
ALLOWED_TAGS = {"a", "aside", "b", "blockquote", "br", "code", "em", "figcaption", "figure",
                "h3", "h4", "hr", "i", "iframe", "img", "li", "ol", "p", "pre", "s", "strong",
                "u", "ul", "video"}
TIMEOUT_SEC = 20
# Знімки роздає наш nginx (miniapp/static/guide → /guide-img/). Свій домен, а не завантаження
# в telegra.ph: так знімок можна замінити файлом у репозиторії, і сторінки чіпати не треба.
IMG_BASE = "https://prostir-clan.duckdns.org/guide-img/"


# telegra.ph обмежує частоту: на серію правок відповідає «FLOOD_WAIT_9» — зачекай 9 с. Сторінок
# сім, і другий прохід /telegraph дає 14 запитів поспіль, тож останні впирались у ліміт і просто
# не публікувались (27.09.2026). Тепер чекаємо, скільки просять, і повторюємо.
FLOOD_RE = re.compile(r"FLOOD_WAIT_(\d+)")
FLOOD_TRIES = 3
FLOOD_MAX_WAIT_SEC = 60


def _call(method, params, sleep=time.sleep):
    """Виклик API. (дані, None) або (None, причина) — сторінка не варта падіння команди."""
    data = urllib.parse.urlencode(
        {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
         for k, v in params.items() if v is not None}
    ).encode()
    for attempt in range(FLOOD_TRIES):
        try:
            with urllib.request.urlopen(f"{API}/{method}", data=data, timeout=TIMEOUT_SEC) as r:
                out = json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            return None, str(e)
        if out.get("ok"):
            return out.get("result") or {}, None
        why = str(out.get("error") or "невідома помилка")
        m = FLOOD_RE.search(why)
        if not m or attempt == FLOOD_TRIES - 1 or int(m.group(1)) > FLOOD_MAX_WAIT_SEC:
            return None, why
        sleep(int(m.group(1)) + 1)
    return None, "FLOOD_WAIT"


def store(db):
    rec = db.get(KEY)
    if not isinstance(rec, dict):
        rec = {}
        db[KEY] = rec
    rec.setdefault("pages", {})
    return rec


def token(db, bot_username=None):
    """Токен облікового запису бота в telegra.ph; немає — заводимо (createAccount)."""
    rec = store(db)
    if rec.get("token"):
        return rec["token"], None
    author_url = f"https://t.me/{bot_username}" if bot_username else None
    res, why = _call("createAccount", {"short_name": SHORT_NAME, "author_name": SHORT_NAME,
                                       "author_url": author_url})
    if why:
        return None, why
    rec["token"] = res.get("access_token")
    rec["author_url"] = author_url
    logger.info("telegraph: створено обліковий запис %s", res.get("short_name"))
    return rec["token"], None


# --- текст → вузли telegra.ph ---------------------------------------------------------------------

def inline(text):
    """
    Рядок із **жирним**, `кодом` і [текст](адреса) → список вузлів.

    Свій мінімальний розбір, а не повний markdown: у текстах потрібні рівно ці три речі, а зайва
    залежність заради них коштувала б більше, ніж дає.
    """
    import re

    out = []
    pos = 0
    pattern = re.compile(r"\*\*(.+?)\*\*|`(.+?)`|\[(.+?)\]\((.+?)\)", re.S)
    for m in pattern.finditer(text):
        if m.start() > pos:
            out.append(text[pos:m.start()])
        if m.group(1) is not None:
            out.append({"tag": "b", "children": [m.group(1)]})
        elif m.group(2) is not None:
            out.append({"tag": "code", "children": [m.group(2)]})
        else:
            out.append({"tag": "a", "attrs": {"href": m.group(4)}, "children": [m.group(3)]})
        pos = m.end()
    if pos < len(text):
        out.append(text[pos:])
    return out or [""]


GUIDE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "miniapp", "static", "guide")
_ver_cache = {}


def img_src(name):
    """
    Адреса знімка з відбитком вмісту: `…/cover-player.jpg?v=3fa1c2e8`.

    Telegram (Instant View) завантажує картинку раз і далі показує свою копію за тією ж адресою — тож
    новий файл під старим ім'ям люди не бачили. Відбиток змінюється разом із файлом, а з ним і відбиток
    сторінки (`content_hash`) — автопублікація після деплою сама поставить нову адресу.
    """
    path = os.path.join(GUIDE_DIR, name)
    try:
        st = os.stat(path)
    except OSError:
        return IMG_BASE + name
    key = (path, st.st_mtime_ns, st.st_size)
    ver = _ver_cache.get(key)
    if ver is None:
        with open(path, "rb") as fh:
            ver = _ver_cache[key] = hashlib.sha1(fh.read()).hexdigest()[:8]
    return f"{IMG_BASE}{name}?v={ver}"


def nodes(blocks):
    """
    Блоки сторінки → вузли API. Блок — («тег», вміст):

    ("h3"|"h4"|"p"|"quote", "текст") · ("ul"|"ol", ["пункт", …]) · ("hr", None) · ("pre", "текст") ·
    ("img", "файл.png" або повна адреса) · ("shot", ["файл.png", "підпис"])

    Картинки НЕ вантажимо в telegra.ph: вони лежать у нас (`miniapp/static/guide`, роздає nginx за
    `/guide-img/`). До адреси — відбиток вмісту файлу (`?v=…`, див. `img_src`): Telegram кешує картинку
    за адресою, і замінений файл під тим самим ім'ям він не показував (обкладинки 27.09.2026).
    """
    out = []
    for tag, body in blocks:
        if tag == "hr":
            out.append({"tag": "hr"})
        elif tag in ("img", "shot"):
            src, cap = (body, None) if tag == "img" else (body[0], body[1])
            img = {"tag": "img", "attrs": {"src": src if "://" in src else img_src(src)}}
            out.append({"tag": "figure", "children": [img] + (
                [{"tag": "figcaption", "children": inline(cap)}] if cap else [])})
        elif tag in ("ul", "ol"):
            out.append({"tag": tag,
                        "children": [{"tag": "li", "children": inline(x)} for x in body]})
        elif tag == "quote":
            out.append({"tag": "blockquote", "children": inline(body)})
        elif tag == "pre":
            out.append({"tag": "pre", "children": [body]})
        else:
            out.append({"tag": tag if tag in ALLOWED_TAGS else "p", "children": inline(body)})
    return out


# --- публікація -------------------------------------------------------------------------------------

def publish(db, key, title, blocks, bot_username=None):
    """
    Створити або оновити сторінку. (url, None) або (None, причина).

    Адресу зберігаємо в базі: сторінка живе за нею назавжди, тож посилання в чатах і в боті не
    протухають після кожної правки тексту.
    """
    tok, why = token(db, bot_username)
    if why:
        return None, why
    rec = store(db)
    page = (rec["pages"] or {}).get(key) or {}
    params = {"access_token": tok, "title": title[:256], "author_name": SHORT_NAME,
              "author_url": rec.get("author_url"), "content": nodes(blocks), "return_content": "false"}
    if page.get("path"):
        params["path"] = page["path"]
        res, why = _call("editPage", params)
        if why and "PAGE_NOT_FOUND" not in why:
            return None, why
        if why:
            res = None
    else:
        res = None
    if res is None:
        params.pop("path", None)
        res, why = _call("createPage", params)
        if why:
            return None, why
    rec["pages"][key] = {"path": res.get("path"), "url": res.get("url"), "title": title,
                         "hash": content_hash(title, blocks)}
    return res.get("url"), None


def content_hash(title, blocks):
    """Відбиток сторінки: змінився текст, знімок чи посилання на іншу сторінку — змінився й він."""
    raw = json.dumps([title, nodes(blocks)], ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def publish_many(db, keys, build, bot_username=None, force=False):
    """
    Опублікувати набір сторінок, що посилаються одна на одну. {key: (заголовок, адреса, причина, чи оновлено)}.

    `build(key, urls)` → (заголовок, блоки). Без `force` сторінку, чий відбиток не змінився, не чіпаємо:
    так автопублікація після деплою ходить в API лише по змінене й не впирається в FLOOD_WAIT.

    Адресу нової сторінки знаємо лише ПІСЛЯ створення, а решта на неї посилаються. Тож якщо з'явилась
    нова адреса — другий прохід; у ньому оновляться саме ті сторінки, де змінилось посилання (відбиток
    інший), а решта знову пропуститься.
    """
    out = {}
    for _pass in range(2):
        pages = store(db)["pages"]
        urls = {k: (pages.get(k) or {}).get("url") for k in keys if (pages.get(k) or {}).get("url")}
        new_url = False
        for key in keys:
            title, blocks = build(key, urls)
            page = pages.get(key) or {}
            if not force and page.get("url") and page.get("hash") == content_hash(title, blocks):
                out.setdefault(key, (title, page["url"], None, False))
                continue
            url, why = publish(db, key, title, blocks, bot_username)
            new_url = new_url or bool(url and not page.get("url"))
            out[key] = (title, url, why, True)
            logger.info("telegraph: %s → %s%s", key, url or "помилка", "" if url else f" ({why})")
        if not new_url:
            break
        force = False
    return out


def page_url(db, key):
    return ((store(db).get("pages") or {}).get(key) or {}).get("url")


def page_button(db, key, label):
    """
    URL-кнопка на сторінку — або None, поки її не публікували.

    Саме None, а не кнопка-заглушка: бот у свіжій установці сторінок ще не має, і кнопка, яка
    веде в нікуди, гірша за її відсутність. З'явиться сама після `/telegraph`.
    """
    from telebot import types

    url = page_url(db, key)
    return types.InlineKeyboardButton(label, url=url) if url else None
