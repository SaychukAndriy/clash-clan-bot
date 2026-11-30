"""Меню «/» соруків (02.10.2026): порядок за частотою, нові назви, старі назви працюють, прибране — не в меню."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import handlers_commands as hc  # noqa: E402
from clan_bot import handlers_messages as hm  # noqa: E402
from clan_bot import modules_registry as mr  # noqa: E402

for lst in (hc.COMMANDS_ADMIN_UK, hc.COMMANDS_ADMIN_EN):
    names = [c.command for c in lst]
    assert names[:3] == ["check", "cw_stats", "rating"], names
    assert {"rating", "season", "rivals", "history", "rotation_all", "alliance_week"} <= set(names), names
    assert not {"setup", "penalties", "del_analytics_curr", "analytics", "cw_rivals"} & set(names), names
    assert all(len(c.description) <= 40 for c in lst), [c.description for c in lst if len(c.description) > 40]
    assert len(names) == len(set(names))
assert [c.command for c in hc.COMMANDS_ADMIN_UK] == [c.command for c in hc.COMMANDS_ADMIN_EN]

H = hm.COMMAND_HANDLERS
for new, old in (("/rating", "/del_analytics_curr"), ("/season", "/analytics"), ("/rivals", "/cw_rivals")):
    assert H[new] is H[old], new
for kept in ("/setup", "/penalties"):
    assert kept in H, f"{kept} прибрана лише з меню — працювати мусить"
src = open(os.path.join(ROOT, "clan_bot", "modules_registry.py"), encoding="utf-8").read()
assert '"season", "rating"' in src and '"cw_rivals", "rivals"' in src, "вимкнений модуль ховає й нові назви"
print("меню «/»: ok")
