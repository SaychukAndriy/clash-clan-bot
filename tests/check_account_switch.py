"""Обраний акаунт веде застосунок (28.09.2026).

Скарги: (1) акаунт, що перейшов між кланами альянсу, зникав із «Моїх акаунтів», поки новий клан не
синхронізувався, а спроба прив'язати його знову казала «уже твій» і лишала людину на місці;
(2) обрав у профілі другий акаунт — а «Колоди» показували картки першого.

Стережемо:
- `_acc_pref` приймає лише СВІЙ тег (у складі або прив'язаний, але поза кланами), чужий — ні;
- `_own_player_tag` спершу бере обраний акаунт;
- смужка «твій акаунт тепер у …» — про обраний акаунт;
- застосунок шле `acc=` з кожним запитом, перемикач акаунтів перемикає й клан, «уже твій» веде в профіль.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()


def cut(name):
    m = re.search(r"^def " + name + r"\(.*?(?=^\S)", app, re.S | re.M)
    assert m, name
    return m.group(0)


db = {
    "players": {
        "AAA": {"name": "Aristochka", "in_clan": True, "clan_tag": "CT", "telegram_user_id": 7},
        "GGG": {"name": "gay_nationalist", "in_clan": False, "clan_tag": "OLD", "telegram_user_id": 7},
        "ZZZ": {"name": "Чужий", "in_clan": True, "clan_tag": "BE", "telegram_user_id": 9},
    },
    "clans": {"CT": {"name": "Clash Team", "main_chat_id": -100}, "BE": {"name": "Black Eagles", "main_chat_id": -200}},
    "bot_instances": {"-100": "CT", "-200": "BE"},
}


class Req:
    def __init__(self, acc):
        self.query_params = {"acc": acc} if acc is not None else {}


ns = {"db": db, "normalize_tag": lambda t: str(t or "").lstrip("#").upper(),
      "player_tag_in_clan": lambda uid, clan: next(
          (t for t, p in db["players"].items() if p["telegram_user_id"] == uid and p["clan_tag"] == clan
           and p["in_clan"]), None)}
ns["_for_tag"] = lambda request, user_id: ""   # «для кого» перевіряє tests/check_for_who.py
for name in ("_ex_linked_tags", "_linked_accounts", "_acc_pref", "_home_hint"):
    exec(cut(name), ns)
src_own = cut("_own_player_tag").replace("from clan_bot import guest as _guest",
                                         "_guest = type('G', (), {'get_tags': staticmethod(lambda db, u: [])})")
exec(src_own, ns)

assert ns["_acc_pref"](Req("GGG"), 7) == "GGG", "свій, хоч і поза кланами зараз"
assert ns["_acc_pref"](Req("#aaa"), 7) == "AAA"
assert ns["_acc_pref"](Req("ZZZ"), 7) == "", "чужий тег не приймаємо"
assert ns["_acc_pref"](Req(None), 7) == "" and ns["_acc_pref"](None, 7) == ""
assert ns["_own_player_tag"](7, "CT", Req("GGG")) == "GGG", "обраний важливіший за акаунт у відкритому клані"
assert ns["_own_player_tag"](7, "CT", Req("")) == "AAA"
assert ns["_linked_accounts"](7)[0]["chat_id"] == "-100", "акаунт знає чат свого клану"

db["players"]["GGG"].update(in_clan=True, clan_tag="BE")
assert ns["_home_hint"](7, "-100", "GGG")["chat_id"] == "-200", "обраний акаунт у Black Eagles — запропонувати перейти"
assert ns["_home_hint"](7, "-100", "") is None, "без вибору — будь-який акаунт тут, усе гаразд"
assert ns["_home_hint"](7, "-200", "GGG") is None

assert 'out_tags = [t for t in _ex_linked_tags(uid) if t not in own_tags] if accounts else []' in app
assert '"accounts_out": accounts_out,' in app and "elif want and want in out_tags:" in app
assert app.count("_own_player_tag(user_id, tag, request)") == 3, "/api/myset, /api/deckcost, /api/my_cards"

html = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "+ (accTag ? '&acc=' + encodeURIComponent(accTag) : '')" in html, "обраний акаунт — з кожним запитом"
assert "async function pfUseAccount(tag)" in html and "pfUseAccount(n.dataset.acc);" in html
assert "if (r && r.status === 'same') { back(); return pfUseAccount(tag); }" in html, "«уже твій» — у профіль"
assert "concat(d.accounts_out || [])" in html and html.count("pf_acc_out:") == 2
print("перемикач акаунтів: ok")

# --- стара сторінка після деплою перезавантажується сама (28.09.2026) ---------------------------------
assert 'body = raw.replace(b"__PAGE_VER__", ver.encode())' in app and '"page": _page_ver(),' in app
assert html.count("__PAGE_VER__") == 1 and "const PAGE_VER = '__PAGE_VER__';" in html
assert "if (tried === d.page) return;" in html, "без нескінченних перезавантажень"
assert "if (!document.hidden) { updateFresh(); checkPageVersion(); }" in html
print("версія сторінки: ok")

# --- «Звіти» в новому клані без гонки — «Гонка ще не почалась», а не «API не відповів» (27.09.2026) ---
assert 'if clan_info_request(tag):' in app and '"no_race": True' in app
assert "debtors.no_race ? 'r_empty' : 'rep_training_t'" in html
print("звіти без гонки: ok")
