"""
🎬 Новини гри (clan_bot/game_news.py, 24.11.2026): YouTube RSS + блог Supercell → переклад → чернетка власнику.
Мережу не чіпаємо: розбір на зразках, переклад і надсилання — підмінені.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import templates_db  # noqa: E402

templates_db.set_read_only(True)
from clan_bot import game_news as G  # noqa: E402

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
 <title>Clash Royale</title>
 <entry><yt:videoId>abc123</yt:videoId><title>How's your guessing game?</title>
  <link rel="alternate" href="https://www.youtube.com/shorts/abc123"/><published>2026-11-22T21:59:02+00:00</published></entry>
 <entry><yt:videoId>def456</yt:videoId><title>Season update &amp; more</title>
  <link rel="alternate" href="https://www.youtube.com/watch?v=def456"/><published>2026-11-20T15:00:00+00:00</published></entry>
</feed>"""
yt = G.parse_youtube(FEED)
assert [i["id"] for i in yt] == ["yt:abc123", "yt:def456"] and yt[0]["short"] and not yt[1]["short"]
assert yt[1]["title"] == "Season update & more"

BLOG = ('<a href="/en/games/clashroyale/blog/news/crown-series/">x</a>'
        '<a href="/en/games/clashroyale/blog/release-notes/october-balance-changes-2026/">b</a>'
        '<a href="/en/games/clashroyale/blog/news/crown-series/">dup</a>'
        '<a href="/en/games/clashroyale/blog/page/2/">p</a>')
bl = G.parse_blog(BLOG)
assert [i["id"] for i in bl] == ["blog:crown-series"], "баланс веде season_cards; дублі й сторінки — геть"

t = G.post_text(yt[0], "Як у вас із вгадуванням?")
assert "Новий шорт" in t and "Як у вас із вгадуванням?" in t and "<i>How&#x27;s your guessing game?</i>" in t
assert G.TAG in t and 'href="https://www.youtube.com/shorts/abc123"' in t
t2 = G.post_text(bl[0], None)
assert "блозі Supercell" in t2 and "<i>" not in t2 and "📖 Читати" in t2
fixed = G.fix_text({"text": t}, "Вгадаєш, що це? 👀")
assert "Вгадаєш, що це? 👀" in fixed and "вгадуванням" not in fixed and "guessing" not in fixed and G.TAG in fixed

# тік: перший прохід — засів без постів, далі — нові чернеткою, загальний автомат каналу їх не публікує
db = {"news_channel": {"full_auto": True, "drafts": {}}}
offered = []
G.fetch_items = lambda: yt[1:]
G.offer = lambda bot, dbx, save, owner, it: offered.append(it["id"])
assert G.run_tick(None, db, lambda d: None, 1, now=1_000_000, background=False)
assert not offered and db["game_news"]["seeded"]
assert not G.run_tick(None, db, lambda d: None, 1, now=1_000_100, background=False), "раз на CHECK_SEC"
G.fetch_items = lambda: yt
G.run_tick(None, db, lambda d: None, 1, now=1_000_000 + G.CHECK_SEC, background=False)
assert offered == ["yt:abc123"], offered

src = open(os.path.join(ROOT, "clan_bot", "news_channel.py"), encoding="utf-8").read()
assert 'kind == "gamenews"' in src and "fix_" in src and "register_next_step_handler" in src
print("Новини гри: розбір, текст, виправлення, засів — ok")
