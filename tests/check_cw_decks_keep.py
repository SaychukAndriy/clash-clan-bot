"""
КВ-колоди в профілі не зникають, коли івент витіснив КВ-бої з журналу гри (16.10.2026):
`deck_meta_run.carry_over` тримає попередні колоди гравця зі складу 21 день, а `matchups.player_decks`
відновлює їх з архіву боїв 1 на 1, якщо в архіві колод гравця немає зовсім.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from clan_bot import deck_meta_run as R, matchups as M  # noqa: E402

now = 2_000_000_000
prev = {"generated": now - 86400, "players": {"OLD": [{"ids": [1] * 8}], "GONE": [{"ids": [2] * 8}],
                                              "STALE": [{"ids": [3] * 8}]},
        "seen": {"OLD": now - 3 * 86400, "STALE": now - 30 * 86400}}
decks, seen = R.carry_over(prev, {"NEW": [{"ids": [4] * 8}]}, ["#NEW", "#OLD", "#STALE"], now=now)
assert set(decks) == {"NEW", "OLD"}, decks                      # GONE вийшов, STALE — давніше за 21 день
assert seen == {"NEW": now, "OLD": now - 3 * 86400}, seen

deck = lambda b: tuple(range(b, b + 8))  # noqa: E731
rec = {"decks": [list(deck(0)), list(deck(100)), list(deck(4)), list(deck(200))],
       "b": {"k1": [10, "ME", 0, 1, 1], "k2": [11, "ME", 0, 1, 0], "k3": [12, "ME", 2, 1, 1],
             "k4": [13, "ME", 3, 1, 1], "k5": [14, "OTHER", 3, 1, 1]}}
pd = M.player_decks(rec, "#me")
assert [d["ids"][0] for d in pd] == [0, 200], pd                  # колода 4..11 ділить картки з 0..7 — мимо
assert pd[0]["uses"] == 2 and pd[0]["wins"] == 1 and pd[0]["evo"] == []

app = open(os.path.join(ROOT, "miniapp", "app.py"), encoding="utf-8").read()
assert "matchups.player_decks(archive_store.matchups_for(clan_tag), ptag)" in app and '"cw_decks_src": cw_src,' in app
print("check_cw_decks_keep: ok")
