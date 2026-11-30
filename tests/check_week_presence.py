"""Пропуски колод за минулий тиждень: норма — за цілі бойові дні в клані (clan_bot/week_presence.py, 06.10.2026).

Стережемо (справжні випадки Family Ukraine, тиждень 136-4): прийшов і пішов посеред бойових днів — норма 0;
пішов на 2-й день — норма 4; у складі без подій — 16; пішов у вересні — того тижня його «не було» (seen=False);
вийшов за 13 хв до кінця й повернувся — у звіті як усі (перевірка в sync_cw); подій немає й не в складі — None.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import week_presence as wp  # noqa: E402

END = 1_000_000_000
D = 86400
START = END - 7 * D
C = "GQ9VJUCU"


def ev(tag, typ, ts):
    return {"tag": tag, "clan_tag": C, "type": typ, "ts": ts}


events = [
    ev("NEITER", "join", END - 3.5 * D), ev("NEITER", "leave", END - 3.1 * D),        # півдня в клані
    ev("CHYNA", "join", END - 30 * D), ev("CHYNA", "leave", END - 2.9 * D),           # пішов на 2-й день
    ev("JOE", "leave", END - 26 * D),                                                 # пішов у вересні
    ev("TSAP", "join", END - 2.85 * D),                                               # прийшов посеред 2-го дня
    ev("ARIS", "join", END - 6 * D), ev("ARIS", "leave", END - 0.01 * D), ev("ARIS", "return", END + 0.01 * D),
    {"tag": "NEITER", "clan_tag": "OTHER", "type": "join", "ts": END - 3.1 * D},     # чужий клан не плутаємо
]
p = wp.presence(events, C, "NEITER", False, START, END)
assert p == {"full_days": 0, "in_at_end": False, "seen": True}, p
p = wp.presence(events, C, "CHYNA", False, START, END)
assert p["full_days"] == 1 and not p["in_at_end"], p
assert wp.presence(events, C, "JOE", False, START, END)["seen"] is False
p = wp.presence(events, C, "TSAP", True, START, END)
assert p["full_days"] == 2 and p["in_at_end"], p
p = wp.presence(events, C, "ARIS", True, START, END)
assert p["full_days"] == 3 and not p["in_at_end"], p
assert wp.presence(events, C, "OLDIE", True, START, END) == {"full_days": 4, "in_at_end": True, "seen": True}
assert wp.presence(events, C, "GHOST", False, START, END) is None

src = open(os.path.join(ROOT, "clan_bot", "sync_cw.py"), encoding="utf-8").read()
assert 'not pr["in_at_end"] and t not in roster' in src, "повернувся до звіту — не «пішов»"
assert "min(cap, 4 * pr[\"full_days\"])" in src and "🚪 Пішли з клану до кінця тижня" in src
print("пропуски за цілі дні в клані: ok")
