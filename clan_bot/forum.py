"""
Відповідати в ТУ САМУ гілку форуму, з якої прийшла команда (26.09.2026).

Група з увімкненими темами («гілками») ділиться на окремі стрічки, і кожне повідомлення в ній
несе `message_thread_id`. Без нього Telegram кладе відповідь у General — тому бот, якого кличуть
у гілці «КВ», відповідав у зовсім іншому місці, і виглядало це як «бот працює лише в головній».

Чому це зроблено ОДНИМ гачком, а не аргументом у кожному виклику: `bot.send_message` у проєкті
кличуть близько півтори сотні разів, і новий обробник неминуче забув би передати гілку — а видно
це було б не в тесті, а в чужому клані.

Два місця, обидва вже перевірені в цьому проєкті:

1. `bot._exec_task` — ЄДИНА точка, через яку telebot віддає роботу потокам (на ній тримається
   `slow_watch`). Обгортка виконується вже в потоці обробника, тож гілку можна покласти в
   `threading.local()` — і вона не перетнеться з іншим оновленням, яке обробляє сусідній потік.
2. `apihelper._make_request` — через нього йдуть УСІ запити до Telegram (на ньому тримається
   `chat_migration`). Тут гілка й дописується в параметри.

Три запобіжники, кожен від конкретної помилки:

- гілку беремо лише коли `is_topic_message` — інакше в звичайній групі ми дописали б id, якого
  там не буває, і Telegram відмовив би у ВСІХ відповідях;
- дописуємо лише якщо `chat_id` збігається з чатом, звідки прийшло оновлення, — щоб гілка з чату
  клану не поїхала в чат соруків або в приват, де такого номера немає;
- нічого не дописуємо, якщо викликач уже вказав гілку сам.

Розсилки з планувальника йдуть у власних потоках, де локальної гілки немає, — вони, як і доти,
потрапляють у General. Це правильно: щоденний список не належить чиїйсь гілці.
"""
import threading

from .logging_config import module_logger

logger = module_logger(__name__)

_local = threading.local()
# Лише ті методи, де Telegram узагалі знає про `message_thread_id`. Список закритий навмисно:
# дописати параметр у метод, який його не приймає, означає зламати виклик цілком.
SEND_METHODS = {
    "sendMessage", "sendPhoto", "sendDocument", "sendAnimation", "sendVideo", "sendAudio",
    "sendVoice", "sendVideoNote", "sendMediaGroup", "sendSticker", "sendPoll", "sendDice",
    "sendLocation", "sendContact", "sendVenue", "sendChatAction", "copyMessage", "forwardMessage",
}


def thread_of(obj):
    """(чат, гілка) з повідомлення або натискання кнопки. (None, None) — гілки немає."""
    message = getattr(obj, "message", None) or obj
    chat = getattr(message, "chat", None)
    chat_id = getattr(chat, "id", None)
    if chat_id is None:
        return None, None
    # `message_thread_id` буває й у відповіді у звичайній групі; гілкою форуму його робить саме
    # `is_topic_message`. General гілки не має взагалі — там id порожній, і це теж правильний стан.
    if not getattr(message, "is_topic_message", False):
        return chat_id, None
    return chat_id, getattr(message, "message_thread_id", None)


def remember(obj):
    _local.chat, _local.thread = thread_of(obj)


def drop_topic_root_reply(obj):
    """
    У гілці форуму Telegram робить КОЖНЕ повідомлення «відповіддю» на службове «гілку створено», чий
    автор — той, хто гілку створив. Бот читав це як справжню відповідь: сорук писав `/me` у гілці
    Clash UA — і бачив акаунт Перчика, автора гілки (28.09.2026); так само `/link` у відповідь
    прив'язав би тег до автора гілки. Тут таку «відповідь» прибираємо ще до обробників.
    Справжня відповідь у гілці має інший номер, ніж сама гілка, — її не чіпаємо.
    """
    msg = obj if hasattr(obj, "chat") and hasattr(obj, "reply_to_message") else None
    if msg is None or not getattr(msg, "is_topic_message", False):
        return False
    reply = getattr(msg, "reply_to_message", None)
    if reply is None:
        return False
    if getattr(reply, "forum_topic_created", None) or getattr(reply, "message_id", None) == getattr(
            msg, "message_thread_id", None):
        msg.reply_to_message = None
        return True
    return False


def clear():
    _local.chat = None
    _local.thread = None


def current():
    return getattr(_local, "chat", None), getattr(_local, "thread", None)


def params_with_thread(method_name, params):
    """Параметри запиту з дописаною гілкою — або ті самі, якщо дописувати нічого."""
    if method_name not in SEND_METHODS or not params:
        return params
    chat, thread = current()
    if not thread or params.get("message_thread_id") is not None:
        return params
    if params.get("chat_id") is None or str(params.get("chat_id")) != str(chat):
        return params
    out = dict(params)
    out["message_thread_id"] = thread
    return out


# Відповіді Telegram, які означають «цієї гілки більше немає або в неї не можна писати».
TOPIC_GONE = ("topic_closed", "topic_deleted", "message thread not found", "topic_id_invalid")


def _reason(err):
    return str(getattr(err, "description", None) or err)


def _topic_gone(err):
    text = _reason(err).lower()
    return any(marker in text for marker in TOPIC_GONE)


def install(bot):
    """Обидва гачки. Повторний виклик нічого не робить — інакше обгортки склались би одна на одну."""
    from telebot import apihelper

    if not getattr(bot._exec_task, "_forum", False):
        original_exec = bot._exec_task

        def exec_task(task, *args, **kwargs):
            def wrapper(*a, **kw):
                remember(a[0]) if a else clear()
                if a:
                    drop_topic_root_reply(a[0])
                try:
                    return task(*a, **kw)
                finally:
                    clear()

            wrapper.__name__ = getattr(task, "__name__", "handler")
            return original_exec(wrapper, *args, **kwargs)

        exec_task._forum = True
        bot._exec_task = exec_task

    if not getattr(apihelper._make_request, "_forum", False):
        original_request = apihelper._make_request

        def _make_request(token, method_name, method="get", params=None, files=None):
            patched = params_with_thread(method_name, params)
            try:
                return original_request(token, method_name, method=method, params=patched, files=files)
            except apihelper.ApiTelegramException as e:
                # Гілку могли закрити або видалити, поки людина тиснула кнопку. Доти таке
                # повідомлення просто не доходило (400 TOPIC_CLOSED у лозі 26.09.2026) — а раніше,
                # без гілки, воно спокійно лягало в General. Тож повторюємо туди ж.
                if patched is params or not _topic_gone(e):
                    raise
                logger.info("forum: гілка %s недоступна (%s) — шлемо в General",
                            patched.get("message_thread_id"), _reason(e))
                return original_request(token, method_name, method=method, params=params, files=files)

        _make_request._forum = True
        apihelper._make_request = _make_request
    logger.info("forum: відповіді йдуть у гілку, з якої прийшла команда")
    return bot
