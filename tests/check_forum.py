"""Відповіді в гілку форуму (clan_bot/forum.py), 26.09.2026.

Стережемо те, що в проді видно лише як «бот працює тільки в головній гілці»:
- гілку беремо з повідомлення й з натискання кнопки, але ЛИШЕ коли це справді тема форуму;
- дописуємо її в запит до Telegram сам — бо `send_message` у проєкті кличуть ~150 разів;
- НЕ дописуємо в чужий чат (приват, чат соруків) — там такого номера не існує;
- НЕ чіпаємо методи, які `message_thread_id` не приймають;
- після обробника гілка забувається: потоки в telebot перевикористовуються, і чужа гілка
  поїхала б у наступне оновлення.
"""
import json
import os
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({"clans": {}}, open(os.environ["DB_FILE"], "w"))

from clan_bot import forum  # noqa: E402

GROUP, TOPIC, OTHER = -1001, 42, -1002


class Chat:
    def __init__(self, cid):
        self.id = cid


class Msg:
    def __init__(self, cid, thread=None, topic=False):
        self.chat = Chat(cid)
        self.message_thread_id = thread
        self.is_topic_message = topic


class Call:
    def __init__(self, message):
        self.message = message


# --- звідки береться гілка ---------------------------------------------------------------
assert forum.thread_of(Msg(GROUP, TOPIC, True)) == (GROUP, TOPIC)
assert forum.thread_of(Msg(GROUP)) == (GROUP, None), "звичайна група — гілки немає"
assert forum.thread_of(Msg(GROUP, TOPIC)) == (GROUP, None), "без is_topic_message — не тема форуму"
assert forum.thread_of(Call(Msg(GROUP, TOPIC, True))) == (GROUP, TOPIC), "кнопка — теж гілка"
assert forum.thread_of(object()) == (None, None)

# --- дописування в параметри -------------------------------------------------------------
forum.remember(Msg(GROUP, TOPIC, True))
assert forum.params_with_thread("sendMessage", {"chat_id": GROUP})["message_thread_id"] == TOPIC
assert forum.params_with_thread("sendPhoto", {"chat_id": str(GROUP)})["message_thread_id"] == TOPIC, \
    "chat_id приходить і рядком"
assert "message_thread_id" not in forum.params_with_thread("sendMessage", {"chat_id": OTHER}), \
    "гілка чату клану не має поїхати в чат соруків"
assert "message_thread_id" not in forum.params_with_thread("editMessageText", {"chat_id": GROUP}), \
    "метод, який гілки не приймає"
own = forum.params_with_thread("sendMessage", {"chat_id": GROUP, "message_thread_id": 7})
assert own["message_thread_id"] == 7, "явно вказану гілку не перебиваємо"
assert forum.params_with_thread("sendMessage", None) is None

# Початкові параметри не міняємо на місці: той самий словник могли б надіслати ще раз.
src = {"chat_id": GROUP}
forum.params_with_thread("sendMessage", src)
assert "message_thread_id" not in src, "params змінено на місці"

forum.remember(Msg(GROUP))
assert "message_thread_id" not in forum.params_with_thread("sendMessage", {"chat_id": GROUP}), \
    "у групі без тем гілки немає"
forum.clear()
assert "message_thread_id" not in forum.params_with_thread("sendMessage", {"chat_id": GROUP})

# --- гілка не перетікає між оновленнями ---------------------------------------------------
# Потоки telebot перевикористовуються, тож після обробника значення мусить зникнути.
seen = []


class FakeBot:
    def _exec_task(self, task, *args, **kwargs):
        task(*args, **kwargs)


# Перевіряємо СПРАВЖНІЙ `install`, а не його переказ: власна копія обгортки в тесті ховала б
# помилку саме там, де вона й буває. Запит до Telegram підміняємо записувачем.
from telebot import apihelper  # noqa: E402

sent = []


def _fake_request(token, method_name, method="get", params=None, files=None):
    sent.append((method_name, params))
    return {"ok": True}


apihelper._make_request = _fake_request

fb = FakeBot()
forum.install(fb)
forum.install(fb)  # удруге — обгортки не мусять складатись одна на одну
fb._exec_task(lambda m: seen.append(forum.current()), Msg(GROUP, TOPIC, True))
assert seen == [(GROUP, TOPIC)], seen
assert forum.current() == (None, None), "після обробника гілка мусить забутись"
fb._exec_task(lambda m: seen.append(forum.current()), Msg(OTHER))
assert seen[-1] == (OTHER, None)

# І наскрізь: обробник у гілці → запит до Telegram уже з гілкою; у чужий чат — без неї.
fb._exec_task(lambda m: (apihelper._make_request("t", "sendMessage", params={"chat_id": GROUP, "text": "x"}),
                         apihelper._make_request("t", "sendMessage", params={"chat_id": OTHER, "text": "y"})),
              Msg(GROUP, TOPIC, True))
assert sent[-2] == ("sendMessage", {"chat_id": GROUP, "text": "x", "message_thread_id": TOPIC}), sent[-2]
assert sent[-1] == ("sendMessage", {"chat_id": OTHER, "text": "y"}), sent[-1]

# Сусідній потік (планувальник) власної гілки не має — розсилка йде в General, і це правильно.
forum.remember(Msg(GROUP, TOPIC, True))
other_thread = []
th = threading.Thread(target=lambda: other_thread.append(forum.current()))
th.start()
th.join()
assert other_thread == [(None, None)], other_thread
forum.clear()

# --- гілку закрили, поки людина тиснула кнопку ------------------------------------------------
# Доти повідомлення просто не доходило (400 TOPIC_CLOSED у лозі 26.09.2026), хоч без гілки воно
# спокійно лягло б у General. Повторюємо туди ж — доставити важливіше, ніж влучити в гілку.
assert forum._topic_gone(apihelper.ApiTelegramException("sendMessage", "", {"error_code": 400, "description": "Bad Request: TOPIC_CLOSED"}))
assert forum._topic_gone(apihelper.ApiTelegramException("sendMessage", "", {"error_code": 400, "description": "Bad Request: message thread not found"}))
assert not forum._topic_gone(apihelper.ApiTelegramException("sendMessage", "", {"error_code": 400, "description": "Bad Request: chat not found"}))

tries = []


def _closed_topic(token, method_name, method="get", params=None, files=None):
    tries.append(dict(params or {}))
    if (params or {}).get("message_thread_id"):
        raise apihelper.ApiTelegramException(method_name, "", {"error_code": 400, "description": "Bad Request: TOPIC_CLOSED"})
    return {"ok": True}


# Кладемо записувач НА МІСЦЕ обгортки (у нього немає позначки `_forum`), тож install обгорне його
# один раз — інакше обгортки склались би одна на одну й повтор пішов би двічі.
apihelper._make_request = _closed_topic
forum.install(fb)
fb._exec_task(lambda m: apihelper._make_request("t", "sendMessage", params={"chat_id": GROUP, "text": "z"}),
              Msg(GROUP, TOPIC, True))
assert len(tries) == 2, tries
assert tries[0].get("message_thread_id") == TOPIC and "message_thread_id" not in tries[1], tries

# --- гачки стоять там, де треба ------------------------------------------------------------
src_main = open(os.path.join(ROOT, "clan_bot", "__main__.py"), encoding="utf-8").read()
assert "install_forum(bot)" in src_main, "гачок не поставлено при старті"
src_forum = open(os.path.join(ROOT, "clan_bot", "forum.py"), encoding="utf-8").read()
assert "apihelper._make_request" in src_forum and "bot._exec_task" in src_forum
assert '_forum = True' in src_forum, "повторний install має бути безпечним"

# --- «відповідь» на службове «гілку створено» — не відповідь (28.09.2026) -----------------------
# /me сорука в гілці Clash UA показував акаунт автора гілки: Telegram кладе в reply_to_message корінь гілки.
class Root:
    def __init__(self, mid, created=True):
        self.message_id = mid
        self.forum_topic_created = object() if created else None
        self.from_user = "автор гілки"


m = Msg(GROUP, TOPIC, True)
m.reply_to_message = Root(TOPIC)
got = []
fb._exec_task(lambda x: got.append(x.reply_to_message), m)
assert got == [None], "корінь гілки прибрано ще до обробника"
m2 = Msg(GROUP, TOPIC, True)
m2.reply_to_message = Root(TOPIC + 55, created=False)
assert not forum.drop_topic_root_reply(m2) and m2.reply_to_message is not None, "справжня відповідь у гілці лишається"
m3 = Msg(GROUP)
m3.reply_to_message = Root(5, created=False)
assert not forum.drop_topic_root_reply(m3) and m3.reply_to_message is not None, "звичайна група — не чіпаємо"
m4 = Msg(GROUP, TOPIC, True)
m4.reply_to_message = Root(999)          # службове «гілку створено», навіть якщо номер інший
assert forum.drop_topic_root_reply(m4) and m4.reply_to_message is None

print("гілки форуму: гілка з оновлення, чужий чат і чужі методи не чіпаємо, між оновленнями не тече")
