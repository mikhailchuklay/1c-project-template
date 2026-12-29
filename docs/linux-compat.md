# Рабочая среда шаблона — только Linux

Windows не поддерживается с 29.12.2026: рабочие места и агенты работают в Linux-контейнерах (bash, python3, git, Xvfb, vanessa-runner, платформа в `/opt/1cv8/x86_64/<версия>`, PowerShell 7 — `pwsh`). Файлы, которые нужны только Windows, удалены, чтобы агент не выбирал неработающий путь. Документ — для сопровождающих шаблона.

## Инвариант запуска платформы

Процессы `1cv8` / `1cv8c`, запущенные агентом, не используют дисплей человека и не ждут диалог: при X-сеансе — только `xvfb-run -a` или свой `Xvfb`, без X — `ibcmd` / `vrunner`. Флаги `/DisableStartupDialogs /DisableStartupMessages /Out /DumpResult` и тайм-аут обязательны. Предпочтение: `ibcmd` → `vrunner` → `tools/designer-batch.sh`. Подробно: `.cursor/rules/designer-batch-checks.mdc`, `docs/headless-agent.md`.

## Чем заменены убранные инструменты

| Задача | Чем делать |
|---|---|
| Создать, скопировать, удалить, восстановить базу; кластеры, сеансы, хранилища, публикации | Devbox MCP |
| Загрузка и выгрузка файловой базы | `{PLATFORM_PATH}/ibcmd` |
| Загрузка и выгрузка серверной базы, сборка и разборка обработок | vanessa-runner: MCP `vrunner` или `xvfb-run -a vrunner` |
| Команды Конфигуратора и хранилища | `tools/designer-batch.sh` |
| Тест-клиент для QA MCP | `.cursor/skills/1c-qa-testing/scripts/qa-testclient.sh` |
| Автономный сервер | `tools/dev-standalone/*.sh` |
| Обновление правил | `tools/update-from-template.sh` |

Скрипты `.ps1` навыков, которые правят и проверяют XML метаданных, остались: они работают под `pwsh` на Linux. Вызов — `pwsh -NoLogo -NonInteractive -File <скрипт.ps1> …`.

## Что не берём из набора вендора

При следующем сведении с `comol/ai_rules_1c` эти файлы не возвращать. В проектах их удаляет `tools/update-from-template.sh` (список `REMOVED_FROM_TEMPLATE`); новый убранный файл добавляется и туда, и сюда.

| Файлы | Почему |
|---|---|
| `1c-metadata-manage`: `1c-db-ops`, `1c-epf-build`, `1c-epf-dump`, `cfe-update-from-bin.ps1` | запускают `1cv8.exe` |
| `1c-metadata-manage`: `1c-mxl-render` и `docs/mxl-render.md` | рисует макет средствами Windows |
| `1c-metadata-manage`: `web-info.ps1`, `web-publish.ps1`, `web-stop.ps1`, `web-unpublish.ps1` | есть версии на Python |
| `1c-repository-manage`: `repo-ops.ps1` | запускает `1cv8.exe` |
| `1c-qa-testing`: `qa-testclient.ps1` | есть `qa-testclient.sh` |
| навык `powershell-windows` | правила для Windows PowerShell |
| команда `/installfilesupdatescript` | планировщик задач Windows |
| установщик `install.ps1` | шаблон обновляется своим скриптом |
| ключи `.dev.env` `PLATFORM_ARGS`, `IBCMD_ARGS` | их читали только убранные скрипты |
| тесты `db-tools`, `web-ops` | проверяют убранные скрипты |

В остальных файлах вендора убирать рецепты Windows: `powershell.exe`, пути `C:\…`, `$env:TEMP`, `1cv8.exe`, IIS. Ветки «Windows или Linux» внутри рабочих скриптов не трогать — они не мешают, а правка усложнит следующее сведение.

## Прогон под pwsh 7 (09.11.2026)

Среда: контейнер образа `onec-agent-cursor:20261109-pwsh` (Ubuntu 24.04, PowerShell 7.6.9 из пакета Microsoft, пользователь `dev`, `LANG=ru_RU.UTF-8`, вывод UTF-8), платформа 8.3.27.2130 с ro-тома, временная файловая база `ibcmd infobase create` в `/tmp`; шаблон `b43a151` + правки этой ветки. Вызов везде `pwsh -NoLogo -NonInteractive -File <скрипт.ps1> …`. Выгрузка после всех правок загружена в базу (`ibcmd infobase config import` → `apply --force` → `check`), расширение — `import --extension` → `apply`: платформа приняла сгенерированные XML. Всего 66 вызовов, 51 в первом проходе и 15 после починки.

| Семейство | Что вызывалось | Результат |
|---|---|---|
| `cf-*` | `cf-info`, `cf-validate` (9 проверок), `dump-validate`, `cf-edit modify-property` | ok; `cf-edit` — после починки |
| `meta-*` | `meta-compile` (Catalog, Enum, Report), `meta-info`, `meta-edit add-ts` / `add-attribute` / `modify-property`, `meta-validate` (14 проверок), `meta-remove -DryRun`, `uuid-check` | ok; `meta-edit` — после починки; `meta-remove -DryRun` отказал по ссылкам на объект (rc=1 — штатно, не Linux) |
| `form-*` | `form-add` (Object, List), `form-info` (+ `-Handlers`), `form-edit` (реквизит, флажок, событие — заглушка обработчика дописана в `Module.bsl`), `form-validate` (27 проверок, обе формы), `form-compile -FromObject` | ok с первого прохода |
| `role-*` | `role-compile`, `role-info`, `role-edit add-rights`, `role-validate` (9 проверок) | ok; `role-edit` — после починки |
| `skd-*` | `add-template DataCompositionSchema -SetMainSKD`, `skd-compile`, `skd-info`, `skd-edit add-parameter`, `skd-validate` (11 проверок; XSD не проверялся — нет схем `v8-xsd-fetch`), `skd-decompile` | ok с первого прохода |
| `mxl-*` | `add-template SpreadsheetDocument`, `mxl-compile`, `mxl-info`, `mxl-validate` (6 проверок), `mxl-decompile` | ok с первого прохода |
| `cfe-*` | `cfe-init -ConfigPath`, `cfe-borrow -Module ObjectModule`, `cfe-patch-method Before` (+ `-Check`), `cfe-validate -ConfigPath` (17 проверок), `cfe-diff` | ok с первого прохода (первый `cfe-patch-method` отказал штатно: в модуле-источнике не было метода) |
| платформа | `ibcmd infobase create`, `config export` / `import` / `apply --force` / `check`, `config import --extension` / `apply --extension` | ok: конфигурация с каталогом, перечислением, отчётом, формами, ролью, СКД, макетом и расширение с заимствованием и перехватчиком применены |

**Что сломалось на Linux и починено** (один класс дефекта): семь скриптов правки после записи запускали свой валидатор через `powershell.exe` — на Linux такого исполняемого файла нет, правка уже записана, а запуск падает с кодом 1. Исправлено в `cf-edit`, `meta-edit`, `role-edit`, `subsystem-edit`, `subsystem-compile`, `interface-edit`, `xdto-edit` (2 места): хост выбирается по `$PSVersionTable.PSEdition` (`pwsh` на Core, `powershell.exe` на Windows PowerShell) — тот же приём, что уже был в `meta-compile`.

**Не подтвердилось как проблема:** `Join-Path` с обратными слешами (`..\..\_common\DevEnv.ps1`), `[Environment]::NewLine`, BOM и CRLF в записываемых XML и BSL, кириллица в путях и параметрах, `[System.IO.Path]::GetTempPath()`, `Start-Process` в `meta-compile` (пакетный режим не вызывался).

**Не проверено:** семейства `subsystem-*`, `xdto-*`, `interface-*`, `help`, `support-edit`, `epf-validate`, `epf/erf-scaffold` (только та же починка); Python-порты на Linux; `_common/Invoke-1CEdit.ps1` (`METADATA_PREVIEW`); пакетный режим `meta-compile`; загрузка в серверную базу и работа на реальной конфигурации (БП) — прогон был на пустой файловой базе.

**После обновления правил 28.12.2026** скрипты `1c-metadata-manage` заменены новыми версиями вендора, таблица прогона выше относится к прежним. Новые скрипты (`cfe-transfer`, `meta-copy`, `meta-rename`, `meta-decompile`, `form-decompile`, `hygiene-check`) под pwsh не прогонялись. `meta-remove -DryRun` при ссылках на объект теперь завершается с кодом 0, без `-DryRun` и `-Force` — с кодом 1.
