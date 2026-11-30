"""
🤖 Приймальня-автомат (власник, 17.11.2026; ідея Юрія «бот аналізує стату і пропонує клан»).

1. Людина заходить у приймальню й мовчить 10 хв — бот тегає її: «надішли свій ігровий тег» + картинка, де він
   у грі. Не надіслала — нагадує раз на 6 год (до MAX_PINGS разів). Соруків НЕ кличе (власник: «сорук сам
   зверне увагу»).
2. Тег надіслано — картка КВ (як і доти, handlers_messages) + цей модуль:
   - обирає НАЙСИЛЬНІШИЙ клан альянсу, якому гравець підходить за CL і медалями КВ за тиждень, з вільним місцем;
   - пише гравцю, куди радимо й чому, і про його КВ-колоди (метові / свої — з посиланням у бот);
   - пише соруку того клану «оформіть»; у гілку ротації спільного чату соруків — картку новачка;
   - місця немає в жодному підходящому клані — у гілку ротації пропозицію ланцюжка: кого з повного клану
     підвищити / понизити туди, де є місце, щоб звільнити місце новачку (кандидати — з /rotation).

Гра не дає ботам приймати чи переводити гравців — натискає завжди сорук; бот лише рахує й підказує.

Вимоги кланів — зі сходинок альянсу: CL — `min_mastery` (головне), медалі КВ за тиждень — число з тексту вимоги
(«КВ 2650+»), м'яко (CW_SOFT). Клан, куди «лише через академію», і клан без КВ (`skip_cw`) новачкам не радимо.

Повідомлення — rich (clan_bot/rich.py) із запасним звичайним текстом.
"""
import html
import re
import time

from .logging_config import module_logger

logger = module_logger(__name__)

STORE = "reception_auto"
TOPIC = "rotation_topic"
FIRST_PING_SEC = 10 * 60
REPEAT_SEC = 6 * 3600
MAX_PINGS = 4
KEEP_SEC = 3 * 86400
CAP = 50
META_TOP = 40
META_MATCH = 6
ROT_CANDIDATES = 5
CW_SOFT = 0.6     # «хоч якісь результати КВ»: середнє за тиждень ≥ 60% від вимоги клану (власник, 17.11.2026)

_CW_RE = re.compile(r"(?:КВ|CW)\s*(\d{3,5})\s*\+", re.I)


# --- стан очікування тегу ----------------------------------------------------------------------------------


def _store(db):
    return db.setdefault(STORE, {})


def reception_confs(db, chat_id):
    """Клани, для яких цей чат — приймальня (спільна приймальня альянсу — кілька)."""
    from . import reception

    return [c for c in (db.get("clans") or {}).values()
            if c and str(reception.reception_chat(c) or "") == str(chat_id)]


def on_join(db, chat_id, users, now=None):
    """Новачки в приймальні — чекаємо від них тег. Повертає, скількох записали."""
    if not reception_confs(db, chat_id):
        return 0
    now = int(now or time.time())
    st = _store(db).setdefault(str(chat_id), {})
    n = 0
    for u in users or []:
        if getattr(u, "is_bot", False):
            continue
        st[str(u.id)] = {"join": now, "pings": 0, "last": 0, "tag": None,
                         "name": (getattr(u, "first_name", None) or getattr(u, "username", None) or "")[:64]}
        n += 1
    return n


def _sent_id(res):
    """message_id з відповіді rich.send: ("rich", сирий словник) або ("fallback", Message)."""
    try:
        kind, r = res
        if isinstance(r, dict):
            return int((r.get("result") or r).get("message_id") or 0) or None
        return int(getattr(r, "message_id", 0) or 0) or None
    except Exception:  # noqa: BLE001
        return None


def drop_ping(bot, chat_id, rec):
    """Прибрати попереднє «чекаємо твій тег» (власник, 26.11.2026: стіна однакових нагадувань у приймальні)."""
    mid = (rec or {}).pop("msg", None)
    if mid and bot is not None:
        try:
            bot.delete_message(int(chat_id), int(mid))
            return True
        except Exception as e:  # noqa: BLE001 — старше 48 год або вже видалене
            logger.debug("reception_auto: нагадування %s не прибрано: %s", mid, e)
    return False


def on_tag(db, chat_id, uid, tag, bot=None):
    """Тег надіслано — нагадувати більше не треба, а останнє нагадування прибираємо."""
    rec = (_store(db).get(str(chat_id)) or {}).get(str(uid))
    if rec is not None:
        rec["tag"] = tag
        drop_ping(bot, chat_id, rec)
        return True
    return False


def on_leave(bot, db, chat_id, uid):
    """Людина вийшла з приймальні (сама чи її вилучили) — забуваємо й прибираємо нагадування."""
    users = _store(db).get(str(chat_id)) or {}
    rec = users.pop(str(uid), None)
    if rec is None:
        return False
    drop_ping(bot, chat_id, rec)
    return True


def due(db, now=None):
    """[(чат, uid, запис)] — кому саме зараз нагадати про тег; заодно прибирає давні записи."""
    now = int(now or time.time())
    out = []
    for chat, users in list(_store(db).items()):
        for uid, rec in list(users.items()):
            if now - int(rec.get("join") or 0) > KEEP_SEC:
                users.pop(uid, None)
                continue
            if rec.get("tag") or int(rec.get("pings") or 0) >= MAX_PINGS:
                continue
            nxt = int(rec["join"]) + FIRST_PING_SEC if not rec.get("pings") else int(rec.get("last") or 0) + REPEAT_SEC
            if now >= nxt:
                out.append((chat, uid, rec))
        if not users:
            _store(db).pop(chat, None)
    return out


def ping_html(uid, name, lang, first):
    from . import rich
    from .i18n import tr
    from .telegraph import IMG_BASE
    from .link_reply_bot import TAG_SHOT

    who = f'<a href="tg://user?id={int(uid)}">{rich.esc(name or "друже")}</a>'
    head = (tr(lang, f"👋 {who}, вітаємо в приймальні!", f"👋 {who}, welcome to the reception!") if first else
            tr(lang, f"⏰ {who}, ми досі чекаємо твій тег 🙂", f"⏰ {who}, we're still waiting for your tag 🙂"))
    return (f"<p>{head}</p>"
            + "<p>" + tr(lang, "Надішли сюди свій <b>ігровий тег</b> — він під ніком у профілі Clash Royale, "
                               "починається з #. Натисни на нього, і гра його скопіює.",
                         "Send your <b>player tag</b> here — it's under your name in the Clash Royale profile and "
                         "starts with #. Tap it and the game copies it.") + "</p>"
            + f'<img src="{IMG_BASE}{TAG_SHOT}"/>'
            + "<footer>" + tr(lang, "Бот одразу покаже твою статистику КВ і підбере клан.",
                              "The bot shows your war stats right away and picks a clan.") + "</footer>")


def ping_text(uid, name, lang, first):
    from .i18n import tr

    who = f'<a href="tg://user?id={int(uid)}">{html.escape(name or "друже")}</a>'
    return (tr(lang, f"👋 {who}, надішли сюди свій ігровий тег (під ніком у профілі гри, починається з #).",
               f"👋 {who}, send your player tag here (under your name in the game profile, starts with #).")
            if first else
            tr(lang, f"⏰ {who}, ми досі чекаємо твій ігровий тег (#…) 🙂", f"⏰ {who}, still waiting for your tag (#…) 🙂"))


def run_tick(bot, db, save, now=None):
    """Планувальник (щохвилини): нагадати мовчазним новачкам. Вийшов із чату — забуваємо. → скільком нагадали."""
    from . import rich

    now = int(now or time.time())
    todo = due(db, now)
    if not todo:
        return 0
    sent = 0
    for chat, uid, rec in todo:
        rec["pings"] = int(rec.get("pings") or 0) + 1      # позначка ДО надсилання: збій не повторюється щохвилини
        rec["last"] = now
    save(db)
    for chat, uid, rec in todo:
        try:
            m = bot.get_chat_member(int(chat), int(uid))
            if getattr(m, "status", "") in ("left", "kicked"):
                on_leave(bot, db, chat, uid)
                continue
        except Exception:  # noqa: BLE001
            pass
        confs = reception_confs(db, chat)
        lang = (confs[0].get("language") if confs else None) or "uk"
        first = rec["pings"] == 1
        drop_ping(bot, chat, rec)          # у чаті лишається лише останнє нагадування
        try:
            res = rich.send(bot, int(chat), ping_html(uid, rec.get("name"), lang, first), db=db,
                            fallback=lambda: bot.send_message(int(chat), ping_text(uid, rec.get("name"), lang, first),
                                                              parse_mode="HTML"))
            mid = _sent_id(res)
            if mid:
                rec["msg"] = mid
                try:                       # 🧹 і щоб «Прибрати» з приймальні забрало його разом із людиною
                    from . import reception_clean

                    reception_clean.remember_msg(db, chat, uid, mid, now=now)
                except Exception:  # noqa: BLE001
                    pass
            sent += 1
        except Exception as e:  # noqa: BLE001
            logger.info("reception_auto: нагадування %s у %s: %s", uid, chat, e)
    save(db)
    return sent


# --- вибір клану --------------------------------------------------------------------------------------------


def tier_cw_min(tier):
    """Мінімум медалей КВ за тиждень із тексту вимоги («КВ 2650+»); немає — 0."""
    m = _CW_RE.search(str(tier.get("req_uk") or "") + " " + str(tier.get("req_en") or ""))
    return int(m.group(1)) if m else 0


def direct_ok(tier):
    """Чи можна новачку з приймальні напряму: не «лише через академію» і не клан без КВ."""
    return not tier.get("skip_cw") and "академі" not in str(tier.get("req_uk") or "").lower()


def members_count(db, clan_tag):
    from .clan_api import normalize_tag

    t = normalize_tag(clan_tag)
    return sum(1 for p in (db.get("players") or {}).values()
               if p and p.get("in_clan") and normalize_tag(p.get("clan_tag") or "") == t)


def war_avg(entries):
    """Середні медалі КВ за тиждень — лише тижні, коли грав (колоди > 0). (середнє, тижнів) або (None, 0)."""
    played = [int(e.get("fame") or 0) for e in entries or [] if not e.get("absent") and int(e.get("decks_used") or 0)]
    if not played:
        return None, 0
    return round(sum(played) / len(played)), len(played)


def place(db, ladder, cl, avg, verdict=None):
    """
    Куди радити. → {"kind": "free"|"full"|"none", "clan": сходинка|None, "group": [сходинки], "fit": група,
    "gaps": [(що, треба, є)], "free_in": [(сходинка, вільно)]}.

    Власник, 17.11.2026: клан без КВ (PROSTIR) не радимо ніколи — це «затичка» для дуже слабких; «лише через
    академію» (Family) напряму теж ні. Головне — рівень колекції (CL ≥ min_mastery). КВ — м'яка умова: «хоч
    якісь результати» — середнє за тиждень не нижче CW_SOFT від вимоги клану; історії КВ немає — лише найнижча
    КВ-група. Найсильніша група, де підходить; у ній — клан із найбільшою кількістю вільних місць.

    Колоди (власник, 18.11.2026) важать більше за історію КВ: метові — до Clash_UA / Clash Team (вистачає CL), свої,
    не з мети — лише нижча КВ-група (Defenders / Black Eagles). Не знаємо колод — як вище.
    """
    war = [t for t in ladder if direct_ok(t)]
    if not war:
        return {"kind": "none", "clan": None, "group": [], "fit": None, "gaps": [], "free_in": []}
    groups = sorted({t.get("group", 0) for t in war}, reverse=True)
    lowest = groups[-1]

    def fits(t):
        if int(cl or 0) < int(t.get("min_mastery") or 0):
            return False
        if verdict == "own":
            return t.get("group", 0) == lowest
        if verdict == "meta":
            return True
        if avg is None:
            return t.get("group", 0) == lowest
        return avg >= CW_SOFT * tier_cw_min(t)

    for g in groups:
        ok = [t for t in war if t.get("group", 0) == g and fits(t)]
        if not ok:
            continue
        free = sorted(((CAP - members_count(db, t["tag"]), t) for t in ok), key=lambda x: -x[0])
        free_in = [(t, n) for n, t in free if n > 0]
        if free_in:
            return {"kind": "free", "clan": free_in[0][0], "group": ok, "fit": g, "gaps": [], "free": free_in[0][1],
                    "free_in": free_in}
        return {"kind": "full", "clan": None, "group": ok, "fit": g, "gaps": [], "free_in": []}
    t0 = [t for t in war if t.get("group", 0) == lowest][0]
    gaps = []
    if int(cl or 0) < int(t0.get("min_mastery") or 0):
        gaps.append(("CL", int(t0.get("min_mastery") or 0), int(cl or 0)))
    if avg is not None and avg < CW_SOFT * tier_cw_min(t0):
        gaps.append(("КВ", tier_cw_min(t0), avg))
    return {"kind": "none", "clan": None, "group": [t for t in war if t.get("group", 0) == lowest], "fit": None,
            "gaps": gaps, "free_in": []}


def deck_verdict(decks, snap=None):
    """"meta" — хоч одна КВ-колода з мети (≥6 карток з архетипом топ-40); "own" — свої; None — колод немає."""
    if not decks:
        return None
    if snap is None:
        from . import archive_store

        snap = archive_store.deck_meta() or {}
    arch = [set(a.get("ids") or []) for a in (snap.get("arch") or [])[:META_TOP]]
    meta = sum(1 for d in decks if any(len(set(d.get("ids") or []) & a) >= META_MATCH for a in arch))
    return "meta" if meta * 2 >= len(decks) else "own"


# --- тексти ---------------------------------------------------------------------------------------------------


def _decks_link(db, conf):
    try:
        from .handlers_commands import _bot_username, build_startapp_param

        chat = (conf or {}).get("main_chat_id")
        u = _bot_username()
        if chat and u:
            return f"https://t.me/{u}?startapp={build_startapp_param(chat, 'decks', 'M1')}"
    except Exception:  # noqa: BLE001
        pass
    return None


def user_html(name, cl, avg, weeks, pl, verdict, lang, decks_link=None, weeks_total=None):
    """
    Повідомлення новачку (власник, 17.11.2026): жирний вступ «відповідно до ваших результатів…», співвідношення
    «у вас / вимога», колоди, і — «якщо керівництво не має планів на це місце, пропонуємо вам; детальніше відпише
    адміністратор». Без обіцянки «сорук оформить найближчим часом».
    """
    from . import rich
    from .i18n import tr

    e = rich.esc
    ref = pl["clan"] or (pl["group"][0] if pl.get("group") else None)
    need_cl = int((ref or {}).get("min_mastery") or 0)
    need_cw = tier_cw_min(ref) if ref else 0
    mark = lambda ok: "✅" if ok else "⚠️"  # noqa: E731
    out = ["<p><b>" + tr(lang, "Відповідно до ваших результатів КВ і рівня колекції:",
                         "Based on your war results and collection level:") + "</b></p>"]
    rows = [[tr(lang, "Рівень колекції", "Collection level"), f"<b>{int(cl or 0)}</b>",
             (f"{need_cl}+ {mark(int(cl or 0) >= need_cl)}" if need_cl else "—")],
            [tr(lang, "КВ за тиждень", "War per week"),
             (f"<b>{avg:,}</b>".replace(",", " ") + " · " + tr(lang, f"{weeks} тиж.", f"{weeks} wks")) if avg is not None
             else tr(lang, "немає даних", "no data"),
             (f"{need_cw}+ {mark(avg is not None and avg >= need_cw)}" if need_cw else "—")],
            [tr(lang, "КВ-колоди", "War decks"),
             {"meta": tr(lang, "метові 💪", "meta 💪"), "own": tr(lang, "свої, не з мети", "custom")}.get(
                 verdict, tr(lang, "не знайшли", "not found")), ""]]
    out.append(rich.table(["", tr(lang, "У вас", "You"), tr(lang, "Вимога", "Required")], rows))
    if pl["kind"] == "free":
        names = " / ".join(f"<b>{e(t['name'])}</b>" for t, _n in pl["free_in"])
        out.append("<p>" + tr(lang, f"Маємо вільне місце в {names}. <b>Якщо керівництво не має планів на це місце</b>, "
                                    "пропонуємо його вам.",
                              f"There's a free spot in {names}. <b>If the leadership has no plans for it</b>, it's yours.")
                   + "</p>")
    elif pl["kind"] == "full":
        names = " / ".join(f"<b>{e(t['name'])}</b>" for t in pl["group"])
        out.append("<p>" + tr(lang, f"Вам підходить {names}, але зараз там немає вільних місць — керівництво подивиться, "
                                    "що можна зробити.",
                              f"You fit {names}, but there are no free spots right now — the leadership will see what "
                              "can be done.") + "</p>")
    else:
        gap = ", ".join(f"{g[0]} {g[1]}+ ({tr(lang, 'зараз', 'now')} {g[2]})" for g in pl["gaps"])
        out.append("<p>" + tr(lang, "Поки до наших кланів трохи бракує" + (f": {gap}" if gap else "") + ".",
                              "Not quite there for our clans yet" + (f": {gap}" if gap else "") + ".") + "</p>")
    if verdict == "own" and decks_link:
        out.append("<p>🃏 " + tr(lang, "Сильніший КВ-сет під ваші картки допоможе скласти наш бот", "Our bot helps build "
                                       "a stronger war set for your cards") + f' — <a href="{e(decks_link)}">'
                   + tr(lang, "відкрити", "open") + "</a>.</p>")
    elif verdict == "meta" and decks_link:
        out.append(f'<p>🃏 <a href="{e(decks_link)}">' + tr(lang, "Ще КВ-сети — у нашому боті", "More war sets in our bot")
                   + "</a></p>")
    out.append("<p><i>" + tr(lang, "Детальніше вам відпише адміністратор цього чату.",
                             "A chat admin will reply with details.") + "</i></p>")
    return "".join(out)


def user_text(cl, avg, pl, lang):
    from .i18n import tr

    if pl["kind"] == "free":
        names = " / ".join(html.escape(t["name"]) for t, _n in pl["free_in"])
        return tr(lang, f"🧭 Маємо вільне місце в <b>{names}</b>. Якщо керівництво не має планів на нього, пропонуємо "
                        "вам. Детальніше відпише адміністратор чату.",
                  f"🧭 There's a free spot in <b>{names}</b>. A chat admin will reply with details.")
    if pl["kind"] == "full":
        return tr(lang, "🧭 Вам підходить " + " / ".join(html.escape(t["name"]) for t in pl["group"])
                  + " — зараз там немає місць. Детальніше відпише адміністратор чату.",
                  "🧭 You fit " + " / ".join(html.escape(t["name"]) for t in pl["group"]) + " — full right now.")
    return tr(lang, "🧭 Поки до наших кланів трохи бракує. Детальніше відпише адміністратор чату.",
              "🧭 Not quite there yet. A chat admin will reply with details.")


def staff_html(user, player_tag, pdata, cl, avg, weeks, pl, verdict, lang, rotation=None):
    """Картка новачка для соруків: хто, тег, CL, КВ, куди радимо; повно — ланцюжок ротації."""
    from . import rich
    from .i18n import tr

    e = rich.esc
    # Власник, 18.11.2026: Telegram — посилання на людину + її @нік (за id посилання не завжди тегає, @ — завжди);
    # ігровий акаунт — нік, що веде на RoyaleAPI, тег поруч кодом (скопіювати для пошуку в грі).
    uname = getattr(user, "username", None)
    who = (f'<a href="tg://user?id={int(user.id)}">{e(getattr(user, "first_name", None) or user.id)}</a>'
           + (f" · @{e(uname)}" if uname else ""))
    nick = e((pdata or {}).get("name") or player_tag)
    game = f'<a href="https://royaleapi.com/player/{e(player_tag)}">{nick}</a> · <code>#{e(player_tag)}</code>'
    out = [f"<h4>🚪 {tr(lang, 'Новачок у приймальні', 'Newcomer in the reception')}</h4>",
           f"<p>👤 {who}</p><p>🎮 {game}</p>"]
    rows = [["CL", f"<b>{int(cl or 0)}</b>"],
            [tr(lang, "КВ за тиждень", "War per week"),
             f"<b>{avg}</b> ({weeks} {tr(lang, 'тиж.', 'wks')})" if avg is not None else "—"],
            [tr(lang, "Кубки", "Trophies"), str((pdata or {}).get("trophies") or "—")],
            [tr(lang, "Колоди", "Decks"), {"meta": tr(lang, "метові", "meta"), "own": tr(lang, "свої", "custom")}.get(
                verdict, tr(lang, "КВ останнім часом не грав", "no recent war battles"))]]
    out.append(rich.table(None, rows))
    if pl["kind"] == "free":
        out.append("<p>✅ " + tr(lang, f"Радимо <b>{e(pl['clan']['name'])}</b> (вільно {pl['free']}). Оформіть!",
                                 f"Suggest <b>{e(pl['clan']['name'])}</b> ({pl['free']} free). Please invite!") + "</p>")
    elif pl["kind"] == "joined":
        d = pl.get("days") or 0
        when = tr(lang, "сьогодні", "today") if d < 1 else tr(lang, f"{int(d)} дн. тому", f"{int(d)} d ago")
        out.append("<p>✅ " + tr(lang, f"Уже в <b>{e(pl['clan']['name'])}</b> (вступив {when}). Оформіть: додайте в чат "
                                       "клану й прив'яжіть.",
                                 f"Already in <b>{e(pl['clan']['name'])}</b> (joined {when}). Please add to the clan "
                                 "chat and link.") + "</p>")
    elif pl["kind"] == "none":
        gap = ", ".join(f"{g[0]} {g[1]}+ ({g[2]})" for g in pl["gaps"])
        out.append("<p>🌱 " + tr(lang, "До наших кланів поки не дотягує", "Not ready for our clans yet")
                   + (f": {gap}" if gap else "") + ".</p>")
    if rotation:
        out.append(rotation)
    return "".join(out)


def rotation_html(db, ladder, pl, lang, rows_fn=None):
    """
    Підходящі клани (pl["group"]) повні — як звільнити місце. Сусідні групи з вільними місцями: вище — кандидати
    на підвищення з повного клану, нижче — на пониження (ті самі, що в /rotation). Нічого вільного — лише
    кандидати на пониження: обмін.
    """
    from . import rich
    from .i18n import tr

    if rows_fn is None:
        from .cw_rotation import _clan_rotation_rows as rows_fn
    e = rich.esc

    def who(r):
        # Нік — посилання на Telegram гравця (сорук одразу пише/тегає), поруч — профіль у грі.
        name = rich.esc(html.unescape(str(r.get("name") or r.get("tag") or "")))
        pdb = r.get("p_db") or (db.get("players") or {}).get(str(r.get("tag") or "").upper()) or {}
        uid = pdb.get("telegram_user_id")
        tg = str(r.get("tg") or pdb.get("tg") or "").strip()
        if uid:
            nick = f'<a href="tg://user?id={int(uid)}">{name}</a>'
        elif tg.startswith("@"):
            nick = f'<a href="https://t.me/{rich.esc(tg[1:])}">{name}</a>'
        else:
            nick = name
        return nick + f' <a href="https://royaleapi.com/player/{rich.esc(r.get("tag") or "")}">↗</a>'

    def tbl(rows, caption):
        body = [[who(r), f"<b>{float(r.get('analytics') or 0):.1f}</b>", f"{int(round(float(r.get('per_week') or 0)))}",
                 f"{r.get('weeks', '?')}/{r.get('weeks_total', 5)}", str(int(r.get("cl") or 0) or "—")]
                for r in (rows or [])[:ROT_CANDIDATES]]
        return rich.table([tr(lang, "Гравець", "Player"), tr(lang, "Анал.", "Avg"), tr(lang, "За 16 кол.", "Per 16"),
                           tr(lang, "Тижні", "Weeks"), "CL"], body, caption=caption,
                          align={1: "right", 2: "right", 3: "center", 4: "right"})

    fit = pl.get("fit")
    war = [t for t in ladder if not t.get("skip_cw")]
    free = {t["tag"]: CAP - members_count(db, t["tag"]) for t in war}
    higher = [t for t in war if t.get("group", 0) > fit and free.get(t["tag"], 0) > 0]
    lower = [t for t in war if t.get("group", 0) < fit and free.get(t["tag"], 0) > 0]
    out = ["<h4>🔄 " + tr(lang, "Місця немає — пропозиція ротації", "No spot — rotation proposal") + "</h4>",
           "<p>" + tr(lang, "Повні: ", "Full: ") + ", ".join(f"<b>{e(t['name'])}</b>" for t in pl["group"]) + "</p>"]
    for t in pl["group"]:
        idx = next((i for i, x in enumerate(ladder) if x["tag"] == t["tag"]), None)
        if idx is None:
            continue
        try:
            up, down, _m, _n = rows_fn(idx, t, ladder, max_promote=ROT_CANDIDATES, max_demote=ROT_CANDIDATES)
        except Exception as e2:  # noqa: BLE001
            logger.info("reception_auto: кандидати %s: %s", t["tag"], e2)
            up, down = [], []

        if higher and up:
            dst = " / ".join(f"{e(h['name'])} ({tr(lang, 'вільно', 'free')} {free[h['tag']]})" for h in higher)
            out.append(tbl(up, f"⬆️ {e(t['name'])} → {dst}"))
        if lower and down:
            dst = " / ".join(f"{e(h['name'])} ({tr(lang, 'вільно', 'free')} {free[h['tag']]})" for h in lower)
            out.append(tbl(down, f"⬇️ {e(t['name'])} → {dst}"))
        if not higher and not lower and down:
            out.append(tbl(down, "↔️ " + tr(lang, f"{e(t['name'])}: вільних місць в альянсі немає — кандидати на вихід",
                                            f"{e(t['name'])}: no free spots in the alliance — candidates to leave")))
    out.append("<footer>" + tr(lang, "Переведіть одного з таблиці — і новачок займе звільнене місце. Анал. — медалі "
                                     "на колоду за 5 тижнів, тижні — скільки з останніх зіграв.",
                               "Move one player from a table — the newcomer takes the freed spot. Avg — medals per "
                               "deck over 5 weeks, weeks — how many of the last ones played.") + "</footer>")
    return "".join(out)


# --- куди писати соруку ----------------------------------------------------------------------------------------


def set_topic(db, alliance_id, chat_id, thread_id):
    db.setdefault(TOPIC, {})[str(alliance_id)] = {"chat": int(chat_id), "thread": int(thread_id) if thread_id else None}


def topic_of(db, alliance_id):
    return (db.get(TOPIC) or {}).get(str(alliance_id))


def _send(bot, db, chat, html_text, fallback_text, thread=None):
    from . import rich

    def fb():
        kw = {"parse_mode": "HTML", "disable_web_page_preview": True}
        if thread:
            kw["message_thread_id"] = thread
        return bot.send_message(int(chat), fallback_text, **kw)

    try:
        rich.send(bot, int(chat), html_text, db=db, fallback=fb, thread_id=thread)
    except Exception as e:  # noqa: BLE001
        logger.info("reception_auto: у %s не пішло: %s", chat, e)


def leader_link(db, clan_tag, members_fn=None):
    """Лідер клану в грі як згадка Telegram (tg://user / @нік) або його нік; None — не знайшли."""
    from .clan_api import normalize_tag

    if members_fn is None:
        from .clan_api import api_request

        members_fn = lambda t: api_request("members", clan_tag=t)  # noqa: E731
    try:
        items = (members_fn(normalize_tag(clan_tag)) or {}).get("items") or []
    except Exception:  # noqa: BLE001
        items = []
    m = next((x for x in items if str(x.get("role") or "").lower() == "leader"), None)
    if not m:
        return None
    p = (db.get("players") or {}).get(normalize_tag(m.get("tag") or "")) or {}
    name = html.escape(str(m.get("name") or ""))
    if p.get("telegram_user_id"):
        return f'<a href="tg://user?id={int(p["telegram_user_id"])}">{name}</a>'
    tg = str(p.get("tg") or "").strip()
    if tg.startswith("@"):
        return f'{name} ({html.escape(tg)})'
    return name


HOME_DAYS = 7     # стільки днів ПІДРЯД у клані альянсу — уже «свій»; менше — щойно прийняли, треба оформити


def tenure_days(db, player_tag, clan_tag, now=None, events=None):
    """
    Скільки днів гравець ПІДРЯД у цьому клані (від останнього вступу). 0 — бот ще не бачив його в клані
    (щойно вступив, синхронізація раз на 2 хв); None — вступ давніший за журнал бота (давно свій).
    """
    from .clan_api import normalize_tag

    t, c = normalize_tag(player_tag), normalize_tag(clan_tag)
    p = (db.get("players") or {}).get(t) or {}
    if not p.get("in_clan") or normalize_tag(p.get("clan_tag") or "") != c:
        return 0.0
    if events is None:
        from . import archive_store

        events = archive_store.member_events() or []
    joins = [int(e.get("ts") or 0) for e in events
             if e.get("type") == "join" and normalize_tag(e.get("tag") or "") == t
             and normalize_tag(e.get("clan_tag") or "") == c]
    if not joins:
        return None
    return max(0.0, (int(now or time.time()) - max(joins)) / 86400)


def joined_html(name, clan_name, days, lang):
    """Щойно прийняли в клан альянсу й прийшов у приймальню — його треба оформити (власник, 20.11.2026)."""
    from . import rich
    from .i18n import tr

    e = rich.esc
    return ("<p>🎉 " + tr(lang, f"{e(name)}, бачимо — тебе прийняли в <b>{e(clan_name)}</b>!",
                          f"{e(name)}, we see you've joined <b>{e(clan_name)}</b>!") + "</p>"
            + "<p><i>" + tr(lang, "Адміністратор оформить тебе: додасть у чат клану й підкаже, що далі.",
                            "An admin will sort you out: add you to the clan chat and explain what's next.")
            + "</i></p>")


def in_alliance_html(name, clan_name, leader, lang):
    """Гравець уже в клані нашого альянсу: привітати й підказати, до кого з питаннями (власник, 17.11.2026)."""
    from . import rich
    from .i18n import tr

    e = rich.esc
    out = ["<p>👋 " + tr(lang, f"{e(name)}, ти вже в клані <b>{e(clan_name)}</b> нашого альянсу — вітаємо 🙂",
                         f"{e(name)}, you're already in <b>{e(clan_name)}</b>, part of our alliance — welcome 🙂")
           + "</p>",
           "<p>" + tr(lang, "Питання щодо клану чи ротації — до лідера клану",
                      "Questions about the clan or rotation — ask the clan leader")
           + (f": {leader}" if leader else "") + ".</p>"]
    return "".join(out)


def handle_tag(bot, db, chat_id, message, player_tag, pdata, cl, entries, decks, conf, lang, rated_decks=None):
    """Після картки КВ у приймальні: порада новачку, соруку, у гілку ротації."""
    from . import alliance, rich

    user = message.from_user
    on_tag(db, chat_id, user.id, player_tag, bot=bot)
    aid, _rec = alliance.alliance_for_clan(conf.get("tag"))
    ladder = alliance.ladder_for_clan(conf.get("tag")) or []
    if not ladder:
        return None
    from .clan_api import normalize_tag

    cur = normalize_tag(((pdata or {}).get("clan") or {}).get("tag") or "")
    home = next((t for t in ladder if normalize_tag(t["tag"]) == cur), None) if cur else None
    days = tenure_days(db, player_tag, cur) if home else None
    if home and days is not None and days < HOME_DAYS:
        # Щойно прийняли (менше тижня підряд) і прийшов у приймальню — оформити: новачку «тебе прийняли»,
        # сорукам ЦЬОГО клану — картка «уже в клані, оформіть» (власник, 20.11.2026).
        txt = joined_html(user.first_name or (pdata or {}).get("name") or "", home["name"], days, lang)
        try:
            rich.send(bot, int(chat_id), txt, db=db, reply_to=message.message_id,
                      fallback=lambda: bot.send_message(int(chat_id), txt.replace("<p>", "").replace("</p>", "\n"),
                                                        parse_mode="HTML", reply_to_message_id=message.message_id))
        except Exception as e:  # noqa: BLE001
            logger.info("reception_auto: «щойно прийняли»: %s", e)
        hc = (db.get("clans") or {}).get(normalize_tag(home["tag"])) or {}
        avg, weeks = war_avg(entries)
        verdict = deck_verdict(decks) or deck_verdict(rated_decks or [])
        pj = {"kind": "joined", "clan": home, "group": [home], "fit": None, "gaps": [], "free_in": [], "days": days}
        card = staff_html(user, player_tag, pdata, cl, avg, weeks, pj, verdict, lang)
        if hc.get("log_chat_id"):
            _send(bot, db, hc["log_chat_id"], card, html.escape(f"🚪 #{player_tag} — уже в {home['name']}, оформіть"))
        return {"place": pj, "verdict": verdict, "rich": None}
    if home:
        # Уже в клані альянсу тиждень і більше — ні поради «куди вступати», ні повідомлень соруку.
        lead = leader_link(db, cur)
        txt = in_alliance_html(user.first_name or (pdata or {}).get("name") or "", home["name"], lead, lang)
        try:
            rich.send(bot, int(chat_id), txt, db=db, reply_to=message.message_id,
                      fallback=lambda: bot.send_message(int(chat_id), txt.replace("<p>", "").replace("</p>", "\n"),
                                                        parse_mode="HTML", reply_to_message_id=message.message_id))
        except Exception as e:  # noqa: BLE001
            logger.info("reception_auto: «вже в альянсі»: %s", e)
        return {"place": {"kind": "home", "clan": home}, "verdict": None, "rich": None}
    avg, weeks = war_avg(entries)
    # КВ-колоди важливіші; немає — колоди з рейтингових боїв (як він грає взагалі).
    verdict = deck_verdict(decks) or deck_verdict(rated_decks or [])
    pl = place(db, ladder, cl, avg, verdict)
    target_conf = (db.get("clans") or {}).get(str(pl["clan"]["tag"]).upper()) if pl.get("clan") else None
    link = _decks_link(db, target_conf or conf)
    # 1) новачку — відповіддю на його тег
    try:
        rich_ok = rich.send(bot, int(chat_id), user_html(user.first_name, cl, avg, weeks, pl, verdict, lang, link), db=db,
                            reply_to=message.message_id,
                            fallback=lambda: bot.send_message(int(chat_id), user_text(cl, avg, pl, lang),
                                                              parse_mode="HTML",
                                                              reply_to_message_id=message.message_id))
    except Exception as e:  # noqa: BLE001
        rich_ok = None
        logger.info("reception_auto: порада новачку: %s", e)
    # 2) соруку клану, де є місце; 3) у гілку ротації — картка, а коли повно — ще й ланцюжок
    rot = rotation_html(db, ladder, pl, lang) if pl["kind"] == "full" else None
    card = staff_html(user, player_tag, pdata, cl, avg, weeks, pl, verdict, lang, rot)
    plain = f"🚪 #{player_tag} · CL {int(cl or 0)} · {pl['kind']}" + (f" → {pl['clan']['name']}" if pl.get("clan") else "")
    # Маршрут (власник, 17.11.2026): є місце — ЛИШЕ в чат соруків того клану; повно — у спільну гілку ротації.
    if pl["kind"] in ("free", "none"):
        if target_conf and target_conf.get("log_chat_id"):
            _send(bot, db, target_conf["log_chat_id"], card, html.escape(plain))
        return {"place": pl, "verdict": verdict, "rich": rich_ok}
    tp = topic_of(db, aid) if aid else None
    if tp:
        _send(bot, db, tp["chat"], card, html.escape(plain), thread=tp.get("thread"))
    elif rot:
        # Гілку ще не вказали — ланцюжок у чати соруків підходящих повних кланів.
        for t in pl["group"]:
            c = (db.get("clans") or {}).get(str(t["tag"]).upper()) or {}
            if c.get("log_chat_id"):
                _send(bot, db, c["log_chat_id"], card, html.escape(plain))
    return {"place": pl, "verdict": verdict, "rich": rich_ok}
