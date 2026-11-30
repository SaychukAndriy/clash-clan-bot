"""@юзернейм Telegram — це підпис, а не ключ. Ключ — id акаунта.

(Не плутати з ігровим імʼям гравця: тут ідеться саме про @username у Telegram.)

Прив'язка гравця до Telegram тримається на `telegram_user_id`: він не міняється
ніколи. `@username` міняється будь-коли, і звільнений нік Telegram віддає
комусь іншому — тому будувати на ньому доступ не можна в принципі.

Перевірено дослідом на бойовому боті:

- `getChat(<id>)` віддає ПОТОЧНИЙ нік — тобто, маючи id, ми завжди знайдемо
  людину заново (спрацювало для 137 із 193 прив'язаних);
- `getChat("@нік")` — «chat not found». Bot API не вміє шукати людину за ніком.
  Отже, прив'язка, у якої є ЛИШЕ нік, після зміни ніка втрачається назавжди.

Доти нік не оновлював ніхто: бекфіл дописує id, коли нік збігся, а сам нік не
переписує жодне місце. Людина міняла нік — і в базі назавжди лишався старий:
`/all` тегає порожнечу, сорук шукає людину в списку й не знаходить.

Тут стережемо саме межі цього оновлення — бо найлегша помилка в ньому не
«не оновив», а «оновив не тому».
"""
import ast
import io
import sys

src = io.open("clan_bot/handlers_messages.py", encoding="utf-8").read()
tree = ast.parse(src)
picked = [n for n in tree.body
          if isinstance(n, ast.FunctionDef)
          and n.name in ("refresh_player_username", "notify_username_changes")]
assert len(picked) == 2, [getattr(n, "name", n) for n in picked]


class User:
    def __init__(self, uid, username):
        self.id = uid
        self.username = username


class Msg:
    def __init__(self, uid, username):
        self.from_user = User(uid, username)


class Log:
    def debug(self, *a, **kw):
        pass


class Bot:
    def __init__(self):
        self.sent = []

    def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))


ME, OTHER = 111, 222

DB = {
    "clans": {
        "AAA": {"tag": "AAA", "name": "Перший", "log_chat_id": -100777},
        "BBB": {"tag": "BBB", "name": "Другий"},          # лог-чату немає
    },
    "players": {
        "P1": {"name": "Петро", "clan_tag": "AAA", "in_clan": True,
               "telegram_user_id": ME, "tg": "@staryi"},
        "P2": {"name": "Друга гра Петра", "clan_tag": "BBB", "in_clan": True,
               "telegram_user_id": ME, "tg": "@staryi"},
        "P3": {"name": "Чужий", "clan_tag": "AAA", "in_clan": True,
               "telegram_user_id": OTHER, "tg": "@chuzhyi"},
        "P4": {"name": "Тезка без id", "clan_tag": "AAA", "in_clan": True,
               "tg": "@staryi"},                           # лише нік, без id
        "P5": {"name": "Вийшов", "clan_tag": "AAA", "in_clan": False,
               "telegram_user_id": ME, "tg": "@staryi"},
    },
}

bot = Bot()
ns = {"db": DB, "html": __import__("html"), "logger": Log(), "bot": bot,
      "normalize_tag": lambda t: str(t or "").replace("#", "").upper()}
exec(compile(ast.Module(body=picked, type_ignores=[]), "<u>", "exec"), ns)
refresh = ns["refresh_player_username"]
notify = ns["notify_username_changes"]

# --- 1. Нік не мінявся — тиша ------------------------------------------------
assert refresh(Msg(ME, "staryi")) == []
assert refresh(Msg(ME, "@staryi")) == [], "собачка на початку не має вважатись зміною"
assert refresh(Msg(ME, "StArYi")) == [], "регістр ніка не має вважатись зміною"

# --- 2. Нік змінився — оновлюємо ВСІ ігрові акаунти цієї людини --------------
# Один Telegram на кілька акаунтів — звичайна річ (на бойовій базі таких 10).
changes = refresh(Msg(ME, "novyi"))
assert {c[1] for c in changes} == {"Петро", "Друга гра Петра"}, changes
assert DB["players"]["P1"]["tg"] == "@novyi"
assert DB["players"]["P2"]["tg"] == "@novyi"

# І НЕ чіпаємо нікого чужого: ні іншу людину, ні тезку без id, ні того, хто
# вийшов зі складу. Саме тут найлегше зіпсувати чужий запис.
assert DB["players"]["P3"]["tg"] == "@chuzhyi", "переписали нік іншій людині"
assert DB["players"]["P4"]["tg"] == "@staryi", "переписали за збігом ніка, а не за id"
assert DB["players"]["P5"]["tg"] == "@staryi", "чіпаємо тих, кого вже немає в клані"

# --- 3. Нік прибрали зовсім --------------------------------------------------
changes = refresh(Msg(ME, None))
assert len(changes) == 2, changes
assert DB["players"]["P1"]["tg"] is None
assert all(c[3] == "" for c in changes), changes

# --- 4. Повідомлення без користувача нічого не ламає -------------------------
class Empty:
    from_user = None


assert refresh(Empty()) == []

# --- 5. Сповіщення йде В ЛОГ-ЧАТ КЛАНУ, і лише туди, де він є ----------------
bot.sent.clear()
notify([("AAA", "Петро", "staryi", "novyi"), ("BBB", "Друга гра", "staryi", "novyi")])
assert len(bot.sent) == 1, f"мало піти лише в клан із лог-чатом: {bot.sent}"
chat_id, text = bot.sent[0]
assert chat_id == -100777
assert "Петро" in text and "@staryi" in text and "@novyi" in text
# Головне в тексті — що НІЧОГО не зламалось. Інакше сорук кинеться лагодити.
assert "id" in text.lower(), text

# Кілька гравців одного клану — одним повідомленням, а не трьома.
bot.sent.clear()
notify([("AAA", "Один", "a", "b"), ("AAA", "Два", "c", "d"), ("AAA", "Три", "e", "f")])
assert len(bot.sent) == 1, bot.sent
assert bot.sent[0][1].count("•") == 3

# Прибраний нік описуємо інакше — це вже проблема, тегати нічим.
bot.sent.clear()
notify([("AAA", "Петро", "staryi", "")])
assert "тегати нічим" in bot.sent[0][1], bot.sent[0][1]

# Хто це в Telegram — клікабельне ім'я акаунта: без @ сорук інакше не знайде людину.
bot.sent.clear()
notify([("AAA", "Koroll", "Koroll", "", (8300000006, "Я ПРЕЖНИЙ"))])
assert "tg://user?id=8300000006" in bot.sent[0][1] and "Я ПРЕЖНИЙ" in bot.sent[0][1], bot.sent[0][1]
assert refresh(Msg(ME, "x1"))[0][4][0] == ME

# Порожній список — жодного повідомлення.
bot.sent.clear()
notify([])
assert not bot.sent

# --- 6. Розмітка в ніку не ламає HTML ----------------------------------------
bot.sent.clear()
notify([("AAA", "<b>Хакер</b>", "a<b", "b>c")])
assert "<b>Хакер</b>" not in bot.sent[0][1], "ім'я гравця не екрановане"
assert "&lt;b&gt;" in bot.sent[0][1]

print("@юзернейм: оновлюється за id, чужого не чіпає, сповіщення йде в лог-чат клану")
