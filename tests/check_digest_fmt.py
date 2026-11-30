"""
«Тиждень гравця»: формат таблицею / картинкою й кнопки «📤 Поділитися», «🖼 Картинкою» (24.11.2026).
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
from clan_bot import templates_db  # noqa: E402

templates_db.set_read_only(True)
from clan_bot import week_card as wc  # noqa: E402
from clan_bot import weekly_digest as wd  # noqa: E402

db = {}
assert wd.get_fmt(db, 5) == "rich", "типово — таблиці"
assert wd.set_fmt(db, 5, "img") and wd.get_fmt(db, 5) == "img"
assert not wd.set_fmt(db, 5, "img")
assert wd.set_fmt(db, 5, "rich") and wd.FMT_STORE in db and "5" not in db[wd.FMT_STORE], "типове не зберігаємо"
try:
    wd.set_fmt(db, 5, "gif")
    raise AssertionError("невідомий формат")
except ValueError:
    pass

data = {"tag": "ABC", "main_chat_id": None}


def labels(kb):
    return [(b.text, getattr(b, "callback_data", None)) for row in kb.keyboard for b in row]


lb = labels(wc.keyboard(data, "uk", off_button=True, fmt="rich"))
assert ("📤 Поділитися", "wds:ABC") in lb and ("🖼 Картинкою", "wdf:ABC") in lb
assert ("📋 Таблицею", "wdf:ABC") in labels(wc.keyboard(data, "uk", off_button=True, fmt="img"))
assert not any(c and c.startswith("wd") and c != "wdg_off" for _t, c in labels(wc.keyboard(data, "uk"))), \
    "без fmt — як було"

wd.CARD_DIR = tempfile.mkdtemp()
wd.save_card(7, "#abc", {"tag": "ABC", "x": 1})
assert wd.load_card(7, "ABC") == {"tag": "ABC", "x": 1}
assert wd.load_card(7, "ABC", now=10**12) is None, "стара картка — перерахунок"


class Bot:
    def __init__(self):
        self.photos = []

    def send_photo(self, uid, f, **kw):
        self.photos.append((uid, kw.get("reply_markup")))
        return "photo"


wc.render = lambda *a, **k: b"PNG"
wc.caption = lambda *a, **k: "cap"
bot = Bot()
assert wd.send_card(bot, {}, 9, data, "uk", "img") == "photo" and bot.photos[0][0] == 9
assert ("🖼 Картинкою", "wdf:ABC") not in labels(bot.photos[0][1])
dboff = {wd.OFF_STORE: {"9": 1}}
wd.send_card(bot, dboff, 9, data, "uk", "img")
assert any(c == "wdg_on" for _t, c in labels(bot.photos[-1][1])), "вимкнений — кнопка «🔔»"
print("формат «Тижня гравця» й кнопки: ok")
