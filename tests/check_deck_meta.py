"""Збирач КВ-колод рахує саме те, що бачить у журналі боїв.

Перевіряємо не «працює», а межі, на яких воно вже помилялось або могло б:

- **дуель** склеєна в один запис — 16 карток це дві колоди, 24 три, а корони
  підсумовані за весь матч, тож винрейту по окремій колоді там немає;
- **той самий бій** лежить у журналах обох гравців: без дедуплікації популярні
  колоди подвоюються;
- **нічия** 0:0 не поразка нікому;
- **лодка** — інша гра, 12 карток, у меті колод їй місця немає;
- **еволюції архетипу** беруться найчастішою ТОЧНОЮ комбінацією. Поріг по
  окремих картках, який тут стояв спершу, зліплював еволюції різних гравців в
  одну комбінацію — і виходили колоди з трьома-чотирма еволюціями, яких у грі
  не буває. Правило слотів (ево ≤2, герой+чемпіон ≤2, разом ≤3) перевірено на
  34 352 справжніх колодах: нуль порушень;
- **Mirror** не має ціни в еліксирі ЗОВСІМ — арифметика навпростець на ній падає.

Модуль виконуємо з тексту зі стабом логера: імпорт пакета потягнув би telebot,
якого локально немає.
"""

import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_module(relpath, extra=None):
    src = io.open(os.path.join(ROOT, relpath), encoding="utf-8").read()
    src = "\n".join(l for l in src.split("\n")
                    if not l.startswith("from .logging_config"))
    ns = {"module_logger": lambda *a, **k: _Logger(), "__name__": "m",
          "__file__": os.path.join(ROOT, relpath)}
    ns.update(extra or {})
    exec(compile(src, relpath, "exec"), ns)          # noqa: S102
    return ns


class _Logger:
    def __getattr__(self, _):
        return lambda *a, **k: None


M = load_module("clan_bot/deck_meta.py")
C = load_module("clan_bot/card_catalog.py")

KNIGHT, ARCHERS, GIANT, ZAP = 26000000, 26000001, 26000002, 28000000
MUSK, HOG, VALK, ROCKET = 26000003, 26000004, 26000005, 28000001
SPARK, MINER, GOB, ARROW = 26000006, 26000007, 26000008, 28000002
MIRROR, CHAMP = 28000006, 26000099
CHAMPS = {CHAMP}

CATALOG = {i: {"elixirCost": 3} for i in
           (KNIGHT, ARCHERS, GIANT, ZAP, MUSK, HOG, VALK, ROCKET,
            SPARK, MINER, GOB, ARROW, CHAMP)}
CATALOG[MIRROR] = {"elixirCost": None}       # як у справжньому /cards


def card(cid, evo=0):
    c = {"id": cid, "name": str(cid), "level": 15}
    if evo:
        c["evolutionLevel"] = evo
    return c


DECK_A = [KNIGHT, ARCHERS, GIANT, ZAP, MUSK, HOG, VALK, ROCKET]
DECK_B = [SPARK, MINER, GOB, ARROW, KNIGHT, ARCHERS, GIANT, ZAP]


def cards_of(ids, evos=None):
    evos = evos or {}
    return [card(i, evos.get(i, 0)) for i in ids]


def battle(btype, tteam, topp, crowns=(1, 0), t="20260905T101010.000Z",
           ttag="#AAA", otag="#BBB"):
    return {"type": btype, "battleTime": t,
            "team": [{"tag": ttag, "crowns": crowns[0], "cards": tteam}],
            "opponent": [{"tag": otag, "crowns": crowns[1], "cards": topp}]}


# --- 1. Бій 1v1: обидві сторони, результат по коронах ------------------------
agg = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG)
assert agg.add_battle(battle("riverRacePvP", cards_of(DECK_A), cards_of(DECK_B)))
ka, kb = tuple(sorted(DECK_A)), tuple(sorted(DECK_B))
assert agg.uses[ka] == 1 and agg.uses[kb] == 1
assert agg.wins.get(ka) == 1 and agg.wins.get(kb, 0) == 0
assert agg.decided[ka] == 1 and agg.decided[kb] == 1, "поразка теж має бути в знаменнику"

# --- 2. Той самий бій із журналу суперника не рахується вдруге ---------------
same = battle("riverRacePvP", cards_of(DECK_B), cards_of(DECK_A),
              crowns=(0, 1), ttag="#BBB", otag="#AAA")
assert agg.add_battle(same) is False, "дубль бою мусить відсіятись"
assert agg.uses[ka] == 1, "після дубля використання подвоїлось"

# --- 3. Нічия 0:0 — не поразка нікому ---------------------------------------
agg2 = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG)
agg2.add_battle(battle("riverRacePvP", cards_of(DECK_A), cards_of(DECK_B),
                       crowns=(0, 0), t="20260905T111111.000Z"))
assert agg2.uses[ka] == 1, "нічия все одно показ колоди"
assert agg2.decided.get(ka, 0) == 0, "нічия не має потрапляти у винрейт"
assert agg2.draws == 1

# --- 4. Дуель: 16 карток це дві колоди, 24 три, винрейту немає ---------------
duel16 = battle("riverRaceDuelColosseum",
                cards_of(DECK_A) + cards_of(DECK_B),
                cards_of(DECK_A) + cards_of(DECK_B),
                crowns=(4, 2), t="20260905T121212.000Z")
agg3 = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG)
agg3.add_battle(duel16)
assert agg3.uses[ka] == 2 and agg3.uses[kb] == 2, "обидва боки по дві колоди"
assert agg3.decided == {}, "корони дуелі підсумовані — результату по колоді немає"
assert len(M["split_decks"]("riverRaceDuel", cards_of(DECK_A * 3))) == 3
assert M["split_decks"]("riverRaceDuel", cards_of(DECK_A)[:5]) == [], "5 карток — сміття"
assert M["split_decks"]("riverRacePvP", cards_of(DECK_A) * 2) == [], "1v1 має рівно 8"

# --- 5. Лодка не рахується взагалі ------------------------------------------
agg4 = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG)
assert agg4.add_battle(battle("boatBattle", cards_of(DECK_A + DECK_A[:4]),
                              cards_of(DECK_B))) is False
assert agg4.uses == {}, "лодка потрапила в мету колод"

# --- 6. Спец-слоти: рахунок і правило гри -----------------------------------
sc = M["slot_counts"](cards_of(DECK_A, {KNIGHT: 1, GIANT: 1, HOG: 2}), CHAMPS)
assert sc == (2, 1, 0), sc
assert M["slots_legal"]((2, 1, 0)) and M["slots_full"]((2, 1, 0))
assert M["slots_legal"]((2, 0, 1)) and M["slots_legal"]((1, 1, 1))
assert not M["slots_legal"]((3, 1, 0)), "трьох еволюцій у грі не буває"
assert not M["slots_legal"]((1, 1, 2)), "двох чемпіонів разом із героєм не буває"
assert not M["slots_full"]((2, 0, 0)), "два слоти — ще не повна колода"
champ_deck = [CHAMP] + DECK_A[1:]
assert M["slot_counts"](cards_of(champ_deck, {ARCHERS: 1, GIANT: 2}), CHAMPS) == (1, 1, 1)

# незаконна комбінація мусить лишити слід, а не пройти тихо
agg5 = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG)
agg5.add_deck(cards_of(DECK_A, {KNIGHT: 1, GIANT: 1, HOG: 1}), None)
assert agg5.illegal == 1, "три еволюції мали б порахуватись як порушення"

# --- 7. Еволюції архетипу: найчастіша ТОЧНА комбінація, а не об'єднання ------
# Один гравець грає з еволюцією Knight, другий тією ж вісімкою з еволюцією Giant.
# Поріг по картках дав би {Knight, Giant} — колоду з трьома слотами еволюцій.
agg6 = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG)
for n in range(3):
    agg6.add_deck(cards_of(DECK_A, {KNIGHT: 1, HOG: 2}), None)
agg6.add_deck(cards_of(DECK_A, {GIANT: 1, HOG: 2}), None)
lo = agg6.modal_loadout(ka)
assert lo == tuple(sorted([(KNIGHT, 1), (HOG, 2)])), lo
assert all(l for _, l in lo)
snap = agg6.snapshot()
assert snap["arch"][0]["sl"] == [1, 1, 0], snap["arch"][0]["sl"]
assert M["slots_legal"](tuple(snap["arch"][0]["sl"]))

# --- 8. Архетипи: збіг шести карток із восьми --------------------------------
near = DECK_A[:6] + [SPARK, MINER]        # шість спільних з DECK_A
far = DECK_A[:5] + [SPARK, MINER, GOB]    # п'ять спільних
agg7 = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG)
for _ in range(5):
    agg7.add_deck(cards_of(DECK_A), None)
agg7.add_deck(cards_of(near), None)
agg7.add_deck(cards_of(far), None)
centers, groups = agg7.archetypes()
assert len(centers) == 2, f"очікували дві групи, вийшло {len(centers)}"
assert groups[centers[0]]["uses"] == 6, "колода з шістьма спільними мала злитись"
assert groups[centers[0]]["variants"] == 2

# --- 9. Mirror не має ціни — середній еліксир не падає й не бреше ------------
assert M["avg_elixir"]([KNIGHT, ARCHERS], CATALOG) == 3.0
assert M["avg_elixir"]([KNIGHT, MIRROR], CATALOG) == 3.0, "Mirror мав виключитись"
assert M["avg_elixir"]([MIRROR], CATALOG) == 0.0
assert M["avg_elixir"]([KNIGHT, 999999], CATALOG) == 3.0, "невідома картка не має валити"

# --- 10. Колоди гравця: чотири різні, 32 картки без перетину -----------------
agg8 = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG)
four = [
    [KNIGHT, ARCHERS, GIANT, ZAP, MUSK, HOG, VALK, ROCKET],
    [SPARK, MINER, GOB, ARROW, CHAMP, MIRROR, 26000010, 26000011],
    [26000012, 26000013, 26000014, 26000015, 26000016, 26000017, 26000018, 26000019],
    [26000020, 26000021, 26000022, 26000023, 26000024, 26000025, 26000026, 26000027],
]
for d in four:
    agg8.add_deck(cards_of(d), None, "#ME")
own = agg8.own_decks()
assert len(own["ME"]) == 4, own
assert len({c for d in own["ME"] for c in d["ids"]}) == 32, \
    "чотири КВ-колоди не мають ділити жодної картки"

# Колода СУПЕРНИКА теж має власника, тож без фільтра у «своїх» опиняється
# півсотні чужих людей на кожного свого: перший прогін показав 408 гравців у
# клані, де їх 49. Для мети це байдуже, для вкладки «Наші» — ні.
agg9 = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG)
agg9.add_battle(battle("riverRacePvP", cards_of(DECK_A), cards_of(DECK_B),
                       ttag="#ME", otag="#STRANGER"))
assert set(agg9.own_decks()) == {"ME", "STRANGER"}, "без фільтра має бути обидва"
assert set(agg9.own_decks(only=["#ME"])) == {"ME"}, "фільтр складу не спрацював"
assert set(agg9.own_decks(only=[])) == set(), "порожній склад — порожній результат"
# «Наші» показують 4 останні колоди (20.10.2026): у кожної — час останнього бою гравця нею
agg9.add_battle(battle("riverRacePvP", cards_of(DECK_A), cards_of(DECK_B), t="20260906T101010.000Z",
                       ttag="#ME", otag="#X2"))
last = agg9.own_decks(only=["#ME"])["ME"][0]["last"]
assert last == 1788689410, last

# --- 11. Знімок: порожній не має вдавати результат ---------------------------
empty = M["Aggregator"](champion_ids=CHAMPS, catalog=CATALOG).snapshot()
assert empty["arch"] == [] and empty["obs"] == 0 and empty["full_share"] == 0.0

# --- 12. Каталог карток і відбиток -------------------------------------------
PAYLOAD = {"items": [
    {"id": KNIGHT, "name": "Knight", "elixirCost": 3, "rarity": "common",
     "maxEvolutionLevel": 3,
     "iconUrls": {"medium": "u/k.png", "evolutionMedium": "u/k1.png",
                  "heroMedium": "u/k2.png"}},
    {"id": MIRROR, "name": "Mirror", "rarity": "epic",
     "iconUrls": {"medium": "u/m.png"}},
    {"id": CHAMP, "name": "Archer Queen", "elixirCost": 5, "rarity": "champion",
     "iconUrls": {"medium": "u/c.png"}},
], "supportItems": [
    {"id": 159000000, "name": "Tower Princess", "iconUrls": {"medium": "u/t.png"}},
]}
cat = C["catalog_map"](PAYLOAD)
assert cat[KNIGHT]["elixirCost"] == 3
assert cat[MIRROR]["elixirCost"] is None, "нуль тут виглядав би як безкоштовна картка"
assert C["champion_ids"](PAYLOAD) == {CHAMP}
assert [s["name"] for s in C["support_items"](PAYLOAD)] == ["Tower Princess"]

tiles = dict(C["tile_list"](PAYLOAD))
assert tiles[f"{KNIGHT}:0"] == "u/k.png"
assert tiles[f"{KNIGHT}:1"] == "u/k1.png", "еволюція — це evolutionMedium"
assert tiles[f"{KNIGHT}:2"] == "u/k2.png", "герой — це heroMedium"
assert f"{MIRROR}:1" not in tiles, "у Mirror еволюційного арту немає"
assert tiles["159000000:0"] == "u/t.png"

fp1 = C["fingerprint"](PAYLOAD)
same_count = {"items": [dict(PAYLOAD["items"][0], iconUrls={
    "medium": "u/k.png", "evolutionMedium": "u/k1.png", "heroMedium": "u/CHANGED.png"})]
    + PAYLOAD["items"][1:], "supportItems": PAYLOAD["supportItems"]}
assert C["fingerprint"](same_count) != fp1, \
    "кількість карток та сама, адреса інша — відбиток мусить змінитись"
assert C["fingerprint"](PAYLOAD) == fp1, "відбиток має бути стабільним"

# --- 13. Спрайт переживає биту адресу (Elite Barbarians віддає 404) ----------
try:
    from PIL import Image                                   # noqa: F401
    have_pil = True
except Exception:                                           # noqa: BLE001
    have_pil = False

if have_pil:
    import tempfile
    from PIL import Image as _I

    def _png(color):
        buf = io.BytesIO()
        _I.new("RGBA", (300, 360), color).save(buf, "PNG")
        return buf.getvalue()

    def fetch(url):
        if url == "u/k1.png":
            return None            # саме так поводиться 404 на еволюційному арті
        if url == "u/c.png":
            return b"<html>404</html>"   # не картинка, а сторінка помилки
        return _png((10, 20, 30, 255))

    work = tempfile.mkdtemp()
    info = C["build_sprite"](PAYLOAD, fetch, directory=work)
    assert info, "одна бита адреса не має валити весь спрайт"
    # Бита офіційна адреса — привід піти на дзеркало, а не лишити діру.
    assert f"{KNIGHT}:1" in info["index"], "еволюцію мусить урятувати дзеркало"
    assert info["rescued"] == [f"{KNIGHT}:1"], info["rescued"]
    assert f"{KNIGHT}:0" in info["index"] and f"{KNIGHT}:2" in info["index"]
    # У звичайного арту (сходинка 0) запасного джерела немає — і не треба:
    # офіційна адреса для нього робоча в усіх 122 карток.
    assert sorted(info["missing"]) == [f"{CHAMP}:0"], info["missing"]
    assert os.path.isfile(os.path.join(work, info["file"]))

    # Немає ні там, ні там — плитки просто немає, збірка все одно доходить.
    def fetch_no_mirror(url):
        if url == "u/k1.png" or "royaleapi" in url:
            return None
        if url == "u/c.png":
            return b"<html>404</html>"
        return _png((10, 20, 30, 255))

    dark = C["build_sprite"](PAYLOAD, fetch_no_mirror, directory=tempfile.mkdtemp())
    assert dark and f"{KNIGHT}:1" not in dark["index"], "мовчать обидва — плитки нема"
    assert dark["rescued"] == [], dark["rescued"]

    # Назва картки -> ім'я файла на дзеркалі. Крапки й апострофи там зникають.
    slug = C["card_slug"]
    assert slug("Elite Barbarians") == "elite-barbarians", slug("Elite Barbarians")
    assert slug("P.E.K.K.A") == "pekka", slug("P.E.K.K.A")
    assert slug("Mini P.E.K.K.A") == "mini-pekka", slug("Mini P.E.K.K.A")
    assert slug("X-Bow") == "x-bow", slug("X-Bow")
    assert slug("") == ""
    again = C["build_sprite"](PAYLOAD, fetch, directory=work)
    assert again["fp"] == info["fp"], "той самий набір карток — той самий спрайт"

    def fetch_none(_):
        return None
    assert C["build_sprite"]({"items": []}, fetch_none, directory=work) is None, \
        "порожній /cards не має перезаписувати спрайт"
else:
    print("PIL немає — перевірку спрайта пропущено")

# --- 14. Вік знімка: перезапуск бота не має давати другий прохід ------------
# Автодеплой рестартує бота щоразу, коли приїхав коміт. Без цієї перевірки
# рестарт о 01:29 і о 01:31 дав би два повні проходи поспіль — 4800 запитів.
import ast  # noqa: E402

run_src = io.open(os.path.join(ROOT, "clan_bot/deck_meta_run.py"), encoding="utf-8").read()
run_tree = ast.parse(run_src)
picked = [n for n in run_tree.body
          if isinstance(n, ast.FunctionDef) and n.name == "stale_enough"]
assert picked, "stale_enough зник"
ns = {"time": __import__("time")}
exec(compile(ast.Module(body=picked, type_ignores=[]), "<r>", "exec"), ns)  # noqa: S102
stale = ns["stale_enough"]

NOW = 1_000_000.0
assert stale(None, 20, NOW) is True, "немає знімка — збирати обов'язково"
assert stale(0, 20, NOW) is True
assert stale(NOW - 19 * 3600, 20, NOW) is False, "свіжий знімок не переробляємо"
assert stale(NOW - 21 * 3600, 20, NOW) is True
assert stale(NOW - 20 * 3600, 20, NOW) is True, "рівно межа — вже можна"

# --- 15. Нічна задача не сміє блокувати планувальник -------------------------
# `schedule.run_pending()` виконує задачі одну за одною в одному потоці. Прохід
# топ-50 триває ~11 хвилин: якби задача чекала на нього, на цей час зупинились
# би синхронізація кланів, нагадування й авто-перевірка КВ. Тому обидві задачі
# мусять лише СТАРТУВАТИ потік.
for name in ("nightly_job", "own_refresh_job"):
    fn = [n for n in run_tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    assert fn, f"{name} зник"
    called = {getattr(c.func, "id", None) or getattr(c.func, "attr", None)
              for c in ast.walk(fn[0]) if isinstance(c, ast.Call)}
    assert "run_in_background" in called, \
        f"{name} мусить стартувати потік, а не чекати на прохід"
    assert "run_once" not in called, \
        f"{name} кличе run_once напряму — планувальник стане на весь прохід"

sched_src = io.open(os.path.join(ROOT, "clan_bot/scheduler.py"), encoding="utf-8").read()
for name in ("nightly_job", "own_refresh_job"):
    assert f".do({name})" in sched_src, f"{name} не зареєстровано в планувальнику"
assert "DECK_META_WORLD_AT" in sched_src and "DECK_META_OWN_AT" in sched_src

print("OK: check_deck_meta")
