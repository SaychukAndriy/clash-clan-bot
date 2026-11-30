"""Посилання в гайд ведуть у справжні розділи й абзаци.

Кнопка «📖 Докладніше в гайді» під ⓘ, «❓ Що це?» під тегами бота й «❓ Як це
працює» в майстрі підключення відкривають гайд на розділі й прокручують до
абзацу. Посилання в нікуди видно лише в проді — як кнопку, що «не працює».

Формат посилання: «розділ» або «розділ-мітка». Тому в id розділів і мітках
абзаців лише [a-z0-9] — дефіс розділяє їх, а підкреслення зламало б startapp.
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from clan_bot.guide_content import GUIDE, guide_for  # noqa: E402

ID_RE = re.compile(r"^[a-z0-9]+$")
anchors = {}
for s in GUIDE:
    assert ID_RE.match(s["id"]), f"id розділу {s['id']!r}: лише [a-z0-9]"
    seen = set()
    for b in s["blocks"]:
        if "id" in b:
            assert ID_RE.match(b["id"]), f"{s['id']}: мітка {b['id']!r}: лише [a-z0-9]"
            assert b["id"] not in seen, f"{s['id']}: мітка {b['id']} двічі"
            seen.add(b["id"])
    anchors[s["id"]] = seen

# Мітки мусять доїхати до застосунку обома мовами.
for lang in ("uk", "en"):
    for s in guide_for(lang):
        got = {b["id"] for b in s["blocks"] if b.get("id")}
        assert got == anchors[s["id"]], (lang, s["id"], got)


def check(ref, where):
    sec, _, anchor = ref.partition("-")
    assert sec in anchors, f"{where}: розділу «{sec}» немає (посилання {ref})"
    assert not anchor or anchor in anchors[sec], f"{where}: у розділі «{sec}» немає абзацу «{anchor}»"


refs = 0
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
for ref in re.findall(r"gref\('([^']*)'\)", page):
    check(ref, "index.html")
    refs += 1
# Посилання не через gref — підозріло: його тест би не побачив.
assert not re.search(r"infoSheet\([^;]*?,\s*'[a-z0-9]+-[a-z0-9]+'\)", page), "посилання в гайд без gref()"

for path in glob.glob(os.path.join(ROOT, "clan_bot", "*.py")):
    src = open(path, encoding="utf-8").read()
    name = os.path.basename(path)
    for ref in re.findall(r"startapp=g_guide_([a-z0-9-]+)", src):
        check(ref, name)
        refs += 1
    for ref in re.findall(r"\}_guide_([a-z0-9-]+)\"", src):
        check(ref, name)
        refs += 1
    for ref in re.findall(r"tab=guide&sec=([a-z0-9-]+)", src):
        check(ref, name)
        refs += 1
    for ref in re.findall(r"what_is_this_markup\([^)]*?\"([a-z0-9-]+)\"\)", src):
        check(ref, name)
        refs += 1
    if name == "handlers_commands.py":
        m = re.search(r"def what_is_this_markup\(lang, section=\"([a-z0-9-]+)\"\)", src)
        assert m, "what_is_this_markup: не знайдено типового розділу"
        check(m.group(1), name)

print(f"посилання в гайд: {refs} перевірено, розділів {len(anchors)} — усі перевірки пройдено")
