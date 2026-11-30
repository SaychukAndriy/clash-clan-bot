"""
Rich-повідомлення Telegram (Bot API 10.1+, `sendRichMessage`) — спільна основа для приватних звітів (17.11.2026).

Rich HTML дає нативні таблиці (`<table bordered striped compact>`), заголовки, `<details>`, картинки окремим
блоком (`<img src="https://…">`), кнопки в тексті (`<tg-button>`), живий час (`<tg-time>`); до 32 768 символів
і 500 блоків. Довідка — docs/telegram-rich-tables.md.

pyTelegramBotAPI цих методів не знає, тож шлемо через `apihelper._make_request`: на ньому висять обгортка
переїзду чату (chat_migration) і записувач у тестах. Вкладені об'єкти — JSON-рядками (перевірено 17.11.2026:
тестове повідомлення власнику пройшло).

Telegram відмовив (старий клієнт, збій, обмеження) — шлемо запасний варіант звичайним повідомленням, щоб людина
отримала хоч щось. Вимкнути rich для всіх одразу — `db["rich_off"] = True` (без деплою).

Кастомні емодзі (`<tg-emoji>`) бот може слати лише коли власник має Telegram Premium — тут їх не вживаємо.
"""
import html
import json
import os

from .logging_config import module_logger

logger = module_logger(__name__)


def esc(v):
    return html.escape(str(v if v is not None else ""), quote=True)


def bar(value, top, width=8):
    """Смужка ▰▰▰▱▱ пропорційно до `top` — «графік» у клітинці таблиці."""
    try:
        k = 0 if not top else max(0, min(width, round(width * float(value) / float(top))))
    except (TypeError, ValueError):
        k = 0
    return "▰" * k + "▱" * (width - k)


def table(head, rows, caption=None, align=None, cls="bordered striped compact"):
    """
    `head` — заголовки (уже безпечні рядки), `rows` — списки клітинок (рядки HTML — екранує викликач),
    `align` — {номер колонки: "left|center|right"}.
    """
    align = align or {}
    out = [f"<table {cls}>"]
    if caption:
        out.append(f"<caption>{caption}</caption>")
    if head:
        out.append("<tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>")
    for r in rows:
        cells = []
        for i, c in enumerate(r):
            a = align.get(i)
            cells.append(f'<td align="{a}">{c}</td>' if a else f"<td>{c}</td>")
        out.append("<tr>" + "".join(cells) + "</tr>")
    out.append("</table>")
    return "".join(out)


SHARE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "share")


def share_png(png, prefix="r"):
    """
    Картинка для rich-повідомлення: rich бере медіа за адресою, тож кладемо PNG у cache/share (застосунок роздає
    /share/<токен>.png, чистить через 3 доби — Telegram на той час уже має свою копію). → адреса або None.
    """
    try:
        import secrets

        from .config_runtime import MINIAPP_URL

        if not MINIAPP_URL or not png:
            return None
        data = png.getvalue() if hasattr(png, "getvalue") else png
        os.makedirs(SHARE_DIR, exist_ok=True)
        token = f"{prefix}_" + secrets.token_urlsafe(12).replace("-", "_")
        with open(os.path.join(SHARE_DIR, token + ".png"), "wb") as f:
            f.write(data)
        return f"{MINIAPP_URL}/share/{token}.png"
    except Exception as e:  # noqa: BLE001 — без картинки повідомлення однаково повне
        logger.info("rich: картинка не збереглась: %s", e)
        return None


def enabled(db):
    return not (db or {}).get("rich_off")


def send(bot, chat_id, html_text, reply_markup=None, fallback=None, db=None, disable_notification=False,
         thread_id=None, reply_to=None):
    """
    Надіслати rich-повідомлення. `fallback` — функція без аргументів, що шле запасний варіант (і повертає
    Message); викликається, коли rich вимкнено чи Telegram відмовив. Повертає ("rich"|"fallback", результат).
    Помилку запасного варіанту віддаємо нагору — так само, як звичайний send_message (400/403 → недосяжний).
    """
    if enabled(db):
        from telebot import apihelper

        params = {"chat_id": chat_id, "rich_message": json.dumps({"html": html_text}, ensure_ascii=False)}
        if reply_markup is not None:
            params["reply_markup"] = reply_markup.to_json() if hasattr(reply_markup, "to_json") else \
                json.dumps(reply_markup, ensure_ascii=False)
        if disable_notification:
            params["disable_notification"] = True
        if thread_id:
            params["message_thread_id"] = int(thread_id)      # гілка форуму (напр. «Ротація» в чаті соруків)
        if reply_to:
            params["reply_parameters"] = json.dumps({"message_id": int(reply_to), "allow_sending_without_reply": True})
        try:
            return "rich", apihelper._make_request(bot.token, "sendRichMessage", method="post", params=params)
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "error_code", None)
            # Людина заблокувала бота / чату немає — запасний варіант теж не дійде: віддаємо як є.
            if code == 403:
                raise
            logger.warning("rich: %s не пройшло (%s) — шлю запасний варіант", chat_id, e)
    if fallback is None:
        return "fallback", None
    return "fallback", fallback()
