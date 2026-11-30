"""
Гайд «від А до Я» — єдине джерело правди для застосунку й бота.

Текст лежить тут, а не у верстці, з тієї ж причини, що й описи модулів у
`modules_registry.py`: один опис на весь проєкт. Застосунок бере розділи через
`/api/guide`, і той самий текст зможе піти в чат командою бота — без другої
копії, яка тихо розійдеться з першою.

Кожен розділ — словник із блоками. Блок має тип, і саме тип вирішує вигляд:
верстка ніде не здогадується про зміст, а текст ніде не знає про CSS.

    p      звичайний абзац
    steps  нумеровані кроки (список рядків)
    tip    порада в рамці
    warn   застереження в рамці
    cmd    команда: {"c": "/setup", "d_uk": "що вона робить", "d_en": ...}
    shot   знімок екрана: {"img": "connect-setup.png", "cap_uk": "підпис", ...}
           файл лежить у miniapp/static/guide/

Тексти пишемо для керівника клану, а не для програміста: що натиснути і що
станеться, без слів «ендпоїнт», «конфіг», «токен».
"""

GUIDE = [
    {
        "id": "intro",
        "group": "start",
        "icon": "👋",
        "title_uk": "Що це за бот і кому він корисний",
        "title_en": "What this bot is and who it helps",
        "lead_uk": "Почни звідси",
        "lead_en": "Start here",
        "blocks": [
            {
                "t": "p",
                "id": "about",
                "uk": "CR Clan Helper — помічник кланів Clash Royale у Telegram. Він сам щодня дивиться в гру: хто "
                      "скільки колод Кланової війни (КВ) відіграв, хто прийшов і пішов, як іде гонка — і пише про це "
                      "в чат клану. Дані беруться з офіційного API гри, тож руками нічого вносити не треба.",
                "en": "CR Clan Helper is an assistant for Clash Royale clans in Telegram. Every day it checks the game "
                      "itself: who played how many Clan War decks, who joined and left, how the race goes — and posts "
                      "it to the clan chat. Data comes from the official game API, so nothing is entered by hand.",
            },
            {
                "t": "steps",
                "id": "who",
                "uk": [
                    "Сорукам — склад із прив'язками, хто не відіграв КВ, нагадування тегом або в приват, захист "
                    "корабля, аналітика гравців по тижнях, суперники в гонці, мета колод.",
                    "Гравцям — нагадування в приват у зручні години, причина пропуску, власний профіль із боями й "
                    "прогресом, колоди топ-кланів із копіюванням у гру.",
                    "Альянсу з кількох кланів — ротація між кланами, спільний тижневий звіт, приймальня для новачків.",
                ],
                "en": [
                    "Co-leaders — the roster with links, who has not played war, reminders by tag or in private, "
                    "boat defense, player analytics by week, race rivals, the deck meta.",
                    "Players — private reminders at hours they choose, absence reasons, their own profile with "
                    "battles and progress, top clans' decks copied into the game.",
                    "An alliance of several clans — rotation between clans, a shared weekly report, a reception "
                    "chat for newcomers.",
                ],
            },
            {
                "t": "p",
                "id": "where",
                "uk": "Живе бот у двох місцях: у чаті клану (списки, теги, звіти) і в застосунку — кнопці меню в "
                      "приваті з ботом. Нижнє меню застосунку: «Профіль», «Склад», «Аналітика», «Гонка», «Колоди». "
                      "Соруку там ще «Ще» — «Звіти», «Налаштування» й «Модулі»; власнику бота — корона. Вкладку, "
                      "на якій ти зараз, підсвічує золотий квадрат.",
                "en": "The bot lives in two places: the clan chat (lists, tags, reports) and the app — the menu button "
                      "in your private chat with the bot. The app's bottom menu: “Profile”, “Roster”, “Analytics”, "
                      "“Race”, “Decks”. Co-leaders also get “More” — “Reports”, “Settings” and “Modules”; the bot "
                      "owner — a crown. The gold square marks the tab you are on.",
            },
            {
                "t": "tip",
                "id": "next",
                "uk": "Керуєш кланом — далі «Як підключити клан». Ти гравець — переходь одразу до групи «Гравцю»: "
                      "підключати тобі нічого не треба.",
                "en": "You lead a clan — next is “How to connect a clan”. You are a player — go straight to the "
                      "“For players” group: you do not need to connect anything.",
            },
            {
                "t": "shot",
                "img": "g-nav.png",
                "img_en": "g-nav.en.png",
                "cap_uk": "Нижнє меню: золотий квадрат — вкладка, на якій ти зараз",
                "cap_en": "The bottom menu: the gold square is the tab you are on",
            },
            {
                "t": "shot",
                "img": "g-more.png",
                "img_en": "g-more.en.png",
                "cap_uk": "«Ще» соруку: звіти, налаштування й модулі; рамка — де ти зараз",
                "cap_en": "“More” for co-leaders: reports, settings and modules; the frame is where you are",
            },
            {
                "t": "tip",
                "id": "channel",
                "uk": "📢 Канал новин @crclanhelper_news: щосереди мета КВ (2 сети гравців топ-100 світу й найсильніший "
                      "сет мети, з копіюванням у гру), щоп'ятниці «Недооцінений сет тижня», щонеділі «🧩 Що качати цього "
                      "тижня», щовівторка «🛡 Контра тижня» (що б'є найпопулярнішу колоду мети), щопонеділка «🇺🇦 Рух "
                      "рейтингу України» (картинка: топ-10 кланів з емблемами, кубками, славою, колодами й кращим "
                      "гравцем), 🎬 нові ролики й статті Clash Royale українською, а ще бафи й підсилені картки "
                      "сезону, халява з магазину, оновлення бота й «Фішка тижня». Під постом мети — «🔔 Надсилати "
                      "мету мені щосереди»: бот шле її в приват. Хештеги (#мета_кв, #сет_тижня, #що_качати, #контра, #рейтинг_україни…) — тап, і "
                      "видно всі такі пости.",
                "en": "📢 News channel @crclanhelper_news (in Ukrainian): war meta every Wednesday (2 sets of world "
                      "top-100 finishers and the strongest meta set, copied into the game), the “Hidden-gem set” on "
                      "Fridays, “🧩 What to upgrade this week” on Sundays, “🛡 Counter of the week” on Tuesdays (what "
                      "beats the most popular meta deck), “🇺🇦 Ukraine ranking moves” on Mondays (a picture: top-10 clans "
                      "with badges, trophies, fame, decks and the best player), 🎬 new Clash Royale videos and "
                      "articles, plus season buffs and boosted cards, shop freebies, bot updates and the “Tip of the "
                      "week”. Under the meta post — “🔔 Send me the meta every Wednesday”: the bot DMs it to you. Tap a hashtag to see all "
                      "such posts.",
            },
            {
                "t": "tip",
                "id": "tour",
                "uk": "🧭 Уперше відкрив вкладку — застосунок проведе по ній кроками: жовта рамка навколо кнопки, "
                      "«Крок 2 з 5» і пояснення, «Далі ›» або «Пропустити тур». Захочеш пройти ще раз — "
                      "«🧭 Показати підказки знову» вгорі цього гайда.",
                "en": "🧭 The first time you open a tab, the app walks you through it step by step: a yellow frame "
                      "around a button, “Step 2 of 5” and a note, “Next ›” or “Skip the tour”. Want it again — "
                      "“🧭 Show tab tips again” at the top of this guide.",
            },
            {
                "t": "warn",
                "id": "unofficial",
                "uk": "Неофіційний продукт, не схвалений Supercell. Clash Royale — торгова марка Supercell. "
                      "Докладніше: www.supercell.com/fan-content-policy.",
                "en": "This material is unofficial and is not endorsed by Supercell. For more information see "
                      "Supercell's Fan Content Policy: www.supercell.com/fan-content-policy.",
            },
        ],
    },
    {
        "id": "connect",
        "group": "start",
        "icon": "🔌",
        "title_uk": "Як підключити клан",
        "title_en": "How to connect a clan",
        "lead_uk": "Від першого повідомлення боту — близько хвилини",
        "lead_en": "From the first message to the bot — about a minute",
        "blocks": [
            {
                "t": "p",
                "id": "who",
                "uk": "Підключає клан адміністратор чату клану в Telegram. Знадобиться лише тег клану з гри — він під "
                      "назвою клану й починається з #.",
                "en": "A clan chat administrator in Telegram connects the clan. All you need is the clan tag from the "
                      "game — it is under the clan name and starts with #.",
            },
            {
                "t": "steps",
                "id": "steps",
                "uk": [
                    "Знайди бота в Telegram і натисни «Старт» (або надішли /start).",
                    "Натисни «🛡 Я сорук клану», потім «🔌 Підключити клан».",
                    "Унизу з'явиться кнопка «📌 Обрати чат клану». Telegram покаже лише групи, де ти адміністратор, і "
                    "сам додасть туди бота адміністратором. Без прав адміна бот не бачить повідомлень і не може "
                    "нікого тегати.",
                    "Надішли тег клану. Бот покаже емблему, назву й кількість гравців — перевір, що це твій клан. "
                    "Там само мова, якою бот писатиме в чат клану (кнопкою можна змінити), і «✅ Так, підключити».",
                    "Бот одразу підтягне склад, а в чаті клану напише, що клан підключено. Права в боті й доступ до "
                    "налаштувань отримуєш ти; інших соруків додаси сам (див. «Перший день після підключення»).",
                    "Є окремий чат соруків? Обери його тією ж кнопкою — туди підуть службові звіти. Нема — "
                    "«Пропустити», тоді все йтиме в чат клану.",
                    "Готово: бот покаже, що зроблено, і дасть кнопки «🚀 Відкрити застосунок» і «❓ Як це працює».",
                ],
                "en": [
                    "Find the bot in Telegram and tap “Start” (or send /start).",
                    "Tap “🛡 I lead a clan”, then “🔌 Connect a clan”.",
                    "A “📌 Pick the clan chat” button appears below. Telegram shows only groups where you are an "
                    "administrator and adds the bot there as an administrator. Without admin rights the bot cannot "
                    "see messages or tag anyone.",
                    "Send the clan tag. The bot shows the badge, name and player count — check it is your clan. "
                    "It also shows the language the bot will use in the clan chat (a button changes it), then "
                    "“✅ Yes, connect”.",
                    "The bot pulls the roster right away and posts in the clan chat that the clan is connected. The "
                    "bot rights and the settings go to you; you add other co-leaders yourself (see “First day”).",
                    "Have a separate staff chat? Pick it with the same button — service reports go there. None — "
                    "“Skip”, then everything goes to the clan chat.",
                    "Done: the bot shows what was set up and gives “🚀 Open the app” and “❓ How it works” buttons.",
                ],
            },
            {
                "t": "shot",
                "id": "clantag",
                "img": "tg-game-clantag.jpg",
                "cap_uk": "Тег клану в грі: відкрий клан → значок списку праворуч → «Clan tag» → «Copy Tag»",
                "cap_en": "The clan tag in the game: open the clan → the list icon on the right → “Clan tag” → “Copy Tag”",
            },
            {
                "t": "shot",
                "id": "pickchat",
                "img": "tg-connect-4-addbot.jpg",
                "cap_uk": "Telegram сам питає дозвіл і сам видає боту права — налаштовувати нічого не треба",
                "cap_en": "Telegram asks for permission and grants the bot its rights itself — nothing to set up",
            },
            {
                "t": "tip",
                "id": "group",
                "uk": "Інший шлях — прямо в групі: додай бота в чат клану й зроби адміністратором. Бот привітається "
                      "й спитає мову чату; далі відповідай на його повідомлення тегом клану, перевір картку й натисни "
                      "«✅ Так, підключити». Службові повідомлення кроків бот прибере сам, а в чаті лишить «Що далі». "
                      "Не хочеш у групі — там є кнопка «🔒 Краще в приваті».",
                "en": "Another way — right in the group: add the bot to the clan chat and make it an administrator. The "
                      "bot says hi and asks the chat language; then reply to its message with the clan tag, check the "
                      "card and tap “✅ Yes, connect”. The bot removes the step messages itself and leaves “What next” "
                      "in the chat. Prefer not to do it in the group — there is a “🔒 Rather in private” button.",
            },
            {
                "t": "warn",
                "id": "rules",
                "uk": "Підключити клан може лише адміністратор чату, і лише до одного чату. Клан уже підключений "
                      "деінде — бот скаже, до кого звернутись. Права в боті отримує лише той, хто підключав: адміни "
                      "групи в Telegram самі прав у боті не мають — соруків додаєш ти. Кнопка застосунку в самій групі "
                      "не працює — це обмеження Telegram; застосунок відкривається з привату з ботом.",
                "en": "Only a chat administrator can connect a clan, and only to one chat. If the clan is already "
                      "connected elsewhere, the bot tells you whom to contact. Only the person who connected gets bot "
                      "rights: Telegram group admins get none by themselves — you add co-leaders. The app button does "
                      "not work inside a group — a Telegram limitation; the app opens from your private chat with the "
                      "bot.",
            },
        ],
    },
    {
        "id": "firstday",
        "group": "start",
        "icon": "✅",
        "title_uk": "Перший день після підключення",
        "title_en": "The first day after connecting",
        "lead_uk": "Що налаштувати, щоб бот працював на повну",
        "lead_en": "What to set up so the bot works fully",
        "blocks": [
            {
                "t": "p",
                "id": "app",
                "uk": "Майже все налаштовується в застосунку, а не командами: відкрий його кнопкою меню в приваті з "
                      "ботом. У чаті лишається лише прив'язка гравців.",
                "en": "Almost everything is set up in the app, not with commands: open it with the menu button in your "
                      "private chat with the bot. Only linking players stays in the chat.",
            },
            {
                "t": "steps",
                "id": "list",
                "uk": [
                    "«Ще» → «Налаштування» → часовий пояс клану й мова, якою бот пише в чат. Від пояса залежать усі "
                    "години. Кінець бойового дня бот визначає сам.",
                    "Там само — години перевірки КВ (до 5 на день) і нагадування про захист (до 2). Не обереш — "
                    "бот не нагадуватиме сам.",
                    "Перемикачі: тегати боржників одразу після списку, захист, пост мети колод щосереди. Приват "
                    "кожен гравець вмикає собі сам — /reminders.",
                    "Прив'яжи гравців до Telegram. «Склад» → фільтр «без Telegram» покаже кого. У чаті клану "
                    "відповідай на повідомлення гравця з його тегом одним словом «лінк» (або командою /link #ТЕГ).",
                    "Попроси гравців один раз натиснути посилання від бота (воно є в підсумку підключення) — тоді "
                    "нагадування в приват до них дійдуть.",
                    "Додай соруків: права в боті має лише той, хто підключав (адмінка групи в Telegram прав не "
                    "дає). Відповідай на повідомлення сорука командою /addadmin або /addsuper — або «Ще» → "
                    "«Налаштування» → «👥 Соруки клану».",
                    "«Ще» → «Модулі» → вимкни «Альянс», якщо клан сам по собі: зайві команди зникнуть із меню.",
                ],
                "en": [
                    "“More” → “Settings” → the clan time zone and the language the bot uses in the chat. All hours "
                    "depend on the time zone. The bot finds the battle day end itself.",
                    "In the same place — war check hours (up to 5 a day) and defense reminder hours (up to 2). Pick "
                    "none — and the bot will not remind on its own.",
                    "Switches: tag debtors right after the list, defense, the weekly deck meta post on Wednesdays. "
                    "Private reminders each player turns on for themselves — /reminders.",
                    "Link players to Telegram. “Roster” → the “no Telegram” filter shows whom. In the clan chat reply "
                    "to a player's message with their tag with one word, “link” (or /link #TAG).",
                    "Ask players to tap the bot's link once (it is in the connection summary) — then private reminders "
                    "reach them.",
                    "Add co-leaders: only the person who connected has bot rights (being a Telegram group admin "
                    "gives none). Reply to a co-leader's message with /addadmin or /addsuper — or “More” → "
                    "“Settings” → “👥 Clan staff”.",
                    "“More” → “Modules” → turn off “Alliance” if the clan is on its own: extra commands leave the menu.",
                ],
            },
            {
                "t": "tip",
                "id": "card",
                "uk": "Не пам'ятаєш, що вже зроблено? Угорі «Налаштувань» картка «✅ Що ще налаштувати» показує, чого "
                      "бракує: годин, прив'язок чи чату соруків. Коли все готово — картка зникає сама.",
                "en": "Not sure what is done? At the top of “Settings” the “✅ Still to set up” card shows what is "
                      "missing: hours, links or a staff chat. Once everything is ready the card disappears.",
            },
            {
                "t": "tip",
                "id": "wait",
                "uk": "Аналітика й гонка наповнюються з часом: бот бачить ~10 останніх тижнів КВ із гри, а розбивку "
                      "по днях і прогрес гравців записує сам, починаючи з дня підключення.",
                "en": "Analytics and the race fill up over time: the bot sees the last ~10 war weeks from the game, and "
                      "records daily breakdowns and player progress itself, starting from the day you connect.",
            },
            {
                "t": "cmd",
                "c": "/link #TAG",
                "d_uk": "відповіддю на повідомлення гравця — прив'язати його до Telegram",
                "d_en": "as a reply to a player's message — link them to Telegram",
            },
            {
                "t": "cmd",
                "c": "/addadmin",
                "d_uk": "відповіддю на повідомлення — дати людині права сорука в цьому чаті",
                "d_en": "as a reply — give that person co-leader rights in this chat",
            },
        ],
    },
    {
        "id": "plan",
        "group": "start",
        "icon": "💛",
        "title_uk": "Підтримка автора",
        "title_en": "Supporting the author",
        "lead_uk": "Як подякувати й де написати автору",
        "lead_en": "How to say thanks and where to message the author",
        "blocks": [
            {
                "t": "p",
                "id": "idea",
                "uk": "Усе, що вміє бот, працює для кожного клану однаково: перевірки й нагадування, приват, "
                      "аналітика за весь час, мета, колоди, альянс. Є питання, ідея чи хочеш підключити альянс — "
                      "напиши автору: @mc_ny.",
                "en": "Everything the bot does works the same for every clan: checks and reminders, private "
                      "messages, all-time analytics, meta, decks, alliance. Have a question, an idea or want to "
                      "connect an alliance — message the author: @mc_ny.",
            },
            {
                "t": "p",
                "id": "why",
                "uk": "Бот тримається на одній людині: сервер, оновлення, нові функції. Якщо він допомагає "
                      "клану — автора можна підтримати.",
                "en": "The bot is run by one person: the server, updates, new features. If it helps your clan, "
                      "you can support the author.",
            },
            {
                "t": "steps",
                "id": "how",
                "uk": [
                    "Банка автора в monobank: send.monobank.ua/jar/2YJRGLAtnP — будь-яка сума, коли зручно. "
                    "Гроші йдуть напряму автору, без посередників.",
                    "Інший банк — переказ на картку банки: 4874 1000 3375 5144.",
                    "Або просто напиши автору — @mc_ny. Усе це є й у боті: /start → «💛 Підтримати автора».",
                ],
                "en": [
                    "The author's monobank jar: send.monobank.ua/jar/2YJRGLAtnP — any amount, whenever it suits "
                    "you. The money goes straight to the author, no middlemen.",
                    "Another bank — a transfer to the jar card: 4874 1000 3375 5144.",
                    "Or just message the author — @mc_ny. All of this is in the bot too: /start → “💛 Support the "
                    "author”.",
                ],
            },
            {
                "t": "warn",
                "id": "nothing",
                "uk": "Підтримка добровільна й нічого не вмикає: у клану, який підтримав, той самий бот, що й у "
                      "всіх. Хто погодився — того згадуємо на сторінці подяки, ім'ям і без суми.",
                "en": "Support is voluntary and turns nothing on: a clan that supported has the same bot as "
                      "everyone. Those who agreed are named on the thank-you page, by name and without the amount.",
            },
            {
                "t": "tip",
                "id": "cycle",
                "uk": "На 3-му тижні кожних 4 тижнів той, хто підключав клан, отримує в приват коротке "
                      "нагадування підтримати автора — з його контактом. Уже підтримав за ці тижні — нагадування "
                      "не буде.",
                "en": "In the 3rd week of every 4 weeks whoever connected the clan gets a short private note to "
                      "support the author, with their contact. Supported during these weeks — no note.",
            },
            {
                "t": "faq",
                "id": "paused",
                "q_uk": "Бот пише «⏸ призупинено автором» — чому?",
                "q_en": "The bot says “⏸ paused by its author” — why?",
                "a_uk": "Зрідка автор зупиняє бота в одному клані: спам через бота, клан розпався або прохання "
                        "керівництва. Причина — у тому ж повідомленні, налаштування й дані лишаються. За те, що "
                        "клан не підтримав автора, бота не зупиняють ніколи. Сам бот засинає лише в покинутому клані: "
                        "30 днів без жодної команди й повідомлення в чатах клану — попередження лідеру й у чат соруків "
                        "з кнопкою «✋ Ми тут», ще 7 днів тиші — пауза. Будь-яка команда чи повідомлення її знімає.",
                "a_en": "Rarely, the author pauses the bot in one clan: spam through the bot, the clan disbanded "
                        "or the staff asked. The reason is in that message; settings and data stay. The bot is "
                        "never paused because a clan did not support the author. The bot sleeps by itself only in an "
                        "abandoned clan: 30 days without a single command or message in the clan chats — a warning to "
                        "the leader and the staff chat with an “✋ We're here” button, 7 more quiet days — a pause. Any "
                        "command or message lifts it.",
            },
            {
                "t": "faq",
                "id": "whyfree",
                "q_uk": "Чому не підписка, як в інших ботів?",
                "q_en": "Why not a subscription, like other bots?",
                "a_uk": "Бот бере дані з офіційного API гри, а правила Supercell для фанатських проєктів "
                        "забороняють брати плату за функції. Дозволено донати, які нічого не дають, — так і "
                        "зроблено.",
                "a_en": "The bot uses the game's official API, and Supercell's fan content rules forbid charging "
                        "for features. Donations that give nothing in return are allowed — that is what we do.",
            },
            {
                "t": "faq",
                "id": "referral",
                "q_uk": "Як ще можна допомогти?",
                "q_en": "How else can I help?",
                "a_uk": "Порадь бота іншому клану — це найцінніше. У /start → «🛡 Я сорук клану» є кнопка "
                        "«📤 Порадити бота лідеру клану».",
                "a_en": "Recommend the bot to another clan — that is the most valuable thing. /start → “🛡 I lead "
                        "a clan” has the “📤 Recommend the bot to a leader” button.",
            },
        ],
    },
    {
        "id": "roster",
        "group": "staff",
        "icon": "👥",
        "title_uk": "Склад і прив'язки",
        "title_en": "Roster and links",
        "lead_uk": "Хто в клані і кого бот може дістати",
        "lead_en": "Who is in the clan and whom the bot can reach",
        "blocks": [
            {
                "t": "p",
                "id": "list",
                "uk": "Вкладка «Склад» — увесь клан одним списком: роль, рівень колекції (CL) і колоди КВ за сьогодні "
                      "(0/4 червоне — не заходив, жовте — почав, зелене — все). Склад бот оновлює з гри кожні 2 хвилини. "
                      "Твій власний рядок світиться золотим — себе видно одразу.",
                "en": "The “Roster” tab is the whole clan in one list: role, collection level (CL) and today's war "
                      "decks (0/4 red — did not play, yellow — started, green — done). The bot refreshes the roster "
                      "from the game every 2 minutes. Your own row glows gold, so you spot yourself at once.",
            },
            {
                "t": "steps",
                "id": "icons",
                "uk": [
                    "✅ — прив'язаний, бот може писати йому в приват.",
                    "📵 — прив'язаний, але не починав діалог із ботом: у приват не дійде.",
                    "🚫 — заблокував бота.",
                    "🔗 — не прив'язаний: бот не знає, хто це в Telegram.",
                    "«без TG» — немає @ніка, тегнути в чаті нічим.",
                ],
                "en": [
                    "✅ — linked, the bot can message them privately.",
                    "📵 — linked but never started a chat with the bot: private messages will not arrive.",
                    "🚫 — blocked the bot.",
                    "🔗 — not linked: the bot does not know who this is in Telegram.",
                    "“no TG” — no @username, nothing to tag in the chat.",
                ],
            },
            {
                "t": "shot",
                "img": "g-roster.png",
                "img_en": "g-roster.en.png",
                "cap_uk": "Пошук, сортування й фільтри; тап по гравцю — його картка",
                "cap_en": "Search, sort and filters; tap a player to open their card",
            },
            {
                "t": "p",
                "id": "card",
                "uk": "Тап по гравцю — картка: колоди сьогодні й за гонку, Telegram, причина, години автонагадувань, "
                      "скільки днів у клані й звідки прийшов. «📝 Поставити причину» — звільнити від тегів на кілька "
                      "днів за гравця; «💬 Написати» — відкрити з ним чат.",
                "en": "Tap a player to open their card: decks today and this race, Telegram, reason, reminder hours, "
                      "days in the clan and where they came from. “📝 Set a reason” — spare them from tags for a few "
                      "days on their behalf; “💬 Message” — open a chat with them.",
            },
            {
                "t": "p",
                "id": "link",
                "uk": "Прив'язати: відповідай на повідомлення гравця в чаті клану командою /link і його тегом, або "
                      "просто «/link #ТЕГ @нік» — бот сам знайде акаунт Telegram за юзернеймом, навіть якщо людина ще "
                      "жодного разу не писала в чаті. Прив'язка тримається за акаунт, тож не злетить, коли гравець "
                      "змінить нік. Рідко Telegram акаунт не віддає — тоді під прив'язкою з'явиться «🎮 Це я»: натиснути "
                      "може лише власник цього @ніка, і прив'язка завершиться. Людину без юзернейму за ім'ям знайти "
                      "неможливо — для неї лише відповідь на її повідомлення.",
                "en": "To link: reply to the player's message in the clan chat with /link and their tag, or just “/link "
                      "#TAG @username” — the bot finds the Telegram account by the username itself, even if the person "
                      "has never written in the chat. The link sticks to the account, so a username change does not "
                      "break it. Rarely Telegram does not return the account — then a “🎮 That's me” button appears "
                      "under the link: only the owner of that @username can press it to finish. A person without a "
                      "username cannot be found by name — only a reply to their message works.",
            },
            {
                "t": "p",
                "id": "word",
                "uk": "Найшвидше: гравець кидає в чат свій тег, а ти відповідаєш на його повідомлення одним словом "
                      "«лінк». Бот сам візьме тег і прив'яже, а під відповіддю буде «👤 Профіль» гравця й «↩️ Скасувати» на 10 хвилин. Якщо "
                      "тег уже прив'язаний до іншої людини або в неї вже є інший акаунт — бот спершу спитає: "
                      "підтвердити може сам гравець або будь-який сорук (а при самоприв'язці кнопкою «🎮 Це я» — лише "
                      "сорук). Відв'язати — відповідь «анлінк»; кілька "
                      "акаунтів — бот покаже кнопки. Кожна зміна пишеться в чат соруків.",
                "en": "Fastest: the player posts their tag in the chat and you reply to that message with one word, "
                      "“link”. The bot takes the tag and links it, with the player’s “👤 Profile” and “↩️ Undo” under the reply for 10 minutes. If the "
                      "tag is already linked to someone else or the person already has another account, the bot asks "
                      "first: the player or any co-leader can confirm (when a player links themselves with “🎮 It’s me”, "
                      "only a co-leader can). To unlink, reply “unlink”; with several accounts "
                      "the bot shows buttons. Every change is logged to the staff chat.",
            },
            {
                "t": "tip",
                "id": "itsme",
                "uk": "Новенький зайшов у клан без прив'язки — бот пише в основний чат «👋 Нік тепер у клані!». "
                      "Покликати всіх не прив'язаних — /itsme (меню соруків): заклик «🎮 Це я» з лічильником, скільки ще "
                      "без прив'язки; «/itsme pin» — закріпити. Прив'язаному, якому бот не може писати в приват, — "
                      "кнопка «💬 Увімкнути нагадування».",
                "en": "A newcomer joined the clan unlinked — the bot posts “👋 Name is now in the clan!” in the main "
                      "chat. To call everyone unlinked — /itsme (staff menu): a “🎮 That's me” call with a counter of "
                      "how many are still unlinked; “/itsme pin” pins it. A linked player the bot cannot DM gets a “💬 "
                      "Turn on reminders” button.",
            },
            {
                "t": "p",
                "id": "mute",
                "uk": "🔇 Мут. Сорук відповідає порушнику одним рядком: «мут 10хв», «мут 1г», «мут 1д» (або «мут 30 хв», "
                      "«мут 3 дні»; голе «мут» — 10 хвилин), після часу можна дописати причину: «мут 1г флуд». Бот "
                      "забирає право писати до кінця строку, прибирає слово сорука й пише в чат «🔇 Нік у муті на 1 год "
                      "(до 15:40) · флуд» з кнопкою «🔊 Зняти»; рядок «хто, кого, на скільки, за що» — у чат соруків. "
                      "Зняти раніше — відповідь «анмут» або кнопка. Строк — від 1 хвилини до 7 днів.",
                "en": "🔇 Mute. A co-leader replies to the offender with one line: “mute 10m”, “mute 1h”, “mute 1d” (bare "
                      "“mute” is 10 minutes), optionally followed by a reason: “mute 1h spam”. The bot takes away the "
                      "right to write until the time is up, removes the co-leader's word and posts “🔇 Name is muted for "
                      "1 h (until 15:40) · spam” with a “🔊 Unmute” button; a “who, whom, how long, why” line goes to the "
                      "staff chat. To lift it early — reply “unmute” or press the button. From 1 minute to 7 days.",
            },
            {
                "t": "tip",
                "id": "mutecount",
                "uk": "Бот рахує мути: під повідомленням «1-й мут» або «⚠️ Уже 2-й мут (попередній — дата)», у чаті "
                      "соруків — попередні мути цієї людини. Зняли за 5 хвилин — у лік не йде. Без відповіді на "
                      "повідомлення: «мут 1г @нік флуд» і «анмут @нік» (або людина з підказок після «@»). /mutinfo — як "
                      "працює мут і кнопка «📋 Хто в муті»: хто зараз у муті й мути за 14 днів.",
                "en": "The bot counts mutes: under the message “1st mute” or “⚠️ Already the 2nd mute (previous — "
                      "date)”, and the staff chat sees this person's earlier mutes. Lifted within 5 minutes — not "
                      "counted. Without replying: “mute 1h @username spam” and “unmute @username” (or pick the person "
                      "from the “@” suggestions). /mutinfo — how muting works plus a “📋 Who is muted” button: who is "
                      "muted now and mutes over 14 days.",
            },
            {
                "t": "warn",
                "id": "muteadmins",
                "uk": "Адмінів групи Telegram бот не мутить — навіть із мінімальними правами: Telegram цього не дозволяє, "
                      "і бот так і відповість «🛡 адмін чату». Сорука бота можна замутити, лише якщо твоя роль вища. "
                      "Боту потрібне право адміна «Блокувати користувачів» (обмежувати учасників) — без нього бот "
                      "підкаже, що увімкнути.",
                "en": "The bot does not mute Telegram group admins — even with minimal rights: Telegram doesn't allow it, "
                      "and the bot replies “🛡 chat admin”. A bot co-leader can be muted only by someone with a higher "
                      "role. The bot needs the “Ban users” (restrict members) admin right — without it the bot tells "
                      "you what to turn on.",
            },
            {
                "t": "cmd",
                "c": "/link #TAG",
                "d_uk": "відповіддю на повідомлення гравця — прив'язати",
                "d_en": "as a reply to a player's message — link",
            },
            {
                "t": "cmd",
                "c": "/unlink #TAG",
                "d_uk": "зняти прив'язку",
                "d_en": "remove a link",
            },
            {
                "t": "cmd",
                "c": "/list",
                "d_uk": "склад і стан прив'язок у чаті; відповідь номерами з нього — успішність цих гравців",
                "d_en": "roster and link status in the chat; reply with numbers from it — those players' performance",
            },
        ],
    },
    {
        "id": "reports",
        "group": "staff",
        "icon": "📋",
        "title_uk": "Хто не відіграв і нагадування",
        "title_en": "Who has not played and reminders",
        "lead_uk": "Щоденна робота в дні КВ",
        "lead_en": "Daily work on war days",
        "blocks": [
            {
                "t": "p",
                "id": "days",
                "uk": "Колоди КВ рахуються лише в бойові дні — з четверга 13:00 до понеділка (кінець бойового дня "
                      "задається в налаштуваннях, типово 12:30). У вівторок і середу тренування: боржників немає, "
                      "бот мовчить.",
                "en": "War decks count only on battle days — from Thursday 13:00 to Monday (the battle day end is set "
                      "in settings, 12:30 by default). Tuesday and Wednesday are training: no debtors, the bot is quiet.",
            },
            {
                "t": "p",
                "id": "auto",
                "uk": "Автоперевірка: у години, які ти обрав у «Налаштуваннях» (до 5 на день), бот сам кидає в чат "
                      "список тих, хто не відіграв 4/4. Під ним — кнопка «Тегнути гравців», а з перемикачем «Тегати "
                      "після перевірки» бот пінгує боржників одразу сам. Нове нагадування прибирає теги попереднього "
                      "раунду — у чаті лишається лише останній. Клан уже фінішував гонку (за 3 дні) — 4-го дня "
                      "списку боржників немає: колоди після фінішу славу не дають.",
                "en": "Auto check: at hours you chose in “Settings” (up to 5 a day) the bot posts to the chat the list "
                      "of those who have not played 4/4. Below it is a “Tag players” button, and with “Tag after the "
                      "check” on the bot pings debtors right away. A new reminder removes the previous round's tags — "
                      "only the latest stays in the chat. If the clan already finished the race (in 3 days), there is "
                      "no debtor list on day 4: decks after the finish give no fame.",
            },
            {
                "t": "p",
                "id": "dm",
                "uk": "Тихіший шлях — приват. Кожен гравець вмикає нагадування собі сам командою /reminders (розділ "
                      "«Нагадування в приват»), а разово всім боржникам — кнопка «📩 Нагадати в ЛС» під списком або "
                      "команда /remind. Дійде лише тим, хто хоч раз писав боту. Решту кнопка «📣 Тегнути в чаті, щоб "
                      "написали боту» кличе в чаті по 7 людей на повідомлення, з кнопкою «🎮 Це я»; тим, хто "
                      "заблокував бота, — окремий заклик розблокувати.",
                "en": "The quieter way is private messages. Each player turns reminders on for themselves with "
                      "/reminders (see “Private reminders”), and once for all debtors there is the “📩 Remind in DM” "
                      "button under the list or the /remind command. It reaches only those who ever wrote to the bot. "
                      "The rest are called by “📣 Tag them in chat to message the bot” — 7 people per message, with a "
                      "“🎮 That's me” button; those who blocked the bot get a separate call to unblock it.",
            },
            {
                "t": "p",
                "id": "tab",
                "uk": "Вкладка «Звіти» → «Колоди КВ сьогодні»: список боржників прямо зараз і «📩 Нагадати в приват "
                      "всім». Можна поставити галочки й «Написати обраним». Тих, у кого є причина, бот пропускає; звіт "
                      "про розсилку приходить тобі в приват.",
                "en": "The “Reports” tab → “War decks today”: the debtor list right now and “📩 Remind everyone in DM”. "
                      "You can tick players and “Message selected”. Players with a reason are skipped; the send report "
                      "comes to you privately.",
            },
            {
                "t": "tip",
                "id": "reasons",
                "uk": "Гравець поставив причину — він у списку з позначкою 📝 і терміном, але не тегається й не "
                      "отримує нагадувань.",
                "en": "A player with a reason stays on the list marked 📝 with the end date, but is not tagged or "
                      "reminded.",
            },
            {
                "t": "p",
                "id": "moves",
                "uk": "Там же — «Рух складу за 7 днів»: нові, ті, хто повернувся, ротовані в інші клани альянсу, ті, хто пішов.",
                "en": "There too — “Roster changes over 7 days”: new players, returners, those rotated to other alliance "
                      "clans, those who left.",
            },
            {
                "t": "tip",
                "id": "notices",
                "uk": "У чат соруків бот сам пише про зміни: «✏️ Старий → Новий» — гравець змінив нік у грі (і що "
                      "сталося з його підписом у чаті); «🔤 Змінився нік у Telegram» — новий @username (бот перевіряє "
                      "прив'язаних раз на дві години, навіть тих, хто мовчить); «↩️ ПОВЕРНУВСЯ» — коли вийшов, чи "
                      "збереглась прив'язка і під яким ніком грав; «🏷 Підписи в чаті» — кому бот сам поставив чи прибрав підпис; «👋 НОВИЙ» — картка новачка лише тут, "
                      "в основний чат її бот не пише. /history — ніки посиланнями на RoyaleAPI, Telegram прив'язаних і кнопка, що відкриває «Звіти» одразу на русі складу (нік там — картка гравця).",
                "en": "The bot reports changes to the co-leaders' chat: “✏️ Old → New” — a player changed their in-game "
                      "name (and what happened to their chat tag); “🔤 Telegram username changed” — a new @username "
                      "(linked players are checked every two hours, even silent ones); “↩️ RETURNED” — when they left, "
                      "whether the link survived and what name they played under; “🏷 Chat tags” — whose tag the bot set or removed; “👋 NEW” — the newcomer card only here, "
                      "not in the main chat. /history — names link to RoyaleAPI, linked players' Telegram, plus a button that opens Reports right at the roster moves (a name there opens the player card).",
            },
            {
                "t": "tip",
                "id": "joins",
                "uk": "Хто прийшов — у чат соруків: «🔄 РОТАЦІЯ», лише якщо гравець перейшов із клану свого альянсу й "
                      "вийшов звідти не раніше ніж 7 днів тому; давніше — «↩️ ПОВЕРНУВСЯ» з «Раніше грав у …»; з клану "
                      "поза альянсом — «👋 НОВИЙ» з «↪️ Раніше був у … (не наш альянс)». Під ніком — «👤 @tg», якщо "
                      "гравець прив'язаний. Історія КВ у картці — лише коли вона є.",
                "en": "Who joined — in the staff chat: “🔄 ROTATION” only if the player came from a clan of your "
                      "alliance and left it no more than 7 days ago; earlier — “↩️ RETURNED” with “Played in … before”; "
                      "from a clan outside the alliance — “👋 NEW” with “↪️ Was in … (not our alliance)”. Under the name "
                      "— “👤 @tg” if linked. War history in the card — only when there is some.",
            },
            {
                "t": "tip",
                "id": "weekly",
                "uk": "🗓 Табель пропусків — щопонеділка о 14:00 бот сам кидає в чат соруків пропуски минулого тижня. "
                      "Норма — 4 колоди за кожен бойовий день, який гравець ЦІЛКОМ провів у клані: хто прийшов посеред "
                      "тижня, не отримує «0/16». Хто пішов до кінця тижня — окремо, пропуском не рахується; «не "
                      "враховані» — лише ті, хто був у клані саме того тижня. Відповідай на табель номерами («1 3») — "
                      "бот покаже успішність цих гравців. Той самий звіт — /cw_stats → «📊 Переглянути минулий тиждень гонки» → "
                      "«⚠️ Хто пропустив колоди». "
                      "Лише в окремий чат соруків; вимкнути — Налаштування → «Табель пропусків».",
                "en": "🗓 Missed decks report — every Monday at 14:00 the bot posts last week's missed decks to the "
                      "staff chat. The norm is 4 decks for each battle day the player spent FULLY in the clan: someone "
                      "who joined mid-week does not get “0/16”. Those who left before the week ended are listed "
                      "separately and not counted as misses; “not counted” lists only those who were in the clan that "
                      "very week. Reply to the report with numbers (“1 3”) to see those players' performance. The same "
                      "report — /cw_stats → “📊 View last week’s race” → “⚠️ Хто пропустив колоди”. Only to a separate "
                      "staff chat; turn off — "
                      "Settings → “Missed decks report”.",
            },
            {
                "t": "cmd",
                "c": "/check",
                "d_uk": "хто не відіграв КВ зараз — список і кнопка тегу",
                "d_en": "who has not played war right now — list and tag button",
            },
            {
                "t": "cmd",
                "c": "/me (у відповідь)",
                "d_uk": "відповідай на повідомлення гравця командою /me — побачиш його статистику: вогник, CL, кубки, "
                        "історію КВ. Кілька акаунтів — бот спитає, чий показати. Лише соруки й власники чату",
                "d_en": "reply to a player's message with /me to see their stats: streak, CL, trophies, war history. "
                        "Several accounts — the bot asks which. Staff and chat owners only",
            },
            {
                "t": "cmd",
                "c": "/cw_stats",
                "d_uk": "поточна гонка детально; під нею «⚠️ Хто пропустив колоди» — по днях, а внизу звіту "
                        "«📣 Тегнути всіх»: бот тегне по 7, людину з кількома акаунтами — раз, тих, хто подав причину, "
                        "— ні (свій клан підсвічено; лодка на фініші — «ФІНІШ», і тоді бот до кінця "
                        "тижня не тегає й не нагадує): у колонці «ЛОДКА» поруч — «+1800», скільки лодка пройде за "
                        "місце дня (1-е +3000 … 5-е +400); знизу «1–3» і «4/4» — скільки гравців відіграли "
                        "частину колод і всі чотири",
                "d_en": "the current race in detail; below it “⚠️ Who missed decks” — per day, and at the bottom "
                        "“📣 Tag everyone”: the bot tags 7 per message, a person with several accounts once, those "
                        "with a reason — not at all (your clan highlighted; a finished boat shows “ФІНІШ”, and then the "
                        "bot stops tagging and reminding until the week ends): the “ЛОДКА” (boat) column shows “+1800” — how far the boat "
                        "moves for today's place (1st +3000 … 5th +400); below, “1–3” and “4/4” — how many players "
                        "played some decks and all four",
            },
            {
                "t": "cmd",
                "c": "/all",
                "d_uk": "скликати клан — відповідай командою на оголошення: бот тегне всіх прив'язаних, хто в "
                        "чаті, відповідями на це оголошення, а саму команду прибере",
                "d_en": "summon the clan — reply to an announcement with it: the bot tags every linked player in "
                        "the chat as replies to that announcement and removes the command itself",
            },
        ],
    },
    {
        "id": "defense",
        "group": "staff",
        "icon": "🛡",
        "title_uk": "Захист корабля",
        "title_en": "Boat defense",
        "lead_uk": "Топ-15 гравців, які ставлять захист",
        "lead_en": "The top 15 players who set up defense",
        "blocks": [
            {
                "t": "p",
                "id": "what",
                "uk": "Захист ставлять у тренувальні дні — з понеділка 13:00 до середи 12:00. Бот складає список 15 "
                      "гравців із найвищим рівнем колекції: номер — місце на захист, у кружечку — очки за нього. "
                      "Список залочений на тиждень, тож номер у застосунку й у чаті той самий.",
                "en": "Defense is set up on training days — from Monday 13:00 to Wednesday 12:00. The bot builds a list "
                      "of the 15 players with the highest collection level: the number is the defense slot, the circle "
                      "shows its points. The list is locked for the week, so a number means the same in the app and "
                      "in the chat.",
            },
            {
                "t": "steps",
                "id": "how",
                "uk": [
                    "«Звіти» → «Захист корабля» → «📋 Надіслати список у чат».",
                    "Поставив хтось не той захист чи забув — галочки біля гравців і «📢 Тегнути обраних» унизу: "
                    "пінгне лише їх.",
                    "Щоб бот нагадував сам — «Нагадування про захист» у «Налаштуваннях» і до 2 годин на день.",
                ],
                "en": [
                    "“Reports” → “Boat defense” → “📋 Send the list to chat”.",
                    "Someone set the wrong defense or forgot — tick the players and “📢 Tag selected” below: only they "
                    "get pinged.",
                    "For automatic reminders — “Defense reminders” in “Settings” and up to 2 hours a day.",
                ],
            },
            {
                "t": "shot",
                "img": "g-defense.png",
                "img_en": "g-defense.en.png",
                "cap_uk": "Список захисту: надіслати в чат або тегнути обраних",
                "cap_en": "The defense list: send to chat or tag the selected",
            },
            {
                "t": "tip",
                "id": "auto",
                "uk": "«Тегати після захисту» — пінг одразу після списку. Особисте нагадування про захист кожен "
                      "вмикає собі сам (/reminders), а разово всім зі списку — «🛡 Нагадати про захист» у /remind: "
                      "кожен отримає повідомлення зі своїм номером.",
                "en": "“Tag after defense” — a ping right after the list. Everyone turns on a personal defense "
                      "reminder for themselves (/reminders), and once for the whole list there is “🛡 Remind about "
                      "defense” in /remind: each gets a message with their number.",
            },
            {
                "t": "cmd",
                "c": "/defense",
                "d_uk": "список захисту в чат",
                "d_en": "the defense list to the chat",
            },
        ],
    },
    {
        "id": "settings",
        "group": "staff",
        "icon": "⚙️",
        "title_uk": "Налаштування клану",
        "title_en": "Clan settings",
        "lead_uk": "Мова, час, чати, перемикачі й години",
        "lead_en": "Language, time, chats, switches and hours",
        "blocks": [
            {
                "t": "warn",
                "id": "language",
                "uk": "Мов дві, і це різні речі. «Мова бота» — якою бот пише в ЧАТ клану, для всіх. «Моя мова» — лише "
                      "для тебе: застосунок і особисті повідомлення бота.",
                "en": "There are two languages, and they are different. “Bot language” — what the bot writes in the "
                      "clan CHAT, for everyone. “My language” — just for you: the app and the bot's private messages.",
            },
            {
                "t": "p",
                "id": "time",
                "uk": "Часовий пояс — за ним рахуються всі години перевірок і нагадувань. Кінець бойового дня — мить, "
                      "коли гра перемикає день КВ у вашому поясі (типово 12:30); від нього залежать нагадування й «лишилось "
                      "N хв». Під полем — перемикач «🤖 Визначати автоматично» (типово увімкнений): бот сам бачить, о "
                      "котрій гра перемикає день саме у вашому клані, і ставить цей час. Поставиш час руками — "
                      "автомат вимкнеться; повернути — тим самим перемикачем або /set_cw_day_end auto. Колоди по днях "
                      "бот рахує за справжнім кінцем дня гри, тож пропуски точні за будь-якого значення.",
                "en": "Time zone — all check and reminder hours are counted in it. Battle day end — the moment the game "
                      "switches the war day in your zone (12:30 by default); reminders and “N min left” depend on it. "
                      "Below it — the “🤖 Detect automatically” switch (on by default): the bot sees when the game "
                      "switches the day for your clan and sets that time. Set a time by hand — the auto mode turns "
                      "off; bring it back with the same switch or /set_cw_day_end auto. Decks per day are counted by "
                      "the game's real day end, so misses are exact whatever the value.",
            },
            {
                "t": "shot",
                "img": "g-settings-top.png",
                "img_en": "g-settings-top.en.png",
                "cap_uk": "Мова бота, твоя мова, часовий пояс, кінець бойового дня й «Визначати автоматично»",
                "cap_en": "Bot language, your language, time zone, battle day end and “Detect automatically”",
            },
            {
                "t": "p",
                "id": "chats",
                "uk": "Чати клану: основний (списки, теги, пост мети), соруків (службові звіти) і приймальня (для тих, "
                      "хто хоче вступити; необов'язкова). Кожен змінюють кнопкою «Змінити» біля нього: відкриється "
                      "приват із ботом і кнопка Telegram «📌 Обрати» — там лише групи, де ти адмін, і бот додасться сам. "
                      "Основний чат міняє лише власник або супер-адмін клану, і прибрати його не можна — лише замінити; "
                      "чат соруків і приймальню можна «Прибрати». Бота вигнали з основного чату — під ним червоне "
                      "попередження: нагадування й вітання нікуди не доходять. Або в самому чаті надішли /staff_chat "
                      "#ТЕГ чи /reception_chat #ТЕГ.",
                "en": "Clan chats: main (lists, tags, the meta post), staff (service reports) and reception (for those "
                      "who want to join; optional). Each is changed with the “Change” button next to it: a private chat "
                      "with the bot opens with the Telegram “📌 Pick” button — only groups where you are an admin, and "
                      "the bot adds itself. Only the clan owner or a super admin can change the main chat, and it "
                      "cannot be removed — only replaced; the staff chat and reception can be “Removed”. If the bot was "
                      "kicked from the main chat, a red warning shows under it: reminders and greetings reach no one. "
                      "Or send /staff_chat #TAG or /reception_chat #TAG in that chat.",
            },
            {
                "t": "steps",
                "id": "switches",
                "uk": [
                    "⚔️ Колоди КВ: авто-перевірка — список боржників у чат у задані години; тегати після "
                    "перевірки — одразу пінгувати боржників.",
                    "🛡 Захист човна: нагадування про захист і тегати після захисту — те саме для захисту.",
                    "Мета КВ щосереди — о 12:00 у чат картинка з трьома КВ-сетами: два — гравців, які фінішували в "
                    "топ-100 світу, третій — найсильніший сет «Мети КВ», з кнопками «Сет 1/2/3».",
                    "📬 Тижневий звіт і 🎯 план на війну всім — кожному прив'язаному гравцю клану в приват: щопонеділка "
                    "«Тиждень гравця», щосереди о 13:00 «План на війну». Вимкнеш — не отримує ніхто з клану; увімкнено "
                    "(типово) — кожен може вимкнути собі кнопкою «🔕», і це вимикає обидва повідомлення.",
                    "Нижня десятка КВ — останні 10 за /rating отримують той самий план із рядком «⚠️ Ти 47 з 49». "
                    "Якщо «план усім» вимкнено, бот однаково шле його лише їм, щосереди о 14:00. Хто подав /причина, "
                    "новачки (менше 2 тижнів КВ) і не прив'язані — без рядка й без листа.",
                    "📬 Покликати в бота тих, кому звіт не дійшов — щопонеділка після «Тижня гравця» одне повідомлення "
                    "в чат клану з тегом тих, хто ще не відкривав бота. Кожного щонайбільше 2 рази; досить один раз "
                    "натиснути «Старт» у боті — і тег більше не прийде. Під повідомленням сорук може натиснути "
                    "«📢 Тегнути всіх» — бот тегне всіх, кому не дійшло, по 7 у повідомленні.",
                    "🏆 Підсумок сезону — після колізею картинка в чат клану: медалі, місця по тижнях, кубки на старті "
                    "й фініші та номінації (MVP, найбільший ріст, залізна людина, снайпер, рекордний тиждень, найкращий "
                    "новачок). Разом із нею кожен прив'язаний гравець отримує в приват «🏆 Твій сезон» (вимкнути собі — "
                    "«🔕»). Будь-коли — кнопка «🏆 Підсумок сезону N» під /season.",
                    "Табель пропусків — щопонеділка о 14:00 у чат соруків: хто пропустив колоди минулого тижня і хто "
                    "пішов посеред тижня. Лише якщо є окремий чат соруків.",
                    "🎁 Безкоштовні нагороди — окремим блоком у самому низу, лише коли увімкнено однойменний модуль "
                    "у «Модулях»: пости про халяву Clash Royale в чат клану.",
                    "🆕 Що нового для соруків — щонеділі о 19:00 у чат соруків коротко, що змінилось у боті за "
                    "тиждень. Те саме — карткою «🆕 Що нового» вгорі Налаштувань.",
                    "📢 Рекомендувати канал новин — кожну другу суботу о 12:00 у чат клану коротке повідомлення про "
                    "канал @crclanhelper_news із кнопкою «Підписатись».",
                    "Нагадувань у приват тут немає: їх кожен гравець вмикає собі сам командою /reminders.",
                ],
                "en": [
                    "⚔️ CW decks: auto check — the debtor list to the chat at set hours; tag after the check — "
                    "ping debtors right away.",
                    "🛡 Boat defense: defense reminder and tag after defense — the same for defense.",
                    "War meta on Wednesdays — at 12:00 a picture of three war sets: two from players who finished in "
                    "the world top 100, the third — the strongest set of the “War meta”, with “Set 1/2/3” buttons.",
                    "📬 Weekly report and 🎯 war plan for all — each linked player of the clan gets a DM: “Player's week” "
                    "every Monday, the “War plan” every Wednesday at 13:00. Turn it off — nobody in the clan gets them; "
                    "on (default) — anyone can turn it off for themselves with “🔕”, which stops both messages.",
                    "War bottom 10 — the bottom 10 by /rating get the same plan with a “⚠️ You are 47 of 49” line. If "
                    "“plan for all” is off, the bot still sends it to them alone, on Wednesdays at 14:00. Players with a "
                    "/причина, newcomers (under 2 war weeks) and unlinked ones get neither the line nor the message.",
                    "📬 Invite to the bot those who missed the report — every Monday after “Player's week” one message "
                    "in the clan chat tagging those who never opened the bot. Each at most twice; tapping “Start” in "
                    "the bot once is enough — and the tag stops. Under it a co-leader can press “📢 Tag everyone” — "
                    "the bot tags everyone who missed it, 7 per message.",
                    "🏆 Season wrap-up — after the colosseum a picture in the clan chat: medals, places by week, "
                    "trophies at the start and finish and awards (MVP, biggest growth, iron man, sniper, record week, "
                    "best rookie). Along with it every linked player gets “🏆 Your season” in DM (turn off for yourself "
                    "— “🔕”). Any time — the “🏆 Season wrap-up N” button under /season.",
                    "Missed decks report — every Monday at 14:00 to the staff chat: who missed decks last week and who "
                    "left mid-week. Only if there is a separate staff chat.",
                    "🎁 Free rewards — a separate block at the very bottom, only when the module of the same name is on "
                    "in Modules: posts about Clash Royale freebies to the clan chat.",
                    "🆕 What's new for staff — every Sunday at 19:00 a short note in the staff chat on what changed "
                    "in the bot that week. The same as the “🆕 What's new” card at the top of Settings.",
                    "📢 Recommend the news channel — every other Saturday at 12:00 a short message in the clan chat "
                    "about @crclanhelper_news with a “Subscribe” button.",
                    "Private reminders are not here: each player turns them on for themselves with /reminders.",
                ],
            },
            {
                "t": "p",
                "id": "meta",
                "uk": "Пост мети виходить за добу до війни. Кнопки «Сет 1/2/3» відкривають застосунок на цьому сеті, "
                      "звідки кожну колоду копіюють у гру. Немає свіжих даних мети — поста немає.",
                "en": "The meta post comes out a day before the war. The “Set 1/2/3” buttons open the app on that set, "
                      "where each deck is copied into the game. No fresh meta data — no post.",
            },
            {
                "t": "p",
                "id": "hours",
                "uk": "Години: тапни годину, щоб додати або прибрати. Перевірка КВ — до 5 разів на день, захист — до 2: "
                      "більше — це вже спам, і чат перестають читати. У тренувальні дні перевірок КВ немає.",
                "en": "Hours: tap an hour to add or remove it. War checks — up to 5 a day, defense — up to 2: more is spam "
                      "and people stop reading the chat. No war checks on training days.",
            },
            {
                "t": "shot",
                "img": "g-settings-auto.png",
                "img_en": "g-settings-auto.en.png",
                "cap_uk": "Перемикачі: ⓘ біля кожного пояснює, що він робить",
                "cap_en": "Switches: the ⓘ next to each explains what it does",
            },
        ],
    },
    {
        "id": "analytics",
        "group": "staff",
        "icon": "📊",
        "title_uk": "Аналітика",
        "title_en": "Analytics",
        "lead_uk": "Хто скільки приносить клану",
        "lead_en": "Who brings the clan how much",
        "blocks": [
            {
                "t": "p",
                "id": "fame",
                "uk": "Усе рахується в славі: 0–225 за одну колоду, 4 колоди на день, 16 на тиждень. Угорі вкладки — "
                      "період (4, 8, 12 тижнів або весь архів), підсумок клану й графік слави по тижнях: під "
                      "стовпчиком місце в гонці, помаранчевий — колізей. Нижче — графік «Кубки КВ · N тижнів»: "
                      "кубки клану після кожного тижня, біля точки «+30» чи «−5», тижні колізею — золотим підписом "
                      "(W5, W4), угорі поточні кубки й межі «від… до…»; під ним «Минулі війни» рядками.",
                "en": "Everything is counted in fame: 0–225 per deck, 4 decks a day, 16 a week. At the top of the tab — "
                      "the period (4, 8, 12 weeks or the whole archive), clan totals and the weekly fame chart: the "
                      "race place is under each bar, orange means colosseum. Below — the “War trophies · N weeks” "
                      "chart: the clan's trophies after each week, “+30” or “−5” by each point, colosseum weeks with a "
                      "gold label (W5, W4), current trophies and the “from… to…” range on top; under it “Past wars” "
                      "as rows.",
            },
            {
                "t": "steps",
                "id": "players",
                "uk": [
                    "за сумою — хто приніс найбільше слави;",
                    "за середнім — сильні гравці, навіть якщо грали не щотижня;",
                    "за явкою — хто грає стабільно;",
                    "за ефективністю — хто найкраще грає кожну колоду (слава на колоду, максимум 225).",
                ],
                "en": [
                    "by total — who brought the most fame;",
                    "by average — strong players even if they did not play every week;",
                    "by attendance — who plays consistently;",
                    "by efficiency — who plays each deck best (fame per deck, 225 max).",
                ],
            },
            {
                "t": "tip",
                "id": "trends",
                "uk": "Тренди: біля гравця «📉 падає · колоди −33%», «📈 росте · на колоду +12%» чи «🆕 новенький». "
                      "Останні 3 тижні порівнюються з попередніми, зміна від 15%, окремо колоди (грає менше) і слава на "
                      "колоду (грає слабше). Фільтри «Падають / Ростуть / Новенькі», тап по гравцю — картка з графіком "
                      "по тижнях, явкою й порівнянням із медіаною клану.",
                "en": "Trends: next to a player — “📉 falling · decks −33%”, “📈 rising · per deck +12%” or “🆕 new”. The "
                      "last 3 weeks vs the earlier ones, a 15% change, decks (plays less) and fame per deck (plays "
                      "weaker) separately. Filters “Falling / Rising / New”; tap a player for a card with a weekly chart, "
                      "attendance and a comparison with the clan median.",
            },
            {
                "t": "p",
                "id": "rankings",
                "uk": "🌍 Рейтинги — перемикач угорі «Аналітики» (поруч із золотим «Мій клан»). Офіційні рейтинги гри за "
                      "кубками КВ: «Світ 5K», «Світ 4K» (якщо клан у 4K) і країна клану з прапором. Бот знімає їх щодня, "
                      "тож видно ▲▼ за тиждень і хто злетів чи впав; клани з ботом позначені «🤖». «⚖️ Ти проти сусідів» — "
                      "клан вище й клан нижче в рейтингу та переможці твоїх гонок: слава на колоду, колод за тиждень, "
                      "гравців, і висновок, чого бракує. Тап по клану — його останні 4 тижні. Рамка емблеми — ліга клану за "
                      "кубками КВ; кнопка «📍 Наш клан · #N» прокручує до свого місця.",
                "en": "🌍 Rankings — a switch at the top of “Analytics” (next to the gold “My clan”). The game's official "
                      "war trophy rankings: “World 5K”, “World 4K” (if the clan is in 4K) and the clan's country with its "
                      "flag. The bot snapshots them daily, so you see ▲▼ over the week and who rose or fell; clans using "
                      "the bot are marked “🤖”. “⚖️ You vs your neighbours” — the clan above and below and the winners of "
                      "your races: fame per deck, decks per week, players, and what you're missing. Tap a clan for its "
                      "last 4 weeks. The badge frame is the clan's war-trophy league; “📍 Our clan · #N” scrolls to your "
                      "place.",
            },
            {
                "t": "shot",
                "img": "g-analytics.png",
                "img_en": "g-analytics.en.png",
                "cap_uk": "Гравці за обраний період і способи сортування",
                "cap_en": "Players over the chosen period and sort options",
            },
            {
                "t": "tip",
                "id": "tables",
                "uk": "«⤢ Таблиця аналітики» і «⤢ Таблиця сезону» — повні таблиці: тап по заголовку сортує, тап по "
                      "гравцю відкриває картку. Бот перераховує їх раз на 3 години.",
                "en": "“⤢ Analytics table” and “⤢ Season table” are full tables: tap a header to sort, tap a player to "
                      "open their card. The bot recalculates them every 3 hours.",
            },
            {
                "t": "tip",
                "id": "perweek",
                "uk": "«За 16 колод» у /rating, «Таблиці аналітики» й відповіді номерами — це слава на колоду × 16, тобто "
                      "скільки гравець приніс би за повний тиждень (16 колод) своєю грою. Так порівнюються й ті, хто "
                      "грав не всі тижні. Справжню суму слави показує стовпчик «Сума».",
                "en": "“Per 16 decks” in /rating, the analytics table and number replies is fame per deck × 16 — how much "
                      "the player would bring in a full week (16 decks) at their level. That way players who missed "
                      "weeks compare fairly. The real fame total is in the “Total” column.",
            },
            {
                "t": "p",
                "id": "colors",
                "uk": "Кольори за показником (слава на колоду) — у «Таблиці аналітики», на картинці /rating "
                      "і в профілі гравця: зелене — гарний показник, жовте — нормальний, червоне — зона ризику. "
                      "Типово червоне до 150, зелене від 175. Свої межі клан задає в Налаштуваннях → «📊 Межі "
                      "аналітики» (або «змінити межі →» під кнопками таблиць). Ротація альянсу від них не залежить: "
                      "вона й далі підвищує від 175 і понижує до 150.",
                "en": "Colours by score (fame per deck) — in the “Analytics table”, the /rating picture and "
                      "the player profile: green is a good score, yellow is normal, red is the risk zone. By default "
                      "red up to 150, green from 175. The clan sets its own lines in Settings → “📊 Analytics lines” "
                      "(or “change lines →” under the table buttons). Alliance rotation does not follow them: it "
                      "still promotes from 175 and demotes at 150.",
            },
            {
                "t": "p",
                "id": "medals",
                "uk": "Як читати аналітику: це середні медалі за одну колоду за останні 5 тижнів КВ, тож медалі = "
                      "аналітика × зіграні колоди. Аналітика 100 — це 1 600 медалей за тиждень (16 колод), 175 — 2 800, "
                      "стеля 225 — 3 600. Пропущені колоди її не знижують (їх видно в колонці «Тижні»), але медалей "
                      "за тиждень тоді менше. Ту саму таблицю показує кнопка «📖 Як читати аналітику» під /rating — "
                      "уже з межами кольорів вашого клану.",
                "en": "How to read analytics: it is the average medals per deck over the last 5 war weeks, so medals = "
                      "analytics × decks played. Analytics 100 is 1,600 medals a week (16 decks), 175 is 2,800, the "
                      "225 cap is 3,600. Missed decks don't lower it (you see them in the “Weeks” column), but the week "
                      "brings fewer medals. The “📖 How to read analytics” button under /rating shows the same table — "
                      "with your clan's colour lines.",
            },
            {
                "t": "shot",
                "img": "g-analytics-medals.png",
                "img_en": "g-analytics-medals.en.png",
                "cap_uk": "Аналітика → медалі за день, тиждень і 5 тижнів (типові межі кольорів)",
                "cap_en": "Analytics → medals per day, week and 5 weeks (default colour lines)",
            },
            {
                "t": "warn",
                "id": "left",
                "uk": "Посеред тижня гра не віддає тих, хто вже вийшов із клану, тож середні клану можуть відрізнятись "
                      "від RoyaleAPI до 3%. Після закриття тижня збігаються. Клан фінішував гонку за 3 дні — колоди, "
                      "зіграні 4-го дня, славу не дають, тому в «Аналітиці» не рахуються (гра їх показує, RoyaleAPI теж).",
                "en": "Mid-week the game does not return players who already left, so clan averages can differ from "
                      "RoyaleAPI by up to 3%. After the week closes they match. If the clan finished the race in 3 days, "
                      "decks played on day 4 give no fame, so the score doesn't count them (the game and RoyaleAPI still "
                      "show them).",
            },
            {
                "t": "cmd",
                "c": "/season",
                "d_uk": "дошка КВ сезону картинкою: тижні сезону зліва направо — 1-й, 2-й, … і «Зараз» останнім (колізей підписано), «За сезон» разом; корона — топ-3, вогник — 3000+, галочка — 16/16 колод, «!» — 0 колод у минулій КВ; угорі слава, активність, середнє й кубки КВ. Під нею — «🏆 Підсумок сезону N»: картинка з номінаціями минулого сезону",
                "d_en": "the season's war board as a picture: the season's weeks left to right — 1st, 2nd, … and “Now” last (colosseum marked), a “Season” total; crown — top 3, flame — 3000+, check — 16/16 decks, “!” — 0 decks in a past war; on top — fame, activity, average and war trophies. Under it — “🏆 Season wrap-up N”: a picture with last season's awards",
            },
            {
                "t": "cmd",
                "c": "/rating",
                "d_uk": "показник актуального складу за 5 тижнів картинкою, кольори — за межами клану; колонка «±» — на скільки місць гравець піднявся ▲ чи опустився ▼ за тиждень; картинка лишається в чаті",
                "d_en": "the current roster score over 5 weeks as a picture, coloured by the clan's lines; the “±” column — how many places a player moved up ▲ or down ▼ over the week; the picture stays in the chat",
            },
            {
                "t": "tip",
                "id": "numbers",
                "uk": "Відповідай на картинку /season чи /rating або на список /list номерами з неї — «22» чи "
                      "«22 1 43 12». Бот напише «📈 Успішність гравців»: @username, нік посиланням на RoyaleAPI, "
                      "аналітика, слава за тиждень і CL, від найкращого. Лише соруки; бот пам'ятає таблицю 7 днів.",
                "en": "Reply to a /season or /rating picture or to the /list roster with numbers from it — “22” or "
                      "“22 1 43 12”. The bot writes “📈 Players' performance”: @username, the name linked to RoyaleAPI, "
                      "analytics, fame per week and CL, best first. Staff only; the bot remembers the table for 7 days.",
            },
        ],
    },
    {
        "id": "race",
        "group": "staff",
        "icon": "🚤",
        "title_uk": "Гонка й суперники",
        "title_en": "Race and rivals",
        "lead_uk": "Хто веде і чому",
        "lead_en": "Who leads and why",
        "blocks": [
            {
                "t": "p",
                "id": "week",
                "uk": "«зараз» — поточна гонка, «тиж. 1, 2…» — минулі тижні сезону. «Хто веде» — слава за тиждень і "
                      "скільки колод зіграв кожен клан групи; наш — кольором.",
                "en": "“now” — the current race, “wk 1, 2…” — past weeks of the season. “Who leads” — weekly fame and "
                      "how many decks each clan in the group played; ours is coloured.",
            },
            {
                "t": "p",
                "id": "quality",
                "uk": "«Якість проти зусилля»: вгору — краще грають (слава на колоду), вправо — більше колод відіграли. "
                      "Так видно, чи суперник попереду, бо сильніший, чи просто активніший — сума слави ці причини "
                      "змішує.",
                "en": "“Quality vs effort”: up — better play (fame per deck), right — more decks played. It shows "
                      "whether a rival is ahead because they are stronger or just more active — total fame mixes "
                      "these reasons.",
            },
            {
                "t": "shot",
                "img": "g-race.png",
                "img_en": "g-race.en.png",
                "cap_uk": "Минулий тиждень: хто веде і якість проти зусилля",
                "cap_en": "Last week: who leads and quality vs effort",
            },
            {
                "t": "p",
                "id": "rivals",
                "uk": "«Скільки набивають суперники» — їхнє середнє за останні тижні: гонка на день і колізей на "
                      "тиждень. Тижні, де клан відіграв менше 600 колод із 800, не враховані. Тап по клану — його "
                      "тижні. Нижче — по днях і місця по тижнях сезону.",
                "en": "“What rivals score” — their average over recent weeks: race per day and colosseum per week. "
                      "Weeks where a clan played fewer than 600 of 800 decks are ignored. Tap a clan for its weeks. "
                      "Below — by day and places per season week.",
            },
            {
                "t": "tip",
                "id": "days",
                "uk": "Гра не віддає розбивку по днях — бот записує її сам, починаючи з дня підключення. Для перших "
                      "тижнів «по днях» може бути порожнім.",
                "en": "The game has no daily breakdown — the bot records it itself from the day you connect. For the "
                      "first weeks “by day” may be empty.",
            },
            {
                "t": "cmd",
                "c": "/rivals",
                "d_uk": "суперники в гонці в чат",
                "d_en": "race rivals to the chat",
            },
        ],
    },
    {
        "id": "modules",
        "group": "staff",
        "icon": "🧩",
        "title_uk": "Модулі",
        "title_en": "Modules",
        "lead_uk": "«Ще» → «Модулі»: що бот уміє в цьому клані",
        "lead_en": "“More” → “Modules”: what the bot does in this clan",
        "blocks": [
            {
                "t": "p",
                "id": "core",
                "uk": "Базовий модуль — перевірка КВ, захист, ротація, аналітика, нагадування в приват, суперники й "
                      "слова-тригери — увімкнений завжди: без нього це вже не цей бот.",
                "en": "The base module — war checks, defense, rotation, analytics, private reminders, rivals and "
                      "trigger words — is always on: without it this is not the same bot.",
            },
            {
                "t": "p",
                "id": "extra",
                "uk": "Додаткові модулі можна вимкнути. Зараз їх два. «🏰 Альянс» — ротація між кланами й тижневий "
                      "звіт альянсу; вимкнений ховає свої команди з меню «/» і перестає їх виконувати: для клану без "
                      "альянсу це просто зайве. «🎁 Безкоштовні нагороди» — халява Clash Royale в чат клану; "
                      "увімкнений додає свій перемикач унизу «Налаштувань», вимкнений — перемикача немає й постів теж.",
                "en": "Extra modules can be turned off. There are two right now. “🏰 Alliance” — rotation between clans "
                      "and the weekly alliance report; when off it hides its commands from the “/” menu and stops "
                      "running them: for a clan without an alliance they are just clutter. “🎁 Free rewards” — Clash "
                      "Royale freebies to the clan chat; when on it adds its switch at the bottom of Settings, when "
                      "off there is no switch and no posts.",
            },
            {
                "t": "tip",
                "id": "triggers",
                "uk": "Слова-тригери: соруку достатньо написати в чаті «гонка» — бот відповість як на /check, «стата» — "
                      "як на /cw_stats. Рядовим учасникам слова нічого не роблять.",
                "en": "Trigger words: a co-leader can just type “гонка” in the chat — the bot answers like /check, "
                      "“стата” — like /cw_stats. For regular members the words do nothing.",
            },
        ],
    },
    {
        "id": "reception",
        "group": "staff",
        "icon": "🚪",
        "title_uk": "Приймальня",
        "title_en": "Reception",
        "lead_uk": "Чат для тих, хто хоче вступити в клан",
        "lead_en": "A chat for those who want to join the clan",
        "blocks": [
            {
                "t": "tip",
                "id": "templates",
                "uk": "📋 Шаблони відповідей: у приймальні кнопки з'являються самі, щойно ти вперше щось напишеш (у чаті "
                      "клану — напиши «шаблони»); бачиш їх лише ти. Тисни кнопку, наприклад «Defenders», — бот відповість останньому гравцеві, що писав у чаті "
                      "(іншому — спершу відповідай на його повідомлення), готовим текстом із живими цифрами клану (місце в Україні, кубки КВ, посилання). Кнопки й "
                      "тексти в кожного сорука свої: Налаштування → «🚪 Приймальня» → «📋 Шаблони відповідей». Згорнути чи "
                      "розгорнути кнопки — значок клавіатури ⌨️ у полі вводу; «шаблони» ще раз — оновити після правок.",
                "en": "📋 Reply templates: in the reception the buttons appear by themselves the first time you write (in "
                      "the clan chat — type “templates”); only you see them. Tap a button, e.g. “Defenders” — the bot replies to the last player who wrote in "
                      "the chat (for someone else, reply to their message first) with a ready text with live clan numbers (rank in Ukraine, war trophies, link). Each co-leader "
                      "has their own buttons and texts: Settings → “🚪 Reception” → “📋 Reply templates”. Collapse or expand "
                      "the buttons with the keyboard icon ⌨️ in the input field; “templates” again refreshes them after edits.",
            },
            {
                "t": "p",
                "id": "what",
                "uk": "Приймальня — окремий чат для тих, хто хоче вступити. Кожного, хто заходить, бот вітає й "
                      "просить надіслати ігровий тег. На тег бот пише «⏳ Збираю статистику…» і відповідає картинкою: "
                      "нік, клан, CL, кубки, слава на колоду, останні 6 тижнів КВ зліва направо (з журналу його "
                      "теперішнього клану й наших кланів альянсу; «не в клані» — тоді його там ще не було, «0» з «!» — "
                      "був, але не грав), слава на колоду за лігою клану («169 у клані 4к» — 4 000+ кубків КВ), чи "
                      "підходить за вимогами і його КВ-колоди з останніх боїв (не знайшли — так і пише, і показує "
                      "поточну колоду). Під картинкою — «Профіль гравця на RoyaleAPI» посиланням і «CL — N». Немає "
                      "клану — та сама картка без тижнів.",
                "en": "The reception is a separate chat for those who want to join. The bot greets everyone who "
                      "enters and asks for their game tag. To a tag the bot says “⏳ Collecting stats…” and replies with a "
                      "picture: name, clan, CL, trophies, fame per deck, the last 6 war weeks left to right (from their "
                      "current clan's log and our alliance clans; “not in clan” — they were not there yet, “0” with “!” — "
                      "there but did not play), fame per deck by clan league (“169 in a 4k clan” — 4,000+ war trophies), "
                      "whether they meet the requirements and their war decks from recent battles (none found — it "
                      "says so and shows the current deck). Under the picture — “Player profile on RoyaleAPI” as a "
                      "link and “CL — N”. No clan — the same card without weeks.",
            },
            {
                "t": "p",
                "id": "why",
                "uk": "Чому радимо три чати: в основному — списки, теги й пост мети для своїх; у чаті соруків — "
                      "службові звіти, щоб не засмічувати основний; у приймальні — чужі люди, які не бачать "
                      "внутрішньої кухні клану. Вистачає й двох: без приймальні бот просто нікого не вітає, а все "
                      "інше працює так само.",
                "en": "Why we suggest three chats: the main one has lists, tags and the meta post for members; the "
                      "staff chat has service reports so the main one stays clean; the reception has outsiders who "
                      "do not see the clan's inner workings. Two are enough too: without a reception the bot simply "
                      "greets nobody, everything else works the same.",
            },
            {
                "t": "tip",
                "id": "main",
                "uk": "Приймаєте людей просто в основному чаті — приймальню не підключайте. Основний чат нею бути не "
                      "може: інакше бот вітав би кожного, хто заходить, і відповідав профілем на кожен #тег в "
                      "обговоренні.",
                "en": "You take people straight into the main chat — do not connect a reception. The main chat cannot "
                      "be one: the bot would greet everyone who enters and reply with a profile to every #tag in "
                      "the discussion.",
            },
            {
                "t": "steps",
                "id": "setup",
                "uk": [
                    "Застосунок → «Налаштування» → «Чати клану» → «Приймальня» → «Обрати».",
                    "Бот відкриє приват із кнопкою «📌 Обрати приймальню»: Telegram покаже групи, де ти адмін, і "
                    "сам додасть туди бота.",
                    "Або в самому чаті приймальні надішли /reception_chat #ТЕГ_КЛАНУ.",
                    "Бот напише в приймальні, що підключено, і покаже, як виглядатиме привітання.",
                ],
                "en": [
                    "App → “Settings” → “Clan chats” → “Reception” → “Pick”.",
                    "The bot opens a private chat with the “📌 Pick the reception” button: Telegram shows groups "
                    "where you are an admin and adds the bot there itself.",
                    "Or send /reception_chat #CLAN_TAG in the reception chat itself.",
                    "The bot posts in the reception that it is connected and shows what the greeting looks like.",
                ],
            },
            {
                "t": "p",
                "id": "app",
                "uk": "Усе інше — у застосунку: «Налаштування» → картка «🚪 Приймальня». Там вмикаються привітання, "
                      "відповідь на тег і «кликати соруків» (бот згадає власників і супер-адмінів, щойно прийшов тег). "
                      "Там же — вимоги до заявника: рівень колекції, кубки, перемоги в КВ. Задай їх — і на тег бот "
                      "одразу напише «✅ Підходить» або чого саме бракує. І там же редагується привітання з "
                      "попереднім переглядом. У привітанні біля кожного клану — скільки в ньому гравців («· 👥 47/50»).",
                "en": "Everything else is in the app: “Settings” → the “🚪 Reception” card. It turns on the greeting, "
                      "the reply to a tag and “call co-leaders” (the bot mentions owners and super admins as soon as a "
                      "tag arrives). It also holds applicant requirements: collection level, trophies, war wins. Set "
                      "them and the bot answers a tag with “✅ Meets” or exactly what is missing. The greeting is "
                      "edited there too, with a preview. The greeting shows how many players each clan has (“· 👥 47/50”).",
            },
            {
                "t": "p",
                "id": "auto",
                "uk": "🤖 Приймальня-автомат (альянс): новачок мовчить 10 хвилин — бот сам просить тег, з картинкою, де "
                      "його знайти, далі нагадує раз на 6 годин. Після тегу бот радить, куди вступати: клан за рівнем "
                      "колекції (CL), результатами КВ і колодами (метові — вище, свої — у клан для росту). Новачок "
                      "бачить таблицю «у вас / вимога» й «детальніше відпише адміністратор». Є місце — картку "
                      "«оформіть» отримують соруки того клану; місць немає — картка йде в гілку ротації великого чату "
                      "соруків (/rotation_here у потрібній гілці) з тими, кого можна ротувати.",
                "en": "🤖 Auto reception (alliance): a newcomer stays silent for 10 minutes — the bot asks for their tag "
                      "with a picture of where to find it, then reminds every 6 hours. After the tag the bot suggests "
                      "where to join: a clan by collection level (CL), war results and decks (meta decks go higher, own "
                      "decks go to a growth clan). The newcomer sees a “you / requirement” table and “an admin will "
                      "tell you more”. If there is room, that clan's co-leaders get a “please sort out” card; if full, "
                      "the card goes to the rotation thread of the big staff chat (/rotation_here in that thread) with "
                      "who can be rotated.",
            },
            {
                "t": "tip",
                "id": "joined",
                "uk": "Новачка вже прийняли в клан альянсу (менше 7 днів підряд), а він прийшов у приймальню — бот пише "
                      "йому «🎉 тебе прийняли, адміністратор оформить», а сорукам того клану — «✅ Уже в клані, "
                      "оформіть». «Ти вже в клані, питання — до лідера» бот відповідає лише тим, хто в клані тиждень і "
                      "більше.",
                "en": "The newcomer was already accepted into an alliance clan (under 7 days in a row) and came to the "
                      "reception — the bot tells them “🎉 you've been accepted, an admin will sort you out”, and that "
                      "clan's co-leaders get “✅ Already in the clan, please sort out”. “You're already in a clan, ask "
                      "your leader” is only for those in the clan for a week or more.",
            },
            {
                "t": "tip",
                "id": "clean",
                "uk": "🧹 Прийняли людину — вона вже в клані в грі й у чаті клану, а досі сидить у приймальні? Бот сам "
                      "це помітить і напише в чат соруків «🧹 Прибрати / ✖️ Лишити». «Прибрати» — людина зникає з "
                      "приймальні разом з усіма своїми повідомленнями (повернутись зможе) і з привітанням бота їй. "
                      "Перемикач «Прибирати прийнятих самому» в картці «🚪 Приймальня» — тоді бот не питає, а прибирає "
                      "одразу й пише в чат соруків, кого прибрав. Соруків і адмінів не чіпає ніколи; для бану бот має "
                      "бути адміном із правом блокувати.",
                "en": "🧹 Accepted someone — they are in the clan in the game and in the clan chat, but still sit in the "
                      "reception? The bot notices it and writes to the staff chat “🧹 Remove / ✖️ Keep”. “Remove” — the "
                      "person leaves the reception with all their messages (they can come back) and the bot's greeting "
                      "to them. The “Remove accepted players myself” switch in the “🚪 Reception” card makes the bot do "
                      "it right away and report to the staff chat. Co-leaders and admins are never touched; to ban, the "
                      "bot needs admin rights to ban users.",
            },
            {
                "t": "p",
                "id": "text",
                "uk": "Своє привітання: у чаті приймальні надішли /set_reception_text і текст одним повідомленням. "
                      "Слово {name} бот замінить ім'ям новачка. Наприклад: «/set_reception_text Привіт, {name}! "
                      "Кинь свій тег — глянемо профіль 💪». Бот одразу покаже, як його побачить новачок. Повернути "
                      "стандартне — /set_reception_text off.",
                "en": "Your own greeting: in the reception chat send /set_reception_text and the text in one message. "
                      "The bot replaces {name} with the newcomer's name. For example: “/set_reception_text Hi, "
                      "{name}! Send your tag — we will check your profile 💪”. The bot shows right away how a "
                      "newcomer will see it. Back to the standard one — /set_reception_text off.",
            },
            {
                "t": "cmd",
                "c": "/reception_chat",
                "d_uk": "зробити цей чат приймальнею клану",
                "d_en": "make this chat the clan reception",
            },
            {
                "t": "cmd",
                "c": "/set_reception_text",
                "d_uk": "своє привітання для приймальні",
                "d_en": "your own reception greeting",
            },
        ],
    },
    {
        "id": "alliance",
        "group": "alliance",
        "icon": "🏰",
        "title_uk": "Альянс: навіщо і як влаштований",
        "title_en": "Alliance: why and how it works",
        "lead_uk": "Коли кланів кілька",
        "lead_en": "When you run several clans",
        "blocks": [
            {
                "t": "p",
                "id": "why",
                "uk": "Альянс потрібен, лише коли кланів кілька: сильніший, слабший, академія. Він дає ротацію "
                      "гравців між кланами, спільний тижневий звіт і одну приймальню для новачків. Клану, що сам по "
                      "собі, альянс не потрібен — вимкни модуль у «Модулях».",
                "en": "An alliance only matters with several clans: a stronger one, a weaker one, an academy. It gives "
                      "player rotation between clans, a shared weekly report and one reception for newcomers. A clan "
                      "on its own does not need it — turn the module off in “Modules”.",
            },
            {
                "t": "p",
                "id": "ladder",
                "uk": "Клани стоять сходинками — від найсильнішого згори до академії внизу. Рівні клани мають одну "
                      "сходинку (риска зліва): між собою вони не ротують, підвищення веде на сходинку вище. «без КВ» — "
                      "клан, що не грає Кланову війну (академія).",
                "en": "Clans stand in steps — from the strongest at the top to the academy at the bottom. Equal clans "
                      "share a step (a line on the left): they do not rotate between each other, a promotion leads one "
                      "step up. “no CW” — a clan that does not play Clan War (an academy).",
            },
            {
                "t": "shot",
                "img": "g-alliance.png",
                "img_en": "g-alliance.en.png",
                "cap_uk": "Сходинки альянсу; «Змінити» — склад і порядок",
                "cap_en": "Alliance steps; “Edit” — members and order",
            },
            {
                "t": "steps",
                "id": "edit",
                "uk": [
                    "«Налаштування» → «🏰 Альянс» → «✏️ Змінити».",
                    "⇅ — перенести клан на іншу сходинку або окремою сходинкою між іншими.",
                    "✕ — прибрати клан з альянсу. Лишиться один клан — альянс розпуститься, бот попередить.",
                    "«Назва альянсу», «＋ Додати мій клан» (клан, де ти теж сорук) і «🔗 Запросити клан» (чужий).",
                ],
                "en": [
                    "“Settings” → “🏰 Alliance” → “✏️ Edit”.",
                    "⇅ — move a clan to another step or to its own step between others.",
                    "✕ — remove a clan from the alliance. If one clan would remain, the alliance dissolves — the bot "
                    "warns you.",
                    "“Alliance name”, “＋ Add my clan” (a clan where you are also a co-leader) and “🔗 Invite a clan” "
                    "(someone else's).",
                ],
            },
            {
                "t": "cmd",
                "c": "/alliance_week",
                "d_uk": "тижневий звіт альянсу: скільки гравців у кожному клані («👥 47/50»), слава, колоди, найкращі гравці, місце в Україні",
                "d_en": "weekly alliance report: players in each clan (“👥 47/50”), fame, decks, best players, place in Ukraine",
            },
        ],
    },
    {
        "id": "rotation",
        "group": "alliance",
        "icon": "🔄",
        "title_uk": "Ротація",
        "title_en": "Rotation",
        "lead_uk": "Кого підняти вище і кого опустити",
        "lead_en": "Whom to move up and whom down",
        "blocks": [
            {
                "t": "p",
                "id": "what",
                "uk": "Бот радить, кого перевести в сильніший клан, а кого — у слабший. Рішення завжди за соруками: "
                      "бот нікого не переводить сам.",
                "en": "The bot suggests whom to move to a stronger clan and whom to a weaker one. The decision is always "
                      "the co-leaders': the bot moves nobody on its own.",
            },
            {
                "t": "steps",
                "id": "rules",
                "uk": [
                    "Рахується показник аналітики — слава на колоду за останні тижні.",
                    "Вгору: показник від 175 і рівень колекції не нижчий, ніж вимагає клан сходинкою вище.",
                    "Вниз: показник до 150. Нікого такого — межа розширюється до 155, 160, 170.",
                    "Лише ті, хто грав щонайменше 2 тижні й прив'язаний до Telegram. Лідера й соруків не пропонує.",
                    "У звіті альянсу — не більше 2 вгору і 2 вниз на клан.",
                ],
                "en": [
                    "The analytics score counts — fame per deck over recent weeks.",
                    "Up: a score of 175+ and a collection level no lower than the clan one step up requires.",
                    "Down: a score of 150 or less. Nobody like that — the limit widens to 155, 160, 170.",
                    "Only players who played at least 2 weeks and are linked to Telegram. The leader and co-leaders "
                    "are never suggested.",
                    "The alliance report has at most 2 up and 2 down per clan.",
                ],
            },
            {
                "t": "tip",
                "id": "profile",
                "uk": "Гравець бачить свій показник і скільки бракує до порогу — у «Мій профіль» → «Огляд» → "
                      "«Таблиця аналітики».",
                "en": "A player sees their score and how far they are from the line — in “My profile” → “Overview” → "
                      "“Analytics table”.",
            },
            {
                "t": "p",
                "id": "elder",
                "uk": "Там же бот пропонує, кого з рядових підвищити до старійшини: слава за тиждень від 3200 разово "
                      "або від 3000 двічі за сезон.",
                "en": "It also suggests which members to promote to elder: weekly fame of 3200+ once or 3000+ twice in "
                      "the season.",
            },
            {
                "t": "p",
                "id": "draft",
                "uk": "Під /rotation — «📝 Приблизний текст ротації»: готовий допис після КВ. Угорі «Клан 👥 48/50», "
                      "тип тижня й місце медаллю — за кубками: два клани, що фінішували одночасно й отримали однаково, "
                      "ділять місце («🥇 1 місце — спільне з …»). Далі середнє на колоду проти переможця групи; хто "
                      "прийшов (з якого нашого клану), повернувся й пішов (скільки пробув) — без технічних перевходів і "
                      "тих, хто заходив на кілька годин; ротації за кланами; до 5 кандидатів угору й униз; пропуски — "
                      "по днях, разом із тими, хто вже пішов, а чого немає в знімках бота — рядком «без розбивки по "
                      "днях». Де потрібне ваше рішення — «✍️ …»: гонка, хто пішов, пропуски, ключове.",
                "en": "Under /rotation — “📝 Draft rotation text”: a ready post after the war. On top — “Clan 👥 48/50”, "
                      "the week type and the place as a medal, by trophies: two clans that finished together and got the "
                      "same share the place. Then the average per deck vs the group winner; who joined, came back and left "
                      "(how long they stayed) — without technical rejoins and few-hour visitors; rotations by clan; up to 5 "
                      "candidates up and down; misses by day, including players who already left, plus a “not split by "
                      "day” line for what the bot's snapshots missed. Where your decision is needed — “✍️ …”.",
            },
            {
                "t": "cmd",
                "c": "/rotation",
                "d_uk": "ротація одного клану — зручно в чаті соруків",
                "d_en": "rotation for one clan — handy in the staff chat",
            },
            {
                "t": "cmd",
                "c": "/rotation_all",
                "d_uk": "ротація всього альянсу",
                "d_en": "rotation for the whole alliance",
            },
        ],
    },
    {
        "id": "invite",
        "group": "alliance",
        "icon": "✉️",
        "title_uk": "Запрошення чужого клану",
        "title_en": "Inviting another clan",
        "lead_uk": "Одноразове посилання на 7 днів",
        "lead_en": "A one-time link for 7 days",
        "blocks": [
            {
                "t": "p",
                "id": "why",
                "uk": "Свій клан (де ти теж сорук) додаєш сам. Чужий — лише за запрошенням: тег клану публічний, і "
                      "без згоди його керівників ніхто не може записати клан в альянс.",
                "en": "You add your own clan (where you are also a co-leader) yourself. Someone else's — only by "
                      "invitation: a clan tag is public, and nobody can put a clan in an alliance without its "
                      "leaders' consent.",
            },
            {
                "t": "steps",
                "id": "how",
                "uk": [
                    "Клан, який запрошуєш, спершу має бути підключений до бота (див. «Як підключити клан»).",
                    "«Альянс» → «✏️ Змінити» → «🔗 Запросити клан» — бот дасть посилання.",
                    "Надішли його керівнику того клану. Він відкриває посилання, обирає свій клан і приймає.",
                    "Новий клан стає окремою сходинкою внизу; перенести його вище можна кнопкою ⇅.",
                ],
                "en": [
                    "The clan you invite must first be connected to the bot (see “How to connect a clan”).",
                    "“Alliance” → “✏️ Edit” → “🔗 Invite a clan” — the bot gives you a link.",
                    "Send it to that clan's leader. They open the link, pick their clan and accept.",
                    "The new clan becomes its own step at the bottom; move it higher with ⇅.",
                ],
            },
            {
                "t": "warn",
                "id": "rules",
                "uk": "Посилання спрацьовує один раз і живе 7 днів: переслане далі воно вже не впустить нікого. "
                      "Чинні запрошення видно в режимі змін — там же їх можна відкликати. Прийняти може лише той, хто "
                      "має роль у чаті запрошеного клану.",
                "en": "The link works once and lasts 7 days: forwarded on, it lets nobody else in. Active invitations "
                      "are shown in edit mode — you can revoke them there. Only someone with a role in the invited "
                      "clan's chat can accept.",
            },
        ],
    },
    {
        "id": "tagged",
        "group": "player",
        "icon": "📢",
        "title_uk": "Чому бот мене тегає",
        "title_en": "Why the bot tags me",
        "lead_uk": "І як зробити, щоб не тегав",
        "lead_en": "And how to stop it",
        "blocks": [
            {
                "t": "p",
                "id": "why",
                "uk": "Бот тегає тебе в чаті клану в трьох випадках:",
                "en": "The bot tags you in the clan chat in three cases:",
            },
            {
                "t": "steps",
                "uk": [
                    "Іде день КВ, а ти ще не відіграв усі 4 колоди. Перевірка йде в години, які обрали соруки, "
                    "і тегає лише тих, хто не відіграв.",
                    "Список захисту корабля: ти серед 15 гравців із найвищим рівнем колекції, і сорук просить "
                    "поставити захист.",
                    "Скликання: сорук кличе весь клан командою /all.",
                ],
                "en": [
                    "It is a war day and you have not played all 4 decks yet. The check runs at hours the "
                    "co-leaders chose and tags only those who have not played.",
                    "The boat defense list: you are among the 15 players with the highest collection level, and a "
                    "co-leader asks you to set up defense.",
                    "A summon: a co-leader calls the whole clan with /all.",
                ],
            },
            {
                "t": "tip",
                "id": "notag",
                "uk": "Щоб бот не тегав тебе в чаті: відіграй колоди 😉, постав причину пропуску (/reason) або "
                      "ввімкни нагадування в приват (/reminders) з перемикачем «не тегати мене в чаті».",
                "en": "To stop being tagged in the chat: play your decks 😉, set an absence reason (/reason) or turn "
                      "on private reminders (/reminders) with the “do not tag me in the chat” switch.",
            },
            {
                "t": "p",
                "id": "need",
                "uk": "Від тебе потрібно лише дві речі: грати колоди КВ і один раз попросити сорука прив'язати твій "
                      "ігровий акаунт до Telegram. Більше нічого налаштовувати не треба.",
                "en": "Only two things are needed from you: play your war decks and, once, ask a co-leader to link "
                      "your game account to Telegram. Nothing else needs setting up.",
            },
        ],
    },
    {
        "id": "link",
        "group": "player",
        "icon": "🔗",
        "title_uk": "Прив'язка до Telegram",
        "title_en": "Linking to Telegram",
        "lead_uk": "Щоб бот знав, хто ти",
        "lead_en": "So the bot knows who you are",
        "blocks": [
            {
                "t": "p",
                "id": "why",
                "uk": "Бот бачить склад клану в грі, але не знає, хто з гравців — ти в Telegram. Прив'язка "
                      "з'єднує твій ігровий тег із твоїм акаунтом Telegram. Без неї:",
                "en": "The bot sees the clan roster in the game but does not know which player is you in Telegram. "
                      "Linking connects your game tag to your Telegram account. Without it:",
            },
            {
                "t": "steps",
                "id": "without",
                "uk": [
                    "бот не може тебе тегнути — у звітах ти «без TG»;",
                    "не дійдуть нагадування в приват;",
                    "застосунок покаже лише твій профіль і колоди — без складу, аналітики й гонки клану.",
                ],
                "en": [
                    "the bot cannot tag you — reports show you as “no TG”;",
                    "private reminders will not reach you;",
                    "the app shows only your profile and decks — not the clan's roster, analytics and race.",
                ],
            },
            {
                "t": "p",
                "id": "who",
                "uk": "Сам: тисни «🎮 Це я — прив'язати акаунт» під повідомленням бота в чаті клану (новеньким бот "
                      "показує її сам, щойно вони заходять у чат), надішли боту "
                      "свій тег із гри (бот покаже картинкою, де він), і коли покаже картку акаунта — «✅ Так, це я». Одразу "
                      "після цього бот запропонує нагадування про КВ і тижневу аналітику (понеділок — підсумок, "
                      "середа — сет на війну). Тег уже за кимось — вирішує сорук. Або по-старому: кинь "
                      "тег у чат, і сорук відповість словом «лінк». ВІДВ'ЯЗАТИ свій акаунт можна самому: "
                      "застосунок → Профіль → кнопка акаунтів → «⛓ Відв'язати цей акаунт».",
                "en": "Yourself: tap “🎮 That's me — link my account” under the bot's message in the clan chat (the bot "
                      "shows it to newcomers itself as soon as they join the chat), send "
                      "the bot your in-game tag (it shows a picture of where it is), and when it shows the account card — "
                      "“✅ Yes, that's me”. Right after that the bot offers war reminders and weekly analytics "
                      "(Monday — your week, Wednesday — your war set). If the tag is taken, a co-leader decides. Or the old way: "
                      "post your tag in the chat and a co-leader replies with the word “link”. You CAN unlink your "
                      "own account: app → Profile → accounts button → “⛓ Unlink this account”.",
            },
            {
                "t": "tip",
                "id": "chattag",
                "uk": "Після прив'язки бот сам ставить тобі в чаті клану підпис — твій нік у грі (без емодзі). "
                      "Підпис, який уже поставив сорук, бот не чіпає, доки ти не зміниш нік у грі — тоді оновить. "
                      "Відв'язався чи вийшов із клану — свій підпис бот прибере. Адмінам групи підпис не ставиться.",
                "en": "Once linked, the bot sets your tag in the clan chat to your in-game name (no emoji). A tag a "
                      "co-leader already set stays until you change your in-game name — then the bot updates it. "
                      "Unlinked or left the clan — the bot removes the tag it set. Group admins don't get one.",
            },
            {
                "t": "tip",
                "id": "check",
                "uk": "Перевірити просто: напиши боту в приват /start → «🎮 Я гравець». Там сказано, чи прив'язаний "
                      "твій акаунт. У «Складі» прив'язаного видно за значком ✅ біля ніка.",
                "en": "Easy to check: send /start to the bot in private → “🎮 I am a player”. It says whether your "
                      "account is linked. In the Roster a linked player has ✅ next to the name.",
            },
            {
                "t": "tip",
                "id": "nick",
                "uk": "Щоб бот міг тегати тебе в чаті, у Telegram потрібен @нік. Немає ніка — тегу не буде, але "
                      "нагадування в приват працюють і без нього.",
                "en": "For the bot to tag you in the chat you need a Telegram @username. No username — no tag, but "
                      "private reminders work without it.",
            },
            {
                "t": "p",
                "id": "twins",
                "uk": "Кілька акаунтів у грі? Кожен прив'язується окремо, до того самого Telegram. Нагадування "
                      "прийде одним повідомленням про всі, а в профілі акаунти перемикаються тапом по ніку.",
                "en": "Several game accounts? Each is linked separately, to the same Telegram. You get one reminder "
                      "about all of them, and in the profile you switch accounts by tapping the name.",
            },
            {
                "t": "cmd",
                "c": "/link #TAG",
                "d_uk": "відповіддю на повідомлення гравця — прив'язати його (лише соруки)",
                "d_en": "as a reply to a player's message — link them (co-leaders only)",
            },
        ],
    },
    {
        "id": "reminders",
        "group": "player",
        "icon": "⏰",
        "title_uk": "Нагадування в приват",
        "title_en": "Private reminders",
        "lead_uk": "Тихо, у зручні години, замість тегу в чаті",
        "lead_en": "Quietly, at hours you choose, instead of a chat tag",
        "blocks": [
            {
                "t": "p",
                "id": "what",
                "uk": "Бот може писати тобі особисто, якщо в день КВ ти ще не відіграв усі 4 колоди. Окремо "
                      "вмикаються нагадування про захист корабля.",
                "en": "The bot can message you personally if on a war day you have not played all 4 decks yet. "
                      "Boat defense reminders are switched on separately.",
            },
            {
                "t": "steps",
                "id": "setup",
                "uk": [
                    "Напиши боту в приват /start — один раз. Без цього Telegram не дозволяє ботові писати першим.",
                    "Надішли /reminders.",
                    "Увімкни КВ і/або захист і обери години — від 2 до 6 на добу. Одна година — це не "
                    "нагадування, а випадковість, тому працює від двох.",
                    "За бажанням — «не тегати мене в чаті»: тоді пінгуватимуть лише в приваті. Нік у списку "
                    "в чаті лишиться — соруки мають бачити, хто не відіграв, — просто без сповіщення.",
                ],
                "en": [
                    "Send /start to the bot in private — once. Without it Telegram does not let a bot write first.",
                    "Send /reminders.",
                    "Turn on war and/or defense and pick hours — 2 to 6 a day. One hour is a coincidence, not a "
                    "reminder, so it starts from two.",
                    "Optionally — “do not tag me in the chat”: then you are pinged only in private. Your name stays "
                    "on the chat list — the co-leaders must see who has not played — just without a ping.",
                ],
            },
            {
                "t": "tip",
                "id": "rich",
                "uk": "Нагадування, «📬 Тиждень гравця» й «🏆 Твій сезон» приходять таблицями: КВ тижня, рейтинг, тренд "
                      "смужками, найкраща колода картинкою. Кінець КВ-дня показано в годиннику твого телефона й «через "
                      "N год». Старий Telegram таблиць не вміє — тоді прийде звичайний текст чи картинка.",
                "en": "Reminders, “📬 Player's week” and “🏆 Your season” arrive as tables: the war week, rating, a trend "
                      "bar, the best deck as a picture. The end of the war day is shown in your phone's own time and as "
                      "“in N h”. An old Telegram app without tables gets plain text or a picture instead.",
            },
            {
                "t": "warn",
                "id": "silent",
                "uk": "«Не тегати в чаті» діє, лише поки нагадування в приват справді працюють. Вимкнеш їх або "
                      "заблокуєш бота — теги в чаті повернуться: інакше ти просто зник би з поля зору соруків.",
                "en": "“Do not tag me in the chat” works only while private reminders really work. Turn them off or "
                      "block the bot and chat tags come back — otherwise you would simply vanish from the "
                      "co-leaders' view.",
            },
            {
                "t": "tip",
                "id": "played",
                "uk": "Відіграв 4/4 або поставив причину — бот не пише.",
                "en": "Played 4/4 or set a reason — the bot does not write.",
            },
            {
                "t": "tip",
                "id": "main",
                "uk": "Кілька акаунтів, а нагадування треба лише по одному? «Профіль» → нік зі стрілкою ▾ → "
                      "«⭐ Зробити основним». Тоді нагадування КВ, тег у чаті, /remind, «Тиждень гравця» й план на "
                      "війну — лише по ньому; про інші бот мовчить, у списках клану вони лишаються.",
                "en": "Several accounts but reminders only for one? “Profile” → the name with the ▾ arrow → "
                      "“⭐ Make main”. Then war reminders, the chat tag, /remind, “Player's week” and the war plan "
                      "are for it only; the bot stays quiet about the others, which stay in clan lists.",
            },
            {
                "t": "cmd",
                "c": "/reminders",
                "d_uk": "нагадування в приват: про що і в які години",
                "d_en": "private reminders: what about and at which hours",
            },
        ],
    },
    {
        "id": "reason",
        "group": "player",
        "icon": "📝",
        "title_uk": "Причина пропуску",
        "title_en": "Absence reason",
        "lead_uk": "Коли не встигаєш на КВ",
        "lead_en": "When you cannot make it to the war",
        "blocks": [
            {
                "t": "p",
                "id": "what",
                "uk": "Не можеш зіграти — робота, дорога, немає інтернету? Постав причину, і поки вона діє, бот не "
                      "тегатиме тебе в чаті й не писатиме в приват.",
                "en": "Cannot play — work, travel, no internet? Set a reason, and while it lasts the bot will not tag "
                      "you in the chat or message you in private.",
            },
            {
                "t": "steps",
                "id": "how",
                "uk": [
                    "Напиши боту /reason (або /причина) — у приваті або в чаті клану.",
                    "Коротко напиши, що сталося.",
                    "Обери, на скільки днів: від 1 до 5. Акаунтів кілька — бот спитає, для якого.",
                ],
                "en": [
                    "Send /reason to the bot — in private or in the clan chat.",
                    "Briefly write what happened.",
                    "Pick how many days: 1 to 5. Several accounts — the bot asks which one.",
                ],
            },
            {
                "t": "tip",
                "id": "seen",
                "uk": "Сорук бачить причину біля твого ніка в «Складі» й у звітах — пояснювати в чаті не доведеться.",
                "en": "Co-leaders see the reason next to your name in the Roster and in reports — no need to explain "
                      "in the chat.",
            },
            {
                "t": "warn",
                "id": "notgives",
                "uk": "Причина не грає колоди за тебе: клан усе одно отримає менше слави, а в аналітиці пропуск "
                      "лишиться пропуском. Це пояснення, а не звільнення.",
                "en": "A reason does not play decks for you: the clan still gets less fame, and in analytics a miss "
                      "stays a miss. It is an explanation, not an exemption.",
            },
            {
                "t": "cmd",
                "c": "/reason",
                "d_uk": "пояснити пропуск КВ на 1–5 днів",
                "d_en": "explain a war absence for 1–5 days",
            },
        ],
    },
    {
        "id": "profile",
        "group": "player",
        "icon": "👤",
        "title_uk": "Мій профіль",
        "title_en": "My profile",
        "lead_uk": "Твій акаунт, КВ, бої і прогрес на одному екрані",
        "lead_en": "Your account, war, battles and progress on one screen",
        "blocks": [
            {
                "t": "tip",
                "id": "fire",
                "uk": "🔥 Вогник під ніком — скільки бойових днів КВ поспіль ти відіграв усі 4 колоди. Пропустив "
                      "день — згас; поставив /причина — вогник чекає, не гасне. Його видно в профілі, у Складі, "
                      "у /me і в нагадуваннях.",
                "en": "🔥 The flame under your name — how many war battle days in a row you played all 4 decks. "
                      "Missed a day — it goes out; set /reason — it waits and does not go out. It shows in the "
                      "profile, the Roster, /me and reminders.",
            },
            {
                "t": "p",
                "id": "open",
                "uk": "Перша кнопка нижнього меню застосунку. Застосунок відкривається кнопкою меню в приваті з "
                      "ботом — одразу на профілі (з чату клану соруку — на «Аналітиці»). Фон світиться кольором твоєї ліги в рейтингу — вищої з цього й минулого сезону: на "
                      "початку сезону всіх скидають униз.",
                "en": "The first button of the app's bottom menu. The app opens with the menu button in your private "
                      "chat with the bot — straight on the profile (from the clan chat, co-leaders land on "
                      "“Analytics”). The background glows in the colour of your ranked league — the higher of "
                      "this and last season: everyone is reset down at the start of a season.",
            },
            {
                "t": "shot",
                "img": "g-profile-top.png",
                "img_en": "g-profile-top.en.png",
                "cap_uk": "Угорі — твій акаунт, під ним вкладки профілю",
                "cap_en": "Your account at the top, profile tabs below it",
            },
            {
                "t": "steps",
                "id": "tabs",
                "uk": [
                    "Під шапкою — «Останні 30 боїв» смужкою: стовпчик угору — перемога, униз — поразка, справа "
                    "свіжіші; поруч W/L/D і % перемог.",
                    "«Огляд» — «⚔️ КВ-досьє» (кільця «сьогодні / тиждень / явка», радар п'яти навичок і КВ по "
                    "тижнях), твоя причина пропуску, місце в таблиці аналітики (▲3 чи ▼2 — рух за тиждень), колоди "
                    "«Рейтинг / 🏆 Кубки / Івент», ліги й статистика гри плитками.",
                    "«Бої» — твої колоди й останні ~30 боїв (більше гра не віддає). У боях 1 на 1 обидві колоди "
                    "стоять поруч, посередині рахунок (зелений — перемога, червоний — поразка), під кожною середній "
                    "еліксир; біля івенту — його іконка. Тапни бій — подробиці й кнопки «в гру».",
                    "«КВ» — твої КВ-колоди й особисто, проти яких колод ти виграєш. Івент витіснив КВ-бої з журналу "
                    "гри — колоди не зникають: бот тримає їх 21 день або відновлює з твоїх КВ-боїв за 28 днів.",
                    "«Колекція» — угорі прогрес: скільки % колекції викачано до максимуму (частка вже вкладеного "
                    "золота), картки на максимумі, скільки можна покращити вже зараз, золото до максимуму, ще не "
                    "відкрито; нижче картки, рівні, еволюції, герої, бейджі.",
                    "«Прогрес» — графік кубків, бої по днях і місяцях і де ти серед гравців, зареєстрованих у боті.",
                ],
                "en": [
                    "Under the header — “Last 30 battles” as a strip: a bar up is a win, down is a loss, newest on "
                    "the right; next to it W/L/D and the win rate.",
                    "“Overview” — the “⚔️ War dossier” (rings “today / week / attendance”, a five-skill radar and war "
                    "by week), your absence reason, your place in the analytics table (▲3 or ▼2 — the week's move), "
                    "decks “Ranked / 🏆 Ladder / Event”, leagues and game stats as tiles.",
                    "“Battles” — your decks and the last ~30 battles (the game returns no more). In 1v1 battles both "
                    "decks stand side by side with the score in the middle (green — win, red — loss) and the "
                    "average elixir under each; an event shows its icon. Tap a battle for details and “to the game” "
                    "buttons.",
                    "“War” — your war decks and which decks you personally beat. If an event pushed war battles out "
                    "of the game log, the decks don't disappear: the bot keeps them for 21 days or rebuilds them from "
                    "your war battles of the last 28 days.",
                    "“Collection” — progress on top: how much of the collection is upgraded to max (the share of gold "
                    "already spent), cards at max, how many can be upgraded right now, gold to max, not unlocked "
                    "yet; below — cards, levels, evolutions, heroes, badges.",
                    "“Progress” — trophy chart, battles per day and month and where you stand among the players "
                    "registered in the bot.",
                ],
            },
            {
                "t": "tip",
                "id": "dossier",
                "uk": "⚔️ КВ-досьє — як читати (докладно — ⓘ біля заголовка). Радар 0–100: явка, стабільність, сила, "
                      "ріст, форма. Головне для ефективності — СИЛА: слава на одну колоду (175+ — сильний, 150–175 — "
                      "нормальний, нижче — зона ризику). Висока явка й низька сила — допоможуть колоди під мету й «🎯 Мій "
                      "сет»; висока сила й низька явка — нагадування.",
                "en": "⚔️ War dossier — how to read it (details — ⓘ by the title). Radar 0–100: attendance, consistency, "
                      "power, growth, form. The key to efficiency is POWER: fame per deck (175+ strong, 150–175 normal, "
                      "below — the risk zone). High attendance and low power — meta decks and “🎯 My set” help; high "
                      "power and low attendance — reminders help.",
            },
            {
                "t": "tip",
                "id": "dossierseason",
                "uk": "КВ-досьє — стовпчики за сезонами: тиждень колізею золотий, з підписом «W4» чи «W5». «Цей сезон / "
                      "Минулий» перемальовує радар (інший сезон пунктиром, ▲▼). «Серія зараз» — «N · перемог/поразок "
                      "поспіль». У «Гонці → По днях» найсвіжіший день угорі, попередні згорнуті.",
                "en": "War dossier — bars by season: the colosseum week is gold, labelled “W4” or “W5”. “This season / "
                      "Last” redraws the radar (the other season dashed, ▲▼). “Streak now” — “N · wins/losses in a "
                      "row”. In “Race → By day” the latest day is on top, earlier ones are folded.",
            },
            {
                "t": "p",
                "id": "season",
                "uk": "🏆 Твій сезон — після колізею в приват: медалі й колоди «64/64», слава на колоду, місце в клані й "
                      "«краще за X% гравців усіх кланів бота», тижні стовпчиками, 🔥 рекорд вогника, твої КВ-колоди з "
                      "перемогами, номінації, якщо ти їх узяв, і порада на новий сезон. Вимкнути собі — «🔕» під ним.",
                "en": "🏆 Your season — in DM after the colosseum: medals and decks “64/64”, fame per deck, your clan place "
                      "and “better than X% of players in all bot clans”, weeks as bars, 🔥 best streak, your war decks "
                      "with wins, awards if you got any, and a tip for the new season. Turn off for yourself — “🔕” "
                      "under it.",
            },
            {
                "t": "tip",
                "id": "twins",
                "uk": "Кілька акаунтів? Тапни нік зі стрілкою ▾ угорі профілю — відкриється список акаунтів. "
                      "Обраний акаунт веде весь застосунок: клан, склад, «Колоди» й «мій сет» — його. Акаунт "
                      "щойно перейшов в інший клан — він лишається в списку з позначкою й оновиться за кілька хвилин. "
                      "«⭐ Зробити основним» там само — тоді бот нагадує, тегає й шле «Тиждень гравця» лише по ньому.",
                "en": "Several accounts? Tap the name with the ▾ arrow at the top of the profile — a list of accounts "
                      "opens. The chosen account drives the whole app: its clan, roster, “Decks” and “my set”. An "
                      "account that just moved clans stays in the list with a mark and updates within minutes. "
                      "“⭐ Make main” is there too — then the bot reminds, tags and sends “Player's week” for it only.",
            },
            {
                "t": "p",
                "id": "share",
                "uk": "Унизу «Огляду» три кнопки. «📤 Поділитися» — картинка твого профілю, «📤 Мій тиждень» — "
                      "картинка «Тиждень гравця» (під нею кнопка «📬 Хочу свій звіт» веде в бота), «🤝 Порадити бота» — "
                      "посилання з коротким текстом друзям. Бот сам нікому нічого не шле: чат обираєш ти.",
                "en": "Three buttons at the bottom of “Overview”. “📤 Share” — a picture of your profile, “📤 My week” — "
                      "the “Player's week” picture (its “📬 I want my report” button leads to the bot), “🤝 Recommend "
                      "the bot” — a link with a short text for friends. The bot sends nothing on its own: you pick "
                      "the chat.",
            },
            {
                "t": "p",
                "id": "digest",
                "uk": "«📬 Підсумок тижня та рекомендації КВ-сетів» — перемикач унизу «Огляду». Щопонеділка, щойно закінчиться КВ, "
                      "приходить картка «📬 Тиждень гравця»: золотий блок «КВ тижня» (колоди з 16, слава, слава за "
                      "колоду, місце в рейтингу клану й показник за 5 тижнів — як у /rating, 🔥 вогник) і тренд за 5 "
                      "тижнів із вердиктом «зростання / стабільно / спад / зона ризику»; нижче — останні 15 боїв, "
                      "картки, найкраща КВ-колода за 28 днів і ціль одним рядком: «16 колод по 185+ слави → місце 10». "
                      "Кнопка — «🌍 Топові КВ-сети». У середу о 13:00 — «🎯 План на війну»: твій теперішній КВ-сет "
                      "(4 колоди без спільних карток, результат кожної за 28 днів боїв 1 на 1; смужка біля колоди: "
                      "зелена — готова, жовта — підкачати 1–2 картки, червона — бракує 3+), 2 сети під твою "
                      "прокачку й 2 найсильніші в меті з тим, що для них качати; слідом — як налаштувати нагадування КВ "
                      "під себе. Обидва приходять усім прив'язаним гравцям (якщо клан не вимкнув); вимкнути собі — цим "
                      "перемикачем або кнопкою «🔕» під будь-яким із двох, і це вимикає обидва. Під «Тижнем "
                      "гравця» — «📤 Поділитися» (картка окремим фото, щоб переслати) і «🖼 Картинкою / 📋 Таблицею»: "
                      "бот перемалює звіт і запам'ятає вибір. Те саме — у Профілі → «Вигляд звіту».",
                "en": "“📬 Weekly summary and war set tips” — a switch at the bottom of “Overview”. Every Monday, right after the war "
                      "ends, the “📬 Player's week” card arrives: a gold “War week” block (decks of 16, fame, fame per deck, "
                      "clan rank and the 5-week score — as in /rating, 🔥 streak) and the 5-week trend with a verdict "
                      "“rising / steady / dropping / risk zone”; below — last 15 battles, cards, the best war deck over "
                      "28 days and a one-line goal: “16 decks at 185+ fame → place 10”. The button is “🌍 Top war sets”. "
                      "On Wednesday at 13:00 — “🎯 War plan”: your current war set (4 decks with no shared cards, each one's "
                      "28-day 1v1 result; a bar by each deck: green — ready, yellow — upgrade 1–2 cards, red — 3+ "
                      "missing), 2 sets for your cards and the 2 strongest meta sets with what to upgrade; then "
                      "how to set war reminders your way. Both come to every linked player (unless the clan turned them off); "
                      "turn them off for yourself with this switch or “🔕” under either — that stops both. Under "
                      "“Player's week” — “📤 Share” (the card as a separate photo to forward) and “🖼 Picture / 📋 "
                      "Table”: the bot redraws the report and remembers. The same in Profile → “Report view”.",
            },
            {
                "t": "shot",
                "img": "g-profile-bottom.png",
                "img_en": "g-profile-bottom.en.png",
                "cap_uk": "Унизу «Огляду» — підсумок тижня в приват і кнопки «поділитися» в будь-який чат",
                "cap_en": "At the bottom of “Overview” — the weekly summary in DM and buttons to share to any chat",
            },
            {
                "t": "warn",
                "id": "history",
                "uk": "Прогрес бот записує сам, раз на добу, починаючи з вересня 2026. Заднім числом історії немає — "
                      "гра не зберігає минулих значень.",
                "en": "The bot records progress itself, once a day, starting September 2026. There is no history "
                      "before that — the game keeps no past values.",
            },
        ],
    },
    {
        "group": "player",
        "id": "decks",
        "icon": "🃏",
        "title_uk": "Колоди КВ",
        "title_en": "War decks",
        "lead_uk": "Мета, сети, пошук і копіювання в гру",
        "lead_en": "Meta, sets, search and copying into the game",
        "blocks": [
            {
                "t": "steps",
                "id": "howsearch",
                "uk": [
                    "Як шукати сет під себе: «🎯 мій сет» → «🔎 Картки» праворуч від рівнів.",
                    "Обрані картки — на весь СЕТ із чотирьох колод: бот сам розкладе їх по колодах.",
                    "Ліміт сету: до 8 еволюцій, до 8 героїв і чемпіонів, разом до 12 спец-карток (по три на "
                    "колоду) і 32 різні картки. Обереш більше — такого сету не існує.",
                    "Що більше обрано, то рідше вони вміщаються всі. Біля кожного сету — «обраних 9 з 12».",
                    "Не вмістилось у «Меті КВ» — бот підкаже, чи є такий сет у «Топ світу 1000».",
                    "Немає ніде — бот покаже найближчі сети (з частиною обраних карток). Вони складені ботом, "
                    "і їхня ефективність може бути слабкою.",
                ],
                "en": [
                    "How to search for your set: “🎯 my set” → “🔎 Cards” to the right of the levels.",
                    "The chosen cards apply to the whole four-deck SET: the bot spreads them across the decks.",
                    "Set limit: up to 8 evolutions, up to 8 heroes and champions, 12 special cards in total (three "
                    "per deck) and 32 different cards. Pick more — and such a set does not exist.",
                    "The more you pick, the less often they all fit. Each set shows “chosen 9 of 12”.",
                    "Doesn't fit in “War meta” — the bot tells you if such a set is in “World top 1000”.",
                    "Nowhere at all — the bot shows the closest sets (with some of the chosen cards). They are built "
                    "by the bot, and their effectiveness may be weak.",
                ],
            },
            {
                "t": "tip",
                "id": "myset",
                "uk": "🎯 «Мета КВ → мій сет» (і в «Топ світу 1000»): з 20 найпопулярніших колод класичної мети — ті, "
                      "які тобі найшвидше викачати, і сети з них, з ціною в золоті й копіях до обраного рівня. "
                      "«🔎 Картки» праворуч — сет з твоїми улюбленими картками (до 12 спец-карток на сет). Те саме золото — у «⬆ Моя прокачка».",
                "en": "🎯 “War meta → my set” (and in “World top 1000”): of the 20 most popular classic-meta decks — "
                      "the ones fastest for you to upgrade, and sets from them, priced in gold and copies to the "
                      "chosen level. “🔎 Cards” on the right — a set with your favourite cards (up to 12 special cards per set). The same "
                      "gold shows in “⬆ My levels”.",
            },
            {
                "t": "p",
                "id": "intro",
                "uk": "Вкладка «Колоди» показує, чим воюють найсильніші клани світу, і "
                      "допомагає зібрати свій набір на КВ. Щоночі бот читає бої топ-кланів "
                      "Кланової війни, тож мета — це те, що справді грають зараз, а не "
                      "чиясь думка.",
                "en": "The Decks tab shows what the strongest clans in the world fight with "
                      "and helps you build your own war set. Every night the bot reads the "
                      "battles of the top Clan War clans, so the meta is what people really "
                      "play right now, not somebody's opinion.",
            },
            {
                "t": "steps",
                "id": "tabs",
                "uk": [
                    "«Мета КВ» — популярні колоди топ-кланів. Точні колоди майже не "
                    "повторюються, тому схожі (збіг щонайменше 6 карток із 8) зведені "
                    "в одну — архетип. Популярність рахується за весь сезон, тож верх "
                    "списку тримається тижнями; рух видно у ▲/▼ біля відсотка — зміна "
                    "за тиждень, 🆕 — колода щойно потрапила в топ.",
                    "«КВ-сети» — чотири колоди, якими гравці справді воюють. У КВ "
                    "чотири колоди не можуть мати жодної спільної картки: це 32 різні "
                    "картки. Порядок — «сила» 0–100: наскільки колоди сильні й актуальні "
                    "в меті плюс результат самого гравця. Біля колоди «3 з 3» — його бої "
                    "нею, «мета 52%» — її відсоток перемог у всіх гравців топ-кланів, "
                    "«поза метою» — самоклепка. Дотик по сету або «🪙 Прокачка сету» — скільки "
                    "золота й копій тобі бракує на всі чотири колоди до обраного рівня.",
                    "«Топ світу 1000» — колоди найкращих гравців у рейтингових боях. Це "
                    "інша гра: одна колода й без правила спецслотів КВ.",
                    "«🏆 Топ 100» (золота) — КВ-сети тих, хто будь-коли фінішував у топ-100 світу (усі сезони з "
                    "2022 року). Лише справжні сети: 4 КВ-колоди, достатньо боїв, щонайменше 3 колоди — метові; "
                    "перемикач «колоди / КВ-сети». Значок «100» біля ніка скрізь у «Колодах» — такий гравець; їхні "
                    "сети стоять першими й у «Мета КВ», і в «Топ світу 1000».",
                    "«Наші» — колоди гравців клану, їхні КВ-сети й «проти яких колод» "
                    "клан виграє чи програє.",
                    "«Картки» — у кінці ряду: які картки злітають і падають за тиждень.",
                ],
                "en": [
                    "“War meta” — popular decks of the top clans. Exact decks almost "
                    "never repeat, so similar ones (at least 6 of 8 cards shared) are "
                    "merged into one archetype. Popularity counts the whole season, so "
                    "the top of the list holds for weeks; movement shows as ▲/▼ next to "
                    "the percentage — the change over a week, 🆕 — a deck just entered the top.",
                    "“War sets” — the four decks players actually fight with. In Clan "
                    "War the four decks cannot share a single card: that is 32 different "
                    "cards. Order — “power” 0–100: how strong and current the decks are "
                    "in the meta plus the player's own result. Next to a deck, “3 of 3” "
                    "is their battles with it, “meta 52%” its win rate across all top-clan "
                    "players, “off-meta” a home-made deck. Tap a set or “🪙 Set upgrade” — the gold "
                    "and copies you need for all four decks to the chosen level.",
                    "“World top 1000” — decks of the best players in ranked battles. A "
                    "different game: one deck and no war special-slot rule.",
                    "“🏆 Top 100” (gold) — war sets of players who ever finished in the world top 100 (every season "
                    "since 2022). Real sets only: 4 war decks, enough battles, at least 3 meta decks; a “decks / war "
                    "sets” switch. The “100” badge next to a name anywhere in “Decks” marks such a player; their sets "
                    "come first in “War meta” and “World top 1000” too.",
                    "“Ours” — your clan's decks, their war sets and which decks the clan "
                    "beats or loses to.",
                    "“Cards” — at the end of the row: which cards rise and fall over the week.",
                ],
            },
            {
                "t": "tip",
                "id": "search",
                "uk": "Шукаєш колоду під свої картки? «🔎 Картки»: обери, які картки мають "
                      "бути, і — другим кроком — які бути НЕ повинні. Вигляд важить: "
                      "заборона героя лишає звичайну й еволюційну картку, заборона "
                      "звичайної відсіює картку взагалі.",
                "en": "Looking for a deck around your cards? “🔎 Cards”: pick the cards that "
                      "must be in it and, as a second step, the ones that must NOT. The art "
                      "variant matters: banning the hero keeps the plain and evolved forms, "
                      "banning the plain form rules the card out entirely.",
            },
            {
                "t": "steps",
                "id": "copy",
                "uk": [
                    "Тисни на колоду — відкриється картка з рівнями твоїх карток.",
                    "«Відкрити колоду в грі» — гра відкриється й запропонує скопіювати "
                    "колоду; підтверди.",
                ],
                "en": [
                    "Tap a deck — a card opens with your card levels.",
                    "“Open deck in game” — the game opens and offers to copy the deck; "
                    "confirm.",
                ],
            },
            {
                "t": "warn",
                "id": "empty",
                "uk": "Слот у грі лишився порожнім? Отже, цієї картки або її еволюції у твоєму "
                      "акаунті ще немає: гра вставляє лише доступне. Застосунок каже про це "
                      "наперед — сірі картки в колоді й підказка під нею.",
                "en": "A slot stayed empty in the game? Then your account does not have that "
                      "card or its evolution yet: the game only fills in what is available. "
                      "The app warns about it upfront — greyed cards and a note under the "
                      "deck.",
            },
            {
                "t": "tip",
                "id": "ours",
                "uk": "«Наші» → за гравцями: від кращої аналітики до гіршої (значок «анал. N» кольором), у кожного — 4 "
                      "колоди, якими грав останніми, великими картками.",
                "en": "“Ours” → by players: from the best analytics to the worst (an “an. N” badge in colour), each "
                      "with the 4 decks they played last, in big cards.",
            },
            {
                "t": "p",
                "id": "sets",
                "uk": "«Скласти сет» — познач до чотирьох колод, і застосунок сам прибере ті, "
                      "що перетинаються з уже обраними. Сердечко ♡ біля колоди зберігає її в "
                      "«Обрані» — їх видно з будь-якого пристрою.",
                "en": "“Build a set” — tick up to four decks and the app removes the ones that "
                      "overlap with your picks. The ♡ next to a deck saves it to Favourites — "
                      "visible from any device.",
            },
            {
                "t": "steps",
                "id": "warsets",
                "uk": [
                    "КВ-сети — як читати. «Мета КВ → КВ-сети»: справжні сети гравців топ-50 кланів КВ світу — "
                    "чотири колоди, якими кожен найчастіше воює. «Топ світу 1000 → КВ-сети» — те саме для "
                    "найкращих гравців рейтингу (КВ вони грають мало, тож там головне — сила самих колод).",
                    "«сила 98» угорі сету — оцінка 0–100 і порядок списку. Складається з трьох частин: сила "
                    "колод у меті (45%) — їхній відсоток перемог на сотнях боїв усіх гравців топ-кланів; "
                    "актуальність (20%) — скільки з чотирьох колод зараз у меті; результат самого гравця (35%). "
                    "Так щасливчик із «6 з 6» на самоклепках не стоїть першим.",
                    "Біля кожної колоди: «3 з 3» — скільки боїв 1 на 1 гравець нею виграв із зіграних "
                    "(«×дуель» — у дуелі перемога за весь матч, окремої колоди там не видно); «мета 52%» — "
                    "сила цієї колоди в усіх гравців; «поза метою» — самоклепка, її сила невідома.",
                    "👑 біля ніка — гравець був у найвищій лізі рейтингу (Ultimate) цього або минулого сезону. "
                    "🏆 #120 — його місце в живому топ-1000 світу (таких мало, ~10 на дві тисячі).",
                    "Чип «👑 лише Ultimate · N» лишає тільки сети таких гравців. Навіщо: «сила» каже, наскільки "
                    "хороші КОЛОДИ, а 👑 — наскільки хороший ГРАВЕЦЬ. Топ-клан ще не означає сильного гравця, "
                    "а Ultimate — незалежне підтвердження. Хочеш сети лише перевірених гравців — увімкни. "
                    "Фільтр — короткий погляд: при наступному відкритті він знову вимкнений.",
                    "«⬆ Моя прокачка» переставляє 30 найсильніших сетів: спершу ті, які ти збереш цілком, а серед "
                    "них — що найкраще лягають на твої рівні (середній, найслабша картка, твої найвищі, еволюції, "
                    "підсилені в сезоні). «🔎 Картки» лишає сети з обраними картками.",
                    "Дотик по сету або «🪙 Прокачка сету» — скільки золота й копій бракує на всі чотири колоди "
                    "до обраного рівня, по кожній колоді й картці.",
                ],
                "en": [
                    "War sets — how to read them. “War meta → War sets”: real sets of players from the world top "
                    "50 war clans — the four decks each fights with most. “World top 1000 → War sets” — the same "
                    "for the best ranked players (they play little war, so the decks' own strength matters most).",
                    "“power 98” at the top of a set — a 0–100 score and the list order. Three parts: deck strength "
                    "in the meta (45%) — their win rate over hundreds of battles of all top-clan players; being "
                    "current (20%) — how many of the four decks are in today's meta; the player's own result "
                    "(35%). So a lucky “6 of 6” on home-made decks doesn't rank first.",
                    "Next to each deck: “3 of 3” — the player's 1v1 battles won out of played (“×duel” — a duel "
                    "is won by the whole match, a single deck isn't visible); “meta 52%” — this deck's strength "
                    "across all players; “off-meta” — a home-made deck, strength unknown.",
                    "👑 next to a name — the player was in the top ranked league (Ultimate) this or last season. "
                    "🏆 #120 — their place in the live world top 1000 (rare, ~10 in two thousand).",
                    "The “👑 Ultimate only · N” chip keeps only such players' sets. Why: “power” says how good the "
                    "DECKS are, 👑 — how good the PLAYER is. A top clan doesn't guarantee a strong player; "
                    "Ultimate is independent proof. Want sets of proven players only — turn it on. It's a quick "
                    "look: next time the filter is off again.",
                    "“⬆ My levels” reorders the 30 strongest sets: first the ones you can fully build, and among them "
                    "those that fit your levels best (average, weakest card, your highest, evolutions, season boosts). "
                    "“🔎 Cards” keeps sets with the chosen cards.",
                    "Tap a set or “🪙 Set upgrade” — the gold and copies you need for all four decks to the chosen "
                    "level, per deck and per card.",
                ],
            },
            {
                "t": "tip",
                "id": "favsets",
                "uk": "♡ біля сили сету (Мета КВ, Топ світу, Топ 100, Наші) зберігає весь сет — він з'явиться в «Обрані "
                      "→ КВ-сети» (3–4 колоди). «Зберегти сет» — від 3 колод.",
                "en": "♡ next to a set's power (War meta, World top, Top 100, Ours) saves the whole set — it appears in "
                      "“Favourites → War sets” (3–4 decks). “Save set” — from 3 decks.",
            },
            {
                "t": "steps",
                "id": "craft",
                "uk": [
                    "Свій сет на бойовий день — «Скласти сет» у ряду фільтрів: галочки біля колод, до чотирьох. "
                    "Колоди зі спільною карткою одразу стають недоступні.",
                    "Унизу смужка «Мій сет N/4». «Добрати» — колоди, що не перетинаються з обраними: мета, сети "
                    "топ-гравців і топ-1000. «⚡ Готові донабори» — дві колоди одразу кнопкою «+ Додати обидві».",
                    "Шторка «Твої сети»: «Зберегти сети» — у «Обрані», червона ← — назад; «Скинути» (червона, у "
                    "смужці) — почати з нуля. Прокрутив далеко — пігулка «↑ Нагору» над меню.",
                    "«📤 Поділитися» (зелена, від двох колод) — картинка сету з рівнями карток у будь-який чат. Під нею "
                    "кнопки 1️⃣–4️⃣ копіюють колоди в гру, а «🧩 Відкрити в боті» відкриває сет у конструкторі "
                    "отримувача — з ЙОГО рівнями й рядком «Бракує: …».",
                ],
                "en": [
                    "Your own set for battle day — “Build a set” in the filter row: ticks next to decks, up to four. "
                    "Decks sharing a card become unavailable at once.",
                    "At the bottom — the “My set N/4” bar. “Fill up” — decks that don't overlap your picks: meta, top "
                    "players' sets and the top 1000. “⚡ Ready completions” — two decks at once with “+ Add both”.",
                    "The “Your sets” sheet: “Save sets” — to Favourites, the red ← — back; “Reset” (red, in the bar) — "
                    "start over. Scrolled far — the “↑ To top” pill above the menu.",
                    "“📤 Share” (green, from two decks) — a picture of the set with card levels to any chat. Under it the "
                    "1️⃣–4️⃣ buttons copy the decks into the game, and “🧩 Open in the bot” opens the set in the "
                    "recipient's builder — with THEIR levels and a “Missing: …” line.",
                ],
            },
            {
                "t": "tip",
                "id": "craftfill",
                "uk": "«Скласти сет → Добрати»: рівні карток — того гравця, для кого складаєш. «🔎 З карткою» — лише "
                      "колоди з обраною карткою; вибрав кілька, що не влізуть в одну колоду (3+ еволюції тощо), — "
                      "колоди з будь-якою з них. «із сету топ-гравця» золотим — колода в меті. «Поділитися сетом» під "
                      "прокачку тімейта — на картинці «під прокачку <нік>», картки без еволюції чи героя або яких у "
                      "нього немає — сірі.",
                "en": "“Build a set → Fill”: card levels are those of the player you build for. “🔎 With card” — only "
                      "decks with the chosen card; several that cannot fit one deck (3+ evolutions etc.) — decks with "
                      "any of them. “from a top player's set” in gold — the deck is in the meta. “Share set” for a "
                      "teammate's upgrades — the picture says “to upgrade for <name>”, cards without the evolution or "
                      "hero, or missing, are grey.",
            },
            {
                "t": "tip",
                "id": "forwho",
                "uk": "«👤 Я ▾» у шапці вкладки — під чию прокачку рахувати: свою, тімейта або будь-кого за тегом "
                      "(останні 5 запам'ятовуються). Уся вкладка — «Моя прокачка», «мій сет», рівні й «Бракує» — "
                      "перерахується під його картки, а вгорі буде плашка «👤 Під прокачку …» з ✕. Склав сет — "
                      "надішли йому «📤 Поділитися».",
                "en": "“👤 Me ▾” in the tab header — whose cards to count for: yours, a teammate's or anyone's by tag "
                      "(the last 5 are remembered). The whole tab — “My levels”, “my set”, levels and “Missing” — is "
                      "recounted for their cards, with a “👤 For …” bar and ✕ on top. Built a set — send it to them "
                      "with “📤 Share”.",
            },
            {
                "t": "tip",
                "id": "nowset",
                "uk": "Угорі «Мета КВ → 🎯 мій сет» — «🧩 Сет під твою прокачку — грати вже зараз». Бот бере лише "
                      "метові колоди топ-кланів і складає сет навколо твоїх найвищих рівнів. Нижче CL 1900 — як грають "
                      "дуелі: «⭐ Основна» ×2 (уся прокачка — туди), «Третя» на здачу, «🧱 Затичка» із залишків; від CL "
                      "1900 — чотири рівноцінні колоди. «🔁 Witch замість Zappies — так грають 9%» — бот поставив твою "
                      "прокачанішу картку на місце тієї, якою її справді заміняють топ-гравці. «🔥 Підсилені в сезоні» — "
                      "ці картки до кінця сезону грають на рівні твоєї вежі, бот рахує їх так. Еволюції, якої немає, грає "
                      "звичайна картка. «📤 Поділитися» або «🧩 У конструктор»; нижче — «🎯 Що качати до сету мети».",
                "en": "At the top of “War meta → 🎯 my set” — “🧩 A set for your levels — play it now”. The bot takes only "
                      "top-clan meta decks and builds the set around your highest levels. Below CL 1900 — the way duels are "
                      "played: “⭐ Main” ×2 (all your levels go there), “Third”, and a “🧱 Filler” from what's left; from CL "
                      "1900 — four equal decks. “🔁 Witch instead of Zappies — 9% play it so” — your better-levelled card "
                      "in place of one top players really swap it for. “🔥 Boosted this season” — these play at your King "
                      "Tower level until the season ends. A missing evolution plays as the normal card. “📤 Share” or "
                      "“🧩 To builder”; below — “🎯 What to upgrade for a meta set”.",
            },
            {
                "t": "p",
                "id": "winrate",
                "uk": "Чому в «Меті КВ» немає відсотка перемог. У дуелі гра склеює всі "
                      "раунди в один запис із підсумованими коронами, тож результату окремої "
                      "колоди там немає — лишаються лише бої 1 на 1, третина даних. Поруч із "
                      "популярністю це було б число гіршої якості. У «Топ світу 1000» "
                      "відсоток є, але це перемоги САМИХ топ-гравців (у середньому ~61%): він "
                      "порівнює колоди між собою, а не показує твій шанс. Бої рахуються від "
                      "початку сезону КВ.",
                "en": "Why “War meta” has no win rate. In a duel the game glues all rounds "
                      "into one record with summed crowns, so there is no result for a single "
                      "deck — only 1v1 battles remain, a third of the data. Next to popularity "
                      "it would be a number of worse quality. “World top 1000” shows one, but "
                      "it is the win rate of the top players THEMSELVES (~61% on average): it "
                      "compares decks with each other, not your chance. Battles count from the "
                      "start of the war season.",
            },
        ],
    },
    {
        "id": "freebies",
        "group": "player",
        "icon": "🎁",
        "title_uk": "Безкоштовні нагороди",
        "title_en": "Free rewards",
        "lead_uk": "Халява Clash Royale — бот сам знаходить і приносить у чат",
        "lead_en": "Clash Royale freebies — the bot finds them and brings them to the chat",
        "blocks": [
            {
                "t": "p",
                "id": "what",
                "uk": "Supercell регулярно роздає нагороди: золото, скрині, емодзі, банери, коди магазину. Бот сам "
                      "перевіряє сайти, де про це пишуть, кожні 10 хвилин і приносить у чат клану пост «❗️Б Е З К О "
                      "Ш Т О В Н О❗️» з картинкою нагороди, датою «діє до…» і кнопкою «🎁 Забрати». Кожну знахідку "
                      "спершу перевіряє власник бота — у чат іде лише справжня роздача.",
                "en": "Supercell gives rewards away regularly: gold, chests, emotes, banners, store codes. The bot "
                      "checks the sites that write about it every 10 minutes and brings a “❗️F R E E❗️” post to the "
                      "clan chat with the reward's picture, an “available until…” date and a “🎁 Claim” button. The bot "
                      "owner checks every find first — only real giveaways reach the chat.",
            },
            {
                "t": "steps",
                "id": "claim",
                "uk": [
                    "Посилання на гру (ваучер) — тапни «🎁 Забрати» на телефоні: відкриється Clash Royale й видасть "
                    "нагороду.",
                    "Supercell Store — увійди тим самим Supercell ID, що в грі, і забери безкоштовну нагороду "
                    "(«Free Gift» / «FREE» → «Claim»). Скрині — у бонусній доріжці магазину.",
                    "Код магазину — тапни код у пості, він скопіюється; «🎁 Забрати» відкриє магазин уже з цим "
                    "кодом.",
                ],
                "en": [
                    "A game link (voucher) — tap “🎁 Claim” on your phone: Clash Royale opens and gives the reward.",
                    "Supercell Store — log in with the same Supercell ID as in the game and claim the free reward "
                    "(“Free Gift” / “FREE” → “Claim”). Chests are on the store's bonus track.",
                    "A store code — tap the code in the post to copy it; “🎁 Claim” opens the store with that code "
                    "already in.",
                ],
            },
            {
                "t": "tip",
                "id": "dm",
                "uk": "Хочеш халяву ще й у приват — тапни «🔔 Отримувати халяву в приват» під будь-яким постом. "
                      "Передумав — «🔕 Не надсилати халяву» під карткою в приваті. Пост приходить мовою, яку ти обрав "
                      "у боті.",
                "en": "Want freebies in DM too — tap “🔔 Get freebies in DM” under any post. Changed your mind — "
                      "“🔕 Stop freebies” under the card in DM. The post comes in the language you chose in the bot.",
            },
            {
                "t": "p",
                "id": "switch",
                "uk": "Соруку: це окремий модуль «🎁 Безкоштовні нагороди» в «Модулях», типово увімкнений. "
                      "Увімкнений — внизу «Налаштувань» з'являється його перемикач: ним можна тимчасово вимкнути "
                      "пости в чат, не вимикаючи модуль. Вимкнеш модуль — перемикача немає, і в чат клану бот "
                      "халяву не постить. Англомовному клану пост приходить англійською.",
                "en": "For co-leaders: this is a separate “🎁 Free rewards” module in Modules, on by default. "
                      "When it is on, its switch appears at the bottom of Settings — use it to pause the chat posts "
                      "without turning the module off. Turn the module off — the switch is gone and the bot posts no "
                      "freebies to the clan chat. An English-speaking clan gets the post in English.",
            },
            {
                "t": "warn",
                "id": "expired",
                "uk": "Роздачі тимчасові, а нагороду дають один раз на акаунт. Гра пише, що ваучер закінчився або "
                      "вже використаний, — отже, роздача минула або ти її вже забрав.",
                "en": "Giveaways are temporary and each reward is given once per account. The game says the voucher "
                      "expired or was already used — the giveaway is over or you already claimed it.",
            },
        ],
    },
    {
        "id": "trouble",
        "group": "help",
        "icon": "🆘",
        "title_uk": "Коли щось не так",
        "title_en": "When something is wrong",
        "lead_uk": "Що бачиш → чому → що робити",
        "lead_en": "What you see → why → what to do",
        "blocks": [
            {
                "t": "faq",
                "id": "tagplayed",
                "q_uk": "Мене тегнули, хоча я відіграв",
                "q_en": "I was tagged although I played",
                "a_uk": "Гра оновлює дані із затримкою: перевірка могла пройти за хвилину до твого бою. Ще буває, що "
                        "не відіграв інший твій акаунт — у тегу поруч із ніком написано, який саме.",
                "a_en": "The game updates data with a delay: the check may have run a minute before your battle. It "
                        "also happens that another account of yours did not play — the tag names which one.",
            },
            {
                "t": "faq",
                "id": "notagged",
                "q_uk": "Я не відіграв, а бот мене не тегає",
                "q_en": "I did not play and the bot does not tag me",
                "a_uk": "Для тегу в чаті потрібні прив'язка й @нік у Telegram. Без ніка в звітах ти «без TG». Ще "
                        "причини: у тебе діє причина пропуску або ввімкнено «не тегати мене в чаті».",
                "a_en": "A chat tag needs linking and a Telegram @username. Without a username reports show “no TG”. "
                        "Other reasons: you have an active absence reason or “do not tag me in the chat” is on.",
            },
            {
                "t": "faq",
                "id": "nodm",
                "q_uk": "Не приходять нагадування в приват",
                "q_en": "Private reminders do not arrive",
                "a_uk": "Найчастіше не натиснуто /start у приваті з ботом або бота заблоковано. Ще: обрано менше 2 "
                        "годин, акаунт не прив'язаний, ти вже відіграв або маєш причину.",
                "a_en": "Most often /start was never sent to the bot in private, or the bot is blocked. Also: fewer "
                        "than 2 hours picked, the account is not linked, you already played or have a reason.",
            },
            {
                "t": "faq",
                "id": "reasonfail",
                "q_uk": "Поставив причину, а мене все одно тегають",
                "q_en": "I set a reason and still get tagged",
                "a_uk": "Перевір, чи причина стоїть на тому акаунті (з кількома акаунтами бот питає, для якого) і чи "
                        "не минув її строк — вона діє від 1 до 5 днів.",
                "a_en": "Check that the reason is on the right account (with several accounts the bot asks which) and "
                        "that it has not expired — it lasts 1 to 5 days.",
            },
            {
                "t": "faq",
                "id": "noclans",
                "q_uk": "Застосунок не показує мій клан",
                "q_en": "The app does not show my clan",
                "a_uk": "Ти ще не прив'язаний або клан не підключений до бота. Тоді застосунок відкривається в "
                        "гостьовому режимі: видно твій профіль за тегом і колоди, а «Склад», «Аналітика» й «Гонка» — "
                        "після прив'язки. Гравцю — натиснути «🎮 Це я» в чаті клану або попросити сорука прив'язати; "
                        "соруку — попросити того, хто підключав клан, видати права (/addadmin).",
                "a_en": "You are not linked yet or the clan is not connected to the bot. Then the app opens in guest "
                        "mode: your profile by tag and the decks are there, while Roster, Analytics and Race open after "
                        "linking. A player taps “🎮 It’s me” in the clan chat or asks a co-leader to link them; a "
                        "co-leader asks whoever connected the clan to grant rights (/addadmin).",
            },
            {
                "t": "faq",
                "id": "missing",
                "q_uk": "Мене немає в «Складі»",
                "q_en": "I am not in the Roster",
                "a_uk": "Склад бот оновлює кожні 2 хвилини з гри. Щойно вступив — зачекай кілька хвилин. Досі немає "
                        "— перевір, чи ти справді в тому клані в грі.",
                "a_en": "The bot refreshes the roster from the game every 2 minutes. Just joined — wait a few "
                        "minutes. Still missing — check you are really in that clan in the game.",
            },
            {
                "t": "faq",
                "id": "appgroup",
                "q_uk": "Кнопка застосунку в групі не відкривається",
                "q_en": "The app button does not open in a group",
                "a_uk": "Це обмеження Telegram: у групі бот може дати лише посилання. Повноцінна кнопка — у приваті з "
                        "ботом, ліворуч від поля вводу.",
                "a_en": "It is a Telegram limitation: in a group the bot can only post a link. The real button is in "
                        "your private chat with the bot, left of the input field.",
            },
            {
                "t": "faq",
                "id": "botblind",
                "q_uk": "Бот не реагує на повідомлення в чаті",
                "q_en": "The bot does not react to chat messages",
                "a_uk": "Найчастіше бот не адміністратор чату: тоді Telegram не показує йому звичайних повідомлень. "
                        "Зроби його адміністратором. Ще може бути вимкнений модуль — тоді його команди не працюють.",
                "a_en": "Most often the bot is not a chat administrator: then Telegram hides regular messages from it. "
                        "Make it an administrator. A disabled module is another reason — its commands stop working.",
            },
            {
                "t": "faq",
                "id": "noautocheck",
                "q_uk": "Автоперевірка не приходить",
                "q_en": "The auto check does not arrive",
                "a_uk": "Перевір у «Налаштуваннях», що автоперевірка ввімкнена й обрано години. У тренувальні дні "
                        "(вівторок, середа) перевірок немає, у понеділок — лише до 12:40, у четвер — з 13:00.",
                "a_en": "Check in “Settings” that the auto check is on and hours are picked. There are no checks on "
                        "training days (Tuesday, Wednesday), on Monday only until 12:40, on Thursday from 13:00.",
            },
            {
                "t": "faq",
                "id": "coleader",
                "q_uk": "Сорук не бачить застосунку або налаштувань",
                "q_en": "A co-leader cannot see the app or settings",
                "a_uk": "Права в боті видає той, хто підключав клан: відповідь на повідомлення сорука командою "
                        "/addadmin або «Ще» → «Налаштування» → «👥 Соруки клану». Адмінка групи в Telegram прав у "
                        "боті не дає.",
                "a_en": "Bot rights are granted by whoever connected the clan: reply to the co-leader's message with "
                        "/addadmin, or More → Settings → “👥 Clan staff”. Being a Telegram group admin gives no rights "
                        "in the bot.",
            },
            {
                "t": "faq",
                "id": "royaleapi",
                "q_uk": "Цифри не збігаються з RoyaleAPI",
                "q_en": "Numbers differ from RoyaleAPI",
                "a_uk": "Посеред тижня гра не віддає тих, хто вже вийшов із клану, тож середнє може відрізнятись до "
                        "3%. Після закриття тижня цифри збігаються.",
                "a_en": "Mid-week the game does not return players who already left the clan, so averages can differ "
                        "by up to 3%. Once the week closes the numbers match.",
            },
        ],
    },
]


def guide_for(lang="uk"):
    """
    Розділи однією мовою — рівно те, що малює застосунок.

    Мову розкриваємо тут, а не в браузері: інакше кожен розділ поїхав би до
    телефона у двох примірниках, а верстка мусила б знати про мови.
    """
    lang = "en" if lang == "en" else "uk"

    def block(b):
        out = _block(b)
        # Мітка абзацу: на неї веде «📖 Докладніше в гайді» з кнопки ⓘ у
        # застосунку (посилання «розділ-мітка», див. tests/check_guide_refs.py).
        if b.get("id"):
            out["id"] = b["id"]
        return out

    def _block(b):
        kind = b["t"]
        if kind == "faq":
            return {"t": kind, "q": b.get("q_" + lang) or b["q_uk"], "a": b.get("a_" + lang) or b["a_uk"]}
        if kind in ("p", "tip", "warn", "steps"):
            return {"t": kind, "v": b.get(lang) or b["uk"]}
        if kind == "cmd":
            return {"t": kind, "c": b["c"], "d": b.get("d_" + lang) or b["d_uk"]}
        if kind == "shot":
            # Знімок своєю мовою: англійський файл — поруч, «img_en».
            return {"t": kind, "img": b.get("img_" + lang) or b["img"],
                    "cap": b.get("cap_" + lang) or b.get("cap_uk", "")}
        # Невідомий тип — краще пропустити, ніж покласти екран гайда.
        return {"t": "p", "v": ""}

    return [
        {
            "id": s["id"],
            "group": s.get("group", "player"),
            "icon": s["icon"],
            "title": s.get("title_" + lang) or s["title_uk"],
            "lead": s.get("lead_" + lang) or s["lead_uk"],
            "blocks": [block(b) for b in s["blocks"]],
        }
        for s in GUIDE
    ]
