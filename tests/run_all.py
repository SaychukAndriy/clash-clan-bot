"""
Прогнати всі перевірки одним запуском.

    python tests/run_all.py

Кожен файл поруч — самостійний скрипт на assert'ах, без pytest: залежностей у
проєкті мало, а зайва одна коштувала б більше, ніж дає.

Частина тестів працює на КОПІЇ бойової бази (`clan_members.real.json`, лежить у
.gitignore — беруть її через /export_db). Без файлу вони пропускаються, а не
падають: перевірка прав на вигаданих даних нічого не доводить.
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# Ці не мають сенсу без копії бойової бази.
# Імена з префіксом check_ навмисно: файл tests/queue.py затінював стандартний
# модуль Python, і telebot падав на "import queue" — половина набору не запускалась.
NEEDS_REAL_DB = {"check_clan_access.py", "check_member_access.py"}
REAL_DB = os.path.join(ROOT, "clan_members.real.json")


def main():
    have_db = os.path.exists(REAL_DB)
    files = sorted(f for f in os.listdir(HERE) if f.startswith("check_") and f.endswith(".py"))

    failed, skipped = [], []
    for name in files:
        if name in NEEDS_REAL_DB and not have_db:
            skipped.append(name)
            continue
        r = subprocess.run(
            [sys.executable, os.path.join(HERE, name)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        tail = (r.stdout or r.stderr or "").strip().splitlines()
        print(f"{'OK  ' if r.returncode == 0 else 'FAIL'}  {name:20} {tail[-1] if tail else ''}")
        if r.returncode != 0:
            failed.append((name, (r.stderr or r.stdout or "")[-800:]))

    # Усі JS-тести, а не лише check_retry.js: новий файл інакше мовчки не запускався б.
    for js in sorted(f for f in os.listdir(HERE) if f.startswith("check_") and f.endswith(".js")):
        r = subprocess.run(["node", os.path.join(HERE, js)], cwd=ROOT, capture_output=True, text=True)
        ok = r.returncode == 0
        print(f"{'OK  ' if ok else 'FAIL'}  {js}")
        if not ok:
            failed.append((js, (r.stderr or r.stdout)[-400:]))

    print()
    if skipped:
        print(f"пропущено (немає {os.path.basename(REAL_DB)}): {', '.join(skipped)}")
    if failed:
        for name, err in failed:
            print(f"\n--- {name} ---\n{err}")
        print(f"\nзавалено: {len(failed)}")
        return 1
    print("усі перевірки пройдено")
    return 0


if __name__ == "__main__":
    sys.exit(main())
