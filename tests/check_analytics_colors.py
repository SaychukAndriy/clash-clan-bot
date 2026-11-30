"""Межі кольорів аналітики клану (26.09.2026).

Стережемо:
- перевірка значень однакова для застосунку й бота; типові межі не зберігаються окремо;
- криве значення в базі не ламає картинку — лишаються типові;
- бот застосовує заявку з застосунку, «Типові» прибирає запис;
- усі три картинки рейтингу малюються з межами клану, застосунок віддає їх у таблицю й профіль;
- ротація альянсу від меж клану НЕ залежить (так вирішив користувач);
- гайд називає ті самі типові числа, що й код.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_w = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(_w, "db.json")
json.dump({"clans": {}}, open(os.environ["DB_FILE"], "w"))

from clan_bot import analytics as an  # noqa: E402


def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


LOW, HIGH = an.ANALYTICS_COLOR_LOW_MAX, an.ANALYTICS_COLOR_HIGH_MIN

# --- перевірка значень ---------------------------------------------------------------
assert an.clean_analytics_colors({"low": "140", "high": 160}) == {"low": 140.0, "high": 160.0}
assert an.clean_analytics_colors({"low": LOW, "high": HIGH}) == {}, "типові не зберігаємо — клан іде за кодом"
assert an.clean_analytics_colors({}) == {} and an.clean_analytics_colors(None) == {}
for bad in ({"low": 170, "high": 160}, {"low": 160, "high": 160}, {"low": -1, "high": 100},
            {"low": 100, "high": an.ANALYTICS_MAX_FAME_PER_DECK + 1}, {"low": "abc", "high": 1},
            {"low": 100}, [100, 150]):
    try:
        an.clean_analytics_colors(bad)
    except ValueError:
        continue
    raise AssertionError(f"мало відмовити: {bad!r}")

assert an.analytics_thresholds({}) == (LOW, HIGH)
assert an.analytics_thresholds(None) == (LOW, HIGH)
assert an.analytics_thresholds({"analytics_colors": {"low": 120, "high": 140}}) == (120.0, 140.0)
assert an.analytics_thresholds({"analytics_colors": {"low": 150, "high": 100}}) == (LOW, HIGH), "криве — типові"
assert an.analytics_thresholds({"analytics_colors": {"low": "x"}}) == (LOW, HIGH)

# --- колір клітинки --------------------------------------------------------------------
assert an._analytics_cell_color(150) == an.ANALYTICS_COLOR_LOW
assert an._analytics_cell_color(160) == an.ANALYTICS_COLOR_MID
assert an._analytics_cell_color(160, (120, 140)) == an.ANALYTICS_COLOR_HIGH
assert an._analytics_cell_color(130, (120, 140)) == an.ANALYTICS_COLOR_MID
assert an._analytics_cell_color(120, (120, 140)) == an.ANALYTICS_COLOR_LOW
assert an._analytics_cell_color("—") is None

# --- бот застосовує заявку -------------------------------------------------------------
from clan_bot import miniapp_queue as mq  # noqa: E402
from clan_bot.templates_db import db as qdb  # noqa: E402

qdb.clear()
qdb.update({"clans": {"Q": {"main_chat_id": -10}}})
assert mq._apply_settings_set({"clan_tag": "Q", "field": "analytics_colors", "value": {"low": 130, "high": 165}})[0]
assert qdb["clans"]["Q"]["analytics_colors"] == {"low": 130.0, "high": 165.0}
assert not mq._apply_settings_set({"clan_tag": "Q", "field": "analytics_colors", "value": {"low": 170, "high": 165}})[0]
assert qdb["clans"]["Q"]["analytics_colors"] == {"low": 130.0, "high": 165.0}, "відмова не чіпає збережене"
assert mq._apply_settings_set({"clan_tag": "Q", "field": "analytics_colors", "value": {}})[0]
assert "analytics_colors" not in qdb["clans"]["Q"], "«Типові» прибирають запис"

# --- де межі використовуються ----------------------------------------------------------
hc = src("clan_bot/handlers_commands.py")
calls = hc.count("create_rating_images(")
assert calls == 3 and hc.count("thresholds=analytics_thresholds(conf)") == 3, \
    "кожна картинка рейтингу — з межами клану"
app = src("miniapp/app.py")
assert "ANALYTICS_COLOR_LOW_MAX, " not in app.split("def _analytics_colors_settings")[0], \
    "застосунок не має брати типові межі повз клан"
assert app.count("analytics_thresholds(") >= 3
assert '"analytics_colors": _analytics_colors_settings(tag, conf)' in app
assert 'field == "analytics_colors"' in app

rot = src("clan_bot/cw_rotation.py")
assert "analytics_colors" not in rot and "analytics_thresholds" not in rot, "ротація рахує за своїми порогами"
assert "PROMOTE_MIN_ANALYTICS = 175.0" in rot and "DEMOTE_PRIMARY_MAX = 150.0" in rot

# --- гайди називають ті самі числа -----------------------------------------------------
from clan_bot.guide_content import GUIDE  # noqa: E402

block = next(b for s in GUIDE if s["id"] == "analytics" for b in s["blocks"] if b.get("id") == "colors")
for lang in ("uk", "en"):
    assert f"{LOW:.0f}" in block[lang] and f"{HIGH:.0f}" in block[lang], lang
lr = src("clan_bot/longread.py")
assert "Межі аналітики" in lr and f"червоне до {LOW:.0f}" in lr and f"зелене від {HIGH:.0f}" in lr

print("межі аналітики: перевірка, заявка, три картинки, застосунок, ротація окремо, гайди — усі перевірки пройдено")
