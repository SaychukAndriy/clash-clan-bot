"""
📊 Картинка сезону для /season (05.10.2026: «як у RoyaleTracker, тільки у власному стилі»).

Шапка — емблема, назва, «#ТЕГ · сезон N · стор. X/Y» і чотири плитки (слава за сезон, активність цього тижня,
середнє на гравця, кубки КВ). Таблиця — # · гравець · «Зараз» (живий тиждень) · тижні сезону від свіжого до
старшого · «За сезон» зі смужкою. Позначки (лише гліфи DejaVu — емодзі шрифт не має):
♛ — топ-3 за сезон, ★ — 3000+ слави за тиждень (біля ніку ★×N — скільки таких тижнів), ✓ — 16/16 колод.
Колір клітинки — від слави (0…3600). Малюємо PIL-ом, як картку профілю (`profile_card`).
"""
import io

from .profile_card import BG, CARD, GOLD, HINT, TEXT, _font, clean_text

ROWS_PER_PAGE = 80          # одна картинка на весь склад (05.10.2026: «не розділяй на 2 смс»)
STAR_FAME = 3000
FULL_DECKS = 16
HEAT_MAX = 3600
ACCENT = (64, 110, 196)
OK = (75, 208, 122)
ROW_H = 40
PAD = 30


def _name(v):
    """Нік без кольорових кодів гри («<c4>ФюрерSS» → «ФюрерSS») і без емодзі."""
    import re

    return clean_text(re.sub(r"</?c\d*>", "", str(v or "")))


def _num(v):
    return f"{int(v):,}".replace(",", " ")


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


def tiles_for(rows, clan_head=None, current=None, roster=None, lang="uk"):
    """Чотири плитки шапки: [(підпис, значення)]. roster — множина тегів ТЕПЕРІШНЬОГО складу: у списку гонки
    є й ті, хто вийшов посеред тижня, і без цього активність перевалювала б за 100%."""
    uk = lang != "en"
    total = sum(int(r.get("total") or 0) for r in rows)
    avg = int(round(total / len(rows))) if rows else 0
    out = [("Слава за сезон" if uk else "Season fame", _num(total))]
    if current is not None and roster:
        active = sum(1 for t, (_f, d) in current.items() if d and t in roster)
        out.append(("Активність" if uk else "Activity", f"{round(active / len(roster) * 100)}%"))
    else:
        out.append(("Гравців" if uk else "Players", str(len(rows))))
    out.append(("Сер. на гравця" if uk else "Avg / player", _num(avg)))
    cw = (clan_head or {}).get("war_trophies")
    out.append(("Кубки КВ" if uk else "War trophies", _num(cw) if cw else "—"))
    return out


def render_page(clan_name, clan_tag, season_id, rows, week_labels, has_current, tiles, page, pages,
                start_idx=1, top3=(), max_total=1, badge=None, lang="uk"):
    """Одна сторінка PNG. rows: [{name, total, weeks: [(fame, decks)|None] (свіжі першими), cur: (f, d)|None}]."""
    from PIL import Image, ImageDraw

    uk = lang != "en"
    name_w, num_w, cell_w, total_w = 330, 46, 112, 190
    cols = (["now"] if has_current else []) + list(range(len(week_labels)))
    width = PAD * 2 + num_w + name_w + cell_w * len(cols) + total_w + 8
    width = max(width, 1240)      # шапка: назва зліва + чотири плитки справа мусять не налазити
    head_h, cols_h, legend_h = 170, 50, 50
    height = head_h + cols_h + ROW_H * len(rows) + legend_h + PAD
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)

    # --- шапка ---------------------------------------------------------------------------------------------
    x = PAD
    if badge:
        try:
            b = Image.open(io.BytesIO(badge)).convert("RGBA").resize((86, 86))
            img.paste(b, (x, 28), b)
            x += 100
        except Exception:  # noqa: BLE001 — без емблеми шапка однаково читається
            pass
    tw, tx = 170, width - PAD - 4 * 170 - 3 * 12
    room = tx - x - 20
    d.text((x, 30), _fit(d, _name(clan_name) or f"#{clan_tag}", _font(38, True), room), font=_font(38, True), fill=TEXT)
    sub = f"#{clan_tag} · {'сезон' if uk else 'season'} {season_id}"
    if pages > 1:
        sub += f" · {'стор.' if uk else 'page'} {page}/{pages}"
    d.text((x, 82), _fit(d, sub, _font(20), room), font=_font(20), fill=HINT)
    for label, value in tiles:
        d.rounded_rectangle((tx, 26, tx + tw, 104), radius=14, fill=CARD)
        d.text((tx + 14, 36), label.upper(), font=_font(13, True), fill=HINT)
        d.text((tx + 14, 60), value, font=_font(28, True), fill=TEXT)
        tx += tw + 12
    d.line((PAD, head_h - 30, width - PAD, head_h - 30), fill=(60, 72, 88), width=2)

    # --- заголовки колонок ---------------------------------------------------------------------------------
    y = head_h - 20
    d.text((PAD + 6, y + 16), "#", font=_font(15, True), fill=HINT)
    d.text((PAD + num_w, y + 16), ("ГРАВЕЦЬ" if uk else "PLAYER"), font=_font(15, True), fill=HINT)
    cx = PAD + num_w + name_w
    for c in cols:
        label = ("ЗАРАЗ" if uk else "NOW") if c == "now" else week_labels[c]
        _center(d, (cx, y + 4, cx + cell_w, y + cols_h - 6), label, _font(15, True), GOLD if c == "now" else HINT)
        cx += cell_w
    _center(d, (cx, y + 4, cx + total_w, y + cols_h - 6), ("ЗА СЕЗОН" if uk else "SEASON"), _font(15, True), HINT)

    # --- рядки ---------------------------------------------------------------------------------------------
    y = head_h + cols_h - 20
    for k, r in enumerate(rows):
        place = start_idx + k
        ry0, ry1 = y + 3, y + ROW_H - 3
        stripe = CARD if k % 2 == 0 else _mix(BG, CARD, 0.55)
        d.rounded_rectangle((PAD, ry0, PAD + num_w + name_w - 8, ry1), radius=9,
                            fill=_mix(stripe, GOLD, 0.18) if place in top3 else stripe)
        d.text((PAD + 8, ry0 + 7), str(place), font=_font(18, True), fill=GOLD if place in top3 else HINT)
        nx = PAD + num_w
        if place in top3:
            d.text((nx, ry0 + 5), "♛", font=_font(20, True), fill=GOLD)
            nx += 26
        stars = sum(1 for w in (r.get("weeks") or []) + [r.get("cur")] if w and w[0] >= STAR_FAME)
        star_txt = f"★×{stars}" if stars else ""
        star_w = d.textlength(star_txt, font=_font(14, True)) + 10 if star_txt else 0
        nm = _fit(d, _name(r.get("name")) or "?", _font(18, True), PAD + num_w + name_w - 16 - nx - star_w)
        d.text((nx, ry0 + 6), nm, font=_font(18, True), fill=TEXT)
        if star_txt:
            d.text((PAD + num_w + name_w - 14 - star_w + 6, ry0 + 9), star_txt, font=_font(14, True), fill=GOLD)
        cx = PAD + num_w + name_w
        for c in cols:
            w = r.get("cur") if c == "now" else ((r.get("weeks") or [None] * len(week_labels))[c]
                                                 if c < len(r.get("weeks") or []) else None)
            box = (cx + 3, ry0, cx + cell_w - 3, ry1)
            if not w or not w[0]:
                d.rounded_rectangle(box, radius=8, fill=_mix(BG, CARD, 0.4))
                _center(d, box, "—", _font(16), HINT)
            else:
                fame, decks = int(w[0]), int(w[1] or 0)
                d.rounded_rectangle(box, radius=8, fill=_mix(CARD, ACCENT, fame / HEAT_MAX))
                _center(d, box, _num(fame), _font(17, True), TEXT)
                if fame >= STAR_FAME:
                    d.text((box[2] - 15, box[1] + 1), "★", font=_font(12, True), fill=GOLD)
                if decks >= FULL_DECKS:
                    d.text((box[2] - 16, box[3] - 17), "✓", font=_font(14, True), fill=OK)
            cx += cell_w
        tot = int(r.get("total") or 0)
        tb = (cx + 8, ry0, cx + total_w - 4, ry1)
        _center(d, (tb[0], tb[1] - 4, tb[2], tb[3] - 4), _num(tot), _font(19, True), TEXT)
        bar_w = (tb[2] - tb[0] - 16) * (tot / max_total if max_total else 0)
        d.rounded_rectangle((tb[0] + 8, tb[3] - 6, tb[2] - 8, tb[3] - 2), radius=2, fill=(52, 62, 78))
        if bar_w > 0:
            d.rounded_rectangle((tb[0] + 8, tb[3] - 6, tb[0] + 8 + bar_w, tb[3] - 2), radius=2, fill=GOLD)
        y += ROW_H

    # --- легенда -------------------------------------------------------------------------------------------
    ly = y + 14
    parts = ([("♛", GOLD, "топ-3 сезону"), ("★", GOLD, f"{_num(STAR_FAME)}+ слави за тиждень"),
              ("✓", OK, "16/16 колод")] if uk else
             [("♛", GOLD, "season top 3"), ("★", GOLD, f"{_num(STAR_FAME)}+ fame a week"), ("✓", OK, "16/16 decks")])
    lx = PAD
    for g, col, txt in parts:
        d.text((lx, ly), g, font=_font(16, True), fill=col)
        lx += 22
        d.text((lx, ly + 1), txt, font=_font(15), fill=HINT)
        lx += d.textlength(txt, font=_font(15)) + 30
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    out.seek(0)
    return out


def render_pages(clan_name, clan_tag, season_id, rows, week_labels, current=None, clan_head=None, badge=None,
                 roster=None, lang="uk"):
    """rows уже відсортовані за total. Повертає [BytesIO]."""
    if not rows:
        return []
    tiles = tiles_for(rows, clan_head, current, roster, lang)
    top3 = {i + 1 for i, r in enumerate(rows[:3]) if int(r.get("total") or 0) > 0}
    max_total = max(int(r.get("total") or 0) for r in rows) or 1
    chunks = [rows[i:i + ROWS_PER_PAGE] for i in range(0, len(rows), ROWS_PER_PAGE)]
    return [render_page(clan_name, clan_tag, season_id, ch, week_labels, current is not None, tiles, n, len(chunks),
                        start_idx=1 + (n - 1) * ROWS_PER_PAGE, top3=top3, max_total=max_total, badge=badge, lang=lang)
            for n, ch in enumerate(chunks, 1)]
