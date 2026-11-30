"""Підтримка автора замість Pro (clan_bot/support.py), 27.09.2026.

Стережемо:
- підтримка НІЧОГО не вмикає: список тих, хто підтримав, читає лише сам support.py (і звіт власнику) —
  інакше це знову плата за функції, яку забороняє Fan Content Policy;
- екран: зірки, банка (коли задана), автор; без слова «Pro» і без цін;
- оплата зірками записується, питаємо згоду; на сторінці подяки — лише ті, хто погодився, і без сум;
- команди власника: банка, спонсор, ручна подяка; спонсор доїжджає в пост мети тижня;
- /paysupport є (Telegram вимагає його від ботів, що приймають зірки).
"""
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
work = tempfile.mkdtemp()
os.environ["DB_FILE"] = os.path.join(work, "db.json")
json.dump({}, open(os.environ["DB_FILE"], "w"))

from clan_bot import support as sp  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

OWNER = sp.OWNER_ID
sent, invoices, answers, published = [], [], [], []


class FakeBot:
    def send_message(self, chat, text, **kw):
        sent.append((chat, text, kw.get("reply_markup")))

    def send_invoice(self, *a, **kw):
        invoices.append(a)

    def answer_callback_query(self, *a, **kw):
        answers.append(a)

    def edit_message_reply_markup(self, *a, **kw):
        pass


sp.bot = FakeBot()
sp.save_db = lambda d: None
sp.publish_thanks = lambda: published.append(sp.thanks_names()) or "https://telegra.ph/thanks"


def btns(markup):
    d = markup.to_dict() if markup else {"inline_keyboard": []}
    return [(b["text"], b.get("callback_data") or b.get("url")) for row in d["inline_keyboard"] for b in row]


# --- екран ------------------------------------------------------------------------------------------
text, kb = sp.screen("uk")
# 12.10.2026 (власник): «безкоштовно» не наголошуємо — мотивуємо писати автору. Добровільність лишається:
# Fan Content Policy — підтримка не може виглядати як плата за функції.
assert "безкоштовн" not in text and "Pro" not in text and "$" not in text, text
assert "добровільно" in text and "@mc_ny" in text, "добровільно + контакт автора"
# Зірки поки вимкнено (27.09.2026): підтримка — напряму автору, його кнопка перша й синя.
assert sp.STARS_ENABLED is False
assert not [c for _t, c in btns(kb) if str(c).startswith("sup_star_")], "кнопок зірок немає"
assert any(c == sp.author_url() for _t, c in btns(kb)), "контакт автора є завжди"
assert "напряму" in text and "@mc_ny" in text
sp.STARS_ENABLED = True
assert [c for _t, c in btns(sp.screen("uk")[1]) if str(c).startswith("sup_star_")] == [f"sup_star_{n}" for n in sp.STAR_AMOUNTS]
sp.STARS_ENABLED = False
# Банка автора — типова (27.09.2026): синя й перша, поруч копіювання номера картки банки.
first = kb.to_dict()["inline_keyboard"][0][0]
assert first.get("url") == sp.DEFAULT_JAR_URL and first.get("style") == "primary", first
copy = kb.to_dict()["inline_keyboard"][1][0]
assert copy.get("copy_text") == {"text": sp.JAR_CARD.replace(" ", "")}, copy
assert sp.JAR_CARD in text, "номер картки видно й текстом"
# Гайди не розходяться з банкою в коді.
for _f in ("clan_bot/guide_content.py", "clan_bot/longread.py"):
    _g = open(os.path.join(ROOT, _f), encoding="utf-8").read()
    assert sp.DEFAULT_JAR_URL.split("//")[1] in _g and sp.JAR_CARD in _g, _f
assert any(c == sp.author_url() for _t, c in btns(kb)), "контакт автора"

# --- команди власника -------------------------------------------------------------------------------


class Chat:
    type = "private"
    id = OWNER


class U:
    def __init__(self, uid, username=None, first_name="X"):
        self.id, self.username, self.first_name, self.language_code = uid, username, first_name, "uk"


class Msg:
    def __init__(self, uid, text):
        self.chat, self.from_user, self.text = Chat(), U(uid), text


assert sp._owner_private(Msg(OWNER, "/sponsor"))
assert not sp._owner_private(Msg(OWNER + 1, "/sponsor")), "команди власника — лише власнику"
sp.jar_cmd(Msg(OWNER, "/support_jar https://send.monobank.ua/jar/abc"))
assert sp.jar_url() == "https://send.monobank.ua/jar/abc"
assert any("Банка" in t for t, _c in btns(sp.screen("uk")[1])), "банка з'явилась на екрані"
sp.jar_cmd(Msg(OWNER, "/support_jar off"))
assert sp.jar_url() is None
assert sp.jar_card() is None and not any("картки" in t for t, _c in btns(sp.screen("uk")[1])), "немає банки — немає й картки"
_t0, _k0 = sp.screen("uk")
assert _k0.to_dict()["inline_keyboard"][0][0].get("style") == "primary", "без банки синя — «Написати автору»"
sp.jar_cmd(Msg(OWNER, "/support_jar default"))
assert sp.jar_url() == sp.DEFAULT_JAR_URL
sp.sponsor_cmd(Msg(OWNER, "/sponsor Кав'ярня «Ліга» | https://example.com"))
assert sp.sponsor() == {"text": "Кав'ярня «Ліга»", "url": "https://example.com"}
sp.sponsor_cmd(Msg(OWNER, "/sponsor без посилання"))
assert sp.sponsor()["url"] == "https://example.com", "поганий формат нічого не ламає"

# Спонсор доїжджає в пост мети тижня рядком і кнопкою; без спонсора пост як доти.
from clan_bot import weekly_meta as wm  # noqa: E402

t2, kb2 = wm._with_sponsor("Мета тижня", None, "uk")
assert t2.endswith("🤝 Партнер тижня: Кав'ярня «Ліга»") and btns(kb2) == [("🤝 Кав'ярня «Ліга»", "https://example.com")]
sp.sponsor_cmd(Msg(OWNER, "/sponsor off"))
assert wm._with_sponsor("Мета тижня", None, "uk") == ("Мета тижня", None)

# --- зірки й згода ----------------------------------------------------------------------------------
sp.send_invoice(555, 100, "uk")
assert invoices[-1][5] == "XTR" and invoices[-1][3] == "sup_100", invoices[-1]


class Pay:
    invoice_payload, total_amount = "sup_100", 100


class PayMsg:
    def __init__(self, uid, username):
        self.from_user, self.successful_payment = U(uid, username, "Петро"), Pay()


sp.on_paid(PayMsg(555, "petro"))
assert db["supporters"]["555"]["items"][-1]["stars"] == 100
thank = [s for s in sent if s[0] == 555][-1]
assert "Дякую" in thank[1] and [c for _t, c in btns(thank[2])] == ["sup_show_1", "sup_show_0"], "питаємо згоду"
assert any(c == OWNER and "⭐ 100" in t for c, t, _m in sent), "власник дізнається"
assert sp.thanks_names() == [], "до згоди — нікого на сторінці"


class Call:
    def __init__(self, uid, data):
        self.id, self.data, self.from_user = "1", data, U(uid)
        self.message = type("M", (), {"chat": type("C", (), {"id": uid})(), "message_id": 1})()


sp.on_consent(Call(555, "sup_show_1"))
assert sp.thanks_names() == ["@petro"] and published[-1] == ["@petro"]
sp.on_paid(PayMsg(556, None))
sp.on_consent(Call(556, "sup_show_0"))
assert sp.thanks_names() == ["@petro"], "хто відмовився — анонімно"
sp.thanks_cmd(Msg(OWNER, "/thanks Оля з банки"))
assert sp.thanks_names() == ["@petro", "Оля з банки"]
flat = json.dumps(sp.thanks_blocks(), ensure_ascii=False)
assert "100" not in flat and "⭐" not in flat, "без сум: подяка, а не рейтинг"

# --- головне правило: підтримка нічого не вмикає ---------------------------------------------------
readers = []
for dirpath, _d, files in os.walk(os.path.join(ROOT, "clan_bot")):
    for f in files:
        if f.endswith(".py") and f != "support.py":
            src = open(os.path.join(dirpath, f), encoding="utf-8").read()
            if re.search(r"supporters\(|SUPPORTERS|\"supporters\"", src):
                readers.append(f)
assert set(readers) <= {"support_cycle.py"}, f"список підтримки читає ще хтось: {readers}"

src = lambda f: open(os.path.join(ROOT, f), encoding="utf-8").read()  # noqa: E731
assert 'commands=["paysupport"]' in src("clan_bot/support.py")
assert "from . import support  # noqa" in src("clan_bot/handlers_commands.py"), "обробники зареєстровано"
assert not os.path.exists(os.path.join(ROOT, "clan_bot", "plan.py")), "тарифи прибрано 06.10.2026"
assert 'CONTACT = "@mc_ny"' in src("clan_bot/support.py")

print("підтримка автора: ok")
