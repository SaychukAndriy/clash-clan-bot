"""
Рубрики каналу новин з колодами — «козирі» для КВ-кланів (власник, 13.10.2026: «мати козирність для кв
кланів»; у тому ж каналі, кожна зі своїм хештегом, варіант 1).

Розклад (за Києвом; середа 12:00 — мета, clan_bot/news_channel.py):
- 💎 п'ятниця 18:00 — «Недооцінений сет тижня» (#сет_тижня);
- 🧩 неділя 18:00 — «Що качати цього тижня» (#що_качати): 3 картки з найбільшої кількості сильних колод мети;
- 🛡 вівторок 18:00 — «Контра тижня» (#контра): що б'є найпопулярнішу колоду (clan_bot/world_matchups.py);
- 🇺🇦 понеділок 13:00 — «Рух рейтингу України» (#рейтинг_україни, clan_bot/clan_rankings.py).
Немає даних (знімок старий, мало боїв у парах, тижня історії рейтингу) — поста немає.

Як і мета: пост приходить власнику ЧЕРНЕТКОЮ на ✅, доки він не натисне «✅ І далі публікувати без питань».

💎 Що таке «недооцінений». Серед справжніх КВ-сетів гравців топ-50 кланів КВ світу (той самий знімок, що й
мета середи, `deck_meta_run.clan_war_sets`) — сет, у якого ВСІ чотири колоди є в меті, жодна не слабка
(згладжений відсоток перемог ≥ середнього мінус WEAK), разом вони сильніші за середнє (+EDGE), а серед
таких — найменш популярний: сильне, якого суперник не чекає. Заміряно 13.10.2026: найпопулярніші колоди
мети (3–5% гри) виграють лише ~47% — їх усі чекають і контрять; «просто найрідший» сет виявився слабким
(одна колода 41%), тому спершу сила, потім рідкість. Три сети середи не беремо (їх уже бачили), а той
самий набір колод — не частіше ніж раз на RECENT_KEEP тижнів.
"""
import html
import io
import time
from datetime import datetime, timezone

from telebot import types

from .logging_config import module_logger

logger = module_logger(__name__)

TZ = "Europe/Kyiv"
WINDOW_MIN = 30
MAX_SNAPSHOT_AGE_SEC = 3 * 24 * 3600
MIN_SET_DECIDED = 150     # боїв 1 на 1 на чотири колоди разом — інакше відсоток перемог випадковий
WEAK = 0.03               # колода не слабша за середнє мінус 3 п.п. (згладжено)
EDGE = 0.01               # сет у середньому сильніший за середнє щонайменше на 1 п.п.
MIN_CANDIDATES = 1
RECENT_KEEP = 8

GEM = {"kind": "gem", "weekday": 4, "hour": 18, "tag": "#сет_тижня", "title": "💎 Недооцінений сет тижня"}
# 15.10.2026 (власник: «рубрики сам подумай»): 🧩 неділя, 🛡 вівторок, 🇺🇦 понеділок після війни.
UPGRADE = {"kind": "upgrade", "weekday": 6, "hour": 18, "tag": "#що_качати", "title": "🧩 Що качати цього тижня"}
COUNTER = {"kind": "counter", "weekday": 1, "hour": 18, "tag": "#контра", "title": "🛡 Контра тижня"}
UARANK = {"kind": "uarank", "weekday": 0, "hour": 13, "tag": "#рейтинг_україни", "title": "🇺🇦 Рух рейтингу України"}
RUBRICS = (GEM, UPGRADE, COUNTER, UARANK)


# ------------------------------------------------------------------ 💎 відбір
def _arch_key(a):
    return ",".join(str(i) for i in sorted(a.get("ids") or [])[:8])


def gem_pick(world, now=None, recent=()):
    """
    {"set", "arches", "wr", "pop", "pop_meta", "key"} або None (знімок старий, мало кандидатів).
    `wr` — середній згладжений відсоток перемог колод (0..1), `pop` — середня частка гри колод (%),
    `pop_meta` — середня частка п'яти найпопулярніших колод мети (з чим порівнюємо).
    """
    from . import set_rank

    w = world or {}
    gen = int(w.get("generated") or 0)
    if not gen or (now or time.time()) - gen > MAX_SNAPSHOT_AGE_SEC:
        return None
    arch = [a for a in (w.get("arch") or []) if len(a.get("ids") or []) == 8]
    index = [(set(a["ids"]), a) for a in arch]
    avg = set_rank._avg(arch)
    ranked = set_rank.rank(w.get("war_sets"), arch)
    cands = []
    for pos, s in enumerate(ranked):
        decks = [d for d in (s.get("decks") or []) if len(d.get("ids") or []) == 8][:4]
        if len(decks) < 4:
            continue
        arches = [set_rank.match(d.get("ids"), index) for d in decks]
        if pos < 3 or any(a is None for a in arches):     # сети середи вже бачили; колода поза метою — сліпа
            continue
        if sum(a.get("decided", 0) for a in arches) < MIN_SET_DECIDED:
            continue
        key = "|".join(sorted(_arch_key(a) for a in arches))
        if key in recent:
            continue
        powers = [set_rank.deck_power(d, index, avg)[0] for d in decks]
        if min(powers) < avg - WEAK:
            continue
        wr = sum(powers) / 4
        if wr < avg + EDGE:
            continue
        pop = sum(a.get("share", 0) for a in arches) / 4
        cands.append({"set": dict(s, decks=decks), "arches": arches, "wr": wr, "pop": pop, "key": key})
    if len(cands) < MIN_CANDIDATES:
        return None
    best = min(cands, key=lambda c: (c["pop"], -c["wr"]))
    top = sorted((a.get("share", 0) for a in arch), reverse=True)[:5]
    best["pop_meta"] = sum(top) / len(top) if top else None
    best["avg"] = avg
    return best


# ------------------------------------------------------------------ 💎 пост
def gem_caption(g, catalog):
    from .news_channel import deck_link
    from .war_insights import deck_name
    from .weekly_meta import player_link

    s = g["set"]
    mark = (" 👑" if s.get("ult") else "") + (f" 🏆#{s['top_rank']}" if s.get("top_rank") else "")
    out = ["💎 <b>Недооцінений сет тижня</b>",
           "Сильний, але рідкісний — суперник його не чекає.", "",
           f"Сет гравця <b>{player_link(s)}</b>{mark} · сила {s.get('power', '—')}"]
    for k, (d, a) in enumerate(zip(s["decks"], g["arches"]), 1):
        wr = round(100 * a.get("wins", 0) / a["decided"]) if a.get("decided") else None
        out.append(f"{k}. <a href=\"{html.escape(deck_link(d))}\">{html.escape(deck_name(d.get('ids'), catalog))}</a>"
                   f" — {wr}% перемог · {a.get('share', 0):.1f}% гри")
    out.append("")
    line = (f"📊 У середньому <b>{round(100 * g['wr'])}%</b> перемог (середня колода мети — "
            f"{round(100 * g.get('avg', 0.5))}%), а грають кожну колоду лише в <b>{g['pop']:.1f}%</b> боїв")
    if g.get("pop_meta"):
        line += f" — найпопулярніші колоди мети йдуть у {g['pop_meta']:.1f}% боїв"
    out += [line + ".",
            "Перемоги — бої 1 на 1 гравців топ-50 кланів КВ світу від початку сезону. Тапни назву — колода "
            "скопіюється в гру.", "",
            "🎯 Бракує карток? Кнопка нижче складе сет під твою прокачку."]
    return "\n".join(out)


def gem_keyboard(g, bot_username):
    from .news_channel import _app

    kb = types.InlineKeyboardMarkup()
    if not bot_username:
        return kb
    kb.row(types.InlineKeyboardButton("💎 Відкрити сет у боті",
                                      url=_app(bot_username, f"g_decks_M{g['set'].get('wi', 0) + 1}")),
           types.InlineKeyboardButton("🎯 Сет під мої картки", url=_app(bot_username, "g_decks_MY")))
    kb.add(types.InlineKeyboardButton("🤖 Бот для твого клану", url=f"https://t.me/{bot_username}?start=connect_ch"))
    return kb


def _image(g, catalog, fp, title=None, sub=None):
    from PIL import Image

    from . import set_card
    from .card_catalog import load_index, sprite_path
    from .war_insights import deck_name
    from .weekly_meta import image_name

    index = load_index(fp) if fp else None
    try:
        sprite = Image.open(sprite_path(fp)).convert("RGBA") if index else None
    except OSError:
        sprite = None
    if sprite is None:
        return None
    s = g["set"]
    decks = [dict(d, name=deck_name(d.get("ids"), catalog)) for d in s["decks"]]
    return set_card.render(decks, "uk", sprite, index, catalog,
                           title=title or "НЕДООЦІНЕНИЙ СЕТ ТИЖНЯ · CR CLAN HELPER",
                           sub=sub or (f"{image_name(s)[:22]} · сила {s.get('power', '—')} · "
                                       f"{round(100 * g['wr'])}% перемог · {g['pop']:.1f}% гри"))


def gem_post(bot_username, dbx, now=None):
    """(png або None, підпис, кнопки, ключ) або None."""
    from . import archive_store
    from .news_channel import visible_len, with_tags

    world = archive_store.deck_meta() or {}
    g = gem_pick(world, now=now, recent=_state(dbx).get("gem_recent") or [])
    if not g:
        return None
    catalog = world.get("catalog") or {}
    text = gem_caption(g, catalog)
    if visible_len(text) > 990:
        text = text.rsplit("\n\n", 1)[0]
    try:
        png = _image(g, catalog, world.get("cards_fp") or "")
    except Exception as e:  # noqa: BLE001 — без картинки пост однаково корисний
        logger.warning("channel_rubrics: картинка сету не вийшла: %s", e)
        png = None
    return png, with_tags(text, GEM["tag"]), gem_keyboard(g, bot_username), g["key"]


# ------------------------------------------------------------------ розклад
def _state(dbx):
    from .news_channel import state

    return state(dbx).setdefault("rubrics", {})


def remember(dbx, kind, key):
    """Що вже показали — щоб той самий сет не вийшов знову за RECENT_KEEP тижнів."""
    if not key:
        return
    lst = _state(dbx).setdefault(f"{kind}_recent", [])
    if key not in lst:
        lst.append(key)
    del lst[:-RECENT_KEEP]


def is_due(rubric, now_local, fired):
    if fired == now_local.date().isoformat() or now_local.weekday() != rubric["weekday"]:
        return False
    mins = now_local.hour * 60 + now_local.minute
    return rubric["hour"] * 60 <= mins < rubric["hour"] * 60 + WINDOW_MIN


def build(kind, bot_username, dbx, now=None):
    if kind == "gem":
        return gem_post(bot_username, dbx, now=now)
    if kind == "upgrade":
        return upgrade_post(bot_username, dbx, now=now)
    if kind == "counter":
        return counter_post(bot_username, dbx, now=now)
    if kind == "uarank":
        return uarank_post(bot_username, dbx, now=now)
    return None


def run_tick(bot, dbx, save, owner_id, now_utc=None):
    """Тік планувальника: чий час настав — у канал (автомат) або чернеткою власнику."""
    from .logging_config import _get_timezone
    from .news_channel import _bot_username, is_auto, publish, send_draft

    now_utc = now_utc or datetime.now(timezone.utc)
    now_local = now_utc.astimezone(_get_timezone(TZ))
    st = _state(dbx)
    fired = st.setdefault("fired", {})
    for r in RUBRICS:
        if not is_due(r, now_local, fired.get(r["kind"])):
            continue
        fired[r["kind"]] = now_local.date().isoformat()     # ДО надсилання: збій не повторює щопівхвилини
        save(dbx)
        p = build(r["kind"], _bot_username(), dbx, now=now_utc.timestamp())
        if not p:
            logger.info("channel_rubrics: %s — нема що постити (знімок старий чи мало сетів)", r["kind"])
            continue
        png, text, kb, key = p
        photo = io.BytesIO(png) if png else None
        if is_auto(dbx, r["kind"]):
            url = publish(bot, dbx, text, kb, photo)
            remember(dbx, r["kind"], key)
            from .news_channel import notify_out

            notify_out(bot, owner_id, r.get("title") or r["kind"], url)
            logger.info("channel_rubrics: %s у каналі %s", r["kind"], url)
        else:
            send_draft(bot, dbx, owner_id, r["kind"], text, kb, photo=png, extra={"key": key})
            logger.info("channel_rubrics: %s — чернетка власнику", r["kind"])
        save(dbx)
        return True
    return False

# ================================================================== 🧩 Що качати цього тижня (неділя 18:00)
UPGRADE_TOP = 40          # «сильні» — серед стількох найпопулярніших архетипів із відсотком ≥ середнього
UPGRADE_CARDS = 3


def upgrade_pick(world, now=None, recent=()):
    """
    3 картки, що входять у найбільше СИЛЬНИХ колод мети (зважено часткою гри): прокачав раз — граєш у багатьох
    колодах. Плюс сет топ-гравця, де їх найбільше. {"cards": [(id, частка %, у скількох колодах)], "set", "key"}.
    Ті самі три картки — не частіше ніж раз на RECENT_KEEP тижнів (беремо наступні за вагою).
    """
    from . import set_rank

    w = world or {}
    gen = int(w.get("generated") or 0)
    if not gen or (now or time.time()) - gen > MAX_SNAPSHOT_AGE_SEC:
        return None
    arch = [a for a in (w.get("arch") or []) if len(a.get("ids") or []) == 8]
    if not arch:
        return None
    avg = set_rank._avg(arch)
    k = getattr(set_rank, "K_ARCH", 20)
    top = sorted(arch, key=lambda a: -a.get("share", 0))[:UPGRADE_TOP]
    strong = [a for a in top if (a.get("wins", 0) + k * avg) / (a.get("decided", 0) + k) >= avg]
    if len(strong) < 5:
        return None
    weight, count = {}, {}
    for a in strong:
        for c in a["ids"]:
            weight[c] = weight.get(c, 0) + a.get("share", 0)
            count[c] = count.get(c, 0) + 1
    order = sorted(weight, key=lambda c: -weight[c])
    total = sum(a.get("share", 0) for a in strong) or 1
    pick = None
    for start in range(0, max(1, len(order) - UPGRADE_CARDS)):
        cand = order[start:start + UPGRADE_CARDS]
        key = ",".join(str(c) for c in sorted(cand))
        if key not in recent:
            pick = cand
            break
    if not pick:
        return None
    cards = [(c, round(100 * weight[c] / total), count[c]) for c in pick]
    # сет топ-гравця, де ці картки найчастіше (і всі 4 колоди в меті)
    index = [(set(a["ids"]), a) for a in arch]
    best = None
    for s in set_rank.rank(w.get("war_sets"), arch):
        decks = [d for d in (s.get("decks") or []) if len(d.get("ids") or []) == 8][:4]
        if len(decks) < 4 or any(set_rank.match(d.get("ids"), index) is None for d in decks):
            continue
        hits = sum(1 for d in decks for c in pick if c in (d.get("ids") or []))
        score = (hits, s.get("power") or 0)
        if best is None or score > best[0]:
            best = (score, dict(s, decks=decks))
    return {"cards": cards, "set": best[1] if best else None, "strong": len(strong),
            "key": ",".join(str(c) for c in sorted(pick))}


def upgrade_caption(u, catalog):
    from .news_channel import deck_link
    from .war_insights import deck_name
    from .weekly_meta import player_link

    name = lambda c: html.escape((catalog.get(str(c)) or [str(c)])[0])  # noqa: E731
    out = ["🧩 <b>Що качати цього тижня</b>",
           f"Три картки, які найчастіше стоять у сильних колодах мети КВ (з {u['strong']} найкращих): прокачав раз — "
           "граєш ними в багатьох колодах.", ""]
    for k, (c, pct, n) in enumerate(u["cards"], 1):
        out.append(f"{k}. <b>{name(c)}</b> — у {n} з {u['strong']} сильних колод мети")
    s = u.get("set")
    if s:
        out += ["", f"🃏 Сет топ-гравця з цими картками — <b>{player_link(s)}</b> · сила {s.get('power', '—')}:"]
        for k, d in enumerate(s["decks"], 1):
            out.append(f"{k}. <a href=\"{html.escape(deck_link(d))}\">{html.escape(deck_name(d.get('ids'), catalog))}</a>")
    out += ["", "🎯 Кнопка нижче складе сет саме під твої картки."]
    return "\n".join(out)


def upgrade_keyboard(u, bot_username):
    from .news_channel import _app

    kb = types.InlineKeyboardMarkup()
    if not bot_username:
        return kb
    row = [types.InlineKeyboardButton("🎯 Сет під мої картки", url=_app(bot_username, "g_decks_MY"))]
    if u.get("set"):
        row.insert(0, types.InlineKeyboardButton("🃏 Відкрити сет",
                                                 url=_app(bot_username, f"g_decks_M{u['set'].get('wi', 0) + 1}")))
    kb.row(*row)
    kb.add(types.InlineKeyboardButton("🤖 Бот для твого клану", url=f"https://t.me/{bot_username}?start=connect_ch"))
    return kb


def upgrade_post(bot_username, dbx, now=None):
    from . import archive_store
    from .news_channel import visible_len, with_tags

    world = archive_store.deck_meta() or {}
    u = upgrade_pick(world, now=now, recent=_state(dbx).get("upgrade_recent") or [])
    if not u:
        return None
    catalog = world.get("catalog") or {}
    text = upgrade_caption(u, catalog)
    if visible_len(text) > 990:
        text = text.rsplit("\n\n", 1)[0]
    png = None
    if u.get("set"):
        try:
            png = _image({"set": u["set"]}, catalog, world.get("cards_fp") or "",
                         title="ЩО КАЧАТИ ЦЬОГО ТИЖНЯ · CR CLAN HELPER",
                         sub=" · ".join((catalog.get(str(c)) or [str(c)])[0] for c, _p, _n in u["cards"]))
        except Exception as e:  # noqa: BLE001
            logger.warning("channel_rubrics: картинка «що качати»: %s", e)
    return png, with_tags(text, UPGRADE["tag"]), upgrade_keyboard(u, bot_username), u["key"]


# ================================================================== 🛡 Контра тижня (вівторок 18:00)
def counter_caption(c, catalog):
    from .news_channel import deck_link
    from .war_insights import deck_name

    t, a = c["target"], c["arch"]
    tn = html.escape(deck_name(t.get("ids"), catalog))
    an = html.escape(deck_name(a.get("ids"), catalog))
    return "\n".join([
        "🛡 <b>Контра тижня</b>",
        f"Найпопулярніша колода мети КВ — <a href=\"{html.escape(deck_link(t))}\">{tn}</a> "
        f"({t.get('share', 0):.1f}% гри). Що її б'є?", "",
        f"⚔️ <a href=\"{html.escape(deck_link(a))}\">{an}</a> — <b>{c['wins']} перемог із {c['n']}</b> боїв проти неї "
        f"(<b>{c['wr']}%</b>).", "",
        "Рахуємо бої 1 на 1 гравців топ-кланів КВ світу за останні тижні (нічиї й дуелі — ні). Тапни назву — колода "
        "скопіюється в гру.", "",
        "🎯 Бракує карток? Кнопка нижче складе сет під твою прокачку."])


def counter_post(bot_username, dbx, now=None):
    from . import archive_store, world_matchups
    from .news_channel import _app, visible_len, with_tags

    world = archive_store.deck_meta() or {}
    gen = int(world.get("generated") or 0)
    if not gen or (now or time.time()) - gen > MAX_SNAPSHOT_AGE_SEC:
        return None
    arch = [a for a in (world.get("arch") or []) if len(a.get("ids") or []) == 8]
    c = world_matchups.pick_target(archive_store.world_mu(), arch, recent=_state(dbx).get("counter_recent") or [])
    if not c:
        return None
    catalog = world.get("catalog") or {}
    png = None
    try:
        from .war_insights import deck_name

        png = _image({"set": {"decks": [c["target"], c["arch"]]}}, catalog, world.get("cards_fp") or "",
                     title="КОНТРА ТИЖНЯ · CR CLAN HELPER",
                     sub=f"{deck_name(c['arch'].get('ids'), catalog)} — {c['wr']}% проти "
                         f"{deck_name(c['target'].get('ids'), catalog)}")
    except Exception as e:  # noqa: BLE001
        logger.warning("channel_rubrics: картинка контри: %s", e)
    kb = types.InlineKeyboardMarkup()
    if bot_username:
        kb.row(types.InlineKeyboardButton("🎯 Сет під мої картки", url=_app(bot_username, "g_decks_MY")))
        kb.add(types.InlineKeyboardButton("🤖 Бот для твого клану", url=f"https://t.me/{bot_username}?start=connect_ch"))
    return png, with_tags(counter_caption(c, catalog), COUNTER["tag"]), kb, world_matchups.arch_key(c["target"])


# ================================================================== 🇺🇦 Рух рейтингу України (понеділок 13:00)
def uarank_caption(v, mv, bot_tags=()):
    def nm(r):
        return html.escape(r["name"]) + (" 🤖" if r["tag"] in bot_tags else "")

    def d(r):
        if r.get("dr") is None:
            return "🆕"
        return "▲" + str(r["dr"]) if r["dr"] > 0 else "▼" + str(-r["dr"]) if r["dr"] < 0 else "•"

    out = ["🇺🇦 <b>Рух рейтингу України за тиждень</b>", "Топ-10 кланів за кубками КВ:", ""]
    medal = {1: "🥇", 2: "🥈", 3: "🥉"}
    for r in v["rows"][:10]:
        out.append(f"{medal.get(r['r'], str(r['r']) + '.')} {nm(r)} — {r['score']:,} {d(r)}".replace(",", " "))
    if mv.get("up"):
        out += ["", "🚀 Злетіли: " + ", ".join(f"{nm(r)} (#{r['r']}, ▲{r['dr']})" for r in mv["up"])]
    if mv.get("down"):
        out.append("📉 Впали: " + ", ".join(f"{nm(r)} (#{r['r']}, ▼{-r['dr']})" for r in mv["down"]))
    out += ["", "🤖 — клани, які користуються ботом. Повний рейтинг і «ти проти сусідів» — у застосунку: "
                "Аналітика → 🌍 Рейтинги."]
    return "\n".join(out)


def uarank_post(bot_username, dbx, now=None):
    from . import archive_store, clan_rankings
    from .news_channel import _app, visible_len, with_tags
    from .templates_db import db

    store = archive_store.rankings() or {}
    v = clan_rankings.view(store, "ua", limit=100)
    if not v["rows"] or not v["since"]:
        return None                                  # тижня історії ще немає — нема з чим порівняти
    mv = clan_rankings.movers(v["rows"], n=3)
    bot_tags = {str(t).upper() for t in (db.get("clans") or {})}
    png, text = _uarank_card(v, mv, bot_tags)
    kb = types.InlineKeyboardMarkup()
    if bot_username:
        kb.row(types.InlineKeyboardButton("🌍 Рейтинги в застосунку", url=_app(bot_username, "g_analytics")))
        kb.add(types.InlineKeyboardButton("🤖 Бот для твого клану", url=f"https://t.me/{bot_username}?start=connect_ch"))
    return png, with_tags(text, UARANK["tag"]), kb, v["day"]


def _uarank_card(v, mv, bot_tags):
    """Картка з емблемами + підсумок (uarank_card.py, 24.11.2026). Не вийшло — старий текстовий пост."""
    from .news_channel import visible_len

    try:
        from . import clan_badge, uarank_card
        from .clan_api import api_request

        def fetch(tag):
            d = api_request("riverracelog", params={"limit": 1}, clan_tag=str(tag).lstrip("#"))
            return ((d or {}).get("items") or [None])[0]

        data = uarank_card.collect(v["rows"], fetch)
        if data:
            def period(day):
                return f"{day[8:10]}.{day[5:7]}" if day else ""

            png = uarank_card.render(data, f"{period(v['since'])}–{period(v['day'])}", bot_tags,
                                     lambda b: clan_badge.badge_png(b, "legendary"))
            text = uarank_card.caption(data, mv, bot_tags)
            if visible_len(text) <= 1024:
                return png, text
    except Exception as e:  # noqa: BLE001
        logger.warning("uarank: картка не вийшла, шлю текстом: %s", e, exc_info=True)
    return None, uarank_caption(v, mv, bot_tags)

