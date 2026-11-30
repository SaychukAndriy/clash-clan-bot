"""
👤 «Для кого» у «Колодах» (08.10.2026): `?for=ТЕГ` — картки іншого гравця; ліміт на різні теги за годину.
`_for_tag` вирізаємо з miniapp/app.py через ast.
"""
import ast
import os
import sys
import threading
import time

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
src = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
tree = ast.parse(src)
code = "\n\n".join(ast.get_source_segment(src, n) for n in tree.body
                   if isinstance(n, ast.FunctionDef) and n.name == "_for_tag")


class HTTPException(Exception):
    def __init__(self, status_code, detail):
        super().__init__(detail)
        self.status_code = status_code


class Req:
    def __init__(self, v):
        self.query_params = {"for": v}


ns = {"HTTPException": HTTPException, "threading": threading, "time": time,
      "FOR_TAGS_PER_HOUR": 3, "_FOR_SEEN": {}, "_FOR_LOCK": threading.Lock()}
exec(code, ns)
f = ns["_for_tag"]

assert f(Req(""), 1) == "" and f(None, 1) == ""
assert f(Req("не тег!"), 1) == ""
assert f(Req("#2pvygp8r2"), 1) == "2PVYGP8R2", "нормалізація як у гостьовому пошуку"
assert f(Req("2PVYGP8R2"), 1) == "2PVYGP8R2", "той самий тег не рахується вдруге"
f(Req("8G90YY20"), 1)
f(Req("QYQRG220"), 1)
for _ in range(5):
    assert f(Req("QYQRG220"), 1) == "QYQRG220", "повтор уже баченого — завжди можна"
try:
    f(Req("LUCQCYQG"), 1)
    raise AssertionError("четвертий різний тег за годину мав дати 429")
except HTTPException as e:
    assert e.status_code == 429
assert f(Req("LUCQCYQG"), 2) == "LUCQCYQG", "ліміт — на людину"

# три запити про картки йдуть через _own_player_tag, а він першим питає «для кого»
assert src.count("player_tag = _own_player_tag(user_id, tag, request)") == 3
assert "return (_for_tag(request, user_id)" in src
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "const DK_FOR_PATHS = ['/api/my_cards', '/api/myset', '/api/deckcost'];" in page
assert "dkForBar() + '<div class=\"chips dk-tabs\">'" in page
print("check_for_who: ok")
