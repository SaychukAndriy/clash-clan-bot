"""Кожен вбудований <script> сторінки застосунку — синтаксично цілий (node --check).

08.10.2026: апостроф у «Player's week» усередині JS-рядка в лапках '…' зламав увесь скрипт, і сторінка
застосунку три хвилини не працювала — node --check запускався окремо, а пуш від нього не залежав. Тепер це
частина tests/run_all.py. Немає node — перевірка пропускається з попередженням (локально він є).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
node = shutil.which("node")
if not node:
    print("page js: node не знайдено — пропускаю")
    sys.exit(0)
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
blocks = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", page, re.S)
assert blocks, "у сторінці немає вбудованих скриптів?"
bad = []
with tempfile.TemporaryDirectory() as tmp:
    for i, js in enumerate(blocks):
        p = os.path.join(tmp, f"b{i}.js")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(js)
        r = subprocess.run([node, "--check", p], capture_output=True, text=True)
        if r.returncode:
            bad.append(r.stderr.strip()[:500])
assert not bad, "JS сторінки не збирається:\n" + "\n\n".join(bad)
print(f"page js: {len(blocks)} блоків — ok")
