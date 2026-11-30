"""Колір інлайн-кнопок (clan_bot/button_style.py), 27.09.2026.

Стережемо:
- колір справді доїжджає до Telegram (у JSON розмітки), а кнопка без кольору лишається як була;
- невідомий колір не потрапляє в запит — Telegram відхилив би все повідомлення;
- латка ставиться один раз, хоч скільки імпортів;
- ключові кнопки пофарбовані за домовленістю: зелена «так», червона «відв'язати/видалити», синя — головна дія.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import types  # noqa: E402

from clan_bot import button_style as bs  # noqa: E402

kb = types.InlineKeyboardMarkup()
kb.row(bs.styled(types.InlineKeyboardButton("✅ Так", callback_data="y"), bs.SUCCESS),
       types.InlineKeyboardButton("✖️ Скасувати", callback_data="n"))
kb.add(bs.styled(types.InlineKeyboardButton("x", callback_data="z"), "rainbow"))
row, extra = json.loads(kb.to_json())["inline_keyboard"]
assert row[0] == {"text": "✅ Так", "callback_data": "y", "style": "success"}, row[0]
assert "style" not in row[1], "без кольору — як доти"
assert "style" not in extra[0], "невідомий колір у запит не йде"
assert bs.styled(None, bs.DANGER) is None

before = types.InlineKeyboardButton.to_dict
bs._install()
assert types.InlineKeyboardButton.to_dict is before, "латка вдруге не накладається"

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
lb = src("clan_bot/link_reply_bot.py")
assert '"sl_yes", SUCCESS' in lb and 'f"lk_ok_{pid}", SUCCESS' in lb, "«Так, це я» і «Прив'язати» — зелені"
assert 'f"lk_ul_{pid}_ALL", DANGER' in lb, "відв'язати — червона"
assert 'callback_data=prefix + "ok"), SUCCESS' in src("clan_bot/connect_wizard.py"), "«Так, підключити» — зелена"
assert '"🎮 That\'s me — link my account"), url=invite), PRIMARY' in src("clan_bot/connect_group.py")
dm = src("clan_bot/dm_reminders.py")
assert "url=deep_link,\n        ), PRIMARY" in dm, "«Це я» в запрошенні — синя"
assert 'None if part["enabled"] else SUCCESS' in dm, "«Увімкнути» — зелена, «Вимкнути» — без кольору"
hc = src("clan_bot/handlers_commands.py")
assert 'callback_data="cw_remind_send",\n        ), PRIMARY' in hc
assert 'owner_clan_del_{tag}"), DANGER' in hc
# Синя — одна на екран. На екрані сорука з кланом нею вже є застосунок.
assert "None if mine else PRIMARY" in src("clan_bot/start_menu.py")

print("колір кнопок: ok")
