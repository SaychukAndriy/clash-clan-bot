"""
📤 «Поділитися сетом» (08.10.2026): перевірка колод із заявки, посилання в гру й текст повідомлення.
Функції вирізаємо з miniapp/app.py через ast — без імпорту всього застосунку.
"""
import ast
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")
src = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
tree = ast.parse(src)
want = {"clean_shared_decks", "shared_deck_link", "shared_set_text", "shared_set_caption", "clean_shared_levels",
        "clean_shared_miss"}
code = "\n\n".join(ast.get_source_segment(src, n) for n in tree.body
                   if isinstance(n, ast.FunctionDef) and n.name in want)
ns = {}
exec(code, ns)
clean, link, text = ns["clean_shared_decks"], ns["shared_deck_link"], ns["shared_set_text"]

D1 = list(range(26000001, 26000009))
D2 = list(range(27000001, 27000009))


def bad(raw):
    try:
        clean(raw)
    except ValueError:
        return True
    return False


ok = clean([{"ids": D1, "evo": [[26000001, 1], [26000002, 2], [99, 1], [26000003, 9]], "tt": 159000000,
             "name": "  Hog   Rider <b>x</b> "}, {"ids": [str(x) for x in D2]}])
assert ok[0]["evo"] == [[26000001, 1], [26000002, 2]], "чужа картка й сходинка 9 — відкинуто"
assert ok[0]["name"] == "Hog Rider <b>x</b>" and ok[0]["tt"] == 159000000
assert ok[1]["ids"] == D2 and ok[1]["tt"] == 0
assert bad([]) and bad([{"ids": D1}] * 5), "від 1 до 4"
assert bad([{"ids": D1[:7]}]), "8 карток"
assert bad([{"ids": D1[:7] + [D1[0]]}]), "різні картки"
assert bad([{"ids": D1}, {"ids": list(reversed(D1))}]), "одна колода двічі"
assert bad([{"ids": ["x"] * 8}]) and bad("x") and bad([{"ids": D1, "evo": [["a"]]}])

u = link(ok[0])
assert u.startswith("https://link.clashroyale.com/deck/en/?deck=26000001;")
assert "&slots=1;2;0;0;0;0;0;0" in u and u.endswith("&tt=159000000")
assert "&tt" not in link(ok[1])

msg = text(ok, "uk")
assert "КВ-сет" in msg and "&lt;b&gt;" in msg, "назва екранована"
assert "32 різні" not in msg, "лише для повного сету"
assert "CW set" in text(ok, "en")
full = clean([{"ids": [26000000 + 10 * k + i for i in range(8)]} for k in range(4)])
assert "32 різні картки" in text(full, "uk")

# посилання «Відкрити в боті» розбирає сторінка; токен — великі літери (startapp і wantPlayer.toUpperCase)
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "startapp=g_decks_X{token}" in src and "/^X[A-Z0-9]{10}$/" in page
assert src.count('SET_TOKEN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"') == 1
assert page.count('data-setshare="1"') == 3, "кнопка біля кожної «Прокачки сету»"
print("check_share_set: ok")

# фото сету: малюється навіть без спрайта (тоді без карток), PNG
import sys  # noqa: E402

sys.path.insert(0, ROOT)
from clan_bot import set_card  # noqa: E402

png = set_card.render(full, "uk")
assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 1000
assert set_card.render(ok, "en")[:4] == b"\x89PNG"
assert '"type": "photo"' in src and "_shared_set_photo(decks, lang, token, levels, miss, for_name)" in src
# рівні й «чого бракує» в надісланому сеті; повторний показ, коли Telegram лише піднімає вікно
assert "function dkGapLine(d)" in page and "dkCraftRow(d, false, true)" in page
assert "tg.onEvent('activated', dkReshowShared)" in page
cap = ns["shared_set_caption"]
assert cap("uk", "Ari<b>") == "🧩 КВ-сет від <b>Ari&lt;b&gt;</b> · копіюй колоду кнопкою з її номером"
assert cap("uk") == "🧩 КВ-сет · копіюй колоду кнопкою з її номером", "гість — без імені"
assert cap("en", "Ari").startswith("🧩 CW set from <b>Ari</b>")
assert "(\"1️⃣\", \"2️⃣\", \"3️⃣\", \"4️⃣\")[i - 1]" in src, "номери одним рядком"
lv = ns["clean_shared_levels"]
assert lv({"26000001": 14, "26000002": "16", "99": 13, "26000003": 40, "x": 1}, ok) == {26000001: 14, 26000002: 16}
assert lv(None, ok) == {} and lv([1], ok) == {}
assert set_card.render(ok, "uk", levels={26000001: 14})[:4] == b"\x89PNG"
assert "levels: dkSetLevels(list)" in page and "if (!dkFor || !dkOwn" in page, "рівні — лише під обраного гравця"
assert '<button id="craftshare" class="ok">' in page, "від 2 колод — «Поділитися» головною"
# під прокачку тімейта (21.10.2026): «під прокачку <нік>» і сірі картки без еволюції / без картки
ms = ns["clean_shared_miss"]
assert ms({"26000001": 2, "26000002": 1, "26000003": 7, "99": 2}, ok) == {26000001: 2, 26000002: 1}
assert cap("uk", "Ari", "Àdmiraĺ") == ("🧩 КВ-сет від <b>Ari</b> · під прокачку <b>Àdmiraĺ</b> · копіюй колоду "
                                       "кнопкою з її номером")
assert set_card.render(ok, "uk", levels={26000001: 14}, miss={26000001: 2}, for_name="Admiral")[:4] == b'\x89PNG'
from PIL import Image  # noqa: E402
tile = Image.new("RGBA", (10, 10), (255, 0, 0, 255))
g = set_card._grey(tile, False).getpixel((1, 1))
assert g[0] == g[1] == g[2] and g[3] == 255, g
assert "miss: dkSetMiss(list), for_name: dkFor ? dkFor.name" in page
print("check_share_set: фото ok")
