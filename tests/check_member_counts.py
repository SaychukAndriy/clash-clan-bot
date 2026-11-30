"""Кількість гравців одразу після назви клану — у привітанні приймальні й у /alliance_week (07.10.2026)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot.handlers_messages import _reception_clan_block  # noqa: E402

b = _reception_clan_block("🇺🇦 #1 Family Ukraine", "#GQ9VJUCU", 3200, "CL 1800+", show_cw=True, members=47)
assert b.startswith("🔗 <a href='https://royaleapi.com/clan/GQ9VJUCU'>🇺🇦 #1 Family Ukraine</a> · 👥 47/50 — 3200 CW"), b
assert "👥" not in _reception_clan_block("Academy", "#X", None, "будь-хто", show_cw=False), "не знаємо — не пишемо"

src = open(os.path.join(ROOT, "clan_bot", "alliance_weekly_report.py"), encoding="utf-8").read()
assert 'count = f" · 👥 {row.members}/50" if row.members is not None else ""' in src
assert 'row.members = int(info["members"])' in src
hm = open(os.path.join(ROOT, "clan_bot", "handlers_messages.py"), encoding="utf-8").read()
assert "show_cw=show, members=members)" in hm
print("кількість гравців біля назви клану: ok")
