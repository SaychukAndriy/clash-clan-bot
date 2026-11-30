#!/usr/bin/env bash
# Резервні копії бази. Запускається з cron на СЕРВЕРІ раз на годину.
#
#   0 * * * * /root/mybot1/deploy/backup_db.sh >> /var/log/mybot_backup.log 2>&1
#
# Навіщо, якщо є clan_members.json.bak: той .bak перезаписується на КОЖНОМУ
# збереженні, тобто це стан «одне збереження тому». Від зіпсованих даних він не
# рятує зовсім — через секунду в ньому буде та сама помилка.
#
# Що втрачається разом із базою: прив'язки гравців до Telegram (сотні, і
# відновлюються лише руками), налаштування кланів, журнал вступів і виходів,
# знімки днів гонки (офіційне API розбивки по днях НЕ МАЄ — не відновити
# ніяк) і власний архів тижнів КВ. Гра віддає лише останні ~10 тижнів, тож
# усе, що старше, існує тільки тут.
#
# Робимо це ОКРЕМИМ скриптом із cron, а не всередині бота: копія, яку робить
# бот, не з'явиться саме тоді, коли бот зламався — а це рівно той випадок,
# заради якого вона й потрібна.

set -euo pipefail

REPO_DIR="/root/mybot1"
DB="$REPO_DIR/clan_members.json"
DEST="$REPO_DIR/backups"
KEEP_HOURLY=48      # дві доби погодинно
KEEP_DAILY=60       # два місяці подобово

LOCKFILE="/tmp/mybot_backup.lock"
exec 9>"$LOCKFILE"
flock -n 9 || exit 0

[ -f "$DB" ] || { echo "[$(date '+%F %T')] бази немає: $DB"; exit 1; }

mkdir -p "$DEST/hourly" "$DEST/daily"

# Перевіряємо, що це взагалі цілий JSON, ДО того як покласти в копії.
# Інакше одного дня в архіві лежатиме півсотні копій биття, і жодної цілої.
if ! python3 -c "import json,sys; json.load(open(sys.argv[1],encoding='utf-8'))" "$DB" 2>/dev/null; then
    echo "[$(date '+%F %T')] БАЗА НЕ ЧИТАЄТЬСЯ ЯК JSON — копію не роблю"
    exit 1
fi

STAMP=$(date '+%Y%m%d-%H%M')
OUT="$DEST/hourly/clan_members-$STAMP.json.gz"

gzip -c "$DB" > "$OUT.tmp"
mv "$OUT.tmp" "$OUT"

# Архіви — окремі файли, у копію бази вони не потрапляють. 16.09.2026 через це
# випадково видалений Clash_UA втратив 3 тижні КВ і журнал складу. Тепер тека
# archive/ (тижні, колоди, події, історія гравців, кошик) копіюється поруч.
ARCH="$DEST/hourly/archive-$STAMP.tar.gz"
if [ -d "$REPO_DIR/archive" ]; then
    tar -czf "$ARCH.tmp" -C "$REPO_DIR" archive
    mv "$ARCH.tmp" "$ARCH"
fi

# Раз на добу — окрема довша полиця. Годинні швидко витісняються, а помилку в
# даних помічають не за дві години, а за тиждень.
if [ "$(date '+%H')" = "04" ]; then
    cp "$OUT" "$DEST/daily/clan_members-$(date '+%Y%m%d').json.gz"
    [ -f "$ARCH" ] && cp "$ARCH" "$DEST/daily/archive-$(date '+%Y%m%d').tar.gz"
fi

# Прибирання: лишаємо N найновіших у кожній полиці.
# Окремо для кожного виду (база й архіви лежать в одній полиці).
prune() {
    local dir="$1" keep="$2" prefix="$3"
    local n
    # grep без збігів повертає 1, а set -o pipefail зробив би з цього падіння скрипта.
    n=$(ls -1 "$dir" 2>/dev/null | { grep "^$prefix" || true; } | wc -l)
    if [ "$n" -gt "$keep" ]; then
        ls -1t "$dir" | grep "^$prefix" | tail -n +$((keep + 1)) | while read -r f; do
            rm -f "$dir/$f"
        done
    fi
}
for kind in clan_members- archive-; do
    prune "$DEST/hourly" "$KEEP_HOURLY" "$kind"
    prune "$DEST/daily" "$KEEP_DAILY" "$kind"
done

SIZE=$(du -h "$OUT" | cut -f1)
echo "[$(date '+%F %T')] копія $SIZE → $OUT (погодинних: $(ls -1 "$DEST/hourly" | wc -l), подобових: $(ls -1 "$DEST/daily" | wc -l))"
