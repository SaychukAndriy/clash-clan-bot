"""Обрані колоди й набори: розбір заявки, застосування, запис у файл, ключ як у застосунку.

Стережемо:
- сміття в заявці не лягає ні в чергу, ні у файл (вісім карток, еволюції лише
  з цієї колоди, не більше трьох, набір без спільних карток);
- повтор і прибирання відсутнього — тиша, а не помилка; стеля тримається;
- заявка з черги доходить у файл САМЕ цієї людини, а в базу не пише;
- ключ колоди в боті й у застосунку однаковий — інакше сердечко світиться не
  там і не прибирається (функції застосунку запускаємо справжні, через node).
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile

work = tempfile.mkdtemp()
db_path = os.path.join(work, "db.json")
json.dump({"clans": {}, "players": {}}, open(db_path, "w", encoding="utf-8"))
os.environ["DB_FILE"] = db_path

sys.path.insert(0, ".")
from clan_bot import archive_store, miniapp_queue as q   # noqa: E402
from clan_bot import deck_favorites as fav               # noqa: E402

assert archive_store.FAV_DIR.startswith(work), archive_store.FAV_DIR

D1 = {"ids": [26000000, 26000001, 26000002, 26000003, 26000004, 26000005, 26000006, 28000000],
      "evo": [[26000001, 1], [26000000, 2], [26000003, 0]], "tt": 159000001}
D2 = {"ids": [26000010, 26000011, 26000012, 26000013, 26000014, 26000015, 26000016, 28000001],
      "evo": [], "tt": 0}
D3 = dict(D2, ids=D2["ids"][:7] + [26000000])          # ділить картку з D1
D5 = {"ids": [26000020, 26000021, 26000022, 26000023, 26000024, 26000025, 26000026, 28000002], "evo": [], "tt": 0}

# --- 1. Розбір -----------------------------------------------------------------
c = fav.clean_deck(D1)
assert c["evo"] == [[26000000, 2], [26000001, 1]], c   # нульова сходинка відкинута, порядок стійкий
assert fav.clean_deck(dict(D1, ids=D1["ids"][:7])) is None
assert fav.clean_deck(dict(D1, ids=D1["ids"][:7] + [D1["ids"][0]])) is None
assert fav.clean_deck(dict(D1, ids=D1["ids"][:7] + [True])) is None
assert fav.clean_deck(dict(D1, evo=[[99, 1]])) is None, "еволюція чужої картки"
assert fav.clean_deck(dict(D1, evo=[[i, 1] for i in D1["ids"][:4]])) is None, "чотири еволюції"
assert fav.clean_deck(dict(D1, tt="x")) is None
assert fav.clean_set([D1, D2]) and fav.clean_set([D1, D3]) is None, "спільна картка в наборі"
assert fav.clean_set([D1]) is None
assert fav.check_request({"op": "add", "kind": "deck", "deck": D1})
assert fav.check_request({"op": "boom", "kind": "deck", "deck": D1}) is None
# нові КВ-сети в «Обраних» — з 3–4 колод (21.10.2026); старі з двох normalize не викидає
assert fav.check_request({"op": "add", "kind": "set", "decks": [D1, D2]}) is None
assert fav.check_request({"op": "add", "kind": "set", "decks": [D1, D2, D5]})
assert len(fav.normalize({"sets": [{"decks": [D1, D2]}]})["sets"]) == 1
assert fav.check_request({"op": "del", "kind": "set", "key": ""}) is None

# --- 2. Застосування -----------------------------------------------------------
st = fav.normalize({})
add = fav.check_request({"op": "add", "kind": "deck", "deck": D1})
assert fav.apply(st, add, now=1)[0]
assert not fav.apply(st, add, now=2)[0], "повтор мав бути тишею"
assert len(st["decks"]) == 1
assert fav.apply(st, {"op": "del", "kind": "deck", "key": fav.deck_key(D1)})[0]
assert not fav.apply(st, {"op": "del", "kind": "deck", "key": fav.deck_key(D1)})[0]
full = fav.normalize({"decks": [dict(D2, ids=[1000 * k + i for i in range(1, 9)]) for k in range(1, 70)]})
assert len(full["decks"]) == fav.FAV_DECKS_MAX
assert not fav.apply(full, add)[0], "стеля не втрималась"

# --- 3. Через чергу — у файл людини, не в базу ---------------------------------
UID = 5551234
before = open(db_path, "rb").read()
q.enqueue("deck_fav", dict(fav.check_request({"op": "add", "kind": "deck", "deck": D1}), user_id=UID))
q.enqueue("deck_fav", dict(fav.check_request({"op": "add", "kind": "set", "decks": [D1, D2, D5]}), user_id=UID))
q.enqueue("deck_fav", {"op": "add", "kind": "set", "decks": [D1, D3], "user_id": UID})   # бита
assert q.drain() == 2
got = json.load(open(os.path.join(archive_store.FAV_DIR, f"{UID}.json"), encoding="utf-8"))
assert len(got["decks"]) == 1 and len(got["sets"]) == 1, got
assert archive_store.deck_favorites(UID)["sets"][0]["decks"][1]["ids"] == D2["ids"]
assert archive_store.deck_favorites(UID + 1) == {"decks": [], "sets": []}, "чужі обрані"
key = fav.set_key(got["sets"][0]["decks"])
q.enqueue("deck_fav", {"op": "del", "kind": "set", "key": key, "user_id": UID})
assert q.drain() == 1
assert archive_store.deck_favorites(UID)["sets"] == []
assert json.load(open(db_path, encoding="utf-8")) == json.loads(before), "обрані не мають лізти в базу"

# --- 4. Ключ однаковий у боті й у застосунку ----------------------------------
html = io.open("miniapp/static/index.html", encoding="utf-8").read()


def js_fn(name):
    m = re.search(r"^function " + name + r"\(.*?^\}", html, re.S | re.M)
    assert m, f"{name} зник із застосунку"
    return m.group(0)


js = "\n".join(js_fn(n) for n in ("dkFavKey", "dkFavSetKey")) + """
const d1 = %s, d2 = %s;
console.log(JSON.stringify([dkFavKey(d1), dkFavKey(d2), dkFavSetKey([d2, d1])]));
""" % (json.dumps(D1), json.dumps(D2))
out = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
assert out.returncode == 0, out.stderr
k1, k2, ks = json.loads(out.stdout)
assert k1 == fav.deck_key(fav.clean_deck(D1)), (k1, fav.deck_key(fav.clean_deck(D1)))
assert k2 == fav.deck_key(D2)
assert ks == fav.set_key([fav.clean_deck(D1), D2]), (ks, fav.set_key([D1, D2]))

print("обрані: розбір, стеля, черга у файл людини, ключ як у застосунку")
