"""Неповний спрайт мусить лікуватись сам — і не займати чужу адресу.

Хвороба, заради якої це написано (знайдено 12.09.2026). 07.09 збірка спрайта
не змогла завантажити дві плитки — `26000023:2` (Ice Wizard-герой) і
`26000107:0` (Minion Giant). Спрайт зберігся БЕЗ них, але під відбитком
ПОВНОГО набору карток. Далі відбиток збігався щоразу, `load_index` віддавав
готовий файл, і перезбірка не запускалась ніколи: дві картки зникли з
застосунку назавжди, хоча вже 12.09 їхні картинки качались нормально.

Друга половина хвороби: PNG віддається з `Cache-Control: immutable` на рік.
Тобто просто перезаписати файл на місці НЕ МОЖНА — у того, хто вже відкривав
застосунок, лишився б старий малюнок, а покажчик приїхав би новий, і кожна
картка показувала б чужу картинку. Тому неповна збірка мусить жити за власною
адресою.

Мережі тут немає й не треба: `build_sprite` бере завантажувач аргументом.
"""
import io
import os
import sys
import tempfile
import time

sys.path.insert(0, ".")

try:
    from PIL import Image
except Exception:                                    # noqa: BLE001
    print("спрайт: пропущено, немає PIL")
    sys.exit(0)

from clan_bot import card_catalog as CC              # noqa: E402

# --- крихітний набір карток замість справжнього /cards ----------------------
CARDS = {
    "items": [
        {"id": 26000000, "name": "Knight", "rarity": "common", "elixirCost": 3,
         "maxEvolutionLevel": 1,
         "iconUrls": {"medium": "u/knight", "evolutionMedium": "u/knight-ev"}},
        {"id": 26000023, "name": "Ice Wizard", "rarity": "legendary", "elixirCost": 3,
         "maxEvolutionLevel": 2,
         "iconUrls": {"medium": "u/icewiz", "heroMedium": "u/icewiz-hero"}},
        {"id": 26000107, "name": "Minion Giant", "rarity": "rare", "elixirCost": 5,
         "iconUrls": {"medium": "u/miniongiant"}},
    ],
    "supportItems": [
        {"id": 159000000, "name": "Tower Princess", "iconUrls": {"medium": "u/princess"}},
    ],
}
WANT = {k for k, _ in CC.tile_list(CARDS)}
assert WANT == {"26000000:0", "26000000:1", "26000023:0", "26000023:2",
                "26000107:0", "159000000:0"}, WANT

# Рівно ті дві плитки, що впали 07.09. Дзеркало теж мусить мовчати: інакше
# картинку врятує запасне джерело, і випадок «плитки немає» не відтвориться.
SPARE = CC.fallback_tiles(CARDS)
BROKEN = {"u/icewiz-hero", "u/miniongiant",
          SPARE.get("26000023:2"), SPARE.get("26000107:0")} - {None}


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGBA", (8, 8), (1, 2, 3, 255)).save(buf, "PNG")
    return buf.getvalue()


def make_fetch(dead=()):
    """Завантажувач, що рахує звернення й мовчить на заданих адресах."""
    calls = []

    def fetch(url):
        calls.append(url)
        return None if url in dead else png_bytes()

    fetch.calls = calls
    return fetch


def build(tmp, dead=(), force=False):
    f = make_fetch(dead)
    info = CC.build_sprite(CARDS, f, directory=tmp, force=force)
    return info, f


SRC_FP = CC.fingerprint(CARDS)

with tempfile.TemporaryDirectory() as tmp:
    # --- 1. Неповна збірка НЕ займає адресу повної -------------------------
    info, f1 = build(tmp, dead=BROKEN)
    assert info, "неповна збірка все одно мусить зберегтись — краще, ніж нічого"
    assert sorted(info["missing"]) == ["26000023:2", "26000107:0"], info["missing"]
    assert info["tiles"] == 4, info["tiles"]
    assert info["fp"] != SRC_FP, "неповна збірка зайняла адресу повної"
    assert info["fp"].startswith(SRC_FP + "-"), info["fp"]
    assert info["src_fp"] == SRC_FP
    assert not os.path.exists(CC.sprite_path(SRC_FP, tmp)), \
        "файл під адресою повної збірки не має існувати"
    assert os.path.exists(CC.sprite_path(info["fp"], tmp))

    # --- 2. Поки свіжа — беремо готову, мережу не чіпаємо -------------------
    again, f2 = build(tmp, dead=BROKEN)
    assert again["fp"] == info["fp"]
    assert f2.calls == [], "повторний виклик пішов у мережу, хоча збірка свіжа"

    # --- 3. Постаріла — пробуємо ще раз ------------------------------------
    old = time.time() - CC.SPRITE_RETRY_SEC - 60
    for name in os.listdir(tmp):
        os.utime(os.path.join(tmp, name), (old, old))
    healed, f3 = build(tmp)                   # цього разу все качається
    assert f3.calls, "постарілу неповну збірку мусили перезібрати"
    assert healed["missing"] == [], healed["missing"]
    assert healed["tiles"] == len(WANT), healed["tiles"]
    # Повна збірка стає під ЧИСТУ адресу — стара неповна лишається на своїй,
    # і в того, хто закешував її PNG, покажчик і малюнок так само сходяться.
    assert healed["fp"] == SRC_FP, healed["fp"]
    assert os.path.exists(CC.sprite_path(info["fp"], tmp)), \
        "стару неповну збірку не можна прибирати з-під тих, хто її кешував"
    assert set(healed["index"]) == WANT

    # --- 4. Повна збірка більше нікуди не ходить ---------------------------
    final, f4 = build(tmp)
    assert final["fp"] == SRC_FP and f4.calls == []
    # ... навіть коли постаріла: перебирати нічого, усе на місці.
    for name in os.listdir(tmp):
        os.utime(os.path.join(tmp, name), (old, old))
    final2, f5 = build(tmp)
    assert final2["fp"] == SRC_FP and f5.calls == [], "повну збірку перезбирати ні до чого"

with tempfile.TemporaryDirectory() as tmp:
    # --- 5. Різний набір відсутніх — різні адреси --------------------------
    a, _ = build(tmp, dead={"u/icewiz-hero", SPARE.get("26000023:2")} - {None})
    b, _ = build(tmp, dead={"u/miniongiant", SPARE.get("26000107:0")} - {None},
                 force=True)
    assert a["fp"] != b["fp"], "дві різні неповні збірки не можуть жити за однією адресою"
    assert a["fp"].startswith(SRC_FP + "-") and b["fp"].startswith(SRC_FP + "-")

    # --- 6. Адреса лишається придатною для URL -----------------------------
    # Маршрут `/cards/{fp}.png` пускає лише [0-9a-f-]; інакше це шлях у чужу теку.
    for fp in (a["fp"], b["fp"], SRC_FP):
        assert all(c in "0123456789abcdef-" for c in fp), fp
        assert len(fp) <= 32, fp

# --- 7. Версія збірки справді в відбитку ------------------------------------
# Саме нею відв'язуються від зіпсованої збірки, коли інакше ніяк.
before = CC.fingerprint(CARDS)
CC.SPRITE_BUILD += 1
try:
    assert CC.fingerprint(CARDS) != before, "SPRITE_BUILD не впливає на відбиток"
finally:
    CC.SPRITE_BUILD -= 1

print("спрайт: неповна збірка живе окремо, лікується сама, повну не чіпає")
