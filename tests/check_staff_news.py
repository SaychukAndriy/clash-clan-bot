"""
🆕 «Що нового в боті» для соруків (24.11.2026): тиждень новин із news/ + news/staff, пост у неділю 19:00 лише в
окремий чат соруків, перемикач клану, порожній тиждень — без поста, повтор — ні.
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import news_channel as nc  # noqa: E402
from clan_bot import staff_news as sn  # noqa: E402

tmp = Path(tempfile.mkdtemp())
(tmp / "staff").mkdir()
w = lambda p, d: p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")  # noqa: E731
w(tmp / "2026-11-26-a.json", {"after": "2026-11-26 18:00",
                              "text": "🆕 <b>Новинка А</b> · 1 з 7\n\nРаніше було погано.\n\nТепер добре.",
                              "staff": "Коротко для соруків"})
w(tmp / "2026-11-27-b.json", {"text": "🆕 <b>Новинка Б</b>\n\nПерший абзац & <i>деталі</i>."})
w(tmp / "2026-11-23-fishka.json", {"after": "2026-11-23 18:00", "tags": "#фішка",
                                   "text": "🔎 <b>Порада</b>\n\nТисни кнопку."})
w(tmp / "2026-11-01-old.json", {"text": "🆕 <b>Стара</b>\n\nДавно."})
w(tmp / "2026-11-30-future.json", {"after": "2026-12-05 18:00", "text": "🆕 <b>Майбутня</b>\n\nЩе ні."})
w(tmp / "staff" / "2026-11-24-fixes.json", {"text": "• Виправлено раз\n• Виправлено два"})
nc.NEWS_DIR = tmp

now = datetime(2026, 11, 29, 19, 5, tzinfo=ZoneInfo("Europe/Kyiv")).astimezone(timezone.utc)
week = sn.week_items(now)
assert [x["title"] for x in week["news"]] == ["Новинка А", "Новинка Б"], week["news"]
assert week["news"][0]["body"] == "Коротко для соруків", "поле staff важливіше за абзац"
assert week["news"][1]["body"] == "Перший абзац & деталі.", "HTML прибрано"
assert [x["title"] for x in week["tips"]] == ["🔎 Порада"]
assert week["fixes"] == ["Виправлено раз", "Виправлено два"]
text = sn.message_html(week)
assert "Що нового в боті</b> · 22.11–29.11" in text and "Перший абзац &amp; деталі." in text
assert "💡 <b>Порада тижня</b>" in text and "🛠 <b>Виправлено</b>" in text and "Стара" not in text
assert "Майбутня" not in text, "ще не вийшла — не показуємо"
p = sn.week_payload(now)
assert p["id"] == "2026-11-29" and len(p["news"]) == 2

kyiv = lambda _tz: ZoneInfo("Europe/Kyiv")  # noqa: E731
db = {"clans": {
    "A": {"main_chat_id": -1, "log_chat_id": -2},
    "B": {"main_chat_id": -3, "log_chat_id": -3},                      # без окремого чату соруків
    "C": {"main_chat_id": -4, "log_chat_id": -5, "staff_news_post": False},
    "D": {"main_chat_id": -6, "log_chat_id": -7, "paused": {"ts": 1}},
}}
assert [c for c, _x, _k in sn.due_clans(db, now, kyiv)] == ["A"]
sat = datetime(2026, 11, 28, 19, 5, tzinfo=ZoneInfo("Europe/Kyiv")).astimezone(timezone.utc)
assert not sn.due_clans(db, sat, kyiv), "лише неділя"


class Bot:
    def __init__(self):
        self.sent = []

    def send_message(self, chat, text, **kw):
        self.sent.append((chat, text))


from clan_bot import templates_db  # noqa: E402

templates_db.set_read_only(True)
import clan_bot.handlers_commands as hc  # noqa: E402

hc._bot_username = lambda: "TestBot"
bot = Bot()
saves = []
assert sn.run_due(bot, db, lambda d: saves.append(1), now, kyiv, background=False) == 1
assert [c for c, _t in bot.sent] == [-2] and saves
assert sn.run_due(bot, db, lambda d: None, now, kyiv, background=False) == 0 and len(bot.sent) == 1, "раз на тиждень"

empty = Path(tempfile.mkdtemp())
nc.NEWS_DIR = empty
db2, bot2 = {"clans": {"A": {"main_chat_id": -1, "log_chat_id": -2}}}, Bot()
sn.run_due(bot2, db2, lambda d: None, now, kyiv, background=False)
assert not bot2.sent and db2.get(sn.FIRED), "тиждень без новин — поста немає, але позначка стоїть"
print("«Що нового» для соруків: ok")
