"""
Панель власника 2.0 (24.11.2026): облік активності (clan_bot/activity.py), рекомендація каналу раз на 2 тижні
(clan_bot/channel_promo.py) і заявки панелі (пауза клану, зняти пост із розкладу каналу).
"""
import os
import sys
import tempfile
from datetime import date, datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import templates_db  # noqa: E402

templates_db.set_read_only(True)
from clan_bot import activity as A  # noqa: E402
from clan_bot import channel_promo as CP  # noqa: E402

# --- активність ---------------------------------------------------------------------------------------
A.DIR = tempfile.mkdtemp()
A.start("bot")
now = 1_800_000_000
A.record("cmd", 1, "AAA", now=now)
A.record("cmd", 1, "AAA", now=now)
A.record("btn", 2, "BBB", now=now)
A.record("msg", 3, "AAA", now=now - 3 * 86400)
A.record("oops", 4)
A.flush(force=True)
A.start("app")
A.record("app", 1, now=now)
A.flush(force=True)
s = A.summary(now=now)
assert s["d1"] == {"app": 1, "cmd": 1, "btn": 1, "msg": 0}, s["d1"]
assert s["d7"]["msg"] == 1 and s["all"] == {"d1": 2, "d7": 3}
assert s["clans"] == {"AAA": 2, "BBB": 1}

# обгортка оновлень: команда, кнопка, повідомлення; боти не рахуються; обробка йде далі
A.start("bot")
seen = []
bot = SimpleNamespace(process_new_updates=lambda ups: seen.append(len(ups)))
A.install(bot, {"bot_instances": {"-5": "#CCC"}})
U = lambda uid, is_bot=False: SimpleNamespace(id=uid, is_bot=is_bot)  # noqa: E731
grp = SimpleNamespace(id=-5, type="supergroup")
ups = [SimpleNamespace(message=SimpleNamespace(from_user=U(7), chat=grp, text="/check"), callback_query=None),
       SimpleNamespace(message=SimpleNamespace(from_user=U(8), chat=grp, text="привіт"), callback_query=None),
       SimpleNamespace(message=None, callback_query=SimpleNamespace(from_user=U(9), message=SimpleNamespace(chat=grp))),
       SimpleNamespace(message=SimpleNamespace(from_user=U(10, True), chat=grp, text="x"), callback_query=None)]
bot.process_new_updates(ups)
assert seen == [4], "оригінальна обробка викликана з усіма оновленнями"
A.flush(force=True)
s = A.summary()
assert s["d1"]["cmd"] == 1 and s["d1"]["msg"] == 1 and s["d1"]["btn"] == 1 and s["clans"].get("CCC") == 3

# --- рекомендація каналу -----------------------------------------------------------------------------
assert CP.is_promo_day(date(2026, 12, 5)) and CP.is_promo_day(date(2026, 12, 19))
assert not CP.is_promo_day(date(2026, 12, 12)) and not CP.is_promo_day(date(2026, 11, 21)), "з 05.12, кожні 14 днів"
kyiv = lambda _tz: ZoneInfo("Europe/Kyiv")  # noqa: E731
db = {"clans": {"A": {"main_chat_id": -1}, "B": {"main_chat_id": -2, "channel_promo_post": False},
                "C": {"main_chat_id": -3, "paused": {"ts": 1}}, "D": {}}}
at = datetime(2026, 12, 5, 12, 10, tzinfo=ZoneInfo("Europe/Kyiv")).astimezone(timezone.utc)


class Bot:
    def __init__(self):
        self.sent = []

    def send_message(self, chat, text, **kw):
        self.sent.append((chat, text, kw.get("reply_markup")))


b = Bot()
assert CP.run_due(b, db, lambda d: None, at, kyiv, background=False) == 1
assert [c for c, _t, _k in b.sent] == [-1] and "@crclanhelper_news" in b.sent[0][1]
assert b.sent[0][2].keyboard[0][0].url == "https://t.me/crclanhelper_news"
assert CP.run_due(b, db, lambda d: None, at, kyiv, background=False) == 0, "раз за день"
assert not CP.due_clans(db, datetime(2026, 12, 12, 10, 10, tzinfo=timezone.utc), kyiv)

# --- заявки панелі -----------------------------------------------------------------------------------
from clan_bot import miniapp_queue as Q  # noqa: E402
from clan_bot.templates_db import db as real  # noqa: E402

saved = {k: real.get(k) for k in ("clans", "news_channel")}
try:
    real["news_channel"] = {"scheduled": {"x1": {"text": "t", "at": 1}}}
    assert Q._apply_channel_unsched({"id": "x1"})[0] and not real["news_channel"]["scheduled"]
    assert not Q._apply_channel_unsched({"id": "x1"})[0]
    real["clans"] = {"ZZZ": {"name": "Z"}}
    assert not Q._apply_owner_clan_pause({"user_id": 5, "tag": "ZZZ", "on": True})[0], "лише власник"
finally:
    for k, v in saved.items():
        real[k] = v
# --- права лише з бота: адмінів групи Telegram не імпортуємо (24.11.2026) ------------------------------
from clan_bot import connect_clan as CC  # noqa: E402
from clan_bot import growth as GR  # noqa: E402

assert not hasattr(CC, "import_tg_admins"), "імпорт адмінів Telegram прибрано"
for f in ("connect_wizard", "connect_group", "connect_chats"):
    src = open(os.path.join(ROOT, "clan_bot", f + ".py"), encoding="utf-8").read()
    assert "get_chat_administrators" not in src and "import_tg_admins" not in src, f
templates_db.set_read_only(False)
try:
    gp = os.path.join(tempfile.mkdtemp(), "g.jsonl")
    assert GR.record("start", chat=-100123, path=gp)
    assert GR.read_events(gp)[0]["chat"] == -100123
finally:
    templates_db.set_read_only(True)

for name in ("/api/owner/growth/list", "/api/owner/contact"):
    assert name in open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
# «Ріст»: одна людина — один рядок; групова подія без людини поруч із подією людини — те саме підключення
import ast as _ast  # noqa: E402

_src = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
_fn = next(n for n in _ast.parse(_src).body if isinstance(n, _ast.FunctionDef) and n.name == "_growth_people")
_ns = {"time": __import__("time"), "PEOPLE_BUDGET_SEC": 5, "GROWTH_PAIR_SEC": 900,
       "_tg_person": lambda u: {"uid": u, "name": "N%s" % u, "username": ""}, "_chat_info": lambda c: {"title": "G"}}
exec(compile(_ast.Module([_fn], []), "x", "exec"), _ns)
_rows = [{"ts": 1000, "uid": 5}, {"ts": 1100, "uid": None, "chat": -1}, {"ts": 2000, "uid": 5, "tag": "AAA"},
         {"ts": 99999, "uid": None, "chat": -2}]
_out = _ns["_growth_people"](_rows, {"AAA": {"name": "Alpha"}})
assert len(_out) == 2 and _out[0]["person"] is None and _out[0]["chat"] == "G", _out
assert _out[1]["times"] == [2000, 1000] and _out[1]["clan"] == "Alpha", _out
print("Панель власника 2.0: активність, канал, заявки — ok")
