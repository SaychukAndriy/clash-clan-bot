"""Скликання не має мовчки губити людей.

`/all` згадує через `text_mention` — це згадка по ЧИСЛОВОМУ id, і саме тому
вона працює навіть у того, хто взагалі не має @юзернейма. Зворотний бік: кого
бот не знає за id, того згадати так неможливо.

Доти таких просто пропускали — тихо. Людина сиділа в чаті, була у складі, у
`/list` мала галочку — і не отримувала скликання взагалі. На бойовій базі це
16 людей із 262: ті, хто ніколи нічого не написав, тож бот не бачив їхнього id.

Тепер їх згадуємо звичайним текстом: `@юзернейм` у повідомленні Telegram сам
перетворює на справжню згадку зі сповіщенням.

Функцію беремо СПРАВЖНЮ — вирізаємо `all_cmd` із файла й запускаємо на
заглушках. Перевірка «чи є в коді потрібний рядок» тут нічого не доводить:
зламати можна, не змінивши жодного рядка з тих, що шукаєш.
"""
import ast
import io

src = io.open("clan_bot/handlers_commands.py", encoding="utf-8").read()
tree = ast.parse(src)

WANT = {"all_cmd", "_user_id_from_linked_tg_field", "_summon_send"}
picked = []
for n in tree.body:
    if isinstance(n, ast.FunctionDef) and n.name in WANT:
        n.decorator_list = []
        picked.append(n)
assert {n.name for n in picked} == WANT, [n.name for n in picked]


class User:
    def __init__(self, uid, username=None):
        self.id = uid
        self.username = username
        self.first_name = username or str(uid)


class Member:
    def __init__(self, user, status="member"):
        self.user = user
        self.status = status


class Chat:
    def __init__(self, cid):
        self.id = cid
        self.type = "supergroup"


class Message:
    def __init__(self, reply_to=None):
        self.chat = Chat(-100500)
        self.from_user = User(1, "sorук")
        self.message_id = 500
        self.reply_to_message = type("R", (), {"message_id": reply_to})() if reply_to else None


class Bot:
    """Хто є в чаті. Кого тут немає — того й згадувати нема сенсу."""

    def __init__(self, present):
        self.present = present
        self.sent = []

    def get_chat_member(self, chat_id, user_id):
        if user_id not in self.present:
            raise Exception("user not found")
        return Member(User(user_id, self.present[user_id]))

    def send_message(self, chat_id, text, **kw):
        self.sent.append((text, kw.get("entities")))
        self.replies = getattr(self, "replies", []) + [kw.get("reply_to_message_id")]

    def delete_message(self, chat_id, mid):
        self.deleted = mid


class Log:
    def debug(self, *a, **kw):
        pass

    info = debug


CLAN = "AAA"
DB = {
    "players": {
        # надійні — є id, у чаті присутні
        "P1": {"name": "Перший", "in_clan": True, "clan_tag": CLAN,
               "telegram_user_id": 11, "tg": "@pershyi"},
        "P2": {"name": "Другий", "in_clan": True, "clan_tag": CLAN,
               "telegram_user_id": 12},                    # без @юзернейма зовсім
        # крихкий — id немає й у кеші його теж немає
        "P3": {"name": "Мовчун", "in_clan": True, "clan_tag": CLAN,
               "tg": "@movchun"},
        # крихкий, але id знайдеться в кеші
        "P4": {"name": "Кешований", "in_clan": True, "clan_tag": CLAN,
               "tg": "@keshovanyi"},
        # чужий клан і той, хто вийшов — не наша справа
        "P5": {"name": "Чужий", "in_clan": True, "clan_tag": "BBB",
               "telegram_user_id": 15, "tg": "@chuzhyi"},
        "P6": {"name": "Вийшов", "in_clan": False, "clan_tag": CLAN,
               "telegram_user_id": 16, "tg": "@vyishov"},
        # без жодної прив'язки — згадати нічим
        "P7": {"name": "Ніякий", "in_clan": True, "clan_tag": CLAN},
    },
    "users_cache": {"keshovanyi": 14},
}


def build(present):
    bot = Bot(present)
    ns = {
        "db": DB, "bot": bot, "logger": Log(),
        "tr": lambda lang, uk, en: uk,
        "get_clan_config_by_chat": lambda cid: {"tag": CLAN, "language": "uk"},
        "ALL_MEMBERS_CHUNK_SIZE": 5,
        "build_summon_text_with_mention_entities":
            lambda chunk, intro, outro="", emoji_index_start=0: (
                intro + " ".join("·" for _ in chunk) + outro,
                [u.id for u in chunk],
            ),
    }
    exec(compile(ast.Module(body=picked, type_ignores=[]), "<s>", "exec"), ns)
    return bot, ns["all_cmd"]


# --- 1. Змішаний склад: хтось через id, хтось текстом -----------------------
present = {11: "pershyi", 12: None, 14: "keshovanyi"}
bot, all_cmd = build(present)
all_cmd(Message())

by_id = [e for _t, e in bot.sent if e]
text_msgs = [t for t, e in bot.sent if not e]
assert by_id, f"нікого не згадали через id: {bot.sent}"
mentioned_ids = sorted(i for chunk in by_id for i in chunk)
assert mentioned_ids == [11, 12, 14], mentioned_ids

# Мовчун (id невідомий) мусить бути згаданий ТЕКСТОМ, а не зникнути.
assert len(text_msgs) == 1, f"текстової згадки немає: {bot.sent}"
assert "@movchun" in text_msgs[0], text_msgs[0]
# І саме він один: решту вже згадали надійніше, дублювати не треба.
assert "@pershyi" not in text_msgs[0] and "@keshovanyi" not in text_msgs[0], text_msgs[0]
# Чужий клан, той, хто вийшов, і зовсім непривʼязаний — ніде.
for stranger in ("@chuzhyi", "@vyishov", "Ніякий"):
    assert stranger not in text_msgs[0], stranger
assert 15 not in mentioned_ids and 16 not in mentioned_ids, mentioned_ids

# Собачка рівно одна, навіть якщо в базі вона вже була.
assert "@@" not in text_msgs[0], text_msgs[0]

# --- 2. Усіх знають за id — текстового блоку немає взагалі -------------------
DB["players"]["P3"]["telegram_user_id"] = 13
bot, all_cmd = build({11: "a", 12: None, 13: "c", 14: "d"})
all_cmd(Message())
assert all(e for _t, e in bot.sent), "зайве текстове повідомлення без потреби"
del DB["players"]["P3"]["telegram_user_id"]

# --- 3. Нікого не знають за id — але скликання все одно доходить -------------
# Раніше тут була відмова «нікого не вдалося згадати», хоч @юзернейми були.
for tag in ("P1", "P2", "P4"):
    DB["players"][tag].pop("telegram_user_id", None)
DB["users_cache"] = {}
bot, all_cmd = build({})
all_cmd(Message())
joined = " ".join(t for t, _e in bot.sent)
assert "@movchun" in joined and "@pershyi" in joined, joined
assert "не вдалося" not in joined, "відмовили, хоч було кого згадати текстом"

# --- 4. Є прив'язка, але людини немає в чаті — чесна відмова -----------------
# Єдиний шлях, що лишився: id відомий, @юзернейма немає, а в чаті людини вже
# нема. Згадати нічим — і про це треба сказати, а не мовчати.
DB["players"] = {
    "P1": {"name": "Пішов з чату", "in_clan": True, "clan_tag": CLAN,
           "telegram_user_id": 99},
}
DB["users_cache"] = {}
bot, all_cmd = build({})          # у чаті немає нікого
all_cmd(Message())
joined = " ".join(t for t, _e in bot.sent)
assert "не вдалося" in joined, joined

# --- 5. У складі взагалі нікого з прив'язкою — бот мовчить -------------------
# Це поведінка, яка була до нас: /all просто нічого не відповідає. Не чіпаю,
# але фіксую — щоб зміна не пройшла непоміченою.
DB["players"] = {"P1": {"name": "Без нічого", "in_clan": True, "clan_tag": CLAN}}
bot, all_cmd = build({})
all_cmd(Message())
assert bot.sent == [], f"поведінка змінилась — тепер щось відповідає: {bot.sent}"

# --- 6. Як у «Зазивали» (20.10.2026): відповіддю на оголошення, без «частина 1/N» ----------------------
DB["players"] = {f"Q{i}": {"name": f"g{i}", "in_clan": True, "clan_tag": CLAN, "telegram_user_id": 100 + i}
                 for i in range(12)}
DB["players"]["QX"] = {"name": "Мовчун", "in_clan": True, "clan_tag": CLAN, "tg": "@movchun"}
bot, all_cmd = build({100 + i: None for i in range(12)})
all_cmd(Message(reply_to=777))
texts = [t for t, _e in bot.sent]
assert len(texts) == 4 and all(r == 777 for r in bot.replies), (texts, bot.replies)   # 5 + 5 + 2 + текстовий
assert texts[0].startswith("sorук запустив скликання.") and "Скликання завершено." in texts[2], texts
assert "запустив" not in texts[1] and "завершено" not in texts[1] and "частина" not in "".join(texts), texts
assert "@movchun" in texts[3] and bot.deleted == 500, "команду прибрано"
print("скликання: без id згадують текстом, чужих не чіпають, порожнє — чесна відмова")
