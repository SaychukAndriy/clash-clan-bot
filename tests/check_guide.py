"""Гайд: розділи доїжджають до застосунку цілими й обома мовами.

Верстка гайда нічого не перевіряє — вона просто малює те, що прийшло. Тож
контракт стережемо тут: кожен блок має свій тип, кожен тип — свої поля, і
жодне поле не порожнє. Забутий переклад або одрук у типі інакше з'явився б
порожньою карткою вже в проді.
"""
import os
import sys

sys.path.insert(0, ".")
from clan_bot.guide_content import GUIDE, guide_for  # noqa: E402

# Типи, які вміє малювати index.html. Новий тип у тексті без нового типу у
# верстці — це тихо зниклий абзац.
KNOWN = {"p", "steps", "tip", "warn", "cmd", "shot", "faq"}

assert GUIDE, "гайд порожній"

ids = [s["id"] for s in GUIDE]
assert len(ids) == len(set(ids)), f"однакові id розділів: {ids}"

for s in GUIDE:
    for b in s["blocks"]:
        assert b["t"] in KNOWN, f"{s['id']}: невідомий тип блоку {b['t']}"

GROUPS = ("start", "staff", "alliance", "player", "help")
order = [GROUPS.index(s.get("group", "player")) for s in GUIDE]
assert order == sorted(order), "розділи мусять іти групами в порядку списку: «Далі ›» веде за цим порядком"

for lang in ("uk", "en"):
    secs = guide_for(lang)
    assert len(secs) == len(GUIDE)
    for s in secs:
        assert s["icon"] and s["title"] and s["lead"], s["id"]
        assert s["blocks"], f"{s['id']}: розділ без вмісту"
        for b in s["blocks"]:
            kind = b["t"]
            assert kind in KNOWN, (s["id"], kind)
            if kind == "steps":
                assert isinstance(b["v"], list) and b["v"], (s["id"], lang)
                assert all(isinstance(x, str) and x.strip() for x in b["v"]), s["id"]
            elif kind == "cmd":
                assert b["c"].startswith("/"), (s["id"], b["c"])
                assert b["d"].strip(), (s["id"], b["c"], lang)
            elif kind == "shot":
                # .jpg теж дозволено з 26.09.2026: знімки з Telegram приходять уже стисненими,
                # і перезберігати їх у PNG означало б лише більший файл без виграшу в якості.
                assert b["img"].endswith((".png", ".jpg")), (s["id"], b["img"])
                # Файл знімка мусить існувати: інакше в гайді пунктирна заглушка.
                assert os.path.isfile(os.path.join("miniapp", "static", "guide", b["img"])), (s["id"], b["img"])
            elif kind == "faq":
                assert b["q"].strip() and b["a"].strip(), (s["id"], lang)
            else:
                assert isinstance(b["v"], str) and b["v"].strip(), (s["id"], kind, lang)

# Англійська мусить справді відрізнятись — інакше «переклад» є лише на папері,
# а людина бачить українську в англійському інтерфейсі.
uk, en = guide_for("uk"), guide_for("en")
for a, b in zip(uk, en):
    assert a["title"] != b["title"], f"{a['id']}: назву не переклали"

# Невідома мова не має валити екран — краще українською, ніж нічим.
assert guide_for("xx")[0]["title"] == uk[0]["title"]

print(f"гайд: розділів {len(GUIDE)}, мов 2 — усі перевірки пройдено")
