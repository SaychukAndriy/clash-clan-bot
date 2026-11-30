"""Запрошення в альянс — єдине, що впускає в нього сторонній клан.

Тому перевіряємо не «працює», а **де воно НЕ працює**. Кожна з цих меж — це
чиясь чужа ротація й чужий тижневий звіт:

- посилання одноразове й із терміном: переслане в чат, воно не має лишатись
  ключем назавжди;
- відкликати може лише власник альянсу — і лише він же створювати;
- код придумує застосунок, тож приймати від нього що завгодно не можна;
- між натисканням «прийняти» і записом минає час, за який запрошення встигають
  відкликати, а клан — приєднати іншим шляхом. Отже, перевіряємо все ще раз
  саме в момент застосування, а не лише при показі кнопки.

І окремо — наслідки прийняття: клан стає ОКРЕМОЮ сходинкою внизу (а не рівним
комусь), і йому вмикається модуль «Альянс». Без модуля приєднання було б лише
записом у базі: спільних звітів і ротації клан однаково не побачив би.
"""
import json
import os
import shutil
import sys
import tempfile
import time

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")

OWNER = 111
STRANGER = 222
A, B, NEW, OTHER = "AAAAAAA", "BBBBBBB", "CCCCCCC", "DDDDDDD"

json.dump({
    "schema_version": 5,
    "clans": {
        A: {"tag": A, "name": "Перший", "alliance_id": "main"},
        B: {"tag": B, "name": "Другий", "alliance_id": "main"},
        NEW: {"tag": NEW, "name": "Новачок"},
        OTHER: {"tag": OTHER, "name": "Чужий", "alliance_id": "second"},
    },
    "alliances": {
        "main": {"name": "Головний", "owners": [OWNER],
                 "clans": [{"tag": A, "name": "Перший", "group": 0},
                           {"tag": B, "name": "Другий", "group": 1}]},
        "second": {"name": "Сусідній", "owners": [STRANGER],
                   "clans": [{"tag": OTHER, "name": "Чужий", "group": 0}]},
    },
    # Чати кланів і ролі в них: право приймати запрошення — це роль у чаті
    # клану, а не глобальне адмінство. Сторонній має роль лише в чаті новачка.
    "bot_instances": {"-100001": A, "-100002": B, "-100003": NEW, "-100004": OTHER},
    "chat_admins": {
        "-100001": {"owner": [OWNER], "super": [], "admin": []},
        "-100002": {"owner": [OWNER], "super": [], "admin": []},
        "-100003": {"owner": [STRANGER], "super": [], "admin": []},
        "-100004": {"owner": [STRANGER], "super": [], "admin": []},
    },
}, open(db_path, "w", encoding="utf-8"), ensure_ascii=False)

os.environ["DB_FILE"] = db_path
os.environ["DB_FILE_BAK"] = db_path + ".bak"

sys.path.insert(0, ".")
from clan_bot import alliance_invites as ai  # noqa: E402
from clan_bot.alliance import ladder_for_alliance  # noqa: E402
from clan_bot.config_runtime import OWNER_ID  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

# Власник бота може все — щоб він не змішався з перевірками прав, беремо для
# «стороннього» свідомо інший id.
assert int(OWNER_ID) not in (OWNER, STRANGER), OWNER_ID


def ladder(aid="main"):
    return [(t["tag"], t["group"]) for t in ladder_for_alliance(aid)]


# --- 1. Створення: тільки власник, тільки притомний код --------------------
ok, err = ai.create("main", ai.new_code(), STRANGER)
assert not ok and "власник" in err, (ok, err)

ok, err = ai.create("немає", ai.new_code(), OWNER)
assert not ok and "альянсу" in err, (ok, err)

for bad, why in [("", "порожній"), ("a b", "пробіл"), ("злий/код", "скісна"),
                 ("x" * 65, "задовгий"), ("<script>", "розмітка")]:
    ok, err = ai.create("main", bad, OWNER)
    assert not ok, why

code = ai.new_code()
ok, err = ai.create("main", code, OWNER)
assert ok, err
assert ai.state(ai.find(code)) == "ok"

# Той самий код удруге — ні. Інакше друге запрошення тихо перезаписало б перше.
ok, err = ai.create("main", code, OWNER)
assert not ok and "уже є" in err, (ok, err)

# --- 2. Хто НЕ може прийняти -----------------------------------------------
ok, msg = ai.redeem(code, OTHER, STRANGER)
assert not ok and "альянсі" in msg, (ok, msg)          # уже в іншому альянсі
ok, msg = ai.redeem(code, A, OWNER)
assert not ok and "альянсі" in msg, (ok, msg)          # уже в цьому
ok, msg = ai.redeem(code, "НЕМАЄТАКОГО", STRANGER)
assert not ok, msg
# Роль перевіряє САМ redeem, а не лише кнопка, яка його викликала: кнопка
# висить у приваті скільки завгодно, а роль за цей час могли забрати.
ok, msg = ai.redeem(code, NEW, OWNER)
assert not ok and "ролі" in msg, (ok, msg)
ok, msg = ai.redeem("вигаданий-код", NEW, STRANGER)
assert not ok and "немає" in msg.lower(), msg
# Невдалі спроби нічого не змінили.
assert ladder() == [(A, 0), (B, 1)], ladder()
assert ai.state(ai.find(code)) == "ok", "невдала спроба спалила запрошення"

# --- 3. Прийняття -----------------------------------------------------------
ok, msg = ai.redeem(code, NEW, STRANGER)
assert ok, msg
# ОКРЕМОЮ сходинкою і В НИЗУ: рівним новачок не стає сам собою.
assert ladder() == [(NEW, 0), (A, 1), (B, 2)], ladder()
# Модуль «Альянс» увімкнений — без нього приєднання було б лише записом.
assert db["clans"][NEW]["modules_enabled"]["alliance"] is True, db["clans"][NEW]
assert db["clans"][NEW]["alliance_id"] == "main"

# --- 4. Одноразовість -------------------------------------------------------
assert ai.state(ai.find(code)) == "used"
rec = ai.find(code)
assert rec["used_by"] == STRANGER and rec["used_clan"] == NEW
db["clans"].pop(NEW)                       # ніби клан прибрали з альянсу
db["alliances"]["main"]["clans"] = [{"tag": A, "name": "Перший", "group": 0},
                                    {"tag": B, "name": "Другий", "group": 1}]
db["clans"][NEW] = {"tag": NEW, "name": "Новачок"}
ok, msg = ai.redeem(code, NEW, STRANGER)
assert not ok and "використали" in msg, (ok, msg)
assert ladder() == [(A, 0), (B, 1)], "використане запрошення спрацювало вдруге"

# --- 5. Термін дії ----------------------------------------------------------
old = ai.new_code()
assert ai.create("main", old, OWNER)[0]
ai.find(old)["expires_at"] = time.time() - 1
assert ai.state(ai.find(old)) == "expired"
ok, msg = ai.redeem(old, NEW, STRANGER)
assert not ok and "минув" in msg, (ok, msg)
assert ladder() == [(A, 0), (B, 1)]

# --- 6. Відкликання ---------------------------------------------------------
live = ai.new_code()
assert ai.create("main", live, OWNER)[0]
ok, err = ai.revoke(live, STRANGER)
assert not ok and "власник" in err, (ok, err)
ok, err = ai.revoke(live, OWNER)
assert ok, err
assert ai.state(ai.find(live)) == "revoked"
ok, msg = ai.redeem(live, NEW, STRANGER)
assert not ok and "відкликали" in msg, (ok, msg)
# Відкликати двічі — не помилка бази, а зрозуміла відмова.
ok, err = ai.revoke(live, OWNER)
assert not ok and "чинне" in err, (ok, err)

# --- 7. Список чинних бачить лише свій альянс -------------------------------
mine = {i["code"] for i in ai.active_for_alliance("main")}
assert code not in mine and old not in mine and live not in mine, mine
fresh = ai.new_code()
assert ai.create("main", fresh, OWNER)[0]
assert {i["code"] for i in ai.active_for_alliance("main")} == {fresh}
assert ai.active_for_alliance("second") == [], "запрошення протекло в сусідній альянс"

# --- 8. Стеля кількості ------------------------------------------------------
while len(ai.active_for_alliance("main")) < ai.MAX_ACTIVE_INVITES:
    assert ai.create("main", ai.new_code(), OWNER)[0]
ok, err = ai.create("main", ai.new_code(), OWNER)
assert not ok and str(ai.MAX_ACTIVE_INVITES) in err, (ok, err)
# Відкликав одне — знову можна.
ai.revoke(fresh, OWNER)
assert ai.create("main", ai.new_code(), OWNER)[0]

# --- 9. Власник бота може все, навіть не будучи в owners --------------------
ok, err = ai.revoke(ai.active_for_alliance("main")[0]["code"], OWNER_ID)
assert ok, err

# --- 10. Коди не повторюються ------------------------------------------------
codes = {ai.new_code() for _ in range(500)}
assert len(codes) == 500, "код запрошення передбачуваний"
assert all(c and all(ch.isalnum() or ch in "-_" for ch in c) for c in codes), \
    "код не влазить у payload Telegram (там лише A-Za-z0-9_-)"

shutil.rmtree(work, ignore_errors=True)
print("запрошення: одноразові, з терміном, відкликувані; чужого клану не впускають")
