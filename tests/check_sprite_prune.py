"""Прибирання старих спрайтів карток (clan_bot/card_catalog.prune_old_sprites, 06.10.2026).

Стережемо баг: з появою .webp «по два файли на набір» видаляло PNG попереднього набору — і в «Колодах»
зникали всі картки (знімки мети ще посилались на нього). Попередній набір лишається ЦІЛИМ, старші — геть.
"""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import card_catalog as cc  # noqa: E402

d = tempfile.mkdtemp()
now = time.time()
files = {"cards_new.png": 0, "cards_new.json": 0, "cards_prev.png": 3600 * 12, "cards_prev.json": 3600 * 12,
         "cards_prev.webp": 3600 * 3, "cards_old.png": 86400 * 3, "cards_old.json": 86400 * 3,
         "cards_old.webp": 86400 * 2, "other.txt": 0}
for name, age in files.items():
    open(os.path.join(d, name), "w").close()
    os.utime(os.path.join(d, name), (now - age, now - age))
assert cc.prune_old_sprites("new", directory=d) == 3
left = set(os.listdir(d))
assert left == {"cards_new.png", "cards_new.json", "cards_prev.png", "cards_prev.json", "cards_prev.webp",
                "other.txt"}, left
print("прибирання спрайтів: ok")
