"""/link #ТЕГ <нік>: посилання t.me і нік без @ зводяться до «@нік», щоб id знайшовся в кеші (20.10.2026)."""
import ast
import io
import re

src = io.open("clan_bot/handlers_commands.py", encoding="utf-8").read()
fn = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_normalize_tg_handle"]
ns = {"re": re}
exec(compile(ast.Module(fn, []), "x", "exec"), ns)
f = ns["_normalize_tg_handle"]
for raw in ("https://t.me/demchess0", "t.me/demchess0", "http://telegram.me/demchess0/", "@demchess0", "demchess0"):
    assert f(raw) == "@demchess0", (raw, f(raw))
assert f("Діма") == "Діма" and f("") == ""
assert "tg = _normalize_tg_handle(args[2])" in src
print("/link: посилання t.me → @нік: ok")
