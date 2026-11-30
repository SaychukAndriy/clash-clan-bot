"""
📊 Картка КВ новачка в приймальні (05.10.2026, варіант 2): гравець кидає свій тег — бот відповідає ОДНИМ фото
замість текстової картки: нік, клан, CL, кубки, середнє на колоду, скільки тижнів 16/16, тижні КВ, КВ-колоди
і «підходить / не вистачає» за вимогами клану.

06.10.2026 — у стилі нової дошки /season: плитки смугою, тижні зліва направо (старіший ліворуч), ОСТАННІ 6 тижнів
завжди, навіть нульові («0» з «!») і ті, коли гравця в клані ще не було («не в клані»). Під тижнями — його
КВ-колоди з журналу боїв (deck_meta, той самий розбір, що й «Наші» в застосунку); КВ-боїв у журналі немає —
поточна колода з профілю.

Звідки тижні: журнал гонок ТЕПЕРІШНЬОГО клану гравця (публічний) + наша історія в кланах альянсу. Про попередні
чужі клани гра нічого не дає, а RoyaleAPI серверу відповідає 403 (Cloudflare, перевірено 06.10.2026).
Стиль і іконки — board_card (кольори аватарки бота).
"""
import io

from .board_card import (BG, CELL_HI, EMPTY, FULL_DECKS, GOLD, HEAT_HI, HEAT_LO, HINT, LINE, OK, PURPLE, ROW,
                         STAR_FAME, TEXT, TILE, TILE_BORDER, WARN, _center, _fit, _mix, _name, check, flame, warn)
from .profile_card import _font

MAX_WEEKS = 6
LOG_LIMIT = 10


def _key(e):
    return int(e.get("season") or 0), int(e.get("week") or 0)


def _clan_log_weeks(player_tag, clan_tag):
    """[{season, week, clan_name, clan_tag, fame, decks_used, absent}] з журналу клану — УСІ його тижні."""
    from .clan_api import api_request
    from .clan_api import normalize_tag

    me, ct = normalize_tag(player_tag), normalize_tag(clan_tag)
    log = api_request("riverracelog", params={"limit": LOG_LIMIT}, clan_tag=ct) or {}
    out = []
    for race in log.get("items") or []:
        if race.get("seasonId") is None:
            continue
        clan = next((s.get("clan") or {} for s in race.get("standings") or []
                     if normalize_tag((s.get("clan") or {}).get("tag") or "") == ct), None)
        if clan is None:
            continue
        p = next((x for x in clan.get("participants") or [] if normalize_tag(x.get("tag") or "") == me), None)
        out.append({"season": race.get("seasonId"), "week": int(race.get("sectionIndex") or 0) + 1,
                    "clan_name": clan.get("name") or "", "clan_tag": ct,
                    "fame": int((p or {}).get("fame") or 0), "decks_used": int((p or {}).get("decksUsed") or 0),
                    "absent": p is None})
    return out


WAR_TYPES = ("riverRacePvP", "riverRaceDuel", "riverRaceDuelColosseum", "boatBattle")
PAST_CLANS_MAX = 3


def past_clans(player_tag, battlelog_fn=None):
    """
    Клани, за які гравець грав КВ нещодавно, — з його журналу боїв: у кожному КВ-бою `team[0].clan` — клан на той
    момент (17.11.2026, баг: зіграв КВ, вийшов із клану, кинув тег у приймальню — історії КВ не було, бо профіль гри
    знає лише теперішній клан). Плюс останній відомий нашій базі клан. Від свіжого, без повторів, до PAST_CLANS_MAX.
    """
    from .clan_api import normalize_tag
    from .templates_db import db

    out = []
    if battlelog_fn is None:
        from .clan_api import player_battlelog_request as battlelog_fn
    try:
        log = battlelog_fn(player_tag) or []
    except Exception:  # noqa: BLE001
        log = []
    for b in log if isinstance(log, list) else []:
        if b.get("type") not in WAR_TYPES:
            continue
        ct = normalize_tag(((((b.get("team") or [{}])[0]) or {}).get("clan") or {}).get("tag") or "")
        if ct and ct not in out:
            out.append(ct)
    known = normalize_tag(((db.get("players") or {}).get(normalize_tag(player_tag)) or {}).get("clan_tag") or "")
    if known and known not in out:
        out.append(known)
    return out[:PAST_CLANS_MAX]


def collect(player_tag, current_clan_tag, alliance_of_clan, max_weeks=MAX_WEEKS, past=None):
    """
    Останні max_weeks тижнів, від СТАРШОГО до свіжого: [{season, week, clan_name, clan_tag, fame, decks_used,
    absent}]. absent — гравця в клані того тижня не було (і в наших кланах теж). Немає жодного тижня з участю — [].
    `past` — клани з журналу боїв (past_clans); None — дізнаємось самі. Тиждень, де гравець грав в одному клані,
    важливіший за «не в клані» з іншого.
    """
    from .analytics import _alliance_cw_clan_tags_for_history, _war_history_entries_from_multi_clan_logs
    from .clan_api import normalize_tag

    by_key = {}
    clans = [normalize_tag(current_clan_tag)] if current_clan_tag else []
    if past is None:
        past = past_clans(player_tag)
    clans += [c for c in past if c and c not in clans]
    for ct in clans[:PAST_CLANS_MAX + 1]:
        try:
            for e in _clan_log_weeks(player_tag, ct):
                prev = by_key.get(_key(e))
                if prev is None or (prev.get("absent") and not e.get("absent")):
                    by_key[_key(e)] = e
        except Exception:  # noqa: BLE001 — без журналу лишається наша історія
            pass
    if alliance_of_clan:
        try:
            ours = _war_history_entries_from_multi_clan_logs(
                player_tag, _alliance_cw_clan_tags_for_history(alliance_of_clan))
        except Exception:  # noqa: BLE001 — наша історія — бонус
            ours = []
        for e in ours or []:
            prev = by_key.get(_key(e))
            if prev is None or prev.get("absent") or int(e.get("fame") or 0) > int(prev.get("fame") or 0):
                by_key[_key(e)] = dict(e, absent=False)
    if not by_key:                  # ані клану, ані нашої історії; «лише не в клані» — показуємо (щойно вступив)
        return []
    keys = sorted(by_key)[-max_weeks:]
    return [by_key[k] for k in keys]


def _clan_war_trophies(clan_tag):
    """Кубки КВ клану: наші — з бази (head), чужі — запитом до гри. None — не дізнались."""
    from .clan_api import clan_info_request, normalize_tag
    from .templates_db import db

    ct = normalize_tag(clan_tag)
    head = ((db.get("clans") or {}).get(ct) or {}).get("head") or {}
    if head.get("war_trophies"):
        return int(head["war_trophies"])
    info = clan_info_request(ct) or {}
    return int(info["clanWarTrophies"]) if info.get("clanWarTrophies") is not None else None


def league_rates(entries, trophies_fn=_clan_war_trophies):
    """
    Слава на колоду за «лігою» клану (тисячі кубків КВ: 4к, 5к…) — 182 у клані на 4к і 182 на 6к важать різне
    (06.10.2026). Кубки — теперішні: історичних гра не дає. [(тисячі, на колоду, тижнів)] від сильнішої ліги.
    """
    sums, cache = {}, {}
    for e in entries:
        if e.get("absent") or not int(e.get("decks_used") or 0):
            continue
        ct = e.get("clan_tag")
        if ct not in cache:
            try:
                cache[ct] = trophies_fn(ct)
            except Exception:  # noqa: BLE001
                cache[ct] = None
        if cache[ct] is None:
            continue
        k = int(cache[ct]) // 1000
        f, d, w = sums.get(k, (0, 0, 0))
        sums[k] = (f + int(e.get("fame") or 0), d + int(e["decks_used"]), w + 1)
    return [(k, f / d, w) for k, (f, d, w) in sorted(sums.items(), reverse=True) if d]


def war_decks(player_tag, api_get=None):
    """КВ-колоди гравця з його ~30 останніх боїв: [{ids, evo, uses, wins, decided}] (до 4) або []."""
    from . import deck_meta

    if api_get is None:
        from .clan_api import _api_get_json as api_get
    agg, _st = deck_meta.crawl_players([player_tag], api_get, sleep_sec=0)
    decks = (agg.own_decks(only=[player_tag]) or {}).get(deck_meta.normalized_tag(player_tag)) or []
    return [d for d in decks if len(d.get("ids") or []) == 8][:4]


def archived_war_decks(player_tag, clan_tags, own_fn=None):
    """
    КВ-колоди гравця з архіву бота («Наші», 21 день) — коли в його ~30 останніх боях КВ немає (17.11.2026: гравця
    розбанили — у журналі лише звичайні бої, а КВ він грав у нашому клані). Найповніший набір серед кланів, до 4.
    """
    from .clan_api import normalize_tag

    if own_fn is None:
        from .archive_store import own_decks_for as own_fn
    want, best = normalize_tag(player_tag), []
    for ct in clan_tags or ():
        try:
            players = (own_fn(ct) or {}).get("players") or {}
        except Exception:  # noqa: BLE001
            continue
        decks = next((v for k, v in players.items() if normalize_tag(k) == want), None) or []
        decks = [d for d in decks if len(d.get("ids") or []) == 8]
        if len(decks) > len(best):
            best = decks
    best = sorted(best, key=lambda d: (-(d.get("last") or 0), -int(d.get("uses") or 0)))
    return best[:4]


def recent_decks(player_tag, battlelog_fn=None, top=4):
    """
    Колоди з останніх боїв 1 на 1 будь-якого рейтингового режиму (рейтинг, ладдер), коли КВ-боїв немає взагалі
    (власник, 18.11.2026: «колоди, якими він грає — метові чи ні»). Найуживаніші, до `top`: [{ids, evo, uses}].
    """
    from .player_profile import DECK_STAT_KINDS, battles_payload

    if battlelog_fn is None:
        from .clan_api import player_battlelog_request as battlelog_fn
    try:
        log = battlelog_fn(player_tag)
        battles = battles_payload(log, player_tag) if isinstance(log, list) else []
    except Exception:  # noqa: BLE001
        return []
    by = {}
    for b in battles:
        if b.get("kind") not in DECK_STAT_KINDS or len(b.get("ids") or []) != 8:
            continue
        k = tuple(sorted(b["ids"]))
        rec = by.setdefault(k, {"ids": list(b["ids"]), "evo": b.get("evo") or [], "uses": 0})
        rec["uses"] += 1
    return sorted(by.values(), key=lambda d: -d["uses"])[:top]


def current_deck(pdata):
    """Поточна колода з профілю у форматі war_decks (без статистики)."""
    ids, evo = [], []
    for c in (pdata or {}).get("currentDeck") or []:
        if c.get("id") is None:
            continue
        ids.append(int(c["id"]))
        if int(c.get("evolutionLevel") or 0) > 0:
            evo.append([int(c["id"]), int(c["evolutionLevel"])])
    return [{"ids": ids, "evo": evo}] if len(ids) == 8 else []


def stats(entries):
    played = [e for e in entries if not e.get("absent")]
    fame = sum(int(e.get("fame") or 0) for e in played)
    decks = sum(int(e.get("decks_used") or 0) for e in played)
    full = sum(1 for e in played if int(e.get("decks_used") or 0) >= FULL_DECKS)
    return {"weeks": len(played), "per_deck": (fame / decks) if decks else 0.0,
            "per_week": (fame / len(played)) if played else 0.0, "full": full}


def _deck_row(img, d, sprite, index, deck, x, y, w):
    """Вісім карток в один ряд; повертає висоту."""
    from .profile_card import _tile

    gap = 6
    tile = int((w - gap * 7) / 8)
    tile_h = int(tile * (index or {}).get("h", 6) / max(1, (index or {}).get("w", 5)))
    evo = {int(a): b for a, b in (deck.get("evo") or [])}
    for i, cid in enumerate(deck.get("ids") or []):
        t = _tile(sprite, index, cid, evo.get(int(cid), 0), tile) if sprite is not None else None
        bx = x + i * (tile + gap)
        if t is not None:
            img.paste(t, (bx, y), t)
        else:
            d.rounded_rectangle((bx, y, bx + tile, y + tile_h), radius=6, fill=EMPTY)
    return tile_h


def render(pdata, cl, entries, req_ok=None, req_text="", bot_name=None, lang="uk", decks=None, decks_kind="war",
           sprite_png=None, sprite_index=None, leagues=None):
    """
    PNG (BytesIO). pdata — профіль гравця з API гри; entries — collect() (від старшого тижня).
    decks — war_decks() чи current_deck(); decks_kind: "war" | "current". Без спрайта карток колоди не малюємо.
    """
    from PIL import Image, ImageDraw

    uk = lang != "en"
    st = stats(entries)
    pad, width = 34, 1200
    sprite = None
    if decks and sprite_png and sprite_index:
        try:
            sprite = Image.open(io.BytesIO(sprite_png)).convert("RGBA")
        except Exception:  # noqa: BLE001
            sprite = None
    decks = decks if sprite is not None else []
    col_w = (width - pad * 2 - 24) // 2
    tile = int((col_w - 6 * 7) / 8)
    tile_h = int(tile * (sprite_index or {}).get("h", 6) / max(1, (sprite_index or {}).get("w", 5)))
    deck_block = (30 if decks_kind == "war" else 0) + tile_h + 14     # у поточної колоди підпису «Колода N» немає
    deck_rows = (len(decks) + 1) // 2 if decks_kind == "war" else len(decks)
    head_h, strip_h = 96, 86
    weeks_h = 44 + 34 + 70 + 24
    req_h = 58 if req_text else 0
    decks_h = (40 + deck_rows * deck_block + 6) if decks else 0
    height = head_h + strip_h + weeks_h + req_h + decks_h + 54
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)

    # шапка
    room = width - pad * 2 - 240
    d.text((pad, 22), _fit(d, _name(pdata.get("name")) or "?", _font(32, True), room), font=_font(32, True), fill=TEXT)
    clan = pdata.get("clan") or {}
    sub = f"{pdata.get('tag') or ''}" + (f" · {_name(clan.get('name'))}" if clan.get("name") else
                                          (" · без клану" if uk else " · no clan"))
    d.text((pad, 62), _fit(d, sub, _font(17, True), room), font=_font(17, True), fill=HINT)
    px0 = width - pad - 210
    d.rounded_rectangle((px0, 20, px0 + 210, 52), radius=16, fill=_mix(BG, GOLD, 0.16), outline=GOLD, width=1)
    _center(d, (px0, 20, px0 + 210, 52), "Заявка в клан" if uk else "Clan application", _font(16, True), GOLD)
    if bot_name:
        _center(d, (px0, 58, px0 + 210, 78), f"@{bot_name}", _font(13, True), HINT)

    # плитки смугою
    tiles = [("Рівень колекції" if uk else "Collection level", str(cl) if cl else "—", "", None),
             ("Кубки" if uk else "Trophies", f"{int(pdata.get('trophies') or 0):,}".replace(",", " "), "", None),
             ("На колоду" if uk else "Per deck", f"{st['per_deck']:.0f}" if st["weeks"] else "—",
              ("сер. за тиждень " + f"{st['per_week']:.0f}" if uk else f"avg {st['per_week']:.0f} a week")
              if st["weeks"] else "", None),
             ("Тижнів 16/16" if uk else "16/16 weeks", f"{st['full']}/{st['weeks']}" if st["weeks"] else "—", "",
              st["full"] / st["weeks"] if st["weeks"] else None)]
    gap = 12
    tw = (width - pad * 2 - gap * 3) / 4
    tx, ty0, ty1 = pad, head_h, head_h + strip_h - 18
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
            d.rounded_rectangle((tx + 16, ty1 - 10, tx + 16 + (tw - 30) * frac, ty1 - 7), radius=2, fill=PURPLE)
        tx += tw + gap

    # тижні КВ — зліва направо, старший ліворуч
    y = head_h + strip_h
    title = (f"КВ · останні {len(entries)} тиж." if uk else f"War · last {len(entries)} wks") if entries else \
        ("КВ" if uk else "War")
    d.text((pad, y + 10), title, font=_font(17, True), fill=GOLD)
    if leagues:     # праворуч від заголовка: на колоду за лігою клану
        lt = ("На колоду: " if uk else "Per deck: ") + " · ".join(
            (f"{v:.0f} у клані {k}к" if uk else f"{v:.0f} in a {k}k clan") for k, v, _w in leagues)
        lt = _fit(d, lt, _font(15, True), width - pad * 2 - d.textlength(title, font=_font(17, True)) - 30)
        d.text((width - pad - d.textlength(lt, font=_font(15, True)), y + 12), lt, font=_font(15, True), fill=PURPLE)
    y += 44
    if entries:
        cell_w = (width - pad * 2) / len(entries)
        prev_clan = None
        for i, e in enumerate(entries):
            cx = pad + i * cell_w
            _center(d, (cx, y, cx + cell_w, y + 14), str(e.get("season")), _font(11, True), PURPLE)
            _center(d, (cx, y + 14, cx + cell_w, y + 32), f"{'ТИЖДЕНЬ' if uk else 'WEEK'} {e.get('week')}",
                    _font(13, True), HINT)
            box = (cx + 4, y + 34, cx + cell_w - 4, y + 34 + 66)
            fame, dk = int(e.get("fame") or 0), int(e.get("decks_used") or 0)
            if e.get("absent"):
                d.rounded_rectangle(box, radius=8, fill=EMPTY)
                _center(d, box, "не в клані" if uk else "not in clan", _font(14, True), HINT)
            elif not fame and not dk:
                d.rounded_rectangle(box, radius=8, fill=_mix(EMPTY, WARN, 0.18), outline=_mix(EMPTY, WARN, 0.6))
                d.text((box[0] + 14, box[1] + 10), "0", font=_font(22, True), fill=TEXT)
                d.text((box[0] + 14, box[1] + 40), "0/16 колод" if uk else "0/16 decks", font=_font(12, True), fill=HINT)
                warn(d, box[2] - 26, box[1] + 12, 16)
            else:
                t = max(0.0, min(1.0, (fame - HEAT_LO) / float(HEAT_HI - HEAT_LO)))
                d.rounded_rectangle(box, radius=8, fill=_mix(ROW, CELL_HI, 0.12 + 0.42 * t))
                d.text((box[0] + 14, box[1] + 8), str(fame), font=_font(22, True), fill=TEXT)
                d.text((box[0] + 14, box[1] + 38), f"{dk}/16 {'колод' if uk else 'decks'}", font=_font(12, True),
                       fill=(200, 215, 240))
                bw = (box[2] - box[0] - 16) * min(1.0, fame / float(HEAT_HI))
                d.rounded_rectangle((box[0] + 8, box[3] - 6, box[0] + 8 + bw, box[3] - 4), radius=1,
                                    fill=GOLD if fame >= STAR_FAME else PURPLE)
                ix = box[2] - 24
                if dk >= FULL_DECKS:
                    check(d, ix, box[1] + 10, 16)
                    ix -= 20
                if fame >= STAR_FAME:
                    flame(d, ix, box[1] + 10, 15)
            ck = e.get("clan_tag") if not e.get("absent") else None
            if ck and ck != prev_clan:
                d.text((box[0] + 2, box[3] + 6), _fit(d, _name(e.get("clan_name")), _font(12, True), cell_w * 2.5),
                       font=_font(12, True), fill=PURPLE)
            prev_clan = ck if ck else prev_clan
    else:
        d.rounded_rectangle((pad, y + 6, width - pad, y + 70), radius=8, fill=ROW)
        _center(d, (pad, y + 6, width - pad, y + 70),
                ("Немає клану чи щойно вийшов — гра історії КВ не віддає" if uk else
                 "No clan or just left — the game gives no war history") if not (pdata.get("clan") or {}).get("tag")
                else ("У журналі КВ клану його ще немає" if uk else "Not in the clan's war log yet"),
                _font(15, True), HINT)
    y += 34 + 70 + 24 + 16

    # вимоги клану
    if req_text:
        col = OK if req_ok else (WARN if req_ok is False else HINT)
        d.rounded_rectangle((pad, y, width - pad, y + 42), radius=10, fill=_mix(BG, col, 0.18), outline=col, width=1)
        txt = _fit(d, _name(req_text), _font(16, True), width - pad * 2 - 60)
        tw_ = d.textlength(txt, font=_font(16, True))
        x0 = (width - tw_) / 2
        if req_ok:
            check(d, x0 - 26, y + 13, 17)
        elif req_ok is False:
            warn(d, x0 - 26, y + 13, 17)
        d.text((x0, y + 11), txt, font=_font(16, True), fill=TEXT)
        y += req_h

    # колоди
    if decks:
        if decks_kind == "war":
            dt = "КВ-колоди з останніх боїв" if uk else "War decks from recent battles"
        else:
            dt = ("КВ-колод не знайшли: в останніх 30 боях немає КВ. Поточна колода:" if uk else
                  "No war decks found: no war battles in the last 30. Current deck:")
        d.text((pad, y + 6), dt, font=_font(17, True), fill=GOLD)
        y += 40
        for i, deck in enumerate(decks):
            if decks_kind == "war":
                x = pad + (i % 2) * (col_w + 24)
                yy = y + (i // 2) * deck_block
            else:
                x, yy = pad, y + i * deck_block
            head = f"{'Колода' if uk else 'Deck'} {i + 1}"
            if deck.get("uses"):
                head += f" · {deck['uses']} {'боїв' if uk else 'battles'}"
                if deck.get("decided"):
                    head += (f" · перемог {deck.get('wins', 0)} з {deck['decided']}" if uk else
                             f" · won {deck.get('wins', 0)} of {deck['decided']}")
            if decks_kind == "war":
                d.text((x, yy), head, font=_font(14, True), fill=HINT)
            _deck_row(img, d, sprite, sprite_index, deck, x, yy + (24 if decks_kind == "war" else 0), col_w)
        y += deck_rows * deck_block + 6

    # легенда
    ly0 = height - 46
    d.rounded_rectangle((pad, ly0, width - pad, ly0 + 34), radius=10, fill=TILE)
    items = [(flame, "3 000+ за тиждень" if uk else "3 000+ a week"), (check, "16/16 колод" if uk else "16/16 decks"),
             (warn, "0 колод у клані" if uk else "0 decks in clan")]
    if leagues:
        items.append((None, "4к = 4 000+ кубків КВ клану" if uk else "4k = clan with 4 000+ war trophies"))
    total_lw = sum((22 if i else 0) + d.textlength(t, font=_font(14, True)) for i, t in items) + 34 * (len(items) - 1)
    lx = (width - total_lw) / 2
    for icon, txt in items:
        if icon:
            icon(d, lx, ly0 + 10, 15)
            lx += 22
        d.text((lx, ly0 + 9), txt, font=_font(14, True), fill=HINT)
        lx += d.textlength(txt, font=_font(14, True)) + 34
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    out.seek(0)
    return out
