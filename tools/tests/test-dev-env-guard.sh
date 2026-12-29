#!/usr/bin/env bash
# Тесты защиты окружения (docs/dev-env-guard.md): dev_env_guard по общей таблице
# tools/tests/dev-env-guard-cases.txt, затем вызовы из инструментов (designer-batch.sh,
# release-gate.sh, deploy-extension.sh, invoke-datamcp.sh, dev-env-check.sh).
# Запуск — только в CI (.woodpecker/ci.yml): bash tools/tests/test-dev-env-guard.sh
# Платформа 1С не нужна: инструменты отказывают до её запуска, а пропуск проверяется через --dry-run.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(cd "$HERE/.." && pwd)"
# shellcheck source=../lib/dev-env-guard.sh
source "$TOOLS/lib/dev-env-guard.sh"
unset GATE_FORBIDDEN_TARGETS DEV_ENV_FILE DISPLAY DESIGNER_INFOBASE_PATH VRUNNER_IBCONNECTION
# --dry-run designer-batch.sh требует экран: условный виртуальный, Конфигуратор не запускается.
export DESIGNER_DISPLAY=:77

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
PASS=0
FAIL=0
ok() { PASS=$((PASS + 1)); echo "ok   $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL $1: $2"; }
trim() { local s="$1"; s="${s#"${s%%[![:space:]]*}"}"; printf '%s' "${s%"${s##*[![:space:]]}"}"; }

# write_env <файл> <строки через ;>
write_env() {
	local file="$1" spec="$2" kv
	: >"$file"
	IFS=';' read -r -a kvs <<<"$spec"
	for kv in "${kvs[@]}"; do printf '%s\n' "$(trim "$kv")" >>"$file"; done
}

# --- 1. Таблица случаев -------------------------------------------------------
while IFS= read -r line; do
	[[ -z "${line// /}" || "$line" =~ ^[[:space:]]*# ]] && continue
	IFS='|' read -r name flags code needle spec <<<"$line"
	name="$(trim "$name")"; flags="$(trim "$flags")"; code="$(trim "$code")"
	needle="$(trim "$needle")"; spec="$(trim "$spec")"
	env_file="$WORK/$name.env"
	rm -f "$env_file"
	[[ "$spec" == @nofile ]] || write_env "$env_file" "$spec"
	read -r -a args <<<"$flags"
	err="$(dev_env_guard --env-file "$env_file" "${args[@]}" 2>&1 >/dev/null)"
	got=$?
	if [[ "$got" != "$code" ]]; then bad "$name" "код $got, ожидался $code; stderr: $err"; continue; fi
	case "$needle" in
		'*') ;;
		-) [[ -z "$err" ]] || { bad "$name" "ожидался пустой stderr, получено: $err"; continue; } ;;
		*) [[ "$err" == *"$needle"* ]] || { bad "$name" "в stderr нет «$needle»: $err"; continue; } ;;
	esac
	ok "case:$name"
done <"$HERE/dev-env-guard-cases.txt"

# --- 2. Вызовы из инструментов ------------------------------------------------
# Проект-песочница: git-репозиторий с копией tools/ и своим .dev.env.
PROJ="$WORK/proj"
mkdir -p "$PROJ"
cp -r "$TOOLS" "$PROJ/tools"
git -C "$PROJ" init -q
git -C "$PROJ" -c user.email=t@example.com -c user.name=t commit -q --allow-empty -m init
mkdir -p "$PROJ/src/cfe/Расш1"
printf '<Configuration><Version>1.0.0.1</Version></Configuration>\n' >"$PROJ/src/cfe/Расш1/Configuration.xml"
# Платформа-заглушка: инструменты не должны доходить до её запуска при отказе.
mkdir -p "$WORK/platform"
for exe in 1cv8 ibcmd; do
	printf '#!/bin/sh\necho "STUB %s $*" >>"%s/stub.log"\nexit 0\n' "$exe" "$WORK" >"$WORK/platform/$exe"
	chmod +x "$WORK/platform/$exe"
done

base_env="PLATFORM_PATH=$WORK/platform;INFOBASE_KIND=server;INFOBASE_PATH=srv-1c/app;EXTENSION_NAME=Расш1"
set_env() { write_env "$PROJ/.dev.env" "$base_env;$1"; }

# expect_tool <имя> <код> <текст|-> -- команда…  (запуск из корня песочницы)
expect_tool() {
	local name="$1" code="$2" needle="$3"; shift 4
	local out got
	out="$(cd "$PROJ" && "$@" 2>&1)"
	got=$?
	if [[ "$got" != "$code" ]]; then bad "$name" "код $got, ожидался $code; вывод: ${out:0:600}"; return; fi
	if [[ "$needle" != - && "$out" != *"$needle"* ]]; then bad "$name" "в выводе нет «$needle»: ${out:0:600}"; return; fi
	ok "tool:$name"
}

DB="tools/designer-batch.sh"
RG="tools/release-gate.sh"

# Пустая роль — отказ любого инструмента.
set_env "INFOBASE_ROLE="
expect_tool designer-batch-role-empty 2 "INFOBASE_ROLE не задана" -- bash "$DB" --dry-run -- /CheckModules -Extension Расш1 -Server
expect_tool release-gate-role-empty 2 "INFOBASE_ROLE не задана" -- bash "$RG" --mode extension
expect_tool deploy-extension-role-empty 2 "INFOBASE_ROLE не задана" -- bash tools/deploy-extension.sh --full
expect_tool dev-env-check-role-empty 2 "INFOBASE_ROLE не задана" -- bash tools/dev-env-check.sh

# prod + загрузка — отказ; prod + проверка — проходит.
set_env "INFOBASE_ROLE=prod"
expect_tool designer-batch-prod-load 2 "INFOBASE_ROLE=prod" -- bash "$DB" --dry-run -- /LoadConfigFromFiles /tmp/x -Extension Расш1
expect_tool designer-batch-prod-load-flag 2 "INFOBASE_ROLE=prod" -- bash "$DB" --dry-run --load -- /DumpCfg /tmp/x.cf
expect_tool designer-batch-prod-updatedb 2 "INFOBASE_ROLE=prod" -- bash "$DB" --dry-run -- /UpdateDBCfg
expect_tool designer-batch-prod-repo-commit 2 "INFOBASE_ROLE=prod" -- bash "$DB" --dry-run -- /ConfigurationRepositoryCommit -Extension Расш1 -Objects /tmp/o.xml
expect_tool designer-batch-prod-check 0 "-" -- bash "$DB" --dry-run -- /CheckModules -Extension Расш1 -Server
expect_tool designer-batch-prod-dump 0 "-" -- bash "$DB" --dry-run -- /DumpConfigToFiles /tmp/dump
expect_tool designer-batch-prod-copy 0 "-" -- env DESIGNER_INFOBASE_PATH=srv-1c/copy bash "$DB" --dry-run -- /LoadConfigFromFiles /tmp/x -Extension Расш1
expect_tool release-gate-prod-load 2 "INFOBASE_ROLE=prod" -- bash "$RG" --mode extension --load
expect_tool deploy-extension-prod 2 "INFOBASE_ROLE=prod" -- bash tools/deploy-extension.sh --full
expect_tool load-objlist-config-prod 2 "INFOBASE_ROLE=prod" -- bash tools/load-objlist-config.sh
expect_tool load-objlist-extensions-prod 2 "INFOBASE_ROLE=prod" -- bash tools/load-objlist-extensions.sh
expect_tool stand-load-guard-prod 1 "INFOBASE_ROLE=prod" -- bash tools/stand-load-guard.sh

# data-MCP = prod-адрес — отказ любого инструмента, клиент data-MCP — тоже.
set_env "INFOBASE_ROLE=dev;INFOBASE_PUBLISH_URL=http://localhost:8314/app-dev/;INFOBASE_DATA_MCP_URL=https://prod.example.com/app-mcp/hs/mcp;INFOBASE_DATA_MCP_URL_PROD=https://prod.example.com/app-mcp"
expect_tool designer-batch-data-prod 2 "адрес рабочей базы" -- bash "$DB" --dry-run -- /CheckModules -Extension Расш1 -Server
expect_tool invoke-datamcp-data-prod 2 "адрес рабочей базы" -- bash tools/dev-standalone/invoke-datamcp.sh tools
expect_tool dev-env-check-data-prod 2 "РАБОЧАЯ БАЗА" -- bash tools/dev-env-check.sh

# dev без публикации: клиент data-MCP — «выключен», проверки модулей проходят.
set_env "INFOBASE_ROLE=dev"
expect_tool invoke-datamcp-no-publish 2 "data-MCP выключен" -- bash tools/dev-standalone/invoke-datamcp.sh tools
expect_tool designer-batch-no-publish 0 "-" -- bash "$DB" --dry-run -- /CheckModules -Extension Расш1 -Server
expect_tool dev-env-check-no-publish 0 "выключен: публикации нет" -- bash tools/dev-env-check.sh

# http-хранилище — предупреждение, не отказ.
set_env "INFOBASE_ROLE=dev;INFOBASE_PUBLISH_URL=http://localhost:8314/app-dev/;REPOSITORY_PATH=https://repo.example.com/repo/app"
expect_tool designer-batch-repo-http 0 "http(s)-прокси" -- bash "$DB" --dry-run -- /ConfigurationRepositoryReport /tmp/r.mxl -Extension Расш1
expect_tool dev-env-check-repo-http 0 "http(s)-прокси" -- bash tools/dev-env-check.sh

# Корректный dev-проект: всё проходит, проверка молчит.
set_env "INFOBASE_ROLE=dev;INFOBASE_PUBLISH_URL=http://localhost:8314/app-dev/;INFOBASE_DATA_MCP_URL=http://localhost:8314/app-dev/hs/mcp;REPOSITORY_PATH=tcp://srv-1c/app"
expect_tool designer-batch-dev-load 0 "-" -- bash "$DB" --dry-run -- /LoadConfigFromFiles /tmp/x -Extension Расш1
expect_tool deploy-extension-server-base 2 "только с файловой базой" -- bash tools/deploy-extension.sh --full
# Выгрузка изменений относительно внешнего файла версий: пустой каталог допустим, остальное — отказ.
mkdir -p "$WORK/base" "$WORK/delta" "$WORK/busy"
touch "$WORK/base/ConfigDumpInfo.xml" "$WORK/busy/x.xml"
expect_tool designer-batch-delta-empty-dir 0 "-" -- bash "$DB" --dry-run -- /DumpConfigToFiles "$WORK/delta" -update -configDumpInfoForChanges "$WORK/base/ConfigDumpInfo.xml"
expect_tool designer-batch-delta-busy-dir 2 "не пуст" -- bash "$DB" --dry-run -- /DumpConfigToFiles "$WORK/busy" -update -configDumpInfoForChanges "$WORK/base/ConfigDumpInfo.xml"
expect_tool designer-batch-delta-no-baseline 2 "нет файла версии" -- bash "$DB" --dry-run -- /DumpConfigToFiles "$WORK/delta" -update -configDumpInfoForChanges "$WORK/base/нет.xml"
expect_tool designer-batch-update-empty-dir 2 "требует полной выгрузки" -- bash "$DB" --dry-run -- /DumpConfigToFiles "$WORK/delta" -update
out="$(cd "$PROJ" && bash "$DB" --dry-run -- /CheckModules -Extension Расш1 -Server 2>&1)"
if [[ "$out" == *dev-env-guard* ]]; then bad designer-batch-dev-quiet "проверка не молчит: $out"; else ok "tool:designer-batch-dev-quiet"; fi
expect_tool dev-env-check-ok 0 "Итог: OK" -- bash tools/dev-env-check.sh
set_env "INFOBASE_ROLE=dev;TOOL_DATA=off"
expect_tool dev-env-check-tool-off 0 "выключен (TOOL_DATA=off)" -- bash tools/dev-env-check.sh

[[ ! -f "$WORK/stub.log" ]] || echo "платформа-заглушка вызывалась: $(cat "$WORK/stub.log")"

# --- 3. self-test designer-batch (классификация изменяющих команд) -----------
if bash "$TOOLS/designer-batch.sh" --self-test >/dev/null 2>&1; then ok "designer-batch --self-test"; else bad "designer-batch --self-test" "$(bash "$TOOLS/designer-batch.sh" --self-test 2>&1 | tail -5)"; fi

echo "passed: $PASS, failed: $FAIL"
((FAIL == 0))
