"""Картинка /del_analytics_curr лишається в чаті назавжди (02.10.2026, користувач).

Решта аналітики, як і доти, зникає за годину. Стережемо обидва боки: delay=None не запускає видалення,
а /del_analytics_curr передає саме None.
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from telebot import apihelper  # noqa: E402

calls = []


def fake(token, method_name, method="get", params=None, files=None):
    calls.append(method_name)
    if method_name == "sendPhoto":
        return {"message_id": 5, "date": 0, "chat": {"id": -1, "type": "supergroup"}}
    return True


apihelper._make_request = fake

from clan_bot import handlers_commands as hc  # noqa: E402

started = []
hc.threading = type("T", (), {"Thread": lambda *a, **k: type("X", (), {"start": lambda s: started.append(k)})()})
assert hc._send_chart_photo_pages(-1, [b"png"], "cap", None) and not started, "None — не видаляти"
assert hc._send_chart_photo_pages(-1, [b"png", b"png"], "cap", 3600) and len(started) == 2, started

src = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == "_del_analytics_curr_cmd_impl")
body = ast.get_source_segment(src, fn)
assert "_send_chart_photo_pages(message.chat.id, images, caption, None, lang, reply_markup=_kb)" in body
assert "ANALYTICS_MSG_DELAY" not in body
print("картинка /del_analytics_curr лишається: ok")
