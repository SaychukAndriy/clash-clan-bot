"""
Реєстр модулів — єдине джерело правди для бота й застосунку.

Дві категорії, і різниця між ними принципова.

БАЗОВА ЗБІРКА — те, заради чого бота ставлять: перевірка колод, захист корабля,
ротація, аналітика. Вона не вимикається. Клан без перевірки КВ — це вже не цей
бот, а вибір «вимкнути половину й дивуватись, чому тихо» нікому не потрібен.

ДОДАТКОВІ МОДУЛІ — те, що потрібне не всім. Альянс із одного клану не має чого
ротувати між кланами; комусь не треба, щоб бот писав людям у приват. Вимкнений
модуль ховає свої команди з меню «/» і перестає їх виконувати.
"""

MODULES = [
    # ---------------------------------------------------------- базова збірка
    # Порядок тут = порядок у списку застосунку.
    {
        "id": "cw_check",
        "core": True,
        "commands": ["check", "cw_stats", "penalties", "prichina"],
        "label_uk": "🛡 Перевірка КВ",
        "label_en": "🛡 CW Check",
        "desc_uk": "Перевірка колод, штрафники, причини пропусків",
        "desc_en": "Deck checks, penalty list, skip reasons",
        "help_uk": "Щодня рахує, хто скільки колод відіграв у Клановій війні, і показує "
                   "боржників. Сюди ж належать причини пропусків і список штрафників.",
        "help_en": "Counts how many CW decks everyone played and lists who still owes. "
                   "Skip reasons and the penalty list belong here too.",
    },
    {
        "id": "boat_defense",
        "core": True,
        "commands": ["defense"],
        "label_uk": "⚓ Захист корабля",
        "label_en": "⚓ Boat Defense",
        "desc_uk": "Нагадування і топ-15 на захист",
        "desc_en": "Reminders and top-15 defense list",
        "help_uk": "Нагадує в чат про захист корабля і показує топ-15 гравців за рівнем "
                   "колекції, які мають його ставити.",
        "help_en": "Reminds the chat about boat defense and shows the top-15 by collection "
                   "level who should set it.",
    },
    {
        "id": "rotation",
        "core": True,
        "commands": ["rotation"],
        "label_uk": "🔄 Ротація",
        "label_en": "🔄 Rotation",
        "desc_uk": "Хто підвищується/понижується в чаті соруків",
        "desc_en": "Who moves up/down in the staff chat",
        "help_uk": "У чаті соруків показує, кого варто підвищити до старійшини, кого "
                   "ротувати, і готує чернетку поста після КВ.",
        "help_en": "In the staff chat it shows who deserves Elder, who should rotate, and "
                   "drafts the post-CW announcement.",
    },
    {
        "id": "analytics",
        "core": True,
        "commands": ["analytics", "del_analytics_curr", "season", "rating", "history", "list", "me"],
        "label_uk": "📊 Аналітика сезону",
        "label_en": "📊 Season Analytics",
        "desc_uk": "Рейтинги гравців по тижням КВ",
        "desc_en": "Player rankings by CW week",
        "help_uk": "Рейтинг гравців за славою по тижнях сезону. Показує, хто тримає рівень "
                   "весь сезон, а хто відіграв один тиждень і зник.",
        "help_en": "Player ranking by fame across the season. Shows who keeps the pace all "
                   "season and who played one week and vanished.",
    },
    # ------------------------------------------------------- додаткові модулі
    {
        "id": "alliance",
        "core": False,
        "commands": ["rotation_all", "alliance_week"],
        "label_uk": "🏰 Альянс",
        "label_en": "🏰 Alliance",
        "desc_uk": "Ротація між кланами і тижневий звіт альянсу",
        "desc_en": "Cross-clan rotation and the alliance weekly report",
        "help_uk": "Потрібен, лише коли кланів кілька. Додає ротацію між кланами альянсу і "
                   "спільний тижневий звіт. Альянсу з одного клану вимикай — команди "
                   "просто зникнуть із меню.",
        "help_en": "Only useful with several clans. Adds cross-clan rotation and a shared "
                   "weekly report. With a single clan turn it off — the commands just "
                   "disappear from the menu.",
    },
    {
        # 07.10.2026 (так хоче власник): халява — окремим модулем. Вимкнений — бот не постить її в чат
        # клану, а перемикача «🎁 Безкоштовні нагороди» в «Налаштуваннях» немає.
        "id": "freebies",
        "core": False,
        "commands": [],
        "label_uk": "🎁 Безкоштовні нагороди",
        "label_en": "🎁 Free rewards",
        "desc_uk": "Халява Clash Royale — у чат клану з картинкою і кнопкою «Забрати»",
        "desc_en": "Clash Royale freebies — to the clan chat with a picture and a “Claim” button",
        "help_uk": "Що: бот сам знаходить безкоштовні нагороди Clash Royale — золото, скрині, емодзі, банери, "
                   "коди магазину — і перевіряє сайти кожні 10 хвилин.\n"
                   "Куди: пост із картинкою, датою «діє до…» і кнопкою «🎁 Забрати» — в основний чат клану. "
                   "Під постом кнопка, щоб гравець отримував халяву ще й у приват.\n"
                   "Як: кожну знахідку спершу перевіряє власник бота — у чат іде лише справжня роздача.\n"
                   "Додає: перемикач «🎁 Безкоштовні нагороди» внизу «Налаштувань» — ним можна тимчасово "
                   "вимкнути пости, не вимикаючи модуль.",
        "help_en": "What: the bot finds free Clash Royale rewards by itself — gold, chests, emotes, banners, store "
                   "codes — checking the sites every 10 minutes.\n"
                   "Where: a post with a picture, an “available until…” date and a “🎁 Claim” button goes to the "
                   "clan's main chat. A button under it lets players get freebies in DM too.\n"
                   "How: the bot owner checks every find first — only real giveaways reach the chat.\n"
                   "Adds: a “🎁 Free rewards” switch at the bottom of Settings — to pause the posts without "
                   "turning the module off.",
    },
    {
        "id": "dm_reminders",
        "core": True,
        "commands": ["remind", "reminders"],
        "label_uk": "✉️ Нагадування в приват",
        "label_en": "✉️ Direct reminders",
        "desc_uk": "Бот пише гравцям особисто про колоди й захист",
        "desc_en": "The bot messages players about decks and defense",
        "help_uk": "Розсилка боржникам в особисті плюс власні налаштування гравця: він сам "
                   "обирає, о котрій йому нагадувати. Вимкнеш — бот писатиме лише в чат.",
        "help_en": "Direct messages to debtors plus each player's own schedule. Turn it off "
                   "and the bot only writes in the chat.",
    },
    {
        "id": "cw_rivals",
        "core": True,
        "commands": ["cw_rivals", "rivals"],
        "label_uk": "⚔️ Суперники в гонці",
        "label_en": "⚔️ Race rivals",
        "desc_uk": "Зведення по всій групі гонки картинкою",
        "desc_en": "The whole race group as one picture",
        "help_uk": "Показує не лише свій клан, а всю групу гонки: хто скільки набив і як "
                   "рухається. Корисно, коли боретесь за перше місце.",
        "help_en": "Shows the whole race group, not just your clan: who scored what and how "
                   "it moves. Useful when fighting for first place.",
    },
    {
        "id": "roll_call",
        "core": True,
        "hidden": True,
        "commands": ["all"],
        "label_uk": "📣 Скликання",
        "label_en": "📣 Roll call",
        "desc_uk": "Команда /all тегає всіх прив'язаних",
        "desc_en": "/all pings everyone linked",
        "help_uk": "Одна команда пінгує весь склад. Дієво і дратівливо водночас — якщо в "
                   "чаті й так читають, спокійніше тримати вимкненим.",
        "help_en": "One command pings the whole roster. Effective and annoying at once — if "
                   "the chat is read anyway, keep it off.",
    },
    {
        "id": "triggers",
        "core": True,
        "commands": [],
        "label_uk": "💬 Слова-тригери",
        "label_en": "💬 Word triggers",
        "desc_uk": "«гонка» замість /check, «стата» замість /cw_stats",
        "desc_en": "\"гонка\" instead of /check, \"стата\" instead of /cw_stats",
        "help_uk": "Замість команди можна написати саме слово. Спрацьовує, лише якщо все "
                   "повідомлення — це те слово, тож «як там гонка?» бота не смикає.",
        "help_en": "A bare word works instead of the command. It fires only when the whole "
                   "message is that word, so \"как там гонка?\" does not trigger it.",
    },
]

MODULE_IDS = tuple(m["id"] for m in MODULES)
# Те, що показуємо в конструкторі. Скликання працює, але згадувати про нього в
# списку сенсу немає: одна команда, яку або знають, або вона нікому не потрібна.
VISIBLE_MODULES = tuple(m for m in MODULES if not m.get("hidden"))
CORE_MODULE_IDS = tuple(m["id"] for m in MODULES if m.get("core"))
OPTIONAL_MODULE_IDS = tuple(m["id"] for m in MODULES if not m.get("core"))

# Команда -> модуль, який її дає. Потрібно, щоб гасити команду в одному місці,
# а не розставляти перевірку в кожному обробнику.
COMMAND_MODULE = {
    cmd: m["id"]
    for m in MODULES
    if not m.get("core")
    for cmd in m["commands"]
}
