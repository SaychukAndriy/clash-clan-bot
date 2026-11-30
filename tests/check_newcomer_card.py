"""📊 Картка КВ новачка в приймальні (clan_bot/newcomer_card.py, 05.10.2026, варіант 2; 06.10 — 6 тижнів і колоди).

Стережемо: статистика лише за тижні в клані; останні 6 тижнів від старшого, «не в клані» теж; наша історія
перекриває «не в клані»; фото з колодами й без; у маршрутизаторі — «⏳ Збираю…» до збору й прибирання після,
фото відповіддю на тег, колод у журналі немає — поточна з профілю.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import newcomer_card as nc  # noqa: E402

ent = [{"season": 136, "week": 4, "clan_name": "A", "clan_tag": "A", "fame": 3200, "decks_used": 16},
       {"season": 136, "week": 3, "clan_name": "A", "clan_tag": "A", "fame": 1600, "decks_used": 8},
       {"season": 135, "week": 5, "clan_name": "B", "clan_tag": "B", "fame": 2400, "decks_used": 16}]
st = nc.stats(ent + [{"season": 135, "week": 4, "absent": True}])
assert st["weeks"] == 3 and st["full"] == 2 and round(st["per_deck"]) == 180 and st["per_week"] == 2400, st
p = {"name": "<c2>Нік", "tag": "#ABC", "trophies": 9000, "clan": {"name": "Клан"}}
for ok, line in ((True, "✅ Підходить"), (False, "❌ Не вистачає: CL"), (None, "")):
    assert nc.render(p, 1700, ent, ok, line, bot_name="bot").getvalue()[:4] == b"\x89PNG"
assert nc.render(p, 1700, [], None, "").getvalue()[:4] == b"\x89PNG"
src = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
i_wait, i_photo, i_del = src.index("Збираю статистику"), src.index("bot.send_photo(message.chat.id, _photo"), \
    src.rindex("bot.delete_message(message.chat.id, _wait.message_id)")
assert i_wait < i_photo < i_del, "спершу «збираю», потім фото, потім прибрати «збираю»"
assert "else:\n" in src[i_photo:i_photo + 400].replace("\r\n", "\n"), "фото не вийшло — текст"
assert "newcomer_card.current_deck(pdata)" in src and "newcomer_card.war_decks, player_tag" in src
# collect: 7 тижнів журналу -> останні 6 від старшого; наш альянс перекриває «не в клані»
import clan_bot.analytics as an  # noqa: E402

log = [{"season": 136, "week": w, "clan_name": "C", "clan_tag": "C", "fame": 0, "decks_used": 0, "absent": True}
       for w in (1, 2, 3, 4)] + [{"season": 135, "week": w, "clan_name": "C", "clan_tag": "C", "fame": 0,
                                  "decks_used": 0, "absent": True} for w in (3, 4, 5)]
log[3] = dict(log[3], fame=2000, decks_used=16, absent=False)
nc._clan_log_weeks = lambda p, c: log
nc.past_clans = lambda p, battlelog_fn=None: []      # без мережі
an._alliance_cw_clan_tags_for_history = lambda a: ["X"]
an._war_history_entries_from_multi_clan_logs = lambda p, t: [
    {"season": 135, "week": 5, "clan_name": "Ours", "clan_tag": "X", "fame": 2500, "decks_used": 16}]
got = nc.collect("#P", "C", "X")
assert [(e["season"], e["week"]) for e in got] == [(135, 4), (135, 5), (136, 1), (136, 2), (136, 3), (136, 4)], got
assert got[1]["clan_tag"] == "X" and not got[1]["absent"] and got[0]["absent"]
nc._clan_log_weeks = lambda p, c: [dict(e, fame=0, decks_used=0, absent=True) for e in log]
an._war_history_entries_from_multi_clan_logs = lambda p, t: []
allabs = nc.collect("#P", "C", "X")
assert len(allabs) == 6 and all(e["absent"] for e in allabs), "щойно вступив — 6 тижнів «не в клані», а не «немає клану»"
nc._clan_log_weeks = lambda p, c: []
assert nc.collect("#P", "", "X") == [], "ані клану, ані історії — без тижнів"
# 17.11.2026: вийшов із клану — тижні з клану, знайденого в журналі боїв
nc._clan_log_weeks = lambda p, c: [dict(e, clan_tag=c) for e in log] if c == "OLD" else []
gone = nc.collect("#P", "", None, past=["OLD"])
assert any(not e["absent"] and e["clan_tag"] == "OLD" for e in gone), gone
import importlib  # noqa: E402

nc2 = importlib.reload(nc)
blog = [{"type": "riverRacePvP", "team": [{"clan": {"tag": "#old1"}}]},
        {"type": "PvP", "team": [{"clan": {"tag": "#LADDER"}}]},
        {"type": "riverRaceDuel", "team": [{"clan": {"tag": "#OLD1"}}]},
        {"type": "boatBattle", "team": [{"clan": {"tag": "#OLD2"}}]}]
assert nc2.past_clans("#NOBODY", lambda t: blog) == ["OLD1", "OLD2"], nc2.past_clans("#NOBODY", lambda t: blog)
# КВ-колоди з архіву «Наших», коли в журналі гри КВ немає (17.11.2026)
D = lambda k, last: {"ids": list(range(k, k + 8)), "uses": 3, "last": last}  # noqa: E731
own = {"A": {"players": {"#P": [D(1, 5)]}}, "B": {"players": {"P": [D(10, 1), D(20, 9), {"ids": [1]}]}}}
got = nc2.archived_war_decks("#P", ["A", "B", "C"], own_fn=lambda t: own.get(t))
assert [d["ids"][0] for d in got] == [20, 10], got

# слава на колоду за лігою клану: тисячі кубків КВ, від сильнішої
lw = [{"clan_tag": "A", "fame": 2000, "decks_used": 10}, {"clan_tag": "B", "fame": 3000, "decks_used": 16},
      {"clan_tag": "C", "fame": 1000, "decks_used": 5}, {"clan_tag": "A", "absent": True},
      {"clan_tag": "Z", "fame": 900, "decks_used": 4}]
lr = nc.league_rates(lw, trophies_fn=lambda t: {"A": 4200, "B": 5100, "C": 4900}.get(t))
assert lr == [(5, 187.5, 1), (4, 200.0, 2)], lr
assert nc.render(p, 1700, got, None, "", leagues=lr).getvalue()[:4] == b"\x89PNG"
assert "Профіль гравця на RoyaleAPI" in src and "(приблизно)" not in src
deck = [{"ids": list(range(26000000, 26000008)), "evo": [], "uses": 5, "wins": 2, "decided": 3}] * 4
for kind, n in (("war", 4), ("current", 1)):
    assert nc.render(p, 1700, got, True, "✅", decks=deck[:n], decks_kind=kind).getvalue()[:4] == b"\x89PNG"
assert nc.current_deck({"currentDeck": [{"id": i, "evolutionLevel": 1 if i == 1 else 0} for i in range(8)]}) == \
    [{"ids": list(range(8)), "evo": [[1, 1]]}]
print("картка КВ новачка: ok")
