"""Tab tours (13.10.2026): wiring checks — every tab has steps, skip/next, once per device, reset in the guide."""
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..")
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
i = page.index("const TOURS = {")
block = page[i:page.index("\n};", i)]
for tab in ("_nav", "profile", "roster", "analytics", "race", "decks", "reports", "constructor", "settings"):
    assert re.search(r"\n  %s: \[" % re.escape(tab), block), tab
assert "function runTour(tab, force)" in page and "function tourMark(key)" in page
assert "'Пропустити тур'" in page and "'Далі ›'" in page, "skip and next"
assert "document.querySelector('.sheet-bg') || el('splash')" in page, "not over the welcome sheet or the splash"
assert "id=\"tourreset\"" in page and "e.target.id !== 'tourreset'" in page, "reset from the guide"
shoot = open(os.path.join(ROOT, "scripts", "shoot.mjs"), encoding="utf-8").read()
assert ".tour-card" in shoot and "tour_off_v1" in shoot, "news screenshots without the tour"
assert "(function navRepaint()" in page and "tg.onEvent('viewportChanged', nudge)" in page, "bottom menu repaint"
# page never wider than the screen (Poco F3, 13.10.2026): toolbar input shrinks, root clips sideways scroll
assert "html { overflow-x: hidden;" in page and "flex: 1 1 0; min-width: 0; width: 0;" in page, "no sideways overflow"
app_src = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert '"me": my_uid is not None' in app_src and "(r.me ? ' me' : '')" in page, "own row highlight in roster"
print("check_tour: ok")
