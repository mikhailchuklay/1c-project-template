#!/usr/bin/env bash
# Защита окружения (issue #140): роль базы обязательна, prod — только чтение, data-MCP не смотрит
# в рабочую базу, хранилище через http(s) — предупреждение. Спецификация — docs/dev-environment.md
# и docs/dev-env-guard.md; PowerShell-пара — tools/lib/DevEnvGuard.ps1, общая таблица случаев —
# tools/tests/dev-env-guard-cases.txt.
#
# Подключение: source "<tools>/lib/dev-env-guard.sh"; затем
#   dev_env_guard --env-file <.dev.env> [--write] [--target <подключение>] [--data-mcp]
#                 [--data-mcp-url <адрес>] [--data-mcp-action <действие>] [--repository]
# Код: 0 — можно; 2 — отказ (stderr: «dev-env-guard: отказ: …»). Предупреждения код не меняют.
# Значения берутся только из файла .dev.env, не из окружения: роль и адреса нельзя подменить
# переменной запуска. Исключение — GATE_FORBIDDEN_TARGETS окружения, он только добавляет запреты.
# Библиотека не меняет set -e/-u вызывающего скрипта и не экспортирует переменных.

# Ключи, которые читает проверка.
DEV_ENV_GUARD_KEYS="INFOBASE_PATH INFOBASE_KIND INFOBASE_ROLE INFOBASE_PUBLISH_URL INFOBASE_DATA_MCP_URL INFOBASE_DATA_MCP_SAME_BASE INFOBASE_PUBLISH_URL_PROD INFOBASE_DATA_MCP_URL_PROD TOOL_DATA REPOSITORY_PATH GATE_FORBIDDEN_TARGETS"

# Действия клиента data-MCP, которые только читают (для роли prod).
DEV_ENV_GUARD_DATA_READ_ACTIONS=" query validate-query last-error tools "

# dev_env_guard_read <файл> — значения ключей в ассоциативный массив DEV_ENV_GUARD_VAL.
# Формат как у dev_env_parse (_DevEnv.sh): KEY=value, KEY="value", KEY='value', «export »,
# комментарии «#» в начале строки и « #» после некавыченного значения; последняя строка ключа важнее.
dev_env_guard_read() {
	local file="$1" line key val
	declare -gA DEV_ENV_GUARD_VAL=()
	for key in $DEV_ENV_GUARD_KEYS; do DEV_ENV_GUARD_VAL[$key]=""; done
	[[ -f "$file" ]] || return 1
	while IFS= read -r line || [[ -n "$line" ]]; do
		line="${line%$'\r'}"
		[[ "$line" =~ ^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
		key="${BASH_REMATCH[2]}"
		val="${BASH_REMATCH[3]}"
		[[ " $DEV_ENV_GUARD_KEYS " == *" $key "* ]] || continue
		if [[ "$val" =~ ^\"(.*)\"[[:space:]]*(#.*)?$ ]] || [[ "$val" =~ ^\'(.*)\'[[:space:]]*(#.*)?$ ]]; then
			val="${BASH_REMATCH[1]}"
		else
			val="${val%%[[:space:]]#*}"
		fi
		val="${val#"${val%%[![:space:]]*}"}"
		val="${val%"${val##*[![:space:]]}"}"
		DEV_ENV_GUARD_VAL[$key]="$val"
	done <"$file"
	return 0
}

# Подключение к базе в сравнимой форме: сервер:порт/база | сервер\база | /Sсервер\база | /S"…" |
# /Fпуть | путь (с видом file|server) → нижний регистр, «/» вместо «\», «file:» у файловой базы.
dev_env_guard_norm_target() {
	local t="$1" kind="${2:-}"
	t="${t//\"/}"
	case "$t" in
		/S*|/s*) t="${t:2}" ;;
		/F*|/f*) t="file:${t:2}" ;;
		*) [[ "${kind,,}" == server ]] || t="file:$t" ;;
	esac
	t="${t//\\//}"
	t="${t%/}"
	printf '%s' "${t,,}"
}

# Адрес в сравнимой форме: нижний регистр, без хвостовых «/» и «/hs/mcp».
dev_env_guard_norm_url() {
	local u="${1,,}"
	u="${u#"${u%%[![:space:]]*}"}"
	u="${u%"${u##*[![:space:]]}"}"
	while [[ "$u" == */ ]]; do u="${u%/}"; done
	u="${u%/hs/mcp}"
	while [[ "$u" == */ ]]; do u="${u%/}"; done
	printf '%s' "$u"
}

# Корень публикации: как norm_url, и без хвостового сегмента языка (/ru, /en, /ru_ru) после пути.
dev_env_guard_publish_root() {
	local u
	u="$(dev_env_guard_norm_url "$1")"
	if [[ "$u" =~ ^(.*://[^/]+/.+)/[a-z]{2}(_[a-z]{2})?$ ]]; then u="${BASH_REMATCH[1]}"; fi
	printf '%s' "$u"
}

# dev_env_guard_under <адрес> <корень> — адрес равен корню или лежит под ним.
dev_env_guard_under() {
	[[ -n "$2" && ( "$1" == "$2" || "$1" == "$2"/* ) ]]
}

# Действующий адрес data-MCP и на что он указывает. Заполняет
#   DEV_ENV_GUARD_DATA_URL   — действующий адрес (без /hs/mcp, нормализован) или пусто;
#   DEV_ENV_GUARD_DATA_KIND  — off | none | prod | own | same-base | foreign | unchecked;
#   DEV_ENV_GUARD_DATA_SRC   — откуда адрес: override | INFOBASE_DATA_MCP_URL | INFOBASE_PUBLISH_URL.
# Вызывается после dev_env_guard_read; $1 — явный адрес клиента (-Url), может быть пустым.
dev_env_guard_data_state() {
	local override="${1:-}" raw role pub_root data_prod pub_prod_root tool_data
	role="${DEV_ENV_GUARD_VAL[INFOBASE_ROLE],,}"
	tool_data="${DEV_ENV_GUARD_VAL[TOOL_DATA],,}"
	if [[ -n "$override" ]]; then raw="$override"; DEV_ENV_GUARD_DATA_SRC=override
	elif [[ -n "${DEV_ENV_GUARD_VAL[INFOBASE_DATA_MCP_URL]}" ]]; then raw="${DEV_ENV_GUARD_VAL[INFOBASE_DATA_MCP_URL]}"; DEV_ENV_GUARD_DATA_SRC=INFOBASE_DATA_MCP_URL
	else raw="${DEV_ENV_GUARD_VAL[INFOBASE_PUBLISH_URL]}"; DEV_ENV_GUARD_DATA_SRC=INFOBASE_PUBLISH_URL
	fi
	DEV_ENV_GUARD_DATA_URL="$(dev_env_guard_norm_url "$raw")"
	data_prod="$(dev_env_guard_norm_url "${DEV_ENV_GUARD_VAL[INFOBASE_DATA_MCP_URL_PROD]}")"
	pub_prod_root="$(dev_env_guard_publish_root "${DEV_ENV_GUARD_VAL[INFOBASE_PUBLISH_URL_PROD]}")"
	pub_root="$(dev_env_guard_publish_root "${DEV_ENV_GUARD_VAL[INFOBASE_PUBLISH_URL]}")"
	if [[ -n "$DEV_ENV_GUARD_DATA_URL" ]] && { [[ -n "$data_prod" && "$DEV_ENV_GUARD_DATA_URL" == "$data_prod" ]] ||
		dev_env_guard_under "$DEV_ENV_GUARD_DATA_URL" "$pub_prod_root"; }; then
		DEV_ENV_GUARD_DATA_KIND=prod
	elif [[ "$tool_data" == off ]]; then
		DEV_ENV_GUARD_DATA_KIND=off
	elif [[ -z "$DEV_ENV_GUARD_DATA_URL" ]]; then
		DEV_ENV_GUARD_DATA_KIND=none
	elif [[ "$DEV_ENV_GUARD_DATA_SRC" == INFOBASE_PUBLISH_URL ]] || dev_env_guard_under "$DEV_ENV_GUARD_DATA_URL" "$pub_root"; then
		DEV_ENV_GUARD_DATA_KIND=own
	elif [[ "${DEV_ENV_GUARD_VAL[INFOBASE_DATA_MCP_SAME_BASE]}" == 1 && "$DEV_ENV_GUARD_DATA_SRC" == INFOBASE_DATA_MCP_URL ]]; then
		DEV_ENV_GUARD_DATA_KIND=same-base
	elif [[ "$role" != prod ]]; then
		# dev, test и неизвестная роль: data-MCP — только на публикации этой базы.
		DEV_ENV_GUARD_DATA_KIND=foreign
	else
		DEV_ENV_GUARD_DATA_KIND=unchecked
	fi
}

dev_env_guard_refuse() { echo "dev-env-guard: отказ: $*" >&2; }
dev_env_guard_warn() { echo "dev-env-guard: предупреждение: $*" >&2; }

dev_env_guard() {
	local env_file="${DEV_ENV_FILE:-}" write=0 target="" data_mcp=0 data_url="" data_action="" repository=0
	while [[ $# -gt 0 ]]; do
		case "$1" in
			--env-file) env_file="${2:-}"; shift 2 ;;
			--write) write=1; shift ;;
			--target) target="${2:-}"; shift 2 ;;
			--data-mcp) data_mcp=1; shift ;;
			--data-mcp-url) data_url="${2:-}"; shift 2 ;;
			--data-mcp-action) data_action="${2:-}"; shift 2 ;;
			--repository) repository=1; shift ;;
			*) echo "dev_env_guard: неизвестный аргумент «$1»" >&2; return 2 ;;
		esac
	done
	if [[ -z "$env_file" ]]; then
		local top
		top="$(git rev-parse --show-toplevel 2>/dev/null || true)"
		[[ -z "$top" ]] || env_file="$top/.dev.env"
	fi
	# Нет .dev.env — проверять нечего: инструмент сам сообщит, что настроек нет.
	dev_env_guard_read "$env_file" || return 0

	local rc=0 role path kind repo f forbidden base_target
	local -a forbidden_list
	role="${DEV_ENV_GUARD_VAL[INFOBASE_ROLE],,}"
	path="${DEV_ENV_GUARD_VAL[INFOBASE_PATH]}"
	kind="${DEV_ENV_GUARD_VAL[INFOBASE_KIND]}"

	# 1. Роль обязательна, когда база задана.
	if [[ -n "$path" ]]; then
		case "$role" in
			dev|test|prod) ;;
			*) dev_env_guard_refuse "INFOBASE_ROLE не задана или неверна («${DEV_ENV_GUARD_VAL[INFOBASE_ROLE]}») при заданном INFOBASE_PATH в $env_file: укажите dev | test | prod. Роль записывает человек; агент её не ставит и не угадывает."
			   rc=2 ;;
		esac
	fi

	# 2. prod — только чтение; запрещённые базы — никогда.
	if ((write)); then
		base_target=""
		[[ -z "$path" ]] || base_target="$(dev_env_guard_norm_target "$path" "$kind")"
		if [[ "$role" == prod ]] && { [[ -z "$target" ]] || [[ "$(dev_env_guard_norm_target "$target")" == "$base_target" ]]; }; then
			dev_env_guard_refuse "INFOBASE_ROLE=prod: база проекта ${path:-из .dev.env} — только чтение. Загрузки, применение конфигурации и изменения запрещены; изменение для этой базы передаётся человеку готовыми командами."
			rc=2
		fi
		forbidden="${GATE_FORBIDDEN_TARGETS:-},${DEV_ENV_GUARD_VAL[GATE_FORBIDDEN_TARGETS]}"
		IFS=',' read -r -a forbidden_list <<<"$forbidden"
		local write_target="$base_target"
		[[ -z "$target" ]] || write_target="$(dev_env_guard_norm_target "$target")"
		for f in "${forbidden_list[@]}"; do
			f="${f#"${f%%[![:space:]]*}"}"; f="${f%"${f##*[![:space:]]}"}"
			[[ -n "$f" && -n "$write_target" ]] || continue
			# Запись в GATE_FORBIDDEN_TARGETS — сервер:порт/база или путь файловой базы.
			if [[ "$(dev_env_guard_norm_target "$f" server)" == "$write_target" || "$(dev_env_guard_norm_target "$f" file)" == "$write_target" ]]; then
				dev_env_guard_refuse "база ${target:-$path} в GATE_FORBIDDEN_TARGETS (стенд заказчика, prod): запись в неё запрещена."
				rc=2
				break
			fi
		done
	fi

	# 3. data-MCP не указывает на рабочую базу и при dev/test — на публикацию этой базы.
	dev_env_guard_data_state "$data_url"
	case "$DEV_ENV_GUARD_DATA_KIND" in
		prod)
			dev_env_guard_refuse "адрес data-MCP ($DEV_ENV_GUARD_DATA_SRC) — адрес рабочей базы (INFOBASE_DATA_MCP_URL_PROD / INFOBASE_PUBLISH_URL_PROD). Адрес рабочей базы в INFOBASE_DATA_MCP_URL не прописывается никогда; исправить .dev.env должен человек."
			rc=2 ;;
		foreign)
			if [[ -z "${DEV_ENV_GUARD_VAL[INFOBASE_PUBLISH_URL]}" ]]; then
				dev_env_guard_refuse "INFOBASE_ROLE=${role:-не задана}, публикации базы (INFOBASE_PUBLISH_URL) нет, а адрес data-MCP задан: он смотрит в чужую базу. Без публикации dev-базы data-MCP выключают (TOOL_DATA=off, INFOBASE_DATA_MCP_URL пуст); решает человек."
			else
				dev_env_guard_refuse "INFOBASE_ROLE=${role:-не задана}, а data-MCP не на публикации этой базы (INFOBASE_PUBLISH_URL). Отдельную публикацию той же базы подтверждает человек ключом INFOBASE_DATA_MCP_SAME_BASE=1; иначе адрес data-MCP — под INFOBASE_PUBLISH_URL или пуст."
			fi
			rc=2 ;;
	esac

	# 4. Клиент data-MCP: выключен — отказ; prod — только чтение.
	if ((data_mcp)) && [[ "$DEV_ENV_GUARD_DATA_KIND" != prod && "$DEV_ENV_GUARD_DATA_KIND" != foreign ]]; then
		case "$DEV_ENV_GUARD_DATA_KIND" in
			off)
				dev_env_guard_refuse "data-MCP выключен (TOOL_DATA=off). Не ищите обходных путей (COM, другой адрес, ручной HTTP): проверка через data-MCP недоступна, сообщите об этом человеку."
				rc=2 ;;
			none)
				dev_env_guard_refuse "data-MCP выключен: у базы нет публикации (INFOBASE_PUBLISH_URL и INFOBASE_DATA_MCP_URL пусты). Не ищите обходных путей (COM, чужая публикация, адрес рабочей базы): сообщите человеку; при отсутствии публикации ставится TOOL_DATA=off."
				rc=2 ;;
		esac
		if [[ "$role" == prod && -n "$data_action" && "$DEV_ENV_GUARD_DATA_READ_ACTIONS" != *" ${data_action,,} "* ]]; then
			dev_env_guard_refuse "INFOBASE_ROLE=prod: через data-MCP только чтение (query, validate-query, last-error, tools); «$data_action» может изменить базу."
			rc=2
		fi
	fi

	# 5. Хранилище через веб-прокси.
	if ((repository)); then
		repo="${DEV_ENV_GUARD_VAL[REPOSITORY_PATH],,}"
		if [[ "$repo" == http://* || "$repo" == https://* ]]; then
			dev_env_guard_warn "хранилище подключено через http(s)-прокси (REPOSITORY_PATH=${DEV_ENV_GUARD_VAL[REPOSITORY_PATH]}): помещение в хранилище через прокси даёт 502. Если сервер хранилища доступен напрямую, переходите на tcp://<сервер>/<хранилище>."
		fi
	fi
	return "$rc"
}

# Описание того, на что указывает data-MCP (для dev-env-check).
dev_env_guard_data_kind_text() {
	case "$1" in
		own) echo "публикация этой базы" ;;
		same-base) echo "отдельная публикация этой базы (INFOBASE_DATA_MCP_SAME_BASE=1, подтвердил человек)" ;;
		prod) echo "РАБОЧАЯ БАЗА (prod) — отказ" ;;
		foreign) echo "не публикация этой базы — отказ" ;;
		off) echo "выключен (TOOL_DATA=off)" ;;
		none) echo "выключен: публикации нет" ;;
		unchecked) echo "не сверяется с публикацией (INFOBASE_ROLE=prod)" ;;
		*) echo "$1" ;;
	esac
}
