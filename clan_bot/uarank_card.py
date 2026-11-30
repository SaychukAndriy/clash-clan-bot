"""
🇺🇦 «Рух рейтингу України» — картка з емблемами + підсумок текстом (власник, 24.11.2026, варіант 3).

Конкурент робить блок на клан преміум-емодзі (емблеми); бот таких у тексті не може. Тому деталі — на КАРТИНЦІ,
де емблеми справжні (clan_badge), а підпис — коротко: топ-3, «злетіли / впали», 🏅 гравці тижня.

Звідки цифри — журнал гонок (`riverracelog`, останній тиждень) кожного клану топу, один запит на клан:
- кубки після тижня = `clanScore + trophyChange` (рейтинг-знімок буває зроблений до кінця гонки);
- слава тижня = сума слави учасників, колоди — сума `decksUsed` з 800;
- «фініш за N дн.» — `finishTime` реальний (не 1969): лодка дійшла до кінця, далі клан не грав;
- кращий гравець — найбільша слава (рівні — менше колод).
🏅 Гравці тижня — найбільша слава серед УСІХ переглянутих кланів (топ-PLAYER_SCAN України).
"""
import html
import io
import math
import os
from datetime import datetime, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

TOP = 10
FETCH = 15            # беремо із запасом: після тижня порядок за кубками міняється
PLAYER_SCAN = 30      # серед стількох кланів шукаємо гравця тижня
WEEK_DECKS = 800


def _ts(s):
    try:
        return datetime.strptime(s, "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def week_of(item, tag):
    """З запису журналу гонок — тиждень клану `tag`, або None."""
    tag = str(tag).lstrip("#").upper()
    for s in (item or {}).get("standings") or []:
        c = s.get("clan") or {}
        if str(c.get("tag") or "").lstrip("#").upper() != tag:
            continue
        ps = c.get("participants") or []
        best = sorted(ps, key=lambda p: (-int(p.get("fame") or 0), int(p.get("decksUsed") or 0)))
        created, fin = _ts(item.get("createdDate")), _ts(c.get("finishTime"))
        days = None
        if created and fin and fin > 86400:                       # 1969 = не фінішували
            days = max(1, min(4, math.ceil((fin - (created - 4 * 86400) - 60) / 86400)))
            if days >= 4:
                days = None                                       # фініш в останній день — звичайний кінець тижня
        score = int(c.get("clanScore") or 0)
        change = int(s.get("trophyChange") or 0)
        return {"score": score + change, "change": change, "fame": sum(int(p.get("fame") or 0) for p in ps),
                "decks": sum(int(p.get("decksUsed") or 0) for p in ps), "finish_days": days,
                "best": [{"name": p.get("name") or "", "fame": int(p.get("fame") or 0),
                          "decks": int(p.get("decksUsed") or 0)} for p in best[:2]],
                "players": [{"name": p.get("name") or "", "fame": int(p.get("fame") or 0),
                             "decks": int(p.get("decksUsed") or 0)} for p in ps]}
    return None


def collect(rows, fetch_log):
    """
    rows — `clan_rankings.view(...)["rows"]` (за кубками зараз, `dr` — зміна місця за тиждень).
    fetch_log(tag) -> запис журналу гонок (останній тиждень) або None.
    Віддає {"clans": [топ-10 з цифрами тижня], "mvp": [гравці тижня]} або None, якщо журналу немає ні в кого.
    """
    out, mvp = [], []
    for r in rows[:max(FETCH, PLAYER_SCAN)]:
        try:
            w = week_of(fetch_log(r["tag"]), r["tag"])
        except Exception as e:  # noqa: BLE001 — один клан не валить пост
            logger.info("uarank_card: журнал %s: %s", r["tag"], e)
            w = None
        if not w:
            continue
        for p in w.pop("players"):
            mvp.append(dict(p, clan=r["name"]))
        if len(out) < FETCH:
            old = r["r"] + r["dr"] if r.get("dr") is not None else None
            out.append(dict(r, **w, old=old))
    if not out:
        return None
    out.sort(key=lambda x: -x["score"])
    out = out[:TOP]
    for i, x in enumerate(out, 1):
        x["pos"] = i
        x["move"] = (x["old"] - i) if x.get("old") else None
    top = max((p["fame"] for p in mvp), default=0)
    best = sorted([p for p in mvp if p["fame"] == top and top], key=lambda p: p["decks"])
    return {"clans": out, "mvp": best}


# ------------------------------------------------------------------------------------------------ картинка
W = 1080
ROW = 118
HEAD = 150
FOOT = 56
BG = (20, 28, 38)
CARD = (31, 42, 56)
TEXT = (255, 255, 255)
HINT = (141, 154, 168)
GOLD = (240, 195, 90)
GREEN = (98, 211, 120)
RED = (240, 98, 98)
BLUE = (90, 170, 255)
MEDAL = {1: (240, 195, 90), 2: (200, 208, 218), 3: (205, 127, 70)}


def _num(n):
    return f"{int(n):,}".replace(",", " ")


ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def _icon(name, size):
    """Іконка з clan_bot/assets: кубок КВ і медаль слави — RoyaleAPI (cdn.royaleapi.com/static/img/ui/cw-trophy,
    cw-fame), 🤖 — Twemoji (як 🔥 у week_card). Немає файлу — None, картка малюється без іконки."""
    from PIL import Image

    try:
        im = Image.open(os.path.join(ASSETS, name)).convert("RGBA")
        im.thumbnail((size, size))
        return im
    except Exception:  # noqa: BLE001
        return None


def _gold_text(img, xy, text, font):
    """Текст золотим градієнтом (ніки кращих гравців — «під золото»)."""
    from PIL import Image, ImageDraw

    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).text(xy, text, font=font, fill=255)
    top, bottom = (255, 236, 150), (214, 146, 36)
    grad = Image.new("RGB", (1, 2))
    grad.putpixel((0, 0), top)
    grad.putpixel((0, 1), bottom)
    box = mask.getbbox()
    if not box:
        return
    h = max(1, box[3] - box[1])
    fill = grad.resize((box[2] - box[0], h), Image.BILINEAR)
    img.paste(fill, (box[0], box[1]), mask.crop(box))


def render(data, period="", bot_tags=(), badge_fn=None):
    """PNG-байти. badge_fn(badge_id) -> PNG емблеми або None."""
    from PIL import Image, ImageDraw

    from .profile_card import _font, clean_text

    clans = data["clans"]
    h = HEAD + ROW * len(clans) + FOOT
    img = Image.new("RGB", (W, h), BG)
    d = ImageDraw.Draw(img)
    trophy, fame, fame_s, robot = (_icon("cw_trophy.png", 34), _icon("cw_fame.png", 34), _icon("cw_fame.png", 24),
                                   _icon("emoji_robot.png", 30))

    def paste(icon, x, y):
        if icon is not None:
            img.paste(icon, (int(x), int(y)), icon)
        return (icon.width + 8) if icon is not None else 0

    # шапка: синьо-жовта смуга, назва, період
    d.rectangle([0, 0, W, 10], fill=(0, 87, 183))
    d.rectangle([0, 10, W, 20], fill=(255, 215, 0))
    d.text((40, 44), "Рух рейтингу України", font=_font(46, True), fill=TEXT)
    d.text((42, 104), "Топ-10 кланів за кубками КВ" + (f" · тиждень {period}" if period else ""),
           font=_font(24), fill=HINT)

    f_name, f_big, f_small, f_rank = _font(30, True), _font(26, True), _font(22), _font(34, True)
    for i, c in enumerate(clans):
        y = HEAD + i * ROW
        d.rounded_rectangle([24, y + 6, W - 24, y + ROW - 6], radius=18, fill=CARD)
        # місце і рух
        col = MEDAL.get(c["pos"], TEXT)
        d.text((62, y + 26), str(c["pos"]), font=f_rank, fill=col, anchor="ma")
        mv = c.get("move")
        arrow, acol = (("▲" + str(mv), GREEN) if mv and mv > 0 else ("▼" + str(-mv), RED) if mv and mv < 0
                       else ("НОВИЙ", BLUE) if mv is None else ("•", HINT))
        d.text((62, y + 72), arrow, font=f_small, fill=acol, anchor="ma")
        # емблема
        png = badge_fn(c.get("badge")) if badge_fn else None
        if png:
            try:
                b = Image.open(io.BytesIO(png)).convert("RGBA").resize((88, 88))
                img.paste(b, (104, y + 15), b)
            except Exception:  # noqa: BLE001
                pass
        # назва (+ 🤖 — клан з ботом), кубки КВ зі зміною
        x0 = 206
        name = clean_text(c["name"]) or c["tag"]
        d.text((x0, y + 18), name, font=f_name, fill=TEXT)
        if c["tag"] in bot_tags:
            paste(robot, x0 + d.textlength(name, font=f_name) + 10, y + 20)
        cx = x0 + paste(trophy, x0, y + 62)
        line = _num(c["score"])
        d.text((cx, y + 66), line, font=f_big, fill=(214, 178, 255))
        cx += d.textlength(line, font=f_big) + 8
        ch = c.get("change") or 0
        d.text((cx, y + 69), f"{'+' if ch > 0 else ''}{ch}" if ch else "±0", font=f_small,
               fill=GREEN if ch > 0 else RED if ch < 0 else HINT)
        # слава й колоди
        x1 = 560
        fx = x1 + paste(fame, x1, y + 16)
        d.text((fx, y + 20), _num(c["fame"]), font=f_big, fill=TEXT)
        ratio = min(1.0, c["decks"] / WEEK_DECKS)
        d.rounded_rectangle([x1, y + 70, x1 + 170, y + 86], radius=8, fill=(52, 64, 80))
        d.rounded_rectangle([x1, y + 70, x1 + max(16, int(170 * ratio)), y + 86], radius=8,
                            fill=GREEN if ratio >= 0.95 else GOLD if ratio >= 0.8 else RED)
        d.text((x1 + 182, y + 66), f"{c['decks']}/{WEEK_DECKS}", font=f_small, fill=HINT)
        # кращий гравець (золотом) і його слава / фініш
        x2 = 850
        if c.get("finish_days"):
            d.text((x2, y + 20), f"фініш за {c['finish_days']} дн.", font=f_small, fill=BLUE)
        if c.get("best"):
            b = c["best"][0]
            nick, fb = clean_text(b["name"]) or "—", _font(23, True)
            while len(nick) > 1 and d.textlength(nick, font=fb) > W - 40 - x2:
                nick = nick[:-1]
            _gold_text(img, (x2, y + 50), nick, fb)
            px = x2 + paste(fame_s, x2, y + 79)
            d.text((px, y + 80), _num(b["fame"]), font=f_small, fill=HINT)
    d.text((W // 2, h - 30), "CR Clan Helper · @crclanhelper_news", font=_font(20), fill=HINT, anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ------------------------------------------------------------------------------------------------ підпис
def caption(data, mv=None, bot_tags=()):
    """Під картинкою — лише топ-3 (власник 24.11.2026: «злетіли/впали» й гравців тижня поки прибрати)."""
    def nm(r):
        return html.escape(r["name"]) + (" 🤖" if r["tag"] in bot_tags else "")

    medal = {1: "🥇", 2: "🥈", 3: "🥉"}
    out = ["🇺🇦 <b>Рух рейтингу України за тиждень</b>", ""]
    for c in data["clans"][:3]:                       # власник 24.11: лише місце й назва — цифри на картинці
        out.append(f"{medal[c['pos']]} <b>{nm(c)}</b>")
    out += ["", "🤖 — клани з ботом."]
    return "\n".join(out)
