"""send_photo_retry: IMAGE_PROCESS_FAILED від Telegram → друга спроба JPEG, третя — файлом (22.11.2026).

Того дня /cw_stats Family Ukraine впав із IMAGE_PROCESS_FAILED, хоча картинка була звичайна (2286×1350 PNG).
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
from PIL import Image  # noqa: E402

from clan_bot import sync_cw  # noqa: E402


class Fake:
    def __init__(self, fail_photos):
        self.fail, self.calls = fail_photos, []

    def send_photo(self, chat_id, f, **kw):
        data = f.read()
        self.calls.append(("photo", data[:3]))
        if len(self.calls) <= self.fail:
            raise Exception("Error code: 400. Description: Bad Request: IMAGE_PROCESS_FAILED")
        return "ok-photo"

    def send_document(self, chat_id, f, **kw):
        self.calls.append(("doc", f.name))
        return "ok-doc"


buf = io.BytesIO()
Image.new("RGBA", (40, 20), (10, 20, 30, 128)).save(buf, "PNG")

orig = sync_cw.bot
try:
    sync_cw.bot = Fake(0)
    assert sync_cw.send_photo_retry(1, io.BytesIO(buf.getvalue()), caption="x") == "ok-photo"
    assert sync_cw.bot.calls == [("photo", b"\x89PN")]

    sync_cw.bot = Fake(1)
    assert sync_cw.send_photo_retry(1, io.BytesIO(buf.getvalue()), caption="x") == "ok-photo"
    assert sync_cw.bot.calls[1] == ("photo", b"\xff\xd8\xff"), "друга спроба — JPEG"

    sync_cw.bot = Fake(2)
    assert sync_cw.send_photo_retry(1, buf.getvalue(), caption="x") == "ok-doc"
    assert sync_cw.bot.calls[-1] == ("doc", "cw.png"), "третя — файлом"

    class Other(Fake):
        def send_photo(self, chat_id, f, **kw):
            raise Exception("Error code: 403. Forbidden: bot was kicked")

    sync_cw.bot = Other(0)
    try:
        sync_cw.send_photo_retry(1, buf.getvalue())
        raise AssertionError("інші помилки не ковтаємо")
    except Exception as e:
        assert "403" in str(e)
finally:
    sync_cw.bot = orig
print("ok")
