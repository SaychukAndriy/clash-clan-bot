"""
Клан допливав до фінішу раніше за 4-й день (30.09.2026).

Лодка клану — поле `fame` клану в поточній гонці (0…10 000; його ж бот показує в колонці «ЛОДКА»).
10 000 — фініш. У журналі гри за 10 тижнів видно: фініш завжди припадає рівно на закриття бойового дня
(лодка рухається тоді ж, разом із бонусом за місце), тож «фінішували за 3 дні» — це лодка 10 000 одразу
після закриття 3-го дня (Clash Team, Defenders, Clash_UA — траплялось).

Що далі робить бот (погоджено з користувачем 30.09.2026):
- раз пише в чат клану привітання «🏁 завершили КВ за N дні»;
- до кінця тижня мовчить: без автоперевірки з тегами й без нагадувань у приват;
- дні після фінішу не рахуються пропусками, а вогник 🔥 за них не рухається (заморожений);
- у /cw_stats свій клан підсвічено, біля лодки видно фініш.

Колізей (останній тиждень сезону) лодки не має — там `fame` клану це сума слави, і 10 000 нічого не значить.
"""
import time

STORE = "cw_finish"
FINISH_FAME = 10000
DAY_SEC = 24 * 3600


def _week(race_data):
    try:
        return int(race_data.get("periodIndex")) // 7
    except (TypeError, ValueError, AttributeError):
        return None


def boat(race_data, clan_norm, norm_tag):
    """Позиція лодки нашого клану в поточній гонці або None."""
    for c in (race_data or {}).get("clans") or []:
        if isinstance(c, dict) and norm_tag(c.get("tag") or "") == clan_norm:
            try:
                return int(c.get("fame") or 0)
            except (TypeError, ValueError):
                return None
    return None


def observe(db, clan_norm, race_data, game_day, norm_tag, now=None):
    """
    Один такт синхронізації. Повертає новий запис {"week", "section", "day", "ts", "until"}, коли фініш
    помічено ВПЕРШЕ за тиждень, інакше None. `game_day` — поточний бойовий день за лічильником гри:
    фініш стався при закритті попереднього, тож «за скільки днів» = game_day − 1.
    """
    now = int(now or time.time())
    if str((race_data or {}).get("periodType") or "").lower() != "warday" or not game_day:
        return None                         # тренування й колізей — лодки немає
    pos = boat(race_data, clan_norm, norm_tag)
    if pos is None or pos < FINISH_FAME:
        return None
    week = _week(race_data)
    store = db.setdefault(STORE, {})
    rec = store.get(clan_norm) or {}
    if week is not None and rec.get("week") == week:
        return None
    day = max(1, int(game_day) - 1)
    # Мовчимо до кінця тижня: решта бойових днів (4 − day) по добі від моменту, як помітили.
    rec = {"week": week, "section": (race_data or {}).get("sectionIndex"), "day": day, "ts": now,
           "until": now + max(0, 4 - day) * DAY_SEC}
    store[clan_norm] = rec
    return rec


def current(db, clan_norm, now=None):
    """Запис фінішу, поки він діє (до кінця тижня), або None."""
    rec = (db.get(STORE) or {}).get(clan_norm)
    if not rec:
        return None
    return rec if int(now or time.time()) < int(rec.get("until") or 0) else None


def quiet_now(db, clan_norm, now=None):
    """Чи бот зараз мовчить у цьому клані (фінішували, тиждень ще не скінчився)."""
    return current(db, clan_norm, now) is not None


def day_after_finish(db, clan_norm, section, day):
    """Чи цей бойовий день тижня `section` — уже після фінішу (не пропуск, вогник не рухається)."""
    rec = (db.get(STORE) or {}).get(clan_norm) or {}
    if not rec or section is None or rec.get("section") is None:
        return False
    try:
        return int(rec["section"]) == int(section) and int(day) > int(rec.get("day") or 4)
    except (TypeError, ValueError):
        return False


def _days_uk(n):
    return f"{n} {'день' if n == 1 else 'дні' if n in (2, 3, 4) else 'днів'}"


def congrats_text(name, day, lang="uk"):
    import html

    name = html.escape(str(name or ""))
    if lang == "en":
        return (f"🏁 <b>Congratulations, {name}!</b>\n\n"
                f"The clan finished the Clan War in {day} day{'s' if day != 1 else ''} — the boat is at the "
                "finish line. A great result 💪\n\n"
                "The remaining war day no longer matters, so the bot won't tag or remind anyone until the new "
                "week. Good luck in the next battles!")
    return (f"🏁 <b>Вітаємо, {name}!</b>\n\n"
            f"Клан завершив Кланову війну за {_days_uk(day)} — лодка вже на фініші. Ви показали чудовий "
            "результат 💪\n\n"
            "Решта бойового тижня вже нічого не змінює, тож бот не тегатиме й не нагадуватиме до нового "
            "тижня. Нехай щастить у наступних боях! 🇺🇦")
