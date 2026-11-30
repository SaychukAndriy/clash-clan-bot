"""📈 Зріст каналу (clan_bot/channel_stats.py, 25.11.2026): підписники раз на добу, хто прийшов із каналу, 🔔."""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import templates_db  # noqa: E402

from clan_bot import channel_stats as C  # noqa: E402

templates_db.set_read_only(False)
try:
    p = os.path.join(tempfile.mkdtemp(), "cs.json")
    DAY = 86400
    t0 = 1_800_000_000

    class Bot:
        def __init__(self, n):
            self.n, self.calls = n, 0

        def get_chat_member_count(self, ch):
            self.calls += 1
            return self.n

    b = Bot(400)
    assert C.record_members(b, "@x", now=t0 - 8 * DAY, p=p)
    assert not C.record_members(b, "@x", now=t0 - 8 * DAY + 3600, p=p) and b.calls == 1, "раз на добу"
    C.record_members(Bot(440), "@x", now=t0 - 31 * DAY, p=p)
    C.record_members(Bot(463), "@x", now=t0, p=p)
    assert C.note_start(5, "connect_ch", now=t0, p=p) and C.note_start(5, "connect_ch", now=t0, p=p)
    assert C.note_start(6, "metaon", now=t0 - 10 * DAY, p=p)
    assert not C.note_start(7, "connect", now=t0, p=p), "звичайний /start не з каналу"
    db = {"meta_subs": {"5": t0 - DAY, "9": t0 - 20 * DAY}}
    s = C.summary(db, now=t0, p=p)
    assert s["members"] == 463 and s["d7"] == 63 and s["d30"] == 23, s
    assert s["came_7"] == 1 and s["came_30"] == 2 and s["connect_7"] == 1 and s["meta_subs"] == 2 and s["meta_subs_7"] == 1
    assert C.summary({}, now=t0, p=os.path.join(tempfile.mkdtemp(), "none.json"))["members"] is None
finally:
    templates_db.set_read_only(True)

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
for f in ("clan_bot/news_channel.py", "clan_bot/channel_rubrics.py", "clan_bot/game_news.py", "clan_bot/season_cards.py"):
    assert '?start=connect"' not in src(f), f + ": кнопки каналу — з позначкою connect_ch"
from clan_bot import connect_clan as CC  # noqa: E402

assert CC.parse_start_payload("connect_ch") == (True, None), "connect_ch — звичайне підключення"
assert "channel_stats.note_start(" in src("clan_bot/handlers_commands.py")
print("Зріст каналу: підписники, з каналу в бота, 🔔 — ok")
