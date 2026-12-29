#!/usr/bin/env bash
# Пакетный запуск Конфигуратора (1cv8 DESIGNER) без экрана человека.
# Лестница проверок — .cursor/rules/designer-batch-checks.mdc.
#
# Инвариант: процесс 1cv8, запущенный агентом, не использует дисплей человека и не
# ждёт диалог. Поэтому обёртка:
#   - запускает Конфигуратор только на своём виртуальном экране (xvfb-run -a или
#     собственный Xvfb); унаследованный DISPLAY не используется никогда;
#   - сама добавляет /DisableStartupDialogs /DisableStartupMessages /Out /DumpResult;
#   - ограничивает запуск тайм-аутом и при срабатывании гасит только свою группу процессов;
#   - выносит вердикт по трём сигналам: код возврата, /DumpResult, текст /Out;
#   - у команд, которые пишут один файл (/DumpCfg, /DumpIB, сборка обработки и т. п.), проверяет сам
#     файл: платформа пишет его во временный каталог рядом, на место он встаёт только после успеха.
#
# Сначала ibcmd (tools/deploy-extension.sh), затем vrunner; эта обёртка — для того,
# чего у них нет (проверки /CheckModules, /CheckConfig, /CheckCanApplyConfigurationExtensions,
# выгрузка по -listFile и т. п.).
#
# Параметры подключения — из .dev.env (как deploy-extension.sh), иначе из VRUNNER_*.
# Хранилище — по порядку остальных tools/*.sh (release-gate.sh): ключ --repository-path/-user,
# затем непустая переменная окружения REPOSITORY_*, затем .dev.env, затем VRUNNER_STORAGE_*.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=dev-standalone/_DevEnv.sh
source "${SCRIPT_DIR}/dev-standalone/_DevEnv.sh"

usage() {
	cat <<'EOF'
Использование: tools/designer-batch.sh [параметры] -- /<ПакетнаяКоманда> [ключи команды...]

Параметры:
  --timeout SEC   тайм-аут запуска (по умолчанию DESIGNER_TIMEOUT или 600)
  --out FILE      файл /Out (по умолчанию LOG_PATH или $TMPDIR/1cv8.log)
  --result FILE   файл /DumpResult (по умолчанию RESULT_PATH или $TMPDIR/1cv8.result)
  --load          запуск загрузки/применения: предупреждения в логе не валят вердикт
  --dry-run       показать команду (пароль скрыт) и выбранный экран, не запускать
  --main-config   осознанная проверка только основной конфигурации: снимает отказ
                  /CheckModules, /CheckConfig, /CheckCanApplyConfigurationExtensions
                  без -Extension при заданном EXTENSION_NAME
  --repository    добавить параметры хранилища из .dev.env (/ConfigurationRepositoryF, N, P):
                  нужны загрузке по списку файлов (/LoadConfigFromFiles -listFile) в базу,
                  подключённую к хранилищу — полная загрузка туда платформой запрещена.
                  Командам хранилища (/ConfigurationRepositoryBindCfg, Lock, UnLock, Commit,
                  UpdateCfg, DumpCfg, Report, …) параметры добавляются сами, ключ не нужен
  --repository-path ADDR  адрес хранилища для этого запуска (поверх окружения и .dev.env)
  --repository-user NAME  пользователь хранилища для этого запуска (поверх окружения и .dev.env);
                  пароль ключом не передаётся — REPOSITORY_PASSWORD, REPOSITORY_PASSWORD_EMPTY=1
                  или файл REPOSITORY_PASSWORD_FILE
  --self-test     прогнать разбор лога на контрольных строках и выйти
  -h, --help      эта справка

Одна пакетная команда на запуск. Подключение к базе (/F, /S, /N, /P) и к хранилищу
(/ConfigurationRepositoryF, N, P), /Out, /DumpResult и /DisableStartup* обёртка ставит
сама — в аргументах их не передавать (отказ, код 2). Пароли в выводе скрыты.
Расширение в своём хранилище: REPOSITORY_PATH — хранилище расширения, у команды
ключ -Extension <имя>, например:
  tools/designer-batch.sh -- /ConfigurationRepositoryLock -Extension Расш1 -Objects список.xml

Переменные (.dev.env или окружение; для REPOSITORY_* непустое окружение важнее .dev.env):
  PLATFORM_PATH, INFOBASE_KIND, INFOBASE_PATH, IB_USER, IB_PASSWORD
  (запасной вариант: VRUNNER_IBCONNECTION, VRUNNER_DBUSER, VRUNNER_DBPWD)
  REPOSITORY_PATH, REPOSITORY_USER, REPOSITORY_PASSWORD  для хранилища
  (запасной вариант: VRUNNER_STORAGE_NAME, VRUNNER_STORAGE_USER, VRUNNER_STORAGE_PWD;
  пароль — ещё файл REPOSITORY_PASSWORD_FILE, по умолчанию ~/.secrets/storage-password)
  DESIGNER_TIMEOUT          тайм-аут по умолчанию, с
  DESIGNER_HEAVY_LOCK       блокировка «одна тяжёлая операция на хост»
                            (по умолчанию $AGENT_LOCKS/designer-heavy.lock при заданном AGENT_LOCKS)
  DESIGNER_BATCH_MAIN_CONFIG_APPROVED=1  --main-config агенту после согласования архитектора
  DESIGNER_BATCH_REPO_BIND_APPROVED=1    /ConfigurationRepositoryBindCfg и UnbindCfg после
                            согласования архитектора (только окружение, не .dev.env)
  DESIGNER_XVFB_FIRST       первый номер дисплея для поиска свободного (по умолчанию 99)
  DESIGNER_DISPLAY          готовый виртуальный экран (например, общий Xvfb агента);
                            не может совпадать с DISPLAY сеанса

При неуспехе печатаются последние непустые строки /Out; при срабатывании тайм-аута —
«превышен предел N с».

Команды, которые пишут файл (/DumpCfg, /DumpDBCfg, /DumpIB, /LoadExternalDataProcessorOrReportFromFiles,
/ConfigurationRepositoryDumpCfg, /ConfigurationRepositoryReport): новый файл сначала создаётся во временном
каталоге рядом с указанным и заменяет прежний только при успехе и если он не пуст. Иначе код 1,
прежний файл остаётся как был. На время выгрузки нужно место под обе копии.

Коды возврата: 0 — все сигналы чистые; 1 — проверка не прошла или тайм-аут;
2 — запуск отклонён (аргументы, запрещённый ключ, нет параметров);
3 — нет виртуального экрана (используйте ibcmd или vrunner).
EOF
}

# ---------------------------------------------------------------------------
# Разбор лога /Out: сначала нейтрализуем фразы успеха, затем ищем диагностику.
# Канон — designer-batch-checks.mdc → «The success-phrase trap».
# ---------------------------------------------------------------------------
CLASSIFY_PY=$(cat <<'PY'
import re, sys
path, load_mode = sys.argv[1], sys.argv[2] == '1'
cmd = sys.argv[3] if len(sys.argv) > 3 else ''
data = sys.stdin.buffer.read() if path == '-' else open(path, 'rb').read()
for enc in ('utf-8-sig', 'utf-16', 'cp1251'):
    try:
        text = data.decode(enc)
        break
    except UnicodeDecodeError:
        continue
success = [
    r'ошибок\s+не\s+обнаружено', r'предупреждений\s+не\s+обнаружено',
    r'ошибок\s*:\s*0(?![\d.,])', r'предупреждений\s*:\s*0(?![\d.,])',
    r'errors\s+were\s+not\s+found', r'warnings\s+were\s+not\s+found',
    r'errors\s*:\s*0(?![\d.,])', r'warnings\s*:\s*0(?![\d.,])',
    r'(?<![\d.,])0\s+(errors?|warnings?)\b',
]
# Слова диагностики — только с начала слова: «ЗвукОшибки», «Расш1К_ОшибкиОбмена»
# в именах объектов не диагностика (BM-1707: «Объект захвачен для редактирования:
# ОбщийМакет.Расш1К_ЗвукОшибки» при коде 0 и /DumpResult 0).
errors = r'\bошиб|\bне\s+найден|\bне\s+обнаружен|\bне\s+удалось|\bне\s+может\s+быть\s+применен|\bневозможно|\berror|\bfatal|\bfailed|\bfailure|\bexception'
warnings = r'\bпредупрежд|\bwarning'
# Полные имена объектов метаданных (Справочник.Ошибки, ОбщийМакет.Х.Макет) — данные,
# а не текст платформы: из строки убираются до поиска слов диагностики.
object_name = r'[^\W\d]\w*(?:\.[^\W\d]\w*)+'
# Перепривязка (/ConfigurationRepositoryBindCfg -forceBindAlreadyBindedUser) базы, которую
# привязали с другого компьютера или к другому адресу: платформа сначала пробует прежнюю
# привязку и пишет «Ошибка связывания … по адресу: <адрес>» и «Соединение … не установлено»,
# затем привязывает заново и завершает строкой успеха при коде 0 и /DumpResult 0
# (mvkt-trade, dev-agent2, 01.12.2026). Эти две строки — след перепривязки, а не отказ,
# только если строка успеха — последняя непустая строка лога; любая другая диагностика
# по-прежнему валит вердикт.
lines = text.splitlines()
if cmd == '/configurationrepositorybindcfg':
    nonempty = [l for l in lines if l.strip()]
    if nonempty and re.search(r'подключение\s+информационной\s+базы\s+к\s+хранилищу\s+успешно\s+завершено',
                              nonempty[-1].lower()):
        rebind_trace = (r'^\W*ошибка\s+связывания\s+с\s+хранилищем\s+конфигурации\s+по\s+адресу\s*:?\s*(\S+)?\s*$',
                        r'^\W*соединение\s+с\s+хранилищем\s+конфигурации\s+не\s+установлено\.?\s*$')
        lines = [l for l in lines if not any(re.search(p, l.strip().lower()) for p in rebind_trace)]
bad = []
for line in lines:
    low = line.lower()
    for pat in success:
        low = re.sub(pat, ' ', low)
    low = re.sub(object_name, ' ', low)
    if re.search(errors, low) or (not load_mode and re.search(warnings, low)):
        bad.append(line.strip())
for line in bad[:20]:
    print(line)
sys.exit(1 if bad else 0)
PY
)
classify_log() {
	# $1 — файл лога или "-" для stdin; $2 — 1, если предупреждения не считаются провалом;
	# $3 — пакетная команда в нижнем регистре (для следа перепривязки BindCfg).
	python3 -c "$CLASSIFY_PY" "$1" "${2:-0}" "${3:-}"
}

# Последние непустые строки /Out (кодировка — как в разборе выше): печатаются при неуспехе.
TAIL_PY=$(cat <<'PY'
import sys
try:
    data = open(sys.argv[1], 'rb').read()
except OSError:
    sys.exit(0)
text = data.decode('utf-8', 'replace')
for enc in ('utf-8-sig', 'utf-16', 'cp1251'):
    try:
        text = data.decode(enc)
        break
    except UnicodeDecodeError:
        continue
lines = [l.strip() for l in text.splitlines() if l.strip()]
print('\n'.join(lines[-int(sys.argv[2]):]))
PY
)

refuse() { echo "designer-batch: $*" >&2; exit 2; }

# Команды хранилища, которые обёртка запускает (имена в нижнем регистре, без
# префикса /ConfigurationRepository). Администрирование хранилища (Create, AddUser,
# CopyUsers, OptimizeData) — не здесь: Devbox MCP storage_* или владелец хранилища.
REPO_COMMANDS=" bindcfg unbindcfg lock unlock commit updatecfg dumpcfg report setlabel clearcache clearglobalcache clearlocalcache "
REPO_ADMIN_COMMANDS=" create adduser copyusers optimizedata "
# Подключение базы к хранилищу и отключение — только по согласованию архитектора
# (инварианты 5–6 навыка 1c-repository-manage): DESIGNER_BATCH_REPO_BIND_APPROVED=1
# в окружении запуска. Значение из .dev.env не действует: .dev.env читается после проверки.
REPO_BIND_COMMANDS=" bindcfg unbindcfg "

# Разбор аргументов пакетной команды. Отказ — refuse (код 2). Задаёт CMD — команду
# в нижнем регистре — и REPO_CMD=1, если это команда хранилища (ей нужны параметры
# хранилища из .dev.env, как при --repository).
check_batch() {
	local BATCH=("$@") cmd_count=0 i a lc next name
	CMD=""
	REPO_CMD=0
	for i in "${!BATCH[@]}"; do
		a="${BATCH[$i]}"
		lc="${a,,}"
		# Подключение, вывод и режим запуска ставит обёртка. Слитная форма (/F/путь,
		# /N"имя") ловится по заглавной букве ключа, пути вида /srv/… не задевает.
		case "$lc" in
			designer|enterprise|/f|/s|/n|/p|/ibconnectionstring|/ibname|/out|/dumpresult|/disablestartupdialogs|/disablestartupmessages)
				refuse "ключ «$a» задаёт обёртка — уберите его из аргументов" ;;
		esac
		if [[ "$a" =~ ^/[FSNP][^a-z] ]]; then
			refuse "ключ «$a» задаёт обёртка — уберите его из аргументов"
		fi
		if [[ "$lc" == /configurationrepository* ]]; then
			local sub="${lc#/configurationrepository}"
			# Подключение к хранилищу (F — путь, N — пользователь, P — пароль), отдельной
			# или слитной формой: только из .dev.env, как /N и /P базы.
			if [[ "$sub" =~ ^[fnp]([^a-z]|$) ]]; then
				local key="${sub:0:1}"
				refuse "ключ «/ConfigurationRepository${key^^}» задаёт обёртка из --repository-path/--repository-user, REPOSITORY_PATH, REPOSITORY_USER и REPOSITORY_PASSWORD (или ~/.secrets/storage-password) — уберите его из аргументов"
			fi
			if [[ "$REPO_ADMIN_COMMANDS" == *" $sub "* ]]; then
				refuse "«$a» — администрирование хранилища, не пакетная работа агента: Devbox MCP (storage_*) или владелец хранилища"
			fi
			if [[ ! "$a" =~ ^/[A-Za-z]+$ || "$REPO_COMMANDS" != *" $sub "* ]]; then
				refuse "неизвестная команда хранилища «$a»: обёртка запускает только /ConfigurationRepository{BindCfg,UnbindCfg,Lock,UnLock,Commit,UpdateCfg,DumpCfg,Report,SetLabel,ClearCache,ClearGlobalCache,ClearLocalCache}"
			fi
			if [[ "$REPO_BIND_COMMANDS" == *" $sub "* && "${DESIGNER_BATCH_REPO_BIND_APPROVED:-}" != 1 ]]; then
				refuse "«$a» — подключение базы к хранилищу или отключение от него: только по согласованию архитектора (инварианты 5–6 навыка 1c-repository-manage). Агенту — agent-state question с причиной; после ответа запуск с DESIGNER_BATCH_REPO_BIND_APPROVED=1 (designer-batch-checks.mdc → Configuration repository operations)."
			fi
			REPO_CMD=1
		fi
		if [[ "$a" =~ ^/[A-Z][A-Za-z0-9]*$ ]]; then
			cmd_count=$((cmd_count + 1))
			CMD="$lc"
		fi
		case "$lc" in
			/erasedata) refuse "/EraseData запрещён правилами (designer-batch-checks.mdc → Never run)" ;;
			/ibcheckandrepair) refuse "/IBCheckAndRepair запрещён правилами" ;;
			-allextensions) refuse "-AllExtensions запрещён правилами" ;;
			-disablesupport) refuse "/ManageCfgSupport -disableSupport запрещён правилами" ;;
		esac
		if [[ "$lc" == /deletecfg ]]; then
			next="${BATCH[$((i + 1))]:-}"; name="${BATCH[$((i + 2))]:-}"
			if [[ "${next,,}" != -extension || -z "${name// /}" ]]; then
				refuse "/DeleteCfg без непустого -Extension <имя> запрещён (удаляет первое расширение списка)"
			fi
		fi
	done
	((cmd_count == 1)) || refuse "нужна ровно одна пакетная команда на запуск, передано: $cmd_count (платформа выполняет только последнюю)"
}

# Файл, который пишет команда: задаёт OUTPUT_AT — его номер в аргументах — или пусто, если команда
# файла не пишет либо имя не распознано.
find_output_arg() {
	local args=("$@") i shift_by=0 value
	OUTPUT_AT=""
	case "$CMD" in
		/dumpcfg|/dumpdbcfg|/dumpib|/configurationrepositorydumpcfg|/configurationrepositoryreport) shift_by=1 ;;
		/loadexternaldataprocessororreportfromfiles) shift_by=2 ;;   # исходники, затем файл
		*) return 0 ;;
	esac
	for i in "${!args[@]}"; do
		[[ "${args[$i],,}" == "$CMD" ]] || continue
		value="${args[$((i + shift_by))]:-}"
		[[ -z "$value" || "$value" == -* ]] || OUTPUT_AT=$((i + shift_by))
	done
}

self_test() {
	local fails=0 line expect got
	while IFS='|' read -r expect line; do
		[[ -z "$expect" ]] && continue
		if printf '%s\n' "$line" | classify_log - 0 >/dev/null; then got=pass; else got=fail; fi
		if [[ "$got" != "$expect" ]]; then
			echo "НЕВЕРНО: ожидалось $expect, получено $got: $line" >&2
			fails=$((fails + 1))
		fi
	done <<'EOF'
pass|Проверка завершена. Ошибок не обнаружено.
pass|Предупреждений: 0
pass|Ошибок: 0; предупреждений: 0
fail|Ошибок: 0; предупреждений: 1
fail|Ошибок: 01
fail|Ошибок не обнаружено. Не найден метод "ПриЗаписи"
fail|Расширение не может быть применено
fail|Объект метаданных не существует: Ошибка выгрузки
fail|Error: object not found
pass|Обновление конфигурации успешно завершено
fail|Не найдена лицензия. Не обнаружен ключ защиты программы или полученная программная лицензия!
pass|Объект захвачен для редактирования: ОбщийМакет.Расш1К_ЗвукОшибки
pass|Захват объекта отменен: ОбщийМакет.Расш1К_ЗвукОшибки
pass|Объект помещен в хранилище: Справочник.Ошибки
pass|Обработка РегистрацияОшибокОбмена получена из хранилища
fail|{ОбщийМодуль.Расш1К_ЗвукОшибки.Модуль(12,5)}: Ошибка компиляции
fail|Справочник.Ошибки: не удалось захватить объект
fail|Объект ОбщийМакет.Расш1К_ЗвукОшибки захвачен другим пользователем. Невозможно захватить объект
EOF
	if ((fails)); then return 1; fi

	# Многострочные логи с командой: вердикт|команда|лог (\n — перевод строки).
	local cmd text
	while IFS='|' read -r expect cmd text; do
		[[ -z "$expect" ]] && continue
		if printf '%b\n' "$text" | classify_log - 0 "$cmd" >/dev/null; then got=pass; else got=fail; fi
		if [[ "$got" != "$expect" ]]; then
			echo "НЕВЕРНО: ожидалось $expect, получено $got ($cmd): $text" >&2
			fails=$((fails + 1))
		fi
	done <<'LOGS'
pass|/configurationrepositorybindcfg|\xef\xbb\xbfОшибка связывания с хранилищем конфигурации по адресу:\r\ntcp://srv:2542/repo-ext\r\nСоединение с хранилищем конфигурации не установлено\r\nПодключение информационной базы к хранилищу успешно завершено
pass|/configurationrepositorybindcfg|Подключение информационной базы к хранилищу успешно завершено
fail|/configurationrepositorybindcfg|Ошибка связывания с хранилищем конфигурации по адресу:\ntcp://srv:2542/repo-ext\nСоединение с хранилищем конфигурации не установлено
fail|/configurationrepositorybindcfg|Ошибка связывания с хранилищем конфигурации по адресу:\ntcp://srv:2542/repo-ext\nНеверное имя пользователя или пароль\nОшибка связывания с хранилищем конфигурации
fail|/configurationrepositorybindcfg|Ошибка связывания с хранилищем конфигурации по адресу:\nНе удалось подключиться к серверу хранилища\nПодключение информационной базы к хранилищу успешно завершено
fail|/configurationrepositorybindcfg|Подключение информационной базы к хранилищу успешно завершено\nОшибка связывания с хранилищем конфигурации по адресу:
fail|/configurationrepositorylock|Ошибка связывания с хранилищем конфигурации по адресу:\ntcp://srv:2542/repo-ext\nПодключение информационной базы к хранилищу успешно завершено
LOGS
	if ((fails)); then return 1; fi
	echo "self-test: разбор лога исправен"

	# Аргументы пакетной команды: ожидаемый вердикт check_batch (ok — принят, refuse — код 2).
	# approved:<вердикт> — тот же разбор с DESIGNER_BATCH_REPO_BIND_APPROVED=1, иначе без него.
	local args approved
	local -a argv
	while IFS='|' read -r expect args; do
		[[ -z "$expect" ]] && continue
		approved=""
		if [[ "$expect" == approved:* ]]; then approved=1; expect="${expect#approved:}"; fi
		eval "argv=($args)"
		if (DESIGNER_BATCH_REPO_BIND_APPROVED="$approved"; check_batch "${argv[@]}") >/dev/null 2>&1; then got=ok; else got=refuse; fi
		if [[ "$got" != "$expect" ]]; then
			echo "НЕВЕРНО: аргументы — ожидалось $expect, получено $got: $args" >&2
			fails=$((fails + 1))
		fi
	done <<'ARGS'
ok|/CheckModules -Extension Расш1 -Server
refuse|/ConfigurationRepositoryBindCfg -Extension Расш1 -forceBindAlreadyBindedUser -forceReplaceCfg
refuse|/ConfigurationRepositoryUnbindCfg -Extension Расш1 -force
approved:ok|/ConfigurationRepositoryBindCfg -Extension Расш1 -forceBindAlreadyBindedUser -forceReplaceCfg
approved:ok|/ConfigurationRepositoryUnbindCfg -Extension Расш1 -force
approved:refuse|/ConfigurationRepositoryCreate -Extension Расш1
ok|/ConfigurationRepositoryLock -Extension Расш1 -Objects /tmp/objects.xml
ok|/ConfigurationRepositoryCommit -Extension Расш1 -Objects /tmp/objects.xml -comment "BM-1707"
ok|/ConfigurationRepositoryUnLock -Extension Расш1 -Objects /tmp/objects.xml
ok|/ConfigurationRepositoryUpdateCfg -Extension Расш1 -force
ok|/ConfigurationRepositoryReport /tmp/report.mxl -Extension Расш1
refuse|/ConfigurationRepositoryF tcp://srv/repo /ConfigurationRepositoryLock
refuse|/ConfigurationRepositoryN agent1 /ConfigurationRepositoryLock
refuse|/ConfigurationRepositoryP secret /ConfigurationRepositoryLock
refuse|'/ConfigurationRepositoryF"tcp://srv/repo"' /ConfigurationRepositoryLock
refuse|/ConfigurationRepositoryNagent1 /ConfigurationRepositoryLock
refuse|/ConfigurationRepositoryPsecret /ConfigurationRepositoryLock
refuse|/ConfigurationRepositoryCreate -Extension Расш1
refuse|/ConfigurationRepositoryAddUser -User x -Pwd y
refuse|/ConfigurationRepositoryLock /ConfigurationRepositoryCommit
refuse|/N admin /CheckModules
refuse|/EraseData
ARGS
	if ((fails)); then return 1; fi
	echo "self-test: разбор аргументов исправен"
}

# ---------------------------------------------------------------------------
# Аргументы
# ---------------------------------------------------------------------------
TIMEOUT=""
OUT_FILE=""
RESULT_FILE=""
LOAD_MODE=0
DRY_RUN=0
MAIN_CONFIG=0
WITH_REPO=0
ARG_REPO_PATH=""
ARG_REPO_USER=""
while [[ $# -gt 0 ]]; do
	case "$1" in
		--timeout) TIMEOUT="${2:?--timeout требует значение}"; shift 2 ;;
		--out) OUT_FILE="${2:?--out требует значение}"; shift 2 ;;
		--result) RESULT_FILE="${2:?--result требует значение}"; shift 2 ;;
		--load) LOAD_MODE=1; shift ;;
		--dry-run) DRY_RUN=1; shift ;;
		--main-config) MAIN_CONFIG=1; shift ;;
		--repository) WITH_REPO=1; shift ;;
		--repository-path) ARG_REPO_PATH="${2:?--repository-path требует значение}"; shift 2 ;;
		--repository-user) ARG_REPO_USER="${2:?--repository-user требует значение}"; shift 2 ;;
		--self-test) self_test; exit $? ;;
		-h|--help) usage; exit 0 ;;
		--) shift; break ;;
		*) break ;;
	esac
done
BATCH=("$@")

[[ ${#BATCH[@]} -gt 0 ]] || { usage >&2; exit 2; }

case "$(uname -s)" in
	MINGW*|MSYS*|CYGWIN*|Windows_NT)
		refuse "Windows не поддерживается: запускайте в Linux-контейнере рабочего места или агента (docs/linux-compat.md)" ;;
esac

check_batch "${BATCH[@]}"
((REPO_CMD)) && WITH_REPO=1

# Известная ловушка: частичная (-listFile) или инкрементальная (-update) выгрузка
# в каталог без полной выгрузки падает с ошибкой «объект метаданных не существует».
if [[ "$CMD" == /dumpconfigtofiles ]]; then
	dump_dir=""; partial=0; baseline=""
	for i in "${!BATCH[@]}"; do
		case "${BATCH[$i],,}" in
			/dumpconfigtofiles) dump_dir="${BATCH[$((i + 1))]:-}" ;;
			-listfile|-update) partial=1 ;;
			-configdumpinfoforchanges) baseline="${BATCH[$((i + 1))]:-}" ;;
		esac
	done
	if [[ -n "$baseline" ]]; then
		# Дельта относительно внешнего ConfigDumpInfo.xml идёт в пустой каталог (config-sync-contract.mdc).
		[[ -f "$baseline" ]] || refuse "-configDumpInfoForChanges: нет файла версии ${baseline}"
		if [[ -d "$dump_dir" && -n "$(ls -A -- "$dump_dir")" ]]; then
			refuse "-configDumpInfoForChanges выгружает изменения в пустой каталог, а ${dump_dir} не пуст."
		fi
	elif ((partial)) && [[ ! -f "${dump_dir}/ConfigDumpInfo.xml" ]]; then
		refuse "частичная выгрузка (-listFile/-update) требует полной выгрузки в том же каталоге: нет ${dump_dir}/ConfigDumpInfo.xml. Сначала полная /DumpConfigToFiles в этот каталог."
	fi
fi

# ---------------------------------------------------------------------------
# Параметры из .dev.env
# ---------------------------------------------------------------------------
ROOT="$(dev_env_project_root "$0")"
# dev_env_load перезаписывает одноимённые переменные значениями .dev.env. Параметры хранилища
# из окружения (непустые) сохраняются поверх файла — как ${VAR:-$(dev_env_value VAR)}
# в release-gate.sh, — а ключи --repository-path/-user важнее и окружения.
REPO_ENV_VARS=(REPOSITORY_PATH REPOSITORY_USER REPOSITORY_PASSWORD REPOSITORY_PASSWORD_EMPTY REPOSITORY_PASSWORD_FILE)
declare -A REPO_ENV_KEEP=()
for v in "${REPO_ENV_VARS[@]}"; do
	if [[ -n "${!v:-}" ]]; then REPO_ENV_KEEP[$v]="${!v}"; fi
done
dev_env_load "$ROOT" || true
for v in "${!REPO_ENV_KEEP[@]}"; do
	printf -v "$v" '%s' "${REPO_ENV_KEEP[$v]}"
	export "${v?}"
done
[[ -z "$ARG_REPO_PATH" ]] || REPOSITORY_PATH="$ARG_REPO_PATH"
[[ -z "$ARG_REPO_USER" ]] || REPOSITORY_USER="$ARG_REPO_USER"

# Один запуск поверх .dev.env. Ставит обёртка thick-client-check: сборка EPF
# идёт той же платформой и в ту же базу, что и предприятие.
if [[ -n "${DESIGNER_PLATFORM_PATH:-}" ]]; then
	PLATFORM_PATH="$DESIGNER_PLATFORM_PATH"
fi
if [[ -n "${DESIGNER_INFOBASE_PATH:-}" ]]; then
	INFOBASE_KIND="${DESIGNER_INFOBASE_KIND:-server}"
	INFOBASE_PATH="$DESIGNER_INFOBASE_PATH"
fi
if [[ "${DESIGNER_IB_USER_SET:-}" == "1" ]]; then
	IB_USER="${DESIGNER_IB_USER:-}"
	IB_PASSWORD="${DESIGNER_IB_PASSWORD:-}"
fi

# Защита окружения (docs/dev-env-guard.md): роль базы, prod — только чтение, адрес data-MCP,
# хранилище через http(s). Изменяющей считается любая команда вне списка читающих и любой --load.
# Копия, переданная DESIGNER_INFOBASE_PATH, сверяется с базой .dev.env, а не считается ею.
# shellcheck source=lib/dev-env-guard.sh
source "${SCRIPT_DIR}/lib/dev-env-guard.sh"
DESIGNER_READ_COMMANDS=" /checkmodules /checkconfig /checkcanapplyconfigurationextensions /dumpcfg /dumpdbcfg /dumpconfigtofiles /configurationrepositoryreport /configurationrepositorydumpcfg "
GUARD_ARGS=(--env-file "${DEV_ENV_FILE:-$ROOT/.dev.env}")
if ((LOAD_MODE)) || [[ "$DESIGNER_READ_COMMANDS" != *" $CMD "* ]]; then GUARD_ARGS+=(--write); fi
if [[ -n "${DESIGNER_INFOBASE_PATH:-}" ]]; then
	case "$DESIGNER_INFOBASE_PATH" in
		/F*|/S*) GUARD_ARGS+=(--target "$DESIGNER_INFOBASE_PATH") ;;
		*) if [[ "${DESIGNER_INFOBASE_KIND:-server}" == server ]]; then GUARD_ARGS+=(--target "/S$DESIGNER_INFOBASE_PATH"); else GUARD_ARGS+=(--target "/F$DESIGNER_INFOBASE_PATH"); fi ;;
	esac
fi
((WITH_REPO)) && GUARD_ARGS+=(--repository)
dev_env_guard "${GUARD_ARGS[@]}" || exit 2

# Без -Extension проверки идут только по основной конфигурации: модули расширения
# не компилируются, а лог всё равно пишет «ошибок не обнаружено».
case "$CMD" in
	/checkmodules|/checkconfig|/checkcanapplyconfigurationextensions)
		has_ext=0
		for a in "${BATCH[@]}"; do [[ "${a,,}" == -extension ]] && has_ext=1; done
		if ((has_ext == 0 && MAIN_CONFIG == 0)) && [[ -n "${EXTENSION_NAME// /}" ]]; then
			refuse "${CMD} без -Extension не проверяет расширение адресно (/CheckModules и /CheckConfig — только основную конфигурацию). Добавьте -Extension \"${EXTENSION_NAME}\" (designer-batch-checks.mdc → The check ladder) или --main-config для осознанной проверки основной конфигурации."
		fi
		;;
esac

# Проверка всей типовой (--main-config) на БП идёт десятки минут и грузит общий хост агентов.
# Агенту без интерфейса — только по согласованию архитектора (question с оценкой времени).
if ((MAIN_CONFIG)) && [[ -n "${AGENT_HARNESS:-}" && "${DESIGNER_BATCH_MAIN_CONFIG_APPROVED:-}" != 1 ]]; then
	refuse "--main-config у агента — только по согласованию архитектора: agent-state question с целью и оценкой времени; после ответа запуск с DESIGNER_BATCH_MAIN_CONFIG_APPROVED=1 (designer-batch-checks.mdc → Heavy runs on a shared host)."
fi

TIMEOUT="${TIMEOUT:-${DESIGNER_TIMEOUT:-600}}"
[[ "$TIMEOUT" =~ ^[0-9]+$ && "$TIMEOUT" -gt 0 ]] || refuse "тайм-аут должен быть положительным числом секунд: $TIMEOUT"
TMP="${TMPDIR:-/tmp}"
OUT_FILE="${OUT_FILE:-${LOG_PATH:-$TMP/1cv8.log}}"
RESULT_FILE="${RESULT_FILE:-${RESULT_PATH:-$TMP/1cv8.result}}"

V8=""
for exe in 1cv8 1cv8.exe; do
	if V8="$(dev_env_platform_exe "$exe" 2>/dev/null)"; then break; fi
	V8=""
done
[[ -n "$V8" ]] || refuse "не найден 1cv8: проверьте PLATFORM_PATH в .dev.env"

CONN=()
if [[ -n "${INFOBASE_PATH:-}" ]]; then
	case "$INFOBASE_PATH" in
		/F*|/S*) CONN=("${INFOBASE_PATH:0:2}" "${INFOBASE_PATH:2}") ;;
		*)
			case "${INFOBASE_KIND:-file}" in
				file) CONN=(/F "$INFOBASE_PATH") ;;
				server) CONN=(/S "${INFOBASE_PATH/\//\\}") ;;   # сервер:порт/база → сервер:порт\база
				*) refuse "INFOBASE_KIND должен быть file или server: ${INFOBASE_KIND}" ;;
			esac ;;
	esac
elif [[ -n "${VRUNNER_IBCONNECTION:-}" ]]; then
	CONN=("${VRUNNER_IBCONNECTION:0:2}" "${VRUNNER_IBCONNECTION:2}")
else
	refuse "не задан INFOBASE_PATH (.dev.env) и нет VRUNNER_IBCONNECTION"
fi
if [[ "${DESIGNER_IB_USER_SET:-}" == "1" ]]; then
	USER_NAME="${IB_USER}"
	PASSWORD="${IB_PASSWORD:-}"
else
	USER_NAME="${IB_USER:-${VRUNNER_DBUSER:-}}"
	PASSWORD="${IB_PASSWORD:-${VRUNNER_DBPWD:-}}"
fi

ARGS=(DESIGNER "${CONN[@]}")
[[ -n "$USER_NAME" ]] && ARGS+=(/N "$USER_NAME")
[[ -n "$PASSWORD" ]] && ARGS+=(/P "$PASSWORD")
ARGS+=(/DisableStartupDialogs /DisableStartupMessages)
if ((WITH_REPO)); then
	REPO_PATH="${REPOSITORY_PATH:-${VRUNNER_STORAGE_NAME:-}}"
	REPO_USER="${REPOSITORY_USER:-${VRUNNER_STORAGE_USER:-}}"
	if [[ "${REPOSITORY_PASSWORD_EMPTY:-}" == 1 ]]; then
		# Явно пустой пароль пользователя хранилища (например, agent<N> без пароля). Ни
		# VRUNNER_STORAGE_PWD, ни общий ~/.secrets/storage-password не подставляются: там пароль
		# другого пользователя или проекта, и хранилище отвечает «неверный пароль».
		REPO_PWD=""
	else
		REPO_PWD="${REPOSITORY_PASSWORD:-${VRUNNER_STORAGE_PWD:-}}"
		# В контейнере агента пароль хранилища лежит в файле, а не в .dev.env.
		REPO_PWD_FILE="${REPOSITORY_PASSWORD_FILE:-$HOME/.secrets/storage-password}"
		if [[ -z "$REPO_PWD" && -r "$REPO_PWD_FILE" ]]; then
			REPO_PWD="$(tr -d '\r\n' <"$REPO_PWD_FILE")"
		fi
	fi
	[[ -n "$REPO_PATH" ]] || refuse "${CMD} требует хранилище: нет --repository-path, REPOSITORY_PATH (окружение или .dev.env) и VRUNNER_STORAGE_NAME"
	ARGS+=(/ConfigurationRepositoryF "$REPO_PATH")
	[[ -n "$REPO_USER" ]] && ARGS+=(/ConfigurationRepositoryN "$REPO_USER")
	[[ -n "$REPO_PWD" ]] && ARGS+=(/ConfigurationRepositoryP "$REPO_PWD")
fi
BATCH_AT=${#ARGS[@]}
ARGS+=("${BATCH[@]}" /Out "$OUT_FILE" /DumpResult "$RESULT_FILE")

masked() {
	local out=() prev=""
	for a in "$@"; do
		if [[ "${prev,,}" == /p || "${prev,,}" == /configurationrepositoryp ]]; then out+=("***"); else out+=("$a"); fi
		prev="$a"
	done
	printf '%q ' "${out[@]}"
}

# ---------------------------------------------------------------------------
# Виртуальный экран: xvfb-run -a → свой Xvfb → отказ. DISPLAY сеанса не используется.
# ---------------------------------------------------------------------------
HUMAN_DISPLAY="${DISPLAY:-}"
FIRST="${DESIGNER_XVFB_FIRST:-99}"
MODE=""
if [[ -n "${DESIGNER_DISPLAY:-}" ]]; then
	[[ "$DESIGNER_DISPLAY" != "$HUMAN_DISPLAY" ]] || refuse "DESIGNER_DISPLAY совпадает с DISPLAY сеанса ($HUMAN_DISPLAY) — это экран человека"
	MODE=display
elif command -v xvfb-run >/dev/null 2>&1; then
	MODE=xvfb-run
elif command -v Xvfb >/dev/null 2>&1; then
	MODE=xvfb
else
	hint="ibcmd"
	command -v ibcmd >/dev/null 2>&1 || [[ -x "$(dirname "$V8")/ibcmd" ]] || hint="vrunner (MCP-сервер vrunner)"
	echo "designer-batch: нет xvfb-run и Xvfb — Конфигуратор без виртуального экрана не запускаю. Используйте $hint." >&2
	exit 3
fi

case "$CMD" in
	/dumpconfigtofiles|/loadconfigfromfiles|/updatedbcfg|/dumpcfg|/loadcfg|/dumpib|/restoreib)
		if [[ -x "$(dirname "$V8")/ibcmd" ]]; then
			echo "designer-batch: для ${CMD} есть ibcmd (infobase config export/import/apply, infobase dump/restore) — он не требует экрана; предпочтительнее (см. tools/deploy-extension.sh)." >&2
		fi ;;
esac

echo "designer-batch: экран=${MODE}${DESIGNER_DISPLAY:+ $DESIGNER_DISPLAY}, тайм-аут=${TIMEOUT}s"
echo "designer-batch: $(masked "$V8" "${ARGS[@]}")"
((DRY_RUN)) && exit 0

command -v timeout >/dev/null 2>&1 || refuse "нет утилиты timeout (coreutils)"

# Одна тяжёлая операция Конфигуратора на хост: общий для контейнеров каталог блокировок
# (AGENT_LOCKS у агентов) или DESIGNER_HEAVY_LOCK. Ждём не дольше своего тайм-аута.
HEAVY_LOCK="${DESIGNER_HEAVY_LOCK:-${AGENT_LOCKS:+${AGENT_LOCKS}/designer-heavy.lock}}"
case "$CMD" in
	/checkmodules|/checkconfig|/dumpconfigtofiles|/loadconfigfromfiles|/updatedbcfg)
		if [[ -n "$HEAVY_LOCK" ]] && command -v flock >/dev/null 2>&1; then
			exec 9>>"$HEAVY_LOCK" || refuse "не открыть блокировку $HEAVY_LOCK"
			if ! flock -n 9; then
				echo "designer-batch: на хосте идёт другая тяжёлая операция Конфигуратора, жду до ${TIMEOUT}s ($HEAVY_LOCK)" >&2
				flock -w "$TIMEOUT" 9 || { echo "designer-batch: не дождался блокировки $HEAVY_LOCK за ${TIMEOUT}s" >&2; exit 1; }
			fi
		fi ;;
esac
mkdir -p "$(dirname "$OUT_FILE")" "$(dirname "$RESULT_FILE")"
rm -f "$RESULT_FILE"   # устаревший файл читался бы как вердикт этого запуска
: >"$OUT_FILE"

# Файл выгрузки: платформа пишет его под тем же именем во временный каталог рядом (та же файловая
# система — замена одним переименованием). Прежний файл не сходит за новый и не портится при сбое.
STAGE_DIR=""
TARGET=""
find_output_arg "${BATCH[@]}"
if [[ -n "$OUTPUT_AT" ]]; then
	TARGET="${BATCH[$OUTPUT_AT]}"
	[[ ! -L "$TARGET" ]] || TARGET="$(readlink -f -- "$TARGET")"
	[[ ! -e "$TARGET" || -f "$TARGET" ]] || refuse "файл выгрузки: «$TARGET» — не обычный файл"
	mkdir -p "$(dirname "$TARGET")"
	STAGE_DIR="$(mktemp -d "$(dirname "$TARGET")/.designer-batch.XXXXXX")" || refuse "не создать временный каталог рядом с $TARGET"
	ARGS[BATCH_AT + OUTPUT_AT]="$STAGE_DIR/$(basename "$TARGET")"
fi

# Окружение процесса 1cv8: только виртуальный экран, без Wayland сеанса.
RUN_ENV=(env -u WAYLAND_DISPLAY -u DISPLAY GDK_BACKEND=x11)

XVFB_PID=""
cleanup() {
	[[ -n "$XVFB_PID" ]] && kill "$XVFB_PID" 2>/dev/null || true
	[[ -n "$STAGE_DIR" ]] && rm -rf -- "$STAGE_DIR" || true
}
trap cleanup EXIT

rc=0
case "$MODE" in
	display)
		timeout -k 30 "$TIMEOUT" "${RUN_ENV[@]}" DISPLAY="$DESIGNER_DISPLAY" "$V8" "${ARGS[@]}" || rc=$? ;;
	xvfb-run)
		timeout -k 30 "$TIMEOUT" "${RUN_ENV[@]}" xvfb-run -a -n "$FIRST" -s "-screen 0 1280x1024x24 -nolisten tcp" "$V8" "${ARGS[@]}" || rc=$? ;;
	xvfb)
		n="$FIRST"
		while [[ -e "/tmp/.X${n}-lock" || -e "/tmp/.X11-unix/X${n}" ]]; do n=$((n + 1)); done
		Xvfb ":${n}" -screen 0 1280x1024x24 -nolisten tcp >/dev/null 2>&1 &
		XVFB_PID=$!
		for _ in $(seq 1 50); do [[ -e "/tmp/.X11-unix/X${n}" ]] && break; sleep 0.1; done
		[[ -e "/tmp/.X11-unix/X${n}" ]] || { echo "designer-batch: Xvfb :${n} не поднялся" >&2; exit 3; }
		timeout -k 30 "$TIMEOUT" "${RUN_ENV[@]}" DISPLAY=":${n}" "$V8" "${ARGS[@]}" || rc=$? ;;
esac

# ---------------------------------------------------------------------------
# Вердикт: три сигнала
# ---------------------------------------------------------------------------
verdict=0
if ((rc == 124 || rc == 137)); then
	# «превышен предел N с» читает release-gate.sh (отчёт шага): формулировку не менять без него.
	echo "сигнал 1, код возврата: тайм-аут — превышен предел ${TIMEOUT} с (процесс снят, результата нет; повторять тот же запуск не нужно — увеличьте --timeout или смотрите лог)"
	verdict=1
else
	echo "сигнал 1, код возврата: $rc"
	((rc == 0)) || verdict=1
fi

if [[ -s "$RESULT_FILE" ]]; then
	dr="$(tr -d '\r\n\357\273\277 ' <"$RESULT_FILE")"
	echo "сигнал 2, /DumpResult: $dr"
	[[ "$dr" == 0 ]] || verdict=1
else
	echo "сигнал 2, /DumpResult: файл не записан"
	verdict=1
fi

if command -v python3 >/dev/null 2>&1; then
	if diag="$(classify_log "$OUT_FILE" "$LOAD_MODE" "$CMD")"; then
		if ((verdict == 0)); then
			echo "сигнал 3, /Out: диагностики нет ($OUT_FILE)"
		else
			# Строка отказа платформы может не содержать известных слов диагностики («Неизвестный объект
			# метаданных … Form.<Имя>.Ext» при /LoadConfigFromFiles -listFile): причина — в хвосте журнала ниже.
			echo "сигнал 3, /Out: известных слов диагностики нет, но запуск не прошёл — причина в хвосте журнала ниже ($OUT_FILE)"
		fi
	else
		echo "сигнал 3, /Out: найдены строки диагностики ($OUT_FILE):"
		printf '  %s\n' "$diag"
		verdict=1
	fi
else
	echo "сигнал 3, /Out: не проверен — нет python3 ($OUT_FILE); результат не подтверждён"
	verdict=1
fi

# Файл выгрузки: успех платформы без нового непустого файла — не успех.
if [[ -n "$STAGE_DIR" ]]; then
	kept=""
	[[ ! -e "$TARGET" ]] || kept="; прежний файл не тронут"
	if ((verdict != 0)); then
		echo "файл выгрузки: запуск не прошёл, $TARGET не обновлён${kept}"
	else
		made="$STAGE_DIR/$(basename "$TARGET")"
		if [[ ! -e "$made" ]]; then
			# Платформа могла записать файл под другим расширением: он один и не пуст — берём его имя.
			mapfile -d '' -t found < <(find "$STAGE_DIR" -mindepth 1 -maxdepth 1 -type f -print0)
			if ((${#found[@]} == 1)); then
				made="${found[0]}"
				TARGET="$(dirname "$TARGET")/$(basename "$made")"
				echo "файл выгрузки: платформа записала его под именем $TARGET"
			fi
		fi
		if [[ ! -f "$made" ]]; then
			echo "файл выгрузки: не создан, хотя платформа сообщила об успехе — $TARGET${kept}"
			verdict=1
		elif [[ ! -s "$made" ]]; then
			echo "файл выгрузки: пустой, хотя платформа сообщила об успехе — $TARGET${kept}"
			verdict=1
		elif mv -f -- "$made" "$TARGET"; then
			echo "файл выгрузки: записан, $(stat -c %s -- "$TARGET") байт — $TARGET"
		else
			echo "файл выгрузки: не удалось поставить на место $TARGET${kept}"
			verdict=1
		fi
	fi
fi

# Запуск не прошёл — последние непустые строки /Out: причину не приходится искать в журнале руками.
if ((verdict != 0)) && command -v python3 >/dev/null 2>&1; then
	if out_tail="$(python3 -c "$TAIL_PY" "$OUT_FILE" 15)" && [[ -n "$out_tail" ]]; then
		echo "хвост /Out (последние непустые строки):"
		printf '%s\n' "$out_tail" | sed 's/^/  | /'
	else
		echo "хвост /Out: журнал пуст или не записан"
	fi
fi

# Код 139 — клиент убит сигналом SIGSEGV: в /Out причины нет, её пишет ядро. Повод — файл скобочного формата,
# собранный вручную: Конфигуратор падал при каждом помещении в хранилище (1c-project-template#171).
if ((rc == 139)); then
	echo "подсказка: код 139 — аварийное завершение клиента; проверьте журнал ядра (journalctl -k | grep segfault) и состав новых объектов (скобочные .bin: Ext/Form.bin, Ext/Interface.bin); повторять тот же запуск не нужно"
fi

if ((verdict == 0)); then echo "ВЕРДИКТ: успех"; else echo "ВЕРДИКТ: не прошло"; fi
exit "$verdict"
