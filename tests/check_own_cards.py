"""Свої картки: що людина справді збере з мета-колоди.

Скарга була «скопіював колоду — один слот порожній». Причина не в посиланні:
профіль гравця віддає ЛИШЕ ВІДКРИТІ картки (заміряно на живих акаунтах —
847 кубків → 22 картки зі 122 і ЖОДНОГО чемпіона, 2221 → 58, наші → усі 122),
а гра вставляє тільки те, що в акаунті є. Тепер застосунок каже про це наперед.

Ламається це двома способами, і обидва тихі:

1. сервер почне вигадувати картки, яких у профілі немає, — і позначки
   збрешуть у зворотний бік («у тебе є», а насправді ні);
2. застосунок почне позначати щось, не знаючи акаунта, — тоді людина з повною
   колекцією побачить половину колоди сірою.

Тому обидві половини перевіряємо СПРАВЖНІМИ функціями, вирізаними з файлів.
"""
import ast
import io
import json
import os
import re
import shutil
import subprocess
import tempfile

# --- бік сервера: справжня own_cards_payload ---------------------------------
ns = {}
tree = ast.parse(io.open("miniapp/app.py", encoding="utf-8").read())
# Разом із функцією беремо і стелю рівня: інакше перевірка рахувала б своє
# число, а не те, з яким працює застосунок.
nodes = [n for n in tree.body
         if (isinstance(n, ast.FunctionDef) and n.name == "own_cards_payload")
         or (isinstance(n, ast.Assign)
             and any(getattr(t, "id", "") == "GAME_MAX_CARD_LEVEL" for t in n.targets))]
assert len(nodes) == 2, "own_cards_payload або GAME_MAX_CARD_LEVEL не знайдено"
exec(compile(ast.Module(nodes, []), "miniapp/app.py", "exec"), ns)
payload = ns["own_cards_payload"]
assert ns["GAME_MAX_CARD_LEVEL"] == 16, ns["GAME_MAX_CARD_LEVEL"]

KNIGHT, ARCHERS, GIANT, CHAMP, TOWER = 26000000, 26000001, 26000002, 26000099, 159000000
LEGEND = 26000012

# Форма — як у живої відповіді API (перевірено запитом із сервера).
PROFILE = {
    "name": "Тест",
    "trophies": 1435,
    "cards": [
        {"name": "Knight", "id": KNIGHT, "level": 14, "maxLevel": 16,
         "evolutionLevel": 1, "maxEvolutionLevel": 1, "rarity": "common"},
        {"name": "Archers", "id": ARCHERS, "level": 11, "maxLevel": 16,
         "evolutionLevel": 0, "maxEvolutionLevel": 1, "rarity": "common"},
        # Поля evolutionLevel у картки може не бути взагалі.
        # Рідкість інша: rare має стелю 14, тобто 14 тут — це ігровий максимум.
        {"name": "Giant", "id": GIANT, "level": 14, "maxLevel": 14, "rarity": "rare"},
        # Легендарка: стеля 8, тому 7 рівень — це ігровий 15.
        {"name": "Sparky", "id": LEGEND, "level": 7, "maxLevel": 8, "rarity": "legendary"},
        # Сміття в списку не має валити всю відповідь.
        {"name": "Бита картка", "id": None, "level": 5},
    ],
    "supportCards": [{"name": "Tower Princess", "id": TOWER, "level": 14}],
}

out = payload(PROFILE)
assert out["cards"] == [KNIGHT, ARCHERS, GIANT, LEGEND], out["cards"]
# Головне у всій історії: чемпіона в профілі немає — і в списку його теж немає.
assert CHAMP not in out["cards"], "чемпіон узявся нізвідки"
assert out["evo"] == [[KNIGHT, 1]], out["evo"]
assert out["tt"] == [TOWER], out["tt"]

# Рівні зведені до ігрової шкали. Без цього легендарка 7 рівня (це ігровий 15)
# стояла б нижче за звичайну картку 11 рівня, і сортування «за прокачкою»
# показувало б неправду.
lvl = dict(out["lvl"])
assert lvl[KNIGHT] == 14, lvl
assert lvl[ARCHERS] == 11, lvl
assert lvl[GIANT] == 16, ("rare зі стелею 14 на максимумі — це ігровий 16", lvl)
assert lvl[LEGEND] == 15, ("legendary зі стелею 8: 7 -> 15", lvl)
assert lvl[GIANT] > lvl[ARCHERS], "прокачана rare мусить бути вищою за common 11"

# Порожньо має лишатись порожнім, а не падати: API гри мовчить регулярно.
empty = {"cards": [], "evo": [], "tt": [], "lvl": []}
assert payload(None) == empty
assert payload({}) == empty

# --- бік застосунку: справжні dkMiss / dkLink / dkGap ------------------------
html = io.open("miniapp/static/index.html", encoding="utf-8").read()
cut = []
for name in ("esc", "dkEvoMap", "dkIsTower", "dkMiss", "dkLvl", "dkCardName",
             "dkFit", "dkSeasonCards", "dkBoosted", "dkEffLvl", "dkTopLvl", "dkRising", "dkLvlScore", "dkCmpMine", "dkLink", "dkGap", "dkKeyParts", "dkHasOne",
             "dkBanned", "dkPassPick", "dkSetPasses", "dkBuildSet", "dkSetGaps"):
    m = re.search(r"function " + name + r"\(.*?\n\}", html, re.S)
    assert m, f"функцію {name} не знайдено"
    cut.append(m.group(0))
# Поріг частки варіанта — справжній, із файла, а не переписаний сюди: інакше
# перевірка стерегла б нашу копію числа, а не те, що бачить користувач.
m = re.search(r"const DK_VARIANT_MIN = \d+;", html)
assert m, "DK_VARIANT_MIN не знайдено"
cut.append(m.group(0))

# Замість словника мов — підстановка, яку видно в результаті: перевіряємо
# логіку, а не формулювання.
HARNESS = """
function t(k, vars) {
  let v = k;
  if (vars) for (const n in vars) v += '|' + n + '=' + vars[n];
  return v;
}
let dkData = {
  catalog: { '26000000': ['Knight', 3], '26000001': ['Archers', 3],
             '26000002': ['Giant', 5], '26000099': ['Golden Knight', 4] },
  support: [{ id: 159000000, name: 'Tower Princess' }],
};
let dkOwn = null;
let dkPick = new Set();
let dkPickOut = new Set();
// умова АБО в dkPassPick (21.10.2026) — поза конструктором і з вибором, що вміщається в колоду, вимкнена
let dkCraftOn = false; const dkCraft = { decks: [] }; const dkPickDeckImpossible = () => false;
const IDS = [26000000, 26000001, 26000002, 26000099];
const EVO = [[26000000, 1], [26000099, 2]];
const out = {};

// 1. Акаунт невідомий: нічого не позначаємо, посилання не чіпаємо, рівнів немає.
out.blindLink = dkLink(IDS, EVO, 0);
out.blindGap = dkGap(IDS, EVO);
out.blindMiss = IDS.map(i => dkMiss(i, 0));
out.blindLvl = dkFit(IDS, EVO).lvl;

// 2. Слабкий акаунт: чемпіона немає, еволюції Knight немає, вежі немає.
//    Рівні: 11 + 9 + 10 + (немає) = 30 на чотири картки, тобто 7.5.
dkOwn = { cards: new Set([26000000, 26000001, 26000002]),
          evo: new Map(), tt: new Set(),
          lvl: new Map([[26000000, 11], [26000001, 9], [26000002, 10]]) };
out.weakLink = dkLink(IDS, EVO, 0);
out.weakGap = dkGap(IDS, EVO);
out.weakLvl = dkFit(IDS, EVO).lvl;
out.weakMiss = { champ: dkMiss(26000099, 0), knightEvo: dkMiss(26000000, 1),
                 knight: dkMiss(26000000, 0), tower: dkMiss(159000000, 0) };

// 3. Повна колекція: позначок немає, посилання таке саме, як «наосліп».
dkOwn = { cards: new Set(IDS), evo: new Map(EVO), tt: new Set([159000000]),
          lvl: new Map(IDS.map(i => [i, 16])) };
out.fullLink = dkLink(IDS, EVO, 0);
out.fullGap = dkGap(IDS, EVO);
out.fullLvl = dkFit(IDS, EVO).lvl;
out.fullMiss = IDS.map(i => dkMiss(i, dkEvoMap(EVO)[i] || 0));
out.fullTower = dkMiss(159000000, 0);

// 4. Пошук по картках — умова І, а не АБО. Ключ обраного це «номер» або
//    «номер:сходинка»: три плитки однієї картки мусять шукати РІЗНЕ.
const deck = { ids: IDS, evo: EVO };
out.pickNone = dkPassPick(deck);
dkPick = new Set(['26000001']);
out.pickOne = dkPassPick(deck);
dkPick = new Set(['26000001', '26000002']);
out.pickTwo = dkPassPick(deck);
dkPick = new Set(['26000001', '26000055']);
out.pickMissing = dkPassPick(deck);
// Knight у цій колоді стоїть з еволюцією 1, чемпіон — зі сходинкою 2.
dkPick = new Set(['26000000:1']);
out.pickEvoYes = dkPassPick(deck);
dkPick = new Set(['26000000:2']);
out.pickHeroNo = dkPassPick(deck);
dkPick = new Set(['26000099:2']);
out.pickHeroYes = dkPassPick(deck);
// Archers у колоді є, але без еволюції — під «ево Archers» не підходить.
dkPick = new Set(['26000001:1']);
out.pickEvoNo = dkPassPick(deck);
dkPick = new Set();

// 4б. Заборона картки: другий набір пікера. Ключі ТАКІ САМІ, як у пошуку, разом
//     зі сходинкою арту — заборона дзеркалить пошук. Там `< art` відсіює, тут
//     `>= art`: «звичайна» відсіює картку взагалі, «ево» — від еволюції й вище,
//     «герой» — лише геройську.
dkPickOut = new Set(['26000002']);
out.banHit = dkPassPick(deck);              // Giant у колоді є -> не проходить
dkPickOut = new Set(['26000055']);
out.banMiss = dkPassPick(deck);             // такої картки в колоді немає
// Заборона ЗВИЧАЙНОЇ картки відсіює її в будь-якому вигляді: у колоді Knight
// стоїть з еволюцією, і це все одно Knight.
dkPickOut = new Set(['26000000']);
out.banAnyArt = dkPassPick(deck);
// А заборона ГЕРОЯ ту саму колоду лишає: Knight тут зі сходинкою 1, тобто не
// геройський. Саме цього від заборони й чекають — прибрати один вигляд, а не
// картку цілком.
dkPickOut = new Set(['26000000:2']);
out.banHeroKeepsEvo = dkPassPick(deck);
// Заборона ЕВО ловить і саму еволюцію, і геройську (вона вище сходинкою).
dkPickOut = new Set(['26000000:1']);
out.banEvoHitsEvo = dkPassPick(deck);
dkPickOut = new Set(['26000099:2']);
out.banHeroHitsHero = dkPassPick(deck);   // чемпіон у колоді стоїть зі сходинкою 2
// Шукати картку й забороняти інший її вигляд — умова осмислена, не суперечність.
dkPick = new Set(['26000000']);
dkPickOut = new Set(['26000000:2']);
out.wantCardNotHero = dkPassPick(deck);
dkPick = new Set();
dkPickOut = new Set();

// 4в. Меншість не зникає. Archers у колоді стоїть без еволюції (найчастіша
//     комбінація), але геройськими ними грали в 22% ігор цього архетипу — як
//     Ice Wizard 13.09.2026. Пошук «герой» мусить колоду знайти.
const deckEv = Object.assign({}, deck, { ev: { '26000001': [22, 22] } });
dkPick = new Set(['26000001:2']);
out.heroMinorityFound = dkPassPick(deckEv);
// Випадкова одиниця (5%) — не «грається»: поріг саме тут.
out.heroNoiseIgnored = dkPassPick(Object.assign({}, deck, { ev: { '26000001': [5, 5] } }));
// Заборона дивиться на те, ЯКОЮ колода є: архетип, де героєм грає кожен
// п'ятий, від заборони героя не зникає.
dkPick = new Set();
dkPickOut = new Set(['26000001:2']);
out.banIgnoresMinority = dkPassPick(deckEv);
dkPickOut = new Set();

// 4г. Набори. Чотири колоди набору спільних карток не мають, тож умова «кожна
//     колода містить обрану» неможлива в принципі — набір проходить, коли
//     обрана картка є ХОЧА Б В ОДНІЙ колоді. Доти набори фільтр ігнорували.
const dA = { ids: [26000000, 26000001], evo: [[26000000, 1]] };
const dB = { ids: [26000002, 26000099], evo: [[26000099, 2]] };
dkPick = new Set(['26000099:2']);
out.setHasCard = dkSetPasses([dA, dB]);
out.setLacksCard = dkSetPasses([dA]);
dkPick = new Set(['26000000', '26000002']);       // дві обрані — у різних колодах
out.setSplitCards = dkSetPasses([dA, dB]);
dkPick = new Set();
dkPickOut = new Set(['26000002']);                // заборонена є лише в одній
out.setBanAny = dkPassPick === undefined ? null : dkSetPasses([dA, dB]);
dkPickOut = new Set();
out.setNoFilter = dkSetPasses([dA]);

// Обовʼязкова й заборонена разом: обидві умови мусять виконатись.
dkPick = new Set(['26000001']);
dkPickOut = new Set(['26000055']);
out.banPlusPick = dkPassPick(deck);
dkPickOut = new Set(['26000002']);
out.banBeatsPick = dkPassPick(deck);
// Вежа в забороні дивиться в tw архетипу, а не в картки колоди.
dkPick = new Set();
dkPickOut = new Set(['159000000']);
out.banTowerNoData = dkPassPick(deck);
out.banTowerHit = dkPassPick(Object.assign({}, deck,
  { tw: [{ id: 159000000, pl: 20, share: 90 }] }));
dkPick = new Set();
dkPickOut = new Set();

// 5. Порядок «моєї прокачки»: сходинками, а не сумою балів.
//    Шість карток — три на 16 і три на 15; чемпіона немає зовсім; еволюція
//    відкрита в c1, але НЕ відкрита в c4.
const C1 = 26000000, C2 = 26000001, C3 = 26000002, C4 = 26000010,
      C5 = 26000011, C6 = 26000012;
dkData.catalog[C4] = ['Ч4', 3];
dkData.catalog[C5] = ['Ч5', 3];
dkData.catalog[C6] = ['Ч6', 3];
dkOwn = {
  cards: new Set([C1, C2, C3, C4, C5, C6]),
  evo: new Map([[C1, 1]]),
  tt: new Set(),
  lvl: new Map([[C1, 16], [C2, 16], [C3, 16], [C4, 15], [C5, 15], [C6, 15]]),
};
const decks = [
  // Дірка в картках: чемпіона немає. Популярність найбільша з усіх.
  { name: 'безКартки', ids: [C1, C2, 26000099], evo: [], uses: 50000 },
  // Потрібна еволюція C4 не відкрита, зате середній рівень вищий за «усе15».
  { name: 'безЕво', ids: [C2, C3, C4], evo: [[C4, 1]], uses: 5000 },
  // Усе на місці, але рівні нижчі. Популярність у сто разів більша за «усе16».
  { name: 'усе15', ids: [C4, C5, C6], evo: [], uses: 500 },
  // Усе на місці й на 16. Найменш популярна.
  { name: 'усе16', ids: [C1, C2, C3], evo: [[C1, 1]], uses: 5 },
  // Така сама, як попередня, але ходовіша — має стояти перед нею.
  { name: 'усе16ходова', ids: [C1, C2, C3], evo: [[C1, 1]], uses: 6 },
];
out.mineOrder = decks.slice().sort(dkCmpMine).map(d => d.name);

// 6. Набір із чотирьох колод: правило гри тримається в ОБОХ режимах.
//    Шість колод по вісім карток, що не перетинаються між собою.
const mk = (start, uses) => ({
  ids: Array.from({ length: 8 }, (_, k) => 27000000 + start * 8 + k),
  evo: [], uses,
});
const sets = [mk(0, 900), mk(1, 800), mk(2, 700), mk(3, 600), mk(4, 500), mk(5, 400)];
// Друга колода вимагає еволюції, якої в людини немає, — решта чисті.
sets[1].evo = [[27000008, 1]];
const allIds = [];
sets.forEach(d => d.ids.forEach(i => allIds.push(i)));
dkOwn = { cards: new Set(allIds), evo: new Map(), tt: new Set(),
          lvl: new Map(allIds.map(i => [i, 16])) };

const plainSet = dkBuildSet(sets, 0);
const minePool = sets.slice().sort(dkCmpMine);
const mineSet = dkBuildSet(minePool, 0);

const distinct = (pool, set) => {
  const seen = new Set();
  set.forEach(i => pool[i].ids.forEach(c => seen.add(c)));
  return seen.size;
};
out.setPlain = { n: plainSet.length, cards: distinct(sets, plainSet),
                 gaps: dkSetGaps(sets, plainSet) };
out.setMine = { n: mineSet.length, cards: distinct(minePool, mineSet),
                gaps: dkSetGaps(minePool, mineSet) };

console.log(JSON.stringify(out));
"""

js = "\n".join(cut) + HARNESS
path = os.path.join(tempfile.gettempdir(), "own_cards.js")
io.open(path, "w", encoding="utf-8").write(js)
node = shutil.which("node")
assert node, "потрібен node"
# encoding="utf-8" ОБОВ'ЯЗКОВО: без нього Python декодує вивід node системним
# кодуванням, і кирилиця в назвах перетворюється на кашу. Проявляється підступно
# — окремо тест проходить (бо запускають із -X utf8), а в наборі падає.
got = json.loads(subprocess.run([node, path], capture_output=True, text=True,
                                encoding="utf-8", check=True).stdout)

# 1. Не знаємо акаунта — не позначаємо нічого й не чіпаємо посилання.
assert got["blindGap"] == "", got["blindGap"]
assert got["blindMiss"] == [0, 0, 0, 0], got["blindMiss"]
assert "&slots=1;0;0;2" in got["blindLink"], got["blindLink"]
# Рівнів не знаємо — dkFit чесно віддає нулі, а рішення «не показувати»
# приймає той, хто малює: dkGap мовчить цілком (перевірка вище).
assert got["blindLvl"] == 0, got["blindLvl"]

# 2. Слабкий акаунт: еволюції в посиланні знижені до нуля, а текст називає
#    саме ті картки, яких бракує.
assert "&slots=0;0;0;0" in got["weakLink"], got["weakLink"]
assert "Golden Knight" in got["weakGap"], got["weakGap"]
assert "Knight" in got["weakGap"], got["weakGap"]
assert "d_will_add|n=3" in got["weakGap"], got["weakGap"]
assert got["weakMiss"] == {"champ": 1, "knightEvo": 2, "knight": 0, "tower": 1}, got["weakMiss"]
# Відсутня картка тягне середнє вниз навмисно: колода, якої не зібрати, не має
# виглядати прокачаною.
assert got["weakLvl"] == 7.5, got["weakLvl"]
assert "d_my_lvl|v=7.5" in got["weakGap"], got["weakGap"]

# 3. Повна колекція: жодної сірої картки й жодного зайвого рядка.
assert got["fullLink"] == got["blindLink"], (got["fullLink"], got["blindLink"])
assert "d_all_yours" in got["fullGap"], got["fullGap"]
assert got["fullMiss"] == [0, 0, 0, 0], got["fullMiss"]
assert got["fullTower"] == 0, got["fullTower"]
assert got["fullLvl"] == 16, got["fullLvl"]

# 4. Пошук: порожній вибір пропускає все, обрані картки мусять бути ВСІ.
assert got["pickNone"] is True
assert got["pickOne"] is True
assert got["pickTwo"] is True
assert got["pickMissing"] is False, "пошук по картках працює як АБО, а має як І"
# Версія картки — окрема умова, інакше три плитки шукали б одне й те саме.
assert got["pickEvoYes"] is True, "Knight стоїть з еволюцією — має підходити"
assert got["pickHeroNo"] is False, "у Knight сходинка 1, а не 2"
assert got["pickHeroYes"] is True, "чемпіон стоїть зі сходинкою 2"
assert got["pickEvoNo"] is False, "Archers у колоді стоїть без еволюції"

# 4б. Заборона.
assert got["banHit"] is False, "колода з забороненою карткою мусить відсіятись"
assert got["banMiss"] is True, "заборона картки, якої в колоді немає, ні на що не впливає"
assert got["banAnyArt"] is False, "заборона звичайної відсіює картку в будь-якому вигляді"
assert got["banHeroKeepsEvo"] is True, "заборона героя не мусить чіпати еволюційну"
assert got["banEvoHitsEvo"] is False, "заборона ево мусить ловити ево"
assert got["banHeroHitsHero"] is False, "заборона героя мусить ловити героя"
assert got["wantCardNotHero"] is True, "«картка є, але не геройська» — законна умова"

# 4в. Меншість.
assert got["heroMinorityFound"] is True, \
    "геройським грають 22% — пошук «герой» мусить колоду знайти (Ice Wizard, 13.09)"
assert got["heroNoiseIgnored"] is False, "5% — випадкові одиниці, не варіант архетипу"
assert got["banIgnoresMinority"] is True, \
    "заборона героя не мусить ховати архетип, де героєм грає лише кожен п'ятий"

# 4г. Набори.
assert got["setHasCard"] is True, "обрана картка є в одній колоді набору — набір проходить"
assert got["setLacksCard"] is False, "шукаєш Мага-героя — набір без нього показувати не можна"
assert got["setSplitCards"] is True, "дві обрані в різних колодах одного набору — це нормально"
assert got["setBanAny"] is False, "заборонена картка в будь-якій колоді ховає весь набір"
assert got["setNoFilter"] is True
assert got["banPlusPick"] is True, "обовʼязкова є, забороненої немає — колода проходить"
assert got["banBeatsPick"] is False, "заборона мусить перекривати обовʼязкову"
# Вежі архетипу може не бути взагалі — тоді заборона по ній нічого не ховає:
# порожнє поле означає «ми не знаємо», а не «там ця вежа».
assert got["banTowerNoData"] is True, "без даних про вежу колода лишається"
assert got["banTowerHit"] is False, "заборонена вежа мусить сховати колоду"

# 5. Сходинки порядку. Кожен перехід нижче доводить одну річ, і всі три легко
#    зламати назад, змішавши їх в один бал.
order = got["mineOrder"]
assert order == ["усе16ходова", "усе16", "усе15", "безЕво", "безКартки"], order
#    - колода з відсутньою карткою стоїть ОСТАННЬОЮ попри найбільшу
#      популярність: зібрати її неможливо, і решта переваг цього не рятує;
assert order[-1] == "безКартки", order
#    - відкрита еволюція важить більше за середній рівень: «усе15» вище за
#      «безЕво», хоча в тієї рівні вищі;
assert order.index("усе15") < order.index("безЕво"), order
#    - серед колод без дірок вирішує рівень, а не популярність: «усе16» вище за
#      «усе15», хоча популярність у тієї в сто разів більша;
assert order.index("усе16") < order.index("усе15"), order
#    - за геть однакових вирішує популярність, щоб нагору не лізли рідкісні.
assert order.index("усе16ходова") < order.index("усе16"), order

# 6. Набір: правило гри не має ламатись від нового порядку.
for name in ("setPlain", "setMine"):
    got_set = got[name]
    assert got_set["n"] == 4, (name, got_set)
    # Головне: у КВ картка не може повторюватись між чотирма колодами.
    assert got_set["cards"] == 32, ("набір із перетином карток", name, got_set)

# За популярністю в набір потрапляє колода з невідкритою еволюцією — вона друга
# за ходовістю. З огляду на прокачку її відсувають, і набір збирається чистим.
assert got["setPlain"]["gaps"]["noEvo"] == 1, got["setPlain"]
assert got["setMine"]["gaps"]["noEvo"] == 0, got["setMine"]
assert got["setMine"]["gaps"]["noCard"] == 0, got["setMine"]

print("свої картки: профіль, рівні, позначки, посилання й пошук — усі перевірки пройдено")
