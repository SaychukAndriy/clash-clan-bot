"""«Мій профіль»: ліга для сяйва, бої, колоди, колекція, бейджі, місце в аналітиці.

Головне, що тут стережеться:

- номер ліги з API (сім ліг) — не номер значка RoyaleAPI (стара шкала з десяти);
- сяйво бере БІЛЬШУ з поточної й минулої ліги. На початку сезону в усіх
  поточна низька (заміряно: 16 із 50 на першій), і без цього правила профіль
  світився б бронзою в кожного чемпіона;
- «мої колоди» рахують лише бої «одна колода — один результат». Дуель склеєна
  з двох-трьох колод, а 2 на 2 — не лише твоя колода; якщо вони протечуть у
  відсоток, він стане вигадкою;
- адреса бейджа, яку ми проксуємо, — лише з api-assets гри. Інакше
  `/pbadge/…` став би відкритим посередником до будь-якого сайту.

Мережева частина (значок ліги з дзеркала) без мережі чесно пропускається.
"""
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, ".")
from clan_bot import matchups, player_profile as pp  # noqa: E402

# ---------------------------------------------------------------- Ліга

def pol(n, trophies=0, rank=None):
    return {"leagueNumber": n, "trophies": trophies, "rank": rank}


def top(profile):
    row, src = pp.glow_league(profile)
    return (row["icon"], src) if row else (None, src)


# Ліг зараз сім, значки RoyaleAPI — за старою шкалою з десяти. Живий випадок
# Aristochka: поточна 3 (Master III, пляшка — саме її показує RoyaleAPI),
# минула й найкраща 7 з рейтингом (у грі — Ultimate Champion).
assert pp.league_icon_index(3) == 6
assert pp.league_icon_index(7, 2371) == 10, "Ultimate показувався шоломом старого Champion"
assert pp.league_icon_index(1) == 4
assert pp.league_icon_index(10) == 10, "старий сезон за десятьма лігами — як є"
assert pp.league_icon_index(7, 0) == 7, "сьома без рейтингу — старий Champion"
assert pp.league_icon_index(0) == 0

assert top({"currentPathOfLegendSeasonResult": pol(3),
            "lastPathOfLegendSeasonResult": pol(7, 2371)}) == (10, "last")
assert top({"currentPathOfLegendSeasonResult": pol(6),
            "lastPathOfLegendSeasonResult": pol(5)}) == (9, "current")
# Рівні — це поточний сезон: людина вже там, а не «ще з минулого».
assert top({"currentPathOfLegendSeasonResult": pol(5),
            "lastPathOfLegendSeasonResult": pol(5)}) == (8, "current")
assert top({}) == (None, "")
# Сміття з API не має ставати лігою.
assert top({"currentPathOfLegendSeasonResult": {"leagueNumber": "x"},
            "lastPathOfLegendSeasonResult": pol(42)}) == (None, "")

lp = pp.league_payload({"currentPathOfLegendSeasonResult": pol(3, 0, 9636),
                        "lastPathOfLegendSeasonResult": pol(7, 2371, 9636),
                        "bestPathOfLegendSeasonResult": pol(7, 2665, 3561)})
assert lp["icon"] == 10 and lp["name"] == "Ultimate Champion"
assert lp["glow"] == list(pp.LEAGUE_GLOW[10])
# Місце — лише в Ultimate: нижче гра віддає число з минулого сезону.
assert lp["current"] == {"n": 3, "icon": 6, "name": "Master III", "trophies": 0, "rank": None}
assert lp["last"]["rank"] == 9636
assert lp["best"]["trophies"] == 2665 and lp["best"]["icon"] == 10

assert sorted(pp.LEAGUE_GLOW) == list(range(1, 11)), "кожна ліга 1–10 мусить мати сяйво"
for pair in pp.LEAGUE_GLOW.values():
    assert len(pair) == 2 and all(re.match(r"^#[0-9a-f]{6}$", c) for c in pair), pair

# ------------------------------------------------------------- Бейджі

GOOD = "https://api-assets.clashroyale.com/playerbadges/512/X76rTx3y7z5_bSiW2pkCCHWUODnF2Zt-vbuWudwsMfY.png"
assert pp.pbadge_key(GOOD) == "X76rTx3y7z5_bSiW2pkCCHWUODnF2Zt-vbuWudwsMfY"
for bad in ("https://evil.example/playerbadges/512/X76rTx3y7z5_bSiW2pkCCHWUODnF2Zt.png",
            "https://api-assets.clashroyale.com/cards/300/X76rTx3y7z5_bSiW2pkCCHWUODnF2Zt.png",
            "https://api-assets.clashroyale.com/playerbadges/512/../../x.png",
            None, ""):
    assert pp.pbadge_key(bad) == "", bad
assert pp.pbadge_png("../../etc/passwd") is None
assert pp.league_icon_png(0) is None and pp.league_icon_png(11) is None
assert pp.league_icon_png("abc") is None

profile = {
    "tag": "#2PVYGP8R2", "name": "Ari", "trophies": 14000, "bestTrophies": 14000,
    "wins": 10, "losses": 5, "currentWinLoseStreak": -2, "role": "coLeader",
    "clan": {"tag": "#GQ9VJUCU", "name": "Family Ukraine"},
    "progress": {"seasonal-trophy-road-202609": {"arena": {"name": "Seasonal Arena I"},
                                                 "trophies": 14000, "bestTrophies": 14000}},
    "cards": [
        {"id": 1, "level": 16, "maxLevel": 16, "evolutionLevel": 1, "maxEvolutionLevel": 1,
         "iconUrls": {"medium": "m", "evolutionMedium": "e"}},
        # Лише герой: у еволюції не рахується.
        {"id": 2, "level": 8, "maxLevel": 8, "evolutionLevel": 2, "maxEvolutionLevel": 2,
         "rarity": "legendary", "iconUrls": {"medium": "m", "heroMedium": "h"}},
        {"id": 3, "level": 5, "maxLevel": 6, "rarity": "champion"},
        {"id": 4, "level": 10, "maxLevel": 14, "maxEvolutionLevel": 1,
         "iconUrls": {"medium": "m", "evolutionMedium": "e"}},
        # І еволюція, і герой; відкрита лише еволюція.
        {"id": 5, "level": 16, "maxLevel": 16, "evolutionLevel": 1, "maxEvolutionLevel": 3,
         "iconUrls": {"medium": "m", "evolutionMedium": "e", "heroMedium": "h"}},
    ],
    "currentDeck": [{"id": i, "evolutionLevel": 1 if i == 1 else 0} for i in range(1, 9)],
    "currentDeckSupportCards": [{"id": 159000001}],
    "supportCards": [{"id": 159000000, "level": 16, "maxLevel": 16}],
    "badges": [
        {"name": "Classic12Wins", "level": 3, "maxLevel": 8, "progress": 25, "target": 50,
         "iconUrls": {"large": GOOD}},
        {"name": "MasteryKnight", "level": 10, "maxLevel": 10},
        {"name": "MasteryLog", "level": 3, "maxLevel": 10},
        {"name": "Weird", "iconUrls": {"large": "https://evil.example/a.png"}},
    ],
}

b = pp.badges_payload(profile)
assert [x["name"] for x in b["list"]] == ["Classic12Wins", "Weird"]
assert b["list"][0]["icon"].startswith("/pbadge/") and b["list"][1]["icon"] == ""
assert (b["mastery"], b["mastery_max"]) == (2, 1)

# ----------------------------------------------------------- Колекція

c = pp.collection_payload(profile, catalog_cards=3)
assert c["cards"] == 5
assert c["cards_total"] == 5, "нова картка вдень: карток у людини більше, ніж у нічному каталозі"
assert pp.collection_payload(profile, 0)["cards_total"] is None
# Рівні — в ігровій шкалі: легендарка 8/8 і чемпіон 5/6 — це 16 і 15, а не 8 і 5.
assert c["levels"] == [[16, 3], [15, 1], [12, 1]], c["levels"]
# Як у грі: еволюції — картки з арт-еволюцією й відкритою сходинкою (1 і 5),
# герої — окремо. Доти героїв рахували і в еволюціях: 53 замість 41.
assert (c["evo"], c["evo_can"], c["heroes"], c["heroes_can"], c["champions"]) == (2, 3, 1, 2, 1), c
assert pp.badge_label("Classic12Wins") == "Classic 12 Wins"
assert pp.badge_label("ClanWarsVeteran") == "Clan Wars Veteran"
assert c["towers"] == [[159000000, 16]]
assert pp.catalog_card_count({"1": ["A", 3, "common", 1], "2": ["T", None, "support", 0],
                              "3": ["B", 4, "rare", 1]}) == 2

card = pp.card_payload(profile)
assert card["deck"]["ids"] == list(range(1, 9)) and card["deck"]["evo"] == [[1, 1]]
assert card["deck"]["tt"] == 159000001
assert pp.card_payload({"tag": "#X"})["deck"] is None
assert card["cl_icon"] == "", "без бейджа CollectionLevel значка немає"
assert pp.card_payload({"tag": "#X", "badges": [{"name": "CollectionLevel", "iconUrls": {"large": GOOD}}]}
                       )["cl_icon"].startswith("/pbadge/")
assert card["tag"] == "2PVYGP8R2" and card["role"] == "coleader"
assert card["road"] == {"arena": "Seasonal Arena I", "trophies": 14000, "best": 14000}
assert card["stats"]["streak"] == -2
# Після 14 000 кубки йдуть у сезонну дорогу, а `trophies` стоїть на стелі (26.09.2026).
_road = lambda t, b: {"seasonal-trophy-road-202609": {"arena": {"name": "S"}, "trophies": t, "bestTrophies": b}}
top = pp.card_payload({"tag": "#X", "trophies": 14000, "bestTrophies": 14000, "progress": _road(15000, 15100)})
assert (top["trophies"], top["best"]) == (15000, 15100), top
# Хто на сезонну ще не вийшов, має там заглушку 14000 з рекордом 0 — показуємо справжні 11500.
low = pp.card_payload({"tag": "#X", "trophies": 11500, "bestTrophies": 11517, "progress": _road(14000, 0)})
assert (low["trophies"], low["best"]) == (11500, 11517), low

# ---------------------------------------------------------------- Бої

D8 = [26000000 + i for i in range(8)]
O8 = [26000100 + i for i in range(8)]


def side(tag, cards, crowns, **kw):
    return dict({"tag": tag, "name": "N" + tag, "crowns": crowns,
                 "cards": [{"id": i, "evolutionLevel": 1 if i == cards[0] else 0} for i in cards]}, **kw)


ME = "#2PVYGP8R2"
log = [
    {"type": "riverRacePvP", "battleTime": "20260914T090056.000Z",
     "team": [side(ME, D8, 3, elixirLeaked=1.5)], "opponent": [side("#OPP1", O8, 0)]},
    {"type": "pathOfLegend", "battleTime": "20260914T080056.000Z", "leagueNumber": 3,
     "team": [side(ME, list(reversed(D8)), 1, elixirLeaked=0.5, trophyChange=30)],
     "opponent": [side("#OPP2", O8, 2)]},
    # Нічия теж бій колоди, але не перемога й не поразка.
    {"type": "PvP", "battleTime": "20260914T070056.000Z",
     "team": [side(ME, D8, 1)], "opponent": [side("#OPP3", O8, 1)]},
    # Дуель: 16 карток і підсумовані корони — у «мої колоди» не йде.
    {"type": "riverRaceDuel", "battleTime": "20260914T060056.000Z",
     "team": [side(ME, D8 + O8, 2)], "opponent": [side("#OPP4", O8 + D8, 0)]},
    # 2 на 2: я не перший у команді — колода мусить бути МОЯ, а не напарника.
    {"type": "trail", "battleTime": "20260914T050056.000Z",
     "team": [side("#MATE", O8, 1), side(ME, D8, 1)], "opponent": [side("#OPP5", O8, 0), side("#OPP6", O8, 0)]},
    {"type": "boatBattle", "battleTime": "20260914T040056.000Z",
     "team": [side(ME, D8, 0)], "opponent": [side("#OPP7", O8, 3)]},
    {"type": "somethingNew", "battleTime": "bad",
     "team": [side(ME, D8, 0)], "opponent": [side("#OPP8", O8, 0)]},
    {"type": "PvP", "team": [], "opponent": []},   # биті записи пропускаються
]
bl = pp.battles_payload(log, "2PVYGP8R2")
assert [x["kind"] for x in bl] == ["cw", "ranked", "ladder", "duel", "2v2", "boat", "other"], bl
assert [x["res"] for x in bl] == [1, -1, 0, 1, 1, -1, 0]
assert bl[0]["ts"] == 1789376456 and bl[6]["ts"] == 0
assert bl[1]["tc"] == 30 and bl[1]["league"] == 3 and bl[0]["leaked"] == 1.5
assert bl[4]["ids"] == D8, "у 2 на 2 взято колоду напарника"
assert [m["tag"] for m in bl[4]["mates"]] == ["MATE"], bl[4]["mates"]
assert [x["tag"] for x in bl[4]["opps"]] == ["OPP5", "OPP6"] and bl[4]["opps"][0]["ids"] == O8
assert bl[0]["mates"] == [] and bl[0]["opps"] == [], "1 на 1 — без списків учасників"
assert len(bl[3]["ids"]) == 16
# Бій на кубки гра тепер віддає як `trail` з режимом «Ladder»; інший `trail` 1 на 1 — івент.
_tr = pp.battles_payload([
    {"type": "trail", "gameMode": {"name": "Ladder"}, "battleTime": "20260926T162151.000Z",
     "team": [side(ME, D8, 1, trophyChange=31)], "opponent": [side("#O", O8, 0)]},
    {"type": "trail", "gameMode": {"name": "Challenge_AllCards_EventDeck_NoSet"}, "battleTime": "20260926T162151.000Z",
     "team": [side(ME, D8, 1)], "opponent": [side("#O", O8, 0)]},
], "2PVYGP8R2")
assert [x["kind"] for x in _tr] == ["ladder", "event"], _tr
assert pp.recent_decks(_tr)[1]["ids"] == D8, "вкладка «Кубки» бере колоду з кубкового бою"

md = pp.my_decks(bl)
assert len(md) == 1, md
assert (md[0]["n"], md[0]["w"], md[0]["d"]) == (3, 1, 1), md[0]
assert md[0]["kinds"] == {"cw": 1, "ranked": 1, "ladder": 1}

sm = pp.battles_summary(bl)
assert (sm["n"], sm["w"], sm["l"], sm["d"]) == (7, 3, 2, 2), sm
# Втрачений еліксир — лише з боїв 1 на 1: у 2 на 2 і дуелях він про інше.
assert sm["leaked_avg"] == 1.0, sm

# Остання колода: спершу рейтинг, потім кубки; немає режиму в журналі — None.
rd = pp.recent_decks(bl)
assert [x["kind"] for x in rd] == ["ranked", "ladder"]
assert rd[0]["ids"] == list(reversed(D8)) and rd[0]["n"] == 1 and rd[1]["ids"] == D8
assert pp.recent_decks([bl[0]])[0]["ids"] is None
# Програні на одну корону: 1:2 у рейтингу — так; човен 0:3 і нічия — ні.
assert pp.missed_wins(bl) == [1], pp.missed_wins(bl)
assert pp.missed_wins([{"res": -1, "kind": "boat", "c": [0, 1]}]) == []

g = pp.game_payload(profile, log, 3)
assert g["recent_decks"] and g["missed"] == [1]
assert g["battles"] and g["my_decks"] and g["league"]["icon"] is None
assert pp.game_payload(profile, None)["battles"] is None

# ---------------------------------------------------------- Аналітика

rows = [{"tag": "#A", "analytics": 150.0, "total_sum": 10},
        {"tag": "#2PVYGP8R2", "analytics": 170.5, "total_sum": 5},
        {"tag": "#C", "analytics": 170.5, "total_sum": 9}]
rp = pp.rating_place(rows, "2PVYGP8R2")
assert (rp["place"], rp["of"]) == (2, 3), rp
assert pp.rating_place(rows, "NOBODY") is None

# -------------------------------------------------- Проти колод особисто

catalog = {"26000021": ["Hog Rider", 4, "rare", 1], "26000003": ["Giant", 5, "rare", 1],
           "26000000": ["Knight", 3, "common", 1]}
hog = [26000021, 1, 2, 3, 4, 5, 6, 7]
giant = [26000003, 1, 2, 3, 4, 5, 6, 7]
rec = {"decks": [D8, hog, giant], "b": {
    "1": [1, "2PVYGP8R2", 0, 1, 1],
    "2": [2, "2PVYGP8R2", 0, 1, 0],
    "3": [3, "2PVYGP8R2", 0, 1, 1],
    "4": [4, "2PVYGP8R2", 0, 2, 1],     # Гігант лише раз — нижче межі
    "5": [5, "OTHER", 0, 1, 0],         # чужий бій не рахується
}}
ps = matchups.personal(rec, catalog, "#2PVYGP8R2")
assert (ps["battles"], ps["wins"]) == (4, 3), ps
assert [(a["card"], a["n"], a["w"]) for a in ps["arch"]] == [(26000021, 3, 2)], ps["arch"]
assert ps["other"] == {"n": 1, "w": 1} and ps["min_arch"] == matchups.MIN_PERSONAL_BATTLES

# ------------------------------------------------ Значок ліги з дзеркала

work = Path(tempfile.mkdtemp())
pp.LEAGUE_CACHE = work
try:
    data = pp.league_icon_png(6)
    if data is None:
        print("профіль: значок ліги пропущено, дзеркало недоступне")
    else:
        assert data.startswith(pp.PNG_MAGIC) and len(data) < 60000, len(data)
        assert (work / "league6.png").exists(), "значок не ліг у кеш"
        assert pp.league_icon_png(6) == data
finally:
    shutil.rmtree(work, ignore_errors=True)

# ---------------------------------------------- Картинка «Поділитися»

from clan_bot import profile_card  # noqa: E402

assert profile_card.clean_text("Aristochka ❤️") == "Aristochka", "емодзі DejaVu не має — квадратик"
assert profile_card.clean_text("Сігтюр · Ї") == "Сігтюр · Ї"
try:
    import PIL  # noqa: F401
except ImportError:
    print("профіль: картинку пропущено, немає Pillow")
else:
    png = profile_card.render(pp.game_payload(profile, log, 3), "uk", None, None, None, "@bot")
    assert png.startswith(pp.PNG_MAGIC) and len(png) > 5000

print("профіль: усе гаразд")
