"""
🎬 Новини гри в канал (власник, 24.11.2026, варіант 3): нові ролики YouTube-каналу Clash Royale і статті блогу
Supercell → бот сам перекладає назву українською → ЧЕРНЕТКА власнику («✅ / ✏️ Виправити / ✖️»).

Усе безкоштовно (власник не платить за сервіси):
- YouTube — публічна RSS-стрічка каналу (`feeds/videos.xml`), без ключа;
- блог — та сама сторінка, яку вже читає season_cards; пости балансу пропускаємо — їх веде season_cards (⚖️);
- переклад — MyMemory (`api.mymemory.translated.net`), без реєстрації, ~5000 символів/день; назва — 30–60.
  Не переклалось — у чернетці англійська назва, власник виправить «✏️».

Відео НЕ перезаливаємо (правила YouTube) — пост із великим прев'ю посилання й кнопкою «▶️ Дивитись».
Перший прохід — засів без постів (інакше власнику впали б 15 старих роликів). Раз на CHECK_SEC, мережа — окремим
потоком. Повний автомат — лише окремою кнопкою «✅ І далі без питань» (ключ `auto.gamenews`); загальний автомат
каналу цю рубрику НЕ вмикає: переклад машинний, спершу його має побачити людина.
"""
import html
import re
import threading
import time
import xml.etree.ElementTree as ET

import requests
from telebot import types

from .logging_config import module_logger

logger = module_logger(__name__)

YT_CHANNEL = "UC_F8DoJf9MZogEOU51TpTbQ"      # офіційний Clash Royale
YT_FEED = f"https://www.youtube.com/feeds/videos.xml?channel_id={YT_CHANNEL}"
BLOG_BASE = "https://supercell.com"
BLOG_URL = BLOG_BASE + "/en/games/clashroyale/blog/"
TRANSLATE_URL = "https://api.mymemory.translated.net/get"
CHECK_SEC = 30 * 60
SEEN_KEEP = 200
MAX_PER_CHECK = 3                              # хай прийде хвилею 10 роликів — власнику не більше трьох чернеток
KIND = "gamenews"
TAG = "#новини_гри"
UA = {"User-Agent": "Mozilla/5.0 (compatible; CRClanHelper/1.0)"}
_lock = threading.Lock()
_running = {"on": False}


def state(dbx):
    return dbx.setdefault("game_news", {"seen": [], "seeded": False, "checked": 0})


# ------------------------------------------------------------------------------------------- джерела
_NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
       "media": "http://search.yahoo.com/mrss/"}


def parse_youtube(xml_text):
    """[{id, title, url, ts, short}] — найновіші перші."""
    out = []
    root = ET.fromstring(xml_text)
    for e in root.findall("a:entry", _NS):
        vid = (e.findtext("yt:videoId", default="", namespaces=_NS) or "").strip()
        title = (e.findtext("a:title", default="", namespaces=_NS) or "").strip()
        link = e.find("a:link", _NS)
        url = link.get("href") if link is not None else f"https://www.youtube.com/watch?v={vid}"
        pub = e.findtext("a:published", default="", namespaces=_NS) or ""
        if vid and title:
            out.append({"id": "yt:" + vid, "title": title, "url": url, "ts": pub, "short": "/shorts/" in url,
                        "src": "youtube"})
    return out


def parse_blog(listing_html):
    """[{id, title, url}] статей блогу, крім балансу (його веде season_cards)."""
    out, seen = [], set()
    for m in re.finditer(r'href="(/en/games/clashroyale/blog/(news|release-notes|community)/([^"/]+)/)"', listing_html):
        path, slug = m.group(1), m.group(3)
        if path in seen or "balance-changes" in slug:
            continue
        seen.add(path)
        out.append({"id": "blog:" + slug, "title": slug.replace("-", " ").strip().capitalize(),
                    "url": BLOG_BASE + path, "src": "blog"})
    return out


def _blog_title(url):
    """Справжній заголовок статті (og:title); не вийшло — None."""
    try:
        r = requests.get(url, headers=UA, timeout=15)
        m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', r.text)
        return html.unescape(m.group(1)).strip() if m else None
    except Exception:  # noqa: BLE001
        return None


def fetch_items():
    items = []
    try:
        r = requests.get(YT_FEED, headers=UA, timeout=15)
        r.raise_for_status()
        items += parse_youtube(r.text)
    except Exception as e:  # noqa: BLE001
        logger.info("game_news: YouTube: %s", e)
    try:
        r = requests.get(BLOG_URL, headers=UA, timeout=15)
        r.raise_for_status()
        items += parse_blog(r.text)
    except Exception as e:  # noqa: BLE001
        logger.info("game_news: блог: %s", e)
    return items


# ------------------------------------------------------------------------------------------- переклад
def translate(text):
    """Англійська → українська через MyMemory. Не вийшло — None (у чернетці лишиться оригінал)."""
    try:
        r = requests.get(TRANSLATE_URL, params={"q": text[:450], "langpair": "en|uk"}, headers=UA, timeout=15)
        d = r.json()
        out = ((d or {}).get("responseData") or {}).get("translatedText") or ""
        if d.get("responseStatus") != 200 or not out or d.get("quotaFinished") or "MYMEMORY WARNING" in out.upper():
            return None
        out = html.unescape(out).strip()
        return None if out.lower() == text.lower() else out
    except Exception as e:  # noqa: BLE001
        logger.info("game_news: переклад: %s", e)
        return None


# ------------------------------------------------------------------------------------------- пост
def post_text(item, uk):
    head = ("🎬 <b>Новий шорт від Clash Royale</b>" if item.get("short") else "🎬 <b>Новий ролик від Clash Royale</b>") \
        if item["src"] == "youtube" else "📰 <b>Новина в блозі Supercell</b>"
    line = html.escape(uk or item["title"])
    orig = f"\n<i>{html.escape(item['title'])}</i>" if uk else ""
    go = "▶️ Дивитись" if item["src"] == "youtube" else "📖 Читати"
    return f"{head}\n\n{line}{orig}\n\n<a href=\"{html.escape(item['url'])}\">{go}</a>\n\n{TAG}"


def keyboard(item, bot_username):
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("▶️ Дивитись" if item["src"] == "youtube" else "📖 Читати", url=item["url"]))
    if bot_username:
        kb.add(types.InlineKeyboardButton("🤖 Бот для твого клану", url=f"https://t.me/{bot_username}?start=connect_ch"))
    return kb


def new_items(dbx, items):
    seen = set(state(dbx)["seen"])
    return [i for i in items if i["id"] not in seen]


def remember(dbx, items):
    st = state(dbx)
    st["seen"] = ([i["id"] for i in items] + [s for s in st["seen"] if s not in {i["id"] for i in items}])[:SEEN_KEEP]


def run_tick(bot, dbx, save, owner_id, now=None, background=True):
    """Раз на CHECK_SEC: нові ролики/статті → чернетки власнику (або в канал, якщо власник увімкнув автомат)."""
    st = state(dbx)
    now = now or time.time()
    if now - int(st.get("checked") or 0) < CHECK_SEC or _running["on"]:
        return False
    st["checked"] = int(now)
    _running["on"] = True

    def _work():
        try:
            items = fetch_items()
            if not items:
                return
            with _lock:
                if not st.get("seeded"):
                    remember(dbx, items)
                    st["seeded"] = True
                    save(dbx)
                    logger.info("game_news: засів — %s записів, без постів", len(items))
                    return
                fresh = new_items(dbx, items)
                remember(dbx, items)
                save(dbx)
            for it in fresh[:MAX_PER_CHECK]:
                offer(bot, dbx, save, owner_id, it)
        except Exception as e:  # noqa: BLE001
            logger.warning("game_news: тік: %s", e)
        finally:
            _running["on"] = False

    if background:
        threading.Thread(target=_work, name="game_news", daemon=True).start()
    else:
        _work()
    return True


def offer(bot, dbx, save, owner_id, it):
    from .news_channel import _bot_username, notify_out, publish, send_draft, state as nstate

    if it["src"] == "blog":
        it["title"] = _blog_title(it["url"]) or it["title"]
    uk = translate(it["title"])
    text, kb = post_text(it, uk), keyboard(it, _bot_username())
    if (nstate(dbx).get("auto") or {}).get(KIND):
        url = publish(bot, dbx, text, kb, preview=it["url"])
        notify_out(bot, owner_id, "🎬 Новина гри", url)
    else:
        send_draft(bot, dbx, owner_id, KIND, text, kb, preview=it["url"], extra={"item": it, "uk": uk})
    save(dbx)
    logger.info("game_news: %s — %s", it["id"], "у канал" if (nstate(dbx).get("auto") or {}).get(KIND) else "чернетка")


def fix_text(draft, new_line):
    """✏️ Власник надіслав свій рядок замість машинного перекладу — новий текст поста."""
    head, rest = draft["text"].split("\n\n", 1)
    _old, tail = rest.split("\n\n", 1)
    return f"{head}\n\n{html.escape(new_line.strip())}\n\n{tail}"
