"""
Колоди КВ: що грає світ і що граємо ми.

Офіційний API не має ні світового рейтингу гравців (порожній), ні розбивки
колод. Зате він має два живі кінці, з яких мета збирається сама:

- `locations/global/rankings/clanwars` — до 1000 топ-кланів КВ одним запитом;
- `players/%23TAG/battlelog` — останні ~30 боїв гравця з ПОВНИМ складом колоди:
  вісім карток, рівень кожної і `evolutionLevel`.

Звідси й спосіб: беремо топ-N кланів, обходимо їхні склади, з журналів дістаємо
КВ-бої й рахуємо колоди. Той самий збирач із іншим списком тегів рахує НАШІ
клани — код один, різниця лише у вході.

Заміряно на топ-25 (296 с, 1194 запити): 12 189 боїв, 34 352 колоди.

Що з цього правда, а що ні
--------------------------

- **Дуель результату по колодах не дає.** Гра склеює всі раунди в ОДИН запис:
  16 карток — дві колоди, 24 — три, а корони підсумовані за весь матч. Тому
  дуельні колоди йдуть у популярність і НЕ йдуть у винрейт. Спроба приписати
  результат дуелі всім її колодам дала б числа, схожі на правду, але хибні.
- **Нічиї є** — 2% боїв 1v1 закінчуються 0:0 із цілими вежами з обох боків.
  Це не поразка нікому: їх не рахуємо взагалі.
- **Вибірка перекошена.** Гравці, чиї журнали ми читаємо, виграють 46.5%, а не
  50%: ми бачимо їхній бік частіше, ніж бік суперника. Тому винрейт тут — міра
  ПОРІВНЯННЯ колод між собою, а не ймовірність виграти. Підписувати відповідно.
- **Один бій видно двічі**, якщо обидва гравці в нашому списку. Дедуплікація за
  часом бою й парою тегів обов'язкова, інакше популярні колоди подвоюються.
- **Лодку (`boatBattle`) не рахуємо.** Там 12 карток у нападника й інші
  правила — це інша гра, і в меті колод їй місця немає.

Спец-слоти
----------

У КВ-колоді три особливі слоти, і правило гри жорстке: перший — лише еволюція,
другий — лише герой або чемпіон, третій — або те, або те. Перевірено на 34 352
колодах: **нуль порушень**. 83.6% колод тримають усі три слоти, тож саме такі
й мають бути в фокусі списку.

Герой — це НЕ окремий тип картки, а друга сходинка еволюції
(`evolutionLevel: 2`); чемпіон — рідкість `champion`, їх вісім.

Архетипи, а не колоди
---------------------

Точна вісімка майже не повторюється: 34 352 спостереження дали 15 003 різні
колоди. Рейтинг по точних колодах був би шумом — найпопулярніша забирає 1.6%.
Тому колоди, що збігаються ≥6 картками з 8, зводяться в архетип; топ-50
архетипів покриває 41% гри, і групи виходять упізнавані самі собою.

Еволюції архетипу беремо **найчастішою точною комбінацією**, а не порогом по
окремих картках: різні гравці ставлять різні еволюції в ту саму вісімку, і
поріг зліплював їх в одну комбінацію, якої в грі не буває (три-чотири
еволюції в колоді).

Дані append-only, тож лежать у файлах архіву, а не в базі: `save_db` переписує
базу цілком, і мета в ній коштувала б швидкості на кожному записі.
"""

import calendar
import time

from .logging_config import module_logger

logger = module_logger(__name__)

# --- типи боїв -------------------------------------------------------------

ONE_TYPES = ("riverRacePvP",)
# Ranked — це `pathOfLegend`. `trail` поруч із ним у журналі це НЕ ранкед, а
# тренувальна доріжка, і колоди там інші; змішати їх означало б рахувати
# популярність по двох різних режимах.
RANKED_TYPES = ("pathOfLegend",)
DUEL_TYPES = ("riverRaceDuel", "riverRaceDuelColosseum")
WAR_TYPES = ONE_TYPES + DUEL_TYPES

DECK_SIZE = 8
SIMILARITY = 6          # скільки спільних карток робить дві колоди одним архетипом
MIN_WINRATE_SAMPLE = 50  # менше боїв — винрейт не показуємо взагалі
TOP_ARCHETYPES = 120     # скільки зберігаємо; на екран іде менше

# --- вежове військо --------------------------------------------------------
# У КВ-боях API вежі НЕ ВІДДАЄ взагалі: заміряно 378 сторін із 378 порожніх,
# і це не наша помилка обробки — поза КВ поле заповнене завжди. Зате там вежа
# лежить поруч ІЗ ТІЄЮ САМОЮ колодою, а ці бої приходять У ТІЙ САМІЙ відповіді
# battlelog, яку обхід уже читає заради КВ-колод. Тобто вежа коштує НУЛЬ
# додаткових запитів до API.
#
# Рахуємо ОКРЕМИХ ГРАВЦІВ, а не бої, і це головне. По боях найвпевненішими
# виглядали архетипи, де всі 27 боїв зробила ОДНА людина: вежа виходила
# «100%», хоч це чиясь особиста звичка, а не властивість колоди. Заміряно на
# 23 879 боях і 13 141 гравцеві топ-40 кланів.
TOWER_MIN_PLAYERS = 10   # менше окремих гравців — не показуємо нічого
# Заміни «картка → картка» в архетипі (`swap_pairs`, 13.10.2026): шум відсікаємо порогами.
SWAP_MIN_USES = 3
SWAP_MIN_SHARE = 1.0     # % ігор архетипу
SWAP_KEEP = 6
SWAP_MIN_WR_N = 10       # менше боїв 1 на 1 — відсоток перемог не показуємо
TOWER_SECOND_SHARE = 25  # другу вежу показуємо, лише якщо колода справді ділиться


def normalized_tag(raw):
    """#abc → ABC. Своя, щоб модуль не тягнув clan_api заради одного рядка."""
    return str(raw or "").strip().upper().lstrip("#")


def deck_key(cards):
    """Колода як відсортований кортеж номерів — порядок карток у бою випадковий."""
    return tuple(sorted(int(c.get("id", 0)) for c in cards))


def evo_loadout(cards):
    """Еволюційні слоти колоди: ((номер, сходинка), ...), відсортовано."""
    out = []
    for c in cards:
        lvl = int(c.get("evolutionLevel") or 0)
        if lvl > 0:
            out.append((int(c.get("id", 0)), lvl))
    return tuple(sorted(out))


def slot_counts(cards, champion_ids):
    """
    (еволюції, герої, чемпіони) — скільки спец-слотів зайнято.

    Правило гри: еволюцій ≤2, героїв+чемпіонів ≤2, разом ≤3.
    """
    evo = hero = 0
    for c in cards:
        lvl = int(c.get("evolutionLevel") or 0)
        if lvl == 1:
            evo += 1
        elif lvl >= 2:
            hero += 1
    champ = sum(1 for c in cards if int(c.get("id", 0)) in champion_ids)
    return evo, hero, champ


def slots_legal(sig):
    """Чи можлива така комбінація слотів у грі."""
    evo, hero, champ = sig
    return evo <= 2 and (hero + champ) <= 2 and (evo + hero + champ) <= 3


def slots_full(sig):
    return sum(sig) >= 3


def avg_elixir(ids, catalog):
    """
    Середній еліксир колоди.

    Mirror ціни не має ЗОВСІМ — вона залежить від дзеркаленої картки, і поле
    `elixirCost` у неї просто відсутнє. Читання навпростець тут падає, тому
    картки без ціни виключаємо з середнього, а не рахуємо як нуль.
    """
    vals = []
    for i in ids:
        cost = (catalog.get(i) or {}).get("elixirCost")
        if cost is not None:
            vals.append(float(cost))
    return round(sum(vals) / len(vals), 1) if vals else 0.0


def split_decks(battle_type, cards):
    """
    Колоди одного боку одного бою.

    1v1 — рівно вісім карток, одна колода. Дуель — 16 або 24 картки в ОДНОМУ
    записі; ріжемо по вісім підряд, і виходять справжні колоди: перевірено
    очима на десятках записів (перші вісім — цілісна колода, наступні вісім —
    інша). Усе, що не ділиться на вісім, ігноруємо: краще втратити запис, ніж
    порахувати склеєне сміття.
    """
    n = len(cards)
    if battle_type in ONE_TYPES:
        return [cards] if n == DECK_SIZE else []
    if battle_type in DUEL_TYPES:
        if n and n % DECK_SIZE == 0:
            return [cards[i:i + DECK_SIZE] for i in range(0, n, DECK_SIZE)]
        return []
    return []


def battle_ts(battle):
    """
    Час бою в секундах UTC або None. `battleTime` приходить як 20260913T114844.000Z.

    Потрібен, бо `battlelog` віддає ~30 останніх боїв УСІХ типів, а топ-гравці
    багато грають ладдер: заміряно 13.09.2026, найстаріший КВ-бій у журналах
    топ-кланів був 16-денної давнини, ще з попереднього сезону. Без відсічки
    за часом кожен знімок тягнув за собою старий хвіст.
    """
    raw = str((battle or {}).get("battleTime") or "")
    try:
        return calendar.timegm(time.strptime(raw[:15], "%Y%m%dT%H%M%S"))
    except (ValueError, TypeError):
        return None


def battle_id(battle):
    """
    Ключ дедуплікації: час бою плюс пара тегів.

    Той самий бій лежить у журналах ОБОХ гравців. Поки обидва в нашому списку,
    без цього ключа кожна така колода рахувалась би двічі — і саме популярні
    колоди подвоювались би найчастіше.
    """
    team = (battle.get("team") or [{}])[0]
    opp = (battle.get("opponent") or [{}])[0]
    tags = sorted([str(team.get("tag") or ""), str(opp.get("tag") or "")])
    return (str(battle.get("battleTime") or ""), tags[0], tags[1])


class Aggregator:
    """
    Рахує колоди. Нічого не знає про API — годують його готовими боями,
    тому логіку можна перевірити без мережі (і саме так її тут перевіряють).
    """

    def __init__(self, champion_ids=(), catalog=None, battle_types=None,
                 only_owners=None, min_time=None, max_time=None, keep_matches=False):
        self.champions = set(champion_ids)
        # Самі бої 1 на 1 (хто, якою колодою, проти якої, чи виграв) — для
        # «проти яких колод» свого клану. Лише на вимогу: у світовому проході
        # це десятки тисяч записів у пам'яті, яких ніхто не читає.
        self.matches = [] if keep_matches else None
        self.catalog = catalog or {}
        self.seen = set()
        self.uses = {}
        self.wins = {}
        self.decided = {}          # бої 1v1 із відомим результатом
        self.loadouts = {}         # ключ колоди → {комбінація еволюцій: скільки}
        self.card_uses = {}
        self.evo_uses = {}
        self.sig_counts = {}
        self.illegal = 0
        self.player_decks = {}     # тег гравця → множина ключів колод
        # Статистика колоди ПО ГРАВЦЮ. Загальні `uses/wins/decided` ведуться по
        # колоді — для мети саме так і треба, — але в «Наших» і в сетах топ-гравців
        # вони давали кожному сумарний рахунок УСІХ, хто грав тією самою точною
        # колодою. Заміряно 13.09.2026: 6% колод у наших кланах — точна копія
        # колоди соклановця (у Family Ukraine 16 колод у 20 гравців), а серед
        # топ-гравців світу троє різних людей мали однаковий рахунок 18-4.
        self.owner_stats = {}      # (тег, ключ) → [ігор, перемог, з результатом]
        self.owner_loadouts = {}   # (тег, ключ) → {комбінація еволюцій: скільки}
        # Коли гравець ВОСТАННЄ грав цією колодою (UTC, с) — «Наші» показують 4 останні (власник, 20.10.2026).
        self.owner_last = {}       # (тег, ключ) → час останнього бою
        self._cur_ts = None        # час бою, який зараз розбирає add_battle
        # Які бої рахуємо колодами. КВ за замовчуванням; для Ranked сюди
        # приходить RANKED_TYPES, і той самий код збирає іншу мету.
        self.battle_types = tuple(battle_types or WAR_TYPES)
        # Чиї колоди рахуємо. У Ranked цікаві саме топ-гравці, а суперник
        # у їхньому журналі буває будь-хто — без фільтра вибірка «топ світу»
        # наполовину складалась би з випадкових людей.
        self.only_owners = ({normalized_tag(t) for t in only_owners}
                            if only_owners is not None else None)
        # Бої старші за цю мітку як колоди не рахуємо. None — без відсічки.
        self.min_time = min_time
        # А ці — надто НОВІ. Потрібно, щоб зібрати мету минулого сезону з хвоста
        # журналів: беремо лише бої до старту нового сезону.
        self.max_time = max_time
        self.too_old = 0           # скільки боїв відкинуто за давністю — видно в знімку
        self.tower_obs = {}        # ключ колоди → {номер вежі: множина гравців}
        self.seen_towers = set()   # дедуплікація ОКРЕМА: це не КВ-бої
        self.battles = 0
        self.draws = 0

    # --- накопичення

    def _bump(self, store, key, n=1):
        store[key] = store.get(key, 0) + n

    def add_deck(self, cards, result, owner=None):
        """result: True/False для 1v1, None — коли результату немає (дуель)."""
        key = deck_key(cards)
        if len(key) != DECK_SIZE:
            return
        if self.only_owners is not None and normalized_tag(owner) not in self.only_owners:
            return
        self._bump(self.uses, key)
        lo = evo_loadout(cards)
        self.loadouts.setdefault(key, {})
        self._bump(self.loadouts[key], lo)
        sig = slot_counts(cards, self.champions)
        self._bump(self.sig_counts, sig)
        if not slots_legal(sig):
            # У грі такого не буває. Якщо трапилось — або правило змінилось,
            # або ми не так читаємо дані; мовчати про це не можна.
            self.illegal += 1
        for c in cards:
            cid = int(c.get("id", 0))
            self._bump(self.card_uses, cid)
            if int(c.get("evolutionLevel") or 0) > 0:
                self._bump(self.evo_uses, cid)
        if owner:
            tag = normalized_tag(owner)
            self.player_decks.setdefault(tag, set()).add(key)
            st = self.owner_stats.setdefault((tag, key), [0, 0, 0])
            st[0] += 1
            if result is not None:
                st[2] += 1
                if result:
                    st[1] += 1
            self._bump(self.owner_loadouts.setdefault((tag, key), {}), lo)
            if self._cur_ts and self._cur_ts > self.owner_last.get((tag, key), 0):
                self.owner_last[(tag, key)] = self._cur_ts
        if result is None:
            return
        self._bump(self.decided, key)
        if result:
            self._bump(self.wins, key)

    def add_towers(self, battle):
        """
        Пара «ця колода — ця вежа» з НЕ-КВ бою.

        Беремо обидві сторони: колода суперника теж має власника, і для веж це
        не шкодить (на відміну від `own_decks`, де чужі власники ламали список
        клану) — тут ми рахуємо не людей клану, а те, чим грають цю колоду.

        Дедуплікація ОКРЕМА від `seen`: там лежать КВ-бої. Спільний набір
        означав би, що бій, порахований тут, потім не порахується як КВ-бій.
        """
        bid = battle_id(battle)
        if bid in self.seen_towers:
            return
        self.seen_towers.add(bid)
        for side in list(battle.get("team") or []) + list(battle.get("opponent") or []):
            cards = side.get("cards") or []
            sup = side.get("supportCards") or []
            if len(cards) != DECK_SIZE or not sup:
                continue
            key = deck_key(cards)
            if len(key) != DECK_SIZE:
                continue
            tag = normalized_tag(side.get("tag"))
            try:
                tid = int((sup[0] or {}).get("id") or 0)
            except (TypeError, ValueError):
                continue
            if not tag or not tid:
                continue
            self.tower_obs.setdefault(key, {}).setdefault(tid, set()).add(tag)

    def add_battle(self, battle):
        """Один запис журналу. Не КВ-бій або дубль — тихо повертає False."""
        btype = battle.get("type")
        if btype not in self.battle_types:
            # Колоди звідси НЕ беремо — інший режим, інші правила, і мета
            # від цього поплила б. Беремо лише вежу: у КВ-боях її немає ніде.
            self.add_towers(battle)
            return False
        # У Ranked вежа лежить у ТОМУ САМОМУ бою, що й колода, — беремо звідти,
        # а не вгадуємо з інших боїв, як доводиться для КВ.
        if any((side.get("supportCards") or [])
               for side in list(battle.get("team") or [])
               + list(battle.get("opponent") or [])):
            self.add_towers(battle)
        if self.min_time or self.max_time:
            ts = battle_ts(battle)
            # Бій без часу не відкидаємо: краще порахувати, ніж мовчки загубити.
            if ts is not None and self.min_time and ts < self.min_time:
                self.too_old += 1
                return False
            if ts is not None and self.max_time and ts >= self.max_time:
                return False
        bid = battle_id(battle)
        if bid in self.seen:
            return False
        self.seen.add(bid)
        self.battles += 1
        self._cur_ts = battle_ts(battle)
        team = (battle.get("team") or [{}])[0]
        opp = (battle.get("opponent") or [{}])[0]
        tc = team.get("cards") or []
        oc = opp.get("cards") or []
        if btype in ONE_TYPES or btype in RANKED_TYPES:
            if len(tc) != DECK_SIZE or len(oc) != DECK_SIZE:
                return False
            a = int(team.get("crowns") or 0)
            d = int(opp.get("crowns") or 0)
            if a == d:
                # Нічия: вежі цілі з обох боків. Не поразка нікому.
                self.draws += 1
                res_team = res_opp = None
            else:
                res_team, res_opp = a > d, d > a
                if self.matches is not None:
                    self.matches.append((battle_ts(battle), normalized_tag(team.get("tag")),
                                         deck_key(tc), normalized_tag(opp.get("tag")),
                                         deck_key(oc), a > d))
            self.add_deck(tc, res_team, team.get("tag"))
            self.add_deck(oc, res_opp, opp.get("tag"))
            return True
        for side, cards in ((team, tc), (opp, oc)):
            for chunk in split_decks(btype, cards):
                self.add_deck(chunk, None, side.get("tag"))
        return True

    # --- підсумки

    def modal_loadout(self, key):
        """Найчастіша ТОЧНА комбінація еволюцій цієї колоди."""
        variants = self.loadouts.get(key) or {}
        if not variants:
            return ()
        return max(variants.items(), key=lambda kv: (kv[1], -len(kv[0])))[0]

    def archetypes(self):
        """
        Колоди, зведені в архетипи за збігом ≥6 карток із 8.

        Центром групи стає найпопулярніша колода, бо перебираємо за спаданням
        використання: усе, що схоже на вже відомий центр, липне до нього.
        """
        ranked = sorted(self.uses, key=lambda k: (-self.uses[k], k))
        sets = {k: set(k) for k in ranked}
        centers = []
        groups = {}
        for k in ranked:
            hit = None
            for c in centers:
                if len(sets[k] & sets[c]) >= SIMILARITY:
                    hit = c
                    break
            if hit is None:
                centers.append(k)
                hit = k
                groups[hit] = {"uses": 0, "wins": 0, "decided": 0, "variants": 0,
                               "members": []}
            g = groups[hit]
            g["members"].append(k)
            g["uses"] += self.uses.get(k, 0)
            g["wins"] += self.wins.get(k, 0)
            g["decided"] += self.decided.get(k, 0)
            g["variants"] += 1
        return centers, groups

    def variant_shares(self, members):
        """
        {номер картки: [% з еволюцією, % геройських]} серед усіх ігор архетипу.

        Навіщо, коли є `modal_loadout`. Архетип показує НАЙЧАСТІШУ комбінацію
        еволюцій, і меншість зникає зовсім. Заміряно 13.09.2026 на живих КВ-боях
        топ-кланів: Ice Wizard геройським грали в 23 випадках зі 106, тобто ~22%.
        У кожному архетипі це меншість — і пошук «Маг-герой» знаходив нуль колод,
        хоча Маг-герой грається щодня. Частка дає фільтру знати, що варіант є.
        """
        # Знаменник — УСІ ігри архетипу, а не лише ті, де картка є. Спершу було
        # друге, і одна варіація, що підміняла дві картки центру геройським
        # Магом, давала архетипу «Маг-герой 100%», хоча в самому архетипі Мага
        # не було зовсім (перевірено 13.09.2026 на архетипі №1).
        total = 0
        evo, hero = {}, {}
        for k in members:
            for lo, n in (self.loadouts.get(k) or {}).items():
                total += n
                for cid, level in lo:
                    if level >= 1:
                        evo[cid] = evo.get(cid, 0) + n
                    if level >= 2:
                        hero[cid] = hero.get(cid, 0) + n
        out = {}
        if not total:
            return out
        for cid in set(evo) | set(hero):
            out[str(cid)] = [round(100 * evo.get(cid, 0) / total),
                             round(100 * hero.get(cid, 0) / total)]
        return out

    def swap_pairs(self, center, members, total_uses):
        """
        Чим топ-гравці ЗАМІНЯЮТЬ картки цього архетипу: {картка центру: [[заміна, % ігор архетипу, % перемог
        або None], …]} — до SWAP_KEEP найчастіших.

        Навіщо (власник, 13.10.2026): «сет під прокачку» брав колоди мети цілком, і картки гравця 16-го рівня
        не потрапляли в сет, бо немає колоди, де вони стоять поруч з іншими його прокачаними. Заміна «один на
        один», яку справді грають топ-гравці, — перевірена боями: на її місце можна ставити найпрокачанішу
        картку гравця, і колода лишається збалансованою. Беремо лише колоди, що відрізняються від центру РІВНО
        однією карткою: при двох відмінностях не видно, що чим замінили.
        """
        cs = set(center)
        pairs = {}
        for k in members:
            ks = set(k)
            miss, extra = cs - ks, ks - cs
            if len(miss) != 1 or len(extra) != 1:
                continue
            key = (next(iter(miss)), next(iter(extra)))
            p = pairs.setdefault(key, [0, 0, 0])
            p[0] += self.uses.get(k, 0)
            p[1] += self.wins.get(k, 0)
            p[2] += self.decided.get(k, 0)
        out = {}
        for (m, e), (n, w, d) in sorted(pairs.items(), key=lambda kv: -kv[1][0]):
            if n < SWAP_MIN_USES or not total_uses or n / total_uses * 100 < SWAP_MIN_SHARE:
                continue
            lst = out.setdefault(str(m), [])
            if len(lst) < SWAP_KEEP:
                lst.append([e, round(n / total_uses * 100, 1), round(w / d * 100) if d >= SWAP_MIN_WR_N else None])
        return out

    def towers_by_archetype(self, centers):
        """
        Скільки ОКРЕМИХ гравців грають цей архетип із якою вежею.

        Колоди для веж прийшли з не-КВ боїв, тож їхніх ключів може не бути в
        `self.uses` зовсім. Тому кожен такий ключ ліпимо до центру за тим самим
        правилом, що й архетипи: збіг >= SIMILARITY карток, перший збіг виграє.

        Достатньо перебрати лише центри, що доїхали в топ. Порядок центрів —
        за спаданням популярності, той самий, що в `archetypes()`, тож перший
        збіг серед топових і є перший збіг серед усіх. Колода, яка не схожа на
        жоден топовий архетип, утворила б власний центр далеко за межами
        екрана — і нам вона байдужа.
        """
        sets = [(c, set(c)) for c in centers]
        out = {c: {} for c in centers}
        for key, per_tower in self.tower_obs.items():
            ks = set(key)
            for c, cs in sets:
                if len(ks & cs) >= SIMILARITY:
                    dst = out[c]
                    for tid, players in per_tower.items():
                        dst.setdefault(tid, set()).update(players)
                    break
        return out

    @staticmethod
    def tower_summary(per_tower):
        """
        Вежі архетипу: [{id, pl, share}], до двох, за спаданням числа гравців.

        Поки гравців менше за TOWER_MIN_PLAYERS — віддаємо порожньо. На малій
        вибірці «вежа архетипу» насправді означає «вежа однієї людини», і саме
        так виглядали найвпевненіші рядки першого заміру.

        Знаменник частки — СУМА гравців по вежах, а не їхнє об'єднання: хто
        грає цю колоду двома вежами, рахується в обох. Так частки складаються
        в 100% і читаються як «стільки-то грають ось цією».
        """
        total = sum(len(v) for v in per_tower.values())
        if total < TOWER_MIN_PLAYERS:
            return []
        ranked = sorted(per_tower.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        out = []
        for tid, players in ranked[:2]:
            share = round(len(players) / total * 100)
            # Друга вежа лише тоді, коли колода СПРАВДІ ділиться. Інакше поруч
            # із головною висів би хвіст на 3%, схожий на рівноцінний вибір.
            if out and share < TOWER_SECOND_SHARE:
                break
            out.append({"id": tid, "pl": len(players), "share": share})
        return out

    def snapshot(self, top=TOP_ARCHETYPES, min_uses=None):
        total = sum(self.uses.values())
        centers, groups = self.archetypes()
        centers.sort(key=lambda c: -groups[c]["uses"])
        if min_uses:
            # Поріг за кількістю ігор замість фіксованого «топ-N». Заміряно
            # 13.09.2026 на 500 топ-гравцях Ranked: архетипів усього 279, і
            # половина з них — 1–9 ігор, де «перемог 100% з 2» просто випадок.
            centers = [c for c in centers if groups[c]["uses"] >= min_uses]
        towers = self.towers_by_archetype(centers[:top])
        arch = []
        for c in centers[:top]:
            g = groups[c]
            lo = self.modal_loadout(c)
            ids = list(c)
            sig = (sum(1 for _, l in lo if l == 1),
                   sum(1 for _, l in lo if l >= 2),
                   sum(1 for i in ids if i in self.champions))
            arch.append({
                "ids": ids,
                "evo": [[i, l] for i, l in lo],
                "champ": [i for i in ids if i in self.champions],
                "sl": list(sig),
                "full": slots_full(sig),
                "uses": g["uses"],
                "wins": g["wins"],
                "decided": g["decided"],
                "variants": g["variants"],
                "share": round(g["uses"] / total * 100, 2) if total else 0.0,
                "elixir": avg_elixir(ids, self.catalog),
                "tw": self.tower_summary(towers.get(c) or {}),
                "ev": self.variant_shares(g["members"]),
                "sw": self.swap_pairs(c, g["members"], g["uses"]),
            })
        full_obs = sum(n for s, n in self.sig_counts.items() if slots_full(s))
        return {
            "generated": int(time.time()),
            "since": self.min_time,
            "too_old": self.too_old,
            "battles": self.battles,
            "obs": total,
            "unique": len(self.uses),
            "draws": self.draws,
            "illegal_slots": self.illegal,
            "full_share": round(full_obs / total * 100, 1) if total else 0.0,
            "arch": arch,
            "cards": [{"id": i, "uses": n,
                       "share": round(n / total * 100, 1) if total else 0.0}
                      for i, n in sorted(self.card_uses.items(),
                                         key=lambda kv: -kv[1])[:40]],
            "evo": [{"id": i, "uses": n,
                     "share": round(n / total * 100, 1) if total else 0.0}
                    for i, n in sorted(self.evo_uses.items(),
                                       key=lambda kv: -kv[1])[:20]],
            "sig": [{"sl": list(s), "n": n} for s, n in
                    sorted(self.sig_counts.items(), key=lambda kv: -kv[1])[:12]],
            # Частки ВСІХ карток, а не топ-40: для руху за тиждень. Картка, що
            # злітає, до вчора якраз і сиділа за межами топу.
            "cards_all": {str(i): round(n / total * 100, 2)
                          for i, n in self.card_uses.items()} if total else {},
            "evo_all": {str(i): round(n / total * 100, 2)
                        for i, n in self.evo_uses.items()} if total else {},
        }

    def own_decks(self, only=None):
        """
        Колоди по гравцях — для вкладки «Наші».

        Чотирьох КВ-колод гра назовні не показує: у профілі лежить лише одна
        поточна. Зате вони відновлюються звідси, і сходиться: у нашому клані
        39 гравців із рівно чотирма колодами, і в усіх 39 — 32 різні картки,
        жодного перетину, як і вимагає гра.

        **`only` обов'язковий для свого клану.** Кожен бій має два боки, і
        колода СУПЕРНИКА теж має власника — тож без фільтра сюди потрапляє
        півсотні чужих людей на кожного свого. Перший же прогін показав «408
        гравців» у клані, де їх 49. Для мети це байдуже (там рахують колоди,
        а не людей), а тут — ні.
        """
        out = {}
        allowed = {normalized_tag(t) for t in only} if only is not None else None
        for tag, keys in self.player_decks.items():
            if allowed is not None and tag not in allowed:
                continue
            decks = []
            for k in keys:
                st = self.owner_stats.get((tag, k)) or [0, 0, 0]
                # Еволюції теж СВОЇ: сусід міг грати тією самою вісімкою з іншими.
                variants = self.owner_loadouts.get((tag, k)) or {}
                lo = (max(variants.items(), key=lambda kv: (kv[1], -len(kv[0])))[0]
                      if variants else self.modal_loadout(k))
                decks.append({
                    "ids": list(k),
                    "evo": [[i, l] for i, l in lo],
                    "uses": st[0],
                    "wins": st[1],
                    "decided": st[2],
                    "last": self.owner_last.get((tag, k)) or 0,
                })
            decks.sort(key=lambda d: -d["uses"])
            out[tag] = decks
        return out


# --- обхід API -------------------------------------------------------------

def top_war_clans(limit, api_get):
    """Топ кланів КВ. Один запит віддає до 1000 — сторінок тут не треба."""
    data = api_get("locations/global/rankings/clanwars", params={"limit": limit}) or {}
    return [str(x.get("tag") or "") for x in (data.get("items") or []) if x.get("tag")]


def top_ranked_players(limit, api_get):
    """
    Топ-гравці світу з Path of Legend (Ranked).

    Старий `locations/global/rankings/players` порожній — це трофейна дорога,
    якої в грі вже немає. Живий саме сезонний: до 1000 гравців одним запитом.
    Поточний місяць API не віддає, поки сезон не закрився, тому відступаємо
    назад до найсвіжішого доступного. Заміряно 12.09.2026: 2026-09 мовчить,
    2026-08 віддає 1000.

    **Спершу — ЖИВИЙ рейтинг поточного сезону** (`locations/global/pathoflegend/players`,
    погоджено 17.09.2026). Колоди беруться з журналів боїв, тобто сьогоднішні, — отже й гравці
    мають бути сьогоднішні: живий топ-1000 і топ минулого сезону збіглися лише на 344 людини.
    Живий порожній (перші дні місяця, збій) — відступаємо до закритих сезонів, як доти.
    """
    live = api_get("locations/global/pathoflegend/players", params={"limit": limit}) or {}
    items = [x for x in (live.get("items") or []) if x.get("tag")]
    if items:
        tags = [str(x["tag"]) for x in items]
        names = {normalized_tag(x["tag"]): str(x.get("name") or "") for x in items}
        return time.strftime("%Y-%m", time.gmtime()), tags, names
    for back in range(0, 4):
        season = time.strftime("%Y-%m", time.localtime(time.time() - back * 32 * 86400))
        data = api_get("locations/global/pathoflegend/%s/rankings/players" % season,
                       params={"limit": limit}) or {}
        items = [x for x in (data.get("items") or []) if x.get("tag")]
        if items:
            tags = [str(x["tag"]) for x in items]
            # Імена потрібні сетам: сет без ніка — це просто чотири колоди.
            names = {normalized_tag(x["tag"]): str(x.get("name") or "") for x in items}
            return season, tags, names
    logger.error("рейтинг гравців світу порожній за всі перевірені сезони")
    return None, [], {}


def crawl_players(player_tags, api_get, sleep_sec=0.08, budget_sec=None,
                  champion_ids=(), catalog=None, battle_types=None,
                  only_owners=None, on_progress=None, min_time=None, extra=()):
    """
    Обхід за списком ГРАВЦІВ, а не кланів: для Ranked кланів немає взагалі.

    Той самий агрегатор, лише інший вхід і інший тип боїв.
    """
    agg = Aggregator(champion_ids=champion_ids, catalog=catalog,
                     battle_types=battle_types, only_owners=only_owners,
                     min_time=min_time)
    started = time.time()
    requests_made = 0
    for n, tag in enumerate(player_tags):
        if budget_sec and time.time() - started > budget_sec:
            logger.warning("обхід гравців обірвано по часу: %s із %s",
                           n, len(player_tags))
            break
        norm = normalized_tag(tag)
        if not norm:
            continue
        log = api_get(f"players/%23{norm}/battlelog") or []
        requests_made += 1
        if sleep_sec:
            time.sleep(sleep_sec)
        for battle in log:
            agg.add_battle(battle)
            # Той самий журнал годує й інші агрегатори: КВ-сети топ-гравців
            # світу збираються з тих самих запитів, а не другим обходом.
            for other in extra:
                other.add_battle(battle)
        if on_progress:
            on_progress(n + 1, len(player_tags), agg)
    return agg, {"requests": requests_made, "secs": round(time.time() - started)}


def crawl(clan_tags, api_get, sleep_sec=0.08, budget_sec=None,
          champion_ids=(), catalog=None, on_progress=None, min_time=None,
          max_time=None, keep_matches=False):
    """
    Обійти клани та їхні склади, зібрати КВ-колоди.

    `sleep_sec` — гальмо. Токен один на бота й на збирач; без паузи прохід іде
    5.7 запитів/с і живі команди можуть словити 429 посеред дня. З паузою це
    4.0/с — топ-25 за 296 с, топ-50 приблизно за 10 хвилин.

    `budget_sec` — стеля часу. Прохід, що зайшов у ніч і не закінчився, краще
    обрізати: неповна мета корисніша за збирач, який добиває API вранці.
    """
    agg = Aggregator(champion_ids=champion_ids, catalog=catalog, min_time=min_time,
                     max_time=max_time, keep_matches=keep_matches)
    started = time.time()
    requests_made = 0
    scanned = set()          # чиї журнали ми справді читали — фільтр для own_decks
    names, clan_of = {}, {}  # нік і клан кожного — для КВ-сетів «Мети КВ» (deck_meta_run.clan_war_sets)
    for n, tag in enumerate(clan_tags):
        if budget_sec and time.time() - started > budget_sec:
            logger.warning("збір колод обірвано по часу: %s кланів із %s",
                           n, len(clan_tags))
            break
        norm = normalized_tag(tag)
        members = api_get(f"clans/%23{norm}/members") or {}
        requests_made += 1
        for m in (members.get("items") or []):
            mtag = normalized_tag(m.get("tag"))
            if not mtag:
                continue
            scanned.add(mtag)
            names[mtag] = str(m.get("name") or "")
            clan_of[mtag] = norm
            log = api_get(f"players/%23{mtag}/battlelog") or []
            requests_made += 1
            if sleep_sec:
                time.sleep(sleep_sec)
            for battle in log:
                agg.add_battle(battle)
        if on_progress:
            on_progress(n + 1, len(clan_tags), agg)
    return agg, {"requests": requests_made, "secs": round(time.time() - started),
                 "scanned": scanned, "names": names, "clan_of": clan_of}
