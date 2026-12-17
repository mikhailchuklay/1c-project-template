#!/usr/bin/env bash
# Рабочее дерево задачи агента (git worktree) — по умолчанию без исходников основной конфигурации.
#
# Зачем: выгрузка типовой в src/cf — это гигабайты (himtrust-upp: 6,4 ГБ из 6,4 ГБ дерева, .git — 0,8 ГБ).
# Задаче, которая правит только расширение (src/cfe/<EXTENSION_NAME>), src/cf не нужен: код типовой агент читает
# через MCP и эталон /opt/1c-standard-configs, проверки расширения (release-gate.sh extension, check-bsl-calls.py
# по src/cfe) src/cf не открывают. Полное дерево на каждую задачу на общем диске контейнеров (dev-workplaces, 06.12.2026:
# /data на 97%) не даёт вести две задачи параллельно.
#
# Что делает:
#   1. git worktree add --no-checkout <каталог> (новая ветка от --from или существующая ветка);
#   2. без src/cf — sparse-checkout (non-cone) «всё, кроме /<EXPORT_PATH>/»: файлы src/cf остаются в индексе и
#      в коммитах, но не выгружаются на диск; настройка пишется в config.worktree этого дерева, базовый клон и
#      другие деревья не меняются;
#   3. выгружает файлы и копирует из базового клона неотслеживаемое, без чего агент работает без MCP и секретов:
#      .dev.env, .dsh/agent.env, .mcp.json, .codex/config.toml, AGENTS.local.md (docs/headless-agent.md, «Готовь рабочее
#      дерево полностью»), и печатает адреса data-MCP из скопированных файлов — их переводят на стенд задачи.
#
# Режим по умолчанию: без src/cf, если в .dev.env задан EXTENSION_NAME (проект с расширением); иначе — полное
# дерево (правится основная конфигурация). Явно: --no-cf / --with-cf.
# Задаче понадобилась основная конфигурация позже: git -C <каталог> sparse-checkout disable (выгрузит src/cf).
#
# Запускать в базовом клоне или в любом его рабочем дереве (в контейнере агента — через docker exec).
#
# Примеры:
#   tools/task-worktree.sh ~/work/HIMTRUST-1080 feature/HIMTRUST-1080
#   tools/task-worktree.sh --from origin/release/1.4 ~/work/i205 fix/i205
#   tools/task-worktree.sh --with-cf ~/work/HIMTRUST-1101 feature/HIMTRUST-1101
set -euo pipefail

usage() {
	cat <<'EOF'
Использование: tools/task-worktree.sh [--no-cf | --with-cf] [--from <ref>] <каталог> <ветка>

  <каталог>    новое рабочее дерево (не должно существовать), например ~/work/<задача>
  <ветка>      ветка задачи; есть локально или в origin — берётся она, иначе создаётся от --from
  --from REF   от чего создавать новую ветку (по умолчанию origin/HEAD, иначе main/master)
  --no-cf      без исходников основной конфигурации (EXPORT_PATH из .dev.env, по умолчанию src/cf)
  --with-cf    полное дерево

Коды: 0 — дерево создано; 1 — ошибка git; 2 — ошибка аргументов.
EOF
}

MODE=""; FROM=""
ARGS=()
while (($#)); do
	case "$1" in
		--no-cf) MODE=no-cf; shift ;;
		--with-cf) MODE=with-cf; shift ;;
		--from) [[ $# -ge 2 ]] || { usage >&2; exit 2; }; FROM="$2"; shift 2 ;;
		-h|--help) usage; exit 0 ;;
		-*) echo "Неизвестный ключ: $1" >&2; usage >&2; exit 2 ;;
		*) ARGS+=("$1"); shift ;;
	esac
done
[[ ${#ARGS[@]} -eq 2 ]] || { usage >&2; exit 2; }
DIR="$(realpath -m -- "${ARGS[0]}")"; BRANCH="${ARGS[1]}"   # абсолютный: git ниже идёт с -C <базовый клон>
[[ ! -e "$DIR" ]] || { echo "Каталог уже существует: $DIR" >&2; exit 2; }
git check-ref-format --branch "$BRANCH" >/dev/null 2>&1 || { echo "Недопустимое имя ветки: $BRANCH" >&2; exit 2; }

common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" ||
	{ echo "Запускать в git-клоне проекта" >&2; exit 2; }
ROOT="$(dirname "$common")"
g() { git -C "$ROOT" "$@"; }

dev_env_value() {
	[[ -f "$ROOT/.dev.env" ]] || return 0
	sed -n -E "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*(.*)$/\1/p" "$ROOT/.dev.env" | tail -n 1 |
		sed -E "s/[[:space:]]+$//; s/^[\"']//; s/[\"']$//"
}

CF="$(dev_env_value EXPORT_PATH)"; CF="${CF:-src/cf}"
CF="${CF#./}"; CF="${CF%/}"
case "$CF" in /*|*..*|"") echo "EXPORT_PATH должен быть путём внутри репозитория: $CF" >&2; exit 2 ;; esac
if [[ -z "$MODE" ]]; then
	if [[ -n "$(dev_env_value EXTENSION_NAME)" ]]; then MODE=no-cf; else MODE=with-cf; fi
fi

# sparse-checkout в отдельном дереве пишет настройку в config.worktree (extensions.worktreeConfig) — с git 2.36.
if [[ "$MODE" == no-cf ]]; then
	v="$(git --version | sed -n -E 's/^git version ([0-9]+)\.([0-9]+).*/\1 \2/p')"
	read -r vmaj vmin <<<"${v:-0 0}"
	if ((vmaj < 2 || (vmaj == 2 && vmin < 36))); then
		echo "git $vmaj.$vmin: дерево без $CF требует git ≥ 2.36 — создаю полное (или обновите git)" >&2
		MODE=with-cf
	fi
fi

# Ветка: локальная → из origin → новая от --from.
g fetch -q origin 2>/dev/null || echo "предупреждение: git fetch origin не выполнен, ветки — по локальным данным" >&2
add=(worktree add -q --no-checkout)
if g show-ref -q --verify "refs/heads/$BRANCH"; then
	add+=("$DIR" "$BRANCH")
elif g show-ref -q --verify "refs/remotes/origin/$BRANCH"; then
	add+=(--track -b "$BRANCH" "$DIR" "origin/$BRANCH")
else
	if [[ -z "$FROM" ]]; then
		FROM="$(g symbolic-ref -q --short refs/remotes/origin/HEAD 2>/dev/null)" || FROM=""
		for b in origin/main origin/master main master; do
			[[ -n "$FROM" ]] && break
			g rev-parse -q --verify "$b^{commit}" >/dev/null && FROM="$b"
		done
		[[ -n "$FROM" ]] || { echo "Не найдена основная ветка — укажите --from" >&2; exit 2; }
	fi
	g rev-parse -q --verify "$FROM^{commit}" >/dev/null || { echo "Нет такой ревизии: $FROM" >&2; exit 2; }
	add+=(--no-track -b "$BRANCH" "$DIR" "$FROM")
fi
g "${add[@]}" || exit 1

if [[ "$MODE" == no-cf ]]; then
	# --no-cone: исключение подкаталога (в cone-режиме можно только включать каталоги)
	git -C "$DIR" sparse-checkout set --no-cone '/*' "!/$CF/" || exit 1
	# защита: настройка не должна попасть в общий config базового клона
	if [[ "$(g config --local --get core.sparseCheckout 2>/dev/null)" == true ]]; then
		echo "ОШИБКА: core.sparseCheckout попал в общий config клона — отменяю" >&2
		g config --local --unset core.sparseCheckout || true
		g worktree remove --force "$DIR" || true
		exit 1
	fi
fi
git -C "$DIR" read-tree -mu HEAD || exit 1

copied=()
# .codex/config.toml: без него agent-codex-mcp берёт серверы из базового клона, и 1c-data-mcp смотрит на базу клона,
# а не на стенд задачи (1c-integration-api-bp #298: data-MCP codex на общем acc-demo при временной копии задачи).
for f in .dev.env .dsh/agent.env .mcp.json .codex/config.toml AGENTS.local.md; do
	[[ -f "$ROOT/$f" && ! -e "$DIR/$f" ]] || continue
	mkdir -p "$(dirname "$DIR/$f")"
	cp -p "$ROOT/$f" "$DIR/$f" && copied+=("$f")
done

echo "Рабочее дерево: $DIR (ветка $BRANCH, $(git -C "$DIR" rev-parse --short HEAD))"
# Адреса data-MCP скопированных настроек MCP — те же, что у базового клона. Стенд задачи другой (временная копия) —
# замени их на публикацию -mcp стенда до запуска агента: dev-env-guard проверяет только .dev.env.
data_urls="$(cd "$DIR" && grep -HnoE 'https?://[^"[:space:]]*/hs/mcp' .codex/config.toml .dsh/agent.env .mcp.json 2>/dev/null |
	grep -viE 'mcp\.1commerce\.ru|v8std|cycle' || true)"
if [[ -n "$data_urls" ]]; then
	echo "data-MCP в скопированных настройках (стенд задачи другой — замени на его -mcp публикацию):"
	printf '  %s\n' $data_urls
fi
if [[ "$MODE" == no-cf ]]; then
	echo "Без $CF (sparse-checkout); нужна основная конфигурация — git -C $DIR sparse-checkout disable"
else
	echo "Полное дерево (с $CF)"
fi
echo "Скопировано из базового клона: ${copied[*]:-ничего}"
echo "Размер: $(du -sh --exclude=.git "$DIR" 2>/dev/null | cut -f1)"
