"""Банер угорі застосунку: правила тексту й терміну, заявка через чергу, показ.

Банер бачить кожен, хто відкриває застосунок, тож перевірки прості, але
обов'язкові: порожнього чи вічного банера бути не може, минулий не показується,
а поставити його можна лише заявкою, яку застосовує бот.
"""
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot import app_banner, miniapp_queue as q  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

NOW = 1_800_000_000

# --- правила ------------------------------------------------------------------
rec, err = app_banner.validate({"text_uk": "  Оновлення о 22:00  ", "until_ts": NOW + 3600}, now=NOW)
assert err is None and rec["text_uk"] == "Оновлення о 22:00" and rec["level"] == "info" and rec["id"]
for bad, why in (
    ({"text_uk": "", "until_ts": NOW + 60}, "порожній"),
    ({"text_uk": "x" * 301, "until_ts": NOW + 60}, "довгий"),
    ({"text_uk": "ok", "text_en": "y" * 301, "until_ts": NOW + 60}, "довгий англійський"),
    ({"text_uk": "ok", "until_ts": NOW - 1}, "минулий термін"),
    ({"text_uk": "ok", "until_ts": NOW + 15 * 86400}, "довше 14 днів"),
    ({"text_uk": "ok", "until_ts": "завтра"}, "сміття в терміні"),
):
    r, e = app_banner.validate(bad, now=NOW)
    assert r is None and e, why
assert app_banner.validate({"text_uk": "ok", "until_ts": NOW + 60, "level": "boom"}, now=NOW)[0]["level"] == "info"

assert app_banner.active(rec, now=NOW)["text_uk"] == "Оновлення о 22:00"
assert app_banner.active(rec, now=NOW + 3601) is None, "минулий банер показується"
assert app_banner.active(None) is None and app_banner.active({"until_ts": NOW + 10}, now=NOW) is None

# --- заявка через чергу ------------------------------------------------------
import time  # noqa: E402

q.enqueue("banner_set", {"text_uk": "Бот оновлюється", "text_en": "Bot is updating",
                         "until_ts": int(time.time()) + 600, "level": "warn"})
assert q.drain() == 1
assert db["app_banner"]["text_en"] == "Bot is updating" and db["app_banner"]["level"] == "warn"
on_disk = json.load(open(db_path, encoding="utf-8"))
assert on_disk["app_banner"]["text_uk"] == "Бот оновлюється", "банер не записався у файл"

# Відхилене застосовувачем (минулий термін) — банер лишається як був.
q.enqueue("banner_set", {"text_uk": "старе", "until_ts": 5})
assert q.drain() == 0 and db["app_banner"]["text_uk"] == "Бот оновлюється"

q.enqueue("banner_set", {"clear": True})
assert q.drain() == 1 and "app_banner" not in db

print("банер: правила тексту й терміну, черга, показ лише чинного")
