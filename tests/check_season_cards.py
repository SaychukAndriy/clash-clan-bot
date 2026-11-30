"""
🔥 Сезон гри (clan_bot/season_cards.py, 13.10.2026): офіційний баланс із блогу Supercell і підсилені картки
з GamingonPhone — розбір на зразках справжньої верстки, перевірки, «лише свіже», /boost. Мережі немає.
"""
import os
import sys
import time
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import season_cards as sc  # noqa: E402

CAT = {"28000004": ["Goblin Barrel"], "26000029": ["Lava Hound"], "26000023": ["Ice Wizard"],
       "27000000": ["Cannon"], "26000099": ["Goblinstein"], "26000085": ["Electro Giant"],
       "26000084": ["Electro Spirit"], "26000042": ["Electro Wizard"], "26000074": ["Golden Knight"],
       "26000043": ["Elite Barbarians"]}

listing = ('<a href="/en/games/clashroyale/blog/release-notes/merge-tactics-season-11-balance-changes/">x</a>'
           '<a href="/en/games/clashroyale/blog/release-notes/october-balance-changes-2026/">x</a>'
           '<a href="/en/games/clashroyale/blog/release-notes/september-balance-changes-2027/">x</a>')
assert sc.latest_balance_url(listing).endswith("/october-balance-changes-2026/"), "найновіший, без Merge Tactics"

page = ("<h3>NERFS ⬇️</h3><p><img><strong>Hero Ice Wizard</strong></p><p><b>Freeze Damage</b> 89 → 46</p>"
        "<p><strong>Cannon Evolution</strong></p><h3>BUFFS ⬆️</h3><p><strong>Goblin Barrel</strong></p>"
        "<p>Goblin Barrel now hits faster and is great.</p><p><strong>Lava Hound</strong></p>"
        "<h3>REWORK 🔄</h3><p><strong>Golden Knight</strong></p><h3>BUG FIXES 🐛</h3>"
        "<p><strong>Elite Barbarians Evolution</strong></p>")
b = sc.parse_balance(page, CAT)
assert {k: b[k] for k in ("nerf", "buff", "rework")} == {"nerf": [[26000023, "hero"], [27000000, "evo"]], "buff": [[28000004, ""], [26000029, ""]],
             "rework": [[26000074, ""]]}, b

page2 = ("<h3>BUFFS</h3><p><strong>Lava Hound</strong></p><p>Damage</p><p>53 → 71 (+33%)</p><p>Hit Speed:</p>"
         "<p>1.3s → 1.5s (+15%)</p><p>A long developer note that explains the reasoning behind this change.</p>"
         "<h3>NERFS</h3><p><strong>Skeletons</strong></p><p>Tighter Spawn Spread</p>"
         "<p>As well as providing some of the best cycling utility in the game, Skeletons offer damage.</p>")
CAT["26000010"] = ["Skeletons"]
b2 = sc.parse_balance(page2, CAT)
assert b2["items"] == [{"sec": "buff", "id": 26000029, "var": "", "stats": [["Damage", "53", "71", "+33%"],
                                                                            ["Hit Speed", "1.3s", "1.5s", "+15%"]]},
                       {"sec": "nerf", "id": 26000010, "var": "", "stats": [["Tighter Spawn Spread", "", "", ""]]}], b2["items"]

txt = "<p>The boosted cards for Season 88 are Electro Wizard, Electro Giant, Electro Spirit, and Goblinstein.</p>"
assert sc.parse_boost(txt, CAT) == (88, [26000042, 26000085, 26000084, 26000099])
assert sc.parse_boost(txt.replace("Goblinstein", "Mystery Card"), CAT) is None, "невідома назва — не беремо"
assert sc.parse_boost("boosted cards for Season 88 are Electro Wizard.", CAT) is None, "одна картка — підозріло"

db = {}
now = time.time()
sc.state(db).update({"boost": {"season": 88, "ids": [26000085], "ts": now},
                     "balance": {"url": "u", "buff": [[28000004, ""]], "nerf": [], "rework": [], "ts": now - 50 * 86400}})
cur = sc.current(db, now)
assert cur["boost"] == [26000085] and cur["buff"] == [], "старий пост балансу — не «цього сезону»"

sent = []
bot = SimpleNamespace(reply_to=lambda m, t, **k: sent.append(t))
import clan_bot.archive_store as ast  # noqa: E402
ast.deck_meta = lambda: {"catalog": CAT}
sc.owner_cmd(bot, db, lambda x: None, SimpleNamespace(text="/boost Electro Spirit, Goblinstein"))
assert sc.current(db)["boost"] == [26000084, 26000099] and "Electro Spirit" in sent[-1]
sc.owner_cmd(bot, db, lambda x: None, SimpleNamespace(text="/boost Electro Sprit"))
assert "Не знайшов" in sent[-1] and sc.current(db)["boost"] == [26000084, 26000099], "помилка — нічого не міняємо"

# тік: картинки й пост у розклад (повний автомат) — раз; старий запис балансу без цифр перечитується
from clan_bot import news_channel as nc  # noqa: E402
from clan_bot import season_img  # noqa: E402

class FB:
    def __init__(self):
        self.sent = []

    def send_photo(self, chat, photo, caption=None, **k):
        self.sent.append(("photo", chat, caption))
        return SimpleNamespace(photo=[SimpleNamespace(file_id="F1")])

    def send_message(self, chat, text, **k):
        self.sent.append(("msg", chat, text))

nc.FULL_AUTO_DEFAULT = True
nc._bot_username = lambda: "x"
season_img.render_balance = lambda b, s=None: b"PNG"
season_img.render_boost = lambda ids, s=None, u=None: b"PNG"
sc.fetch_balance = lambda cat: dict(b2, url="https://x/october-balance-changes-2026/", month="october", year="2026")
sc.fetch_boost = lambda cat: {"season": 88, "ids": [26000085, 26000084], "src": "gop"}
ast.deck_meta = lambda: {"catalog": CAT}
db9, fb = {}, FB()
sc.state(db9)["balance"] = {"url": "https://x/october-balance-changes-2026/", "buff": [], "nerf": [], "ts": now}
assert sc.run_tick(fb, db9, lambda x: None, 1, now=now)
photos = [x for x in fb.sent if x[0] == "photo"]
assert len(photos) == 2 and "#баланс" in photos[0][2] and "#сезон" in photos[1][2], [p[2][:40] for p in photos]
assert "Lava Hound" in photos[0][2] and "Electro Giant" in photos[1][2]
assert len(nc.state(db9)["scheduled"]) == 2 and all(d["photo"] == "F1" for d in nc.state(db9)["scheduled"].values())
n = len(fb.sent)
assert not sc.run_tick(fb, db9, lambda x: None, 1, now=now + sc.CHECK_EVERY_SEC + 1) and len(fb.sent) == n, "раз"

page_js = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "const lv = ids.map(dkEffLvl);" in page_js and "king: d.king || 0" in page_js and "d_now_boost:" in page_js
print("check_season_cards: ok")
