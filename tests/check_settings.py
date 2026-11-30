"""Типові значення перемикачів однакові в застосунку й у планувальнику."""
import ast, io, json, os, sys, tempfile
work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path
sys.path.insert(0, ".")
from clan_bot.clan_api import SETTINGS_BOOL_DEFAULTS, setting_enabled

# 1. Клан без жодного налаштування: автоматика працює, зайвого тегання немає,
#    приват сам не вмикається.
conf = {}
assert setting_enabled(conf, "auto_check_enabled") is True
assert setting_enabled(conf, "auto_defense_enabled") is True
assert setting_enabled(conf, "auto_tag_on_cw_reminder") is True
assert setting_enabled(conf, "auto_tag_on_defense_reminder") is False

# 2. Явне значення сильніше за типове в обидва боки.
assert setting_enabled({"auto_check_enabled": False}, "auto_check_enabled") is False
assert setting_enabled({"weekly_meta_post": False}, "weekly_meta_post") is False

# 3. Невідоме поле не має мовчки вмикатись.
assert setting_enabled(conf, "вигадане") is False

# 4. Планувальник читає ті самі поля через ту саму функцію — інакше застосунок
#    знову показував би не те, що робить бот.
src = io.open("clan_bot/scheduler.py", encoding="utf-8").read()
for field in ("auto_tag_on_cw_reminder", "auto_tag_on_defense_reminder"):
    assert f'setting_enabled(conf, "{field}")' in src, field
    assert f'conf.get("{field}"' not in src, f"{field} читається повз setting_enabled"

# Клановий DM-перемикач прибрано 26.09.2026 (dm_reminders.migrate_clan_dm_toggle_to_personal_prefs) —
# планувальник більше не має його читати жодним способом.
assert "auto_dm_on_cw_reminder" not in src and "auto_dm_on_defense_reminder" not in src

# 5. Mini App показує прапорці тим самим способом.
app = io.open("miniapp/app.py", encoding="utf-8").read()
assert "setting_enabled(conf, f) for f in SETTINGS_BOOL_FIELDS" in app

print(f"перемикачі: {len(SETTINGS_BOOL_DEFAULTS)} полів — усі перевірки пройдено")
