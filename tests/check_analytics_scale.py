"""
📖 «Як читати аналітику» (12.10.2026): таблиця «аналітика → медалі», кнопка під /rating, знімок у гайді.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import analytics_scale as sc  # noqa: E402

assert sc.values(175) == [100, 110, 120, 130, 140, 150, 160, 170, 175, 180, 190, 200, 210, 220, 225]
assert sc.values(170) == [100, 110, 120, 130, 140, 150, 160, 170, 180, 190, 200, 210, 220, 225], "межа без дубля"
for lang in ("uk", "en"):
    png = sc.render(lang)
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 20000, lang
    assert sc.render(lang, (140.0, 180.0))[:4] == b"\x89PNG", "свої межі клану"
cap = sc.caption("uk", (140.0, 180.0))
assert "до 140" in cap and "від 180" in cap and "аналітика × зіграні колоди" in cap
assert "up to 150" in sc.caption("en") and "from 175" in sc.caption("en")
assert len(sc.caption("uk")) < 1024, "підпис до фото в Telegram ≤ 1024"

cmds = open(os.path.join(ROOT, "clan_bot", "handlers_commands.py"), encoding="utf-8").read()
msgs = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
assert 'callback_data="anl_scale"' in cmds and "reply_markup=_kb)" in cmds, "кнопка під /rating"
assert '(c.data or "") == "anl_scale"' in msgs and "analytics_scale.SHOW_SEC" in msgs
guide = open(os.path.join(ROOT, "clan_bot", "guide_content.py"), encoding="utf-8").read()
assert '"id": "medals"' in guide and '"img": "g-analytics-medals.png"' in guide
for f in ("g-analytics-medals.png", "g-analytics-medals.en.png"):
    assert os.path.isfile(os.path.join(ROOT, "miniapp", "static", "guide", f)), f
assert "кожен клан ставить свої" in sc.caption("uk") and "each clan sets its own" in sc.caption("en")
assert 'tab="settings", player="ANACOLORS"' in msgs, "кнопка «⚙️ Змінити межі кольорів»"
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "want === 'settings' && wantPlayer === 'ANACOLORS'" in page
print("check_analytics_scale: ok")
