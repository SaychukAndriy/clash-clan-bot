"""
Текст і (опційно) фото профілю бота в Telegram — екран порожнього чату до натискання Start.

Ліміти Bot API: опис до 512 символів; короткий опис до 120 (рядок у пошуку / превʼю).

Заголовок «Що вміє цей бот?» малює сам Telegram — у тексті опису його не дублюємо.

Фото зверху в профілі бота — це **аватар** (метод setMyProfilePhoto), не вкладення в текст опису.
Джерело — assets/avatar.jpg; поставити: set_bot_avatar() або SYNC_BOT_PROFILE_PHOTO=1 при запуску бота.
"""

import os

import requests

from .config_runtime import BOT_TOKEN, bot
from .logging_config import logger

# До 512 символів (plain text, без HTML). Без рядка «Що вміє цей бот?» — його показує клієнт Telegram.
BOT_PROFILE_DESCRIPTION_UK = (
    "Помічник кланів Clash Royale у Telegram.\n\n"
    "Сорукам — хто не відіграв КВ, нагадування тегом або в приват, захист корабля, аналітика гравців, "
    "рейтинги кланів і мут порушників відповіддю «мут 1г» (крім адмінів групи). Гравцям — нагадування в зручні години, причина пропуску, свій профіль і колоди "
    "топ-кланів.\n\n"
    "Натисни «Старт» і обери, хто ти.\n\n"
    "📢 Мета КВ, бафи сезону й новини — t.me/crclanhelper_news\n\n"
    "Неофіційний продукт, не схвалений Supercell. Докладніше: supercell.com/fan-content-policy"
)

BOT_PROFILE_DESCRIPTION_EN = (
    "An assistant for Clash Royale clans in Telegram.\n\n"
    "For co-leaders — who has not played war, reminders by tag or in private, boat defense, player "
    "analytics, clan rankings and “mute 1h” replies for offenders. For players — reminders at hours you choose, absence reasons, your own "
    "profile and top clans' decks.\n\n"
    "Tap Start and choose who you are.\n\n"
    "This material is unofficial and is not endorsed by Supercell. For more information see Supercell's "
    "Fan Content Policy: www.supercell.com/fan-content-policy."
)

# До 120 символів
BOT_PROFILE_SHORT_UK = "Clash Royale: колоди КВ, нагадування й аналітика клану — для соруків і гравців"
BOT_PROFILE_SHORT_EN = "Clash Royale: war decks, reminders and clan analytics — for co-leaders and players"


def _assert_len(name: str, text: str, max_len: int) -> None:
    if len(text) > max_len:
        logger.error("%s: %s символів > ліміт %s", name, len(text), max_len)


def sync_bot_public_profile() -> None:
    """Викликати один раз при старті бота (після ініціалізації токена)."""
    _assert_len("BOT_PROFILE_DESCRIPTION_UK", BOT_PROFILE_DESCRIPTION_UK, 512)
    _assert_len("BOT_PROFILE_DESCRIPTION_EN", BOT_PROFILE_DESCRIPTION_EN, 512)
    _assert_len("BOT_PROFILE_SHORT_UK", BOT_PROFILE_SHORT_UK, 120)
    _assert_len("BOT_PROFILE_SHORT_EN", BOT_PROFILE_SHORT_EN, 120)

    if os.environ.get("SKIP_SYNC_BOT_PUBLIC_PROFILE", "").strip().lower() in ("1", "true", "yes"):
        logger.info("sync_bot_public_profile: пропущено (SKIP_SYNC_BOT_PUBLIC_PROFILE)")
        return

    try:
        bot.set_my_description(BOT_PROFILE_DESCRIPTION_UK)
        bot.set_my_description(BOT_PROFILE_DESCRIPTION_EN, language_code="en")
        bot.set_my_short_description(BOT_PROFILE_SHORT_UK)
        bot.set_my_short_description(BOT_PROFILE_SHORT_EN, language_code="en")
        logger.info("sync_bot_public_profile: setMyDescription / setMyShortDescription (uk + en) OK")
    except Exception as e:
        logger.warning("sync_bot_public_profile: опис не встановлено: %s", e)

    if os.environ.get("SYNC_BOT_PROFILE_PHOTO", "").strip().lower() not in ("1", "true", "yes"):
        return
    set_bot_avatar()


AVATAR_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "avatar.jpg")


def set_bot_avatar(path=AVATAR_PATH):
    """
    Аватар бота (setMyProfilePhoto). (ok, опис).

    Фото йде як InputProfilePhotoStatic: {"type": "static", "photo": "attach://…"} і
    сам файл окремою частиною запиту. Доти сюди слався голий файл у полі photo —
    Telegram такого формату не приймає. Джерело — `assets/avatar.jpg` (нейтральний
    король «CR Clan Helper», обрізаний під коло); старий «Family Ukraine Bot» прибрано.
    """
    import json

    if not os.path.isfile(path):
        return False, f"немає файла {path}"
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/setMyProfilePhoto"
    try:
        with open(path, "rb") as fh:
            r = requests.post(
                url,
                data={"photo": json.dumps({"type": "static", "photo": "attach://avatar"})},
                files={"avatar": (os.path.basename(path), fh, "image/jpeg")},
                timeout=120,
            )
        data = r.json() if r.content else {}
    except Exception as e:  # noqa: BLE001
        logger.warning("set_bot_avatar: %s", e)
        return False, str(e)
    if data.get("ok"):
        logger.info("set_bot_avatar: аватар встановлено (%s)", os.path.basename(path))
        return True, "ok"
    desc = data.get("description") or r.text[:200]
    logger.warning("set_bot_avatar: %s", desc)
    return False, desc
