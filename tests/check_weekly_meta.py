"""Щотижневий пост мети КВ у чат клану (clan_bot/weekly_meta.py).

Пост іде від імені бота в бойовий чат, тож стережемо те, що в проді видно
лише після шкоди:
- лише середа й лише вікно 12:00–12:30, і лише раз (позначка);
- застарілий знімок (>3 доби) — поста немає, а не «стара мета оновилась»;
- сети без повних колод пропускаються, але кнопка веде на СПРАВЖНЄ місце в знімку;
- параметр startapp — лише [A-Za-z0-9_-], і сторінка розбирає його як decks + S<N>;
- підпис до фото вміщається в 1024 символи;
- перемикач типово увімкнений і є в Налаштуваннях застосунку;
- планувальник ставить позначку ДО надсилання й чистить її разом з іншими.
"""
import io
import os
import re
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import weekly_meta  # noqa: E402
from clan_bot.clan_api import SETTINGS_BOOL_DEFAULTS, setting_enabled  # noqa: E402

# --- коли постити ----------------------------------------------------------------
wed = datetime(2026, 9, 16, 12, 0)
assert weekly_meta.is_due(wed, False)
assert weekly_meta.is_due(wed.replace(minute=29), False)
assert not weekly_meta.is_due(wed.replace(minute=30), False), "вікно лише пів години"
assert not weekly_meta.is_due(wed.replace(hour=11, minute=59), False)
assert not weekly_meta.is_due(wed, True), "удруге того ж дня"
assert not weekly_meta.is_due(datetime(2026, 9, 17, 12, 5), False), "четвер"

# --- перемикач ---------------------------------------------------------------------
assert SETTINGS_BOOL_DEFAULTS.get(weekly_meta.SETTING) is True
assert setting_enabled({}, weekly_meta.SETTING)
assert not setting_enabled({weekly_meta.SETTING: False}, weekly_meta.SETTING)

# --- відбір сетів --------------------------------------------------------------------
now = 1_800_000_000


def deck(base):
    return {"ids": list(range(base, base + 8)), "evo": [[base, 1]], "uses": 5, "wins": 3, "decided": 5}


full = lambda n: {"tag": f"T{n}", "name": f"Гравець {n} 🔥", "wins": 20 - n, "decided": 30, "uses": 40,  # noqa: E731
                  "decks": [deck(26000000 + n * 100 + k * 10) for k in range(4)]}
broken = {"tag": "BAD", "name": "x", "wins": 99, "decided": 99, "decks": [deck(1), {"ids": [1, 2]}]}
ranked = {"generated": now - 3600, "war_sets": [full(1), broken, full(2), full(3), full(4)]}

sets = weekly_meta.top_sets(ranked, now=now)
assert [s["tag"] for s in sets] == ["T1", "T2", "T3"], sets
assert [s["_wi"] for s in sets] == [0, 2, 3], "кнопка має вести на місце в знімку, а не на номер у пості"
assert weekly_meta.top_sets(dict(ranked, generated=now - 4 * 24 * 3600), now=now) == [], "застарілий знімок"
assert weekly_meta.top_sets({}, now=now) == []
assert weekly_meta.top_sets({"generated": now, "war_sets": [broken]}, now=now) == []

# --- підпис -------------------------------------------------------------------------
for lang in ("uk", "en"):
    cap = weekly_meta.caption(sets, lang)
    assert len(cap) <= 1024, len(cap)
    assert "🔥" not in cap.split("\n\n", 2)[-1], "емодзі з ніка мали вирізатись"
    assert ("Сет 3" if lang == "uk" else "Set 3") in cap
uk = weekly_meta.caption(sets, "uk")
assert not re.search(r"[ыэъё]", uk, re.I), "російські літери"
assert "⬆ Моя прокачка" in uk and "⬆ My levels" in weekly_meta.caption(sets, "en"), "підказка про прокачку"
# Нік ієрогліфами: у тексті — як є, на картинці (шрифт без ієрогліфів) — тег (16.09.2026: був «?»)
cjk = {"name": "屠殺者", "tag": "UYQYLG"}
assert weekly_meta.caption_name(cjk) == "屠殺者"
assert weekly_meta.image_name(cjk) == "#UYQYLG"
assert weekly_meta.caption_name({"name": "Yamal✖️Waguri"}) == "YamalWaguri", "емодзі вирізаються"
assert weekly_meta.caption_name({"name": "🔥", "tag": "ABC"}) == "#ABC"
assert "Гравець 1</a> · сила " in uk and " · 19–11" in uk and 'href="https://royaleapi.com/player/T1"' in uk, uk
assert weekly_meta.power_text({"wins": 19, "decided": 30}) == "63%", "без оцінки — відсоток, як доти"

# --- кнопки ----------------------------------------------------------------------------
from clan_bot import handlers_commands  # noqa: E402

handlers_commands._BOT_USERNAME_CACHE["value"] = "prostir_bot"
assert weekly_meta.keyboard(-1001700000001, "uk", "", sets) is None, "без імені бота кнопок немає"
kb = weekly_meta.keyboard(-1001700000001, "uk", "prostir_bot", sets)
btns = kb.keyboard[0]
assert [b.text for b in btns] == ["🃏 Сет 1", "🃏 Сет 2", "🃏 Сет 3"]
params = [b.url.split("startapp=", 1)[1] for b in btns]
assert params == ["cn1001700000001_decks_S1", "cn1001700000001_decks_S3", "cn1001700000001_decks_S4"], params
assert all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", p) for p in params)
assert all(b.url.startswith("https://t.me/prostir_bot?startapp=") for b in btns)

# --- картинка -------------------------------------------------------------------------
try:
    from PIL import Image
except ImportError:
    Image = None
if Image is not None:
    idx = {"cols": 4, "w": 50, "h": 60, "index": {}}
    sprite = Image.new("RGBA", (200, 60 * 20), (200, 40, 40, 255))
    n = 0
    for s in sets:
        for d in s["decks"]:
            for cid in d["ids"]:
                idx["index"][f"{cid}:0"] = n % 80
                n += 1
    buf = io.BytesIO()
    sprite.save(buf, "PNG")
    png = weekly_meta.render(sets, "uk", buf.getvalue(), idx)
    im = Image.open(io.BytesIO(png))
    assert im.size[0] == weekly_meta.W and 600 < im.size[1] < 1600, im.size

    class Bot:
        def __init__(self):
            self.photos, self.texts = [], []

        def send_photo(self, chat_id, photo, caption=None, reply_markup=None, **kw):
            self.photos.append((chat_id, caption, reply_markup))

        def send_message(self, chat_id, text, reply_markup=None, **kw):
            self.texts.append((chat_id, text))

    calls = []
    real_build = weekly_meta.build
    weekly_meta.build = lambda lang, now=None: (calls.append(lang) or (png, weekly_meta.caption(sets, lang), sets))
    bot, cache = Bot(), {}
    assert weekly_meta.post(bot, -101, "uk", "prostir_bot", cache=cache)
    assert weekly_meta.post(bot, -102, "uk", "prostir_bot", cache=cache)
    assert weekly_meta.post(bot, -103, "en", "prostir_bot", cache=cache)
    assert calls == ["uk", "en"], "картинку малюємо раз на мову за прохід"
    assert len(bot.photos) == 3 and not bot.texts
    weekly_meta.build = lambda lang, now=None: (None, None, [])
    assert not weekly_meta.post(Bot(), -101, "uk", "prostir_bot"), "порожній знімок — поста немає"
    weekly_meta.build = real_build

# --- планувальник і сторінка ----------------------------------------------------------
sched = open(os.path.join(ROOT, "clan_bot", "scheduler.py"), encoding="utf-8").read()
assert '"weekly_meta_fired")' in sched, "позначки мають чиститись prune_fired_flags"
i_flag = sched.index("fired_meta[meta_key] = True")
i_post = sched.index("weekly_meta.post(")
assert i_flag < i_post, "позначка має ставитись ДО надсилання"
assert 'db["weekly_meta_fired"] = fired_meta' in sched

page = open(os.path.join(ROOT, "miniapp", "static", "index.html"), encoding="utf-8").read()
assert "['weekly_meta_post', 'f_weekly_meta', 'f_weekly_meta_d']" in page, "перемикача немає в Налаштуваннях"
assert page.count("f_weekly_meta:") == 2 and page.count("weekly_meta_post: '") == 2, "підписи uk/en і довідка"
assert "want === 'decks' && /^S\\d{1,2}$/.test(wantPlayer)" in page
assert "data-' + (attr || 'wset') + '=\"' + x._wi" in page   # 14.10.2026: той самий рядок і для «Топ 100»

# --- джерело з 17.09.2026: КВ-сети «Мети КВ»; з 07.10 — три найсильніші, 👑 лише значок ---------------------------------
def _ms(tag, ult=False, rank=None, decks=4):
    return {"tag": tag, "name": tag, "wins": 30, "decided": 40, "ult": ult, "top_rank": rank,
            "decks": [{"ids": list(range(k * 8, k * 8 + 8)), "evo": []} for k in range(decks)]}


_now = 1_800_000_000
_arch = [{"ids": list(range(k * 8, k * 8 + 8)), "wins": 10, "decided": 20, "uses": 5, "share": 1.0} for k in range(4)]
_world = {"generated": _now, "arch": _arch,
          "war_sets": [_ms("A"), _ms("B", ult=True), _ms("C"), _ms("D", ult=True),
                       _ms("E", ult=True, rank=12), _ms("F", decks=3)]}
# 14.10.2026: сет із самоклепкою (колода поза метою) у пост середи не йде, хоч би який рахунок
_off = _ms("OFF")
_off["decks"][1] = {"ids": list(range(100, 108)), "evo": []}
_off["wins"] = 40
assert "OFF" not in [x["tag"] for x in weekly_meta.meta_sets(dict(_world, war_sets=[_off] + _world["war_sets"]), now=_now)]
_picked = weekly_meta.meta_sets(_world, now=_now)
assert [x["tag"] for x in _picked] == ["A", "B", "C"], "три найсильніші, як у застосунку — 👑 не підіймаємо"
assert [x["_wi"] for x in _picked] == [0, 1, 2] and all(x["_src"] == "meta" for x in _picked)
_world2 = dict(_world, war_sets=[_ms("A", decks=3), _ms("B", ult=True), _ms("C"), _ms("D")])
assert [x["tag"] for x in weekly_meta.meta_sets(_world2, now=_now)] == ["B", "C", "D"], "неповний сет пропускаємо"
assert weekly_meta.meta_sets(dict(_world, generated=_now - 4 * 86400), now=_now) == [], "старий знімок"
assert weekly_meta.meta_sets({"generated": _now, "arch": _arch, "war_sets": [_ms("F", decks=3)]}, now=_now) == []
_cap = weekly_meta.caption(_picked, "uk")
assert "топ-кланів КВ" in _cap and "👑" in _cap
assert "🏆#12" in weekly_meta.caption(weekly_meta.meta_sets(dict(_world, war_sets=[_ms("E", ult=True, rank=12)] * 3), now=_now), "uk")
import clan_bot.handlers_commands as _hc  # noqa: E402

_hc.build_startapp_param = lambda chat, tab, extra: f"x_{tab}_{extra}"
_kb = weekly_meta.keyboard(-100, "uk", "prostir_bot", _picked).to_dict()
_urls = [b["url"] for row in _kb["inline_keyboard"] for b in row]
assert _urls[0].endswith("x_decks_M1") and _urls[2].endswith("x_decks_M3"), _urls
_kb2 = weekly_meta.keyboard(-100, "uk", "prostir_bot", [dict(_ms("R"), _wi=0)]).to_dict()
assert _kb2["inline_keyboard"][0][0]["url"].endswith("x_decks_S1"), "сети рейтингу — як доти, S"
_wm = open(os.path.join(ROOT, "clan_bot", "weekly_meta.py"), encoding="utf-8").read()
assert 'sets = post_sets(world, now=now) or top_sets(ranked, now=now, arch=world.get("arch"))' in _wm
assert r"want === 'decks' && /^M\d{1,3}$/.test(wantPlayer)" in page and "[data-cset=" in page

print("щотижневий пост мети: вікно, свіжість, кнопки на місце в знімку, підпис, перемикач — усі перевірки пройдено")

# --- 14.10.2026: пост середи — 2 сети топ-100 + найсильніший метовий; менше топ-100 — добираємо метою ---------
_t100 = {"generated": _now, "sets": [dict(_ms("T1"), top100_n=11), dict(_ms("T2"), top100_n=1), dict(_ms("T3"))]}
_ps = weekly_meta.post_sets(_world, now=_now, t100=_t100)
assert [x["tag"] for x in _ps] == ["T1", "T2", "A"] and [x["_src"] for x in _ps] == ["t100", "t100", "meta"], _ps
assert [weekly_meta.set_param(x, i + 1) for i, x in enumerate(_ps)] == ["T1", "T2", "M1"]
_c = weekly_meta.caption(_ps, "uk")
assert "🏆 топ-100 ×11" in _c and "2 сети гравців, які фінішували в топ-100 світу" in _c, _c
_one = weekly_meta.post_sets(_world, now=_now, t100=dict(_t100, sets=_t100["sets"][:1]))
assert [x["tag"] for x in _one] == ["T1", "A", "B"], "один топ-100 — решта з мети"
assert [x["tag"] for x in weekly_meta.post_sets(_world, now=_now, t100={})] == ["A", "B", "C"], "без топ-100 — як доти"
_old = dict(_t100, generated=_now - 4 * 86400)
assert [x["_src"] for x in weekly_meta.post_sets(_world, now=_now, t100=_old)] == ["meta"] * 3, "старий топ-100 — не беремо"
print("пост: 2 сети топ-100 + мета — ok")
