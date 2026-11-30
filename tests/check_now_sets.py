"""Set for the player's own levels and the weak-account hint (13.10.2026): wiring checks."""
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")
page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
for name in ("function dkNowPool()", "function dkNowSets(n)", "function dkNowBlock()", "function dkWeakBanner()"):
    assert name in page, name
assert "if (lv.some(x => !x)) return null;" in page and "if (!sc) return;" in page, "no deck with a missing card"
assert "dkOwn.evo.get(id)" in page, "evolutions only if unlocked"
assert "dkNowBlock() + '<div class=\"section-title\">'" in page, "now-set above the upgrade plan"
assert "+ (dkSeason.world ? '' : dkWeakBanner())" in page, "hint in the meta tab"
assert "data-nowshare" in page and "data-nowcraft" in page and "data-gomine" in page
for key in ("d_now_title", "d_now_note", "d_weak_note", "d_weak_go"):
    assert page.count(key + ":") == 2, key
print("check_now_sets: ok")
