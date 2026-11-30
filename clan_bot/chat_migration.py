"""
Група стала супергрупою — у чату НОВИЙ номер (16.09.2026).

Telegram перетворює звичайну групу на супергрупу мовчки: коли призначають адміна з певними
правами, вмикають історію для нових учасників тощо. Старий номер далі відповідає на getChat,
але надіслати туди нічого не можна: «group chat was upgraded to a supergroup chat». Так у
PROSTIR | UA не дійшов пост мети, а з четверга не доходили б і перевірки КВ — і ніхто б цього
не помітив, доки клан не пропустив би війну.

Що робимо:
- `migrate(db, old, new)` — переносить УСЕ, що бот знає про чат: номер у конфігах кланів
  (основний, соруків, приймальня), прив'язку чату до клану, ролі соруків, а також будь-який
  розділ бази, де чат є ключем;
- `install(bot)` — обгортає кожен запит до Telegram: відповідь «став супергрупою» з
  `migrate_to_chat_id` → перенесення, повідомлення власнику й ПОВТОР того самого запиту на
  новий номер (повідомлення таки доходить);
- службове повідомлення `migrate_from_chat_id` у новій супергрупі — те саме, без чекання
  першої невдалої відправки;
- заявка `chat_migrate` у черзі — разове перенесення руками (так виправлено PROSTIR).
"""
import html
import threading

from .logging_config import module_logger

logger = module_logger(__name__)

CHAT_FIELDS = ("main_chat_id", "log_chat_id", "reception_chat_id")
_local = threading.local()


def _same(a, b):
    return a is not None and str(a).strip() == str(b).strip()


def migrate(db, old, new):
    """Перенести всі згадки чату `old` на `new`. Повертає список змін (порожній — нічого)."""
    old, new = int(old), int(new)
    if old == new:
        return []
    changes = []
    for tag, conf in (db.get("clans") or {}).items():
        if not isinstance(conf, dict):
            continue
        for key in CHAT_FIELDS:
            if _same(conf.get(key), old):
                conf[key] = new
                changes.append(f"clans/{tag}/{key}")
    so, sn = str(old), str(new)
    for name, section in list(db.items()):
        if not isinstance(section, dict) or so not in section:
            continue
        if name == "chat_admins":
            src = section.pop(so) or {}
            dst = section.setdefault(sn, {})
            for role, uids in src.items():
                have = dst.setdefault(role, [])
                have.extend(u for u in (uids or []) if u not in have)
        elif sn in section:
            # Новий чат уже має свій запис — він свіжіший, старий просто прибираємо.
            section.pop(so)
        else:
            section[sn] = section.pop(so)
        changes.append(f"{name}/{so}")
    return changes


def _describe(db, new):
    tag = (db.get("bot_instances") or {}).get(str(new))
    conf = (db.get("clans") or {}).get(tag or "") or {}
    return tag, conf


def apply_and_report(bot, old, new, source):
    """Перенести, зберегти, повідомити власника. Повертає список змін."""
    from .config_runtime import OWNER_ID
    from .templates_db import db, save_db

    changes = migrate(db, old, new)
    if not changes:
        return changes
    save_db(db)
    tag, conf = _describe(db, new)
    logger.warning("chat_migration: %s → %s (%s): %s", old, new, source, ", ".join(changes))
    try:
        title = ""
        try:
            title = getattr(bot.get_chat(new), "title", "") or ""
        except Exception:  # noqa: BLE001
            pass
        who = f"клану <b>{html.escape(conf.get('name') or tag)}</b>" if conf else "без клану"
        bot.send_message(int(OWNER_ID),
                         f"🔁 Чат «{html.escape(title or str(new))}» ({who}) став супергрупою — "
                         f"бот переніс налаштування на новий номер <code>{new}</code>.",
                         parse_mode="HTML")
    except Exception as e:  # noqa: BLE001
        logger.info("chat_migration: власнику не пішло: %s", e)
    return changes


def install(bot):
    """Обгорнути запити до Telegram: «став супергрупою» → перенести й повторити на новий номер."""
    from telebot import apihelper

    if getattr(apihelper._make_request, "_chat_migration", False):
        return
    original = apihelper._make_request

    def _make_request(token, method_name, method="get", params=None, files=None):
        try:
            return original(token, method_name, method=method, params=params, files=files)
        except apihelper.ApiTelegramException as e:
            new = ((getattr(e, "result_json", None) or {}).get("parameters") or {}).get("migrate_to_chat_id")
            old = (params or {}).get("chat_id")
            if not new or old is None or getattr(_local, "busy", False):
                raise
            _local.busy = True
            try:
                apply_and_report(bot, old, new, f"відповідь на {method_name}")
            except Exception as err:  # noqa: BLE001
                logger.error("chat_migration: перенесення %s → %s впало: %s", old, new, err, exc_info=True)
            finally:
                _local.busy = False
            retry = dict(params)
            retry["chat_id"] = new
            return original(token, method_name, method=method, params=retry, files=files)

    _make_request._chat_migration = True
    apihelper._make_request = _make_request


def register_handlers(bot):
    @bot.message_handler(content_types=["migrate_from_chat_id"])
    def _on_migrated(message):
        try:
            apply_and_report(bot, message.migrate_from_chat_id, message.chat.id, "службове повідомлення")
        except Exception as e:  # noqa: BLE001
            logger.error("chat_migration: службове %s: %s", message.chat.id, e, exc_info=True)
