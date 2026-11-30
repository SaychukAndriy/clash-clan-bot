"""
Альянс PROSTIR | UA — ЗАСІВ, а не джерело правди.

⚠️ Правити цей файл на вже мігрованому боті БЕЗГЛУЗДО: склад альянсу з версії
схеми 5 живе в `db["alliances"]`, і читає його `clan_bot/alliance.py`. Звідси
запис роблять рівно один раз — при міграції порожньої бази. Хочеш змінити
склад чи сходинки на робочому боті — міняй базу, а не цей файл.

Що тут лежить: клани, вимоги приймальні, сходинки ротації (низ → верх).
min_mastery — планка CL (якщо API віддає ≥500). Рівень короля і кубки не
перевіряємо: рівня в грі більше немає, а кубки з /members — це арені-трофеї.

Константи `RECEPTION_*` лишились як зразок для перевірки: `tests/check_alliance.py`
звіряє з ними те, що тепер будується зі сходинок. Сама приймальня їх уже не
читає — вона бере сходинки навпаки.
"""

from .config_runtime import CLAN_NAME, CLAN_TAG

ALLIANCE_DISPLAY_NAME = "PROSTIR | UA"

RECEPTION_ALLIANCE_CLANS = [
    ("Clash Team", "28UQL8QP"),
    ("Clash_UA", "LQCVJ899"),
    ("Black Eagles", "LUCQCYQG"),
    ("Defenders", "LVYCP9J0"),
]
RECEPTION_PROSTIR_TAG = "GRQV9VVQ"
# Рівень короля у вимогах більше не згадуємо — у грі його немає, орієнтир лише CL.
# Black Eagles і Defenders — одна сходинка, тому вимоги в них однакові.
RECEPTION_CLAN_REQUIREMENTS = {
    "Clash Team": "CL 1850+, КВ 2650+ | Ліга 4k",
    "Clash_UA": "CL 1850+, КВ 2650+ | Ліга 4k",
    "Black Eagles": "CL 1500+, КВ 2500+ | Ліга 4k",
    "Defenders": "CL 1500+, КВ 2500+ | Ліга 4k",
}
RECEPTION_FAMILY_UKRAINE_REQ = (
    "- Ліга 5k: CL 1950+, КВ 2700+ → лише через академію\n"
    "- Ліга 4k: CL 1950+, КВ 2800+ → лише через академію"
)

# Сходинки ротації (від молодшого клану до старшого).
# "group" — логічна сходинка: якщо в кількох кланів однаковий group, вони РІВНІ між собою
# (без підвищення/пониження одне в одного), а підвищення/пониження йде в сусідню групу;
# якщо кандидатів кілька кланів у групі — обирається той, де зараз більше вільних місць.
ALLIANCE_ROTATION_LADDER = [
    {
        "name": "PROSTIR | UA 🇺🇦",
        "tag": RECEPTION_PROSTIR_TAG,
        "req_uk": "Без КВ — для тих, хто хоче спочатку освоїтись",
        "req_en": "No CW — for getting started",
        "min_trophies": 0,
        "min_king": 0,
        "min_mastery": 0,
        "skip_cw": True,
        "group": 0,
    },
    {
        "name": "Defenders",
        "tag": "LVYCP9J0",
        "req_uk": RECEPTION_CLAN_REQUIREMENTS["Defenders"],
        "req_en": "CL 1500+, CW 2500+ | League 4k",
        "min_trophies": 0,
        "min_king": 0,
        "min_mastery": 1500,
        # Defenders і Black Eagles — одна сходинка: між собою рівні, ротації одне
        # в одного немає, підвищення йде в Clash-групу, пониження — у PROSTIR.
        "group": 2,
        # Планка CL для ПІДВИЩЕННЯ з цього клану — лише для /rotation.
        # Вимоги приймальні (RECEPTION_CLAN_REQUIREMENTS) не змінюються: там і далі
        # CL 1850 для Clash. Без цієї поправки після зрівняння з Black Eagles сильні
        # гравці Defenders нікуди не росли — між ними й Clash не лишилось сходинки.
        "rotation_promote_min_mastery": 1750,
    },
    {
        "name": "Black Eagles",
        "tag": "LUCQCYQG",
        "req_uk": RECEPTION_CLAN_REQUIREMENTS["Black Eagles"],
        "req_en": "CL 1500+, CW 2500+ | League 4k",
        "min_trophies": 0,
        "min_king": 0,
        "min_mastery": 1500,
        "group": 2,
        # Див. коментар у Defenders — планка CL для підвищення лише в /rotation.
        "rotation_promote_min_mastery": 1750,
    },
    {
        "name": "Clash_UA",
        "tag": "LQCVJ899",
        "req_uk": RECEPTION_CLAN_REQUIREMENTS["Clash_UA"],
        "req_en": "CL 1850+, CW 2650+ | League 4k",
        "min_trophies": 0,
        "min_king": 0,
        "min_mastery": 1850,
        "group": 3,
    },
    {
        "name": "Clash Team",
        "tag": "28UQL8QP",
        "req_uk": RECEPTION_CLAN_REQUIREMENTS["Clash Team"],
        "req_en": "CL 1850+, CW 2650+ | League 4k",
        "min_trophies": 0,
        "min_king": 0,
        "min_mastery": 1850,
        "group": 3,
    },
    {
        "name": CLAN_NAME,
        "tag": CLAN_TAG,
        "req_uk": RECEPTION_FAMILY_UKRAINE_REQ,
        "req_en": "League 5k/4k academy: CL 1950+, see UK text",
        "min_trophies": 0,
        "min_king": 0,
        "min_mastery": 1950,
        "group": 4,
    },
]


# Нижче — місток у базу. Сам файл лишається ДЖЕРЕЛОМ ЗАСІВУ: один раз при
# міграції з нього роблять запис у db["alliances"], і далі правда живе там.
# Тримати тут db не можна — цей модуль читає міграція, а вона працює до того,
# як база існує.

# Порядок у ALLIANCE_ROTATION_LADDER — від слабшого клану до сильнішого, і він
# значущий: приймальня показує альянс у зворотному порядку, а ротація шукає
# сусідню сходинку. Тому переносимо СПИСКОМ, а не словником по тегах.
ALLIANCE_SEED_ID = "main"


def seed_alliance_record(owner_id=None):
    """Запис альянсу для першого засіву бази — рівно те, що зараз у файлі."""
    return {
        "name": ALLIANCE_DISPLAY_NAME,
        "owners": [owner_id] if owner_id else [],
        "created_ts": 0,
        "seeded_from_config": True,
        "clans": [dict(tier) for tier in ALLIANCE_ROTATION_LADDER],
    }
