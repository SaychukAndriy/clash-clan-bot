"""
Оголошення власника від імені бота: у чати кланів, чати соруків, приймальню
або в приват прив'язаним гравцям.

**За замовчуванням — у ГРУПИ, не в приват** (рішення користувача 14.09.2026).
6 кланів — це 6–12 повідомлень замість ~155 особистих: секунда замість хвилини,
жодного «не почав діалог із ботом», і бачать усі в чаті, навіть неприв'язані.
Приват — окремою галочкою для рідкісного важливого.

Запобіжники, без яких розсилку не запускаємо:
- лише власник бота (перевіряє застосунок, `_owner_ctx`);
- у застосунку — попередній перегляд і підтвердження з кількістю адресатів;
- заявка має id: той самий id вдруге не розсилається (подвійне натискання);
- у бота розсилка йде окремим потоком, щоб не стояла черга заявок, а звіт
  (кому дійшло, кому ні) приходить власнику в приват.

Мови: у чат — мовою клану, у приват — мовою, яку людина обрала. Англійський
текст порожній — усім українською. Автоперекладу немає свідомо.

Текст іде як є, без HTML-розмітки: власник пише звичайний текст, і випадкова
«<» не має ламати надсилання.

**Вибір кланів.** Порожній список — усі клани бота. Вибір діє на всі цілі:
чати кланів і соруків, приймальню (якщо вона прописана в обраному клані) і
приват — лише гравцям обраних кланів.

**Фото.** Застосунок завантажує картинку (`save_photo`: перекодовуємо в JPEG
до 2048 px — так відсікається будь-що, що лише прикидається картинкою), у
заявці — лише токен. Текст іде підписом, але в Telegram підпис до фото —
максимум 1024 символи: довший текст іде окремим повідомленням одразу після
фото, і закріплюється тоді саме текст. Фото вантажимо в Telegram один раз, далі
шлемо його file_id — не качаємо ту саму картинку в кожен чат.
"""
import io
import os
import re
import threading
import time
import uuid
from pathlib import Path

from .logging_config import module_logger

logger = module_logger(__name__)

TEXT_MAX = 2000
CAPTION_MAX = 1024
TARGETS = ("clans", "staff", "reception", "private")
PAUSE_SEC = 0.05
LOG_KEEP = 20

PHOTO_DIR = Path(__file__).resolve().parent.parent / "cache" / "announce"
PHOTO_MAX_BYTES = 8 * 1024 * 1024
PHOTO_SIDE = 2048
PHOTO_KEEP_SEC = 7 * 24 * 3600
_TOKEN_RE = re.compile(r"^[0-9a-f]{24}$")
_TAG_RE = re.compile(r"^[0-9A-Z]{3,15}$")


def photo_path(token):
    return PHOTO_DIR / f"{token}.jpg" if _TOKEN_RE.match(str(token or "")) else None


def save_photo(data):
    """
    Зберегти картинку для оголошення. Повертає (токен, None) або (None, причина).

    Перекодовуємо завжди: файл із телефона може бути HEIC-обгорткою, гіфкою чи
    чимось, що лише прикидається картинкою, — у Telegram піде звичайний JPEG.
    """
    if not data:
        return None, "порожній файл"
    if len(data) > PHOTO_MAX_BYTES:
        return None, "картинка більша за 8 МБ"
    try:
        from PIL import Image, ImageOps

        im = Image.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((PHOTO_SIDE, PHOTO_SIDE))
    except Exception:  # noqa: BLE001
        return None, "це не картинка, яку вдалося прочитати"
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for old in PHOTO_DIR.glob("*.jpg"):
        try:
            if now - old.stat().st_mtime > PHOTO_KEEP_SEC:
                old.unlink()
        except OSError:
            pass
    token = uuid.uuid4().hex[:24]
    tmp = PHOTO_DIR / f"{token}.tmp"
    im.save(tmp, "JPEG", quality=88, optimize=True)
    os.replace(tmp, photo_path(token))
    return token, None


def validate(payload):
    """(заявка, None) або (None, причина). Та сама перевірка в застосунку й у бота."""
    p = payload if isinstance(payload, dict) else {}
    text_uk = str(p.get("text_uk") or "").strip()
    text_en = str(p.get("text_en") or "").strip()
    if not text_uk:
        return None, "порожній текст"
    if len(text_uk) > TEXT_MAX or len(text_en) > TEXT_MAX:
        return None, f"текст довший за {TEXT_MAX} символів"
    targets = [t for t in (p.get("targets") or []) if t in TARGETS]
    if not targets:
        return None, "не обрано, куди надсилати"
    aid = str(p.get("id") or "").strip()
    if not aid or len(aid) > 40:
        return None, "немає id заявки"
    clans = sorted({str(t).strip().lstrip("#").upper() for t in (p.get("clans") or [])
                    if _TAG_RE.match(str(t).strip().lstrip("#").upper())})
    photo = str(p.get("photo") or "")
    if photo:
        path = photo_path(photo)
        if path is None or not path.is_file():
            return None, "фото не знайдено — завантаж його ще раз"
    return {"id": aid, "text_uk": text_uk, "text_en": text_en,
            "targets": sorted(set(targets)), "pin": bool(p.get("pin")),
            "clans": clans, "photo": photo}, None


def _text_for(lang, req):
    return req["text_en"] if lang == "en" and req.get("text_en") else req["text_uk"]


def recipients(db, targets, clans=None):
    """
    Список адресатів: [(chat_id, мова, що це)], без повторів.

    Приймальня спільна на весь альянс — один чат, хоч прописана в кожному клані.
    У приват — лише прив'язані гравці наших кланів, по одному разу на людину
    (два акаунти — одне повідомлення); тих, хто заблокував бота, пропускаємо.
    """
    from .clan_api import get_private_chat_ui_lang, normalize_tag

    out, seen = [], set()
    wanted = {str(t).upper() for t in (clans or [])}
    clans = {t: c for t, c in (db.get("clans") or {}).items() if not wanted or t in wanted}

    def add(chat_id, lang, kind):
        try:
            cid = int(chat_id)
        except (TypeError, ValueError):
            return
        if cid in seen:
            return
        seen.add(cid)
        out.append((cid, lang, kind))

    for tag, conf in clans.items():
        lang = (conf or {}).get("language") or "uk"
        if "clans" in targets and conf.get("main_chat_id"):
            add(conf["main_chat_id"], lang, "clan")
        if "staff" in targets and conf.get("log_chat_id"):
            add(conf["log_chat_id"], lang, "staff")
        if "reception" in targets and conf.get("reception_chat_id"):
            add(conf["reception_chat_id"], lang, "reception")
    if "private" in targets:
        blocked = {k for k, v in (db.get("dm_unreachable") or {}).items()
                   if (v or {}).get("reason") == "blocked"}
        for p in (db.get("players") or {}).values():
            if not p or not p.get("in_clan") or normalize_tag(p.get("clan_tag") or "") not in clans:
                continue
            uid = p.get("telegram_user_id")
            if not uid or str(uid) in blocked:
                continue
            add(uid, get_private_chat_ui_lang(uid), "private")
    return out


def audience(db, clans=None):
    """Скільки адресатів у кожної цілі — для панелі власника (без відправки)."""
    counts = {t: len(recipients(db, [t], clans)) for t in TARGETS}
    no_dialog = sum(1 for v in (db.get("dm_unreachable") or {}).values()
                    if (v or {}).get("reason") == "no_dialog")
    counts["private_no_dialog_known"] = no_dialog
    return counts


def already_sent(db, aid):
    return any(x.get("id") == aid for x in (db.get("announce_log") or []))


def remember(db, req, report=None):
    """
    Записати оголошення в журнал. Викликається ДВІЧІ: перед розсилкою (report
    порожній — «вже йде», щоб подвійне натискання не пройшло, поки перша
    розсилка ще в дорозі) і після — з підсумком.
    """
    log = [x for x in (db.get("announce_log") or []) if x.get("id") != req["id"]]
    entry = {"id": req["id"], "ts": int(time.time()), "targets": req["targets"],
             "text": req["text_uk"][:120]}
    if report is not None:
        entry.update(sent=report["sent"], failed=len(report["failed"]))
    log.append(entry)
    db["announce_log"] = log[-LOG_KEEP:]


def send(bot, db, req, pause=PAUSE_SEC):
    """Розіслати. Повертає звіт {sent, failed: [(chat_id, kind, причина)], pinned}."""
    report = {"sent": 0, "failed": [], "pinned": 0}
    photo_file = photo_path(req.get("photo")) if req.get("photo") else None
    photo_id = None   # після першого надсилання — file_id у Telegram
    for chat_id, lang, kind in recipients(db, req["targets"], req.get("clans")):
        text = _text_for(lang, req)
        try:
            if photo_file is not None:
                caption = text if len(text) <= CAPTION_MAX else None
                if photo_id:
                    pm = bot.send_photo(chat_id, photo_id, caption=caption)
                else:
                    with open(photo_file, "rb") as fh:
                        pm = bot.send_photo(chat_id, fh, caption=caption)
                    try:
                        photo_id = pm.photo[-1].file_id
                    except Exception:  # noqa: BLE001 — не вдалось узяти id: вантажимо щоразу
                        photo_id = None
                msg = pm if caption is not None else bot.send_message(
                    chat_id, text, disable_web_page_preview=True)
            else:
                msg = bot.send_message(chat_id, text, disable_web_page_preview=True)
            report["sent"] += 1
            if req.get("pin") and kind == "clan":
                try:
                    bot.pin_chat_message(chat_id, msg.message_id, disable_notification=False)
                    report["pinned"] += 1
                except Exception as e:  # noqa: BLE001 — немає права закріплювати
                    report["failed"].append((chat_id, "pin", str(getattr(e, "description", e))[:80]))
        except Exception as e:  # noqa: BLE001
            report["failed"].append((chat_id, kind, str(getattr(e, "description", e))[:80]))
        time.sleep(pause)
    return report


def format_report(req, report):
    lines = ["📣 Оголошення розіслано", "",
             f"✅ Дійшло: {report['sent']}"]
    if req.get("pin"):
        lines.append(f"📌 Закріплено в чатах кланів: {report['pinned']}")
    if report["failed"]:
        lines.append(f"⚠️ Не вдалося: {len(report['failed'])}")
        for chat_id, kind, why in report["failed"][:15]:
            lines.append(f"• {kind} {chat_id}: {why}")
        if len(report["failed"]) > 15:
            lines.append(f"…ще {len(report['failed']) - 15}")
    return "\n".join(lines)


def send_in_background(bot, db, req, owner_id, save_db):
    """Для черги заявок: окремий потік, звіт — власнику."""
    def _work():
        try:
            report = send(bot, db, req)
            remember(db, req, report)
            save_db(db)
            logger.info("оголошення %s: дійшло %s, не вдалося %s", req["id"], report["sent"],
                        len(report["failed"]))
            try:
                bot.send_message(int(owner_id), format_report(req, report))
            except Exception as e:  # noqa: BLE001
                logger.warning("оголошення: звіт власнику не пішов: %s", e)
        except Exception as e:  # noqa: BLE001
            logger.error("оголошення %s впало: %s", req.get("id"), e, exc_info=True)

    threading.Thread(target=_work, name="announce", daemon=True).start()
