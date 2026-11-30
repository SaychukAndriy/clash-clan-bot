"""
⭐ Основний акаунт (clan_bot/main_account.py, 12.10.2026): про неосновні бот мовчить у всіх каналах.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import main_account as ma  # noqa: E402

db = {"players": {
    "MAIN1": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 7, "name": "Мейн"},
    "TWIN2": {"in_clan": True, "clan_tag": "BBB", "telegram_user_id": 7, "name": "Твін"},
    "OLD3": {"in_clan": False, "clan_tag": "CCC", "telegram_user_id": 7, "name": "Пішов"},
    "ELSE": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 8, "name": "Чужий"},
}}

# нічого не обрано — усе як доти
assert ma.get(db, 7) is None and not ma.is_secondary(db, 7, "TWIN2")
# обрати можна лише свій акаунт у складі
assert ma.set_main(db, 7, "ELSE")[0] is False and ma.set_main(db, 7, "OLD3")[0] is False
assert ma.set_main(db, 7, "#main1") == (True, "MAIN1")
assert ma.get(db, 7) == "MAIN1"
assert ma.is_secondary(db, 7, "TWIN2") and not ma.is_secondary(db, 7, "#MAIN1")
assert not ma.is_secondary(db, 8, "ELSE"), "в іншої людини нічого не змінюється"
# основний вийшов із клану — вибір не діє, нагадуємо про всі
db["players"]["MAIN1"]["in_clan"] = False
assert ma.get(db, 7) is None and not ma.is_secondary(db, 7, "TWIN2")
db["players"]["MAIN1"]["in_clan"] = True
# скинути
assert ma.set_main(db, 7, "")[0] and ma.get(db, 7) is None
ma.set_main(db, 7, "MAIN1")

# «Тиждень гравця» і план — лише основний
from clan_bot import weekly_digest as wd  # noqa: E402
from clan_bot.templates_db import db as real_db  # noqa: E402

saved = dict(real_db)
real_db.clear()
real_db.update(db)
try:
    assert [t for t, _p in wd.linked_accounts(real_db, 7)] == ["MAIN1"]
    assert [t for t, _p in wd.linked_accounts(real_db, 8)] == ["ELSE"]
finally:
    real_db.clear()
    real_db.update(saved)

# підключено в усіх каналах
src = lambda f: open(os.path.join(ROOT, *f.split("/")), encoding="utf-8").read()  # noqa: E731
assert "main_account.is_secondary(db, p_db.get(\"telegram_user_id\"), p_tag)" in src("clan_bot/sync_cw.py"), "тег у чаті"
assert "main_account.is_secondary(db, uid, tag)" in src("clan_bot/scheduler.py"), "особисті нагадування"
assert "main_account.is_secondary(db, uid, row.get(\"tag\"))" in src("clan_bot/dm_reminders.py"), "/remind"
assert '"main_account_set": _apply_main_account' in src("clan_bot/miniapp_queue.py")
assert '@app.post("/api/profile/main")' in src("miniapp/app.py")
assert "data-accmain" in src("miniapp/static/index.html")
print("check_main_account: ok")
