"""
▲/▼ біля колод (card_trend.arch_moves, 24.11.2026) і рівень колекції з бази в /rating
(clan_api.resolve_player_level_for_analytics — без запиту до гри, якщо число вже є).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import templates_db  # noqa: E402

templates_db.set_read_only(True)
from clan_bot import card_trend as T  # noqa: E402

DAY = 86400
now = 1_800_000_000
A = {"ids": [1, 2, 3, 4, 5, 6, 7, 8], "share": 5.0}
B = {"ids": [9, 10, 11, 12, 13, 14, 15, 16], "share": 3.0}
C = {"ids": [20, 21, 22, 23, 24, 25, 26, 27], "share": 2.6}
filler = {f"x{i}": 0.1 for i in range(T.ARCH_KEEP - 2)}


def entry(ts, since, arch):
    return {"generated": ts, "since": since, "arch": arch}


ka, kb, kc = T.arch_key(A), T.arch_key(B), T.arch_key(C)
hist = [entry(now - 7 * DAY, 100, {ka: 5.4, kb: 2.95, **filler}), entry(now, 100, {ka: 5.0, kb: 3.0, kc: 2.6})]
m = T.arch_moves(hist, [A, B, C], now=now)
assert m[ka] == {"d": -0.4} and m[kb] == {"d": 0} and m[kc] == {"new": True}, m

# інший сезон тиждень тому — не порівнюємо; історії менше 5 днів — стрілок немає
assert T.arch_moves([entry(now - 7 * DAY, 99, {ka: 5.4}), entry(now, 100, {ka: 5.0})], [A], now=now) == {}
assert T.arch_moves([entry(now - 3 * DAY, 100, {ka: 5.4}), entry(now, 100, {ka: 5.0})], [A], now=now) == {}
# старі дні без "arch" (до 24.11) — пропускаються, не падають
assert T.arch_moves([{"generated": now - 7 * DAY, "cards": {}}, entry(now, 100, {ka: 5.0})], [A], now=now) == {}

e = T.day_entry({"generated": now, "obs": 10, "since": 100, "arch": [A, B], "cards": [], "evo": []})
assert e["arch"] == {ka: 5.0, kb: 3.0} and e["since"] == 100

# рівень колекції: є в базі — гру не питаємо
from clan_bot import clan_api as C_  # noqa: E402

calls = []
orig = C_.player_api_request
C_.player_api_request = lambda t, *a, **k: calls.append(t) or None
try:
    assert C_.resolve_player_level_for_analytics("#AAA", p_db={"collection_level": 2226}) == 2226 and not calls
    C_.resolve_player_level_for_analytics("#BBB", p_db={})
    assert calls == ["BBB"], calls
finally:
    C_.player_api_request = orig
print("Рух колод за тиждень і рівень колекції з бази — ok")
