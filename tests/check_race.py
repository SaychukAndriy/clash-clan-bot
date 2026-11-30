"""Зріз гонки: числа по суперниках і стабільність групи.

API прив'язаний до IP сервера, тож підставляємо відповіді. Перевіряємо не факт
виклику, а арифметику: саме вона відповідає на питання «кого можна обігнати».
"""
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {"AAA": {"tag": "AAA", "name": "Наш", "timezone": "Europe/Kyiv"}}},
          open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot import race_overview as R  # noqa: E402


def clan(tag, name, players, trophies=1000):
    return {
        "tag": "#" + tag, "name": name, "clanScore": trophies,
        "participants": [
            {"tag": f"#{tag}P{i}", "name": f"{tag}{i}", "fame": f, "decksUsed": d}
            for i, (f, d) in enumerate(players)
        ],
    }


# День 2 з 4. У кожного клану по 10 гравців — щоб використання було зіставним.
# Наш: усі відіграли по 8 колод, по 170 слави за колоду.
ours = clan("AAA", "Наш", [(1360, 8)] * 10)
# Сильний і старанний: 200 за колоду, теж усі 8.
strong = clan("BBB", "Сильний", [(1600, 8)] * 10)
# Грає добре, але недограє: 210 за колоду, лише 4 колоди.
lazy = clan("CCC", "Недограє", [(840, 4)] * 10)
# Бере кількістю: 130 за колоду, усі 8.
grind = clan("DDD", "Кількістю", [(1040, 8)] * 10)
# Пасивний.
weak = clan("EEE", "Пасивний", [(520, 4)] * 5 + [(0, 0)] * 5)

RACE = {"seasonId": 135, "sectionIndex": 2, "clans": [ours, strong, lazy, grind, weak]}

LOG_STABLE = {"items": [
    {"seasonId": 135, "sectionIndex": i,
     "standings": [{"rank": 2, "trophyChange": 10, "clan": ours},
                   {"rank": 1, "trophyChange": 25, "clan": strong},
                   {"rank": 3, "trophyChange": 0, "clan": lazy},
                   {"rank": 4, "trophyChange": -5, "clan": grind},
                   {"rank": 5, "trophyChange": -10, "clan": weak}]}
    for i in (0, 1)
]}


def fake_api(endpoint, **kw):
    if endpoint == "currentriverrace":
        return RACE
    if endpoint == "riverracelog":
        return LOG_STABLE
    return None


R.api_request = fake_api
R._battle_day = lambda race, clan_tag: 2

d = R.race_overview("AAA")
assert d, "зріз не побудувався"
by = {c["name"]: c for c in d["clans"]}
assert set(by) == {"Наш", "Сильний", "Недограє", "Кількістю", "Пасивний"}

# --- Сортування за славою, місце нашого -----------------------------------
assert [c["name"] for c in d["clans"]][:2] == ["Сильний", "Наш"], [c["name"] for c in d["clans"]]
assert by["Наш"]["place"] == 2 and by["Наш"]["is_us"] is True

# --- Слава на колоду: те, за чим видно, хто справді грає краще -------------
assert by["Наш"]["fame_per_deck"] == 170.0, by["Наш"]
assert by["Сильний"]["fame_per_deck"] == 200.0
assert by["Недограє"]["fame_per_deck"] == 210.0
assert by["Кількістю"]["fame_per_deck"] == 130.0

# --- Використання: від ТИХ, ХТО ГРАВ ---------------------------------------
# Доти знаменником була довжина списку учасників — і це виявилось не складом
# клану: `participants` тримає ВСІХ, хто побував у клані за тиждень. На живій
# гонці 05.09.2026: Family Ukraine — 113 учасників при 48 членах і 53 гравцях,
# Siła i Honor 2 — 221. Клан, який відіграв усе, показував 30–50%.
#
# День 2 -> на кожного, хто грав, можливо 4 * 2 = 8 колод.
assert by["Наш"]["usage_pct"] == 100, by["Наш"]["usage_pct"]      # 80 / (10*8)
assert by["Недограє"]["usage_pct"] == 50, by["Недограє"]["usage_pct"]  # 40 / (10*8)
# Половина складу не грала взагалі — але ті, хто грав, відіграли рівно половину
# своїх колод. Доти виходило 25%, тобто вдвічі гірше за правду.
assert by["Пасивний"]["usage_pct"] == 50, by["Пасивний"]["usage_pct"]  # 20 / (5*8)
assert by["Пасивний"]["played"] == 5 and by["Пасивний"]["roster"] == 10

# Скільки людей клан підняв — окреме число, і воно поруч: 5 із 10.
assert by["Наш"]["played"] == 10

# Найважливіше: роздутий список учасників більше не занижує відсоток. Той самий
# клан із двома сотнями «привидів», які ніколи не грали, мусить дати те саме.
ghosts = clan("FFF", "З привидами", [(1360, 8)] * 10 + [(0, 0)] * 190)
race2 = dict(RACE, clans=[ours, strong, lazy, grind, ghosts])
R.api_request = lambda endpoint, **kw: race2 if endpoint == "currentriverrace" else None
g = {c["name"]: c for c in R.race_overview("AAA")["clans"]}["З привидами"]
assert g["roster"] == 200 and g["played"] == 10, (g["roster"], g["played"])
assert g["usage_pct"] == 100, ("привиди занижують використання", g["usage_pct"])
R.api_request = fake_api

# --- Головне, заради чого все: два кути графіка розрізняються --------------
# «Недограє» грає КРАЩЕ за нас, але відіграв удвічі менше — його обганяємо
# просто колодами. «Сильний» грає краще й відіграв усе — його колодами не взяти.
assert by["Недограє"]["fame_per_deck"] > by["Наш"]["fame_per_deck"]
assert by["Недограє"]["fame"] < by["Наш"]["fame"]
assert by["Сильний"]["fame_per_deck"] > by["Наш"]["fame_per_deck"]
assert by["Сильний"]["usage_pct"] == by["Наш"]["usage_pct"]

# --- Тижні сезону ----------------------------------------------------------
assert [w["section"] for w in d["season"]] == [0, 1]
assert all(w["rank"] == 2 for w in d["season"])
assert sum(w["trophy_change"] for w in d["season"]) == 20

# --- Стабільність групи ----------------------------------------------------
assert d["group"]["stable"] is True and d["group"]["size"] == 5

# --- Та сама перевірка, коли групу перескладають ---------------------------
other = clan("ZZZ", "Чужий", [(100, 1)])
LOG_MIXED = {"items": [
    {"seasonId": 135, "sectionIndex": 0,
     "standings": [{"rank": 1, "clan": ours}, {"rank": 2, "clan": strong}]},
    {"seasonId": 135, "sectionIndex": 1,
     "standings": [{"rank": 1, "clan": ours}, {"rank": 2, "clan": other}]},
]}
R.api_request = lambda endpoint, **kw: RACE if endpoint == "currentriverrace" else LOG_MIXED
d2 = R.race_overview("AAA")
assert d2["group"]["stable"] is False, d2["group"]
assert d2["group"]["avg_overlap"] == 1.0, d2["group"]

# --- Минулий тиждень: ті самі числа, але вже завершені ---------------------
# Дивитись назад потрібно для розбору, і рахуватись воно має тим самим кодом.
R.api_request = fake_api
past = R.race_overview("AAA", section=1)
assert past and past["is_past"] is True and past["day"] == 4, past
assert past["our_rank"] == 2, past["our_rank"]
pby = {c["name"]: c for c in past["clans"]}
# Завершений тиждень — усі чотири дні позаду, тож знаменник більший за поточний.
assert pby["Наш"]["usage_pct"] == 50, pby["Наш"]["usage_pct"]   # 80 із 160
assert pby["Наш"]["fame_per_deck"] == 170.0, "якість від тривалості не залежить"
assert pby["Сильний"]["place"] == 1 and pby["Наш"]["place"] == 2

# Перемикач тижнів має що показати.
assert [w["section"] for w in past["weeks"]] == [0, 1], past["weeks"]

# Тижня, якого немає, не вигадуємо.
assert R.race_overview("AAA", section=99) is None

# --- Дні: приріст рахується відніманням сусідніх знімків -------------------
# Офіційний API днів не має, тож бот пише їх сам. Перевіряємо саме віднімання.
from clan_bot.templates_db import db as _db  # noqa: E402

R.api_request = fake_api
R.record_day_snapshot("AAA", {"seasonId": 135, "sectionIndex": 2,
    "clans": [clan("AAA", "Наш", [(500, 4)] * 10), clan("BBB", "Сильний", [(600, 4)] * 10)]}, 1)
R.record_day_snapshot("AAA", {"seasonId": 135, "sectionIndex": 2,
    "clans": [clan("AAA", "Наш", [(1360, 8)] * 10), clan("BBB", "Сильний", [(1600, 8)] * 10)]}, 2)

days = R._days_breakdown("AAA", "135_2")
assert [x["day"] for x in days] == [1, 2], days
d1 = {c["name"]: c for c in days[0]["clans"]}
d2 = {c["name"]: c for c in days[1]["clans"]}
# Перший день — саме накопичене, бо попереднього немає.
assert d1["Наш"]["fame"] == 5000 and d1["Наш"]["decks"] == 40
# Другий — приріст, а не сума: 13600-5000 і 80-40.
assert d2["Наш"]["fame"] == 8600, d2["Наш"]
assert d2["Наш"]["decks"] == 40, d2["Наш"]
assert d2["Наш"]["fame_per_deck"] == 215.0, d2["Наш"]
assert d2["Наш"]["is_us"] is True and d2["Сильний"]["is_us"] is False
# Сортування за славою дня.
assert days[1]["clans"][0]["name"] == "Сильний"

# Використання за день рахується від 4 колод на людину, а не від 16 за тиждень.
assert d2["Наш"]["roster"] == 10, d2["Наш"]
assert d2["Наш"]["usage_pct"] == 100, d2["Наш"]["usage_pct"]   # 40 із 10*4
assert d1["Наш"]["usage_pct"] == 100, d1["Наш"]["usage_pct"]

# Інша гонка — чужі дні не підмішуються.
assert R._days_breakdown("AAA", "135_3") == []
# Сезон то є, то нема (гра не завжди віддає seasonId) — той самий тиждень не стирається.
R.record_day_snapshot("AAA", {"sectionIndex": 2,
    "clans": [clan("AAA", "Наш", [(2000, 12)] * 10), clan("BBB", "Сильний", [(2400, 12)] * 10)]}, 3)
assert [x["day"] for x in R._days_breakdown("AAA", "135_2")] == [1, 2, 3], "дні стерлись через сезон"
assert _db["race_days"]["AAA"]["race_key"] == "135_2", "відомий сезон не міняємо на unk"
# Тренувальні дні не пишемо: там слава нульова.
R.record_day_snapshot("AAA", {"seasonId": 135, "sectionIndex": 2, "periodType": "training",
    "clans": [clan("AAA", "Наш", [(0, 0)] * 10)]}, 4)
assert "4" not in _db["race_days"]["AAA"]["days"]

# Новий тиждень: поточний — з нуля, завершений — в архіві (archive/race_days), а не в нікуди.
R.record_day_snapshot("AAA", {"seasonId": 135, "sectionIndex": 3,
    "clans": [clan("AAA", "Наш", [(100, 1)] * 10)]}, 1)
assert len(R._days_breakdown("AAA", "135_3")) == 1
assert len(R._days_breakdown("AAA", "unk_3")) == 1, "вкладка без сезону бачить поточний тиждень"
assert [x["day"] for x in R._days_breakdown("AAA", "135_2")] == [1, 2, 3], "завершений тиждень не заархівовано"
from clan_bot import archive_store as _arch  # noqa: E402

assert [w["race_key"] for w in _arch.race_days_weeks("AAA")] == ["135_2"]
# Лог гри знає сезон, а тиждень ішов під «unk_N» — той самий тиждень знаходиться за секцією.
_w = _arch.race_days_weeks("AAA")[0]
_arch.save_race_days_week("BBB", dict(_w, race_key="unk_2", archived_ts=10 * 86400))
assert len(R._days_breakdown("BBB", "136_2", ended_ts=10 * 86400 + 3600)) == 3
assert R._days_breakdown("BBB", "136_2", ended_ts=40 * 86400) == [], "чужий сезон тієї ж секції"
assert R._days_breakdown("BBB", "136_1") == []
# Рядок для звіту «минулий тиждень»: слава по днях і середнє.
line = R.days_summary_line("AAA", "135_2")
assert "Д1 5 000" in line and "Д2 8 600" in line and "Д3 6 400" in line and "Д4 —" in line, line
assert "Середнє за день: <b>6 667</b>" in line and "слава на колоду: <b>167</b>" in line, line
assert "D1 5 000" in R.days_summary_line("AAA", "135_2", lang="en")
assert R.days_summary_line("AAA", "999_9") is None
assert R._log_ended_ts({"createdDate": "20260915T094612.000Z"}) == 1789465572
assert R._log_ended_ts({}) is None

# Сміття не пишемо.
before = len((_db.get("race_days") or {}).get("AAA", {}).get("days", {}))
R.record_day_snapshot("AAA", {"seasonId": 135, "sectionIndex": 3, "clans": []}, 9)
R.record_day_snapshot("AAA", None, 1)
assert len((_db.get("race_days") or {}).get("AAA", {}).get("days", {})) == before

# --- API мовчить -----------------------------------------------------------
R.api_request = lambda endpoint, **kw: None
assert R.race_overview("AAA") is None
assert R.race_overview("") is None

print("зріз гонки: усі перевірки пройдено")
