"""
Картинки сезону для каналу й власника (власник, 13.10.2026: «генерував в якусь красиву табличку … з фотографіями,
структуровано», приклад — інфографіка RoyaleAPI): «Зміни балансу» (офіційно, з цифрами «було → стало») і
«Підсилені картки сезону». Дані — clan_bot/season_cards.py; іконки карток — спрайт нічного знімка мети.
Підписи статів — українською (STAT_UK); невідомий стат лишається як у Supercell.
"""
import io

W = 1080
PAD = 40
BG = (20, 28, 38)
PANEL = (32, 43, 57)
TEXT = (240, 243, 247)
HINT = (150, 162, 176)
GOLD = (255, 205, 90)
SEC = {"buff": ((60, 190, 110), "БАФИ"), "nerf": ((230, 80, 90), "НЕРФИ"), "rework": ((80, 150, 240), "ПЕРЕРОБКА")}
MONTHS_UK = {"january": "січень", "february": "лютий", "march": "березень", "april": "квітень", "may": "травень",
             "june": "червень", "july": "липень", "august": "серпень", "september": "вересень",
             "october": "жовтень", "november": "листопад", "december": "грудень"}
STAT_UK = {
    "damage": "Шкода", "hitpoints": "Здоров'я", "hit speed": "Швидкість атаки", "first hit speed": "Перший удар",
    "freeze damage": "Шкода заморозки", "barrage damage": "Шкода залпу", "lifetime": "Час життя",
    "production speed": "Швидкість виробництва", "crown tower spawn damage": "Шкода по вежі при появі",
    "ability cast time": "Час застосування здібності", "dash range": "Дальність ривка",
    "tighter spawn spread": "Щільніша поява", "spawn radius": "Радіус появи", "range": "Дальність",
    "speed": "Швидкість", "deploy time": "Час розгортання", "duration": "Тривалість", "radius": "Радіус",
    "charge damage": "Шкода розгону", "death damage": "Шкода при загибелі", "area damage": "Шкода по площі",
    "spawn speed": "Швидкість появи", "elixir cost": "Вартість", "shield hitpoints": "Щит",
    "sight range": "Дальність огляду", "spear attack sight range": "Дальність кидка списа",
    "ability damage": "Шкода здібності", "activation time": "Час активації", "dash distance": "Дальність ривка",
}


def stat_uk(label):
    return STAT_UK.get(str(label).strip().lower(), str(label).strip())


def _val(v):
    return str(v).replace(" tiles", " кл.").replace("tiles", "кл.")


def _assets():
    from PIL import Image

    from . import archive_store
    from .card_catalog import load_index, sprite_path

    snap = archive_store.deck_meta() or {}
    fp = snap.get("cards_fp") or ""
    index = load_index(fp) if fp else None
    try:
        sprite = Image.open(sprite_path(fp)).convert("RGBA") if index else None
    except OSError:
        sprite = None
    return sprite, index, snap.get("catalog") or {}


def _arrow(d, x, y, kind, color, s=22):
    """Трикутник ▲ / ▼ або коло ↻ — шрифт емодзі не малює."""
    if kind == "buff":
        d.polygon([(x, y + s), (x + s, y + s), (x + s / 2, y)], fill=color)
    elif kind == "nerf":
        d.polygon([(x, y), (x + s, y), (x + s / 2, y + s)], fill=color)
    else:
        d.ellipse((x, y, x + s, y + s), outline=color, width=4)


def render_balance(bal, season=None):
    """PNG «Зміни балансу». `bal` — fetch_balance(): items зі статами."""
    from PIL import Image, ImageDraw

    from .profile_card import _font, _tile

    sprite, index, catalog = _assets()
    items = bal.get("items") or []
    order = [s for s in ("buff", "nerf", "rework") if any(i["sec"] == s for i in items)]
    col_w = (W - 2 * PAD - 24) // 2
    icon = 104
    ih = int(icon * index["h"] / index["w"]) if index else int(icon * 1.2)

    def tile_h(it):
        return max(ih + 24, 64 + 54 * max(1, len(it["stats"])))

    H = 210
    for s in order:
        sec = [i for i in items if i["sec"] == s]
        H += 70
        for k in range(0, len(sec), 2):
            H += max(tile_h(x) for x in sec[k:k + 2]) + 16
    H += 70
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((PAD, 40), "ЗМІНИ БАЛАНСУ", font=_font(60, True), fill=TEXT)
    sub = "Офіційно від Supercell"
    if bal.get("month"):
        sub += f" · {MONTHS_UK.get(bal['month'], bal['month'])} {bal.get('year', '')}".rstrip()
    if season:
        sub += f" · сезон {season}"
    d.text((PAD, 116), sub, font=_font(28), fill=GOLD)
    y = 190
    for s in order:
        color, title = SEC[s]
        _arrow(d, PAD, y + 14, s, color, 26)
        d.text((PAD + 40, y + 6), title, font=_font(34, True), fill=color)
        y += 70
        sec = [i for i in items if i["sec"] == s]
        for k in range(0, len(sec), 2):
            row = sec[k:k + 2]
            rh = max(tile_h(x) for x in row)
            for c, it in enumerate(row):
                x0 = PAD + c * (col_w + 24)
                d.rounded_rectangle((x0, y, x0 + col_w, y + rh), radius=20, fill=PANEL)
                d.rounded_rectangle((x0, y, x0 + 8, y + rh), radius=4, fill=color)
                lvl = 2 if it.get("var") == "hero" else 1 if it.get("var") == "evo" else 0
                t = _tile(sprite, index, it["id"], lvl, icon) if sprite is not None else None
                if t is not None:
                    img.paste(t, (x0 + 22, y + 12), t)
                tx = x0 + 22 + icon + 18
                name = (catalog.get(str(it["id"])) or ["?"])[0]
                tag = " · герой" if it.get("var") == "hero" else " · еволюція" if it.get("var") == "evo" else ""
                f = _font(26, True)
                while d.textlength(name + tag, font=f) > col_w - (tx - x0) - 14 and f.size > 18:
                    f = _font(f.size - 1, True)
                d.text((tx, y + 14), name + tag, font=f, fill=TEXT)
                sy = y + 56
                for lab, old, new, pct in it["stats"]:
                    d.text((tx, sy), stat_uk(lab), font=_font(20), fill=HINT)
                    if old or new:
                        v = f"{_val(old)} → {_val(new)}"
                        fv = _font(26, True)
                        d.text((tx, sy + 22), v, font=fv, fill=TEXT)
                        if pct:
                            pv = pct.replace("-", "−")
                            d.text((tx + d.textlength(v, font=fv) + 12, sy + 24), pv, font=_font(22, True), fill=color)
                    sy += 54
            y += rh + 16
    d.text((PAD, H - 50), "CR Clan Helper · підбір колод у боті вже враховує ці зміни", font=_font(22), fill=HINT)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _api_icons(ids, size):
    """Офіційні іконки гри (300 px, api-assets) — для великих карток; не вийшло — None, тоді спрайт."""
    try:
        import requests
        from PIL import Image

        from .clan_api import _api_get_json

        urls = {int(c["id"]): (c.get("iconUrls") or {}).get("medium") for c in (_api_get_json("cards") or {}).get("items") or []}
        out = {}
        for cid in ids:
            u = urls.get(int(cid))
            if u:
                r = requests.get(u, timeout=15)
                r.raise_for_status()
                im = Image.open(io.BytesIO(r.content)).convert("RGBA")
                out[int(cid)] = im.resize((size, int(size * im.height / im.width)))
        return out
    except Exception:  # noqa: BLE001
        return {}


def render_boost(ids, season=None, until=None):
    """PNG «Підсилені картки сезону»: великі картки рядком."""
    from PIL import Image, ImageDraw

    from .profile_card import _font, _tile

    sprite, index, catalog = _assets()
    n = max(1, len(ids))
    gap = 24
    icon = min(220, (W - 2 * PAD - gap * (n - 1)) // n)
    ih = int(icon * index["h"] / index["w"]) if index else int(icon * 1.2)
    big = _api_icons(ids, icon)
    if big:
        ih = max(ih, max(t.height for t in big.values()))
    H = 230 + ih + 120
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((PAD, 40), "ПІДСИЛЕНІ КАРТКИ" + (f" · СЕЗОН {season}" if season else ""), font=_font(54, True), fill=TEXT)
    d.text((PAD, 112), "До кінця сезону грають на рівні твоєї Королівської вежі"
           + (f" (до {until})" if until else ""), font=_font(26), fill=GOLD)
    x0 = (W - (n * icon + (n - 1) * gap)) // 2
    y = 190
    for k, cid in enumerate(ids):
        x = x0 + k * (icon + gap)
        d.rounded_rectangle((x - 10, y - 10, x + icon + 10, y + ih + 70), radius=22, fill=PANEL,
                            outline=GOLD, width=3)
        t = big.get(int(cid)) or (_tile(sprite, index, cid, 0, icon) if sprite is not None else None)
        if t is not None:
            img.paste(t, (x, y + max(0, (ih - t.height) // 2)), t)
        name = (catalog.get(str(cid)) or ["?"])[0]
        f = _font(24, True)
        while d.textlength(name, font=f) > icon + 6 and f.size > 14:
            f = _font(f.size - 1, True)
        d.text((x + icon // 2, y + ih + 30), name, font=f, fill=TEXT, anchor="mm")
    d.text((PAD, H - 50), "CR Clan Helper · підбір колод у боті рахує їх на рівні вежі", font=_font(22), fill=HINT)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
