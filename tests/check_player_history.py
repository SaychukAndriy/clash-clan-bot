"""Історія гравців: щоденний знімок, активність із різниць, частки «вищий, ніж у X%».

Що стережеться:

- активність — це різниця лічильників за життя акаунта між сусідніми
  знімками. Пропущені дні не розмазуються (невідомо, коли грали), а
  лічильник, що зменшився, не дає «мінус боїв»;
- місяць показує, скільки днів у ньому спостерігали: перший місяць історії
  неповний, і без цього числа 40 боїв за три дні читались би як лінивий місяць;
- частки не рахуються на жмені гравців (менше 10) — «вищий, ніж у 100%» із
  трьох людей нічого не каже;
- тег іде в ім'я файла — лише символи тегу.
"""
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {"AAA": {"tag": "AAA"}},
           "players": {"PQ1": {"in_clan": True, "clan_tag": "AAA"},
                       "PQ2": {"in_clan": True, "clan_tag": "AAA"},
                       "OUT": {"in_clan": False, "clan_tag": "AAA"},
                       "ALIEN": {"in_clan": True, "clan_tag": "ZZZ"}}},
          open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot import archive_store, player_history as ph  # noqa: E402
from clan_bot.templates_db import set_read_only  # noqa: E402

assert archive_store.PLAYER_HISTORY_DIR.startswith(work)


def prof(tr, w, l, bc, cl=2000, pol=(3, 0)):
    return {"tag": "#PQ1", "trophies": tr, "bestTrophies": tr, "wins": w, "losses": l,
            "battleCount": bc, "threeCrownWins": 1, "collectionLevel": cl,
            "totalDonations": 5, "warDayWins": 2,
            "currentPathOfLegendSeasonResult": {"leagueNumber": pol[0], "trophies": pol[1]}}


# ------------------------------------------------------------- Знімок

row = ph.snapshot_row(prof(100, 10, 5, 20), "2026-09-14")
assert len(row) == len(ph.FIELDS) and row[0] == "2026-09-14" and row[ph.FIELDS.index("bc")] == 20
assert ph.snapshot_row({}, "2026-09-14") is None

rec = ph.merge({}, row)
rec = ph.merge(rec, ph.snapshot_row(prof(110, 12, 5, 23), "2026-09-14"))
assert len(rec["days"]) == 1 and rec["days"][0][1] == 110, "той самий день — заміна, а не дубль"
rec = ph.merge(rec, ph.snapshot_row(prof(90, 11, 5, 21), "2026-09-13"))
assert [r[0] for r in rec["days"]] == ["2026-09-13", "2026-09-14"] and rec["first"] == "2026-09-13"
assert len(ph.merge({"days": [[f"2026-01-{i:02d}"] + [0] * 11 for i in range(1, 30)]},
                    None, keep_days=5)["days"]) == 5

# --------------------------------------------------------- Активність

days = [ph.snapshot_row(p, d) for d, p in [
    ("2026-08-30", prof(100, 10, 5, 20)),
    ("2026-08-31", prof(100, 14, 7, 26)),     # +6 боїв, +4 перемоги
    ("2026-09-01", prof(100, 15, 7, 27)),     # +1
    ("2026-09-04", prof(100, 25, 12, 42)),    # +15 за три дні
    ("2026-09-05", prof(100, 1, 1, 2)),       # лічильник упав — пропуск
    ("2026-09-06", prof(100, 2, 1, 3)),       # +1
]]
da = ph.daily_activity(days)
assert [x[0] for x in da] == ["2026-08-31", "2026-09-01", "2026-09-04", "2026-09-06"], da
assert da[0] == ["2026-08-31", 6, 4, 1] and da[2] == ["2026-09-04", 15, 10, 3]

mo = ph.monthly_activity(days)
assert mo == [["2026-08", 6, 4, 1], ["2026-09", 17, 12, 5]], mo

# Форма: % перемог за період; даних менше за половину періоду — None.
assert ph.form(days, 7) == [23, 16, 6], ph.form(days, 7)
assert ph.form(days[:2], 30) is None
fs = ph.form_series(days)
assert fs[0] == ["2026-08-31", 67] and fs[-1][0] == "2026-09-06"

hp = ph.history_payload({"days": days})
assert hp["form7"] == [23, 16, 6] and hp["form30"] is None
assert hp["points"] == 6 and hp["first"] == "2026-08-30" and len(hp["series"]) == 6
assert hp["series"][-1] == ["2026-09-06", 100, 2000, 3, 0]
assert ph.history_payload({}) == {"first": None, "points": 0}

# ------------------------------------------------------------ Частки

week = [ph.snapshot_row(prof(100, 10, 5, 100 + i * 10), f"2026-09-{d:02d}")
        for i, d in enumerate(range(1, 9))]
assert ph.last_week_battles(week) == 70
assert ph.last_week_battles(week[:3]) is None, "два дні — ще не тиждень"

assert ph.share_below(list(range(10)), 5) == 50
assert ph.share_below([1, 2, 3], 2) is None, "на трьох гравцях частка — порожній звук"
assert ph.share_below(list(range(10)), None) is None

recs = [{"days": [ph.snapshot_row(prof(100 * i, 60 + i, 40, 200, cl=1000 + i), "2026-09-14")]}
        for i in range(20)]
idx = ph.build_index(recs)
assert idx["players"] == 20 and len(idx["cl"]) == 20 and idx["cl"] == sorted(idx["cl"])
rk = ph.ranks_payload(idx, recs[15])
assert rk["cl"] == 75 and rk["tr"] == 75, rk
assert rk["week"] is None and rk["week_battles"] is None
assert ph.ranks_payload({}, recs[0]) is None

# ------------------------------------------------------------- Файли

assert archive_store._history_path("../../etc") == ""
assert archive_store._history_path("#pq1").endswith("PQ1.json")
assert archive_store.save_player_history("PQ1", ph.merge({}, row))
assert archive_store.player_history_for("PQ1")["days"][0][0] == "2026-09-14"
assert not archive_store.save_player_history("PQ1", {"days": []}), "порожнє не затирає"
assert archive_store.save_player_ranks(idx) and archive_store.player_ranks()["players"] == 20

set_read_only(True)
assert not archive_store.save_player_history("PQ2", ph.merge({}, row)), "застосунок не пише"
set_read_only(False)

# Хто береться в прохід: лише склад наших кланів.
assert ph._our_player_tags() == ["PQ1", "PQ2"], ph._our_player_tags()

# Прохід: хто вже знятий сьогодні — не питаємо гру вдруге.
import clan_bot.clan_api as ca  # noqa: E402

asked = []
ca.player_api_request = lambda tag: asked.append(tag) or dict(prof(1, 1, 1, 1), tag="#" + tag)
ph.PAUSE_SEC = 0
today = ph.today_utc()
archive_store.save_player_history("PQ1", ph.merge({}, ph.snapshot_row(prof(1, 1, 1, 1), today)))
done, skipped, failed = ph.refresh_clans()
assert (done, skipped, failed) == (1, 1, 0) and asked == ["PQ2"], (done, skipped, failed, asked)

print("історія гравців: знімки, активність по днях і місяцях, частки, файли")
