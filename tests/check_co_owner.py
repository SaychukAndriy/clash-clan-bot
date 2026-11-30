"""
Співвласник бота (20.11.2026, варіант 2): ті самі права, що в OWNER_ID (is_bot_owner), але /export_db і
сповіщення (резервні копії, чернетки новин, звіти) — лише OWNER_ID.
"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("DB_FILE", os.path.join(ROOT, "miniapp_preview_db.json"))

from clan_bot import config_runtime as C  # noqa: E402

assert C.is_bot_owner(C.OWNER_ID) and C.is_bot_owner(str(C.OWNER_ID)) and C.is_bot_owner(900000002)
assert not C.is_bot_owner(12345) and not C.is_bot_owner(None) and not C.is_bot_owner("x")
from clan_bot import mute, roles  # noqa: E402

assert mute.rank({}, 900000002, -1, C.OWNER_ID) == 4, "співвласник — ранг власника бота"
assert roles.actor_rank({"chat_admins": {}}, 900000002, -1, C.OWNER_ID) == roles.BOT_OWNER_RANK

src = {f: open(os.path.join(ROOT, f), encoding="utf-8").read() for f in (
    "clan_bot/handlers_commands.py", "clan_bot/handlers_messages.py", "miniapp/app.py", "clan_bot/freebies_bot.py",
    "clan_bot/clan_api.py", "clan_bot/support.py", "clan_bot/start_menu.py")}
hc = src["clan_bot/handlers_commands.py"]
exp = hc[hc.index("def export_db_cmd("):]
exp = exp[:exp.index("\n@")]
assert "message.from_user.id != OWNER_ID" in exp, "/export_db — лише власник"
rest = hc.replace(exp, "")
assert not re.search(r"from_user\.id [!=]= OWNER_ID", rest), "решта перевірок — через is_bot_owner"
for f, s in src.items():
    assert not re.search(r"(from_user\.id|uid|user_id) [!=]= int\(OWNER_ID\)", s), f
sch = open(os.path.join(ROOT, "clan_bot", "scheduler.py"), encoding="utf-8").read()
assert "offsite.send_daily_backup(bot, db, save_db, OWNER_ID, DB_FILE)" in sch, "копія бази — лише власнику"
print("співвласник: ok")
