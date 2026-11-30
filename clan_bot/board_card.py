"""
📊 Дошка КВ для /season (05.10.2026: «скопіюй від А до Я, як у конкурента», скрін RoyaleTracker).

ОДНА картинка на весь склад (не сторінки). Фіолетова палітра. Шапка: емблема, назва, «#ТЕГ · …», чотири плитки
з підписом і смужкою (слава тижня · активність · середнє · кубки КВ), справа — плашка типу тижня й @бот.
Колонки: # · гравець (👑 топ-3 з підсвіченим рядком золото/срібло/бронза, 🔥×N, «!») · тижні сезону зліва направо
(колізей підписано, «ЗАРАЗ» останнім) · «ЗА СЕЗОН» з медаллю й смужкою. У клітинці — 🔥 (3000+) і ✅ (16/16 колод).
Іконки малюємо фігурами: емодзі-шрифту на сервері немає (перевірено 05.10.2026).
"""
import io

from .profile_card import _font, clean_text

# Кольори — з аватарки бота (05.10.2026): глибокий синій фон, королівський синій, золото корони.
BG = (9, 17, 36)
ROW = (19, 32, 60)
ROW2 = (14, 25, 48)
TEXT = (240, 245, 255)
HINT = (150, 170, 205)
PURPLE = (110, 175, 255)        # акцент (назва змінної лишилась від фіолетової версії)
LINE = (38, 56, 92)
TILE = (15, 28, 54)
TILE_BORDER = (52, 92, 165)
GOLD = (245, 196, 80)
SILVER = (190, 198, 212)
BRONZE = (205, 140, 90)
OK = (60, 200, 120)
FIRE = (255, 140, 40)
FIRE_IN = (255, 220, 90)
WARN = (235, 70, 90)
CELL_LO = (28, 56, 112)
CELL_HI = (58, 138, 245)
EMPTY = (15, 26, 47)
STAR_FAME = 3000
FULL_DECKS = 16
HEAT_LO = 1000
HEAT_HI = 3600
ROW_H = 40
PAD = 34


def _num(v):
    return f"{int(v):,}".replace(",", " ")


def _name(v):
    import re

    return clean_text(re.sub(r"</?c\d*>", "", str(v or "")))


def _mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _center(d, box, text, font, fill):
    x0, y0, x1, y1 = box
    w = d.textlength(text, font=font)
    d.text((x0 + (x1 - x0 - w) / 2, y0 + (y1 - y0 - font.size) / 2 - 2), text, font=font, fill=fill)


def _fit(d, text, font, width):
    if d.textlength(text, font=font) <= width:
        return text
    while text and d.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


# --- іконки фігурами ---------------------------------------------------------------------------------------------
def flame(d, x, y, s=14):
    d.polygon([(x + s * .5, y), (x + s * .95, y + s * .55), (x + s * .8, y + s), (x + s * .2, y + s),
               (x + s * .05, y + s * .55), (x + s * .3, y + s * .35)], fill=FIRE)
    d.ellipse((x + s * .3, y + s * .5, x + s * .7, y + s * .95), fill=FIRE_IN)


def check(d, x, y, s=15):
    d.ellipse((x, y, x + s, y + s), fill=OK)
    d.line([(x + s * .25, y + s * .52), (x + s * .43, y + s * .7), (x + s * .76, y + s * .32)], fill=(255, 255, 255),
           width=max(2, s // 7))


def crown(d, x, y, s=16, col=GOLD):
    d.polygon([(x, y + s * .3), (x + s * .25, y + s * .6), (x + s * .5, y), (x + s * .75, y + s * .6),
               (x + s, y + s * .3), (x + s * .9, y + s * .85), (x + s * .1, y + s * .85)], fill=col)


def medal(d, x, y, s=16):
    d.polygon([(x + s * .25, y), (x + s * .45, y), (x + s * .55, y + s * .45), (x + s * .35, y + s * .45)], fill=(80, 140, 255))
    d.polygon([(x + s * .55, y), (x + s * .75, y), (x + s * .65, y + s * .45), (x + s * .45, y + s * .45)], fill=WARN)
    d.ellipse((x + s * .2, y + s * .38, x + s * .8, y + s * .98), fill=GOLD)


def warn(d, x, y, s=15):
    d.polygon([(x + s / 2, y), (x + s, y + s / 2), (x + s / 2, y + s), (x, y + s / 2)], fill=WARN)
    _center(d, (x, y, x + s, y + s), "!", _font(int(s * .75), True), (255, 255, 255))


# --- малювання ---------------------------------------------------------------------------------------------------
PAGE_SPLIT = 26      # більше — ділимо навпіл: висока картинка в Telegram стискається й стає дрібною


def render_pages(clan_name, clan_tag, subtitle, columns, rows, tiles, **kw):
    """Склад до PAGE_SPLIT — одна картинка; більше — дві рівні половини з тією ж шапкою («стор. 1/2»)."""
    if len(rows) <= PAGE_SPLIT:
        return [render(clan_name, clan_tag, subtitle, columns, rows, tiles, **kw)]
    half = (len(rows) + 1) // 2
    max_total = max([int(r.get("total") or 0) for r in rows] + [1])
    uk = kw.get("lang", "uk") != "en"
    out = []
    for n, chunk in enumerate((rows[:half], rows[half:]), 1):
        sub = f"{subtitle} · {'стор.' if uk else 'page'} {n}/2"
        out.append(render(clan_name, clan_tag, sub, columns, chunk, tiles, start_idx=1 + (n - 1) * half,
                          max_total=max_total, **kw))
    return out


def render(clan_name, clan_tag, subtitle, columns, rows, tiles, pill=None, bot_name=None, badge=None,
           total_label="ЗА СЕЗОН", lang="uk", start_idx=1, max_total=None):
    """
    columns: [{"label": "136-3", "kind": "now"|"colo"|"river"}] — зліва направо (від 1-го тижня, поточний останнім).
    rows: [{"name", "cells": [(fame, decks)|None], "total", "warn": bool}] — уже відсортовані.
    tiles: [(підпис, значення, підпис-малий або "", частка 0..1 або None)].
    Повертає BytesIO PNG.

    Свій вигляд (06.10.2026 — «не точ-в-точ як у конкурента»): плитки — окремою смугою на всю ширину під назвою;
    «За сезон» — одразу після ніка, зі смужкою-заливкою; тижні — «Тиждень N», темні клітинки з відтінком і
    смужкою знизу за славою, іконки всередині праворуч; місце — у квадратику; легенда — у плашці.
    """
    from PIL import Image, ImageDraw

    uk = lang != "en"
    num_w, name_w, total_w = 52, 286, 160
    fixed = PAD * 2 + num_w + name_w + total_w
    n = max(1, len(columns))
    width = max(1200, fixed + 132 * n)
    cell_w = min(260, (width - fixed) // n)
    head_h, strip_h, cols_h, legend_h = 96, 86, 58, 64
    top = head_h + strip_h
    height = top + cols_h + ROW_H * len(rows) + legend_h + 10
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)

    # шапка: емблема, назва й підпис зліва; тип тижня й @бот праворуч
    x = PAD
    if badge:
        try:
            b = Image.open(io.BytesIO(badge)).convert("RGBA").resize((64, 64))
            img.paste(b, (x, 20), b)
            x += 78
        except Exception:  # noqa: BLE001
            pass
    pill_w = 210 if (pill or bot_name) else 0
    room = width - PAD - pill_w - 20 - x
    d.text((x, 22), _fit(d, _name(clan_name) or f"#{clan_tag}", _font(32, True), room), font=_font(32, True), fill=TEXT)
    d.text((x, 62), _fit(d, subtitle, _font(17, True), room), font=_font(17, True), fill=HINT)
    if pill_w:
        px0 = width - PAD - pill_w
        if pill:
            d.rounded_rectangle((px0, 20, px0 + pill_w, 52), radius=16, fill=_mix(BG, GOLD, 0.16), outline=GOLD, width=1)
            _center(d, (px0, 20, px0 + pill_w, 52), pill, _font(16, True), GOLD)
        if bot_name:
            _center(d, (px0, 58, px0 + pill_w, 78), f"@{bot_name}", _font(13, True), HINT)

    # смуга плиток на всю ширину
    gap = 12
    tw = (width - PAD * 2 - gap * (len(tiles) - 1)) / max(1, len(tiles))
    tx = PAD
    ty0, ty1 = head_h, head_h + strip_h - 18
    for label, value, small, frac in tiles:
        d.rounded_rectangle((tx, ty0, tx + tw, ty1), radius=10, fill=TILE, outline=TILE_BORDER, width=1)
        d.rounded_rectangle((tx, ty0 + 10, tx + 4, ty1 - 10), radius=2, fill=GOLD)
        d.text((tx + 16, ty0 + 9), label.upper(), font=_font(11, True), fill=HINT)
        d.text((tx + 16, ty0 + 27), value, font=_font(25, True), fill=TEXT)
        if small:
            sw = d.textlength(small, font=_font(12, True))
            d.text((tx + tw - 14 - sw, ty0 + 38), small, font=_font(12, True), fill=PURPLE)
        if frac is not None:
            d.rounded_rectangle((tx + 16, ty1 - 10, tx + tw - 14, ty1 - 7), radius=2, fill=LINE)
            d.rounded_rectangle((tx + 16, ty1 - 10, tx + 16 + (tw - 30) * max(0.0, min(1.0, frac)), ty1 - 7),
                                radius=2, fill=PURPLE)
        tx += tw + gap

    # заголовки колонок
    hy = top
    d.text((PAD + 6, hy + 30), "#", font=_font(13, True), fill=HINT)
    d.text((PAD + num_w, hy + 30), "ГРАВЕЦЬ" if uk else "MEMBER", font=_font(13, True), fill=HINT)
    tot_x = PAD + num_w + name_w
    _center(d, (tot_x, hy + 28, tot_x + total_w - 8, hy + 48), total_label, _font(13, True), GOLD)
    cx = tot_x + total_w
    for c in columns:
        tag = {"now": ("ЗАРАЗ" if uk else "NOW"), "colo": ("КОЛІЗЕЙ" if uk else "COLOSSEUM")}.get(c["kind"], "")
        if tag:
            _center(d, (cx, hy + 8, cx + cell_w, hy + 26), tag, _font(11, True), GOLD if c["kind"] == "now" else PURPLE)
        wk = str(c["label"]).split("-")[-1]
        _center(d, (cx, hy + 28, cx + cell_w, hy + 48), f"{'ТИЖДЕНЬ' if uk else 'WEEK'} {wk}", _font(13, True),
                GOLD if c["kind"] == "now" else HINT)
        cx += cell_w
    d.line((PAD, hy + cols_h - 4, width - PAD, hy + cols_h - 4), fill=LINE, width=1)

    # рядки
    y = top + cols_h
    podium = {1: GOLD, 2: SILVER, 3: BRONZE}
    max_total = max_total or max([int(r.get("total") or 0) for r in rows] + [1])
    for k, r in enumerate(rows):
        place = start_idx + k
        ry0, ry1 = y + 3, y + ROW_H - 3
        base = ROW if k % 2 == 0 else ROW2
        pc = podium.get(place)
        # місце — у квадратику
        nb = (PAD, ry0, PAD + num_w - 8, ry1)
        d.rounded_rectangle(nb, radius=7, fill=_mix(base, pc, 0.35) if pc else base)
        _center(d, nb, str(place), _font(16, True), pc or PURPLE)
        # нік
        name_box = (PAD + num_w, ry0, PAD + num_w + name_w - 8, ry1)
        d.rounded_rectangle(name_box, radius=7, fill=base)
        nx = name_box[0] + 12
        if pc:
            d.rounded_rectangle((name_box[0], ry0 + 4, name_box[0] + 4, ry1 - 4), radius=2, fill=pc)
            crown(d, nx, ry0 + 9, 16, pc)
            nx += 22
        stars = sum(1 for c in r.get("cells") or [] if c and c[0] >= STAR_FAME)
        right = 50 if stars else 0
        nm_w = name_box[2] - 10 - nx - right - (20 if r.get("warn") else 0)
        nm = _fit(d, _name(r.get("name")) or "?", _font(17, True), nm_w)
        d.text((nx, ry0 + 7), nm, font=_font(17, True), fill=TEXT)
        if r.get("warn"):
            warn(d, nx + d.textlength(nm, font=_font(17, True)) + 6, ry0 + 10, 14)
        if stars:
            flame(d, name_box[2] - 46, ry0 + 9, 14)
            d.text((name_box[2] - 30, ry0 + 10), f"x{stars}", font=_font(13, True), fill=TEXT)
        # за сезон — заливка смужкою за часткою від лідера
        tot = int(r.get("total") or 0)
        tb = (tot_x, ry0, tot_x + total_w - 8, ry1)
        d.rounded_rectangle(tb, radius=7, fill=TILE, outline=_mix(TILE, pc, 0.6) if pc else TILE_BORDER, width=1)
        fw = (tb[2] - tb[0] - 2) * tot / max_total
        if fw > 8:
            d.rounded_rectangle((tb[0] + 1, ry0 + 1, tb[0] + 1 + fw, ry1 - 1), radius=6, fill=_mix(TILE, CELL_HI, 0.38))
        _center(d, tb, _num(tot), _font(18, True), TEXT)
        # тижні
        cx = tot_x + total_w
        cells = r.get("cells") or []
        for i, c in enumerate(columns):
            cell = cells[i] if i < len(cells) else None
            box = (cx + 4, ry0, cx + cell_w - 4, ry1)
            if not cell or (not cell[0] and not cell[1]):
                d.rounded_rectangle(box, radius=6, fill=EMPTY)
                _center(d, box, "—", _font(15, True), HINT)
            else:
                fame, decks = int(cell[0]), int(cell[1] or 0)
                t = max(0.0, min(1.0, (fame - HEAT_LO) / float(HEAT_HI - HEAT_LO)))
                d.rounded_rectangle(box, radius=6, fill=_mix(ROW, CELL_HI, 0.12 + 0.42 * t))
                bw = (box[2] - box[0] - 12) * min(1.0, fame / float(HEAT_HI))
                d.rounded_rectangle((box[0] + 6, ry1 - 5, box[0] + 6 + bw, ry1 - 3), radius=1,
                                    fill=GOLD if fame >= STAR_FAME else PURPLE)
                d.text((box[0] + 12, ry0 + 7), str(fame), font=_font(16, True), fill=TEXT)
                ix = box[2] - 20
                if decks >= FULL_DECKS and c["kind"] != "now":
                    check(d, ix, ry0 + 9, 14)
                    ix -= 18
                if fame >= STAR_FAME:
                    flame(d, ix, ry0 + 9, 13)
            cx += cell_w
        y += ROW_H

    # легенда — у плашці
    ly0, ly1 = y + 14, y + 14 + 36
    d.rounded_rectangle((PAD, ly0, width - PAD, ly1), radius=10, fill=TILE)
    items = [(crown, "корона = топ-3" if uk else "crown = top 3"), (flame, "вогник = 3 000+" if uk else "flame = 3 000+"),
             (check, "галочка = 16/16 колод" if uk else "check = 16/16 decks"),
             (warn, "! = 0 у минулих КВ" if uk else "! = 0 in past wars")]
    total_lw = sum(22 + d.textlength(t, font=_font(14, True)) for _i, t in items) + 34 * (len(items) - 1)
    lx = (width - total_lw) / 2
    for icon, txt in items:
        icon(d, lx, ly0 + 11, 15)
        lx += 22
        d.text((lx, ly0 + 10), txt, font=_font(14, True), fill=HINT)
        lx += d.textlength(txt, font=_font(14, True)) + 34
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    out.seek(0)
    return out
