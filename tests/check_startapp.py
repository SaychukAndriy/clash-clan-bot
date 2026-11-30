"""Посилання в застосунок: бот пакує ціль — застосунок розпаковує ту саму.

Дві половини живуть у різних мовах, тож перевіряємо їх разом: розійдуться —
застосунок знову відкриватиметься «нізвідки», без клану. Відколи в параметрі
крім чату є ще вкладка й гравець, розійтись стало легше: досить одному боці
змінити роздільник.

Функції беремо СПРАВЖНІ — вирізаємо з обох файлів, а не переписуємо тут.
"""
import ast, io, json, os, re, subprocess, shutil, tempfile

# --- бік бота: справжні функції, разом із залежністю normalize_tag ---
ns = {}
for path, names in (
    ("clan_bot/clan_api.py", {"normalize_tag"}),
    ("clan_bot/handlers_commands.py", {"encode_startapp_chat_id", "build_startapp_param"}),
):
    tree = ast.parse(io.open(path, encoding="utf-8").read())
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(nodes) == len(names), (path, [n.name for n in nodes])
    exec(compile(ast.Module(nodes, []), path, "exec"), ns)

# MINIAPP_TABS — теж справжній список із файла, інакше перевірка ловила б
# вигаданий набір вкладок, а не той, який бот справді дозволяє.
tabs_src = re.search(r"MINIAPP_TABS = \(([^)]*)\)",
                     io.open("clan_bot/handlers_commands.py", encoding="utf-8").read())
assert tabs_src, "MINIAPP_TABS не знайдено"
ns["MINIAPP_TABS"] = tuple(json.loads("[" + tabs_src.group(1).replace("'", '"').rstrip(", \n") + "]"))
encode = ns["encode_startapp_chat_id"]
build = ns["build_startapp_param"]

CHATS = [-1001700000001, -1003500000005, -100, 123456789, 0]

# (що пакуємо) -> (що має розпакуватись)
cases = []
for c in CHATS:
    cases.append(((c, None, None), (str(c), "", "")))
cases += [
    ((-1001700000001, "reports", None), ("-1001700000001", "reports", "")),
    ((-1001700000001, "race", "#8g90yy20"), ("-1001700000001", "race", "8G90YY20")),
    ((-1001700000001, "guide", None), ("-1001700000001", "guide", "")),
    # Невідома вкладка не має відкривати «майже те»: бот сам зводить її до складу.
    ((-1001700000001, "вигадана", None), ("-1001700000001", "roster", "")),
    # Гравець без вкладки — теж склад: саме там живуть картки.
    ((-1001700000001, None, "8G90YY20"), ("-1001700000001", "roster", "8G90YY20")),
]

packed = []
for (chat, tab, player), _ in cases:
    p = build(chat, tab, player)
    # Telegram приймає в startapp лише ці символи. Мінус на початку саме тут і ламався.
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,512}", p), (chat, tab, player, p)
    assert not p.startswith("-"), p
    packed.append(p)

# --- бік застосунку: справжня функція з index.html ---
html = io.open("miniapp/static/index.html", encoding="utf-8").read()
m = re.search(r"function parseStartParam\(raw\) \{.*?\n\}", html, re.S)
assert m, "функцію розкодування не знайдено"
js = m.group(0) + "\nconst out = [];\n" + \
     "\n".join(f"out.push(parseStartParam({json.dumps(p)}));" for p in packed) + \
     "\nout.push(parseStartParam('-1001700000001'));" + \
     "\nout.push(parseStartParam('щось-не-те'));" + \
     "\nout.push(parseStartParam(undefined));" + \
     "\nconsole.log(JSON.stringify(out));"
f = os.path.join(tempfile.gettempdir(), "startapp.js")
io.open(f, "w", encoding="utf-8").write(js)
got = json.loads(subprocess.run([shutil.which("node"), f], capture_output=True,
                                text=True, check=True).stdout)

for i, ((src, want)) in enumerate(zip((c[0] for c in cases), (c[1] for c in cases))):
    g = got[i]
    assert (g["chat"], g["tab"], g["player"]) == want, (src, packed[i], g, want)

# Старе посилання без кодування має й далі працювати: воно є в чатах.
assert got[-3]["chat"] == "-1001700000001", got[-3]
# Сміття не має перетворюватись на чужий чат.
assert got[-2]["chat"] == "" and got[-1]["chat"] == "", got[-2:]

# Вкладка, яку бот здатен назвати, мусить існувати в застосунку — інакше
# посилання відкриє «Склад» і виглядатиме як «кнопка майже працює».
app_tabs = re.search(r"const TABS = \{(.*?)\};", html, re.S)
assert app_tabs, "список вкладок застосунку не знайдено"
known = set(re.findall(r"(\w+):", app_tabs.group(1)))
missing = set(ns["MINIAPP_TABS"]) - known
assert not missing, f"бот шле вкладки, яких немає в застосунку: {missing}"

print(f"startapp: {len(cases)} цілей, вкладок {len(ns['MINIAPP_TABS'])} — усі перевірки пройдено")
