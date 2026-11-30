"""
Хто й скільки бойових днів був у клані за тиждень гонки — з журналу вступів/виходів (archive member_events).

Навіщо (06.10.2026): riverracelog тримає в учасниках ВСІХ, хто за сезон бодай раз був у клані (104 проти 55
тих, хто грав). Звіт «Пропуски колод за минулий тиждень» доти вважав норму 16/16 кожному, хто має хоч одну
колоду, — і NeItER, що пробув у клані з 01.10 20:11 до 02.10 06:16, ставав «12/16 пропусків». А «не враховані»
тягнули всіх колишніх за сезон, хоча вони пішли ще у вересні.

Правило: норма = 4 колоди × бойові дні, які гравець ЦІЛКОМ провів у клані (був на початку дня й не виходив до
кінця). Хто пішов або прийшов посеред дня — той день не рахуємо: колоди дня в грі спільні для всіх кланів, він
міг зіграти їх деінде. Журнал веде облік з 30.07.2026: немає подій — стан не мінявся, і він = теперішній склад.
"""

DAY = 86400
IN_TYPES = ("join", "return")


def _events_for(events, clan_tag, tag):
    out = [e for e in events or [] if e.get("tag") == tag and e.get("clan_tag") == clan_tag
           and e.get("type") in IN_TYPES + ("leave",)]
    out.sort(key=lambda e: int(e.get("ts") or 0))
    return out


def presence(events, clan_tag, tag, in_roster_now, week_start, week_end, days=4):
    """
    {"full_days": N, "in_at_end": bool, "seen": bool} або None, коли сказати нічого не можна (подій немає, а
    в складі його зараз немає — тоді журнал про нього мовчить, старе правило).
    seen — був у клані бодай мить від week_start до week_end.
    """
    evs = _events_for(events, clan_tag, tag)
    if not evs:
        if not in_roster_now:
            return None
        return {"full_days": days, "in_at_end": True, "seen": True}
    state = evs[0]["type"] == "leave"          # до першої події — протилежне їй

    def at(ts):
        s = state
        for e in evs:
            if int(e["ts"]) > ts:
                break
            s = e["type"] in IN_TYPES
        return s

    def changed(a, b):
        return any(a < int(e["ts"]) < b for e in evs)

    full = 0
    for i in range(days):
        d0, d1 = week_end - (days - i) * DAY, week_end - (days - 1 - i) * DAY
        if at(d0) and not changed(d0, d1):
            full += 1
    seen = at(week_start) or any(week_start <= int(e["ts"]) <= week_end for e in evs)
    return {"full_days": full, "in_at_end": at(week_end), "seen": seen}
