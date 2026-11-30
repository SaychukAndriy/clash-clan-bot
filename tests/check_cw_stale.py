"""
⏰ Нагадування «/cw_stats давно не було» (clan_bot/cw_fail_notify.py, 20.11.2026): рахуємо від ПОЧАТКУ бойових днів,
а не від останнього виклику — у тренувальні дні /cw_stats не обов'язковий.
"""
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w", encoding="utf-8"))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

import clan_bot.cw_fail_notify as F  # noqa: E402
import clan_bot.logging_config as LC  # noqa: E402
import clan_bot.sync_cw as SC  # noqa: E402

state = {"training": True}
SC.cw_race_state_for_auto_jobs = lambda clan_tag=None: (state["training"], None, None, None, False)
LC.is_cw_training_effective = lambda is_tr, is_colo, conf: is_tr
sent = []
F.bot = type("B", (), {"send_message": lambda self, chat, text, **kw: sent.append(text)})()
F.save_db = lambda d: None
now = [1_000_000]
F.time = type("T", (), {"time": staticmethod(lambda: now[0])})
F.db.clear()
F.db.update({"clans": {"AAA": {"tag": "AAA", "name": "A", "log_chat_id": -1, "cw_stats_last_ok_ts": 1_000_000 - 72 * 3600}}})

F.check_cw_stats_stale_reminders()                      # тренування — тиша, хоч виклик був 3 доби тому
assert not sent
state["training"] = False
now[0] += 3600                                          # почались бойові дні
F.check_cw_stats_stale_reminders()
assert not sent, "лише годину як КВ — рано нагадувати"
now[0] += 21 * 3600
F.check_cw_stats_stale_reminders()
assert len(sent) == 1 and "Від початку бойових днів (~<b>21</b> год)" in sent[0], sent
print("нагадування /cw_stats від початку КВ: ok")
