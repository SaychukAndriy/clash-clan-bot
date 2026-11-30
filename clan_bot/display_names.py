"""
Нормалізація ніків для відображення: «фанті» Unicode (small caps, IPA, повнорозмірні літери)
часто показуються квадратиками в Telegram / matplotlib. Залишаємо кирилицю як є,
латинські «підмінні» літери зводимо до звичайного ASCII.
"""

import html
import re
import unicodedata
from urllib.parse import quote

# Односимвольне відображення: phonetic / small caps / повнорозмірні латинські → ASCII
# (джерела: IPA Extensions, Phonetic Extensions, Latin Extended-D, тощо)
_FOLD_LATIN = {
    # Приклади з ніків клану (ɴᴠᴏᴋᴇʀ, ʜᴀɴɴɪʙᴀʟ ʟ.)
    "ɴ": "n",
    "ᴠ": "v",
    "ᴏ": "o",
    "ᴋ": "k",
    "ᴇ": "e",
    "ʀ": "r",
    "ʜ": "h",
    "ᴀ": "a",
    "ɪ": "i",
    "ʙ": "b",
    "ʟ": "l",
    "ᴊ": "j",
    "ᴍ": "m",
    "ᴘ": "p",
    "ᴛ": "t",
    "ᴜ": "u",
    "ᴡ": "w",
    "ʏ": "y",
    "ᴢ": "z",
    "ᴄ": "c",
    "ᴅ": "d",
    "ꜰ": "f",
    "ɢ": "g",
    "ꜱ": "s",
    # Додаткові поширені в ніках
    "ᴎ": "n",
    "ᴌ": "l",
    "ᴉ": "i",
    "ᴁ": "ae",
    "ᴂ": "ae",
    "ᵃ": "a",
    "ᵇ": "b",
    "ᶜ": "c",
    "ᵈ": "d",
    "ᵉ": "e",
    "ᶠ": "f",
    "ᵍ": "g",
    "ʰ": "h",
    "ⁱ": "i",
    "ʲ": "j",
    "ᵏ": "k",
    "ˡ": "l",
    "ᵐ": "m",
    "ⁿ": "n",
    "ᵒ": "o",
    "ᵖ": "p",
    "ʳ": "r",
    "ˢ": "s",
    "ᵗ": "t",
    "ᵘ": "u",
    "ᵛ": "v",
    "ʷ": "w",
    "ˣ": "x",
    "ʸ": "y",
    "ᶻ": "z",
    "ᵝ": "b",
    "ᵞ": "y",
    # Повнорозмірні цифри/латиниця (halfwidth через NFKC частково)
    "０": "0",
    "１": "1",
    "２": "2",
    "３": "3",
    "４": "4",
    "５": "5",
    "６": "6",
    "７": "7",
    "８": "8",
    "９": "9",
    "Ａ": "A",
    "Ｂ": "B",
    "Ｃ": "C",
    "Ｄ": "D",
    "Ｅ": "E",
    "Ｆ": "F",
    "Ｇ": "G",
    "Ｈ": "H",
    "Ｉ": "I",
    "Ｊ": "J",
    "Ｋ": "K",
    "Ｌ": "L",
    "Ｍ": "M",
    "Ｎ": "N",
    "Ｏ": "O",
    "Ｐ": "P",
    "Ｑ": "Q",
    "Ｒ": "R",
    "Ｓ": "S",
    "Ｔ": "T",
    "Ｕ": "U",
    "Ｖ": "V",
    "Ｗ": "W",
    "Ｘ": "X",
    "Ｙ": "Y",
    "Ｚ": "Z",
    "ａ": "a",
    "ｂ": "b",
    "ｃ": "c",
    "ｄ": "d",
    "ｅ": "e",
    "ｆ": "f",
    "ｇ": "g",
    "ｈ": "h",
    "ｉ": "i",
    "ｊ": "j",
    "ｋ": "k",
    "ｌ": "l",
    "ｍ": "m",
    "ｎ": "n",
    "ｏ": "o",
    "ｐ": "p",
    "ｑ": "q",
    "ｒ": "r",
    "ｓ": "s",
    "ｔ": "t",
    "ｕ": "u",
    "ｖ": "v",
    "ｗ": "w",
    "ｘ": "x",
    "ｙ": "y",
    "ｚ": "z",
}


def _is_cyrillic_char(ch: str) -> bool:
    o = ord(ch)
    return (
        0x0400 <= o <= 0x04FF  # кирилиця
        or 0x0500 <= o <= 0x052F  # додаткові кириличні
        or 0x2DE0 <= o <= 0x2DFF  # кириличні комбінуючі
        or 0xA640 <= o <= 0xA69F  # розширена кирилиця
    )


def normalize_player_display_name(name: str) -> str:
    """
    Повертає нік, придатний для відображення: кирилиця без змін,
    «квадратні» латинські підміни → ASCII. Інші символи (емодзі, CJK) лишаються.
    """
    if not isinstance(name, str):
        name = str(name)
    s = unicodedata.normalize("NFKC", name)
    # Clash Royale: <c2>колір</c> у ніках — прибираємо, інакше ламає HTML у Telegram
    s = re.sub(r"</?c\d+>", "", s, flags=re.IGNORECASE)
    out = []
    for ch in s:
        if ch in _FOLD_LATIN:
            out.append(_FOLD_LATIN[ch])
        elif _is_cyrillic_char(ch):
            out.append(ch)
        else:
            out.append(ch)
    s2 = "".join(out)
    s2 = re.sub(r"\s+", " ", s2).strip()
    return s2 or "?"


def escape_player_name_html(name: str) -> str:
    """html.escape після нормалізації ніка."""
    return html.escape(normalize_player_display_name(name or ""))


def _royaleapi_player_link(tag, name_html):
    t = str(tag or "").strip().lstrip("#").upper()
    if not t:
        return name_html
    return f'<a href="https://royaleapi.com/player/{quote(t)}">{name_html}</a>'


def cw_debtor_tag_lines(rows):
    """
    Тег боржників КВ у чаті: рядок на ЛЮДИНУ — «Нік @handle — 0/4».

    Нік — посилання на профіль гравця в RoyaleAPI, `@handle` поруч — пінг (так
    хоче користувач, 26.09.2026). Згадку за id у ніку прибрали: синьою чи білою
    її показати, Telegram вирішував сам для кожного, хто читає, і частина ніків
    виглядала неприв'язаною. Веб-посилання синє завжди, але саме НЕ пінгує —
    тому без `@handle` тег не працює. Прев'ю сторінки під повідомленням
    вимикає відправник (`send_cw_debtor_tag_messages`).

    Доти тег був голим переліком «@a @b @a»: людина з двома акаунтами-боржниками
    отримувала той самий @ двічі, і жоден не казав, про котрий акаунт мова.
    Тепер один рядок на людину, а поруч — рахунок усіх її акаунтів:
    «Мейн @handle — 2/4 · Твін 0/4».

    `rows` — `debtor_rows` із `get_debtors_info`; тегаємо лише тих, у кого
    `tag_in_chat` (без причини, з @, не просив тихо в чаті).
    """
    people, order = {}, []
    for r in rows or []:
        if not r.get("tag_in_chat"):
            continue
        raw = str(r.get("tg") or "").strip()
        if not raw:
            continue
        handle = raw if raw.startswith("@") else f"@{raw}"
        key = handle.lower()
        if key not in people:
            people[key] = {"handle": handle, "accounts": []}
            order.append(key)
        name_html = escape_player_name_html(r.get("name") or r.get("tag") or "")
        people[key]["accounts"].append((
            _royaleapi_player_link(r.get("tag"), name_html),
            f"<b>{int(r.get('used') or 0)}/4</b>",
        ))

    lines = []
    for k in order:
        p = people[k]
        (first_nick, first_used), rest = p["accounts"][0], p["accounts"][1:]
        parts = [first_used] + [f"{n} {u}" for n, u in rest]
        lines.append(f"{first_nick} {html.escape(p['handle'])} — " + " · ".join(parts))
    return lines
