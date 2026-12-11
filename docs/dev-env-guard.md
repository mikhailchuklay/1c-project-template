# Защита окружения: роль базы и адрес data-MCP

Спецификация общей проверки окружения (issue #140). Реализация — `dev_env_guard` в
[`tools/lib/dev-env-guard.sh`](../tools/lib/dev-env-guard.sh) и её PowerShell-пара `Invoke-DevEnvGuard` в
[`tools/lib/DevEnvGuard.ps1`](../tools/lib/DevEnvGuard.ps1). Обе проходят одну таблицу случаев
[`tools/tests/dev-env-guard-cases.txt`](../tools/tests/dev-env-guard-cases.txt). Показ состояния —
`tools/dev-env-check.sh` (`tools/dev-env-check.ps1`).

## Зачем

В проекте на шаблоне `INFOBASE_ROLE` была пустой, а `INFOBASE_DATA_MCP_URL` указывал на data-MCP рабочей базы
клиента: у dev-базы не было веб-публикации. Агент планировал «проверки на dev» через этот адрес, рабочую базу
спасла только неудачная авторизация. Мягкая защита (агент переспрашивает о роли, `release-gate.sh --load`
отказывает при `prod`) от такой ошибки не спасает. Проверка делает её невозможной в инструментах шаблона.

## Входные данные

Значения читаются **только из файла `.dev.env`** проекта (того же, что берут инструменты). Переменные окружения
их не переопределяют: иначе роль или адрес можно было бы подменить в окружении запуска. Исключение —
`GATE_FORBIDDEN_TARGETS` из окружения: он только добавляет запреты.

| Ключ | Роль в проверке |
|---|---|
| `INFOBASE_PATH`, `INFOBASE_KIND` | база проекта; без `INFOBASE_PATH` роль не требуется |
| `INFOBASE_ROLE` | `dev` \| `test` \| `prod` |
| `INFOBASE_PUBLISH_URL` | публикация этой базы |
| `INFOBASE_DATA_MCP_URL` | отдельный адрес data-MCP; пусто — `INFOBASE_PUBLISH_URL` + `/hs/mcp` |
| `INFOBASE_DATA_MCP_SAME_BASE` | `1` — человек подтвердил, что `INFOBASE_DATA_MCP_URL` — отдельная публикация той же базы |
| `INFOBASE_PUBLISH_URL_PROD`, `INFOBASE_DATA_MCP_URL_PROD` | адреса рабочей базы, только для сравнения |
| `TOOL_DATA` | `off` — data-MCP выключен |
| `REPOSITORY_PATH` | адрес хранилища |
| `GATE_FORBIDDEN_TARGETS` | базы, в которые не пишут никогда |

Сравнение адресов: регистр не важен, хвостовые `/` и `/hs/mcp` отбрасываются; у адреса публикации отбрасывается
и хвостовой сегмент языка (`/ru`, `/en`). «Адрес под публикацией» — равен корню публикации или начинается
с `<корень>/`.

## Режимы вызова

| Режим | Кто вызывает | Что добавляется к общим проверкам |
|---|---|---|
| проверка (по умолчанию) | все инструменты, `dev-env-check` | — |
| `--write` | загрузка, применение, хранилище, `release-gate.sh --load`, `deploy-extension.sh`, `load-objlist-*.sh`, `stand-load-guard.sh`, изменяющие команды `designer-batch.sh` | запрет записи в prod и в `GATE_FORBIDDEN_TARGETS` |
| `--data-mcp` | `Invoke-DataMcp.ps1`, `invoke-datamcp.sh` | data-MCP должен быть включён; при `prod` — только чтение |
| `--repository` | команды хранилища `designer-batch.sh`, `release-gate.sh` с хранилищем | предупреждение о http(s)-хранилище |

Коды: `0` — можно; `2` — отказ (текст в stderr начинается с `dev-env-guard: отказ:`). Предупреждения
(`dev-env-guard: предупреждение:`) код не меняют. Нет `.dev.env` — проверка пропускается: инструмент сам
сообщит, что настроек нет.

## Requirements

### Requirement: Роль базы обязательна

Если в `.dev.env` задан `INFOBASE_PATH`, проверка MUST отказать при пустой `INFOBASE_ROLE` и при значении вне
`dev` | `test` | `prod`. Текст отказа называет ключ и допустимые значения. Агент роль не ставит и не переспрашивает:
её записывает человек.

**Definition of Done:** случаи `role-empty`, `role-invalid`, `role-empty-no-path` таблицы проходят в bash и в pwsh.

#### Scenario: Пустая роль при заданной базе
- GIVEN `INFOBASE_PATH=srv-1c/base`, `INFOBASE_ROLE=` пусто
- WHEN любой инструмент вызывает проверку
- THEN код 2, текст «INFOBASE_ROLE не задана … укажите dev | test | prod»

#### Scenario: Неверная роль
- GIVEN `INFOBASE_ROLE=stage`
- WHEN вызывается проверка
- THEN код 2, тот же текст

#### Scenario: Базы нет — роль не нужна
- GIVEN `INFOBASE_PATH` пуст, `INFOBASE_ROLE` пуста
- WHEN вызывается проверка
- THEN код 0

### Requirement: prod — только чтение

При `INFOBASE_ROLE=prod` изменяющий вызов (`--write`) в базу проекта MUST получить отказ. Базой проекта считается
вызов без `--target` или с `--target`, совпадающим с `INFOBASE_PATH`. Копия, которую человек назвал явно
(`--target` другой базы, например `DESIGNER_INFOBASE_PATH`), ролью не покрывается. Изменяющий вызов в базу из
`GATE_FORBIDDEN_TARGETS` MUST получить отказ при любой роли. Чтение (проверки модулей, выгрузки) при `prod` разрешено.

**Definition of Done:** случаи `prod-write`, `prod-write-same-target`, `prod-write-other-target`, `prod-read`,
`forbidden-target`; self-test `designer-batch.sh` различает изменяющие и читающие команды.

#### Scenario: Загрузка в prod
- GIVEN `INFOBASE_ROLE=prod`
- WHEN `release-gate.sh --load`, `designer-batch.sh -- /LoadConfigFromFiles …`, `deploy-extension.sh` или иной изменяющий вызов
- THEN код 2, «INFOBASE_ROLE=prod … только чтение»

#### Scenario: Проверка модулей на prod
- GIVEN `INFOBASE_ROLE=prod`, data-MCP настроен корректно
- WHEN `designer-batch.sh -- /CheckModules …`
- THEN код 0

#### Scenario: Запрещённая база
- GIVEN `GATE_FORBIDDEN_TARGETS=srv-1c/customer`, `--write --target /Ssrv-1c\customer`
- WHEN вызывается проверка
- THEN код 2 при любой роли

### Requirement: data-MCP не указывает на рабочую базу

Действующий адрес data-MCP (`INFOBASE_DATA_MCP_URL`, иначе `INFOBASE_PUBLISH_URL`; у клиента — явно переданный
`-Url`) MUST NOT совпадать с `INFOBASE_DATA_MCP_URL_PROD` и MUST NOT лежать под `INFOBASE_PUBLISH_URL_PROD`. Отказ
действует при любой роли и при любом `TOOL_DATA`, в каждом инструменте: адрес рабочей базы в
`INFOBASE_DATA_MCP_URL` не прописывается никогда, даже «выключенным».

**Definition of Done:** случаи `data-eq-prod`, `data-eq-prod-tool-off`, `data-under-prod-publish`,
`publish-eq-prod`, `url-override-prod`.

#### Scenario: data-MCP равен prod-адресу
- GIVEN `INFOBASE_DATA_MCP_URL` и `INFOBASE_DATA_MCP_URL_PROD` — один адрес (с точностью до регистра и `/hs/mcp`)
- WHEN вызывается проверка
- THEN код 2, «адрес data-MCP — адрес рабочей базы»

#### Scenario: Публикация dev совпала с prod
- GIVEN `INFOBASE_DATA_MCP_URL` пуст, `INFOBASE_PUBLISH_URL` = `INFOBASE_PUBLISH_URL_PROD`
- WHEN вызывается проверка
- THEN код 2

### Requirement: data-MCP — на публикации этой же базы

При роли `dev`, `test` или пустой (кроме `prod`) и `TOOL_DATA` не `off` заданный `INFOBASE_DATA_MCP_URL` MUST лежать под
`INFOBASE_PUBLISH_URL`. Отдельная публикация той же базы допускается, только если человек записал
`INFOBASE_DATA_MCP_SAME_BASE=1`; агент этот ключ не ставит. Иначе — отказ в каждом инструменте.

**Definition of Done:** случаи `dev-data-own`, `dev-data-foreign`, `dev-data-no-publish`, `dev-data-same-base`,
`dev-tool-off-foreign`.

#### Scenario: data-MCP чужой базы
- GIVEN `INFOBASE_ROLE=dev`, `INFOBASE_PUBLISH_URL=http://localhost:8314/app-dev/`, `INFOBASE_DATA_MCP_URL=http://srv-1c/other/hs/mcp`
- WHEN вызывается проверка
- THEN код 2, «data-MCP не на публикации этой базы»

#### Scenario: Публикации нет, адрес data-MCP задан
- GIVEN `INFOBASE_ROLE=dev`, `INFOBASE_PUBLISH_URL` пуст, `INFOBASE_DATA_MCP_URL` задан
- WHEN вызывается проверка
- THEN код 2 (это случай из issue)

#### Scenario: Своя публикация
- GIVEN `INFOBASE_ROLE=dev`, `INFOBASE_DATA_MCP_URL` = `INFOBASE_PUBLISH_URL` + `hs/mcp`
- WHEN вызывается проверка
- THEN код 0, без вывода

### Requirement: Без публикации data-MCP выключен

Клиент data-MCP (`--data-mcp`) MUST отказать, если `TOOL_DATA=off` или если у базы нет адреса data-MCP
(`INFOBASE_PUBLISH_URL` и `INFOBASE_DATA_MCP_URL` пусты, явного `-Url` нет). Текст говорит, что data-MCP выключен и
обходных путей (COM, чужая публикация, prod-адрес) не ищут. Остальные инструменты от этого не отказывают.
При `INFOBASE_ROLE=prod` клиент выполняет только чтение: `query`, `validate-query`, `last-error`, `tools`;
`code` и `raw` — отказ.

**Definition of Done:** случаи `dev-no-publish-data`, `dev-no-publish-check`, `tool-off-data`, `tool-off-check`,
`prod-data-code`, `prod-data-query`.

#### Scenario: dev без публикации
- GIVEN `INFOBASE_ROLE=dev`, публикации и адреса data-MCP нет
- WHEN `Invoke-DataMcp.ps1 tools`
- THEN код 2, «data-MCP выключен … не ищите обходных путей»
- AND `designer-batch.sh -- /CheckModules …` проходит

### Requirement: Хранилище через http(s) — предупреждение

При `--repository` и `REPOSITORY_PATH`, начинающемся с `http://` или `https://`, проверка MUST напечатать
предупреждение с рекомендацией перейти на прямой `tcp://`, если он доступен, и вернуть код 0.

**Definition of Done:** случаи `repo-http`, `repo-tcp`.

#### Scenario: Хранилище через веб-прокси
- GIVEN `REPOSITORY_PATH=https://repo.example.com/repo/app`
- WHEN команда хранилища `designer-batch.sh`
- THEN предупреждение «хранилище через http(s)-прокси … tcp://», код 0

### Requirement: Показ состояния

`tools/dev-env-check.sh` (`.ps1`) MUST печатать роль, базу, публикацию, действующий адрес data-MCP и на какую базу он
указывает (эта база / отдельная публикация, подтверждённая человеком / рабочая база / чужая / выключен),
хранилище с транспортом и вердикт проверки. Код возврата — как у проверки (0 или 2). `/initproject` вызывает её
при онбординге.

**Definition of Done:** тест `dev-env-check` в bash-наборе: корректная настройка — код 0 и строка `Итог: OK`;
пустая роль — код 2.

### Requirement: Корректные проекты не ломаются

Роль `dev` или `test`, data-MCP на своей публикации или `TOOL_DATA=off`, хранилище `tcp://` или пусто — проверка
MUST вернуть 0 без вывода во всех режимах, кроме `--write` при `prod`.

**Definition of Done:** случаи `dev-data-own`, `dev-publish-only`, `dev-tool-off`, `test-own-write`, `no-env-file`.

## Правила агента

- Адрес рабочей базы в `INFOBASE_DATA_MCP_URL` не прописывается никогда.
- Отказ проверки — правильный исход. Агент останавливает зависимую работу и сообщает человеку текст отказа;
  не правит `.dev.env`, не меняет адреса и роль, не ищет обходных путей (COM, другой адрес, ручной `curl`).

Правила: `.cursor/rules/dev-standards-env.mdc` (`INFOBASE_ROLE`, data-MCP), `.cursor/rules/verification-gates.mdc`.
