"""Очки за місце в захисті корабля.

Таблиця зашита в код, бо офіційний API про захист не віддає НІЧОГО: в учасника
гонки є лише tag, name, fame, repairPoints, boatAttacks, decksUsed,
decksUsedToday — і `boatAttacks` це напад, а не захист (перевірено запитом
07.09.2026). Числа взяті зі слів користувача того ж дня.

Зашите число застаріває мовчки, тому тут стережемо не «чи правильні очки» —
цього перевірка знати не може, — а те, що таблиця не зіпсувалась при правках:
її структуру, зв'язок із довжиною списку й формат рядка.

Функції беремо СПРАВЖНІ, вирізані з файла: `handlers_commands` тягне за собою
весь бот, локально його не імпортувати.
"""
import ast
import io

calls = {"api": 0}


def _fake_resolver(tag, member_dict=None, p_db=None):
    """Замість походу в API: рахуємо, скільки разів його б смикнули."""
    calls["api"] += 1
    return 1111


ns = {
    "escape_player_name_html": lambda s: s,
    "tr": lambda lang, uk, en: en if lang == "en" else uk,
    "resolve_player_level_for_analytics": _fake_resolver,
}
tree = ast.parse(io.open("clan_bot/handlers_commands.py", encoding="utf-8").read())
WANT_FN = {"defense_slot_points", "_defense_player_line", "_defense_mastery"}
WANT_VAR = {"DEFENSE_SLOT_POINTS", "DEFENSE_TOP_N"}
nodes = [n for n in tree.body
         if (isinstance(n, ast.FunctionDef) and n.name in WANT_FN)
         or (isinstance(n, ast.Assign)
             and any(getattr(t, "id", "") in WANT_VAR for t in n.targets))]
assert len(nodes) == len(WANT_FN) + len(WANT_VAR), [getattr(n, "name", n) for n in nodes]
exec(compile(ast.Module(nodes, []), "clan_bot/handlers_commands.py", "exec"), ns)

TABLE = ns["DEFENSE_SLOT_POINTS"]
points = ns["defense_slot_points"]
line = ns["_defense_player_line"]

# --- структура таблиці ------------------------------------------------------
assert TABLE == (59, 53, 47, 43, 41, 37, 31, 29, 23, 19, 17, 13, 11, 7, 5), TABLE

# Числа не випадкові: п'ятнадцять простих підряд від 59 до 5. Саме через це їх
# і можна перевірити, не заглядаючи в гру.
def is_prime(n):
    return n > 1 and all(n % d for d in range(2, int(n ** 0.5) + 1))


assert all(is_prime(x) for x in TABLE), [x for x in TABLE if not is_prime(x)]
assert list(TABLE) == sorted(TABLE, reverse=True), "порядок мусить спадати"
assert len(set(TABLE)) == len(TABLE), "однакових очок за різні місця не буває"
# Рівно ті прості, що між 5 і 59 включно, — жодного пропущеного й жодного зайвого.
assert list(TABLE) == sorted((n for n in range(5, 60) if is_prime(n)), reverse=True)

# --- скільки людей кличемо -------------------------------------------------
# Довжина списку виводиться з таблиці. Розійдуться — останні в списку дістануть
# місце без очок або очки без місця.
assert ns["DEFENSE_TOP_N"] == len(TABLE) == 15, ns["DEFENSE_TOP_N"]

# --- межі -------------------------------------------------------------------
assert points(1) == 59 and points(15) == 5
# Поза таблицею — нуль, а не здогадка й не падіння.
assert points(0) == 0 and points(16) == 0 and points(-3) == 0

# --- сам рядок --------------------------------------------------------------
P = {"name": "FeRuM", "mastery": 2127, "tg_handle": "@Gravelino"}
assert line(1, P) == "1. (59) FeRuM — lvl 2127 — @Gravelino", line(1, P)
assert line(9, P) == "9. (23) FeRuM — lvl 2127 — @Gravelino", line(9, P)
# Той самий рядок іде і в повний список, і в тег обраних — сорук тикає «9» у
# меню й мусить побачити ту саму дев'ятку з тими самими очками.
assert line(9, P) == line(9, dict(P)), "рядок мусить залежати лише від входу"

# Без прив'язки @юзернейма хвіст не має лишати висячого тире.
NO_TG = {"name": "FeRuM", "mastery": 2127}
assert line(2, NO_TG) == "2. (53) FeRuM — lvl 2127", line(2, NO_TG)

# Поза таблицею дужок немає взагалі — краще без числа, ніж із вигаданим нулем.
assert line(16, P) == "16. FeRuM — lvl 2127 — @Gravelino", line(16, P)

# --- мастерство береться з бази, а не з API ---------------------------------
# Це і був корінь повільності: на клані виходило 44 запити players/{tag} і
# 7.9 секунди. Заміряно, що збережене в базі число збігається з грою точно.
mastery = ns["_defense_mastery"]
assert mastery("AAA", {}, {"collection_level": 2275}) == 2275
assert calls["api"] == 0, "по API пішли, хоча число лежало в базі"

# Немає в базі — тоді питаємо, як і раніше: краще повільно, ніж без числа.
assert mastery("BBB", {}, {}) == 1111
assert mastery("CCC", {}, None) == 1111
assert mastery("DDD", {}, {"collection_level": 0}) == 1111
assert calls["api"] == 3, calls["api"]

# --- 18.09.2026: нік — згадка Telegram, без «@нік» у кінці; тег — тими самими рядками ----------
LP = dict(P, uid=555)
assert line(1, LP) == "1. (59) FeRuM — lvl 2127 — @Gravelino", "без link — як доти"
assert line(1, LP, link=True) == '1. (59) <a href="tg://user?id=555">FeRuM</a> — lvl 2127', line(1, LP, link=True)
# Без id згадки не буде — тоді «@нік» лишається, інакше тег не дійде зовсім.
assert line(1, P, link=True) == "1. (59) FeRuM — lvl 2127 — @Gravelino"
# 07.10.2026: людина заборонила посилання на акаунт — посилання за id не тегає, тож «@нік».
assert line(1, dict(LP, no_link=True), link=True) == "1. (59) FeRuM — lvl 2127 — @Gravelino"
assert "has_private_forwards" in io.open("clan_bot/handlers_commands.py", encoding="utf-8").read()

hc = io.open("clan_bot/handlers_commands.py", encoding="utf-8").read()
assert "_defense_tag_line" not in hc, "окремого формату тегу більше немає — рядки ті самі, що в списку"
body = hc[hc.index("def post_defense_full("):hc.index("def _send_defense_message(")]
i_lock, i_list = body.index("relock_defense_roster(clan_tag)"), body.index("_send_defense_message(chat_id")
i_tag = body.index("send_defense_tag_messages(chat_id")
assert i_lock < i_list < i_tag, "склад → список → тег"
assert "DEFENSE_GUIDE_TEXT" not in body and "bot.send_message" not in body, "гайд у чат не шлемо — лише кнопкою"
tagfn = hc[hc.index("def send_defense_tag_messages("):hc.index("def _defense_mastery(")]
assert "_defense_player_line(i, p, link=True)" in tagfn and "_defense_guide_markup(lang) if last else None" in tagfn
guide_btn = hc[hc.index("def _defense_guide_markup("):hc.index("def relock_defense_roster(")]
assert 'callback_data="defense_guide"' in guide_btn, "кнопка «Приклад захисту» — гайд у приват, як доти"
cmd = hc[hc.index("def defense_cmd("):hc.index('call.data == "defense_guide"')]
assert "post_defense_full(message.chat.id, clan_tag)" in cmd
assert "post_defense_full(call.message.chat.id, clan_tag)" in hc, "«Показати повний список»"
assert "post_defense_full(chat_id, tag)" in io.open("clan_bot/miniapp_queue.py", encoding="utf-8").read()
assert '"uid": p.get("telegram_user_id")' in hc and "if not tg_raw:" in hc, "без @user у список не беремо"
assert "_defense_player_line(i, roster_u[i - 1], link=True)" in hc, "меню відбору тегає тими самими рядками"
cr = io.open("clan_bot/config_runtime.py", encoding="utf-8").read()
g_uk = cr[cr.index('DEFENSE_GUIDE_TEXT = """'):cr.index('DEFENSE_GUIDE_TEXT_EN = """')]
g_en = cr[cr.index('DEFENSE_GUIDE_TEXT_EN = """'):]
g_en = g_en[:g_en.index('"""', 30)]
assert "МІСЦЯ Й ОЧКИ" not in g_uk and "PLACES AND POINTS" not in g_en, "блок очок у гайді прибрано 18.09.2026"
assert "Executioner" in g_en and "Bowler" in g_en and "Knight, P.E.K.K.A" not in g_en
assert not any(c in g_uk for c in "ыэъё")

print("захист: 15 простих чисел, межі, формат рядка й мастерство з бази")
