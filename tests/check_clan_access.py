"""Доступ до клану — лише за роллю в чаті цього клану.

Перевіряємо на СПРАВЖНІЙ копії бази: скільки кланів бачив кожен до і після.
Головне тут — не «стало менше», а що нікого зі своїх не замкнули: людина з
роллю в чаті клану має бачити рівно свої клани, і жодного чужого.
"""
import io
import json
import os
import sys
import tempfile

REAL = "clan_members.real.json"
work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
raw = json.load(io.open(REAL, encoding="utf-8"))
json.dump(raw, io.open(db_path, "w", encoding="utf-8"), ensure_ascii=False)
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot.clan_api import has_clan_chat_role, is_admin, normalize_tag  # noqa: E402
from clan_bot.config_runtime import OWNER_ID  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

instances = db.get("bot_instances") or {}
clans = db.get("clans") or {}
chat_admins = db.get("chat_admins") or {}


def clans_seen(uid, check):
    """Скільки різних кланів відкриється цій людині за даною перевіркою."""
    out = set()
    for tag in clans:
        tag = normalize_tag(tag)
        for cid, t in instances.items():
            if normalize_tag(t) != tag:
                continue
            try:
                if check(uid, int(cid)):
                    out.add(tag)
                    break
            except (TypeError, ValueError):
                continue
    return out


# Усі, хто має бодай якусь роль або стоїть у глобальних списках.
people = set(db.get("admins") or []) | set(db.get("super_admins") or [])
for cid, roles in chat_admins.items():
    for r in ("owner", "super", "admin"):
        people |= {int(u) for u in (roles.get(r) or [])}

names = {}
for _t, p in (db.get("players") or {}).items():
    if p.get("telegram_user_id"):
        names.setdefault(int(p["telegram_user_id"]), p.get("name"))

total = len(clans)
narrowed, unchanged, locked_out = [], [], []
for uid in sorted(people):
    before = clans_seen(uid, is_admin)
    after = clans_seen(uid, has_clan_chat_role)
    assert after <= before, f"{uid}: нова перевірка дала ЗАЙВИЙ доступ {after - before}"
    if uid == OWNER_ID:
        assert len(after) == total, "власник бота мусить бачити всі клани"
        continue
    if not after and before:
        locked_out.append(uid)
    elif after != before:
        narrowed.append((uid, len(before), len(after)))
    else:
        unchanged.append(uid)

# Ніхто з роллю в чаті клану не має лишитись без доступу.
for uid in locked_out:
    where = [
        cid for cid in instances
        if any(uid in ((chat_admins.get(str(cid)) or {}).get(r) or [])
               for r in ("owner", "super", "admin"))
    ]
    assert not where, f"{uid} має роль у {where}, але доступ зник — це замкнули свого"

print(f"кланів у боті: {total}, людей із правами: {len(people)}")
print(f"  доступ звузився: {len(narrowed)}")
for uid, b, a in narrowed:
    print(f"    {uid:>12} {str(names.get(uid, '—'))[:18]:18} {b} -> {a} кланів")
print(f"  втратили доступ повністю (ролі в чатах не мали): {len(locked_out)}")
for uid in locked_out:
    print(f"    {uid:>12} {str(names.get(uid, '—'))[:18]}")
print(f"  без змін: {len(unchanged)}")
print()
print("доступ до кланів: усі перевірки пройдено")
