"""
Копія поза сервер і «пульс» бота (17.09.2026).

**Копія.** `deploy/backup_db.sh` щогодини кладе копії в `backups/` — але на ТОЙ САМИЙ диск. Вона
врятувала Clash_UA 16.09, але якщо зламається сервер, зникнуть і дані, і копії. Тому раз на добу
(після 04:00 UTC — тиха година) бот надсилає власнику в приват один архів: база + `archive/`.
Розмір на 17.09 — близько 1 МБ; ліміт документа в Telegram — 50 МБ, тож на межі (45 МБ) архіви
відкидаємо й шлемо лише базу з попередженням. Позначку «сьогодні надіслано» ставимо ПІСЛЯ
успіху: не пішло — спробуємо за годину.

**Пульс.** Планувальник щохвилини пише час у `logs/heartbeat`. Застосунок віддає його вік у
`/api/ping` (`bot_heartbeat_age_sec`), а GitHub Actions (`.github/workflows/monitor.yml`) дивиться
на це ззовні: сповіщення не може йти з того самого сервера, що впав.
"""
import io
import os
import tarfile
import time
from datetime import datetime, timezone

from .logging_config import module_logger

logger = module_logger(__name__)

HEARTBEAT_FILE = os.path.join("logs", "heartbeat")
SENT_KEY = "offsite_backup_sent"
BACKUP_HOUR_UTC = 4
TELEGRAM_DOC_LIMIT = 45 * 1024 * 1024
ARCHIVE_DIR = "archive"


def write_heartbeat(path=HEARTBEAT_FILE, now=None):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(str(int(now or time.time())))
        os.replace(tmp, path)
    except Exception as e:  # noqa: BLE001 — пульс не вартий падіння планувальника
        logger.debug("heartbeat: %s", e)


def heartbeat_age(path=HEARTBEAT_FILE, now=None):
    """Скільки секунд тому бот востаннє «дихав». None — файла немає або він битий."""
    try:
        with open(path, encoding="utf-8") as f:
            ts = int(f.read().strip())
    except Exception:  # noqa: BLE001
        return None
    return max(0, int((now or time.time()) - ts))


def build_archive(db_file, archive_dir=ARCHIVE_DIR, limit=TELEGRAM_DOC_LIMIT):
    """(байти tar.gz, чи вмістились архіви). База — завжди; архіви — якщо разом влазимо в ліміт."""
    def pack(with_archive):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            tar.add(db_file, arcname=os.path.basename(db_file))
            if with_archive and os.path.isdir(archive_dir):
                tar.add(archive_dir, arcname="archive")
        return buf.getvalue()

    data = pack(True)
    if len(data) <= limit:
        return data, True
    return pack(False), False


def due(db, now=None):
    """Чи час слати сьогоднішню копію."""
    dt = datetime.fromtimestamp(now or time.time(), tz=timezone.utc)
    return dt.hour >= BACKUP_HOUR_UTC and db.get(SENT_KEY) != dt.strftime("%Y-%m-%d")


def send_daily_backup(bot, db, save_db, owner_id, db_file, now=None):
    """Надіслати копію, якщо сьогодні ще не надсилали. True — надіслано саме зараз."""
    if not due(db, now):
        return False
    day = datetime.fromtimestamp(now or time.time(), tz=timezone.utc).strftime("%Y-%m-%d")
    data, full = build_archive(db_file)
    name = f"clan-bot-backup-{day}.tar.gz"
    buf = io.BytesIO(data)
    buf.name = name
    kb = len(data) // 1024
    caption = (
        f"💾 <b>Щоденна копія</b> за {day}\n"
        f"Кланів: <b>{len(db.get('clans') or {})}</b> · гравців: <b>{len(db.get('players') or {})}</b> · "
        f"{kb} КБ\n"
        + ("База й архіви (тижні КВ, колоди, історія гравців)." if full else
           "⚠️ Лише база: разом з архівами файл більший за ліміт Telegram — час переходити на хмару.")
        + "\n<i>У файлі id і ніки гравців — не пересилай.</i>"
    )
    bot.send_document(int(owner_id), buf, caption=caption, parse_mode="HTML", visible_file_name=name)
    db[SENT_KEY] = day
    save_db(db)
    logger.info("offsite: копію %s (%s КБ, архіви=%s) надіслано власнику", day, kb, full)
    return True
