"""
Скільки насправді тривала команда — і скільки вона просто чекала черги.

Поки цього не було, «бот підвисає» доводилось діагностувати здогадами. А два
числа тут означають РІЗНІ хвороби, і лікуються вони по-різному:

- **робота** довга — винен сам обробник: малювання картинки, запит до API гри,
  запис бази;
- **чекав черги** довго — обробник ні до чого, просто всі робочі потоки бота
  зайняті чимось іншим. Саме так виглядає, коли одна важка команда займає
  половину бота, а решта людей стоять і думають, що бот помер.

Пишемо лише те, що вийшло за межу, — інакше це був би не лог, а шум, у якому
знову нічого не видно (на цьому вже обпеклись із меню в звичайних групах).
"""

import logging
import time

logger = logging.getLogger("cr_clan_helper")

# Межі підібрані так, щоб у звичайний день у лозі не було нічого. Секунда з
# чвертю — це вже помітно людині; півсекунди очікування означає, що потоки
# закінчились, і це варто знати, навіть коли сама команда швидка.
SLOW_WORK_SEC = 1.25
SLOW_WAIT_SEC = 0.5


def _label(args):
    """Що це було — командою чи кнопкою. Без тексту в лозі число ні про що."""
    for a in args:
        text = getattr(a, "text", None)
        if isinstance(text, str) and text.startswith("/"):
            return text.split()[0].split("@")[0]
        data = getattr(a, "data", None)
        if isinstance(data, str) and data:
            return "кнопка " + data.split(":")[0][:24]
        if isinstance(text, str) and text:
            return "текст"
    return "оновлення"


def install(bot):
    """
    Обгортає диспетчер бота лічильником часу.

    Чіпляємось саме до `_exec_task`, бо це єдина точка, через яку telebot
    віддає роботу потокам: тут ще видно момент постановки в чергу, а в самому
    обробнику його вже не дізнатись.
    """
    original = bot._exec_task

    def timed(task, *args, **kwargs):
        queued_at = time.monotonic()

        def wrapper(*a, **kw):
            waited = time.monotonic() - queued_at
            started = time.monotonic()
            try:
                return task(*a, **kw)
            finally:
                worked = time.monotonic() - started
                if worked >= SLOW_WORK_SEC or waited >= SLOW_WAIT_SEC:
                    logger.info(
                        "повільно: %s — робота %.1f с, чекав черги %.1f с",
                        _label(a), worked, waited,
                    )

        wrapper.__name__ = getattr(task, "__name__", "handler")
        return original(wrapper, *args, **kwargs)

    bot._exec_task = timed
    return bot
