"""Перші кроки нової людини (15.09.2026): меню /start за роллю, екран «немає кланів», «Що це?» під тегами.

- у меню /start першими дві ролі: сорук → майстер підключення, гравець → свій екран;
- екран гравця: прив'язаний — кнопка на свій профіль у застосунку; ні — хто прив'язує;
  команди латиницею (кириличні Telegram не робить клікабельними);
- «немає доступних кланів» більше не каже гравцю «застосунок лише для соруків»;
- під останнім повідомленням із тегами (КВ і захист) — «❓ Що це?» на гайд.
"""
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {}, "players": {}}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

from clan_bot import handlers_commands as hc  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

db.clear()
db.update({"clans": {"AAA": {"tag": "AAA", "name": "A", "main_chat_id": -1001700000001}},
           "players": {"P1": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 11, "name": "Андрій"},
                       "P2": {"in_clan": False, "clan_tag": "AAA", "telegram_user_id": 12, "name": "Вийшов"}}})
hc.MINIAPP_URL = "https://app.example"
hc._BOT_USERNAME_CACHE["value"] = "prostir_bot"

# --- меню /start (start_menu.py) ------------------------------------------------------
from clan_bot import start_menu as sm  # noqa: E402

sm.MINIAPP_URL = "https://app.example"

text, kb = sm.home_screen("uk")
assert [b.callback_data for b in kb.keyboard[0]] == ["pp_staff", "pp_player"], [b.to_dict() for b in kb.keyboard[0]]
assert len(text) < 250 and "Хто ти?" in text, "перше повідомлення — коротке, кнопки видно без прокрутки"
db["clans"]["BBB"] = {"tag": "BBB", "name": "B-клан", "main_chat_id": -1002}
db["bot_instances"] = {"-1001700000001": "AAA", "-1002": "BBB"}
db["chat_admins"] = {"-1001700000001": {"owner": [], "super": [], "admin": [55]},
                     "-1002": {"owner": [hc.OWNER_ID, 55], "super": [], "admin": []}}
db["players"]["OW"] = {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": hc.OWNER_ID, "name": "Власник", "role": "leader"}
db["players"]["LD"] = {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 66, "name": "Лідер", "role": "coLeader"}
db["players"]["NC"] = {"in_clan": True, "clan_tag": "ZZZ", "telegram_user_id": 77, "name": "Новий", "role": "leader"}
assert sm.first_screen(55) == "staff" and sm.first_screen(11) == "player" and sm.first_screen(99) == "home"
assert sm.first_screen(66) == "staff", "лідер у грі без прав у боті бачить екран сорука з підказкою"
assert [t for _n, _c, t in sm.staff_clans(55)] == ["AAA", "BBB"]

# власник: права записані лише в B-клані, акаунт — лідер A → «усі клани», застосунок на A
text, kb = sm.staff_screen("uk", hc.OWNER_ID)
flat = [b for r in kb.keyboard for b in r]
assert "🎮 Твій акаунт: <b>Власник</b> — A (лідер)" in text and "усі клани (2)" in text and "власник бота" in text, text
assert "chat_id=-1001700000001" in flat[0].web_app.url, "застосунок — на клані ігрового акаунта"
assert "/addadmin" not in text

# сорук двох кланів
text, kb = sm.staff_screen("uk", 55)
flat = [b for r in kb.keyboard for b in r]
assert "🛡 Права в боті: <b>A</b>, <b>B-клан</b>" in text and flat[0].web_app, text
assert any(b.callback_data == "cc_start" and "ще клан" in b.text for b in flat)

# лідер у грі без прав у боті / лідер непідключеного клану
text, kb = sm.staff_screen("uk", 66)
assert "керуєш кланом у грі, але прав у боті немає" in text and "/addadmin" in text and "(співкерівник)" in text, text
assert not any(b.web_app and "chat_id" in b.web_app.url for r in kb.keyboard for b in r), "без прав — без кнопки застосунку"
text, _ = sm.staff_screen("en", 77)
assert "#ZZZ" in text and "not connected yet" in text, text

text, kb = sm.staff_screen("en", 99)
flat = [b for r in kb.keyboard for b in r]
assert flat[0].callback_data == "cc_start" and any("sec=intro" in (b.web_app.url if b.web_app else "") for b in flat)
assert sm.staff_clans(hc.OWNER_ID) == [("B-клан", -1002, "BBB")], "власнику — лише записані ролі; «усі клани» пише екран"
hc._BOT_USERNAME_CACHE["value"] = "prostir_bot"
sh = sm.share_bot_button("uk")
assert sh.url.startswith("https://t.me/share/url?url=https%3A//t.me/prostir_bot&text="), sh.url
for name in sm.SCREENS:
    for lang in ("uk", "en"):
        tx, _ = sm.screen(name, lang, 55)
        assert len(tx) <= 1024, (name, lang, len(tx))
assert sm.parse_lang_callback("pml_main_en") == ("home", "en") and sm.parse_lang_callback("pml_feat_uk") == ("staff", "uk")
assert sm.parse_lang_callback("pm_lang_en") == ("home", "en") and sm.parse_lang_callback("pml_x_uk") == (None, None)
assert set(sm.LEGACY) >= {"pp_features", "pp_detail_what", "pp_nav_home", "pp_pricing"}, "старі кнопки в чатах мусять працювати"
assert "Напиши власнику" not in sm.pricing_screen("uk")[0], "тарифи не суперечать самостійному підключенню"
src_all = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
assert "start_menu.send_start(message)" in src_all and "_private_features_text" not in src_all
from PIL import Image  # noqa: E402
cover = sm.cover_path()
assert cover and cover.endswith("start_cover.jpg"), "обкладинка привітання на місці"
assert Image.open(cover).size == (1280, 720), "16:9 — квадрат зсунув би кнопки за край екрана"
assert not os.path.exists(os.path.join(ROOT, "assets", "promo_start.png")), "старий «Family Ukraine Bot» не повертати"
from clan_bot import bot_public_profile as bpp  # noqa: E402
assert os.path.isfile(bpp.AVATAR_PATH) and Image.open(bpp.AVATAR_PATH).size == (1024, 1024)
assert len(bpp.BOT_PROFILE_DESCRIPTION_UK) <= 512 and len(bpp.BOT_PROFILE_SHORT_EN) <= 120

# --- екран гравця -----------------------------------------------------------------
text, kb = hc._private_player_text_and_markup("uk", 11)
flat = [b for r in kb.keyboard for b in r]
assert "✅ Твій акаунт прив'язаний: Андрій" in text, text
assert flat[0].web_app.url == "https://app.example/?chat_id=-1001700000001&tab=profile", flat[0].to_dict()
assert flat[-1].callback_data == "pp_nav_home"
assert "/reminders" in text and "/reason" in text and "/нагадування" not in text

text, kb = hc._private_player_text_and_markup("en", 12)
flat = [b for r in kb.keyboard for b in r]
assert "not linked yet" in text and "It's me" in text and "/link #YOUR_TAG" not in text, \
    "гравець прив'язується сам — «Це я», а не лише через сорука (28.09.2026)"
assert not any(b.web_app for b in flat) and flat[-1].callback_data == "pp_nav_home", "без прив'язки — без кнопки профілю"
assert any((b.url or "").startswith("https://t.me/share/url") for b in flat), "гравець може порадити бота лідеру"
for lang in ("uk", "en"):
    t, _ = hc._private_player_text_and_markup(lang, 11)
    assert len(t) < 1024 and not re.search(r"[ыэъё]", t)

src = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
assert sm.LEGACY["pp_player"] == "player", "кнопка «Я гравець» не обробляється"
assert '"profile")' in src.split("MINIAPP_TABS = ", 1)[1][:200]

# --- «Що це?» ----------------------------------------------------------------------
m = hc.what_is_this_markup("uk")
assert m.keyboard[0][0].url == "https://t.me/prostir_bot?startapp=g_guide_tagged"
assert hc.what_is_this_markup("en", "reminders").keyboard[0][0].text == "❓ What is this?"
# Під тегом КВ — «Що це?» напряму; під тегом захисту (18.09.2026) — «🛡 Приклад захисту» + ті самі
# рядки «Що це?» (`_defense_guide_markup`).
assert src.count("reply_markup=what_is_this_markup(lang) if") == 1, "кнопка має бути під тегом КВ"
_gm = src[src.index("def _defense_guide_markup("):src.index("def relock_defense_roster(")]
assert "what_is_this_markup(lang)" in _gm and 'callback_data="defense_guide"' in _gm
assert "reply_markup=_defense_guide_markup(lang) if last else None" in src, "кнопка має бути під тегом захисту"

# --- «немає кланів» -----------------------------------------------------------------
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
for key in re.findall(r"pick_none_d: '([^\n]*)", page):
    assert "лише соруки" not in key and "Only staff" not in key, key
assert page.count("pick_none_d: 'Застосунок відкривається гравцям і сорукам") == 1
assert "white-space:pre-line;text-align:left" in page

# --- короткий /help ----------------------------------------------------------------
for lang in ("uk", "en"):
    ht = hc.help_short_text(lang, True)
    assert len(ht) < 1100, (lang, len(ht))
    for c in ("/check", "/defense", "/link", "/app", "/rating", "/season", "/rivals", "/addadmin", "/reminders",
              "/reason"):
        assert c in ht, (lang, c)
    # 02.10.2026: /setup і /penalties прибрані з меню й довідки (працюють, якщо набрати).
    assert "/setup" not in ht and "/penalties" not in ht, lang
assert "/owner_clans" not in hc.help_short_text("uk", False), "команди власника — лише власнику"
assert '_guide_firstday"' in src and "reply_markup=kb)" in src.split("def help_cmd", 1)[1][:1500]

print("перші кроки: меню за роллю, екран гравця, «немає кланів», «Що це?» під тегами — усі перевірки пройдено")
