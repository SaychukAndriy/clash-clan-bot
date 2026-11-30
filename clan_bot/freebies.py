"""
🎁 Халява Clash Royale: бот сам знаходить безкоштовні нагороди й розносить їх кланам (07.10.2026).

Звідки. Магазин Supercell показує роздачі лише після входу через Supercell ID, а RoyaleAPI й statsroyale
закривають сервер Cloudflare (403; обходити не можна) — перевірено 07.10.2026. Тому — сайти, що про халяву
пишуть і пускають сервер:
- SportsDunia — окрема стаття на кожну роздачу того ж дня (50 000 золота 02.10 — о 13:06 UTC). Беремо
  новинну карту сайту (статті за ~2 доби), лише «clash-royale» — і лише ті, де є ОФІЦІЙНЕ посилання та
  «free» у назві чи описі: у статтях про івенти й турніри посилань немає (перевірено на 6 статтях).
- GamesRadar — список посилань-ваучерів `link.clashroyale.com/…action=voucher&code=…` (гра відкривається
  й видає нагороду без входу в магазин) і коди магазину (`PRINCESSEVO!` …).
- tryazgaming (з 07.10.2026, погоджено «варіант 1») — файл `gifts.json`, який власник сайту веде ВРУЧНУ:
  назва, посилання, старт і кінець (UTC), картинка. Лише там є тижневі нагороди магазину з датою кінця
  («50,000 Gold» до 09.10). Беремо чинні (старт настав, кінець не минув, не позначені `expired`), посилання
  чистимо так само; картинку бот качає ОДИН раз у `cache/freebies/` і далі шле свою копію.

Безпека: беремо ЛИШЕ офіційні адреси (store.supercell.com/…clashroyale, link.clashroyale.com …voucher) —
чужих сайтів у пості не буде. Параметр `boost=` (код автора контенту) прибираємо: посилання чисті.

Повтори: ключ — код ваучера, код магазину або стаття. Перший прохід лише запам'ятовує все, що вже висить
на сайтах («засів»), — інакше чати засипало б старими ваучерами. Так само й для джерела, доданого пізніше:
його перший прохід (з хоча б однією знахідкою) лише запам'ятовує (`src_seeded`).
Модуль без Telegram (розмова — `freebies_bot.py`), мережа — параметром `fetch`.
"""
import datetime
import hashlib
import html
import json
import os
import re
import time
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
SD_NEWS = "https://www.sportsdunia.com/sitemap/sitemap_google_news.xml"
SD_ARTICLE = "https://www.sportsdunia.com/gaming/"
GR_PAGE = "https://www.gamesradar.com/games/strategy/clash-royale-codes-qr-store/"
STORE = "https://store.supercell.com/clashroyale"
VOUCHER = "https://link.clashroyale.com/en/?action=voucher&code="
TZ_GIFTS = "https://tryazgaming.com/gifts.json"
TZ_BASE = "https://tryazgaming.com/"
TZ = "tryazgaming"
IMG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cache", "freebies")
IMG_MAX = 2_000_000
KEY = "freebies"
SEEN_KEEP_DAYS = 180
ITEMS_KEEP = 30

_STOP = "\\s\"'<>\\\\"
_STORE_RE = re.compile("(?:https?://)?store\\.supercell\\.com/[^" + _STOP + "]*clashroyale[^" + _STOP + "]*")
_VOUCHER_RE = re.compile("link\\.clashroyale\\.com/[^" + _STOP + "]*?code=([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
                         "[0-9a-f]{4}-[0-9a-f]{12})")
_CODE_RE = re.compile(r"^\s*([A-Z0-9!]{6,16})\s+[–—-]\s+(.{3,100}?)\s*$", re.M)


def http_get(url, timeout=20, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read(IMG_MAX + 1) if raw else r.read()
        return body if raw else body.decode("utf-8", "ignore")


def _text(s):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S)
    s = re.sub(r"<(h[1-6]|li|p|tr|br|div)[^>]*>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t]+", " ", html.unescape(s))


def clean_store_url(url):
    """Офіційна адреса магазину без `boost=` (код автора) і без мовного префікса."""
    url = url if url.startswith("http") else "https://" + url
    parts = urllib.parse.urlsplit(url.rstrip("\\'\""))
    path = re.sub(r"^/[a-z]{2}(-[a-z]{2})?/clashroyale", "/clashroyale", parts.path)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k.lower() not in ("boost",)]
    return urllib.parse.urlunsplit(("https", "store.supercell.com", path, urllib.parse.urlencode(q), ""))


def item_id(key):
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]


def _item(key, kind, title, url, source, code=None):
    return {"id": item_id(key), "key": key, "kind": kind, "title": (title or "").strip()[:120],
            "url": url, "source": source, "code": code}


# --- SportsDunia ------------------------------------------------------------------------------------------

def sd_reward_title(title):
    """«Clash Royale Ice Tower Skin and Steps to Get It for Free» → «Ice Tower Skin»."""
    t = re.sub(r"^\s*Clash Royale\s+", "", html.unescape(title or "")).strip()
    t = re.split(r"\s+(?:and Steps|and How|Is Out|Is Here|Is Now|Now Available)\b|\s*[:|–—-]\s+", t, maxsplit=1)[0]
    return t.strip() or (title or "").strip()


def sd_parse_article(slug, page):
    """Стаття SportsDunia → item або None (не про халяву / без офіційного посилання)."""
    title = re.search(r"<title>([^<]+)", page)
    desc = re.search(r'name="description" content="([^"]+)', page)
    head = html.unescape(((title.group(1) if title else "") + " " + (desc.group(1) if desc else "")))
    if not re.search(r"\bfree\b", head, re.I):
        return None
    raw = html.unescape(page)
    name = sd_reward_title(title.group(1) if title else slug)
    v = _VOUCHER_RE.search(raw)
    if v:
        return _item(f"voucher:{v.group(1)}", "voucher", name, VOUCHER + v.group(1), "SportsDunia")
    s = _STORE_RE.search(raw)
    if s:
        url = clean_store_url(s.group(0))
        code = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)).get("storeCode")
        if code:
            return _item(f"code:{code.upper()}", "code", name, url, "SportsDunia", code.upper())
        return _item(f"article:{slug}", "store", name, STORE, "SportsDunia")
    return None


def sd_news_slugs(sitemap):
    return [m for m in re.findall(r"<loc>https://www\.sportsdunia\.com/gaming/([a-z0-9-]+)</loc>", sitemap)
            if m.startswith("clash-royale")]


def from_sportsdunia(fetch, seen=None):
    """Нові статті (яких немає в `seen`) → items. Статтю качаємо лише раз: потім вона в `seen`."""
    seen = seen or {}
    out, looked = [], []
    for slug in sd_news_slugs(fetch(SD_NEWS)):
        if f"sd:{slug}" in seen:
            continue
        looked.append(slug)
        try:
            it = sd_parse_article(slug, fetch(SD_ARTICLE + slug))
        except Exception:  # noqa: BLE001 — одна стаття не валить прохід
            continue
        if it:
            out.append(it)
    return out, looked


# --- GamesRadar -------------------------------------------------------------------------------------------

def gr_parse(page):
    """Сторінка GamesRadar → ваучери (з назвою нагороди) і коди магазину."""
    out, keys = [], set()
    anchors = list(re.finditer(r'<a [^>]*href="(https://link\.clashroyale\.com/[^"]+)"[^>]*>', page))
    for n, m in enumerate(anchors):
        v = _VOUCHER_RE.search(html.unescape(m.group(1)))
        if not v or f"voucher:{v.group(1)}" in keys:
            continue
        # Підпис «Scan/tap the QR code above for …» стоїть після картинки: шукаємо до наступного ваучера.
        end = anchors[n + 1].start() if n + 1 < len(anchors) else m.end() + 8000
        after = _text(page[m.end(): min(end, m.end() + 8000)])
        r = re.search(r"QR code above for\s+(?:an?\s+|the\s+)?(.{3,110}?)(?:\s+new!|\.(?=\s|$)|\n|Sign up|You may like|$)",
                      after, re.S)
        name = re.sub(r"\s+", " ", r.group(1)).strip() if r else "Clash Royale reward"
        keys.add(f"voucher:{v.group(1)}")
        out.append(_item(f"voucher:{v.group(1)}", "voucher", name, VOUCHER + v.group(1), "GamesRadar"))
    for code, reward in _CODE_RE.findall(_text(page)):
        if not any(c.isalpha() for c in code) or f"code:{code}" in keys:
            continue
        keys.add(f"code:{code}")
        out.append(_item(f"code:{code}", "code", reward, f"{STORE}?storeCode={urllib.parse.quote(code)}",
                         "GamesRadar", code))
    return out


def from_gamesradar(fetch):
    return gr_parse(fetch(GR_PAGE))


# --- tryazgaming (gifts.json) ----------------------------------------------------------------------------

def _utc_ts(s, end=False):
    """«2026-10-09T09:00:00Z» або «2026-10-09» (тоді кінець — 23:59:59 того дня) → unix-час; погане — None."""
    s = str(s or "").strip()
    try:
        if len(s) == 10:
            d = datetime.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
            return int(d.timestamp()) + (86399 if end else 0)
        return int(datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def tz_parse(text, now=None):
    """gifts.json → чинні нагороди (свіжіші згори). Лише офіційні адреси; чуже посилання — пропускаємо."""
    now = int(now or time.time())
    out = []
    for r in (json.loads(text) or {}).get("rewards") or []:
        if not isinstance(r, dict) or r.get("expired") or not r.get("id"):
            continue
        starts, ends = _utc_ts(r.get("starts")), _utc_ts(r.get("expires"), end=True)
        if (starts and starts > now) or (ends and ends <= now):
            continue
        url, name = str(r.get("url") or "").strip(), r.get("name") or ""
        host = urllib.parse.urlsplit(url).netloc.lower()
        v = _VOUCHER_RE.search(url)
        if v:
            it = _item(f"voucher:{v.group(1)}", "voucher", name, VOUCHER + v.group(1), TZ)
        elif host == "store.supercell.com":
            code = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)).get("storeCode")
            it = (_item(f"code:{code.upper()}", "code", name, clean_store_url(url), TZ, code.upper()) if code
                  else _item(f"tz:{r['id']}", "store", name, STORE, TZ))
        elif host == "supr.cl" and re.fullmatch(r"https://supr\.cl/[A-Za-z0-9]+(\?r=qr)?", url):
            it = _item(f"tz:{r['id']}", "voucher", name, url, TZ)      # коротке посилання Supercell → гра
        else:
            continue
        img = str(r.get("image") or "")
        out.append(dict(it, image=urllib.parse.urljoin(TZ_BASE, img) if re.fullmatch(r"assets/[\w./-]+\.png", img)
                        else None, starts=starts, expires=ends))
    out.sort(key=lambda x: -(x.get("starts") or 0))
    return out


def from_tryazgaming(fetch, now=None):
    return tz_parse(fetch(TZ_GIFTS), now)


def image_path(url):
    return os.path.join(IMG_DIR, hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ".png")


def image_bytes(it, fetch_raw=None):
    """Картинка нагороди: з кешу або качаємо раз. Не PNG / завелика / збій — None (пост піде текстом)."""
    url = (it or {}).get("image")
    if not url:
        return None
    path = image_path(url)
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        pass
    try:
        data = (fetch_raw or (lambda u: http_get(u, raw=True)))(url)
    except Exception:  # noqa: BLE001
        return None
    if not data or len(data) > IMG_MAX or not data.startswith(b"\x89PNG"):
        return None
    try:
        os.makedirs(IMG_DIR, exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
    except OSError:
        pass
    return data


# --- стан і прохід ----------------------------------------------------------------------------------------

def state(db):
    st = db.get(KEY)
    if not isinstance(st, dict):
        st = db[KEY] = {}
    st.setdefault("seen", {})
    st.setdefault("items", {})
    st.setdefault("dm", {})
    st.setdefault("auto", False)
    return st


def collect(fetch, seen, log=None, now=None):
    """Усі знахідки з усіх джерел + які статті вже переглянули. Збій джерела — у лог, не виняток."""
    found, looked = [], []
    try:
        found += from_tryazgaming(fetch, now)       # першим: там картинка й дата кінця
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"tryazgaming: {e}")
    try:
        items, looked = from_sportsdunia(fetch, seen)
        found += items
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"SportsDunia: {e}")
    try:
        found += from_gamesradar(fetch)
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"GamesRadar: {e}")
    return found, looked


def scan(db, fetch=http_get, now=None, log=None):
    """
    Один прохід: (нові items, був_засів). Нові вже записані в стан зі статусом «pending».
    Перший прохід — засів: усе знайдене позначаємо баченим і нічого не повертаємо.
    """
    now = int(now or time.time())
    st = state(db)
    found, looked = collect(fetch, st["seen"], log, now)
    for slug in looked:
        st["seen"][f"sd:{slug}"] = now
    seeding = not st.get("seeded")
    src_seeded = st.setdefault("src_seeded", {})
    if st.get("seeded"):
        for src in ("SportsDunia", "GamesRadar"):          # засіяні до появи src_seeded
            src_seeded.setdefault(src, st["seeded"])
    fresh_src = {it["source"] for it in found if it["source"] not in src_seeded}
    new, keys = [], set()
    for it in found:
        if it["key"] in st["seen"] or it["key"] in keys:
            continue
        keys.add(it["key"])
        st["seen"][it["key"]] = now
        if not seeding and it["source"] not in fresh_src:
            it = dict(it, status="pending", found_ts=now)
            st["items"][it["id"]] = it
            new.append(it)
    if seeding:
        st["seeded"] = now
    for src in fresh_src | ({"SportsDunia", "GamesRadar", TZ} if seeding else set()):
        src_seeded[src] = now
    cutoff = now - SEEN_KEEP_DAYS * 86400
    st["seen"] = {k: v for k, v in st["seen"].items() if int(v) >= cutoff}
    if len(st["items"]) > ITEMS_KEEP:
        keep = sorted(st["items"].values(), key=lambda x: -int(x.get("found_ts") or 0))[:ITEMS_KEEP]
        st["items"] = {x["id"]: x for x in keep}
    return new, seeding


# --- текст -------------------------------------------------------------------------------------------------

def ua_title(title):
    """
    Назва з сайтів англійською → українською для типових нагород (погоджено 07.10.2026): золото, скрині,
    банери, емодзі, скіни. Власна назва лишається англійською в «лапках». Незнайоме — як є.
    """
    t = re.sub(r"\s+", " ", str(title or "")).strip()
    m = re.fullmatch(r"([\d][\d,. ]*)\s*Gold", t, re.I)
    if m:
        n = int(re.sub(r"\D", "", m.group(1)) or 0)
        return f"{n:,}".replace(",", " ") + " золота"
    fixed = {"monthly 2-star lucky chest": "Місячна 2-зіркова скриня удачі", "magic lucky chest": "Магічна скриня удачі",
             "lucky chest": "Скриня удачі"}
    if t.lower() in fixed:
        return fixed[t.lower()]
    for suf, ua in ((" Banner Set", "Набір банерів"), (" Banner Frame", "Рамка банера"),
                    (" Banner Decoration", "Прикраса банера"), (" Banner", "Банер"), (" Emote", "Емодзі"),
                    (" Tower Skin", "Скін вежі")):
        if t.lower().endswith(suf.lower()) and len(t) > len(suf):
            return f"{ua} «{t[:-len(suf)].strip()}»"
    return t


HEADER_UK = "❗️Б Е З К О Ш Т О В Н О❗️"
HEADER_EN = "❗️F R E E❗️"


def message(it, lang="uk"):
    """
    HTML-текст поста халяви — 5 шаблонів у стилі ручних постів (погоджено 07.10.2026): тижнева нагорода
    магазину, ваучер (відкриває гру), код магазину (тап — копіюється), скриня, запасний. Посилання сховане
    в тексті; під постом ще кнопка «🎁 Забрати» і картинка, якщо є.
    Усі починаються заголовком «❗️Б Е З К О Ш Т О В Н О❗️» (англійською «❗️F R E E❗️»); мова — клану
    чи людини в приваті, англійською — весь текст і кнопки.
    """
    uk = lang != "en"
    raw = it.get("title") or ("нагорода" if uk else "reward")
    name = html.escape(ua_title(raw) if uk else raw)
    url = html.escape(it.get("url") or STORE, quote=True)
    ends = until_text(it.get("expires"), uk, zone=False)
    kind = it.get("kind")
    store = f'<a href="{url}">Supercell Store</a>'
    link = f'<a href="{url}">{name}</a>'
    head = HEADER_UK if uk else HEADER_EN
    if kind == "code":
        code = html.escape(it.get("code") or "")
        if uk:
            tail = "Тапни код — скопіюється, і вводь у Supercell Store. Забираємо, поки працює! ⚡️"
        else:
            tail = "Tap the code to copy it and enter it in the Supercell Store. Grab it while it works! ⚡️"
        return f"{head}\n\n🔑 <code>{code}</code> → {link}\n\n{tail}"
    if kind == "voucher":
        if uk:
            tail = f"Діє до {ends} — хутчіше забираємо! 😘" if ends else "Хутчіше забираємо! 😘"
            return f"{head}\n\n🎁 {link} — тиснеш, відкривається гра, і нагорода вже твоя\n\n{tail}"
        tail = f"Available until {ends} — grab it fast! 😘" if ends else "Grab it fast! 😘"
        return f"{head}\n\n🎁 {link} — tap it, the game opens, and the reward is yours\n\n{tail}"
    if kind == "store" and "chest" in str(raw).lower():
        if uk:
            tail = f"Діє до {ends} — але навіщо чекати? 😏" if ends else "Забираємо, поки не зникла! 😏"
            return f"{head}\n\n🎁 <b>{name}</b> — забираємо в {store}, у бонусній доріжці\n\n{tail}"
        tail = f"Available until {ends} — but why wait? 😏" if ends else "Grab it before it's gone! 😏"
        return f"{head}\n\n🎁 <b>{name}</b> — claim it in the {store}, on the bonus track\n\n{tail}"
    if kind == "store":
        if uk:
            tail = (f"Діє до {ends}, але золоте правило: забираємо зараз і не відкладаємо! 🫵" if ends else
                    "Золоте правило: забираємо зараз і не відкладаємо! 🫵")
            return f"{head}\n\n💰 <b>{name}</b> — приємний бонус від розробників, забираємо в {store} 🍌\n\n{tail}"
        tail = (f"Available until {ends}, but the golden rule: claim it now, don't wait! 🫵" if ends else
                "Golden rule: claim it now, don't wait! 🫵")
        return f"{head}\n\n💰 <b>{name}</b> — a nice bonus from the developers, claim it in the {store} 🍌\n\n{tail}"
    if uk:
        return f"{head}\n\n🎁 <b>{name}</b> — забрати <a href=\"{url}\">тут</a>" + (f"\n\nДіє до {ends}." if ends else "")
    return f"{head}\n\n🎁 <b>{name}</b> — claim it <a href=\"{url}\">here</a>" + (f"\n\nAvailable until {ends}." if ends else "")

_MONTHS = ("січ.", "лют.", "бер.", "квіт.", "трав.", "черв.", "лип.", "серп.", "вер.", "жовт.", "лист.", "груд.")


def until_text(ts, uk=True, zone=True):
    """Кінець роздачі: «9 жовт., 12:00 (Київ)» / «Oct 9, 09:00 UTC»; немає — ''. `zone=False` — без «(Київ)»."""
    if not ts:
        return ""
    if uk:
        try:
            from zoneinfo import ZoneInfo

            d = datetime.datetime.fromtimestamp(int(ts), ZoneInfo("Europe/Kyiv"))
        except Exception:  # noqa: BLE001 — немає бази поясів: за UTC
            d = datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc)
            return f"{d.day} {_MONTHS[d.month - 1]}, {d:%H:%M} UTC"
        return f"{d.day} {_MONTHS[d.month - 1]}, {d:%H:%M}" + (" (Київ)" if zone else "")
    d = datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc)
    return f"{d:%b} {d.day}, {d:%H:%M} UTC"
