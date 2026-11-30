"""
📖 «Як читати аналітику» (12.10.2026, власник): аналітика → скільки це медалей за день / тиждень / 5 тижнів.

Аналітика — середні медалі за одну зіграну колоду за останні 5 тижнів КВ (0–225), тож перерахунок простий:
медалі = аналітика × колоди (4 на день, 16 на тиждень, 80 за 5 тижнів). Кольори — межами КЛАНУ
(`analytics_thresholds`), як на картинці /rating: інакше таблиця й рейтинг фарбували б те саме число по-різному.

Де видно: кнопка «📖 Як читати аналітику» під /rating (handlers_messages.analytics_scale_callback) і знімок у
гайді (`miniapp/static/guide/g-analytics-medals*.png`, `python -m clan_bot.analytics_scale`).
"""
import io

from .week_card import _font

BG, PANEL, PANEL2 = (24, 26, 31), (32, 35, 42), (38, 42, 50)
TEXT, HINT = (236, 238, 242), (150, 158, 170)
RED, YEL, GRN = (239, 68, 68), (234, 179, 8), (34, 197, 94)
MAX = 225
W, PAD, ROW_H = 1400, 50, 66
COOLDOWN_SEC = 60          # кнопка під рейтингом: не частіше разу на хвилину на чат
SHOW_SEC = 600             # картинка з поясненням у чаті живе 10 хв


def values(high):
    """Рядки таблиці: 100, 110 … 220, межа зеленого й стеля 225."""
    return sorted(set(list(range(100, 221, 10)) + [int(high), MAX]))


def _fmt(n):
    return f"{n:,}".replace(",", " ")


def _fnum(x):
    return f"{x:g}"


def render(lang="uk", thresholds=None):
    """PNG таблиці «аналітика → медалі» з межами кольорів клану (low_max, high_min)."""
    from PIL import Image, ImageDraw

    from .analytics import ANALYTICS_COLOR_HIGH_MIN, ANALYTICS_COLOR_LOW_MAX

    low, high = thresholds or (ANALYTICS_COLOR_LOW_MAX, ANALYTICS_COLOR_HIGH_MIN)
    uk = lang != "en"

    def col(a):
        return RED if a <= low else GRN if a >= high else YEL

    rows = values(high)
    H = 240 + len(rows) * ROW_H + 236
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((W // 2, 46), "Аналітика → медалі" if uk else "Analytics → medals", font=_font(46, True), fill=TEXT,
           anchor="mm")
    d.text((W // 2, 100), ("аналітика = медалі за одну колоду · скільки це, якщо зіграти всі колоди" if uk else
                           "analytics = medals per deck · how much that is if you play every deck"),
           font=_font(26), fill=HINT, anchor="mm")
    cols = [(PAD + 150, "Аналітика" if uk else "Analytics"),
            (PAD + 480, "За день · 4 колоди" if uk else "Per day · 4 decks"),
            (PAD + 830, "За тиждень · 16 колод" if uk else "Per week · 16 decks"),
            (PAD + 1150, "За 5 тижнів · 80" if uk else "5 weeks · 80")]
    y = 150
    d.rounded_rectangle((PAD, y, W - PAD, y + 62), radius=14, fill=PANEL2)
    for x, label in cols:
        d.text((x, y + 31), label, font=_font(24, True), fill=HINT, anchor="mm")
    y += 72
    for i, a in enumerate(rows):
        d.rounded_rectangle((PAD, y, W - PAD, y + ROW_H - 8), radius=12, fill=PANEL if i % 2 == 0 else PANEL2)
        cy = y + (ROW_H - 8) // 2
        for (x, _l), v in zip(cols, (str(a), _fmt(a * 4), _fmt(a * 16), _fmt(a * 80))):
            d.text((x, cy), v, font=_font(32, True), fill=col(a), anchor="mm")
        y += ROW_H
    y += 16
    lx = PAD + 10
    legend = ((RED, f"{_fnum(low)} і нижче — червона зона" if uk else f"{_fnum(low)} and below — red zone"),
              (YEL, f"між ними — жовта" if uk else "in between — yellow"),
              (GRN, f"{_fnum(high)} і вище — зелена" if uk else f"{_fnum(high)} and above — green"))
    for c, label in legend:
        d.rounded_rectangle((lx, y + 6, lx + 26, y + 32), radius=6, fill=c)
        d.text((lx + 38, y + 19), label, font=_font(24), fill=TEXT, anchor="lm")
        lx += 60 + d.textlength(label, font=_font(24)) + 20
    y += 60
    lines = (("225 — стеля: більше за одну колоду в КВ не дають. Програна колода теж приносить медалі.",
              "Аналітика рахує лише зіграні колоди: пропущені її не знижують, але медалей за тиждень тоді менше.",
              f"Приклад: аналітика {_fnum(high)} і всі 16 колод — {_fmt(int(high * 16))} медалей за тиждень.",
              "Межі кольорів клан задає сам: Налаштування → «📊 Межі аналітики». · CR Clan Helper") if uk else
             ("225 is the cap: no deck in a war earns more. A lost deck still earns medals.",
              "Analytics counts played decks only: missed ones don't lower it, but the week brings fewer medals.",
              f"Example: analytics {_fnum(high)} and all 16 decks — {_fmt(int(high * 16))} medals a week.",
              "Each clan sets its own colour lines: Settings → “📊 Analytics lines”. · CR Clan Helper"))
    for line in lines:
        d.text((PAD + 10, y), line, font=_font(22), fill=HINT)
        y += 36
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def caption(lang="uk", thresholds=None):
    """Коротке пояснення під картинкою в чаті."""
    from .analytics import ANALYTICS_COLOR_HIGH_MIN, ANALYTICS_COLOR_LOW_MAX

    low, high = thresholds or (ANALYTICS_COLOR_LOW_MAX, ANALYTICS_COLOR_HIGH_MIN)
    if lang == "en":
        return ("📖 <b>How to read analytics</b>\n"
                "Analytics is the average medals per deck over the last 5 war weeks (0–225). "
                "Medals per week = analytics × decks played (16 max).\n"
                f"🔴 up to {_fnum(low)} — risk zone · 🟡 in between — normal · 🟢 from {_fnum(high)} — good\n"
                "Missed decks don't lower it — you see them in the “Weeks” column.\n\n"
                "⚙️ These colour lines are not a game rule: each clan sets its own (default 150 / 175) — "
                "Settings → “📊 Analytics lines”, button below (staff).")
    return ("📖 <b>Як читати аналітику</b>\n"
            "Аналітика — середні медалі за одну колоду за останні 5 тижнів КВ (від 0 до 225). "
            "Медалі за тиждень = аналітика × зіграні колоди (максимум 16).\n"
            f"🔴 до {_fnum(low)} — зона ризику · 🟡 між ними — нормально · 🟢 від {_fnum(high)} — гарний показник\n"
            "Пропущені колоди аналітику не знижують — їх видно в колонці «Тижні».\n\n"
            "⚙️ Межі кольорів — не правило гри: кожен клан ставить свої (типово 150 / 175) — "
            "Налаштування → «📊 Межі аналітики», кнопка нижче (для соруків).")


if __name__ == "__main__":
    # Знімки для гайда — з типовими межами (клан може змінити їх у Налаштуваннях).
    import os

    base = os.path.join(os.path.dirname(__file__), "..", "miniapp", "static", "guide")
    for lang, name in (("uk", "g-analytics-medals.png"), ("en", "g-analytics-medals.en.png")):
        with open(os.path.join(base, name), "wb") as f:
            f.write(render(lang))
        print("ok", name)
