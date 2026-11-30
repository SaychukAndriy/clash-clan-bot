"""
Картка «Що ще налаштувати» у Налаштуваннях застосунку (15.09.2026).

Щойно підключений клан формально працює, але наполовину: без годин бот не
нагадує сам, без прив'язок нікого не тегне, без чату соруків службові звіти
сиплються в загальний чат. Людина про це не знає, поки щось не «не спрацює».

Тут лише факти з бази, без запитів до гри: картку малюють на кожне відкриття
Налаштувань. Порядок пунктів — від того, що ламає роботу, до поради.
"""

LINKED_OK_SHARE = 0.8   # від 80% прив'язаних пункт зникає: решта — новенькі й «без TG»


def _norm(tag):
    return str(tag or "").strip().lstrip("#").upper()


def setup_status(db, tag, conf):
    """
    {"items": [{"id", ...}], "linked": n, "roster": m}.

    id: cw_hours · def_hours · linked · staff_chat. Порожній items — налаштовано.
    """
    from .clan_api import setting_enabled

    tag = _norm(tag)
    conf = conf or {}
    roster = [p for p in (db.get("players") or {}).values()
              if p and p.get("in_clan") and _norm(p.get("clan_tag")) == tag]
    linked = sum(1 for p in roster if p.get("telegram_user_id"))
    items = []
    if setting_enabled(conf, "auto_check_enabled") and not (conf.get("cw_check_hours") or []):
        items.append({"id": "cw_hours"})
    if setting_enabled(conf, "auto_defense_enabled") and not (conf.get("defense_hours") or []):
        items.append({"id": "def_hours"})
    if roster and linked < LINKED_OK_SHARE * len(roster):
        items.append({"id": "linked", "n": linked, "of": len(roster)})
    main, log = conf.get("main_chat_id"), conf.get("log_chat_id")
    if main and (not log or str(log) == str(main)):
        items.append({"id": "staff_chat"})
    return {"items": items, "linked": linked, "roster": len(roster)}
