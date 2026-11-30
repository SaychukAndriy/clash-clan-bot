"""Пауза клану власником (clan_bot/clan_pause.py), 27.09.2026.

Стережемо:
- пауза/відновлення змінюють лише позначку, налаштування клану лишаються;
- пояснення в чаті називає причину й контакт автора;
- пауза справді діє там, де бот щось робить сам або у відповідь: команди в чаті, щохвилинний
  цикл, синхронізація складу, особисті нагадування й тижневий підсумок;
- пауза НЕ прив'язана до підтримки автора: модуль не читає список тих, хто підтримав.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w"))

from clan_bot import clan_pause as cp  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

db["clans"] = {"AAA": {"tag": "AAA", "name": "Наш", "cw_check_hours": ["10:00"], "language": "uk"}}
conf = db["clans"]["AAA"]

assert not cp.is_paused("AAA") and not cp.is_paused("#aaa")
assert cp.pause("#aaa", 1, "abuse", now=100) and cp.is_paused(conf)
assert conf["paused"] == {"ts": 100, "by": 1, "reason": "abuse"}
assert conf["cw_check_hours"] == ["10:00"], "налаштування не чіпаємо"
note = cp.chat_notice(conf, "uk", "@mc_ny")
assert "спам" in note and "@mc_ny" in note and note.startswith("⏸")
assert "spam" in cp.chat_notice(conf, "en", "@mc_ny")
assert cp.pause("AAA", 1, "щось вигадане") and conf["paused"]["reason"] == "other", "невідома причина → технічні"
assert cp.resume("AAA") and not cp.is_paused("AAA")
assert not cp.resume("AAA"), "відновити вже відновлене — нічого"
assert not cp.pause("ZZZ", 1, "abuse"), "клану немає — паузи немає"
assert all(k.isalpha() for k in cp.REASONS), "ключ причини йде в callback_data через «_» — без підкреслень"

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
hm = src("clan_bot/handlers_messages.py")
assert "clan_pause.is_paused(_pz)" in hm and hm.index("clan_pause.is_paused(_pz)") < hm.index("COMMAND_HANDLERS[cmd](message)\n            elif"), \
    "команди в чаті клану на паузі не виконуються"
sch = src("clan_bot/scheduler.py")
assert "if clan_pause.is_paused(conf):\n                continue" in sch, "щохвилинний цикл"
assert 'if not conf or conf.get("paused"):' in sch, "особисті нагадування"
assert 'if conf.get("paused"):\n            continue' in src("clan_bot/sync_cw.py"), "синхронізація складу"
assert '.get("paused")]' in src("clan_bot/weekly_digest.py"), "тижневий підсумок"
hc = src("clan_bot/handlers_commands.py")
assert 'callback_data=f"ownpz_ask_{tag}"' in hc and "if not is_bot_owner(call.from_user.id):" in hc
assert "supporters" not in src("clan_bot/clan_pause.py"), "пауза не залежить від підтримки автора"

print("пауза клану: ok")
