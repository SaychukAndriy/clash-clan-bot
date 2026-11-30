"""
🤖 Приймальня-автомат (clan_bot/reception_auto.py, 17.11.2026): мовчить 10 хв — тег, далі раз на 6 год (до 4),
вибір найсильнішого підходящого клану з місцем, «лише через академію» напряму не пропонуємо, повно — ротація,
оцінка колод, гілка ротації (/rotation_here).
"""
import json
import os
import sys
import tempfile
from types import SimpleNamespace as NS

work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w", encoding="utf-8"))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from clan_bot import reception_auto as R  # noqa: E402

LADDER = [
    {"name": "Academy", "tag": "ACA", "req_uk": "Без КВ", "skip_cw": True, "group": 0, "min_mastery": 0},
    {"name": "Def", "tag": "DEF", "req_uk": "CL 1500+, КВ 2500+ | Ліга 4k", "group": 2, "min_mastery": 1500},
    {"name": "BE", "tag": "BE", "req_uk": "CL 1500+, КВ 2500+", "group": 2, "min_mastery": 1500},
    {"name": "UA", "tag": "UA", "req_uk": "CL 1850+, КВ 2650+", "group": 3, "min_mastery": 1850},
    {"name": "Team", "tag": "TEAM", "req_uk": "CL 1850+, КВ 2650+", "group": 3, "min_mastery": 1850},
    {"name": "Fam", "tag": "FAM", "req_uk": "- Ліга 5k: CL 1950+, КВ 2700+ → лише через академію", "group": 4,
     "min_mastery": 1950},
]


def roster(counts):
    players = {}
    for tag, n in counts.items():
        for i in range(n):
            players[f"{tag}{i}"] = {"in_clan": True, "clan_tag": tag}
    return {"players": players, "clans": {}}


assert R.tier_cw_min(LADDER[3]) == 2650 and R.tier_cw_min(LADDER[0]) == 0
assert R.direct_ok(LADDER[1]) and not R.direct_ok(LADDER[0]) and not R.direct_ok(LADDER[5]), "академія й «через академію»"
assert R.war_avg([{"fame": 3000, "decks_used": 16}, {"fame": 0, "decks_used": 0}, {"absent": True},
                  {"fame": 2000, "decks_used": 16}]) == (2500, 2)
assert R.war_avg([]) == (None, 0)

db = roster({"DEF": 48, "BE": 45, "UA": 50, "TEAM": 49, "FAM": 40})
p = R.place(db, LADDER, 2000, 2800)
assert p["kind"] == "free" and p["clan"]["tag"] == "TEAM" and p["free"] == 1, "найсильніша група, де є місце; Fam — ні"
db = roster({"DEF": 48, "BE": 45, "UA": 50, "TEAM": 50, "FAM": 40})
p = R.place(db, LADDER, 2000, 2800)
assert p["kind"] == "full" and {t["tag"] for t in p["group"]} == {"UA", "TEAM"} and p["fit"] == 3
p = R.place(db, LADDER, 1600, 2600)
assert p["kind"] == "free" and p["clan"]["tag"] == "BE", "у групі — клан із більшою кількістю вільних"
p = R.place(db, LADDER, 1900, None)
assert p["kind"] == "free" and p["clan"]["tag"] in ("DEF", "BE"), "без історії КВ — лише найнижча КВ-група"
p = R.place(db, LADDER, 1200, 1500)
assert p["kind"] == "none" and p["clan"] is None and ("CL", 1500, 1200) in p["gaps"], "PROSTIR не радимо ніколи"
# Данило (17.11.2026): CL 2048, лише 2 тижні по ~2 275 — головне CL, КВ м'яко → Clash_UA / Clash Team
dbd = roster({"DEF": 48, "BE": 48, "UA": 50, "TEAM": 49, "FAM": 48})
p = R.place(dbd, LADDER, 2048, 2275)
assert p["kind"] == "free" and p["clan"]["tag"] == "TEAM" and [t["tag"] for t, _n in p["free_in"]] == ["TEAM"], p
assert R.place(dbd, LADDER, 2048, 1550)["fit"] == 2, "зовсім слабке КВ (< 60% вимоги) — нижча група"

# колоди важать більше за історію КВ (18.11.2026): метові — нагору, свої — лише нижча КВ-група
dbv = roster({"DEF": 48, "BE": 48, "UA": 49, "TEAM": 49, "FAM": 48})
assert R.place(dbv, LADDER, 1882, None, "meta")["fit"] == 3, "метові, CL вистачає, КВ немає — Clash_UA/Team"
assert R.place(dbv, LADDER, 2300, 3000, "own")["fit"] == 2, "свої колоди — Defenders / Black Eagles"
assert R.place(dbv, LADDER, 1600, None, "meta")["fit"] == 2, "метові, але CL < 1850 — нижча група"

# ротація: UA і TEAM повні, вище FAM (10 вільних), нижче DEF/BE
rows_fn = lambda idx, t, ladder, max_promote=None, max_demote=None: (  # noqa: E731
    [{"tag": "P1", "name": "Up<1>", "analytics": 190}], [{"tag": "D1", "name": "Down1", "analytics": 140}], None, None)
pl = R.place(db, LADDER, 2000, 2800)
h = R.rotation_html(db, LADDER, pl, "uk", rows_fn=rows_fn)
assert "⬆️ UA → Fam (вільно 10)" in h and "Up&lt;1&gt;" in h and "<b>190.0</b>" in h and "⬇️" in h and "Down1" in h, h
assert "royaleapi.com/player/P1" in h and h.count("<table") == 4, "таблиця на кожен напрям, посилання на профіль"
full = roster({"DEF": 50, "BE": 50, "UA": 50, "TEAM": 50, "FAM": 50})
h = R.rotation_html(full, LADDER, R.place(full, LADDER, 2000, 2800), "uk", rows_fn=rows_fn)
assert "↔️" in h and "вільних місць в альянсі немає" in h
db["players"]["P1"] = {"telegram_user_id": 55}
assert 'tg://user?id=55">Up&lt;1&gt;</a>' in R.rotation_html(db, LADDER, pl, "uk", rows_fn=rows_fn), "нік → Telegram"

# колоди: метова — ≥6 карток з архетипом топу
snap = {"arch": [{"ids": list(range(1, 9))}]}
assert R.deck_verdict([{"ids": [1, 2, 3, 4, 5, 6, 90, 91]}], snap) == "meta"
assert R.deck_verdict([{"ids": [1, 2, 3, 80, 81, 82, 90, 91]}], snap) == "own"
assert R.deck_verdict([], snap) is None

# очікування тегу: 10 хв, далі 6 год, до 4 разів; тег — стоп
db2 = {"clans": {"X": {"tag": "X", "reception_chat_id": -5, "main_chat_id": -1}}, "players": {}}
import clan_bot.reception as rec  # noqa: E402

rec.reception_chat = lambda conf: conf.get("reception_chat_id")
assert R.on_join(db2, -5, [NS(id=7, first_name="Новачок", is_bot=False), NS(id=8, is_bot=True)], now=1000) == 1
assert R.on_join(db2, -99, [NS(id=9, first_name="x", is_bot=False)], now=1000) == 0, "не приймальня"
assert R.due(db2, now=1000 + 599) == [] and len(R.due(db2, now=1000 + 600)) == 1
sent = []


class Bot:
    token = "T"

    def get_chat_member(self, chat, uid):
        return NS(status="member")

    def send_message(self, chat, text, **kw):
        sent.append(("msg", chat, text))

    def delete_message(self, chat, mid):
        deleted.append((chat, mid))


deleted = []
import clan_bot.rich as rich  # noqa: E402

rich.send = lambda bot, chat, html_text, **kw: (sent.append(("rich", chat, html_text))
                                                or ("rich", {"message_id": 100 + len(sent)}))
assert R.run_tick(Bot(), db2, lambda d: None, now=1000 + 600) == 1
assert sent[-1][0] == "rich" and "tg://user?id=7" in sent[-1][2] and "ігровий тег" in sent[-1][2]
assert deleted == [], "перше нагадування — нічого прибирати"
first_id = 100 + len(sent)
assert R.run_tick(Bot(), db2, lambda d: None, now=1000 + 600 + 3600) == 0, "наступне — через 6 год"
assert R.run_tick(Bot(), db2, lambda d: None, now=1000 + 600 + R.REPEAT_SEC) == 1
assert "досі чекаємо" in sent[-1][2]
assert deleted == [(-5, first_id)], ("нове нагадування прибирає попереднє", deleted)
R.on_tag(db2, -5, 7, "ABC", bot=Bot())
assert deleted[-1] == (-5, 100 + len(sent)), "тег прийшов — останнє «чекаємо» геть"
assert R.run_tick(Bot(), db2, lambda d: None, now=1000 + 600 + 3 * R.REPEAT_SEC) == 0, "тег надіслано — тиша"
# вийшов із приймальні — запис забуто, нагадування прибрано
assert R.on_join(db2, -5, [NS(id=11, first_name="Мовчун", is_bot=False)], now=5000) == 1
assert R.run_tick(Bot(), db2, lambda d: None, now=5000 + 600) == 1
n_del = len(deleted)
assert R.on_leave(Bot(), db2, -5, 11) and len(deleted) == n_del + 1 and not R.on_leave(Bot(), db2, -5, 11)
assert "reception_auto.on_leave(" in open(os.path.join(ROOT, "clan_bot/handlers_messages.py"), encoding="utf-8").read()

# тексти: новачку й соруку
u = R.user_html("Ann", 2048, 2275, 2, R.place(roster({"UA": 49, "TEAM": 50}), LADDER, 2048, 2275), "own", "uk",
               "https://t.me/b?startapp=x")
assert "<b>Відповідно до ваших результатів КВ і рівня колекції:</b>" in u and "1850+ ✅" in u and "2650+ ⚠️" in u, u
assert "вільне місце в <b>UA</b>" in u and "Якщо керівництво не має планів на це місце" in u and "адміністратор" in u
assert "оформить" not in u and "PROSTIR" not in u and 'href="https://t.me/b?startapp=x"' in u
s = R.staff_html(NS(id=7, first_name="<Ann>"), "ABC", {"name": "Nick", "trophies": 9000}, 2000, 2800, 5,
                 R.place(roster({"UA": 49, "TEAM": 50}), LADDER, 2000, 2800), "own", "uk")
assert "&lt;Ann&gt;" in s and "royaleapi.com/player/ABC\">Nick</a>" in s and "<code>#ABC</code>" in s and "Оформіть" in s
s2 = R.staff_html(NS(id=7, first_name="Матвей", username="lnhyrsxvvf"), "ABC", {"name": "Buster"}, 1882, None, 0,
                  R.place(roster({"UA": 49, "TEAM": 50}), LADDER, 1882, None), None, "uk")
assert 'tg://user?id=7">Матвей</a> · @lnhyrsxvvf' in s2 and ">Buster</a>" in s2 and "КВ останнім часом не грав" in s2

# уже в клані альянсу — вітання й лідер, без поради й без соруків
mem = {"items": [{"tag": "#L1", "name": "Boss", "role": "leader"}, {"tag": "#M", "name": "x", "role": "member"}]}
dbl = {"players": {"L1": {"telegram_user_id": 77}}}
assert R.leader_link(dbl, "UA", lambda t: mem) == '<a href="tg://user?id=77">Boss</a>'
assert R.leader_link({"players": {}}, "UA", lambda t: mem) == "Boss" and R.leader_link({}, "UA", lambda t: {}) is None
h = R.in_alliance_html("Ann", "Clash_UA", '<a href="tg://user?id=77">Boss</a>', "uk")
assert "ти вже в клані <b>Clash_UA</b>" in h and "до лідера клану: <a" in h

# щойно прийняли (менше 7 днів підряд) — «оформіть», а не «звертайся до лідера» (20.11.2026)
dbt = {"players": {"P": {"in_clan": True, "clan_tag": "UA"}, "Q": {"in_clan": False, "clan_tag": "UA"}}}
ev = [{"type": "join", "tag": "#P", "clan_tag": "UA", "ts": 1000}, {"type": "leave", "tag": "P", "clan_tag": "UA",
                                                                      "ts": 500},
      {"type": "join", "tag": "P", "clan_tag": "UA", "ts": 100}]
assert abs(R.tenure_days(dbt, "P", "UA", now=1000 + 3 * 86400, events=ev) - 3) < 1e-9, "від ОСТАННЬОГО вступу"
assert R.tenure_days(dbt, "Q", "UA", now=10**9, events=ev) == 0.0, "бот ще не бачить у клані — щойно вступив"
assert R.tenure_days({"players": {"Z": {"in_clan": True, "clan_tag": "UA"}}}, "Z", "UA", events=[]) is None
s3 = R.staff_html(NS(id=7, first_name="A"), "ABC", {"name": "N"}, 2000, None, 0,
                  {"kind": "joined", "clan": {"name": "UA"}, "group": [], "days": 0.3, "gaps": []}, None, "uk")
assert "Уже в <b>UA</b> (вступив сьогодні). Оформіть" in s3
assert "тебе прийняли в <b>UA</b>" in R.joined_html("Ann", "UA", 1, "uk")

# підключення
hm = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
assert "reception_auto.on_join(db, message.chat.id, message.new_chat_members)" in hm
assert "reception_auto.handle_tag(bot, db, _m.chat.id" in hm and "'/rotation_here': rotation_here_cmd" in hm
assert "if pdata and not is_admin(message.from_user.id, message.chat.id):" in hm, "тег від сорука — не новачок"
sch = open(os.path.join(ROOT, "clan_bot", "scheduler.py"), encoding="utf-8").read()
assert "schedule.every(1).minutes.do(_reception_auto_cycle)" in sch
print("приймальня-автомат: ok")
