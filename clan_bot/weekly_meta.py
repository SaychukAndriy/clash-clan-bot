"""
Щотижневий пост «мета оновилась» у чат клану (варіант А, узгоджено 14.09.2026).

Що: щосереди о 12:00 за часом клану — останній тренувальний день, приблизно за
добу до першого бойового — одна картинка з топ-3 КВ-сетами топ-гравців світу,
текст «перевір свої колоди» і три кнопки «Сет 1/2/3», що відкривають застосунок
одразу на цьому сеті (там кожну колоду копіюють у гру окремо).

Чому так:
- картинка одна на всіх — мета спільна, тож малюємо раз на прохід, а не на клан;
- у групі Telegram не дає кнопку «відкрити застосунок», тому посилання
  t.me/<бот>?startapp=… (так уже працюють інші кнопки бота в чатах);
- сети — ті самі, що в застосунку «Топ світу 500 → КВ-сети», і в тому ж порядку
  (за перемогами): «Сет 1» у пості = перший у застосунку;
- знімок мети старший за 3 доби — поста немає: стара мета під підписом «оновилась»
  була б неправдою.

Перемикач клану — `weekly_meta_post` у «Налаштуваннях», типово увімкнений.

**Джерело з 17.09.2026 (погоджено):** справжні КВ-сети «Мети КВ» — гравці топ-50 кланів КВ, порядок
за надійним відсотком (`deck_meta_run.clan_war_sets`). **З 07.10.2026 — три найсильніші, як 1–2–3 у
застосунку**; 👑 — лише значок біля імені. (Правило «спершу 👑» на початку сезону 05.10 витягло сети з 21-го,
47-го й 55-го місць, бо Ultimate було лише в п'ятьох.) Кнопки ведуть на «Мета КВ → КВ-сети»
(`M<n>`). Немає свіжих сетів мети — як доти, сети топ-гравців рейтингу (`S<n>`).
"""
import io
import time

from .logging_config import module_logger

logger = module_logger(__name__)

POST_WEEKDAY = 2          # середа (0 = понеділок)
POST_HOUR = 12
POST_WINDOW_MIN = 30      # тік щопівхвилини; бот міг лежати — добираємо в межах пів години
MAX_SNAPSHOT_AGE_SEC = 3 * 24 * 3600
TOP_SETS = 3
SETTING = "weekly_meta_post"

W = 1000
BG = (23, 33, 43)
CARD = (35, 46, 60)
TEXT = (255, 255, 255)
HINT = (141, 154, 168)
GOLD = (240, 195, 90)
OK = (75, 208, 122)


def is_due(now_local, fired_key_seen):
    """Чи зараз вікно поста й чи його ще не було сьогодні."""
    if fired_key_seen or now_local.weekday() != POST_WEEKDAY:
        return False
    mins = now_local.hour * 60 + now_local.minute
    return POST_HOUR * 60 <= mins < POST_HOUR * 60 + POST_WINDOW_MIN


def top_sets(ranked, now=None, n=TOP_SETS, arch=None):
    """Топ-N справжніх КВ-сетів зі знімка Ranked або [] (порожньо/застаріло). Порядок — `set_rank`."""
    from . import set_rank

    r = ranked or {}
    gen = int(r.get("generated") or 0)
    if not gen or (now or time.time()) - gen > MAX_SNAPSHOT_AGE_SEC:
        return []
    out = []
    for s in set_rank.rank(r.get("war_sets"), arch):
        decks = [d for d in (s.get("decks") or []) if len(d.get("ids") or []) == 8]
        if len(decks) >= 3:
            # _wi — місце в знімку: кнопка веде на цей сет у застосунку.
            out.append(dict(s, decks=decks[:4], _wi=s["wi"]))
        if len(out) >= n:
            break
    return out


def meta_sets(world, now=None, n=TOP_SETS):
    """Топ-N КВ-сетів «Мети КВ» у порядку застосунку (за силою). [] — знімок порожній чи старий."""
    w = world or {}
    gen = int(w.get("generated") or 0)
    if not gen or (now or time.time()) - gen > MAX_SNAPSHOT_AGE_SEC:
        return []
    from . import set_rank

    good = []
    for s in set_rank.rank(w.get("war_sets"), w.get("arch")):
        decks = [d for d in (s.get("decks") or []) if len(d.get("ids") or []) == 8]
        # Усі чотири колоди — метові архетипи (власник, 14.10.2026: сет «2E Vïpęř» з самоклепкою Hog + Goblin
        # Barrel + Elite Barbarians виглядав незбалансовано — потрапив у топ лише завдяки рахунку 9–1).
        if len(decks) >= 4 and int(s.get("meta_n") or 0) >= 4:
            good.append(dict(s, decks=decks[:4], _wi=s["wi"], _src="meta"))
        if len(good) >= n:
            break
    return good


POST_T100 = 2      # 🏆 скільки сетів топ-100 у пості (власник, 14.10.2026: «2 сети із топ 100 і 1 топ мета КВ»)


def post_sets(world, now=None, n=TOP_SETS, t100=None):
    """
    Сети для поста середи: POST_T100 сетів гравців, що будь-коли фінішували в топ-100 світу (вкладка «🏆 Топ 100»,
    суворі першими), і решта до n — найсильніші з «Мети КВ» (без тих самих гравців). Сетів топ-100 менше —
    добираємо метою, щоб пост не пропав. `_src` — "t100" / "meta", `_ti` — місце у вкладці «Топ 100».
    """
    from . import archive_store

    t = archive_store.top100() if t100 is None else t100
    t = t or {}
    gen = int(t.get("generated") or 0)
    tops = []
    if gen and (now or time.time()) - gen <= MAX_SNAPSHOT_AGE_SEC:
        for i, s in enumerate(t.get("sets") or []):
            decks = [d for d in (s.get("decks") or []) if len(d.get("ids") or []) == 8]
            if len(decks) >= 4:
                tops.append(dict(s, decks=decks[:4], _ti=i, _src="t100"))
            if len(tops) >= POST_T100:
                break
    seen = {str(x.get("tag") or "") for x in tops}
    meta = [m for m in meta_sets(world, now=now, n=n + POST_T100) if str(m.get("tag") or "") not in seen]
    return (tops + meta)[:n] if (tops or meta) else []


def _pct(w, n):
    return round(w / n * 100) if n else 0


def power_text(s, uk=True):
    """«сила 98» (set_rank) — або, у сета без оцінки, відсоток перемог, як доти."""
    if s.get("power") is not None:
        return f"{'сила' if uk else 'power'} {s['power']}"
    return f"{_pct(s.get('wins', 0), s.get('decided', 0))}%"


def caption_name(s):
    """
    Нік для ТЕКСТУ поста: без емодзі й символів, але будь-якою писемністю.

    Доти текст чистився тим самим фільтром, що й картинка (лише латиниця й кирилиця, бо
    шрифт картинки інших не має), і гравець «屠殺者» ставав «?» (16.09.2026). Telegram
    ієрогліфи показує — вирізати їх із тексту нема причини.
    """
    import re
    import unicodedata

    text = unicodedata.normalize("NFC", str(s.get("name") or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] not in ("S", "C")
                   and unicodedata.category(ch) != "Mn")
    text = re.sub(r"\s+", " ", text).strip()
    return text or ("#" + str(s.get("tag") or "").lstrip("#") if s.get("tag") else "?")


def image_name(s):
    """Нік для КАРТИНКИ: шрифт знає лише латиницю й кирилицю; нічого не лишилось — тег."""
    from .profile_card import clean_text

    return clean_text(s.get("name")) or ("#" + str(s.get("tag") or "").lstrip("#") if s.get("tag") else "")


HINT_UK = ("💡 У «Колодах» увімкни «⬆ Моя прокачка» — нагорі стануть сети, що найкраще лягають на твої рівні, "
           "а «🧩 Сет під мою прокачку» складе чотири колоди саме під тебе.")
HINT_EN = ("💡 In “Decks” turn on “⬆ My levels” — the sets that fit your levels best go on top, "
           "and “🧩 Set for my levels” builds four decks just for you.")


def caption(sets, lang):
    uk = lang != "en"
    meta = bool(sets) and sets[0].get("_src") == "meta"
    n_t100 = sum(1 for s in sets if s.get("_src") == "t100")
    if n_t100:
        head = (f"📅 Мета КВ оновилась!\n\nЗавтра війна — перевір свої колоди. Цього тижня: {n_t100} "
                f"{'сет' if n_t100 == 1 else 'сети'} гравців, які фінішували в топ-100 світу, і найсильніший сет "
                "топ-кланів КВ. Тапни «Сет», щоб скопіювати колоди в гру." if uk else
                f"📅 The war meta is updated!\n\nWar starts tomorrow — check your decks. This week: {n_t100} "
                f"set{'s' if n_t100 > 1 else ''} of players who finished in the world top 100 and the strongest set "
                "of the top war clans. Tap a “Set” to copy its decks into the game.")
    elif meta:
        head = ("📅 Мета КВ оновилась!\n\nЗавтра війна — перевір свої колоди. Ось 3 сети найкращих гравців "
                "топ-кланів КВ світу цього тижня, тапни «Сет», щоб скопіювати колоди в гру." if uk else
                "📅 The war meta is updated!\n\nWar starts tomorrow — check your decks. Here are 3 sets of the "
                "best players from the world's top war clans this week; tap a “Set” to copy its decks into the game.")
    else:
        head = ("📅 Мета КВ оновилась!\n\nЗавтра війна — перевір свої колоди. Ось 3 сети топ-гравців "
                "світу цього тижня, тапни «Сет», щоб скопіювати колоди в гру." if uk else
                "📅 The war meta is updated!\n\nWar starts tomorrow — check your decks. Here are 3 sets "
                "of the world's top players this week; tap a “Set” to copy its decks into the game.")
    import html as _h

    lines = []
    for i, s in enumerate(sets, 1):
        res = f"{power_text(s, uk)} · {s.get('wins', 0)}–{s.get('decided', 0) - s.get('wins', 0)}"
        mark = t100_mark(s, uk) + (" 👑" if s.get("ult") else "") + (f" 🏆#{s['top_rank']}" if s.get("top_rank") else "")
        lines.append(f"{'Сет' if uk else 'Set'} {i} — {player_link(s)}{mark} · {res}")
    # HTML (14.10.2026): нік — посиланням на RoyaleAPI гравця, щоб одним дотиком глянути його профіль і бої.
    return _h.escape(head, quote=False) + "\n\n" + "\n".join(lines) + "\n\n" + _h.escape(HINT_UK if uk else HINT_EN, quote=False)


def t100_mark(s, uk=True):
    """« 🏆 топ-100 ×11» — сет гравця, що фінішував у топ-100 світу (скільки разів)."""
    if s.get("_src") != "t100" and not s.get("top100_n"):
        return ""
    n = int(s.get("top100_n") or 1)
    return f" 🏆 {'топ' if uk else 'top'}-100" + (f" ×{n}" if n > 1 else "")


def player_link(s):
    """Нік (HTML) посиланням на сторінку гравця в RoyaleAPI; без тегу — просто нік."""
    import html as _h

    name = _h.escape(caption_name(s), quote=False)
    tag = str(s.get("tag") or "").lstrip("#").upper()
    return f'<a href="https://royaleapi.com/player/{_h.escape(tag)}">{name}</a>' if tag else name


def render(sets, lang, sprite_png, sprite_index):
    """PNG: три колонки — три сети, у кожній чотири колоди по 8 карток (4×2)."""
    from PIL import Image, ImageDraw

    from .profile_card import _font, _tile, clean_text

    uk = lang != "en"
    sprite = Image.open(io.BytesIO(sprite_png)).convert("RGBA") if sprite_png else None
    pad, gap = 40, 32
    col_w = (W - 2 * pad - 2 * gap) // 3
    tile = (col_w - 3 * 4) // 4
    tile_h = int(tile * (sprite_index or {}).get("h", 6) / max(1, (sprite_index or {}).get("w", 5)))
    deck_h = 2 * tile_h + 4 + 10
    top = 150
    H = top + 70 + 4 * deck_h + 3 * 10 + 110
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((pad, 34), "Мета КВ тижня" if uk else "War meta of the week", font=_font(46, True), fill=TEXT)
    meta = bool(sets) and sets[0].get("_src") in ("meta", "t100")
    n_t100 = sum(1 for s in sets[:3] if s.get("_src") == "t100")
    sub = (("Гравці, що фінішували в топ-100 світу, і найсильніший сет топ-кланів КВ" if uk else
            "Players who finished in the world top 100 and the strongest top-clan war set") if n_t100 else
           ("Сети найкращих гравців топ-кланів КВ світу" if uk else "Sets of the best players of the world's top war clans")
           if meta else ("Справжні КВ-сети топ-гравців світу" if uk else "Real war sets of the world's top players"))
    d.text((pad, 96), sub, font=_font(24), fill=HINT)
    for c, s in enumerate(sets[:3]):
        x0 = pad + c * (col_w + gap)
        d.rounded_rectangle((x0 - 8, top - 8, x0 + col_w + 8, H - 80), radius=18, fill=CARD)
        d.text((x0 + 4, top + 2), f"{'Сет' if uk else 'Set'} {c + 1}", font=_font(30, True), fill=GOLD)
        if s.get("_src") == "t100":
            nm = image_name(s)
            n = int(s.get("top100_n") or 1)
            # Ієрогліфи шрифт картинки не малює (тоді image_name дає тег) — пишемо «ТОП-100 ×11», нік є в підписі.
            name = (f"ТОП-100 ×{n}" if n > 1 else "ТОП-100") if nm.startswith("#") else nm[:13] + " · ТОП-100"
            d.text((x0 + 4, top + 38), name, font=_font(18, True), fill=GOLD)
        else:
            name = image_name(s)[:18]
            d.text((x0 + 4, top + 38), name, font=_font(18), fill=HINT)
        res = power_text(s, uk)
        f = _font(26, True)
        d.text((x0 + col_w - 4 - d.textlength(res, font=f), top + 4), res, font=f, fill=OK)
        y = top + 70
        for deck in s.get("decks") or []:
            evo = {a: b for a, b in (deck.get("evo") or [])}
            for i, cid in enumerate(deck.get("ids") or []):
                if sprite is None:
                    break
                t = _tile(sprite, sprite_index, cid, evo.get(cid, 0), tile)
                if t is not None:
                    img.paste(t, (x0 + (i % 4) * (tile + 4), y + (i // 4) * (tile_h + 4)), t)
            y += deck_h + 10
    tip = ("Порада: увімкни «Моя прокачка» — нагорі сети під твої картки"
           if uk else "Tip: turn on “My levels” — sets that fit your cards go on top")
    # Кегль підбираємо під ширину: переклад чи правка тексту не мають вилазити за край.
    size = 26
    while size > 14 and d.textlength(tip, font=_font(size)) > W - 2 * pad:
        size -= 1
    d.text((pad, H - 58), tip, font=_font(size), fill=GOLD)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def set_param(s, n):
    """Куди веде «Сет N»: T<місце> — «🏆 Топ 100», M<місце> — «Мета КВ → КВ-сети», S — топ-1000."""
    if s.get("_src") == "t100":
        return "T" + str(int(s.get("_ti", n - 1)) + 1)
    return ("M" if s.get("_src") == "meta" else "S") + str(s.get("_wi", n - 1) + 1)


def keyboard(chat_id, lang, bot_username, sets):
    """Кнопки «Сет N» → застосунок на цьому сеті. Без імені бота — без кнопок."""
    if not bot_username:
        return None
    from telebot import types

    from .handlers_commands import build_startapp_param

    kb = types.InlineKeyboardMarkup()
    kb.row(*[types.InlineKeyboardButton(
        ("🃏 Сет " if lang != "en" else "🃏 Set ") + str(n),
        url=f"https://t.me/{bot_username}?startapp="
            f"{build_startapp_param(chat_id, 'decks', set_param(s, n))}")
        for n, s in enumerate(sets, 1)])
    return kb


def build(lang, now=None):
    """(png, caption, sets) або (None, None, []) — коли постити нема чого."""
    from . import archive_store
    from .card_catalog import load_index, sprite_path

    world = archive_store.deck_meta() or {}
    ranked = archive_store.ranked_decks() or {}
    sets = post_sets(world, now=now) or top_sets(ranked, now=now, arch=world.get("arch"))
    if not sets:
        return None, None, []
    fp = world.get("cards_fp") or ranked.get("cards_fp") or ""
    index = load_index(fp) if fp else None
    sprite = None
    if index:
        try:
            with open(sprite_path(fp), "rb") as fh:
                sprite = fh.read()
        except OSError:
            sprite = None
    png = render(sets, lang, sprite, index) if sprite else None
    return png, caption(sets, lang), sets


def _with_sponsor(text, kb, lang):
    """Спонсор тижня (clan_bot/support.py): один рядок і кнопка. Немає — пост як доти."""
    from .support import sponsor

    sp = sponsor()
    if not sp:
        return text, kb
    from telebot import types

    import html as _h

    label = ("🤝 Партнер тижня: " if lang != "en" else "🤝 Partner of the week: ") + _h.escape(sp["text"], quote=False)
    kb = kb or types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(("🤝 " + sp["text"])[:60], url=sp["url"]))
    return text + "\n\n" + label, kb


def post(bot, chat_id, lang, bot_username, now=None, cache=None):
    """
    Опублікувати пост у чат. Повертає True, якщо надіслано.

    `cache` — словник на один прохід: картинка й підпис однакові для всіх кланів
    однієї мови, малюємо раз.
    """
    cache = cache if cache is not None else {}
    if lang not in cache:
        cache[lang] = build(lang, now=now)
    png, text, sets = cache[lang]
    if not sets:
        logger.info("weekly_meta: знімок мети порожній або старший за 3 доби — пост пропущено")
        return False
    kb = keyboard(chat_id, lang, bot_username, sets)
    text, kb = _with_sponsor(text, kb, lang)
    # 📢 Канал новин (clan_bot/news_channel.py): рядок і кнопка під постом — без окремого повідомлення.
    try:
        from . import news_channel
        from .templates_db import db as _db

        line, kb = news_channel.mention(_db, lang, kb)
        if line:
            text += "\n\n" + line
    except Exception as e:  # noqa: BLE001 — згадка не має зупиняти пост мети
        logger.info("weekly_meta: згадка каналу: %s", e)
    if png:
        # Підпис до фото в Telegram — до 1024 символів; наш — ~400.
        bot.send_photo(chat_id, io.BytesIO(png), caption=text[:1024], reply_markup=kb, parse_mode="HTML")
    else:
        bot.send_message(chat_id, text, reply_markup=kb, disable_web_page_preview=True, parse_mode="HTML")
    return True
