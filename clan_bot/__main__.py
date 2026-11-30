"""python -m clan_bot"""
import atexit
import logging
import os
import signal
import sys
import threading
import time

import requests.exceptions
from telebot.apihelper import ApiTelegramException

from .config_runtime import bot, logger
from .handlers_commands import (
    refresh_all_member_command_menus,
    refresh_chat_command_menus,
    refresh_staff_menu_buttons,
    setup_bot_commands_menu,
    setup_default_menu_button,
)
from .scheduler import scheduler_loop
from .scheduler import (
    attach_known_telegram_ids,
    prune_fired_flags,
    refresh_clan_heads,
)
from .bot_public_profile import sync_bot_public_profile
from .slow_watch import install as install_slow_watch
from .config_runtime import TELEGRAM_LONG_POLL_SECONDS

_instance_lock_fp = None


def _configure_console_utf8():
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


_configure_console_utf8()


def _console_print(msg: str) -> None:
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        print(msg.encode("ascii", "replace").decode("ascii"), flush=True)


def _log_telegram_409_conflict():
    logger.error(
        "409 Conflict: той самий бот уже слухає Telegram. "
        "На Zomro: systemctl stop mybot | Локально: лише один python bot.py. "
        "Повтор через 30 с…"
    )


BUILD_TAG = "excuse-days-buttons-v2"

_shutdown_once = False
_stopped_by_user = False


def _request_shutdown(signum, frame):
    """Ctrl+C: зупинити long poll без traceback і без зависання терміналу."""
    global _shutdown_once, _stopped_by_user
    if _shutdown_once:
        _console_print("\nПримусовий вихід.")
        os._exit(0)
    _shutdown_once = True
    _stopped_by_user = True
    _console_print("\nЗупинка бота...")
    try:
        bot.stop_polling()
    except Exception:
        pass


def _install_shutdown_handlers():
    signal.signal(signal.SIGINT, _request_shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _request_shutdown)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, _request_shutdown)


def _pid_is_alive(pid):
    pid = int(pid or 0)
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _release_single_instance_lock():
    global _instance_lock_fp
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    lock_path = os.path.join(root, ".bot.lock")
    if _instance_lock_fp:
        try:
            _instance_lock_fp.close()
        except Exception:
            pass
        _instance_lock_fp = None
    try:
        if os.path.isfile(lock_path):
            os.remove(lock_path)
    except OSError:
        pass


def _stop_pid(pid: int) -> None:
    if sys.platform == "win32":
        import subprocess

        subprocess.run(
            ["taskkill", "/PID", str(pid), "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def _acquire_single_instance_lock():
    """Один bot.py: новий запуск замінює попередній за lock-файлом."""
    global _instance_lock_fp
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    lock_path = os.path.join(root, ".bot.lock")
    my_pid = os.getpid()
    parent_pid = os.getppid() if hasattr(os, "getppid") else 0

    if os.path.isfile(lock_path):
        try:
            with open(lock_path, encoding="utf-8") as old_fp:
                old_pid = int((old_fp.read() or "").strip() or "0")
        except (OSError, ValueError):
            old_pid = 0
        if (
            old_pid
            and old_pid not in (my_pid, parent_pid)
            and _pid_is_alive(old_pid)
        ):
            _stop_pid(old_pid)
            time.sleep(0.1)
        try:
            os.remove(lock_path)
        except OSError:
            pass

    fp = open(lock_path, "w", encoding="utf-8")
    fp.write(str(my_pid))
    fp.flush()
    _instance_lock_fp = fp
    atexit.register(_release_single_instance_lock)


def run():
    global _stopped_by_user
    _stopped_by_user = False
    _acquire_single_instance_lock()
    _console_print("Family Ukraine bot працює. Ctrl+C = зупинка.")
    _install_shutdown_handlers()

    def _startup_network():
        try:
            bot.delete_webhook(drop_pending_updates=True)
        except Exception:
            pass
        try:
            setup_bot_commands_menu()
            setup_default_menu_button()
            _normalize_hour_limits_once()
            refresh_staff_menu_buttons()
            refresh_all_member_command_menus()
            refresh_chat_command_menus()
            sync_bot_public_profile()
            # Емблеми й кубки для екрана вибору клану — одразу, а не через пів
            # години: інакше після кожного деплою застосунок знову ходив би за
            # ними в API гри сам, по клану за раз.
            refresh_clan_heads()
            # Дописати id тим, у кого прив'язка лише по @юзернейму, а id
            # бот уже бачив. Без цього /all їх не тегає, хоч у /list вони
            # й виглядали прив'язаними.
            attach_known_telegram_ids()
            prune_fired_flags()
        except Exception as e:
            logger.warning("Startup network init: %s", e)

    def _migrate_archive_once():
        """
        Перенести архів тижнів КВ із бази у власні файли.

        Робимо ДО того, як бот почне працювати: далі архів читають звіти й
        аналітика, і краще, щоб вони одразу бачили нове місце. Сама міграція
        себе перевіряє — не збіглося, лишає все як було (archive_store).
        """
        from . import archive_store

        try:
            archive_store.migrate_from_db()
        except Exception as e:
            logger.error("міграція архіву тижнів: %s", e, exc_info=True)

    def _migrate_dm_toggle_once():
        """Клановий DM-перемикач прибрано з Налаштувань — див. dm_reminders.py."""
        from . import dm_reminders

        try:
            dm_reminders.migrate_clan_dm_toggle_to_personal_prefs()
        except Exception as e:
            logger.error("міграція DM-перемикача: %s", e, exc_info=True)

    def _normalize_hour_limits_once():
        from . import miniapp_queue

        try:
            miniapp_queue.normalize_hour_limits()
        except Exception as e:
            logger.warning("normalize_hour_limits: %s", e)

    def _miniapp_queue_loop():
        """
        Забирає зміни, які лишив Mini App.

        Бот — єдиний, хто пише БД: поки писали обидва процеси, той, хто зберігав
        останнім, затирав чужі зміни цілим файлом. Раз на дві секунди, щоб
        перемикач у застосунку відчувався миттєвим.
        """
        from . import miniapp_queue

        while True:
            try:
                miniapp_queue.drain()
            except (KeyboardInterrupt, SystemExit):
                break
            except Exception as e:
                logger.error("miniapp_queue drain: %s", e, exc_info=True)
            time.sleep(2)

    def _scheduler_watchdog():
        """Перезапускає scheduler_loop автоматично якщо він впав."""
        while True:
            try:
                scheduler_loop()
            except (KeyboardInterrupt, SystemExit):
                break
            except Exception as e:
                logger.error("scheduler_loop crashed: %s — restart in 10s", e, exc_info=True)
                time.sleep(10)

    # Лічильник повільних місць. Ставимо ДО polling, щоб він бачив кожне
    # оновлення: у лог потрапляє тільки те, що вийшло за межу, тож у звичайний
    # день його не видно взагалі.
    install_slow_watch(bot)

    # Відповіді в ту саму гілку форуму, з якої прийшла команда. Ставимо теж ДО polling і після
    # slow_watch: обидва чіпляються до `_exec_task`, і порядок обгорток тут значення не має.
    from .forum import install as install_forum

    install_forum(bot)

    _migrate_archive_once()
    _migrate_dm_toggle_once()

    threading.Thread(target=_startup_network, daemon=True).start()
    threading.Thread(target=_scheduler_watchdog, daemon=True).start()
    threading.Thread(target=_miniapp_queue_loop, daemon=True).start()
    # 📈 Хто користується ботом — лічильник для Панелі власника (clan_bot/activity.py).
    try:
        from . import activity
        from .templates_db import db as _adb

        activity.install(bot, _adb)
    except Exception as e:  # noqa: BLE001
        logger.warning("activity: %s", e)
    logger.info("Family Ukraine ✅ [%s]", BUILD_TAG)

    _poll_kw = dict(
        timeout=TELEGRAM_LONG_POLL_SECONDS + 20,
        long_polling_timeout=TELEGRAM_LONG_POLL_SECONDS,
        interval=0,
        logger_level=logging.WARNING,
    )

    while True:
        try:
            bot.polling(non_stop=True, **_poll_kw)
            if _stopped_by_user:
                break
            logger.info("Polling зупинено.")
            break
        except KeyboardInterrupt:
            _stopped_by_user = True
            logger.info("Bot stopped (Ctrl+C).")
            try:
                bot.stop_polling()
            except Exception:
                pass
            break
        except ApiTelegramException as e:
            if getattr(e, "error_code", None) == 409:
                _log_telegram_409_conflict()
                time.sleep(30)
            else:
                logger.error(f"Telegram API: {e}")
                time.sleep(5)
        except requests.exceptions.ReadTimeout:
            logger.warning(
                "Telegram long poll: read timeout (мережа або api.telegram.org). "
                "Повтор через 10 с…"
            )
            time.sleep(10)
        except Exception as e:
            logger.error(f"Polling Error: {e}")
            time.sleep(5)

    if _stopped_by_user:
        _console_print("Бот зупинено. Можна знову: py bot.py")
    _release_single_instance_lock()
    os._exit(0)


if __name__ == "__main__":
    run()
