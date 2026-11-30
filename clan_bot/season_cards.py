"""
🔥 Сезон гри для підбору колод: офіційні зміни балансу й підсилені картки (власник, 13.10.2026, варіант 1).

Звідки:
- **Баланс** — офіційний блог Supercell (BLOG_URL): найновіший пост `release-notes/…balance-changes…`, розділи
  «NERFS / BUFFS / REWORK» (назви карток — окремими рядками, «Hero X» і «X Evolution» — варіанти).
- **Підсилені картки сезону** (Card Boost: 4 картки на сезон піднімаються до рівня Королівської вежі — офіційна
  довідка support.clashroyale.com «Card Boost»). Supercell пише список лише в грі й у X (читання X — платне),
  у блозі його немає. Тому — GamingonPhone (BOOST_TAG_URL): речення «boosted cards for Season N are A, B, C, and D».
  Заміряно 13.10.2026: GameMarket, Sportskeeda, Reddit серверу відповідають 403, Liquipedia списку не веде —
  другого незалежного джерела немає. Тож перевірки: номер сезону новіший за збережений, 2–6 карток, кожна
  назва є в каталозі гри; не пройшло — нічого не міняємо. Власнику приходить «🔥 …», виправити — `/boost`.

Навіщо: API гри підсилення не показує (у картках гравця рівень звичайний), а в КВ підсилена картка грає на
рівні вежі — підбір «під прокачку» мусить це знати. Офіційні бафи / нерфи — невеликий бонус / штраф.
"""
import html as _html
import re
import time

from .logging_config import module_logger

logger = module_logger(__name__)

KEY = "season_cards"
BLOG_BASE = "https://supercell.com"
BLOG_URL = BLOG_BASE + "/en/games/clashroyale/blog/"
BOOST_TAG_URL = "https://gamingonphone.com/tag/clash-royale/"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
CHECK_EVERY_SEC = 6 * 3600
BALANCE_FRESH_DAYS = 45          # старший пост балансу — уже не «цього сезону»
BOOST_FRESH_DAYS = 40


def state(dbx):
    return dbx.setdefault(KEY, {})


def _get(url):
    import requests

    r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
    r.raise_for_status()
    r.encoding = "utf-8"            # без цього requests брав latin-1, і «→» ставало «â\x86\x92» (13.10.2026)
    return r.text


def _text_lines(page):
    page = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", page)
    page = re.sub(r"(?i)<br\s*/?>|</(p|div|h\d|li|strong|b|span|td)>", "\n", page)
    page = _html.unescape(re.sub(r"<[^>]+>", " ", page))
    return [re.sub(r"\s+", " ", ln).strip() for ln in page.split("\n") if ln.strip()]


def _names(catalog):
    """{назва в нижньому регістрі: id} з каталогу гри (англійські назви, як у API)."""
    out = {}
    for cid, c in (catalog or {}).items():
        if c and c[0]:
            out[str(c[0]).lower()] = int(cid)
    return out


def _card(line, names):
    """Рядок → (id, варіант 'hero' / 'evo' / '') або None. «Hero Ice Wizard», «Cannon Evolution», «Royal Ghost»."""
    s = line.strip().rstrip(":").lower()
    var = ""
    if s.startswith("hero "):
        s, var = s[5:], "hero"
    elif s.endswith(" evolution"):
        s, var = s[:-10], "evo"
    cid = names.get(s)
    return (cid, var) if cid else None


# ------------------------------------------------------------------ баланс (офіційно)
def latest_balance_url(listing_html):
    for m in re.finditer(r'href="(/en/games/clashroyale/blog/release-notes/([^"/]+)/)"', listing_html):
        slug = m.group(2)
        if "balance-changes" in slug and "merge-tactics" not in slug:
            return BLOG_BASE + m.group(1)
    return None


ARROW_RE = re.compile(r"^(.+?)\s*→\s*(.+?)(?:\s*\(([-+−]?\d+%)\))?$")


def parse_balance(page, catalog):
    """
    {"buff": [[id, варіант]], "nerf": …, "rework": …, "items": [{sec, id, var, stats: [[мітка, було, стало, %]]}]}.
    Мітка стату — рядок перед «було → стало» (з двокрапкою чи без); зміна без чисел («Tighter Spawn Spread») —
    мітка з порожніми числами. Довгі рядки — пояснення розробників, їх пропускаємо.
    """
    names = _names(catalog)
    out = {"buff": [], "nerf": [], "rework": [], "items": []}
    sec, cur, prev = None, None, None
    for ln in _text_lines(page):
        up = ln.upper()
        if len(ln) < 30 and ("NERF" in up or "BUFF" in up or "REWORK" in up or "BUG FIX" in up):
            sec = "nerf" if "NERF" in up else "buff" if "BUFF" in up else "rework" if "REWORK" in up else None
            cur, prev = None, None
            continue
        if not sec:
            continue
        c = _card(ln, names) if len(ln) < 40 else None
        if c:
            if list(c) not in out[sec]:
                out[sec].append(list(c))
            cur = {"sec": sec, "id": c[0], "var": c[1], "stats": []}
            out["items"].append(cur)
            prev = None
            continue
        if not cur:
            continue
        m = ARROW_RE.match(ln) if "→" in ln and len(ln) < 60 else None
        if m and prev:
            cur["stats"].append([prev.rstrip(":").strip(), m.group(1).strip(), m.group(2).strip(), m.group(3) or ""])
            prev = None
        elif len(ln) < 45:
            if prev and not prev.endswith(":"):        # рядок без чисел перед новим — зміна без цифр
                cur["stats"].append([prev, "", "", ""])
            prev = ln
        else:
            if prev and not prev.endswith(":"):
                cur["stats"].append([prev, "", "", ""])
            prev = None
    return out


def fetch_balance(catalog):
    url = latest_balance_url(_get(BLOG_URL))
    if not url:
        return None
    b = parse_balance(_get(url), catalog)
    if not (b["buff"] or b["nerf"] or b["rework"]):
        return None
    m = re.search(r"/release-notes/([a-z]+)-balance-changes-(\d{4})/", url)
    return dict(b, url=url, month=m.group(1) if m else "", year=m.group(2) if m else "")


# ------------------------------------------------------------------ підсилені (GamingonPhone + перевірки)
BOOST_RE = re.compile(r"boosted cards for (?:the )?Season (\d+) are ([^.]{5,200})\.", re.I)


def parse_boost(text, catalog):
    """(сезон, [id]) або None — лише коли всі назви знайдено в каталозі й карток 2–6."""
    m = BOOST_RE.search(_html.unescape(re.sub(r"<[^>]+>", " ", text)))
    if not m:
        return None
    parts = [p.strip(" ,") for p in re.split(r",\s*(?:and\s+)?|\s+and\s+", m.group(2)) if p.strip(" ,")]
    names = _names(catalog)
    ids = [names.get(p.lower()) for p in parts]
    if not 2 <= len(ids) <= 6 or any(i is None for i in ids):
        return None
    return int(m.group(1)), ids


def fetch_boost(catalog):
    listing = _get(BOOST_TAG_URL)
    links = re.findall(r'href="(https://gamingonphone\.com/news/clash-royale-season-\d+[^"]*)"', listing)
    for url in list(dict.fromkeys(links))[:4]:          # найновіші — першими
        got = parse_boost(_get(url), catalog)
        if got:
            return {"season": got[0], "ids": got[1], "src": url}
    return None


# ------------------------------------------------------------------ для застосунку
def current(dbx, now=None):
    """{"boost": [id], "buff": [[id, варіант]], "nerf": […]} — лише свіже (цей сезон)."""
    st = state(dbx)
    now = now or time.time()
    out = {"boost": [], "buff": [], "nerf": [], "rework": []}
    b = st.get("boost") or {}
    if b.get("ids") and now - b.get("ts", 0) < BOOST_FRESH_DAYS * 86400:
        out["boost"] = list(b["ids"])
    bal = st.get("balance") or {}
    if now - bal.get("ts", 0) < BALANCE_FRESH_DAYS * 86400:
        for k in ("buff", "nerf", "rework"):
            out[k] = list(bal.get(k) or [])
    return out


# ------------------------------------------------------------------ тік і власник
def _name_list(ids, catalog):
    return ", ".join(((catalog.get(str(i[0] if isinstance(i, list) else i)) or ["?"])[0]
                      + (" (герой)" if isinstance(i, list) and i[1] == "hero" else
                         " (ево)" if isinstance(i, list) and i[1] == "evo" else "")) for i in ids) or "—"


TAG_BALANCE = "#баланс"
TAG_BOOST = "#сезон #підсилені_картки"
MONTHS_UK_GEN = {"january": "січня", "february": "лютого", "march": "березня", "april": "квітня", "may": "травня",
                 "june": "червня", "july": "липня", "august": "серпня", "september": "вересня", "october": "жовтня",
                 "november": "листопада", "december": "грудня"}


def _kb(bot_username):
    from telebot import types

    kb = types.InlineKeyboardMarkup()
    if bot_username:
        kb.row(types.InlineKeyboardButton("🎯 Сет під мою прокачку", url=f"https://t.me/{bot_username}?startapp=g_decks_MY"),
               types.InlineKeyboardButton("🤖 Бот для клану", url=f"https://t.me/{bot_username}?start=connect_ch"))
    return kb


def balance_caption(bal, catalog):
    from .season_img import MONTHS_UK

    when = f" · {MONTHS_UK.get(bal.get('month'), bal.get('month', ''))} {bal.get('year', '')}".rstrip()
    lines = [f"⚖️ <b>Зміни балансу{when}</b>", "Офіційно від Supercell — усі цифри на картинці.", ""]
    if bal.get("buff"):
        lines.append(f"⬆️ <b>Бафи:</b> {_name_list(bal['buff'], catalog)}")
    if bal.get("nerf"):
        lines.append(f"⬇️ <b>Нерфи:</b> {_name_list(bal['nerf'], catalog)}")
    if bal.get("rework"):
        lines.append(f"🔄 <b>Переробка:</b> {_name_list(bal['rework'], catalog)}")
    lines += ["", "🎯 Як це змінює твій КВ-сет — кнопка нижче: бот уже врахував бафи й нерфи.", "", TAG_BALANCE]
    return "\n".join(lines)


def boost_caption(bo, catalog):
    return "\n".join([
        f"🔥 <b>Підсилені картки сезону {bo['season']}</b>",
        _name_list(bo["ids"], catalog), "",
        "До кінця сезону вони грають на рівні твоєї Королівської вежі — навіть із слабкою прокачкою.",
        "🎯 Бот уже рахує їх так у «Сеті під мою прокачку».", "", TAG_BOOST])


def _publish(bot, dbx, owner_id, kind, text, png):
    from .news_channel import _bot_username, post_photo_auto

    post_photo_auto(bot, dbx, owner_id, kind, text, png, _kb(_bot_username()))


def run_tick(bot, dbx, save, owner_id, now=None):
    """
    Раз на CHECK_EVERY_SEC: новий пост балансу чи новий сезон підсилень — зберегти, намалювати картинку
    (clan_bot/season_img.py) і в канал (повний автомат — у розклад із «✖️», інакше чернетка). Кожне — раз.
    """
    from . import archive_store

    st = state(dbx)
    now = now or time.time()
    old_format = bool(st.get("balance")) and not (st.get("balance") or {}).get("items")   # до картинок (13.10)
    if now - st.get("checked", 0) < CHECK_EVERY_SEC and not old_format:
        return False
    st["checked"] = now
    save(dbx)
    catalog = (archive_store.deck_meta() or {}).get("catalog") or {}
    if not catalog:
        return False
    from . import season_img

    did = False
    try:
        bal = fetch_balance(catalog)
        old_b = st.get("balance") or {}
        if bal and (bal["url"] != old_b.get("url") or not old_b.get("items")):   # старий запис — без цифр
            st["balance"] = dict(bal, ts=now, posted=old_b.get("posted") if bal["url"] == old_b.get("url") else False)
        b = st.get("balance") or {}
        if b.get("items") and not b.get("posted"):          # картинку й пост — раз на пост балансу
            b["posted"] = True
            save(dbx)
            season = (st.get("boost") or {}).get("season")
            _publish(bot, dbx, owner_id, "balance", balance_caption(b, catalog), season_img.render_balance(b, season))
            did = True
    except Exception as e:  # noqa: BLE001 — сайт ліг чи змінив верстку: спробуємо за 6 год
        logger.warning("season_cards: баланс: %s", e)
    try:
        bo = fetch_boost(catalog)
        old = st.get("boost") or {}
        if bo and bo["season"] > int(old.get("season") or 0) and not old.get("manual_season") == bo["season"]:
            st["boost"] = dict(bo, ts=now)
        b = st.get("boost") or {}
        if b.get("ids") and not b.get("posted"):
            b["posted"] = True
            save(dbx)
            _publish(bot, dbx, owner_id, "boost", boost_caption(b, catalog),
                     season_img.render_boost(b["ids"], b.get("season")))
            bot.send_message(owner_id, f"Джерело списку: {b.get('src')}\nНевірно? <code>/boost Назва, Назва, …</code> "
                             "(англійською, як у грі) — і скасуй пост кнопкою «✖️».", parse_mode="HTML",
                             disable_web_page_preview=True)
            did = True
    except Exception as e:  # noqa: BLE001
        logger.warning("season_cards: підсилені: %s", e)
    save(dbx)
    return did


def owner_cmd(bot, dbx, save, message):
    """/boost — показати; /boost A, B, C — задати вручну (англійські назви з гри)."""
    from . import archive_store

    catalog = (archive_store.deck_meta() or {}).get("catalog") or {}
    arg = (message.text or "").split(None, 1)[1].strip() if len((message.text or "").split(None, 1)) > 1 else ""
    st = state(dbx)
    if arg:
        names = _names(catalog)
        parts = [p.strip() for p in arg.split(",") if p.strip()]
        ids = [names.get(p.lower()) for p in parts]
        bad = [p for p, i in zip(parts, ids) if i is None]
        if bad or not ids:
            bot.reply_to(message, "Не знайшов у грі: " + ", ".join(bad or ["—"]) + ". Назви — англійською, як у грі.")
            return
        season = int((st.get("boost") or {}).get("season") or 0)
        st["boost"] = {"season": season, "ids": ids, "src": "вручну", "ts": time.time(), "manual_season": season}
        save(dbx)
    cur = current(dbx)
    bot.reply_to(message, "🔥 Підсилені: " + _name_list(cur["boost"], catalog)
                 + "\n⬆️ Бафи: " + _name_list(cur["buff"], catalog)
                 + "\n⬇️ Нерфи: " + _name_list(cur["nerf"], catalog)
                 + "\n\nЗадати підсилені вручну: /boost Electro Giant, Electro Spirit, …")
