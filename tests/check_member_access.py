"""Хто що бачить у застосунку. Перевірка на копії БОЙОВОЇ бази.

Правило змінилось свідомо. Доти звичайний учасник не бачив нічого: застосунок
був виключно соручим. Тепер гравець свого клану заходить туди на ЧИТАННЯ —
склад, аналітика, гонка. Тому перевіряємо вже не «нічого не доступно», а межу:

- **гравець отримує кнопку** застосунку, якщо він прив'язаний і у складі;
- але **ролі в нього як не було, так і немає** — кнопка це не права;
- і бачить він **лише свій клан**, а не сусідні клани альянсу;
- хто не в клані й без ролі — не отримує нічого.

Що гравцю не віддають соручих ПОЛІВ (чужі причини, прив'язки) — стереже
`check_player_access.py`: то перевірка сервера, а тут — перевірка того, кого
взагалі пускають.

Працюємо на реальних людях, а не на вигаданих: саме тут вигадані дані нічого
не доводять.
"""
import ast
import io
import json
import os
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
raw = json.load(io.open("clan_members.real.json", encoding="utf-8"))
json.dump(raw, io.open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot.clan_api import has_clan_chat_role, normalize_tag  # noqa: E402
from clan_bot.config_runtime import OWNER_ID, is_bot_owner  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

# user_has_clan_access вирізаємо зі справжнього файлу: саме вона вирішує, кому
# показати кнопку застосунку в приваті.
tree = ast.parse(io.open("clan_bot/handlers_commands.py", encoding="utf-8").read())
node = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "user_has_clan_access"]
assert node, "функцію не знайдено"
ns = {"db": db, "has_clan_chat_role": has_clan_chat_role}
exec(compile(ast.Module(node, []), "x", "exec"), ns)
user_has_clan_access = ns["user_has_clan_access"]

# І та функція, якою застосунок вирішує, чи людина грає в цьому клані.
app_tree = ast.parse(io.open("miniapp/app.py", encoding="utf-8").read())
pnode = [n for n in app_tree.body
         if isinstance(n, ast.FunctionDef) and n.name == "player_tag_in_clan"]
assert pnode, "player_tag_in_clan не знайдено"
pns = {"db": db, "normalize_tag": normalize_tag}
exec(compile(ast.Module(pnode, []), "y", "exec"), pns)
player_tag_in_clan = pns["player_tag_in_clan"]

instances = db.get("bot_instances") or {}
clans = db.get("clans") or {}
chat_admins = db.get("chat_admins") or {}

with_role = set()
for cid, roles in chat_admins.items():
    for r in ("owner", "super", "admin"):
        with_role |= {int(u) for u in (roles.get(r) or [])}


def clans_for(uid):
    out = set()
    for tag in clans:
        tag = normalize_tag(tag)
        for cid, t in instances.items():
            if normalize_tag(t) == tag and has_clan_chat_role(uid, int(cid)):
                out.add(tag)
                break
    return out


# --- 1. Звичайні учасники: у клані, прив'язані, але без ролей ---------------
plain = []
for _t, p in (db.get("players") or {}).items():
    uid = p.get("telegram_user_id")
    if not uid or not p.get("in_clan"):
        continue
    uid = int(uid)
    if uid in with_role or uid == OWNER_ID:
        continue
    plain.append((uid, p.get("name"), normalize_tag(p.get("clan_tag") or "")))

# У людини буває кілька ігрових акаунтів у РІЗНИХ кланах — на бойовій базі
# таких 9. Тому «свій клан» це набір, а не один тег: перевіряти треба точний
# набір, інакше тест ловив би законну річ.
own_clans = {}
for _t, p in (db.get("players") or {}).items():
    uid = p.get("telegram_user_id")
    if uid and p.get("in_clan"):
        own_clans.setdefault(int(uid), set()).add(normalize_tag(p.get("clan_tag") or ""))

assert plain, "у базі не знайшлось звичайних учасників — перевірка була б порожньою"
all_clans = {normalize_tag(t) for t in clans}
for uid, name, own in plain:
    # Кнопку отримує — застосунок йому тепер є що показати.
    assert user_has_clan_access(uid), f"{name} ({uid}) лишився без кнопки застосунку"
    # Але ролі як не було, так і немає: кнопка ≠ права.
    assert clans_for(uid) == set(), f"{name} ({uid}) раптом має роль у: {clans_for(uid)}"
    # І бачить рівно свій клан. Найважливіше в усьому файлі: в альянсі шість
    # кланів, і «свій» не має означати «будь-який».
    mine = own_clans.get(uid, set())
    seen = {c for c in all_clans if player_tag_in_clan(uid, c)}
    assert seen == mine, (
        f"{name} ({uid}) грає в {sorted(mine)}, а застосунок пускає в {sorted(seen)}"
    )

# --- 2. Люди з роллю бачать рівно свої клани, і жодного зайвого -------------
checked = 0
for uid in sorted(with_role):
    if is_bot_owner(uid):          # власник і співвласник (20.11.2026) бачать усе
        continue
    seen = clans_for(uid)
    expected = set()
    for cid, t in instances.items():
        roles = chat_admins.get(str(cid)) or {}
        if any(uid in (roles.get(r) or []) for r in ("owner", "super", "admin")):
            expected.add(normalize_tag(t))
    assert seen == expected, f"{uid}: бачить {seen}, а має {expected}"
    if seen:
        assert user_has_clan_access(uid), f"{uid} має клани, але кнопки не отримає"
        checked += 1

# --- 3. Власник бота бачить усе — панель власника саме для цього ------------
assert len(clans_for(OWNER_ID)) == len(clans), "власник втратив огляд"
assert user_has_clan_access(OWNER_ID)

# --- 4. Стороння людина, якої в боті немає взагалі --------------------------
assert not user_has_clan_access(987654321)
assert clans_for(987654321) == set()

# --- 5. Хто НЕ у складі — не проходить навіть у свій колишній клан ---------
gone = [(int(p["telegram_user_id"]), normalize_tag(p.get("clan_tag") or ""))
        for p in (db.get("players") or {}).values()
        if p and p.get("telegram_user_id") and not p.get("in_clan")]
for uid, tag in gone[:50]:
    if uid in with_role or uid == OWNER_ID:
        continue
    if any(u == uid for u, _n, _c in plain):
        continue          # має ще один акаунт, який у складі — це нормально
    assert not player_tag_in_clan(uid, tag), f"{uid} вийшов із клану, але доступ лишився"

print(f"звичайних учасників перевірено: {len(plain)} — кожен бачить лише свій клан")
print(f"соруків із доступом: {checked} — кожен бачить рівно свої клани")
print("доступ учасників: усі перевірки пройдено")
