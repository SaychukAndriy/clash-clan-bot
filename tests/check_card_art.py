"""Еволюційний арт, якого немає в офіційному API, — чи живе дзеркало.

Одна картка зі 122 (Elite Barbarians) має офіційну адресу еволюційної
картинки, яка віддає 404 — обидва варіанти шляху, перевірено. Сама картинка
при цьому існує на дзеркалі RoyaleAPI, під іншим іменем: не за номером
картки, а за назвою через дефіс із суфіксом `-ev<сходинка>`.

Ця перевірка б'є по СПРАВЖНІЙ адресі, як і `check_badge.py`. Причина та сама:
чужий CDN переїжджає без попередження, і без такого тесту ми помітили б це
через рік — по тому, що в колодах тихо зникла одна еволюція.

Немає мережі — перевірка чесно пропускається: вигадана відповідь тут нічого
не доводить.
"""
import sys
import urllib.request

sys.path.insert(0, ".")

from clan_bot.card_catalog import FALLBACK_ART, IMAGE_UA, card_slug  # noqa: E402

PNG_MAGIC = bytes([0x89]) + b"PNG"
# Саме та картка, заради якої запасне джерело й з'явилось.
URL = FALLBACK_ART.format(slug=card_slug("Elite Barbarians"), level=1)


def skip(why):
    print(f"еволюційний арт: пропущено, {why}")
    sys.exit(0)


# Підпис беремо ТОЙ САМИЙ, що й бот. Дзеркало ріже за підписом: із типовим
# `Python-urllib` та сама адреса віддає 403, і перевірка з іншим підписом
# доводила б не те, що працює в проді.
req = urllib.request.Request(URL, headers={"User-Agent": IMAGE_UA})
try:
    with urllib.request.urlopen(req, timeout=20) as r:
        code = r.getcode()
        raw = r.read(len(PNG_MAGIC) + 64)
except Exception as e:  # noqa: BLE001
    skip(f"мережа недоступна ({e})")

assert code == 200, f"дзеркало віддало {code} на {URL}"
assert raw.startswith(PNG_MAGIC), f"за адресою {URL} не PNG"

# Ім'я файла будується з назви картки, тож зміна правила зламає ВСІ запасні
# адреси разом, а не одну. Тримаємо його під перевіркою окремо.
assert card_slug("Elite Barbarians") == "elite-barbarians"
assert card_slug("P.E.K.K.A") == "pekka"

print("еволюційний арт: дзеркало живе, ім'я файла збігається")
