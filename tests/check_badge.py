"""Емблеми: адреси дзеркал живі, рамки чотирьох ліг різні, кеш працює.

Адреси емблем — єдине в проєкті, що ламається без жодної нашої правки: вони
чужі. Саме так і сталось — у `sync_cw._load_badge_image` роками лежали два
мертві хости й два неправильні шляхи, і емблеми в картинках статистики просто
не з'являлись. Мовчазний збій, який ніхто не помітив.

Бронзову й срібну рамки ми малюємо самі, перефарбовуючи «legendary»-малюнок
за маскою. Тут перевіряється головне: чотири ліги дають ЧОТИРИ РІЗНІ картинки.
Якби фарбування тихо відвалилось, код і далі відповідав би картинкою — просто
однією й тією ж, і на екрані ліга ніби враховувалась би, а нічого не мінялось.

Немає мережі — перевірка чесно пропускається: вигадана відповідь про
доступність чужого сервера нічого не доводить.
"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, ".")
from clan_bot import clan_badge  # noqa: E402

# Кеш — у тимчасову теку: інакше перевірка або читала б уже завантажене (і не
# перевіряла нічого), або смітила б у робочу.
work = Path(tempfile.mkdtemp())
clan_badge.CACHE_DIR = work
clan_badge.NAMES_FILE = work / "names.json"
clan_badge._names = None
clan_badge._names_loaded_at = 0.0

KNOWN_ID = 16000000  # Flame_01 — найперша емблема, вона є завжди
PNG_MAGIC = bytes([0x89]) + b"PNG"


def skip(why):
    print(f"емблеми: пропущено, {why}")
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(0)


try:
    name = clan_badge.badge_name(KNOWN_ID)
except Exception as e:  # noqa: BLE001
    skip(f"мережа недоступна ({e})")

if not name:
    skip("таблиця назв недоступна")

assert name == "Flame_01", f"таблиця назв змінилась: {KNOWN_ID} → {name}"
assert clan_badge.NAMES_FILE.is_file(), "таблиця назв не лягла в кеш"

# Маска рамки лежить у репозиторії — без неї бронза й срібло неможливі.
assert clan_badge.FRAME_MASK_FILE.is_file(), "немає assets/badge_frame_mask.png"
mask = clan_badge._mask()
assert mask is not False, "маску не вдалося прочитати"
assert mask.sum() > 5000, f"маска підозріло порожня: {int(mask.sum())} пікселів"

images = {}
for tier in clan_badge.TIER_NAMES:
    data = clan_badge.badge_png(KNOWN_ID, tier=tier)
    assert data, f"{tier}: жодне дзеркало не віддало емблему"
    assert data[:4] == PNG_MAGIC, f"{tier}: прийшов не PNG"
    assert len(data) > clan_badge.MIN_PNG_BYTES, (tier, len(data))
    assert (work / f"{KNOWN_ID}_{tier}.png").is_file(), f"{tier} не ліг у кеш"
    images[tier] = data

# Головне: чотири ліги — чотири різні картинки.
assert len(set(images.values())) == 4, (
    "рамки ліг збігаються: " + ", ".join(f"{t}={len(d)}б" for t, d in images.items())
)

# Другий виклик мусить іти з диска, а не в мережу. Перевіряємо наслідком:
# ламаємо адреси й переконуємось, що відповідь усе одно є й та сама.
saved = clan_badge.IMAGE_URLS, clan_badge.IMAGE_URLS_LEGENDARY
clan_badge.IMAGE_URLS = ("https://example.invalid/{name}.png",)
clan_badge.IMAGE_URLS_LEGENDARY = ("https://example.invalid/{name}.png",)
for tier, data in images.items():
    assert clan_badge.badge_png(KNOWN_ID, tier=tier) == data, f"{tier}: кеш не спрацював"
clan_badge.IMAGE_URLS, clan_badge.IMAGE_URLS_LEGENDARY = saved

# Межі ліг з екрана «Clan War Leagues»: 0 / 600 / 1500 / 3000.
cases = [
    (0, "bronze"), (599, "bronze"), (230, "bronze"),
    (600, "silver"), (1499, "silver"),
    (1500, "gold"), (2999, "gold"),
    (3000, "legendary"), (5315, "legendary"),
]
for trophies, expect in cases:
    got = clan_badge.tier_for({"clanWarTrophies": trophies})
    assert got == expect, f"{trophies} трофеїв → {got}, а мало бути {expect}"

# Клан без даних — найнижча ліга, а не падіння.
assert clan_badge.tier_for({}) == "bronze"
assert clan_badge.tier_for(None) == "bronze"
assert clan_badge.tier_for({"clanWarTrophies": None}) == "bronze"
assert clan_badge.tier_for({"clanWarTrophies": "багато"}) == "bronze"

# Сміття на вході не має валити нічого: емблема — прикраса, а не дані.
assert clan_badge.badge_png(None) is None
assert clan_badge.badge_png("abc") is None
assert clan_badge.badge_png(999999999) is None, "неіснуючий id віддав картинку"
# Невідома ліга — золота рамка, а не помилка.
assert clan_badge.badge_png(KNOWN_ID, tier="платина") == images["gold"]

shutil.rmtree(work, ignore_errors=True)
print("емблеми: " + ", ".join(f"{t} {len(d)}б" for t, d in images.items())
      + " — чотири різні рамки, кеш і межі ліг працюють")
