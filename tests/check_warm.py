"""Прогрів журналу гонок у застосунку (3А, 17.09.2026).

Функції вирізаємо з `miniapp/app.py` через ast (як check_resp_cache): імпорт застосунку тягне FastAPI
й запускав би сам потік. Стережемо: гріємо лише поки застосунком користувались останні 30 хв;
кожен клан — riverracelog з limit=25 (саме цей ключ кешу читає «Гонка») і ПОВЗ кеш; обхід кешу
повертається назад навіть після збою; ping не рахується «користуванням»; локально (DEV) потік не стартує.
"""
import ast
import io
import time
import types

src = io.open("miniapp/app.py", encoding="utf-8").read()
tree = ast.parse(src)
want = {"_warm_race_logs_once"}
consts = {"WARM_EVERY_SEC", "WARM_IDLE_STOP_SEC", "_last_api_ts"}
ns = {"time": time}
for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in want:
        exec(compile(ast.Module(body=[node], type_ignores=[]), "app", "exec"), ns)
    if isinstance(node, ast.Assign) and any(getattr(t, "id", None) in consts for t in node.targets):
        exec(compile(ast.Module(body=[node], type_ignores=[]), "app", "exec"), ns)
assert want <= set(ns) and ns["WARM_EVERY_SEC"] < 300, "прогрів має бути частіше за TTL журналу (300 с)"

calls, bypass = [], []


class FakeApi:
    def set_ttl_bypass(self, v):
        bypass.append(v)
        return "tok"

    def reset_ttl_bypass(self, tok):
        bypass.append("reset")

    def api_request(self, endpoint, params=None, clan_tag=None):
        calls.append((endpoint, params, clan_tag, bypass[-1]))
        if clan_tag == "BAD":
            raise RuntimeError("гра мовчить")
        return {"items": []}


ns["_clan_api"] = FakeApi()
ns["db"] = {"clans": {"AAA": {}, "BAD": {}, "CCC": {}}}
ns["logger"] = types.SimpleNamespace(debug=lambda *a, **k: None)
warm = ns["_warm_race_logs_once"]

NOW = 10_000_000
ns["_last_api_ts"][0] = NOW - 3600
assert warm(NOW) == 0 and not calls, "ніхто не користувався — не гріємо"
ns["_last_api_ts"][0] = NOW - 60
assert warm(NOW) == 2
assert [c[2] for c in calls] == ["AAA", "BAD", "CCC"]
assert all(c[0] == "riverracelog" and c[1] == {"limit": 25} and c[3] is True for c in calls)
assert bypass[-1] == "reset", "обхід кешу не повернуто"

assert '_last_api_ts[0] = time.time()' in src and 'path != "/api/ping"' in src
assert "if not DEV_USER_ID:" in src and 'name="warm-race-logs", daemon=True' in src
race = io.open("clan_bot/race_overview.py", encoding="utf-8").read()
assert 'api_request("riverracelog", params={"limit": 25}, clan_tag=clan_tag)' in race, "ключ кешу розійшовся"
print("warm: ok")
