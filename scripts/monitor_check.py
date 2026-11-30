"""
Зовнішній монітор бота — запускає GitHub Actions (`.github/workflows/monitor.yml`), 17.09.2026.

Сповіщення про падіння не може йти з того самого сервера: ліг сервер — мовчить і сповіщення.
Тому перевірка живе на GitHub і пише власнику напряму через Telegram API.

Що вважаємо бідою:
- застосунок не відповідає (`/api/ping`);
- бот не «дихав» понад 10 хв (`bot_heartbeat_age_sec`, пише планувальник бота);
- на сервері не той коміт, що в `main`, хоча з пушу минуло понад 20 хв — автодеплой
  не зібрав код і відкотився (`deploy/autodeploy.sh`), або cron не працює.

Стан між запусками — `monitor_state.json` (кеш Actions): пишемо, коли щось зламалось, раз на
2 години, поки не полагоджено, і один раз «✅ знову працює». Лише стандартна бібліотека.
"""
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

PING_URL = os.environ.get("PING_URL", "https://prostir-clan.duckdns.org/api/ping")
STATE_FILE = os.environ.get("STATE_FILE", "monitor_state.json")
HEARTBEAT_MAX_SEC = 600
DEPLOY_GRACE_SEC = 20 * 60
REPEAT_SEC = 2 * 3600


def fetch_ping(url=PING_URL, tries=3):
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                return json.loads(r.read().decode("utf-8")), None
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(10 * (i + 1))
    return None, str(last)


def problems_of(ping, err, head_sha, head_ts, now):
    if ping is None:
        return [f"застосунок не відповідає ({err})"]
    out = []
    age = ping.get("bot_heartbeat_age_sec")
    if age is None:
        out.append("бот не пише пульс (файл logs/heartbeat відсутній)")
    elif age > HEARTBEAT_MAX_SEC:
        out.append(f"бот мовчить уже {age // 60} хв")
    rev = str(ping.get("revision") or "")
    if head_sha and rev and not head_sha.startswith(rev) and now - head_ts > DEPLOY_GRACE_SEC:
        out.append(f"на сервері {rev[:7]}, а в main {head_sha[:7]} — автодеплой не доїхав")
    return out


def decide(state, problems, now):
    """(текст сповіщення або None, новий стан)."""
    state = dict(state or {})
    if problems:
        new = not state.get("down")
        if new or now - state.get("last_alert", 0) >= REPEAT_SEC:
            since = now if new else state.get("since", now)
            head = "🚨 <b>Бот: біда</b>" if new else f"🚨 <b>Бот досі не працює</b> ({(now - since) // 60} хв)"
            text = head + "\n" + "\n".join("• " + p for p in problems)
            return text, {"down": True, "since": since, "last_alert": now}
        return None, state
    if state.get("down"):
        mins = (now - state.get("since", now)) // 60
        return f"✅ <b>Бот знову працює</b> (простій близько {mins} хв)", {"down": False}
    return None, {"down": False}


def send(text):
    token, chat = os.environ.get("TG_BOT_TOKEN"), os.environ.get("TG_CHAT_ID")
    if not token or not chat:
        print("TG_BOT_TOKEN / TG_CHAT_ID не задані — сповіщення лише в лог:\n" + text)
        return
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=20)


def main():
    now = int(time.time())
    head_sha = os.environ.get("GITHUB_SHA", "")
    try:
        head_ts = int(subprocess.check_output(["git", "log", "-1", "--format=%ct"], text=True).strip())
    except Exception:  # noqa: BLE001
        head_ts = now
    try:
        state = json.load(open(STATE_FILE, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        state = {}
    ping, err = fetch_ping()
    problems = problems_of(ping, err, head_sha, head_ts, now)
    text, state = decide(state, problems, now)
    print("problems:", problems or "немає")
    if text:
        send(text)
    json.dump(state, open(STATE_FILE, "w", encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
