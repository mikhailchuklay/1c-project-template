# Инструменты

Предназначен для хранения любых сторонних утилит, необходимых для настройки проекта или для дополнительной установки.

## Каталоги и скрипты

| Путь | Назначение |
|------|------------|
| `dev-standalone/` | Автономный DEV-сервер (`ibsrv`): init/start/stop/restart, `Invoke-DataMcp`, `_DevEnv.ps1` / `_DevEnv.sh` |
| `dev-env/` | Профили IDE: Linux (`linux/apply.sh`, MCP launcher) |
| `prepare-objlist.sh` | Разбор `objlist.txt` → `build/out/*.txt` |
| `load-objlist-config.sh` | Частичная загрузка `src/cf` через ibcmd |
| `load-objlist-extensions.sh` | Частичная загрузка `src/cfe/*` через ibcmd |
| `deploy-extension.sh` | stop → import → apply → restart для CFE |
| `ordinary-form.py` | Обычная форма `Ext/Form.bin` без MCP индекса: `unpack` в рабочий каталог (`payload/`, `decoded/`, манифест) и `build --verify` с проверкой записей (`match`); контракт `ordinary-form/1` навыка `v8unpack-cf`, нужен пакет `v8unpack`; тесты — `tools/tests/test_ordinary_form.py` |
| `designer-batch.sh` | Пакетный Конфигуратор на Linux: свой виртуальный экран, флаги, тайм-аут, вердикт по трём сигналам (`designer-batch-checks.mdc`) |
| `dev-env-check.sh` / `.ps1` | Состояние окружения: роль базы, публикация, на какую базу смотрит data-MCP, хранилище; вердикт защиты окружения (`docs/dev-env-guard.md`) |
| `lib/dev-env-guard.sh` / `lib/DevEnvGuard.ps1` | Общая проверка `dev_env_guard`: роль обязательна, prod — только чтение, data-MCP не на prod; её вызывают изменяющие и проверочные инструменты |
| `tests/test-dev-env-guard.sh`, `tests/DevEnvGuard.Tests.ps1` | Тесты защиты окружения по общей таблице `tests/dev-env-guard-cases.txt`; запуск — `.woodpecker/ci.yml` |
| `tests/test_dsh_setup.py` | Тесты `dsh-setup.py` без DSH (временный проект и HOME); запуск — `.woodpecker/ci.yml` |
| `check-bsl-calls.py` | Быстрая проверка вызовов BSL по исходникам: неопределённый метод, нет метода или он не экспортный в общем модуле; шаг `check-bsl-calls` гейта |
| `check-1c-standards.py` | Проверки по стандартам разработки и требованиям «1С:Совместимо» по исходникам (`*.bsl`, XML метаданных), без базы: длина строки, описание экспортных методов, закомментированный код, `Перейти`, пустое `Исключение`, `Сообщить`, модальные вызовы, `Выполнить` без безопасного режима, `ВЫБРАТЬ *`, имена и синонимы объектов, префикс расширения; с `--base <коммит>` — только новые находки в изменённых файлах. Подавление с причиной: `// check-1c:ignore <код> — причина` или `.1c-standards-accepted.txt`. Шаг `check-1c-standards` гейта (`docs/headless-agent.md`) |
| `tests/test_check_1c_standards.py` | Тесты `check-1c-standards.py` на временном дереве исходников и временном git-репозитории; запуск — `.woodpecker/ci.yml` |
| `thick-client-check.sh` | Толстый клиент, обычные формы: сценарий печати, отчётов и снимков на своём Xvfb (`docs/headless-agent.md`) |
| `mcp-platform-tools-launcher.sh` | MCP Platform Tools на Linux (локальный Cursor и Cursor Remote) |
| `fix-1c-platform-tools-vrunner-cmd.ps1` | Workaround quoting vrunner на Windows |
| `init-project-structure.ps1` | Каталоги vanessa-bootstrap (`project-structure.json`) |
| `dsh-setup.py` | DSH (DeepSeek Harness, слой 1С) рядом с Cursor: MCP из `.cursor/mcp.json` в `.dev.env`/`.mcp.json`/`$DSH_HOME`, ссылка `.dsh/skills`, рабочая область, импорт правил Cursor в DSH; без `--apply` — только показ; `--import-only` вызывает `update-from-template.sh` (`docs/dev-environment.md` → «DSH») |
| `update-from-template.ps1` | Синхронизация rules/skills/agents/commands из git-шаблона (`/updaterules`) |
| `update-from-template.sh` | То же для Linux/macOS без pwsh; `--check` — отставание от шаблона (0/1/2), журнал — `CHANGELOG-TEMPLATE.md` |
| `export-project-template.ps1` | Сборка/экспорт чистого шаблона из проектного репозитория (для мейнтейнеров) |
| `lists/` | Опциональные проектные списки partial-load |

* `*.json` — настройки vanessa-runner / автотестов  
* `vrunner.init.json.example` — шаблон подключения к ИБ  
* `syntax-check-excludes.txt` — исключения синтаксического контроля (при необходимости)

Значение параметров JSON — по схеме в файле или в справке продукта. Параметры DEV — в `.dev.env` (см. [docs/dev-environment.md](../docs/dev-environment.md)).
