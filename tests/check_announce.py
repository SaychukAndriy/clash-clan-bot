"""Оголошення власника: адресати без повторів, мови, закріплення, захист від дублів.

Розсилка йде від імені бота в бойові чати, тож тут стережемо саме те, що в
проді помітили б лише після шкоди:
- спільна приймальня альянсу — одне повідомлення, а не по одному на клан;
- людина з двома акаунтами — одне повідомлення в приват;
- хто заблокував бота — не пробуємо;
- у чат — мовою клану, у приват — мовою людини; порожній англійський — українською;
- закріплюємо лише в чатах кланів;
- той самий id удруге не розсилається.
"""
import json
import os
import sys
import tempfile
import time

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
seed = {
    "clans": {
        "AAA": {"tag": "AAA", "name": "A", "language": "uk", "main_chat_id": -101, "log_chat_id": -201,
                "reception_chat_id": -900},
        "BBB": {"tag": "BBB", "name": "B", "language": "en", "main_chat_id": -102, "log_chat_id": -202,
                "reception_chat_id": -900},
    },
    "players": {
        "P11": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 11},
        "P12": {"in_clan": True, "clan_tag": "BBB", "telegram_user_id": 11},   # другий акаунт тієї ж людини
        "P13": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 13},
        "P14": {"in_clan": True, "clan_tag": "AAA", "telegram_user_id": 14},   # заблокував бота
        "P15": {"in_clan": False, "clan_tag": "AAA", "telegram_user_id": 15},  # вийшов
        "P16": {"in_clan": True, "clan_tag": "ZZZ", "telegram_user_id": 16},   # не наш клан
    },
    "dm_unreachable": {"14": {"reason": "blocked"}, "13": {"reason": "no_dialog"}},
    "pm_ui_lang": {"13": "en"},
}
json.dump(seed, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot import announce, miniapp_queue as q  # noqa: E402
from clan_bot.templates_db import db  # noqa: E402

# load_db дописує типовий клан із конфігу — у перевірці лише наші два.
db["clans"] = {k: v for k, v in db["clans"].items() if k in seed["clans"]}

# --- перевірка заявки ---------------------------------------------------------
ok, err = announce.validate({"id": "a1", "text_uk": " Привіт ", "targets": ["clans", "boom"]})
assert err is None and ok["text_uk"] == "Привіт" and ok["targets"] == ["clans"]
for bad in ({"id": "a", "text_uk": "", "targets": ["clans"]},
            {"id": "a", "text_uk": "x", "targets": []},
            {"id": "", "text_uk": "x", "targets": ["clans"]},
            {"id": "a", "text_uk": "x" * 2001, "targets": ["clans"]}):
    assert announce.validate(bad)[0] is None, bad

# --- адресати -------------------------------------------------------------------
r = announce.recipients(db, ["clans", "staff", "reception"])
assert [c for c, _l, _k in r] == [-101, -201, -900, -102, -202], r
assert [l for c, l, _k in r if c == -102] == ["en"], "у чат — мовою клану"
pr = announce.recipients(db, ["private"])
assert sorted(c for c, _l, _k in pr) == [11, 13], pr
assert dict((c, l) for c, l, _k in pr)[13] == "en", "у приват — мовою людини"
aud = announce.audience(db)
assert (aud["clans"], aud["staff"], aud["reception"], aud["private"]) == (2, 2, 1, 2), aud
assert aud["private_no_dialog_known"] == 1

# --- розсилка -----------------------------------------------------------------


class Msg:
    def __init__(self, mid):
        self.message_id = mid


class FakeBot:
    def __init__(self, fail=()):
        self.sent, self.pinned, self.fail = [], [], set(fail)

    def send_message(self, chat_id, text, **kw):
        if chat_id in self.fail:
            raise RuntimeError("chat not found")
        self.sent.append((chat_id, text))
        return Msg(len(self.sent))

    def pin_chat_message(self, chat_id, message_id, **kw):
        if chat_id == -102:
            raise RuntimeError("not enough rights")
        self.pinned.append(chat_id)


req, _ = announce.validate({"id": "a2", "text_uk": "Оновлення", "text_en": "Update",
                            "targets": ["clans", "staff", "private"], "pin": True})
bot = FakeBot(fail={-202})
rep = announce.send(bot, db, req, pause=0)
texts = dict(bot.sent)
assert texts[-101] == "Оновлення" and texts[-102] == "Update" and texts[13] == "Update"
assert -202 not in texts and rep["sent"] == 5, rep
assert bot.pinned == [-101], "закріплювати лише в чатах кланів"
kinds = sorted(k for _c, k, _w in rep["failed"])
assert kinds == ["pin", "staff"], rep["failed"]
assert "Дійшло: 5" in announce.format_report(req, rep)

# Англійський текст порожній — усім українською.
req2, _ = announce.validate({"id": "a3", "text_uk": "Лише українською", "targets": ["clans"]})
bot2 = FakeBot()
announce.send(bot2, db, req2, pause=0)
assert all(t == "Лише українською" for _c, t in bot2.sent)

# --- через чергу: той самий id двічі не розсилається --------------------------
import clan_bot.config_runtime as cr  # noqa: E402

bot3 = FakeBot()
cr.bot = bot3
announce.PAUSE_SEC = 0
payload = {"id": "same-id", "text_uk": "Раз", "targets": ["clans"]}
q.enqueue("announce_send", payload)
assert q.drain() == 1
q.enqueue("announce_send", payload)
assert q.drain() == 0, "подвійне натискання розіслало вдруге"
# Розсилка йде окремим потоком: чекаємо, поки прийде звіт власнику (він останній).
for _ in range(100):
    if any("Оголошення розіслано" in t for _c, t in bot3.sent):
        break
    time.sleep(0.05)
assert any(x.get("id") == "same-id" and x.get("sent") == 2 for x in db.get("announce_log") or []),     db.get("announce_log")
chats = [c for c, _t in bot3.sent if c < 0]
assert sorted(chats) == [-102, -101], bot3.sent
assert any("Оголошення розіслано" in t for _c, t in bot3.sent), "звіт власнику не пішов"

# --- вибір кланів --------------------------------------------------------------
only_b = announce.recipients(db, ["clans", "staff", "reception", "private"], ["BBB"])
assert sorted(c for c, _l, _k in only_b) == [-900, -202, -102, 11], only_b
aud_b = announce.audience(db, ["BBB"])
assert (aud_b["clans"], aud_b["private"]) == (1, 1), aud_b
v, _ = announce.validate({"id": "c1", "text_uk": "x", "targets": ["clans"], "clans": ["#bbb", "../x", 5]})
assert v["clans"] == ["BBB"], v["clans"]

# --- фото ---------------------------------------------------------------------
announce.PHOTO_DIR = __import__("pathlib").Path(work) / "announce"
assert announce.save_photo(b"")[0] is None
assert announce.save_photo(b"not an image at all")[0] is None
assert announce.photo_path("../../etc/passwd") is None
v, err = announce.validate({"id": "c2", "text_uk": "x", "targets": ["clans"], "photo": "0" * 24})
assert v is None and "фото" in err, "неіснуюче фото пропущено"
try:
    import io
    from PIL import Image
except ImportError:
    Image = None
if Image is not None:
    buf = io.BytesIO()
    Image.new("RGB", (3000, 1500), (200, 30, 30)).save(buf, "PNG")
    token, err = announce.save_photo(buf.getvalue())
    assert err is None and announce.photo_path(token).is_file()
    assert max(Image.open(announce.photo_path(token)).size) == 2048, "не зменшили"

    class PhotoMsg(Msg):
        def __init__(self, mid):
            super().__init__(mid)
            self.photo = [type("P", (), {"file_id": "FILE-1"})()]

    class PhotoBot(FakeBot):
        def __init__(self):
            super().__init__()
            self.photos = []

        def send_photo(self, chat_id, photo, caption=None, **kw):
            self.photos.append((chat_id, photo if isinstance(photo, str) else "UPLOAD", caption))
            return PhotoMsg(100 + len(self.photos))

    pr, _ = announce.validate({"id": "c3", "text_uk": "З фото", "targets": ["clans"], "photo": token,
                               "pin": True})
    pbot = PhotoBot()
    rep = announce.send(pbot, db, pr, pause=0)
    assert rep["sent"] == 2 and not pbot.sent, "короткий текст має йти підписом, без окремого повідомлення"
    assert pbot.photos[0][1] == "UPLOAD" and pbot.photos[1][1] == "FILE-1", "фото вантажилось удруге"
    assert pbot.photos[0][2] == "З фото"

    long_req, _ = announce.validate({"id": "c4", "text_uk": "д" * 1500, "targets": ["clans"],
                                     "photo": token, "clans": ["AAA"], "pin": True})
    lbot = PhotoBot()
    rep = announce.send(lbot, db, long_req, pause=0)
    assert lbot.photos[0][2] is None and lbot.sent == [(-101, "д" * 1500)], "довгий текст — окремим повідомленням"
    assert rep["pinned"] == 1

print("оголошення: адресати без повторів, мови, закріплення, без дублів, вибір кланів, фото")
