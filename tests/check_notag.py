"""«Не тегати в чаті» — і головне: щоб людина не зникла з поля зору зовсім.

Прохання діє, лише поки приватні нагадування справді працюють. Інакше гравець
прибрав би себе і з чату, і з привату — тобто не отримував би нічого.
"""
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot.templates_db import db  # noqa: E402
from clan_bot.dm_reminders import (  # noqa: E402
    DM_KIND_CW,
    DM_KIND_DEFENSE,
    dm_pref_skips_chat_tag,
    get_dm_prefs,
    toggle_dm_pref_no_chat_tag,
)

UID = 555

# 1. Типово нікого не чіпаємо: мовчазна відмова від чату не вмикається за людину.
assert get_dm_prefs(UID)[DM_KIND_CW]["no_chat_tag"] is False
assert dm_pref_skips_chat_tag(UID, DM_KIND_CW) is False

# 2. Попросив не тегати, але приват не налаштований — прохання НЕ діє.
#    Інакше він зник би з чату й не отримував би нічого взагалі.
toggle_dm_pref_no_chat_tag(UID, DM_KIND_CW, True)
assert get_dm_prefs(UID)[DM_KIND_CW]["no_chat_tag"] is True
assert dm_pref_skips_chat_tag(UID, DM_KIND_CW) is False, "лишили людину без нагадувань"

# 3. Увімкнув приват, але з однією годиною — розсилка ще не працює, тег лишається.
prefs = get_dm_prefs(UID)
db["dm_prefs"][str(UID)][DM_KIND_CW].update({"enabled": True, "hours": [10]})
assert dm_pref_skips_chat_tag(UID, DM_KIND_CW) is False, "одна година — це ще не нагадування"

# 4. Дві години й увімкнено — тепер прохання діє.
db["dm_prefs"][str(UID)][DM_KIND_CW].update({"enabled": True, "hours": [10, 19]})
assert dm_pref_skips_chat_tag(UID, DM_KIND_CW) is True

# 5. Види незалежні: тихо в чаті по КВ не означає тихо по захисту.
assert dm_pref_skips_chat_tag(UID, DM_KIND_DEFENSE) is False

# 6. Збереження не з'їдає прапорець сусіднього виду.
toggle_dm_pref_no_chat_tag(UID, DM_KIND_DEFENSE, True)
after = get_dm_prefs(UID)
assert after[DM_KIND_CW]["no_chat_tag"] is True and after[DM_KIND_CW]["hours"] == [10, 19]
assert after[DM_KIND_DEFENSE]["no_chat_tag"] is True

# 7. Передумав — повертаємо як було.
toggle_dm_pref_no_chat_tag(UID, DM_KIND_CW, False)
assert dm_pref_skips_chat_tag(UID, DM_KIND_CW) is False

# 8. Без прив'язки Telegram питати нема кого.
assert dm_pref_skips_chat_tag(None, DM_KIND_CW) is False
assert dm_pref_skips_chat_tag(0, DM_KIND_CW) is False

# 9. Захист (27.09.2026): перемикач на екрані захисту до цього нічого не робив — тег захисту
#    його не читав. Тепер обидва шляхи тегу захисту (увесь список і галочки в меню) питають.
import io  # noqa: E402

hc = io.open("clan_bot/handlers_commands.py", encoding="utf-8").read()
assert "dm_pref_skips_chat_tag(p.get(\"uid\"), DM_KIND_DEFENSE)" in hc
tagfn = hc[hc.index("def send_defense_tag_messages("):hc.index("def _defense_mastery(")]
assert "if _defense_quiet(p):" in tagfn, "увесь список захисту тегає й тих, хто просив не тегати"
pick = hc[hc.index("def callback_defpick_send("):hc.index("def callback_cw_stats_last_week(")]
assert "_defense_quiet(roster_u[i - 1])" in pick, "галочки в меню /defense тегають і тих, хто просив не тегати"

# 10. Екран перемикача не обіцяє, що нік зникне зі списку: він лишається, зникає лише сповіщення.
from clan_bot.dm_reminders import format_dm_pref_kind_screen, format_dm_prefs_menu  # noqa: E402

db["dm_prefs"][str(UID)][DM_KIND_CW].update({"no_chat_tag": True})
screen = format_dm_pref_kind_screen(get_dm_prefs(UID), DM_KIND_CW, "uk")
assert "імені в списку боржників не буде" not in screen and "нік у списку лишиться" in screen, screen

# 11. Меню каже, коли нагадування не підуть через клан (вимкнена перевірка КВ; тарифів немає):
#     інакше людина бачила «увімкнено» й не отримувала нічого.
menu = format_dm_prefs_menu(get_dm_prefs(UID), "uk", ["Нік"], [("Клан Б", "module")])
assert "Клан Б" in menu and "перевірку КВ" in menu and "Pro" not in menu, menu
assert "перевірку КВ" not in format_dm_prefs_menu(get_dm_prefs(UID), "uk", ["Нік"], []), "зайве попередження"

print("не тегати в чаті: усі перевірки пройдено")
