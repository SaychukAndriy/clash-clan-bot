"""
Особиста аналітика КВ для тижневих повідомлень у приват (02.10.2026, «допиляти звіт, зробити персональним»).

Понеділок (weekly_digest) і середа (war_set_post) беруть звідси одне й те саме, щоб цифри не розходились:
- тренд слави на колоду за останні тижні (наш архів тижнів, clan_bot/cw_week_archive.py);
- оцінка середнього за межами САМОГО клану (analytics_thresholds — ті самі кольори, що в аналітиці);
- скільки колод пропущено і скільки слави це коштувало клану;
- особистий рекорд;
- одна порада — найважливіша, а не список;
- (середа) розбір власних КВ-колод з останніх боїв: яка тягне, яку варто замінити.

Усе — чисті функції над даними, без мережі: тестуються без підмін.
"""
import html

TREND_WEEKS = 5
WEAK_DECK_MIN = 3        # від скількох вирішених боїв колоду вже можна судити
WEAK_DECK_WR = 40        # нижче — «варто замінити»
GOOD_DECK_WR = 60


def _uk(lang):
    return lang != "en"


def _fmt(x):
    return f"{x:.0f}" if x == int(x) else f"{x:.1f}"


def _decks_uk(n):
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return f"{n} колоду"
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return f"{n} колоди"
    return f"{n} колод"


def player_weeks(rows, tag):
    """[(слава на колоду, колоди, слава, середня клану, колізей)] від найсвіжішого — лише тижні, де гравець грав."""
    out = []
    for r in rows or []:
        if r.get("players") is None:
            continue
        me = next((x for x in r["players"] if x.get("t") == tag), None)
        if not me:
            continue
        d, f = int(me.get("d") or 0), int(me.get("f") or 0)
        if not d:
            continue
        out.append((f / d, d, f, float(r.get("fame_per_deck") or 0), bool(r.get("is_colosseum"))))
    return out


def zone(value, thresholds, lang):
    low, high = thresholds
    if value <= low:
        return "🔴 зона ризику" if _uk(lang) else "🔴 risk zone"
    if value >= high:
        return "🟢 гарний показник" if _uk(lang) else "🟢 good"
    return "🟡 нормальний показник" if _uk(lang) else "🟡 normal"


def trend_lines(weeks, thresholds, lang):
    """«📈 За 5 тижнів: 162 → … → 196 · середнє 175 — 🟢 гарний» + рекорд. weeks — від найсвіжішого."""
    uk = _uk(lang)
    if len(weeks) < 2:
        return []
    last = weeks[:TREND_WEEKS]
    seq = " → ".join(_fmt(round(w[0])) for w in reversed(last))
    avg = sum(w[2] for w in last) / max(1, sum(w[1] for w in last))
    lines = [(f"📈 Слава на колоду за {len(last)} тиж.: {seq}" if uk else
              f"📈 Fame per deck over {len(last)} wks: {seq}"),
             (f"Середнє {_fmt(round(avg, 1))} — {zone(avg, thresholds, lang)}" if uk else
              f"Average {_fmt(round(avg, 1))} — {zone(avg, thresholds, lang)}")]
    if len(weeks) >= 3 and weeks[0][0] >= max(w[0] for w in weeks) and weeks[0][1] >= 8:
        lines.append(f"🏅 Найкращий твій тиждень за {len(weeks)} у нашому архіві!" if uk else
                     f"🏅 Your best week of the {len(weeks)} in our archive!")
    return lines


def missed_line(weeks, lang):
    """Скільки колод пропущено минулого тижня і скільки слави це коштувало (за ТВОЄЮ славою на колоду)."""
    if not weeks:
        return None
    fpd, d, _f, _clan, _colo = weeks[0]
    miss = max(0, 16 - d)
    if not miss:
        return None
    cost = f"{int(round(miss * fpd, -1)):,}".replace(",", " ")
    return (f"🕳 Пропущено {_decks_uk(miss)} — це ≈{cost} слави, яких не дістав клан" if _uk(lang) else
            f"🕳 Missed {miss} decks — about {cost} fame the clan didn't get")


def advice(weeks, thresholds, lang, wednesday=False):
    """ОДНА порада — найважливіша для цього гравця зараз. У середу сет уже в цьому ж повідомленні."""
    uk = _uk(lang)
    if not weeks:
        return None
    fpd, d, _f, clan_avg, _colo = weeks[0]
    low, high = thresholds
    if d < 12:
        return ("💡 Головне на цей тиждень — 4/4 щодня. Навіть слабша колода дає клану більше, ніж пропущена." if uk else
                "💡 This week's focus: 4/4 every day. Even a weaker deck gives the clan more than a missed one.")
    if fpd <= low or (clan_avg and fpd < clan_avg - 10):
        if wednesday:
            return ("💡 Твої колоди дають менше слави, ніж у середньому в клані — саме час замінити слабшу: "
                    "нижче сет із мети, найближчий до твоїх карток." if uk else
                    "💡 Your decks earn less fame than the clan average — time to replace the weakest: below is the "
                    "meta set closest to your cards.")
        return ("💡 Твої колоди дають менше слави, ніж у середньому в клані. У середу бот підбере тобі сет із мети — "
                "спробуй замінити слабшу колоду." if uk else
                "💡 Your decks earn less fame than the clan average. On Wednesday the bot will pick you a set from "
                "the meta — try replacing the weakest deck.")
    if d == 16 and fpd >= high:
        return ("💪 16/16 і показник вище межі клану — ти тягнеш клан. Так тримати!" if uk else
                "💪 16/16 and above the clan's line — you carry the clan. Keep it up!")
    if d < 16:
        return ("💡 Ще трохи — і буде 16/16: кожна колода дає клану ≈" + _fmt(round(fpd)) + " слави." if uk else
                "💡 Almost there — 16/16 next: each deck brings the clan ≈" + _fmt(round(fpd)) + " fame.")
    return None


def last_week_line(rows, tag, lang):
    """«📊 Минулий тиждень: 12/16 · 195.8 на колоду — вище за клан (170.9) · місце 36 з 51» або None."""
    uk = _uk(lang)
    row = next((r for r in rows or [] if r.get("players") is not None), None)
    me = next((x for x in (row or {}).get("players") or [] if x.get("t") == tag), None)
    if not me or not int(me.get("d") or 0):
        return None
    d, f = int(me["d"]), int(me.get("f") or 0)
    mine, clan = round(f / d, 1), float(row.get("fame_per_deck") or 0)
    ranked = sorted(row["players"], key=lambda x: -int(x.get("f") or 0))
    place = next((i for i, x in enumerate(ranked, 1) if x.get("t") == tag), None)
    cmp = ("вище за клан" if mine > clan else "нижче за клан" if mine < clan else "як у клану") if uk else \
        ("above the clan" if mine > clan else "below the clan" if mine < clan else "same as the clan")
    return (f"📊 Минулий тиждень: {d}/16 · {_fmt(mine)} на колоду — {cmp} ({_fmt(clan)}) · місце {place} з {len(ranked)}"
            if uk else
            f"📊 Last week: {d}/16 · {_fmt(mine)} per deck — {cmp} ({_fmt(clan)}) · place {place} of {len(ranked)}")


def deck_name(ids, catalog):
    """Як у застосунку: дві найдорожчі картки."""
    def cost(i):
        c = catalog.get(str(i)) or []
        return c[1] if len(c) > 1 and c[1] is not None else -1

    xs = sorted(ids or [], key=lambda i: -cost(i))
    names = [(catalog.get(str(i)) or [str(i)])[0] for i in xs[:2]]
    return " + ".join(names) if names else "?"


def deck_review_lines(own_decks, catalog, lang):
    """
    Розбір власних КВ-колод з останніх боїв (archive/deck_meta/own): перемоги з вирішених боїв.
    Дуелі в журналі склеєні й переможця окремої колоди не мають — тому дивимось лише «вирішені».
    """
    uk = _uk(lang)
    rows = []
    for dk in own_decks or []:
        dec, wins = int(dk.get("decided") or 0), int(dk.get("wins") or 0)
        if not dec:
            continue
        wr = round(wins / dec * 100)
        mark = ""
        if dec >= WEAK_DECK_MIN and wr < WEAK_DECK_WR:
            mark = " ⚠️ варто замінити" if uk else " ⚠️ worth replacing"
        elif dec >= WEAK_DECK_MIN and wr >= GOOD_DECK_WR:
            mark = " ✅ тягне" if uk else " ✅ strong"
        rows.append((dec, f"• {html.escape(deck_name(dk.get('ids'), catalog))} — {wins} з {dec} ({wr}%){mark}"))
    if not rows:
        return []
    rows.sort(key=lambda r: -r[0])
    head = "🃏 Твої КВ-колоди в останніх боях:" if uk else "🃏 Your war decks in recent battles:"
    return [head] + [r[1] for r in rows[:4]]
