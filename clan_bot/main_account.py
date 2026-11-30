"""
⭐ Основний акаунт (12.10.2026, власник: «просить і там і там відіграти, а йому треба лише з основного»).

Людина з акаунтами в РІЗНИХ кланах (на 12.10.2026 — 6 із 11 «багатоакаунтних») отримувала все двічі: особисті
нагадування КВ по кожному акаунту, тег у чаті кожного клану, /remind від соруків обох кланів, «Тиждень гравця»
й «План на війну» по кожному. Тепер людина сама обирає «⭐ основний» (профіль → «Мої акаунти»), і по
НЕОСНОВНИХ бот мовчить: ні особистих нагадувань, ні /remind, ні тегу в чаті (у списку боржників акаунт
лишається — клан бачить, що він не відіграв), звіт і план — лише по основному.

Поки людина нічого не обрала — усе як доти. Зберігається `db["main_account"][uid] = ТЕГ`; пише бот (заявка
застосунку `main_account_set`, власність перевіряється заново). Відв'язала основний — вибір просто не діє.
"""

KEY = "main_account"


def _norm(t):
    return str(t or "").lstrip("#").strip().upper()


def _owned(dbx, uid):
    return {_norm(t) for t, p in (dbx.get("players") or {}).items()
            if p and p.get("in_clan") and str(p.get("telegram_user_id")) == str(uid)}


def get(dbx, uid):
    """Основний акаунт людини, якщо обраний і досі її (у складі клану бота); інакше None."""
    if not uid:
        return None
    tag = _norm((dbx.get(KEY) or {}).get(str(uid)))
    return tag if tag and tag in _owned(dbx, uid) else None


def is_secondary(dbx, uid, tag):
    """True — у людини обраний ІНШИЙ основний акаунт, тож про цей бот мовчить."""
    main = get(dbx, uid)
    return bool(main) and _norm(tag) != main


def set_main(dbx, uid, tag):
    """(ok, текст). Порожній тег — скинути вибір."""
    tag = _norm(tag)
    store = dbx.setdefault(KEY, {})
    if not tag:
        store.pop(str(uid), None)
        return True, "скинуто"
    if tag not in _owned(dbx, uid):
        return False, "це не твій акаунт у складі клану"
    store[str(uid)] = tag
    return True, tag
