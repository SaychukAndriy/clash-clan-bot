"""Скільки лишилось до кінця бойового дня.

Годину кінця («12:30») бот показував і раніше, але людині з неї користі мало:
її треба перерахувати в голові, ще й памʼятаючи часовий пояс КЛАНУ, а не свій.
Тепер поруч стоїть «лишилось 3 год 20 хв» — і саме це число легко зіпсувати
непомітно: помилка на добу виглядає як правдоподібне «23 год».

Час подаємо явно, а не беремо системний: перевірка, що залежить від годинника,
падає раз на добу й нічого не доводить.
"""
import json
import os
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {}}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot.cw_rollover import (  # noqa: E402
    cw_time_left_minutes,
    format_cw_time_left,
)

KYIV = ZoneInfo("Europe/Kyiv")
CONF = {"tag": "AAA", "timezone": "Europe/Kyiv", "cw_day_end": "12:30"}


def at(h, m):
    return datetime(2026, 9, 5, h, m, tzinfo=KYIV)


# --- звичайний хід дня ------------------------------------------------------
assert cw_time_left_minutes(CONF, "AAA", at(9, 10)) == 200, "3 год 20 хв до 12:30"
assert format_cw_time_left(CONF, "AAA", "uk", at(9, 10)) == "3 год 20 хв"
assert format_cw_time_left(CONF, "AAA", "en", at(9, 10)) == "3 h 20 min"

# Менше години — годин у підписі бути не має.
assert format_cw_time_left(CONF, "AAA", "uk", at(11, 45)) == "45 хв"
assert format_cw_time_left(CONF, "AAA", "en", at(11, 45)) == "45 min"

# Рівно година — без зайвих «0 хв».
assert format_cw_time_left(CONF, "AAA", "uk", at(11, 30)) == "1 год"

# --- межа дня ---------------------------------------------------------------
# Одна хвилина до кінця — саме той момент, заради якого нагадування й пишуться.
assert cw_time_left_minutes(CONF, "AAA", at(12, 29)) == 1

# Момент кінця вже настав: далі йде НАСТУПНИЙ бойовий день, а не мінус.
assert cw_time_left_minutes(CONF, "AAA", at(12, 30)) == 24 * 60
assert cw_time_left_minutes(CONF, "AAA", at(13, 0)) == 23 * 60 + 30
assert cw_time_left_minutes(CONF, "AAA", at(23, 59)) > 0, "від'ємного не буває"

# --- час КЛАНУ, а не сервера ------------------------------------------------
# Той самий момент у різних поясах дає різний залишок. Якби рахувалось у поясі
# сервера, підказка була б зсунута на кілька годин — гірше за її відсутність.
far = {"tag": "BBB", "timezone": "Asia/Tokyo", "cw_day_end": "12:30"}
tokyo_noon = datetime(2026, 9, 5, 9, 10, tzinfo=ZoneInfo("Asia/Tokyo"))
assert cw_time_left_minutes(far, "BBB", tokyo_noon) == 200

# --- типовий час, коли клан його не задавав ---------------------------------
bare = {"tag": "CCC", "timezone": "Europe/Kyiv"}
assert cw_time_left_minutes(bare, "CCC", at(11, 30)) > 0

print("до кінця КВ: залишок, межа дня й пояс клану — усі перевірки пройдено")
