"""
Колір інлайн-кнопок (Bot API: поле `style` у InlineKeyboardButton, 27.09.2026).

Telegram дає три кольори — `success` (зелений), `danger` (червоний), `primary` (синій) — будь-якому
ботові, Premium не потрібен. Бібліотека (pyTelegramBotAPI 4.29.1) цього поля ще не знає: конструктор
ковтає зайві аргументи, а `to_dict` їх не віддає. Тому тут одна латка на `to_dict` — при імпорті
модуля, повторний імпорт нічого не робить — і `styled()`, яким кнопку фарбують.

Домовленість, щоб колір щось означав, а не прикрашав:
- зелений — «так» на рішенні, яке людина щойно звірила («✅ Так, це я», «✅ Так, підключити»,
  «✅ Прив'язати», «🔔 Увімкнути»);
- червоний — дія, яка щось забирає («Відв'язати», «Видалити клан», «Відхилити»);
- синій — ОДНА головна дія екрана («🎮 Це я», «🔌 Підключити клан», «⚔️ Нагадати про колоди КВ»).
«Скасувати» лишається без кольору: це вихід, а не рішення.

Старі клієнти Telegram поле просто ігнорують — кнопка буде звичайною.
"""
from telebot import types

SUCCESS = "success"
DANGER = "danger"
PRIMARY = "primary"
STYLES = (SUCCESS, DANGER, PRIMARY)


def styled(button, style):
    """Та сама кнопка з кольором. Невідомий колір — кнопка лишається як була."""
    if button is not None and style in STYLES:
        button.style = style
    return button


def _install():
    cls = types.InlineKeyboardButton
    if getattr(cls.to_dict, "_styled", False):
        return
    plain = cls.to_dict

    def to_dict(self):
        out = plain(self)
        style = getattr(self, "style", None)
        if style in STYLES:
            out["style"] = style
        return out

    to_dict._styled = True
    cls.to_dict = to_dict


_install()
