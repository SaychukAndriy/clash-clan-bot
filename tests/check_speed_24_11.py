"""
Швидкість (24.11.2026, заміряно на сервері):
- «тренування чи ні» в застосунку: застаріле віддаємо одразу, свіже — у фоні (було 2.3 с на першому «Профілі»);
- таблиці малюються через fig.savefig (без зайвого перемальовування pyplot) і швидким стисненням PNG;
- /defense не спить після останнього повідомлення з тегами.
"""
import ast
import os
import sys
import threading
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def src(p):
    return open(os.path.join(ROOT, p), encoding="utf-8").read()


app = src("miniapp/app.py")
fn = next(n for n in ast.parse(app).body if isinstance(n, ast.FunctionDef) and n.name == "_is_training_cached")
calls = []
done = threading.Event()


def fake_now(tag, conf):
    calls.append(tag)
    done.set()
    return False


stub = types.ModuleType("clan_bot.dm_reminders")
stub.cw_is_training_now = fake_now
sys.modules["clan_bot.dm_reminders"] = stub
ns = {"time": time, "threading": threading, "TRAINING_TTL_SEC": 300, "TRAINING_STALE_SEC": 6 * 3600,
      "_training_cache": {}, "_training_refreshing": set()}
exec(compile(ast.Module([fn], []), "x", "exec"), ns)
f = ns["_is_training_cached"]

assert f("A", {}) is False and calls == ["A"], "холодний — рахуємо одразу"
assert f("A", {}) is False and calls == ["A"], "свіже — з кешу"
ns["_training_cache"]["A"] = (time.monotonic() - 10, True)          # прострочене, але не старше 6 год
done.clear()
t = time.monotonic()
assert f("A", {}) is True, "застаріле віддаємо одразу"
assert time.monotonic() - t < 0.05
assert done.wait(2) and calls == ["A", "A"], "і оновлюємо у фоні"
time.sleep(0.05)
assert ns["_training_cache"]["A"][1] is False and not ns["_training_refreshing"]
ns["_training_cache"]["B"] = (time.monotonic() - 7 * 3600, True)    # старше 6 год — чекаємо свіже
assert f("B", {}) is False

for p in ("clan_bot/analytics.py", "clan_bot/cw_rivals.py", "clan_bot/sync_cw.py"):
    code = "\n".join(l for l in src(p).splitlines() if not l.strip().startswith("#"))
    assert "plt.savefig(" not in code, p
    assert code.count('pil_kwargs={"compress_level": 1}') == 2, p

hc = src("clan_bot/handlers_commands.py")
assert "if not last:" in hc and "time.sleep(0.35)" in hc
print("Швидкість 24.11: тренування у фоні, таблиці без зайвого малювання, /defense без сну — ok")
