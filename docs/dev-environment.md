# Среда разработки и публикации

## Две среды

| | DEV (локально) | PROD (сервер) |
|---|----------------|---------------|
| ИБ | `build/ib` (файловая) | `{SERVER}:{PORT}/{PROJECT_SLUG}` |
| Публикация | Автономный сервер `ibsrv` | IIS на `{PROD_HOST}` |
| URL веб-клиента | `http://localhost:8314/{PROJECT_SLUG}-dev/` | `http://{PROD_HOST}/{PROJECT_SLUG}/` |
| MCP data (если настроен) | `http://localhost:8314/{PROJECT_SLUG}-dev/hs/mcp` | `http://{PROD_HOST}/{PROJECT_SLUG}-mcp/hs/mcp` |

**Правило:** в `.dev.env` параметр `INFOBASE_PUBLISH_URL` всегда указывает на **DEV**.  
PROD-адреса хранятся в `INFOBASE_PUBLISH_URL_PROD` и `INFOBASE_DATA_MCP_URL_PROD` только для справки. Агент и UI-тесты не переключаются на PROD без явного запроса.

## Защита окружения

Инструменты шаблона перед работой вызывают общую проверку `dev_env_guard` ([`tools/lib/dev-env-guard.sh`](../tools/lib/dev-env-guard.sh), PowerShell — [`tools/lib/DevEnvGuard.ps1`](../tools/lib/DevEnvGuard.ps1)). Спецификация со сценариями — [dev-env-guard.md](dev-env-guard.md). Проверка отказывает (код 2, `dev-env-guard: отказ: …`):

| Ситуация | Кто отказывает |
|---|---|
| `INFOBASE_PATH` задан, `INFOBASE_ROLE` пуста или не `dev` / `test` / `prod` | все инструменты |
| `INFOBASE_ROLE=prod` и загрузка или изменение базы | `designer-batch.sh` (всё, кроме проверок и выгрузок), `release-gate.sh --load`, `deploy-extension.sh`, `load-objlist-*.sh`, `stand-load-guard.sh` |
| база записи в `GATE_FORBIDDEN_TARGETS` | те же изменяющие инструменты |
| адрес data-MCP совпадает с `INFOBASE_DATA_MCP_URL_PROD` или лежит под `INFOBASE_PUBLISH_URL_PROD` | все инструменты, при любой роли и при `TOOL_DATA=off` |
| роль не `prod`, а `INFOBASE_DATA_MCP_URL` не под `INFOBASE_PUBLISH_URL` (без `INFOBASE_DATA_MCP_SAME_BASE=1`) | все инструменты, кроме случая `TOOL_DATA=off` |
| `TOOL_DATA=off` или у базы нет публикации | клиенты data-MCP (`Invoke-DataMcp.ps1`, `invoke-datamcp.sh`) |
| `INFOBASE_ROLE=prod` и `code` / `raw` через data-MCP | клиенты data-MCP |

Хранилище через http(s)-прокси (`REPOSITORY_PATH=https://…`) — предупреждение: помещение через прокси даёт 502, при доступном сервере подключайтесь напрямую по `tcp://`.

Значения проверка берёт только из файла `.dev.env`: переменные окружения роль и адреса не подменяют.

Состояние окружения:

```bash
bash tools/dev-env-check.sh
```

```powershell
.\tools\dev-env-check.ps1
```

Команда печатает роль, базу, публикацию, адрес data-MCP и на какую базу он указывает, хранилище и итог. Её вызывает `/initproject`. Отказ исправляет человек в `.dev.env`; агент останавливается и сообщает текст отказа, а не обходит его.

Правильная настройка dev-базы без публикации:

```dotenv
INFOBASE_ROLE=dev
INFOBASE_PUBLISH_URL=
INFOBASE_DATA_MCP_URL=
TOOL_DATA=off
```

Отдельная MCP-публикация той же серверной базы (`http://srv-1c/app/` и `http://srv-1c/app-mcp/`) допускается, только если человек проверил её и записал `INFOBASE_DATA_MCP_SAME_BASE=1`.

## Linux-профиль IDE (Cursor Remote)

На Linux-хосте после clone:

```bash
bash tools/dev-env/linux/apply.sh
```

Скрипт подставляет `@PROJECT_ROOT@` в MCP/launch/settings и ставит `skip-worktree` на IDE-файлы. Подробнее: [tools/dev-env/README.md](../tools/dev-env/README.md).

## DSH рядом с Cursor

Проект шаблона открывается и в Cursor, и в DSH (DeepSeek Harness со слоем 1С: `dsh 1c`, `dsh 1c-web`). Источник правды один — `.cursor/` (правила, команды, скиллы, `mcp.json`) и `AGENTS.md`; для DSH из него собираются локальные файлы, в git они не попадают (`.gitignore`).

Первый раз — от пользователя, который работает в DSH, из корня проекта; сначала без `--apply` (показ, секреты замаскированы):

```bash
python3 tools/dsh-setup.py
python3 tools/dsh-setup.py --apply
```

| Что | Куда | Зачем |
|---|---|---|
| `1c-code-metadata-mcp`, `1c-graph-metadata-mcp`, `1c-data-mcp` | блок `# >>> dsh-setup` в `.dev.env` (`ONEC_MCP_*`) | встроенные серверы слоя 1С DSH берут адреса проекта отсюда |
| `1C-docs-mcp`, `1c-templates-mcp`, `1c-ssl-mcp`, `1c-syntax-checker-mcp`, `1c-code-check-mcp`, `1c-qa` | `$DSH_HOME/onec-mcp-settings.json` | общие серверы — одни на все проекты пользователя |
| прочие серверы (`.cursor/mcp.json` и `~/.cursor/mcp.json`) | `.mcp.json` (права 600) | DSH читает его как проектные MCP; свои серверы только для DSH — в `.dsh/mcp.override.json` |
| `.cursor/skills` | ссылка `.dsh/skills` | корень скиллов проекта у DSH |
| папка проекта | `$DSH_HOME/storages/workspace.json` | проект в списке рабочих областей; пока DSH запущен, шаг пропускается — закройте DSH и повторите |
| `.cursor/rules/*.mdc`, команды, скиллы | хранилище DSH (штатный импорт `context-import --source=cursor`) | DSH не подключает `.mdc` по `alwaysApply`/`globs` сам |

`AGENTS.md`, `USER-RULES.md` и `LLM-RULES.md` DSH читает сам. Слэш-команды Cursor, которых у DSH нет, агент выполняет по файлу `.cursor/commands/<имя>.md` (`AGENTS.md` → «Path convention»). `/updaterules` (`tools/update-from-template.sh`) после синхронизации обновляет импорт правил (`--import-only`, отключить — `--no-dsh-import`); на машине без DSH шаг пропускается. Профиль модели DeepSeek V4 — `/rulesmodel deepseekglmqwen` (прежнее `deepseek4` принимается).

Не запускайте в проекте шаблона `/rules1c deploy` DSH: он раскладывает канон ai_rules_1c заново (`.dsh/rules-1c`, `.dsh/commands-1c`) и заменяет `AGENTS.md` указателем, без оверлеев шаблона. По `.ai-rules.json` (канон разложен для Cursor) DSH сам откажется обновлять.

Повторный `dsh-setup.py` переписывает только свои блоки и файлы, прежние версии — `*.bak-dsh-<время>`. Откат импорта правил — `rollback project --tx=<id>` скрипта `dsh-1c-bundle/lib/context-import.js` (номер — в выводе `--apply`). Агентам без интерфейса (`dev-agent*`) нужен `.dsh/agent.env` — `docs/headless-agent.md`.

## Автономный сервер (DEV)

Конфиг: `build/standalone/config.yml`  
Каталог данных: `build/standalone/data` (или `STANDALONE_DATA_PATH`)  
Порт: `STANDALONE_PORT` (по умолчанию **8314**)

```powershell
# Первичная инициализация config.yml (если ещё нет)
.\tools\dev-standalone\init-config.ps1

# Запуск / остановка / перезапуск
.\tools\dev-standalone\start.ps1
.\tools\dev-standalone\stop.ps1
.\tools\dev-standalone\restart.ps1
```

На Linux:

```bash
bash tools/dev-standalone/init-config.sh
bash tools/dev-standalone/start.sh
bash tools/dev-standalone/stop.sh
bash tools/dev-standalone/restart.sh   # после ibcmd config apply
```

### После `ibcmd config apply`

`config apply --dynamic=force --session-terminate=force` перезапускает рабочие процессы ibsrv. Если сразу после apply CF идёт import/apply расширения через `--pid`, соединение с ibcmd может оборваться.

**Правило:** после каждого `config apply` — **`restart.sh` / `restart.ps1`**, затем MCP/тесты.

Вторая частая ошибка MCP: *«Попробуйте перезапустить сеанс»* — пул HTTP-сессий держит старый код расширения. **Лечится полным перезапуском ibsrv.**

**«Зомби» ibsrv:** процесс в `pgrep`, но `curl` на публикацию даёт `000`. `stop.sh` иногда недостаточен — `restart.sh` делает `kill -9` и ждёт HTTP 200.

`start.sh` проверяет только процесс, не HTTP — при зомби используйте `restart.sh`.

Рекомендуемый порядок загрузки в dev:

1. `ibcmd … config import` (CF или CFE)
2. `ibcmd … config apply --dynamic=force --session-terminate=force`
3. `bash tools/dev-standalone/restart.sh`
4. smoke: `tools/dev-standalone/Invoke-DataMcp.ps1 code -Text 'Результат = Строка(ТекущаяДатаСеанса());'`

### Загрузка расширения (CFE)

| Сценарий | Команда | Время |
|----------|---------|-------|
| Правки BSL / существующих объектов | `bash tools/deploy-extension.sh --list build/out/extension-partial-load-<EXT>.txt` | ~1–5 мин |
| Список из objlist | `bash tools/prepare-objlist.sh` → `bash tools/deploy-extension.sh` | ~1–5 мин |
| Новые объекты метаданных | `bash tools/deploy-extension.sh --full` | ~20–40 мин |

`EXTENSION_NAME` задаётся в `.dev.env`. Перед `ibcmd --db-path=…` **останавливайте ibsrv** (`stop.sh`).

Проверка публикации:

```powershell
Invoke-WebRequest "http://localhost:8314/{PROJECT_SLUG}-dev/" -UseBasicParsing
# Ожидается StatusCode 200

# /hs/mcp без Authorization на ibsrv отвечает 503. Это не «сервис не опубликован».
# С Basic (IB_USER / IB_PASSWORD из .dev.env, логин в UTF-8) ожидается 200.
# Пароль — пароль пользователя ИБ, не предполагайте, что он пустой.
# IIS без анонимного доступа вызывается так же: Basic из .dev.env.
.\tools\dev-standalone\Invoke-DataMcp.ps1 tools
```

Нативные инструменты `1c-data-mcp` в Cursor при этом не появляются: клиент не передаёт `Authorization`. Не вызывайте `mcp_auth` и не открывайте файловую базу через COM. Если с Basic тоже 503, а корень публикации 200 — в `config.yml` нет `http-services` → `APA_MCP` / `root: mcp`.

`IBCMD_CONFIG` в `.dev.env` указывает на `build/standalone/config.yml`.

## Связь с 1c-rules

- `INFOBASE_PUBLISH_URL` — источник правды для `/deploy-and-test`, `1c-tester`, `1c-data-mcp`; `INFOBASE_DATA_MCP_URL` — только адрес этой же базы.
- `STANDALONE_*`, `INFOBASE_PUBLISH_URL_PROD` — описаны здесь и в `USER-RULES.md`.
