"""Рух карток за тиждень: історія по днях, вибір бази, зміни, лідери руху.

Скарга (13.09.2026): вкладка «Картки» не міняється. Сусідні нічні зрізи
здебільшого з тих самих боїв, тож щоденна різниця — шум; тепер бот щоночі
дописує день історії, а застосунок показує рух за тиждень.

Стережемо:
- у знімку частки ВСІХ карток, а не топ-40 (картка, що злітає, сиділа поза топом);
- той самий день замінюється, старші за 30 днів випадають;
- база — день «тиждень тому», а поки тижня немає — найстаріший, і `span` чесний;
- у старому знімку (лише топ-40) відсутня картка — «невідомо», а не нуль:
  інакше фальшиве «злітає з нуля»;
- рідкісний хвіст і дрібні зсуви не потрапляють у «злітають/падають»;
- стрілку й графік застосунок малює зі справжніх функцій (node).
"""
import io
import json
import re
import subprocess
import sys

sys.path.insert(0, ".")
from clan_bot import card_trend as ct  # noqa: E402

DAY = 86400
T0 = 1789300000


def snap(ts, cards, evo=None, complete=True):
    s = {"generated": ts, "obs": 1000,
         "cards": [{"id": int(k), "share": round(v, 1)} for k, v in
                   sorted(cards.items(), key=lambda kv: -kv[1])[:2]],
         "evo": [{"id": int(k), "share": v} for k, v in (evo or {}).items()]}
    if complete:
        s["cards_all"] = {str(k): v for k, v in cards.items()}
        s["evo_all"] = {str(k): v for k, v in (evo or {}).items()}
    return s


# --- 1. Знімок мети несе частки всіх карток ----------------------------------
src = io.open("clan_bot/deck_meta.py", encoding="utf-8").read()
assert '"cards_all"' in src and '"evo_all"' in src, "знімок більше не пише частки всіх карток"
run = io.open("clan_bot/deck_meta_run.py", encoding="utf-8").read()
assert "record_card_trend(snap)" in run, "нічний прохід перестав дописувати історію"

# --- 2. День історії й дописування -------------------------------------------
e = ct.day_entry(snap(T0, {"1": 30.0, "2": 10.0, "3": 0.2}))
assert e["complete"] and e["cards"]["3"] == 0.2
old = ct.day_entry(snap(T0, {"1": 30.0, "2": 10.0, "3": 5.0}, complete=False))
assert not old["complete"] and "3" not in old["cards"], "у старому знімку лише топ"
assert ct.day_entry({"generated": T0}) is None, "порожній знімок не є днем"

h = []
for k in range(40):
    h = ct.add_day(h, ct.day_entry(snap(T0 + k * DAY, {"1": 30.0 + k * 0.1})))
assert len(h) == 31, len(h)                      # 30 днів тому включно
again = ct.add_day(h, ct.day_entry(snap(T0 + 39 * DAY + 3600, {"1": 99.0})))
assert len(again) == 31 and again[-1]["cards"]["1"] == 99.0, "той самий день мав замінитись"

# --- 3. База: тиждень тому, а без тижня — найстаріший ---------------------------
assert ct.payload([]) == {"days": 0}
one = ct.add_day([], ct.day_entry(snap(T0, {"1": 30.0})))
assert ct.payload(one)["days"] == 1

short = []
for k, v in enumerate([10.0, 11.0, 12.5]):
    short = ct.add_day(short, ct.day_entry(snap(T0 + k * DAY, {"1": v, "2": 20.0 - k})))
p = ct.payload(short)
assert p["span"] == 2 and p["base"] == ct._day(T0), p
assert p["cards"]["1"]["d"] == 2.5 and p["cards"]["1"]["s"] == [10.0, 11.0, 12.5]
assert p["cards_rise"] == ["1"] and p["cards_fall"] == ["2"], p

week = []
for k in range(10):
    # прохід щоночі стартує не секунда в секунду — база мусить знайтись і так
    week = ct.add_day(week, ct.day_entry(snap(T0 + k * DAY + (k % 3) * 1800, {"1": 10.0 + k})))
p = ct.payload(week)
assert p["span"] == 7 and p["base"] == ct._day(T0 + 2 * DAY), p
assert p["cards"]["1"]["d"] == 7.0

# --- 4. Старий знімок: відсутня картка — невідомо, не нуль ------------------------
mixed = ct.add_day([], old)
mixed = ct.add_day(mixed, ct.day_entry(snap(T0 + 7 * DAY, {"1": 30.0, "2": 9.0, "4": 6.0})))
p = ct.payload(mixed)
assert p["cards"]["4"]["d"] is None, "фальшиве «злітає з нуля»"
assert p["cards"]["4"]["s"] == [None, 6.0]
assert "4" not in p["cards_rise"]
assert p["cards"]["2"]["d"] == -1.0

# --- 5. Шум: рідкісний хвіст і дрібні зсуви ----------------------------------------
noise = ct.add_day([], ct.day_entry(snap(T0, {"1": 20.0, "5": 0.1, "6": 8.0})))
noise = ct.add_day(noise, ct.day_entry(snap(T0 + DAY, {"1": 20.2, "5": 0.4, "6": 8.0})))
p = ct.payload(noise)
assert "5" not in p["cards"], "хвіст рідкісних карток — шум"
assert p["cards_rise"] == [] and p["cards_fall"] == [], p

# --- 6. Стрілка й графік у застосунку -----------------------------------------------
html = io.open("miniapp/static/index.html", encoding="utf-8").read()


def js_fn(name):
    m = re.search(r"^function " + name + r"\(.*?^\}", html, re.S | re.M)
    assert m, f"{name} зник із застосунку"
    return m.group(0)


js = "\n".join(js_fn(n) for n in ("dkDelta", "dkSpark")) + """
console.log(JSON.stringify([
  dkDelta({d: 1.26}), dkDelta({d: -0.4}), dkDelta({d: 0.04}), dkDelta({d: null}),
  dkSpark({d: 1, s: [1, 2]}), dkSpark({d: 1, s: [null, 1, 2, 3]}), dkSpark({d: 0, s: [5, 5, 5]}),
]));
"""
out = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
assert out.returncode == 0, out.stderr
up, down, flat, none, sp2, sp3, spflat = json.loads(out.stdout)
assert "up" in up and "1.3" in up, up
assert "down" in down and "0.4" in down, down
assert "±" in flat and "up" not in flat, flat
assert none == '<span class="dk-dl"></span>', none
assert sp2 == "", "по двох точках графік не малюємо"
assert "polyline" in sp3 and "up" in sp3 and "NaN" not in sp3, sp3
assert "NaN" not in spflat and "polyline" in spflat, spflat

print("рух карток: частки всіх карток, база тиждень тому, невідоме не нуль, шум відсіяний")
