#!/usr/bin/env bash
# Аудит уборки за закрытыми задачами агентов (SVC-033-I §2 «Уборка за задачей», docs/headless-agent.md «Уборка»).
# ТОЛЬКО ЧТЕНИЕ: ничего не удаляет.
#
# По каждому контейнеру печатает committed-задачи, за которыми остался мусор:
#   - выгрузка конфигурации — каталог с Configuration.xml от 20 МБ (в том числе в evidence/: эталон там — тоже мусор);
#   - файлы .dt и .1CD, .cf вне out/;
#   - .cf в out/, если проект ведётся через хранилище (REPOSITORY_PATH): версия committed-задачи уже в хранилище.
#     Признак — поле repository статуса (или cleanup.repository), иначе .dev.env рабочего каталога задачи (файл workspace).
#     Не определился (рабочее дерево удалено) — строка «проверь», а не «мусор»;
#   - каталог задачи больше --min-mb (по умолчанию 100 МБ);
#   - рабочее дерево ~/work/<каталог> committed-задачи, которое ещё на месте;
#   - копии эталонов типовых в клонах (~/work/<клон>/base/ с Configuration.xml) — эталон читается из
#     /opt/1c-standard-configs, копия в клоне — дубль.
# Отмеченное `agent-state set … --keep-large "<причина>"` печатается с причиной.
#
# Когда запускать: после committed своей задачи (шаг готовности «Уборка») и раз в неделю вместе со scorecard.
# Убирать найденное: рабочие деревья — tools/agent-workspace-cleanup.sh; выгрузки в каталоге задачи — архитектор
# задачи (или агент повторным ходом); копии эталонов в клонах — только с согласия архитектора проекта.
#
# Пример:
#   tools/agent-tasks-audit.sh 1 2            # контейнеры dev-agent1, dev-agent2
#   tools/agent-tasks-audit.sh --min-mb 300 2
set -uo pipefail

usage() {
	cat <<EOF
Использование: $0 [--min-mb N] <контейнер>...
  контейнер   номер контейнера агента: 1, 2, 3 (dev-agent<N>) или полное имя
  --min-mb N  порог размера каталога committed-задачи, МБ (по умолчанию 100)

Коды возврата: 0 — мусора нет; 1 — найден мусор; 2 — ошибка аргументов; 3 — ssh/docker недоступен.

Переменные окружения: AGENT_SSH_HOST (по умолчанию dev-workplaces-via-services), AGENT_CONTAINER_PREFIX,
AGENT_EXEC_USER (по умолчанию dev) — как у tools/agent-workspace-cleanup.sh.
EOF
}

MIN_MB=100
while [[ "${1:-}" == -* ]]; do
	case "$1" in
		--min-mb) [[ "${2:-}" =~ ^[0-9]+$ ]] || { usage >&2; exit 2; }; MIN_MB=$2; shift 2 ;;
		-h|--help) usage; exit 0 ;;
		*) echo "Неизвестный параметр: $1" >&2; usage >&2; exit 2 ;;
	esac
done
[[ $# -ge 1 ]] || { usage >&2; exit 2; }

HOST="${AGENT_SSH_HOST:-dev-workplaces-via-services}"
EXEC_USER="${AGENT_EXEC_USER:-dev}"
agent_container() {
	if [[ -n "${AGENT_CONTAINER_PREFIX:-}" ]]; then printf '%s%s' "$AGENT_CONTAINER_PREFIX" "$1"
	elif [[ "$1" == dev-agent* ]]; then printf '%s' "$1"
	elif [[ "$1" =~ ^[0-9]+$ ]]; then printf 'dev-agent%s' "$1"
	else printf 'dev-agent-%s' "$1"; fi
}

REMOTE=$(cat <<'PY'
import json, os, sys
min_mb = int(os.environ.get("MIN_MB") or 100)
dump_min = 20 * 1048576
home = os.path.expanduser("~")
tasks, work = os.path.join(home, "tasks"), os.path.join(home, "work")

def du(path):
    t = 0
    for r, ds, fs in os.walk(path):
        for n in fs:
            try:
                t += os.lstat(os.path.join(r, n)).st_size
            except OSError:
                pass
    return t

def env_value(ws, key):
    """Значение ключа из <ws>/.dev.env; None — файла нет. Разбор как в agent-state (base_key)."""
    val = ""
    try:
        with open(os.path.join(ws, ".dev.env"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("export "):
                    line = line[7:].lstrip()
                k, sep, v = line.partition("=")
                if line.startswith("#") or not sep or k.strip() != key:
                    continue
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                    v = v[1:-1].strip()
                val = v
    except OSError:
        return None
    return val

def in_repository(st, ws):
    """Проект ведётся через хранилище: True / False / None — не определить."""
    for src in (st, st.get("cleanup") or {}):
        if isinstance(src.get("repository"), bool):
            return src["repository"]
    val = env_value(ws, "REPOSITORY_PATH") if ws else None
    return None if val is None else bool(val)

def findings(tdir, repo):
    out, check = [], []
    for r, ds, fs in os.walk(tdir):
        rel = os.path.relpath(r, tdir)
        if "Configuration.xml" in fs and rel != ".":
            s = du(r)
            if s >= dump_min:
                out.append("%s %dМБ выгрузка конфигурации" % (rel, s // 1048576)); ds[:] = []; continue
        ds[:] = [d for d in ds if d != ".git"]
        top = rel.split(os.sep)[0]
        for n in fs:
            low = n.lower()
            in_out = low.endswith(".cf") and top == "out"
            k = ("выгрузка .dt" if low.endswith(".dt") else "база .1CD" if low.endswith(".1cd")
                 else ".cf вне out/" if low.endswith(".cf") and top != "out"
                 else ".cf в out/ проекта с хранилищем" if in_out and repo
                 else ".cf в out/, проект с хранилищем или нет — не определено" if in_out and repo is None else None)
            if k:
                p = os.path.join(r, n)
                (check if in_out and repo is None else out).append(
                    "%s %dМБ %s" % (os.path.relpath(p, tdir), os.lstat(p).st_size // 1048576, k))
    return out, check

found = 0
for t in sorted(os.listdir(tasks) if os.path.isdir(tasks) else []):
    try:
        st = json.load(open(os.path.join(tasks, t, "agent-status.json"), encoding="utf-8"))
    except Exception:
        continue
    if st.get("state") != "committed":
        continue
    tdir = os.path.join(tasks, t)
    ws = ""
    try:
        ws = open(os.path.join(tdir, "workspace"), encoding="utf-8").read().strip()
    except OSError:
        pass
    (f, check), mb = findings(tdir, in_repository(st, ws)), du(tdir) // 1048576
    ws_left = ws if ws and os.path.isdir(ws) and os.path.isfile(os.path.join(ws, ".git")) else ""
    if not f and not check and mb <= min_mb and not ws_left:
        continue
    found += 1
    keep = (st.get("cleanup") or {}).get("keep_large", "")
    print("ЗАДАЧА  %-36s %6dМБ  committed %s  %s" % (t, mb, (st.get("updated_at") or "")[:10], st.get("pr_url") or "без PR"))
    for x in f:
        print("        мусор: " + x)
    for x in check:
        print("        проверь: " + x)
    if ws_left:
        print("        рабочее дерево на месте: %s (%dМБ) — tools/agent-workspace-cleanup.sh" % (ws_left, du(ws_left) // 1048576))
    if keep:
        print("        оставлено осознанно: " + keep)
for c in sorted(os.listdir(work) if os.path.isdir(work) else []):
    base = os.path.join(work, c, "base")
    if not os.path.isdir(os.path.join(work, c, ".git")) or not os.path.isdir(base) or os.path.islink(base):
        continue
    for d in sorted(os.listdir(base)):
        p = os.path.join(base, d)
        if os.path.isfile(os.path.join(p, "Configuration.xml")) and not os.path.islink(p):
            found += 1
            print("ЭТАЛОН  %s/base/%s %dМБ — копия эталона в клоне; одна копия — /opt/1c-standard-configs (runbook dev-agents)"
                  % (c, d, du(p) // 1048576))
print("ИТОГО   найдено: %d" % found)
sys.exit(1 if found else 0)
PY
)

rc=0
for arg in "$@"; do
	[[ "$arg" =~ ^[a-z0-9-]+$ ]] || { echo "Недопустимое имя контейнера: $arg" >&2; exit 2; }
	c=$(agent_container "$arg")
	echo "== $c"
	ssh -o BatchMode=yes -o ConnectTimeout=15 "$HOST" \
		docker exec -u "$EXEC_USER" -e MIN_MB="$MIN_MB" -i "$c" nice -n19 python3 - <<<"$REMOTE"
	r=$?
	case $r in 0) ;; 1) rc=1 ;; *) echo "ssh/docker exec не прошёл ($c, код $r)" >&2; exit 3 ;; esac
done
exit $rc
