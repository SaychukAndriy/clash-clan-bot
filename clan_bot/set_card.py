"""
Картинка КВ-сету для «📤 Поділитися» (08.10.2026, власник: «чи може він робити фото»).

Чотири (або менше) колоди рядками — назва й вісім карток з еволюціями/героями, як у застосунку. Іде
фото-повідомленням разом із кнопками копіювання колод (miniapp/app.py, /api/decks/share_set): людина
бачить сет, ще не відкривши бота.
"""
import io

from .week_card import ACC, BG, HINT, PAD, PANEL, TEXT, _font, _uk, game_order

W = 1000
TILE = 100
GAP = 12


def _grey(tile, dark):
    """Сіра картка, як .dk-off / .dk-dim у застосунку: картки немає (dark) чи еволюції/героя не відкрито."""
    from PIL import Image, ImageEnhance

    alpha = tile.getchannel("A")
    g = ImageEnhance.Brightness(tile.convert("L").convert("RGB")).enhance(0.45 if dark else 0.75)
    g = g.convert("RGBA")
    g.putalpha(alpha)
    return g


def render(decks, lang="uk", sprite=None, index=None, catalog=None, levels=None, title=None, sub=None,
           miss=None, for_name=None):
    """
    PNG. `decks` — [{ids, evo, name}] (уже перевірені miniapp.app.clean_shared_decks).
    `levels` — {картка: рівень} гравця, під якого складали («👤 Я ▾»): кружечок із рівнем на кожній картці,
    як у застосунку (16 — золотий). Немає — без рівнів.
    `miss` — {картка: 1 немає картки | 2 еволюції/героя не відкрито} того самого гравця: такі картки сірі
    (власник, 21.10.2026: «еволюція Electro Giant показує, що є, хоча насправді немає»).
    `for_name` — під чию прокачку складали: «під прокачку <нік>» одразу після заголовка.
    """
    from PIL import Image, ImageDraw

    from .profile_card import _tile, clean_text

    uk = _uk(lang)
    th = int(TILE * index["h"] / index["w"]) if index else int(TILE * 1.2)
    row_h = 44 + th + 22
    H = 120 + len(decks) * row_h + 30
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    n = len(decks)
    # title/sub — для рубрик каналу (clan_bot/channel_rubrics.py): «НЕДООЦІНЕНИЙ СЕТ ТИЖНЯ», нік і сила.
    d.text((PAD, 34), title or ("КВ-СЕТ · CR CLAN HELPER" if uk else "CW SET · CR CLAN HELPER"),
           font=_font(22, True), fill=ACC)
    if sub is None:
        sub = ((f"{n} колоди" if 2 <= n <= 4 else f"{n} колода") if uk else f"{n} deck{'s' if n > 1 else ''}")
        if n == 4:
            sub += " · 32 різні картки" if uk else " · 32 different cards"
        if for_name:
            sub = (f"під прокачку {clean_text(for_name)[:24]} · " if uk else
                   f"for {clean_text(for_name)[:24]}'s cards · ") + sub
    d.text((PAD, 66), sub, font=_font(24), fill=HINT)

    y = 120
    d.rounded_rectangle((PAD - 16, y - 12, W - PAD + 16, y + n * row_h), radius=24, fill=PANEL)
    left = (W - (8 * TILE + 7 * GAP)) // 2
    for k, dk in enumerate(decks):
        yy = y + k * row_h
        name = clean_text(dk.get("name") or "") or (f"Колода {k + 1}" if uk else f"Deck {k + 1}")
        d.text((left, yy + 4), f"{k + 1}. {name}"[:48], font=_font(24, True), fill=TEXT)
        evo = {int(a): int(b) for a, b in (dk.get("evo") or [])}
        for i, cid in enumerate(game_order(dk["ids"][:8], dk.get("evo"), catalog or {})):
            t = _tile(sprite, index, cid, evo.get(int(cid), 0), TILE) if sprite is not None and index else None
            m = (miss or {}).get(int(cid))
            if t is not None and m in (1, 2):
                t = _grey(t, m == 1)
            if t is not None:
                img.paste(t, (left + i * (TILE + GAP), yy + 44), t)
            lvl = (levels or {}).get(int(cid))
            if lvl:
                cx, cy, r = left + i * (TILE + GAP) + TILE - 16, yy + 44 + th - 12, 20
                top = int(lvl) >= 16
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(240, 195, 90) if top else (18, 30, 46),
                          outline=(255, 255, 255) if top else (90, 200, 255), width=3)
                d.text((cx, cy), str(lvl), font=_font(20, True), fill=(26, 26, 26) if top else TEXT, anchor="mm")
        if k < n - 1:
            d.line((left, yy + row_h - 6, W - left, yy + row_h - 6), fill=BG, width=2)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
