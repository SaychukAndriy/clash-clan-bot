"""Кеш запитів до гри: термін, «лише в застосунку», обхід для «оновити».

Заміряно 14.09.2026: журнал гонок (раз на тиждень змінюється) качався по 2–4
рази на кожне відкриття вкладки — «Гонка» 1.5 с, «Звіти» 1.0 с. А `use_cache=True`
тримав відповідь НАЗАВЖДИ, до перезапуску процесу.

Що стережемо:
- у бота типового кешу за типом запиту немає (його логіку тижнів не чіпаємо);
- кеш має термін і після нього йде новий запит;
- `use_cache=True` більше не вічний;
- «оновити» (обхід) іде в гру й кладе свіже;
- розбір рядка гонки для «Суперників» кешується лише для ТОГО САМОГО об'єкта.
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
from clan_bot import clan_api  # noqa: E402

assert clan_api.ENDPOINT_TTL_SEC == {}, "у бота кеш за типом запиту має бути вимкнений"

calls = []
clock = [1000.0]


def fake_get(path, params=None, retries=3, backoff_sec=2, log_context=""):
    calls.append(path)
    return {"n": len(calls)}


clan_api._api_get_json = fake_get
clan_api.time.time = lambda: clock[0]

# 1. Без кешу (як у бота) — кожен виклик іде в гру.
clan_api.api_request("riverracelog", clan_tag="AAA")
clan_api.api_request("riverracelog", clan_tag="AAA")
assert len(calls) == 2

# 2. Застосунок вмикає кеш: у межах терміну — з пам'яті, після — новий запит.
calls.clear()
clan_api.ENDPOINT_TTL_SEC["riverracelog"] = 300
a = clan_api.api_request("riverracelog", clan_tag="AAA")
b = clan_api.api_request("riverracelog", clan_tag="AAA")
assert a == b and len(calls) == 1
clan_api.api_request("riverracelog", clan_tag="AAA", params={"limit": 25})
assert len(calls) == 2, "інші параметри — інший запис"
clan_api.api_request("riverracelog", clan_tag="BBB")
assert len(calls) == 3, "інший клан — інший запис"
clock[0] += 301
clan_api.api_request("riverracelog", clan_tag="AAA")
assert len(calls) == 4, "після терміну — новий запит"

# 3. «Оновити»: повз кеш, і свіже лягає в кеш.
tok = clan_api.set_ttl_bypass(True)
fresh = clan_api.api_request("riverracelog", clan_tag="AAA")
clan_api.reset_ttl_bypass(tok)
assert len(calls) == 5
assert clan_api.api_request("riverracelog", clan_tag="AAA") == fresh and len(calls) == 5

# 4. use_cache=True більше не вічний.
calls.clear()
clan_api.api_request("currentriverrace", clan_tag="CCC", use_cache=True)
clan_api.api_request("currentriverrace", clan_tag="CCC", use_cache=True)
assert len(calls) == 1
clock[0] += clan_api.API_USE_CACHE_TTL_SEC + 1
clan_api.api_request("currentriverrace", clan_tag="CCC", use_cache=True)
assert len(calls) == 2, "use_cache тримав відповідь назавжди"

# 5. Порожня відповідь (API мовчить) у кеш не лягає.
clan_api._api_get_json = lambda *a, **k: calls.append("none") or None
calls.clear()
assert clan_api.api_request("riverracelog", clan_tag="DDD") is None
assert clan_api.api_request("riverracelog", clan_tag="DDD") is None
assert len(calls) == 2, "збій закешувався"
clan_api._api_get_json = fake_get

# 6. Журнал боїв — хвилина.
calls.clear()
clan_api.player_battlelog_request("#P1Q")
clan_api.player_battlelog_request("P1Q")
assert len(calls) == 1
clock[0] += 61
clan_api.player_battlelog_request("P1Q")
assert len(calls) == 2

# 7. Прибирання старих записів.
clock[0] += 10_000
clan_api._cleanup_ttl_caches(force=True)
assert not any(k.startswith("AAA:") for k in clan_api._api_cache), clan_api._api_cache.keys()

# 8. «Суперники»: розбір рядка гонки один раз на об'єкт, а не на рівний вміст.
from clan_bot import cw_rivals  # noqa: E402

st = {"clan": {"tag": "#AAA", "name": "A", "participants": [{"tag": "#P", "fame": 10}]}}
v1 = cw_rivals._standing_view(st)
assert cw_rivals._standing_view(st) is v1, "той самий об'єкт — той самий розбір"
twin = json.loads(json.dumps(st))
assert cw_rivals._standing_view(twin) is not v1, "інший об'єкт — свій розбір"
assert v1.tag == "AAA"

print("кеш запитів до гри: термін, лише застосунок, обхід для «оновити», розбір суперників")
