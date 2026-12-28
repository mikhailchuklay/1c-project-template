#!/usr/bin/env bash
# Монитор задачи headless-агента для архитектора (docs/headless-agent.md, «Следи сам, а не жди статуса»).
#
# Раз в минуту читает по ssh состояние задачи (`agent-state get`), свежесть файлов и процессы агента
# и печатает строку только при событии:
#   state=<состояние> ...   — состояние сменилось;
#   IDLE: ...               — файлы не менялись дольше порога (один раз до возобновления активности);
#   ssh fail                — нет связи; монитор ждёт минуту и продолжает (обрыв ssh не завершает его).
# Завершается с кодом 0, когда задача пришла в review, question, error или committed
# (итоговое состояние при живом процессе агента до первого «working» считается хвостом прошлого прогона);
# с --exit-on-idle — с кодом 3 при первом IDLE (архитектору пора посмотреть на агента).
#
# Запускать фоновой командой Bash (run_in_background): она не ограничена 30 минутами,
# как инструмент Monitor, и будит архитектора по выходу скрипта. Скрипт — из tools/ рабочей копии,
# не копия во временной папке.
#
# Активность — по mtime файлов рабочего дерева и ~/tasks/<task> (без .git), а не по росту run-N.log:
# харнес cursor с `-p --output-format json` пишет лог только в конце прогона, и «лог не растёт»
# давало ложный IDLE (задача #43 1c-integration-api-bp).
#
# Отчёт по контейнерам (--report) — то, чего не видно из ожидания одной задачи (#166):
#   ЗАВИСЛА   задача в working, а процесса агента (pid из agent-status.json) нет;
#   БЕЗ ОТВЕТА задача в question дольше порога (--question-hours, по умолчанию 4 часа);
#   ЖДЁТ РЕВЬЮ задача в review дольше порога (--review-hours, по умолчанию 1 час): агент сдал и стоит (#201);
#   ДИСК      свободное место на диске данных контейнера (~/tasks, ~/work): предупреждение, когда до порога
#             остановки (--disk-stop-gb, по умолчанию 20 ГБ — workspace-hygiene) осталось меньше 10 ГБ.
# Запускать перед выдачей задачи и раз в день вместе с tools/agent-tasks-audit.sh.
#
# Только чтение: в контейнере ничего не меняет.
#
# Пример (фоновое ожидание после agent-run):
#   tools/agent-monitor.sh --exit-on-idle 1 advance-limits-43 25 issue-43-advance-limits
set -uo pipefail

usage() {
	cat <<EOF
Использование: $0 [--once | --exit-on-idle] <контейнер> <task> [idle-минуты] [рабочее-дерево]
               $0 --report [--question-hours N] [--review-hours N] [--disk-stop-gb N] <контейнер>...
  контейнер       номер контейнера агента: 1, 2, 3 (контейнер dev-agent<N>) или полное имя
  task            идентификатор задачи agent-state
  idle-минуты     порог предупреждения IDLE, по умолчанию 25
  рабочее-дерево  каталог рабочего дерева задачи: имя в ~/work или абсолютный путь в контейнере;
                  по умолчанию следить только за ~/tasks/<task>
  --once          один замер, вывод «state возраст процессы», без ожидания
  --exit-on-idle  выйти с кодом 3 при первом IDLE (по умолчанию — предупредить и ждать дальше)
  --report        отчёт по контейнерам вместо ожидания задачи: задачи в working без процесса агента,
                  задачи в question без ответа и в review без ревью дольше порога, свободное место
                  на диске данных
  --question-hours N  порог «question без ответа», часов (по умолчанию 4)
  --review-hours N    порог «review без ответа архитектора», часов (по умолчанию 1)
  --disk-stop-gb N    порог остановки записи на диск, ГБ (по умолчанию 20); предупреждение — когда
                      свободного места меньше порога плюс 10 ГБ

Коды возврата: 0 — задача в review/question/error/committed; 3 — IDLE (с --exit-on-idle);
1 — ssh fail при --once; 2 — ошибка аргументов.
С --report: 0 — замечаний нет; 4 — есть зависшие или ждущие задачи либо мало места; 1 — нет связи с контейнером.

Переменные окружения:
  AGENT_SSH_HOST          ssh-алиас хоста контейнеров (по умолчанию dev-workplaces-via-services)
  AGENT_CONTAINER_PREFIX  префикс, приписываемый к аргументу как есть (по умолчанию не задан)
  AGENT_EXEC_USER         пользователь docker exec (по умолчанию dev)
  AGENT_MONITOR_INTERVAL  пауза между замерами, секунд (по умолчанию 60)
  AGENT_MONITOR_WINDOW    окно поиска свежих файлов, минут (по умолчанию 600)
EOF
}

ONCE=0
EXIT_ON_IDLE=0
REPORT=0
QUESTION_HOURS=4
REVIEW_HOURS=1
DISK_STOP_GB=20
while [[ "${1:-}" == -* ]]; do
	case "$1" in
		--once) ONCE=1; shift ;;
		--exit-on-idle) EXIT_ON_IDLE=1; shift ;;
		--report) REPORT=1; shift ;;
		--question-hours) [[ "${2:-}" =~ ^[0-9]+$ ]] || { usage >&2; exit 2; }; QUESTION_HOURS=$2; shift 2 ;;
		--review-hours) [[ "${2:-}" =~ ^[0-9]+$ ]] || { usage >&2; exit 2; }; REVIEW_HOURS=$2; shift 2 ;;
		--disk-stop-gb) [[ "${2:-}" =~ ^[0-9]+$ ]] || { usage >&2; exit 2; }; DISK_STOP_GB=$2; shift 2 ;;
		-h|--help) usage; exit 0 ;;
		*) echo "Неизвестный параметр: $1" >&2; usage >&2; exit 2 ;;
	esac
done
if ((REPORT)); then
	[[ $# -ge 1 ]] || { usage >&2; exit 2; }
elif [[ $# -lt 2 ]]; then usage >&2; exit 2; fi

SSH_HOST=${AGENT_SSH_HOST:-dev-workplaces-via-services}
# Имя контейнера: номер N -> dev-agent<N> (универсальные контейнеры с 21.11.2026), полное имя dev-agent… — как есть,
# прежний суффикс по харнесу (cursor1) -> dev-agent-cursor1. AGENT_CONTAINER_PREFIX, если задан, просто приписывается.
agent_container() {
	if [[ -n "${AGENT_CONTAINER_PREFIX:-}" ]]; then printf '%s%s' "$AGENT_CONTAINER_PREFIX" "$1"
	elif [[ "$1" == dev-agent* ]]; then printf '%s' "$1"
	elif [[ "$1" =~ ^[0-9]+$ ]]; then printf 'dev-agent%s' "$1"
	else printf 'dev-agent-%s' "$1"; fi
}
EXEC_USER=${AGENT_EXEC_USER:-dev}

# --- Отчёт по контейнерам (--report) ------------------------------------------------------------
# Удалённая часть читает ~/tasks/*/agent-status.json (state, pid, updated_at, message) и statvfs каталогов данных.
REPORT_PY=$(cat <<'PY'
import datetime, json, os, sys
question_hours = int(os.environ.get("QUESTION_HOURS") or 4)
review_hours = int(os.environ.get("REVIEW_HOURS") or 1)
stop_gb = int(os.environ.get("DISK_STOP_GB") or 20)
margin_gb = 10
home = os.path.expanduser("~")
tasks = os.path.join(home, "tasks")
now = datetime.datetime.now(datetime.timezone.utc)

def age(stamp):
    """Возраст отметки updated_at (UTC, «2026-12-25T01:55:34Z») в часах; None — не разобрать."""
    try:
        when = datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None
    return (now - when).total_seconds() / 3600

def shown(hours):
    if hours is None:
        return "время неизвестно"
    return "%d д" % (hours // 24) if hours >= 48 else "%d ч" % hours

def alive(pid):
    try:
        os.kill(int(pid), 0)
    except (TypeError, ValueError, ProcessLookupError):
        return False
    except PermissionError:
        return True
    return True

found = 0
for t in sorted(os.listdir(tasks) if os.path.isdir(tasks) else []):
    try:
        st = json.load(open(os.path.join(tasks, t, "agent-status.json"), encoding="utf-8"))
    except Exception:
        continue
    state, hours = st.get("state"), age(st.get("updated_at"))
    if state == "working" and not alive(st.get("pid")):
        found += 1
        print("ЗАВИСЛА     %-36s working без процесса агента (pid %s), состояние не менялось %s"
              % (t, st.get("pid") or "не записан", shown(hours)))
    elif state == "question" and (hours is None or hours >= question_hours):
        found += 1
        first = ((st.get("message") or "").strip().splitlines() or [""])[0][:120]
        print("БЕЗ ОТВЕТА  %-36s question %s%s" % (t, shown(hours), (": " + first) if first else ""))
    elif state == "review" and (hours is None or hours >= review_hours):
        found += 1
        print("ЖДЁТ РЕВЬЮ  %-36s review %s, с %s" % (t, shown(hours), st.get("updated_at") or "?"))
seen = set()
for path in (tasks, os.path.join(home, "work")):
    try:
        dev, vfs = os.stat(path).st_dev, os.statvfs(path)
    except OSError:
        continue
    if dev in seen:
        continue
    seen.add(dev)
    free, total = vfs.f_bavail * vfs.f_frsize / 2**30, vfs.f_blocks * vfs.f_frsize / 2**30
    used = 100 - (100 * vfs.f_bavail // vfs.f_blocks if vfs.f_blocks else 0)
    line = "%-11s %s: свободно %d ГБ из %d (занято %d %%), порог остановки %d ГБ" % (
        "ДИСК", path.replace(home, "~", 1), free, total, used, stop_gb)
    if free < stop_gb:
        found += 1
        line += " — ПОРОГ ПРОЙДЕН: тяжёлые файлы не писать, освободить место"
    elif free < stop_gb + margin_gb:
        found += 1
        line += " — МАЛО МЕСТА: до порога %d ГБ" % (free - stop_gb)
    print(line)
print("ИТОГО       замечаний: %d" % found)
sys.exit(4 if found else 0)
PY
)
if ((REPORT)); then
	rc=0
	for arg in "$@"; do
		[[ "$arg" =~ ^[a-z0-9-]+$ ]] || { echo "Недопустимое имя контейнера: $arg" >&2; exit 2; }
		c=$(agent_container "$arg")
		echo "== $c"
		# shellcheck disable=SC2029  # имена контейнера и пользователя раскрываются локально намеренно
		ssh -o ConnectTimeout=20 -o BatchMode=yes "$SSH_HOST" \
			docker exec -u "$EXEC_USER" -e QUESTION_HOURS="$QUESTION_HOURS" -e REVIEW_HOURS="$REVIEW_HOURS" -e DISK_STOP_GB="$DISK_STOP_GB" -i "$c" python3 - <<<"$REPORT_PY"
		r=$?
		case $r in 0) ;; 4) rc=4 ;; *) echo "ssh fail ($c, код $r)" >&2; exit 1 ;; esac
	done
	exit $rc
fi

C=$1
T=$2
IDLE=${3:-25}
W=${4:-}
CONTAINER=$(agent_container "$C")
INTERVAL=${AGENT_MONITOR_INTERVAL:-60}
WINDOW=${AGENT_MONITOR_WINDOW:-600}

for n in "$IDLE" "$INTERVAL" "$WINDOW"; do
	[[ "$n" =~ ^[0-9]+$ ]] || { echo "Ожидалось целое число, получено: $n" >&2; exit 2; }
done

# Замер внутри контейнера. Скрипт идёт через stdin (`bash -s`), аргументы — позиционные:
# без вложенного экранирования кавычек на пути ssh → docker exec → bash.
# Вывод: "<state> <возраст активности, мин> <число процессов агента>"; state "?" — agent-state не ответил.
# shellcheck disable=SC2016  # переменные раскрываются в контейнере
REMOTE='
T=$1; W=$2; WINDOW=$3
st=$(agent-state get "$T" 2>/dev/null | python3 -c "import sys,json;print(json.load(sys.stdin)[\"state\"])" 2>/dev/null)
dirs=("$HOME/tasks/$T")
if [ -n "$W" ]; then case "$W" in /*) dirs+=("$W");; *) dirs+=("$HOME/work/$W");; esac; fi
nw=$(find "${dirs[@]}" -type f -newermt "$WINDOW minutes ago" -not -path "*/.git/*" -printf "%T@\n" 2>/dev/null | sort -n | tail -1 | cut -d. -f1)
if [ -n "$nw" ]; then age=$(( ($(date +%s) - nw) / 60 )); else age=$WINDOW; fi
p=$(pgrep -u "$(id -un)" -f "1cv8|vrunner |cursor-agent|codex|dsh" | wc -l)
echo "${st:-?} $age $p"
'

probe() {
	# shellcheck disable=SC2029  # имена контейнера и пользователя раскрываются локально намеренно
	ssh -o ConnectTimeout=20 -o BatchMode=yes "$SSH_HOST" \
		"docker exec -i -u $EXEC_USER $CONTAINER bash -s -- $(printf '%q ' "$T" "$W" "$WINDOW")" <<<"$REMOTE" 2>/dev/null
}

if [[ $ONCE -eq 1 ]]; then
	out=$(probe) || { echo "ssh fail" >&2; exit 1; }
	echo "$out"
	exit 0
fi

prev=""
idle_warned=0
seen_working=0
while true; do
	if ! out=$(probe) || [[ -z "$out" ]]; then
		echo "ssh fail"
		sleep "$INTERVAL"
		continue
	fi
	read -r st age procs <<<"$out"
	if [[ "$st" != "$prev" ]]; then
		echo "state=$st (activity age ${age}m, procs $procs)"
		prev=$st
		idle_warned=0
	fi
	[[ "$st" == working ]] && seen_working=1
	# Итоговое состояние при живом процессе агента и без увиденного «working» — хвост прошлого прогона:
	# agent-run ещё не перевёл задачу в working (ложная «сдача» в #106 1c-integration-api-bp, 19.11.2026).
	case "$st" in review | question | error | committed)
		if ((seen_working)) || [[ "${procs:-0}" -eq 0 ]]; then exit 0; fi ;;
	esac
	if [[ "${age:-0}" -ge "$IDLE" ]]; then
		if [[ $idle_warned -eq 0 ]]; then
			echo "IDLE: no file activity ${age}m, procs $procs"
			((EXIT_ON_IDLE)) && exit 3
			idle_warned=1
		fi
	else
		idle_warned=0
	fi
	sleep "$INTERVAL"
done
