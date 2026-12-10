#!/usr/bin/env bash
# Состояние окружения проекта (issue #140, docs/dev-env-guard.md): роль базы, база, публикация, адрес
# data-MCP и на какую базу он указывает, хранилище — и вердикт общей проверки dev_env_guard.
# Вызывается при онбординге (/initproject) и в любой момент, когда инструмент отказал.
# PowerShell-пара — tools/dev-env-check.ps1.
#
# Использование: tools/dev-env-check.sh [--env-file <.dev.env>]
# Код: 0 — проверка пройдена; 2 — отказ (или нет .dev.env). Секреты не печатаются.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib/dev-env-guard.sh
source "$HERE/lib/dev-env-guard.sh"

ENV_FILE=""
while [[ $# -gt 0 ]]; do
	case "$1" in
		--env-file) ENV_FILE="${2:-}"; shift 2 ;;
		-h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
		*) echo "Неизвестный аргумент: $1" >&2; exit 2 ;;
	esac
done
if [[ -z "$ENV_FILE" ]]; then
	ROOT="$(git rev-parse --show-toplevel 2>/dev/null || (cd "$HERE/.." && pwd))"
	ENV_FILE="$ROOT/.dev.env"
fi

if ! dev_env_guard_read "$ENV_FILE"; then
	echo "Файл настроек: $ENV_FILE — нет. Скопируйте .dev.env.example в .dev.env и заполните (docs/dev-environment.md)."
	echo "Итог: ОТКАЗ — настроек нет"
	exit 2
fi
V() { printf '%s' "${DEV_ENV_GUARD_VAL[$1]}"; }
or_none() { [[ -n "$1" ]] && printf '%s' "$1" || printf '%s' "${2:-нет}"; }

dev_env_guard_data_state ""
if [[ -n "$DEV_ENV_GUARD_DATA_URL" ]]; then data_addr="$DEV_ENV_GUARD_DATA_URL/hs/mcp (из $DEV_ENV_GUARD_DATA_SRC)"; else data_addr="нет"; fi

repo="$(V REPOSITORY_PATH)"
case "${repo,,}" in
	"") repo_text="не подключено" ;;
	tcp://*) repo_text="$repo — прямой tcp" ;;
	http://*|https://*) repo_text="$repo — через http(s)-прокси (рекомендуется прямой tcp://)" ;;
	*) repo_text="$repo — файловое" ;;
esac

echo "Файл настроек:       $ENV_FILE"
echo "Роль базы:           $(or_none "$(V INFOBASE_ROLE)" "не задана") (INFOBASE_ROLE)"
echo "База:                $(or_none "$(V INFOBASE_PATH)") (INFOBASE_PATH, вид $(or_none "$(V INFOBASE_KIND)" file))"
echo "Публикация базы:     $(or_none "$(V INFOBASE_PUBLISH_URL)") (INFOBASE_PUBLISH_URL)"
echo "data-MCP:            $data_addr"
echo "  указывает на:      $(dev_env_guard_data_kind_text "$DEV_ENV_GUARD_DATA_KIND")"
echo "  TOOL_DATA:         $(or_none "$(V TOOL_DATA)" auto)"
echo "Адреса рабочей базы: публикация $(or_none "$(V INFOBASE_PUBLISH_URL_PROD)"), data-MCP $(or_none "$(V INFOBASE_DATA_MCP_URL_PROD)") (только для сравнения)"
echo "Хранилище:           $repo_text"
[[ -z "$(V GATE_FORBIDDEN_TARGETS)${GATE_FORBIDDEN_TARGETS:-}" ]] ||
	echo "Запрещённые базы:    $(V GATE_FORBIDDEN_TARGETS)${GATE_FORBIDDEN_TARGETS:+ ${GATE_FORBIDDEN_TARGETS} (окружение)}"

if dev_env_guard --env-file "$ENV_FILE" --repository; then
	if [[ "$(V INFOBASE_ROLE)" == prod || "$(V INFOBASE_ROLE)" == PROD ]]; then
		echo "Итог: OK (prod — только чтение: загрузки и изменения инструменты отклонят)"
	else
		echo "Итог: OK"
	fi
	exit 0
fi
echo "Итог: ОТКАЗ — исправить .dev.env должен человек; инструменты шаблона до исправления откажут так же."
exit 2
