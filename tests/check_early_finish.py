"""
🏁 Ранній фініш гонки (clan_bot/early_finish.py, 19.10.2026): після фінішу колоди 4-го дня славу не дають.
Defenders 137_1 — слава після 3-го дня 93 850, після 4-го та сама, колод +89; Bil11: 2 500 слави, 16 колод,
насправді «зі славою» — 12 → рейтинг 190.1, а не 164.1. Плюс 4-й день без «0/4», «📢 Тегнути всіх» і 🔥.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import early_finish as E  # noqa: E402

# гра позначає фініш часом; без нього — лодка 10 000
race = {"clans": [{"tag": "#US", "fame": 10000, "finishTime": "20261018T094603.000Z"},
                  {"tag": "#B", "fame": 8000, "finishTime": "19691231T235959.000Z"}]}
assert E.race_finished(race, "US") and not E.race_finished(race, "B")
assert E.race_finished({"standings": [{"clan": {"tag": "#US", "fame": 10000}}]}, "US")

days = {"3": {"US": {"f": 93850, "d": 595, "pl": {"BIL": [2500, 12]}}}, "4": {"US": {"f": 93850, "d": 684}}}
assert E.finished_by_day3(days, "#US")
assert not E.finished_by_day3({"3": days["3"], "4": {"US": {"f": 128100, "d": 795}}}, "US")
assert not E.finished_by_day3({"3": days["3"], "4": {"US": {"f": 0, "d": 0}}}, "US"), "порожній 4-й день — не фініш"

assert E.effective(2500, 16, [2500, 12]) == (2500, 12)
assert E.effective(2500, 16) == (2500, 12), "без поіменного знімка — не більше 12"
assert E.effective(3000, 16) == (3000, 14), "але не менше, ніж треба на таку славу (225 за колоду)"
assert E.effective(800, 8) == (800, 8)

E.week_days_for = lambda clan, section, end_ts=None: days
ws = {"BIL": {"fame": 2500.0, "decks": 16}, "OTHER": {"fame": 1500.0, "decks": 16}}
assert E.adjust_log_week("US", {"sectionIndex": 1, "createdDate": "20261019T094518.000Z"}, ws)
assert ws["BIL"]["decks"] == 12 and ws["OTHER"]["decks"] == 12, ws

from clan_bot.analytics import adjust_player_fame_decks_for_del_analytics_3day as syn  # noqa: E402

f, d = syn(2500, 12)
assert (f, d) == (2500, 12), "синтетичного 4-го дня більше немає — сума справжня (19.10.2026)"
assert round((2750 + f) / (16 + d), 1) == 187.5, "Bil11: (2750 + 2500) / (16 + 12) колод зі славою"

# підключено
an = open(os.path.join(ROOT, "clan_bot", "analytics.py"), encoding="utf-8").read()
assert "early_finish.adjust_log_week(clan_t, race, week_stats)" in an and "def cw_clan_finished_race_now" in an
sch = open(os.path.join(ROOT, "clan_bot", "scheduler.py"), encoding="utf-8").read()
assert 'cw_clan_finished_race_now(tag)' in sch
ro = open(os.path.join(ROOT, "clan_bot", "race_overview.py"), encoding="utf-8").read()
assert 'row[v.tag]["pl"]' in ro
wa = open(os.path.join(ROOT, "clan_bot", "cw_week_archive.py"), encoding="utf-8").read()
assert "_early_adjusted(norm, r)" in wa

# «📢 Тегнути всіх» — по 7 тегів
from clan_bot import dm_invite  # noqa: E402

people = [(i, f"p{i}") for i in range(1, 17)]
msgs = dm_invite.tag_messages(people, "uk")
assert len(msgs) == 3 and msgs[0].count("tg://user?id=") == 7 and msgs[2].count("tg://user?id=") == 2
text, kb = dm_invite.message(people, "uk", "bot")
assert any(b.callback_data == "dmi_tag" for row in kb.keyboard for b in row)

# 🔥 справжнім емодзі
from clan_bot.week_card import fire_icon  # noqa: E402

assert fire_icon(44) is not None and fire_icon(44).size == (44, 44)
print("check_early_finish: ok")

# нове нагадування прибирає теги попереднього раунду (19.10.2026, варіант 1)
hc = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
i = hc.index("def send_cw_debtor_tag_messages(")
body = hc[i:i + 6000]
assert 'db.setdefault("cw_tag_msgs", {})' in body and "bot.delete_message(chat_id, _mid)" in body
assert body.index("bot.delete_message(chat_id, _mid)") < body.index("НАГАДУВАННЯ КВ!"), "спершу прибрати старі"
print("check_early_finish (теги): ok")
