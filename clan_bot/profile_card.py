"""
Картинка профілю, якою людина ділиться в Telegram («Поділитися»).

Як у конкурента: застосунок просить бота підготувати повідомлення
(`savePreparedInlineMessage`), а Telegram сам показує людині вибір чату —
бот нікому нічого не шле від себе. Перевірено 14.09.2026 на бойовому боті:
inline-режим для цього вмикати не треба.

На картці лише те, що є в грі або в нашому профілі: ліга, кубки, CL, колода,
колекція. Вигаданих оцінок «скілу» немає — ті самі правила, що й на екрані.

Шрифт — DejaVu з matplotlib (є на сервері разом із ботом): кирилиця є, емодзі
немає, тому з ніків їх вирізаємо — квадратик замість серця гірший за ніщо.
"""
import io
import os
import re

from .logging_config import module_logger

logger = module_logger(__name__)

W = 1000
BG = (23, 33, 43)
CARD = (35, 46, 60)
TEXT = (255, 255, 255)
HINT = (141, 154, 168)
GOLD = (240, 195, 90)
PURPLE = (201, 168, 255)

# Лише символи, які DejaVu точно має: латиниця, кирилиця, пунктуація, цифри.
_KEEP_RE = re.compile(r"[^ -ɏͰ-ϿЀ-ӿ‐-‧‰-⁞]")


def clean_text(s):
    return re.sub(r"\s+", " ", _KEEP_RE.sub("", str(s or ""))).strip()


def _font(size, bold=False):
    from PIL import ImageFont

    try:
        import matplotlib

        name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        return ImageFont.truetype(os.path.join(matplotlib.get_data_path(), "fonts", "ttf", name), size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def _hex(c, fallback=(90, 110, 140)):
    m = re.match(r"^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$", str(c or ""), re.I)
    return tuple(int(x, 16) for x in m.groups()) if m else fallback


def _num(v):
    return "—" if v is None else f"{int(v):,}".replace(",", " ")


def _glow(img, colors):
    """Те саме сяйво, що на екрані: два розмиті кола кольорів ліги."""
    from PIL import Image, ImageDraw, ImageFilter

    if not colors:
        return img
    layer = Image.new("RGB", img.size, BG)
    d = ImageDraw.Draw(layer)
    c1 = _hex(colors[0])
    c2 = _hex(colors[1] if len(colors) > 1 else colors[0])
    w, h = img.size
    d.ellipse((w * 0.45, -h * 0.5, w * 1.35, h * 0.55), fill=c1)
    d.ellipse((-w * 0.4, h * 0.35, w * 0.45, h * 1.2), fill=c2)
    layer = layer.filter(ImageFilter.GaussianBlur(140))
    return Image.blend(img, layer, 0.45)


def _tile(sprite, index, cid, lvl, size):
    """Одна картка зі спрайта колод; None — якщо такої плитки немає."""
    n = index.get("index", {}).get(f"{cid}:{lvl or 0}")
    if n is None:
        n = index.get("index", {}).get(f"{cid}:0")
    if n is None:
        return None
    cols, tw, th = index.get("cols"), index.get("w"), index.get("h")
    if not (cols and tw and th):
        return None
    col, row = n % cols, n // cols
    tile = sprite.crop((col * tw, row * th, (col + 1) * tw, (row + 1) * th))
    return tile.resize((size, int(size * th / tw)))


def render_for_tag(tag, lang="uk", footer="CR Clan Helper"):
    """
    PNG картки гравця за тегом — та сама, що «Поділитися» в застосунку (нік, ліга, кубки, CL).
    Бот ставить її на «Це твій акаунт?» (29.09.2026), як емблему на картці клану. None — гра не відповіла.
    """
    import os

    from . import archive_store, player_profile
    from .card_catalog import load_index, sprite_path
    from .clan_api import player_api_request
    from .display_names import normalize_player_display_name

    profile = player_api_request(tag)
    if not profile or not profile.get("tag"):
        return None
    game = player_profile.game_payload(profile, None, 0, normalize_player_display_name)
    snap = archive_store.deck_meta() or {}
    fp = snap.get("cards_fp") or ""
    index = load_index(fp) if fp else None
    sprite = None
    if index and os.path.isfile(sprite_path(fp)):
        with open(sprite_path(fp), "rb") as f:
            sprite = f.read()
    badge = (game["card"].get("cl_icon", "") or "")[len("/pbadge/"):-len(".png")] or None
    return render(game, lang, player_profile.league_icon_png(game["league"].get("icon")), sprite, index,
                  footer, player_profile.pbadge_png(badge))


def render(game, lang="uk", league_png=None, sprite_png=None, sprite_index=None, footer="", cl_png=None):
    """PNG-байти картки профілю. `game` — те, що віддає `player_profile.game_payload`."""
    from PIL import Image, ImageDraw

    uk = lang != "en"
    card = game.get("card") or {}
    league = game.get("league") or {}
    coll = game.get("collection") or {}
    deck = card.get("deck") or {}

    sprite = None
    if sprite_png and sprite_index and deck.get("ids"):
        try:
            sprite = Image.open(io.BytesIO(sprite_png)).convert("RGBA")
        except Exception as e:  # noqa: BLE001
            logger.debug("profile_card: спрайт не відкрився: %s", e)

    H = 690 if sprite else 500
    img = _glow(Image.new("RGB", (W, H), BG), league.get("glow"))
    d = ImageDraw.Draw(img)

    # Шапка: нік, тег і клан, ліга праворуч.
    x0 = 48
    d.text((x0, 40), clean_text(card.get("name")) or "#" + str(card.get("tag") or ""),
           font=_font(52, True), fill=TEXT)
    clan = (card.get("clan") or {}).get("name")
    d.text((x0, 112), clean_text("#" + str(card.get("tag") or "") + (f" · {clan}" if clan else "")),
           font=_font(26), fill=HINT)
    if league_png:
        try:
            icon = Image.open(io.BytesIO(league_png)).convert("RGBA").resize((150, 150))
            img.paste(icon, (W - 200, 26), icon)
        except Exception as e:  # noqa: BLE001
            logger.debug("profile_card: значок ліги: %s", e)
    if league.get("name"):
        f = _font(22, True)
        tw = d.textlength(league["name"], font=f)
        # Під значком, але не за краєм: «Ultimate Champion» ширша за значок.
        d.text((min(W - 125 - tw / 2, W - 28 - tw), 182), league["name"], font=f, fill=PURPLE)

    # Три числа.
    stats = card.get("stats") or {}
    dec = (stats.get("wins") or 0) + (stats.get("losses") or 0)
    boxes = [
        ("Кубки" if uk else "Trophies", _num(card.get("trophies"))),
        ("CL", _num(card.get("cl"))),
        ("% перемог" if uk else "Win rate", f"{round((stats.get('wins') or 0) / dec * 100)}%" if dec else "—"),
    ]
    last = league.get("last") or {}
    if last.get("trophies"):
        boxes.append(("Рейтинг Ultimate" if uk else "Ultimate rating", _num(last["trophies"])))
    bw = (W - 2 * x0 - 16 * (len(boxes) - 1)) / len(boxes)
    y = 230
    for i, (label, value) in enumerate(boxes):
        bx = x0 + i * (bw + 16)
        d.rounded_rectangle((bx, y, bx + bw, y + 110), radius=18, fill=CARD)
        d.text((bx + 20, y + 16), value, font=_font(40, True), fill=TEXT)
        if label == "CL" and cl_png:
            # Перламутровий значок мастерства з гри замість букв «CL».
            try:
                ic = Image.open(io.BytesIO(cl_png)).convert("RGBA").resize((34, 34))
                img.paste(ic, (int(bx + 18), y + 66), ic)
                continue
            except Exception as e:  # noqa: BLE001
                logger.debug("profile_card: значок CL: %s", e)
        d.text((bx + 20, y + 70), label, font=_font(20), fill=HINT)

    # Колекція фішками, як на екрані.
    y = 370
    chips = [(f"{'Еволюції' if uk else 'Evolutions'} · {coll.get('evo', 0)}", (73, 52, 110), PURPLE),
             (f"{'Герої' if uk else 'Heroes'} · {coll.get('heroes', 0)}", (95, 76, 35), GOLD)]
    chips += [(f"{lv} · {n}", CARD, TEXT) for lv, n in (coll.get("levels") or [])[:5]]
    cx = x0
    f = _font(24, True)
    for text, bg, fg in chips:
        tw = d.textlength(text, font=f)
        if cx + tw + 32 > W - x0:
            break
        d.rounded_rectangle((cx, y, cx + tw + 32, y + 46), radius=23, fill=bg)
        d.text((cx + 16, y + 9), text, font=f, fill=fg)
        cx += tw + 44

    # Колода, що стоїть у грі.
    if sprite:
        y = 440
        d.text((x0, y), "Колода в грі" if uk else "Current deck", font=_font(24, True), fill=HINT)
        evo = {a: b for a, b in (deck.get("evo") or [])}
        size = int((W - 2 * x0 - 7 * 12) / 8)
        for i, cid in enumerate(deck.get("ids") or []):
            t = _tile(sprite, sprite_index, cid, evo.get(cid, 0), size)
            if t is not None:
                img.paste(t, (int(x0 + i * (size + 12)), y + 40), t)

    if footer:
        f = _font(22)
        d.text((x0, H - 46), clean_text(footer), font=f, fill=HINT)

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
