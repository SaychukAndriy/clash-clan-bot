"""Приймальня (clan_bot/reception.py), 17.09.2026.

Стережемо:
- основний чат приймальнею не вважається (так підключались клани до 17.09);
- приймальню шукаємо по кланах, старий глобальний чат — запасний варіант;
- стандартне привітання — з назвою клану, без PROSTIR; обидві мови;
- /set_reception_text off повертає стандартне;
- у коді бота: нова приймальня за замовчуванням порожня, PROSTIR — лише нашому альянсу.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# Тимчасова база ДО імпорту бота: частина перевірок нижче чіпає templates_db.
import json as _json  # noqa: E402
import tempfile as _tf  # noqa: E402

_w = _tf.mkdtemp()
os.environ["DB_FILE"] = os.path.join(_w, "db.json")
_json.dump({"clans": {}}, open(os.environ["DB_FILE"], "w"))

from clan_bot import reception as r  # noqa: E402

assert r.reception_chat({"main_chat_id": -1, "reception_chat_id": -1}) is None
assert r.reception_chat({"main_chat_id": -1, "reception_chat_id": None}) is None
assert r.reception_chat({"main_chat_id": -1}) is None
assert r.reception_chat({"main_chat_id": -1, "reception_chat_id": -5}) == -5

db = {"clans": {"AAA": {"main_chat_id": -1, "reception_chat_id": -1},
                "BBB": {"main_chat_id": -2, "reception_chat_id": -7}}}
assert r.clan_for_chat(db, -1) is None, "основний чат — не приймальня"
assert r.clan_for_chat(db, -7) == "BBB"
assert r.clan_for_chat(db, -99, -99, "PROS") == "PROS"
assert r.clan_for_chat(db, -98, -99, "PROS") is None

uk = r.basic_welcome("Omega <1>", "#c8rqru", "Петро", "uk")
en = r.basic_welcome("Omega", "C8RQRU", "Pete", "en")
assert "Вітаємо в приймальні клану" in uk and "Omega &lt;1&gt;" in uk and "royaleapi.com/clan/C8RQRU" in uk
assert "Петро" in uk and "PROSTIR" not in uk and "Welcome" in en and "PROSTIR" not in en
for bad in "ыэъё":
    assert bad not in uk

assert r.fill_custom("Привіт, {name}!", "Оля") == "Привіт, Оля!"
assert r.is_reset("off") and r.is_reset(" Скинути ") and not r.is_reset("Привіт")
db["reception_texts_by_chat"] = {"-7": "  Привіт  "}
assert r.custom_text(db, -7) == "Привіт" and r.custom_text(db, -8) == ""

a = r.assigned_text({"name": "Omega"}, "uk", "ЗРАЗОК")
assert "Omega" in a and "ЗРАЗОК" in a and "{name}" in a and "/set_reception_text off" in a
assert "{name}" in r.assigned_text({"name": "Omega"}, "en", "X")

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
cc = src("clan_bot/connect_clan.py")
assert '"reception_chat_id": existing.get("reception_chat_id"),' in cc, "нова приймальня — порожня"
hm = src("clan_bot/handlers_messages.py")
assert "reception_welcome_for_clan(_reception_clan_for_chat(message.chat.id), nick)" in hm
assert "reception_mod.reception_chat(conf_exists)" in hm, "#тег в основному чаті не чіпаємо"
assert "aid == DEFAULT_ALLIANCE_ID" in hm

# --- налаштування з застосунку (картка «🚪 Приймальня») ---
assert r.clean_req({"cl": "1500", "trophies": "", "war_wins": 0}) == {"cl": 1500}
for bad in ({"cl": "x"}, {"cl": -1}, {"trophies": 999999}, "cl=1"):
    try:
        r.clean_req(bad)
        raise AssertionError(bad)
    except ValueError:
        pass
assert r.clean_text("  привіт  ") == "привіт" and r.clean_text(None) == ""
try:
    r.clean_text("x" * (r.TEXT_MAX + 1))
    raise AssertionError("довгий текст")
except ValueError:
    pass
assert r.evaluate({}, 1, 2, 3) == (None, "")
ok, line = r.evaluate({"cl": 1500, "trophies": 7000}, 1600, 7200, 10)
assert ok is True and "Підходить" in line
ok, line = r.evaluate({"cl": 1500, "trophies": 7000}, 1200, 7200, 10)
assert ok is False and "CL 1200 з 1500" in line and "кубки" not in line, line
# «Перемоги в КВ» прибрано 26.09.2026: поле в наявних записах мусить просто ігноруватись,
# а не лишатись вимогою, яку більше ніде не видно.
assert r.clean_req({"cl": 1500, "war_wins": 50}) == {"cl": 1500}, "прибране поле не зберігаємо"
ok, line = r.evaluate({"cl": 1000, "war_wins": 50}, 1200, 7200, 0)
assert ok is True, line
ok, line = r.evaluate({"cl": 1500, "trophies": 7000}, 0, None, None, "en")
assert ok is True and "CL ?" in line and "trophies ?" in line, "невідоме — не вада заявника"
db2 = {"clans": {"Q": {"main_chat_id": -10}}, "bot_instances": {"-10": "Q"},
       "chat_admins": {"-10": {"owner": [7], "super": [8, 7], "admin": [9]}}}
m = r.staff_mentions(db2, db2["clans"]["Q"])
assert "id=7" in m and "id=8" in m and "id=9" not in m and m.count("tg://") == 2, m
assert r.plain("<b>Привіт</b> &amp; <a href='x'>тег</a>") == "Привіт & тег"

from clan_bot import clan_api as _capi  # noqa: E402

for k, v in {"reception_greet": True, "reception_tag_reply": True, "reception_ping_staff": False}.items():
    assert _capi.SETTINGS_BOOL_DEFAULTS[k] is v

from clan_bot import miniapp_queue as mq  # noqa: E402
from clan_bot.templates_db import db as qdb  # noqa: E402

qdb.clear()
qdb.update({"clans": {"Q": {"main_chat_id": -10, "reception_chat_id": -11}, "N": {"main_chat_id": -20}}})
assert mq._apply_settings_set({"clan_tag": "Q", "field": "reception_req", "value": {"cl": 1400}})[0]
assert qdb["clans"]["Q"]["reception_req"] == {"cl": 1400}
assert not mq._apply_settings_set({"clan_tag": "Q", "field": "reception_req", "value": {"cl": "abc"}})[0]
assert mq._apply_settings_set({"clan_tag": "Q", "field": "reception_text", "value": " Привіт, {name}! "})[0]
assert qdb["reception_texts_by_chat"]["-11"] == "Привіт, {name}!"
assert mq._apply_settings_set({"clan_tag": "Q", "field": "reception_text", "value": ""})[0]
assert "-11" not in qdb["reception_texts_by_chat"]
assert not mq._apply_settings_set({"clan_tag": "N", "field": "reception_text", "value": "x"})[0], "без приймальні"
assert mq._apply_settings_set({"clan_tag": "Q", "field": "reception_ping_staff", "value": True})[0]

app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '"reception": _reception_settings(tag, conf)' in app and 'field == "reception_req"' in app
hm2 = src("clan_bot/handlers_messages.py")
assert 'setting_enabled(conf_exists, "reception_tag_reply")' in hm2 and '"reception_greet"' in hm2
assert "reception_mod.evaluate(" in hm2 and 'setting_enabled(conf_exists, "reception_ping_staff")' in hm2
ui = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "function receptionCard(d)" in ui and "screen.appendChild(receptionCard(d))" in ui
assert ".textContent = src.split('{name}')" in ui, "попередній перегляд — лише текстом, без innerHTML"
# Тег заявника (21.10.2026): «🏆 #7 Clash_UA» і посилання на клан — не гравець; тег клану бота — теж ні
from clan_bot.reception import applicant_tag  # noqa: E402
assert applicant_tag('оформляємо 🇺🇦 #7 Clash_UA · 50/50 https://royaleapi.com/clan/LQCVJ899', ['LQCVJ899']) is None
assert applicant_tag('мій тег #2pvygp8r2, дякую') == '2PVYGP8R2'
assert applicant_tag('#LQCVJ899', ['#LQCVJ899']) is None and applicant_tag('royaleapi.com/clan/QYQRG220 #QYQRG220') is None
assert applicant_tag('https://royaleapi.com/player/2PVYGP8R2') is None, 'без # — не заявка, як і доти'
_hm = open(os.path.join(ROOT, 'clan_bot', 'handlers_messages.py'), encoding='utf-8').read()
assert 'reception_mod.applicant_tag(text' in _hm and 'без «CL — ?»' in _hm
print("reception: ok")
