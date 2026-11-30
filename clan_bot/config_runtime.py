"""
Модуль пакета clan_bot (колишній фрагмент bot.py).
"""

from .logging_config import *
from dotenv import load_dotenv

# Якщо поруч є файл .env (локально, у git не потрапляє) — підвантажуємо з нього.
# На проді .env немає, тому там нічого не зміниться і піде захардкоджений токен нижче.
load_dotenv()

# ==========================================
# 🔑 ТОКЕНИ (з .env)
# ==========================================
# Твій Telegram Bot Token. Якщо в .env є BOT_TOKEN (напр. токен тестового бота) — використовується він.
BOT_TOKEN = os.environ.get("BOT_TOKEN") or "000000000:PLACEHOLDER_set_BOT_TOKEN_in_env"

# Clash Royale API token (developer.clashroyale.com), bound to the server IP
CLASH_API_TOKEN = os.environ.get("CLASH_API_TOKEN", "")

CLAN_TAG = "GQ9VJUCU"
CLAN_NAME = "Family Ukraine"
# Якщо в .env є DB_FILE (напр. ізольований тестовий файл для міні-аппу) — використовується він.
# Адреса Mini App (HTTPS). Порожньо = команда /app скаже, що застосунок не
# налаштований, замість того щоб віддати непрацюючу кнопку.
MINIAPP_URL = (os.environ.get("MINIAPP_URL") or "").strip().rstrip("/")
# Коротке ім'я Mini App із BotFather (Configure Mini App). Якщо задане,
# застосунок відкривається прямо з групи посиланням t.me/<бот>/<ім'я>;
# без нього в групі лишається тільки перехід у приват.
MINIAPP_SHORT_NAME = (os.environ.get("MINIAPP_SHORT_NAME") or "").strip().lstrip("/")
DB_FILE = os.environ.get("DB_FILE") or "clan_members.json"
# Резервна копія перед кожним успішним збереженням (якщо ПК знеструмило під час запису — відновлення з .bak)
DB_FILE_BAK = os.environ.get("DB_FILE_BAK") or "clan_members.json.bak"
JOKES_FILE = "jokes.txt"

# Скільки разів на день бот нагадує. Ліміт свідомий: більше — це вже не
# нагадування, а спам, і чат перестають читати. Живуть тут, а не в
# handlers_commands, бо ту саму межу мусить знати й Mini App через
# miniapp_queue — дві копії числа рано чи пізно розійшлися б.
CW_CHECK_HOUR_SLOTS = 5
DEFENSE_HOUR_SLOTS = 2

# ID Адмінів та Чатів
OWNER_ID = int(os.environ.get("OWNER_ID") or 300000011)  # demo id, set yours in .env
# Співвласники (власник, 20.11.2026, варіант 2): ті самі ПРАВА, що в OWNER_ID, але сповіщення, резервні копії
# бази й /export_db — лише OWNER_ID. Змінити — CO_OWNER_IDS у .env.
CO_OWNER_IDS = frozenset(int(x) for x in (os.environ.get("CO_OWNER_IDS") or "900000002").replace(" ", "").split(",")
                         if x.strip().isdigit())


def is_bot_owner(uid):
    """Власник бота чи співвласник — для ПРАВ. Кому слати сповіщення, і далі вирішує OWNER_ID."""
    try:
        u = int(uid)
    except (TypeError, ValueError):
        return False
    return u == int(OWNER_ID) or u in CO_OWNER_IDS
SHARED_ACCOUNT_ID = 1087968824

CHAT_ID = int(os.environ.get("CHAT_ID") or -1003600000013)     # Основний чат
LOG_CHAT_ID = int(os.environ.get("LOG_CHAT_ID") or -1001700000001)  # Лог чат
RECEPTION_CHAT_ID = int(os.environ.get("RECEPTION_CHAT_ID") or -1002100000014) # Приймальня

DEFAULT_DEFENSE = "Список на захист ще не встановлено."

# Гайд «Приклад захисту» — надсилається в приват при натисканні кнопки в /defense
DEFENSE_GUIDE_TEXT = """🛡 ГАЙД: ЗАХИСТ ЧОВНА

⛔️ ЧОГО НЕ СТАВИТИ
Захистом грає бот гри, тож частина карт у нього не працює:
❌ Б'ють лише будівлі: Голем, Гігант, Електрогігант, Гоблін-гігант, Лава-гончак, Вершник на кабані, Вершниця на барані, Королівські свині, Стінобої, Повітряна куля
❌ Заклинання — бот їх не кидає зовсім: Вогняна куля, Блискавка, Колода, Стріли тощо
❌ Будівлі — бот ставить їх погано: Хижина варварів, Надгробок, Хижина гоблінів, Пекельна вежа тощо

✅ ЯК ЗБИРАТИ КОЛОДИ
Потрібні юніти, що б'ють у відповідь.
У кожній із 3 колод — одна карта, що тримає і верхню, і нижню лінію.
⭐️ Найкращі: Три мушкетери, Кат, Розбійники, Мушкетер, Маг, Електродракон
🗡 Проти танків: П.Е.К.К.А., Мегалицар, Рекрути, Елітні варвари

👥 ПРИКЛАДИ ПО ГРАВЦЯХ
Усі карти — 15–16 рівня.

Гравець 1
▸ Слот 1: Три мушкетери (15), Рекрути (16), Розбійники (16), Валькірія (16)
▸ Слот 2: Орда міньйонів (16), Мегалицар (16), Принц (16), Монах (16)
▸ Слот 3: Кат (16), Елітні варвари (15), Вишибала (15), Візок з гарматою (16)

Гравець 2
▸ Слот 1: П.Е.К.К.А., Кат, Принц, Вишибала
▸ Слот 2: Мегалицар, Три мушкетери, Валькірія, Розбійники
▸ Слот 3: Відьма, Елітні варвари, Рекрути, Міні П.Е.К.К.А.

Гравець 3
▸ Слот 1: Кат, П.Е.К.К.А., Темний принц, Валькірія
▸ Слот 2: Три мушкетери, Мегалицар, Міні П.Е.К.К.А., Розбійники
▸ Слот 3: Королева лучниць, Рекрути, Вишибала, Монах

Гравець 4
▸ Слот 1: Королева лучниць, Рекрути, Принц, Міні П.Е.К.К.А.
▸ Слот 2: Три мушкетери, Мегалицар, Розбійники, Вишибала
▸ Слот 3: Елітні варвари, Відьма, Валькірія, Візок з гарматою

Гравець 5
▸ Слот 1: Кат, Мегалицар, Валькірія, Принц
▸ Слот 2: Чаклун, П.Е.К.К.А., Візок з гарматою, Вишибала
▸ Слот 3: Три мушкетери, Рекрути, Монах, Темний принц

💡 ЯКЩО КАРТИ НЕМАЄ
✅ Немає потрібної карти 15 рівня — бери найдорожчу за еліксиром карту, що б'є по юнітах.
⛔️ Ніколи: Голем, Гігант, Вершник на кабані, Повітряна куля, будь-які заклинання й будівлі, карти нижче 14 рівня."""

# Гайд для соруків — надсилається з /setup → «Вперед» / друга сторінка (кнопка тестового гайду), у ЛС
SORUKY_COMMANDS_GUIDE_TEXT = """📘 ГАЙД ДЛЯ СОРУКІВ: КОМАНДИ ТА ЛОГІКА

Чат соруків (лог) — де бот показує вхід/вихід і детальні картки новачків. Команди пишуть у тому груповому чаті, де стоїть бот і де ви маєте права адміна (основний, лог або приймальня — задається в застосунку: /app → Налаштування).

━━ ЩОДЕННО ПІД ЧАС КВ ━━
• /check — хто не відіграв колоди сьогодні. У дні гонки це «боржники за сьогодні»; у тренувальні дні між гонками бот показує час до старту КВ (четвер 12:00 за часовим поясом клану з Налаштувань).
• /cw_stats — зведення по поточній гонці (фейм, колоди по кланах групи). У адмінів є кнопки: минулий тиждень, перейти до боржників (як /check).
• /defense — топ гравців на захист човна + кнопки «Тегнути за списком» і «Приклад захисту» (текст колод на захист — одне повідомлення в ЛС).

━━ СКЛАД І ПРИВʼЯЗКА TELEGRAM ━━
• /sync — оновити склад із офіційного API клану в БД (після набору, випилу, перед аналітикою; без успішного API дані можуть бути неповні).
• /link #TAG @username — записати @username у базу. Для стабільного /all краще: reply на повідомлення гравця + /link #TAG (зберігається числовий Telegram id). Якщо лише @username — id додасться, коли гравець напише в чаті цього клану (бот зіставить @ з ремізом).
• /unlink #TAG — зняти привʼязку (поля tg та telegram_user_id); у групі клану — лише для тегів зі складу цього клану.
• /list — склад; ✅ якщо є @username або збережений id для згадок; «лише ID» — теж достатньо для /all.
• /all — скликання: згадує лише привʼязаних гравців цього клану, які зараз у групі; до 7 згадок на повідомлення (емодзі + text_mention, без @ у тексті); якщо багато людей — кілька повідомлень без нумерації; «Скликання завершено» лише в останньому. /all відповіддю на оголошення — усі частини теж відповіддю на нього.

━━ АНАЛІТИКА ━━
• /season — рейтинг поточного сезону по тижнях (картинка) + кнопки минулих сезонів.
• /del_analytics — рейтинг за останні 5 тижнів КВ за формулою бота; потрапляють усі, для кого є дані в логу гонки (або резервні джерела).
• /rating — те саме, але лише ті, хто зараз у складі; якщо API members недоступний, склад береться з БД після останнього успішного /sync.

━━ ТЕКСТ ЗАХИСТУ ━━
• /set_defense ТЕКСТ — новий текст пресету захисту для клану цього чату (усе після команди через пробіл — один рядок повідомлення).

━━ ПРАВА ТА НАЛАШТУВАННЯ ━━
• /addadmin /deladmin (reply на людину) — адміни чату; додають супер/власник чату.
• /addsuper /delsuper — власник бота (OWNER) або локальний власник чату.
• /help — повний список адмін-команд; /admins — поточні ролі.
• /set_clan #TAG [Назва] — привʼязати чат до клану альянсу.
• /app → Налаштування — мова, чати клану (основний / соруків / приймальня), розклад автоперевірок КВ і нагадувань захисту.
• /set_main_chat, /set_log_chat, /set_reception_chat — явно призначити чат роллю, якщо треба.
• Якщо офіційний API Clash недоступний (IP/токен) у годину автоперевірки КВ — бот сам напише в основний чат (і в лог, якщо є); збої /cw_stats — коротке повідомлення в лог.

━━ ЯКЩО «НЕ ПРАЦЮЄ» ━━
• У логах бота status 403 до api.clashroyale.com — на developer.clashroyale.com перевірте токен і список дозволених публічних IP сервера, де запущено бота.
• «Недостатньо даних у логах клану» для аналітики — часто немає доступу до riverracelog; після виправлення API зробіть /sync.
• /all тегає не всіх — потрібен збережений Telegram id (reply + /link або повідомлення гравця в чаті); людина має бути учасником саме цієї групи."""

# English PM guides (same structure as Ukrainian; sent when pm_ui_lang / Telegram is EN)
DEFENSE_GUIDE_TEXT_EN = """🛡 GUIDE: BOAT DEFENSE

⛔️ WHAT NOT TO USE
The game's AI plays the defense, so some cards do nothing for it:
❌ Building-only: Golem, Giant, Electro Giant, Goblin Giant, Lava Hound, Hog Rider, Ram Rider, Royal Hogs, Wall Breakers, Balloon
❌ Spells — the AI never casts them: Fireball, Zap, Log, Arrows, etc.
❌ Buildings — the AI places them badly: Barbarian Hut, Tombstone, Goblin Hut, Inferno Tower, etc.

✅ HOW TO BUILD THE DECKS
You need troops that hit back.
Each of the 3 decks needs one card that holds both lanes.
⭐️ Best: Three Musketeers, Executioner, Rascals, Musketeer, Wizard, Electro Dragon
🗡 Against tanks: P.E.K.K.A, Mega Knight, Recruits, Elite Barbarians

👥 EXAMPLES BY PLAYER
All cards at level 15–16.

Player 1
▸ Slot 1: Three Musketeers (15), Recruits (16), Rascals (16), Valkyrie (16)
▸ Slot 2: Minion Horde (16), Mega Knight (16), Prince (16), Monk (16)
▸ Slot 3: Executioner (16), Elite Barbarians (15), Bowler (15), Cannon Cart (16)

Player 2
▸ Slot 1: P.E.K.K.A, Executioner, Prince, Bowler
▸ Slot 2: Mega Knight, Three Musketeers, Valkyrie, Rascals
▸ Slot 3: Witch, Elite Barbarians, Recruits, Mini P.E.K.K.A

Player 3
▸ Slot 1: Executioner, P.E.K.K.A, Dark Prince, Valkyrie
▸ Slot 2: Three Musketeers, Mega Knight, Mini P.E.K.K.A, Rascals
▸ Slot 3: Archer Queen, Recruits, Bowler, Monk

Player 4
▸ Slot 1: Archer Queen, Recruits, Prince, Mini P.E.K.K.A
▸ Slot 2: Three Musketeers, Mega Knight, Rascals, Bowler
▸ Slot 3: Elite Barbarians, Witch, Valkyrie, Cannon Cart

Player 5
▸ Slot 1: Executioner, Mega Knight, Valkyrie, Prince
▸ Slot 2: Wizard, P.E.K.K.A, Cannon Cart, Bowler
▸ Slot 3: Three Musketeers, Recruits, Monk, Dark Prince

💡 IF YOU LACK A CARD
✅ No level-15 copy of a card — take the highest-elixir card that hits troops.
⛔️ Never: Golem, Giant, Hog Rider, Balloon, any spells or buildings, cards below level 14."""

SORUKY_COMMANDS_GUIDE_TEXT_EN = """📘 STAFF GUIDE: COMMANDS & LOGIC

The staff/log chat is where the bot posts join/leave and detailed newcomer cards. Commands are sent in the group chat where the bot runs and you have admin rights (main, log, or reception — set in the app: /app → Settings).

━━ DAILY DURING CW ━━
• /check — who still owes decks today. On race days = “debtors today”; on training days between races the bot shows time until CW start (Thu 12:00 in the clan timezone from Settings).
• /cw_stats — current race overview (fame, decks per clan in the group). Admins get buttons: last week, jump to debtors (like /check).
• /defense — top players for boat defense + “Tag list” and “Defense sample” (boat-defense deck text — one PM).

━━ ROSTER & TELEGRAM LINKS ━━
• /sync — refresh roster from official clan API into the DB (after recruitment/kicks, before analytics; without a successful API call data may be incomplete).
• /link #TAG @username — store @username in the DB. For reliable /all, reply to the player’s message + /link #TAG (stores numeric Telegram id). If you only set @username, the id is filled when they post in this clan’s chat (bot matches @ to roster).
• /unlink #TAG — remove the link (tg and telegram_user_id); in a clan group, only for tags on this clan’s roster.
• /list — roster; ✅ if @username or stored id; “ID only” is still enough for /all.
• /all — summon: only linked players of this clan who are currently in the group; up to 7 mentions per message (emoji + text_mention, no @ in text); multiple parts if needed (part 1/N); “Summon complete” only on the last message.

━━ ANALYTICS ━━
• /season — current season rating by CW weeks (image) + past season buttons.
• /del_analytics — rating for last 5 CW weeks per bot formula; everyone with data in the race log (or fallback sources).
• /rating — same but current roster only; if API members fails, roster comes from DB after last successful /sync.

━━ DEFENSE TEXT ━━
• /set_defense TEXT — new defense preset for this clan chat (everything after the command in one line).

━━ ROLES & SETTINGS ━━
• /addadmin /deladmin (reply to user) — chat admins; supers/chat owner add more roles.
• /addsuper /delsuper — bot owner (OWNER) or local chat owner.
• /help — full admin command list; /admins — current roles.
• /set_clan #TAG [Name] — link chat to an alliance clan.
• /app → Settings — language, clan chats (main / staff / reception), auto CW check & defense reminder schedule.
• /set_main_chat, /set_log_chat, /set_reception_chat — explicitly assign a chat to a role if needed.
• If official Clash API is down (IP/token) at auto-check time — the bot posts to main (and log if set); /cw_stats failures get a short log message.

━━ IF “IT DOESN’T WORK” ━━
• Bot logs status 403 to api.clashroyale.com — on developer.clashroyale.com check token and allowed public IPs of the server running the bot.
• “Not enough data in clan logs” for analytics — often no riverracelog access; after fixing API run /sync.
• /all doesn’t ping everyone — a stored Telegram id is required (reply + /link or the player posts in chat); they must be a member of this group."""

# Константи
MAX_MESSAGE_LENGTH = 4000
MAX_LIST_CHUNK = 25
TAG_DEBTORS_CHUNK_SIZE = 5
ALL_MEMBERS_CHUNK_SIZE = 7
# Емодзі для візуалу скликання (один на людину, сітка 7 в ряд) — теги все одно відправляються окремо
SUMMON_EMOJI_POOL = [
    "🚠", "🙆", "👩‍🦳", "🚆", "👩‍⚕️", "🍲", "💅", "👨‍🔬", "🤸", "🧑‍🦱", "🏬", "👰", "👨‍⚖️", "🧑‍💻",
    "🍼", "👀", "🫱", "🎐", "🙇", "🕴", "🤘", "📕", "🗄", "🤠", "🦍", "🚵", "♟", "🛡", "⚔️", "🏆",
]
SUMMON_EMOJI_PER_ROW = 7

def _utf16_len(s):
    """Довжина рядка в UTF-16 code units (для Telegram entities)."""
    return sum(1 if ord(c) < 0x10000 else 2 for c in s)

def build_summon_visual(user_name, count):
    """Текст скликання: «X запустив скликання» + сітка емодзі (count штук, 7 в ряд) + «Скликання завершено.»"""
    if count <= 0:
        return f"{user_name} запустив скликання.\n\nСкликання завершено."
    emojis = [SUMMON_EMOJI_POOL[i % len(SUMMON_EMOJI_POOL)] for i in range(count)]
    rows = [emojis[i:i + SUMMON_EMOJI_PER_ROW] for i in range(0, len(emojis), SUMMON_EMOJI_PER_ROW)]
    grid = "\n".join(" ".join(row) for row in rows)
    return f"{user_name} запустив скликання.\n\n{grid}\n\nСкликання завершено."

def build_summon_text_with_mention_entities(users_chunk, intro, outro="", emoji_index_start=0):
    """
    Один рядок емодзі (не більше ALL_MEMBERS_CHUNK_SIZE), кожен — text_mention на відповідного User.
    intro / outro — готові рядки від викликача (мова чату); entities лише на емодзі між ними.
    Повертає (text, entities) для send_message(..., entities=entities).
    """
    if len(users_chunk) > ALL_MEMBERS_CHUNK_SIZE:
        raise ValueError("users_chunk exceeds ALL_MEMBERS_CHUNK_SIZE")
    if not users_chunk:
        return intro + outro, []
    emojis = [
        SUMMON_EMOJI_POOL[(emoji_index_start + i) % len(SUMMON_EMOJI_POOL)]
        for i in range(len(users_chunk))
    ]
    row = " ".join(emojis)
    text = intro + row + outro
    entities = []
    offset = _utf16_len(intro)
    space_u16 = _utf16_len(" ")
    for i, emoji in enumerate(emojis):
        elen = _utf16_len(emoji)
        entities.append(
            types.MessageEntity(
                type="text_mention",
                offset=offset,
                length=elen,
                user=users_chunk[i],
            )
        )
        offset += elen
        if i < len(emojis) - 1:
            offset += space_u16
    return text, entities

def _get_users_for_mentions(chat_id, username_list):
    """Повертає список User об'єктів для username_list (@user). Де немає в кеші — None."""
    result = []
    cache = db.get("users_cache", {})
    for tg_username in username_list:
        username_clean = tg_username.lstrip('@').lower()
        user_id = cache.get(username_clean)
        if user_id:
            try:
                member = bot.get_chat_member(chat_id, user_id)
                if member.status not in ['left', 'kicked']:
                    result.append(member.user)
                else:
                    result.append(None)
            except Exception:
                result.append(None)
        else:
            result.append(None)
    return result

TEMP_MSG_DELAY = 60        # більшість команд — результат 1 хв
CHECK_MSG_DELAY = 60       # /check — 1 хв
CW_STATS_MSG_DELAY = 300   # /cw_stats — 5 хв
ROTATION_MSG_DELAY = 86400  # /rotation, /rotation_all — 24 год
CW_STATS_DEBUG = False     # True — детальні логи збору/прогнозу /cw_stats у рівні INFO (звірка з RoyaleAPI)
# Після правок cw_stats обовʼязково повний перезапуск процесу: python -m clan_bot (або bot.py).

def _cw_stats_trace(msg, *args):
    if CW_STATS_DEBUG:
        logger.info(msg, *args)
    else:
        logger.debug(msg, *args)

ANALYTICS_MSG_DELAY = 3600  # analytics, del_analytics — 1 година

# Миттєвий feedback для «важких» команд (Telegram / Clash API можуть рвати з’єднання)
# Однаковий текст для /analytics, /del_analytics, /del_analytics_curr і кнопок у /setup
COMMAND_BUSY_RATING_IMAGE_UK = "⏳ Формую зображення рейтингу — зачекайте хвильку."
COMMAND_BUSY_RATING_IMAGE_EN = "⏳ Generating the rating image — please wait a moment."
COMMAND_BUSY_ANALYTICS_UK = COMMAND_BUSY_RATING_IMAGE_UK
COMMAND_BUSY_CHART_UK = COMMAND_BUSY_RATING_IMAGE_UK
COMMAND_BUSY_CW_STATS_UK = "⏳ <b>Збираю статистику КВ</b> — зачекайте хвильку."
COMMAND_TRANSPORT_RETRY_UK = (
    "😤 <b>Лихо!</b> Схоже, я був перевантажений запитами або зірвалось з'єднання.\n"
    "Натисніть ще раз <b>ту саму команду</b> через <b>5 секунд</b>."
)

# Офіційний API Clash (403/IP/токен тощо) — один тон для авто /check / кнопок (не плутати з COMMAND_TRANSPORT_*).
CLASH_OFFICIAL_API_UNAVAILABLE_INTRO = (
    "😤 <b>Лихо!</b> Не вдалося отримати дані з офіційного API Clash Royale "
    "(часто це обмеження по IP або токену на developer.clashroyale.com)."
)
CLASH_OFFICIAL_API_UNAVAILABLE_AUTO = (
    CLASH_OFFICIAL_API_UNAVAILABLE_INTRO
    + " Сьогоднішню <b>автоперевірку КВ</b> не виконано — спробуйте пізніше."
)
CLASH_OFFICIAL_API_UNAVAILABLE_CHECK = (
    CLASH_OFFICIAL_API_UNAVAILABLE_INTRO
    + " <b>Перевірку КВ</b> (<code>/check</code>) зараз не виконано — спробуйте пізніше."
)
CLASH_OFFICIAL_API_UNAVAILABLE_DATA = (
    CLASH_OFFICIAL_API_UNAVAILABLE_INTRO
    + " Дані гонки зараз недоступні — спробуйте пізніше."
)

CLASH_OFFICIAL_API_UNAVAILABLE_INTRO_EN = (
    "😤 <b>Ouch!</b> Could not fetch data from the official Clash Royale API "
    "(often IP limits or your token on developer.clashroyale.com)."
)
CLASH_OFFICIAL_API_UNAVAILABLE_AUTO_EN = (
    CLASH_OFFICIAL_API_UNAVAILABLE_INTRO_EN
    + " Today's <b>auto CW check</b> was skipped — try again later."
)
CLASH_OFFICIAL_API_UNAVAILABLE_CHECK_EN = (
    CLASH_OFFICIAL_API_UNAVAILABLE_INTRO_EN
    + " <b>CW check</b> (<code>/check</code>) could not run right now — try again later."
)
CLASH_OFFICIAL_API_UNAVAILABLE_DATA_EN = (
    CLASH_OFFICIAL_API_UNAVAILABLE_INTRO_EN
    + " River race data is unavailable right now — try again later."
)

COMMAND_BUSY_ANALYTICS_EN = COMMAND_BUSY_RATING_IMAGE_EN
COMMAND_BUSY_CHART_EN = COMMAND_BUSY_RATING_IMAGE_EN
COMMAND_BUSY_CW_STATS_EN = "⏳ <b>Collecting CW stats…</b> Please wait."
COMMAND_TRANSPORT_RETRY_EN = (
    "😤 <b>Overload!</b> Looks like I was flooded or the connection dropped.\n"
    "Tap <b>the same command again</b> in <b>5 seconds</b>."
)

LIST_MSG_DELAY = 300       # /list — 5 хв
ME_MSG_DELAY = 60          # /me — 1 хв
DENIED_MSG_DELAY = 30      # «доступна лише Адмінам» — видалити через 30 сек
DEFENSE_MSG_DELAY = 60     # /defense — 1 хв
ADMINS_MSG_DELAY = 60     # /admins — 1 хв
HELP_MSG_DELAY = 60       # /help — 1 хв
RECEPTION_WARN_DELAY = 5
COMMAND_DELETE_DELAY = 10  # повідомлення юзера з командою — видалити через 10 сек
SYS_MSG_DELAY = 60       # системні відповіді (link, sync тощо) — 1 хв
API_TIMEOUT = 15

# Константи для аналітики
SHORT_WEEK_MAX_FAME = 3200
ADJUSTED_SCORE_MULTIPLIER = 4.0 / 3.0
THEORETICAL_MAX_FAME_4_DAYS = 3200
WAR_HISTORY_LIMIT = 15 # Дивимось трохи далі, щоб знайти 5 тижнів
MAX_WEEKS_IN_SEASON = 5
# Синтетичний 4-й бойовий день для аналітики, коли тиждень виглядає як «фініш за ~3 дні»:
# додаємо до слави гравця min(900, слава/3) (і пропорційно колоди), щоб порівняння з повними 4-денними тижнями було чеснішим.
ANALYTICS_SYNTHETIC_DAY4_MAX_FAME = 900
# Евристика «гонка фактично за ~3 бойові дні» (синтетичний 4-й день у аналітиці).
# API не дає прапорця «фініш за 3 дні» — оцінюємо розподіл decksUsed серед активних (decks>0).
ANALYTICS_3DAY_MIN_ACTIVE_PLAYERS = 3
ANALYTICS_3DAY_MAX_DECKS_WEEK = 16  # вище — не звичайний тиждень 4×4 (колізей тощо)
ANALYTICS_3DAY_MAX_FRAC_GT12 = 0.20  # не більшість «добирає» 4-й день (>12 колод)
ANALYTICS_3DAY_MIN_FRAC_GE12 = 0.72  # основний поріг: частка з >=12 (3 повні дні по 4)
ANALYTICS_3DAY_MEDIAN_MAX_DECKS = 12  # типовий гравець не виходить за «3×4»
# М’якший шар: частина складу не добила до 12, але розподіл усе одно «короткий тиждень»
ANALYTICS_3DAY_SOFT_MIN_FRAC_GE12 = 0.60
ANALYTICS_3DAY_SOFT_MIN_FRAC_GE10 = 0.82  # хоча б ~2.5 дні по 4 у більшості
ANALYTICS_3DAY_SOFT_MAX_FRAC_GT12 = 0.15
# Жорсткий шар при бойовому дні 3 (ранній сигнал)
ANALYTICS_3DAY_STRONG_MIN_FRAC_GE12 = 0.85
ANALYTICS_3DAY_STRONG_MAX_FRAC_GT12 = 0.12
# Авто-пиво / узгоджена перевірка: мін. бойовий день, щоб не палити повідомлення на 3-му дні.
AUTO_CW_BEER_MIN_BATTLE_DAY = 4
MIN_CLAN_FAME_FOR_STATS = 5000  # Мінімальна Fame клану для врахування в статистиці
# Зливний тиждень: (1) явний список (сезон, тиждень 1-based) — завжди не йде в Суму; (2) якщо сума слави за тиждень < 80k — теж не йде
THROW_WEEKS_EXPLICIT = {(127, 4)}  # наприклад: сезон 127, 4-й тиждень зливались
THROW_WEEK_FAME_THRESHOLD = 80000
SCHEDULER_CHECK_INTERVAL = 15
SYNC_INTERVAL_MINUTES = 2   # кожні 2 хв — вхід/вихід із клану помічається майже одразу
# Чому саме 2: за такт бот робить по два запити на клан (склад + гонка).
# Для восьми кланів це ~480 запитів на годину — далеко від будь-яких лімітів,
# зате гравець потрапляє в чат за пару хвилин, а не за п'ять.
TIME_BASED_JOBS_INTERVAL_SEC = 30  # кожні 30 с — авто КВ/захист, щоб не пропустити хвилину
# Легкий ping api.clashroyale.com (планувальник) + алерт у лог після серії невдач
CLASH_API_HEALTHCHECK_MINUTES = 15
CLASH_API_HEALTH_PROBE_FAIL_STREAK = 3
CLASH_API_HEALTH_ALARM_THROTTLE_SEC = 4 * 3600
RIVERRACELOG_LIMIT = 50   # скільки тижнів тягнути з API (щоб було 4–5 тиж. на сезон і більше минулих сезонів)

from .i18n import tr as _tr_lang


def clash_official_api_unavailable_auto(lang):
    return _tr_lang(lang, CLASH_OFFICIAL_API_UNAVAILABLE_AUTO, CLASH_OFFICIAL_API_UNAVAILABLE_AUTO_EN)


def clash_official_api_unavailable_check(lang):
    return _tr_lang(lang, CLASH_OFFICIAL_API_UNAVAILABLE_CHECK, CLASH_OFFICIAL_API_UNAVAILABLE_CHECK_EN)


def clash_official_api_unavailable_data(lang):
    return _tr_lang(lang, CLASH_OFFICIAL_API_UNAVAILABLE_DATA, CLASH_OFFICIAL_API_UNAVAILABLE_DATA_EN)


def command_busy_analytics(lang):
    return _tr_lang(lang, COMMAND_BUSY_ANALYTICS_UK, COMMAND_BUSY_ANALYTICS_EN)


def command_busy_chart(lang):
    return _tr_lang(lang, COMMAND_BUSY_CHART_UK, COMMAND_BUSY_CHART_EN)


def command_busy_cw_stats(lang):
    return _tr_lang(lang, COMMAND_BUSY_CW_STATS_UK, COMMAND_BUSY_CW_STATS_EN)


def command_transport_retry(lang):
    return _tr_lang(lang, COMMAND_TRANSPORT_RETRY_UK, COMMAND_TRANSPORT_RETRY_EN)


# Ініціалізація бота.
#
# `num_threads` — скільки людей бот обслуговує ОДНОЧАСНО. Довго тут стояло
# `bot.threaded = False`, тобто рівно один: усі команди всіх шести кланів
# ставали в одну чергу, і поки хтось чекав картинку статистики (малювання
# графіка) або відповідь API гри, решта дивилась у порожній екран. Ставили це
# заради тиші в лозі при 409 Conflict — а 409 буває тоді, коли локальна копія
# бота запущена одночасно з бойовою, тобто лише під час розробки. Зручність
# для розробника коштувала пропускної здатності всього бота.
#
# Шість, а не більше: важкі місця тут — це чекання мережі (Telegram, API гри)
# і малювання картинок. Перше від потоків виграє повністю, друге — частково,
# бо рахує процесор. Далі росте не швидкість, а шанс, що два обробники
# одночасно правлять базу.
bot = telebot.TeleBot(BOT_TOKEN, num_threads=6)

# Long polling: HTTP read timeout має бути суттєво більшим за long_polling_timeout getUpdates.
# Інакше на «тихій» мережі / лагах Telegram ловимо ReadTimeout під час очікування оновлень.
import telebot.apihelper as _tele_apihelper

# Long poll: менше значення → швидший Ctrl+C (max ~N с очікування getUpdates)
TELEGRAM_LONG_POLL_SECONDS = int(os.environ.get("TELEGRAM_LONG_POLL_SECONDS", "20"))
_tele_apihelper.READ_TIMEOUT = float(
    int(os.environ.get("TELEGRAM_READ_TIMEOUT", TELEGRAM_LONG_POLL_SECONDS + 80))
)

# Налаштування сесії API
api_session = requests.Session()
api_session.headers.update({"Authorization": f"Bearer {CLASH_API_TOKEN}"})
# Опційно: проксі до api.clashroyale.com (фіксований IP / сервіс на кшталт RoyaleAPI proxy)
_clash_api_proxy = (os.environ.get("CLASH_API_PROXY") or os.environ.get("HTTPS_PROXY") or "").strip()
if _clash_api_proxy:
    api_session.proxies.update({"http": _clash_api_proxy, "https": _clash_api_proxy})
    logger.info("Clash API session uses proxy from env (CLASH_API_PROXY / HTTPS_PROXY)")

# Глобальні блокування
plot_lock = threading.Lock()
db_lock = threading.Lock()
_api_cache = {}
_cache_lock = threading.Lock()
_player_api_cache = {}
_clan_info_cache = {}
PLAYER_API_CACHE_TTL_SEC = 300
CLAN_INFO_CACHE_TTL_SEC = 300
_last_ttl_cache_cleanup_ts = 0.0
CACHE_CLEANUP_INTERVAL_SEC = 60

