"""Анекдоти для тренувальних днів: файл читається, обидві мови є, день сталий.

Файл правлять руками (`clan_bot/assets/cr_jokes.json`), тож тут стережемо те,
що руками легко зламати: забутий переклад, порожній рядок, біта кома в JSON.
"""
import json
import sys

sys.path.insert(0, ".")
from clan_bot import cr_jokes  # noqa: E402

raw = json.loads(cr_jokes.JOKES_FILE.read_text(encoding="utf-8"))
items = cr_jokes.jokes()
assert len(items) == len(raw["jokes"]) >= 10, "анекдотів замало або частина битих"
for j in items:
    assert j["uk"].strip() and j.get("en", "").strip(), j
    # Без російських літер — у проєкті це правило для всього українського тексту.
    assert not any(c in j["uk"] for c in "ыэъёЫЭЪЁ"), j["uk"]

a = cr_jokes.joke_of_day("uk", "2026-09-14", "42")
assert a == cr_jokes.joke_of_day("uk", "2026-09-14", "42"), "той самий день — той самий анекдот"
days = {cr_jokes.joke_of_day("uk", f"2026-09-{d:02d}", "42") for d in range(1, 29)}
assert len(days) > 5, "анекдот не міняється з днем"
en = cr_jokes.joke_of_day("en", "2026-09-14", "42")
assert en and en != a
print(f"анекдоти: {len(items)}, обидві мови, один на день")
