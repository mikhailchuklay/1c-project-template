# Playbook: начальная настройка проекта {PROJECT_SLUG}

Пошаговая инструкция для нового разработчика или новой рабочей машины.
Ориентир — Cursor + расширение **1C: Platform Tools** + серверная ИБ
`{PROJECT_SLUG}`.

## Что получится в конце

При настройке MCP пройдите также [вопросы подключения и регистрации персонального RLM](rlm-setup.md).

- Каталоги проекта по шаблону [vanessa-bootstrap](project-structure.md)
- Подключение к серверной ИБ из `env.json`
- Рабочие команды vrunner (выгрузка/загрузка, Конфигуратор, Предприятие)
- Установленные зависимости OneScript в `oscript_modules/`
- Настроенные MCP-серверы и навыки AI-агента
- Пакет правил **1c-rules** (AGENTS.md, rules, agents, commands, skills)
- Локальный Git и связь с GitHub

## Предварительные требования

| Компонент | Назначение |
|-----------|------------|
| [Cursor](https://cursor.com/) или VS Code | IDE |
| Расширение [1C: Platform Tools](https://marketplace.visualstudio.com/items?itemName=yellow-hammer.1c-platform-tools) | Команды 1С, vrunner, отладка |
| Расширение [1C: Platform Tools MCP](https://marketplace.visualstudio.com/items?itemName=yellow-hammer.mcp-1c-platform-tools) | MCP для агента |
| Платформа 1С **{PLATFORM_VERSION}** | `/opt/1cv8/x86_64/{PLATFORM_VERSION}` |
| [.NET 8](https://dotnet.microsoft.com/download/dotnet/8.0) | Отладка 1С |
| PowerShell 7 (`pwsh`) | Скрипты навыка `1c-metadata-manage` |
| Git | Версионирование |
| Node.js | MCP `mcp-1c-platform-tools` |
| Доступ к серверу `{SERVER}:{PORT}` | Клиент-серверная ИБ |

## 1. Открыть проект

```bash
cd {PROJECT_ROOT}
```

В Cursor: **File → Open Folder** → каталог с файлом `packagedef` в корне.
Без `packagedef` расширение 1C: Platform Tools не активируется.

## 2. Структура каталогов проекта

Проект использует шаблон **vanessa-bootstrap** (`docs/`, `src/cf`, `features/`, `tests/` и др.).
Подробное описание дерева — в [project-structure.md](project-structure.md).

Команда **идempotent**: существующие каталоги и `README.md` не перезаписываются.

### 2.1. Через Platform Tools (рекомендуется)

**Инструменты 1С → Зависимости → Инициализировать структуру проекта**

или **Ctrl+Shift+P → `1C: Зависимости: Инициализировать структуру проекта`**.

### 2.2. Автоматически — скрипт

Для новой машины, CI или без UI расширения:

```bash
cd {PROJECT_ROOT}
pwsh -NoLogo -NonInteractive -File tools/init-project-structure.ps1
```

Скрипт читает манифест `tools/project-structure.json` (тот же набор каталогов, что у расширения).

### 2.3. Через MCP-агента

При подключённом `mcp-1c-platform-tools` попросите агента вызвать
`initializeProjectStructure` с `projectPath` = корень репозитория.

### 2.4. Проверка

```bash
ls -d src/cf features tests tools
```

Команда должна перечислить все четыре каталога без ошибок.

> В этом репозитории структура уже создана. Шаг нужен при **новом** проекте или после `git clone`, если каталоги отсутствуют.

## 3. OneScript и OPM

### 3.1. Установка через OVM

В панели **Инструменты 1С → Зависимости**:

1. **Установить OneScript** (через OVM)
2. **Установить пакетный менеджер OneScript** (OPM)

Либо вручную: установите [OVM](https://github.com/oscript-library/ovm) по инструкции проекта, затем `ovm install stable` и `ovm use stable`.

### 3.2. PATH — частая проблема

Если расширение не находит `oscript`/`opm` и снова предлагает установку, каталог OVM не попал в PATH.

**Проверка:**

```bash
command -v oscript opm
oscript -version
opm --version
```

**Исправление** — добавьте каталог с `oscript` в PATH в `~/.profile`. Где он лежит, покажет `find ~ -name oscript -type f 2>/dev/null`.

**После правки PATH полностью перезапустите Cursor** (все окна).

## 4. Подключение к информационной базе

### 4.1. `env.json` (в репозитории)

Строка подключения для vrunner — формат `/S`:

```json
"--ibconnection": "/S\"{SERVER}:{PORT}\\{PROJECT_SLUG}\""
```

Версия платформы:

```json
"--v8version": "{PLATFORM_VERSION}"
```

Учётные данные в `env.json` **не хранятся** — только в локальном профиле.

### 4.2. `env.local.json` (локально, не в git)

Создайте файл `env.local.json` в корне проекта:

```json
{
    "$schema": "https://raw.githubusercontent.com/vanessa-opensource/vanessa-runner/develop/vanessa-runner-schema.json",
    "default": {
        "--db-user": "ваш_пользователь",
        "--db-pwd": "ваш_пароль"
    }
}
```

Файл перечислен в `.gitignore`.

### 4.3. `.dev.env` (локально, не в git)

Параметры для слэш-команд и субагентов 1c-rules. Минимально заполните:

```ini
PLATFORM_VERSION=
PLATFORM_PATH={PLATFORM_PATH}
INFOBASE_KIND=server
INFOBASE_PATH={SERVER}:{PORT}/{PROJECT_SLUG}
IB_USER=ваш_пользователь
IB_PASSWORD=ваш_пароль
INFOBASE_ROLE=dev
# Только публикация базы разработки. Адрес рабочей базы сюда не вписывать:
INFOBASE_PUBLISH_URL=http://{DEV_HOST}/{PROJECT_SLUG}/
# Рабочая база — для справки и для защиты от случайного обращения:
INFOBASE_PUBLISH_URL_PROD=
INFOBASE_DATA_MCP_URL_PROD=
```

`INFOBASE_ROLE` (`dev` / `test` / `prod`) обязательна, если задан `INFOBASE_PATH`: без неё инструменты шаблона отказывают. Проверка настройки — `tools/dev-env-check.sh`.

**Хранилище конфигурации (обязательный вопрос при init):** спросите один раз, ведётся ли проект через хранилище 1С. Да → `REPOSITORY_PATH` + `REPOSITORY_USER` / `REPOSITORY_PASSWORD`. Нет → `REPOSITORY_PATH` пустой. Подробно: `TEMPLATE.md` §2, `AGENTS.md`, skill `1c-repository-manage`.

## 5. Зависимости проекта (vanessa-runner)

После того как `oscript` и `opm` доступны в PATH:

```bash
cd {PROJECT_ROOT}
opm install -l
```

Или в UI: **Инструменты 1С → Зависимости → Установить зависимости**.

Проверка:

```bash
xvfb-run -a oscript_modules/bin/vrunner version
```

Ожидается версия **2.6.1** (из `packagedef`).

Каталог `oscript_modules/` не коммитится — каждый разработчик ставит зависимости локально.

## 6. Правила и навыки разработки 1С

Проекты из [1c-project-template](https://github.com/mikhailchuklay/1c-project-template) уже содержат `AGENTS.md`, `.cursor/rules/`, agents, commands, skills.  
Базовый апстрим `comol/ai_rules_1c` нужен **мейнтейнерам шаблона** (обновление самого template), не каждому проектному `/updaterules`.

### 6.1. Первая установка (только если проект без правил)

Если клонировали шаблон — этот шаг **пропустите**. Если в репозитории нет `.cursor/rules`, возьмите правила из шаблона: клонируйте [1c-project-template](https://github.com/mikhailchuklay/1c-project-template) в отдельный каталог и запустите его скрипт синхронизации из корня проекта (раздел 6.2). `.dev.env` создайте из `.dev.env.example`. Установщик вендора (`install.ps1`) не используйте.

### 6.2. Обновление правил (проект из шаблона) — основной путь

Слэш-команда **`/updaterules`** или скрипт:

```bash
cd {PROJECT_ROOT}
# При необходимости задайте в .dev.env:
# RULES_TEMPLATE_URL=https://github.com/mikhailchuklay/1c-project-template.git
# RULES_TEMPLATE_REF=master
bash tools/update-from-template.sh
```

Скрипт клонирует/обновляет кэш шаблона и копирует `.cursor/rules`, skills (кроме Platform Tools), agents, commands, `AGENTS.md`, `.dev.env.example`, `docs/headless-agent.md` сам `tools/update-from-template.sh`, `tools/deploy-extension.sh` и `tools/dev-standalone/`; `.gitattributes` — только если в проекте его нет (существующий не перезаписывается, расхождение выводится предупреждением).  
Файлы, убранные из шаблона, скрипт удаляет и в проекте.  
**Не трогает:** `.dev.env`, `memory.md`, `USER-RULES.md`, `.cursor/mcp.json`, `src/`, `openspec/specs|changes`.

После обновления: сравните diff `AGENTS.md`; новые ключи из `.dev.env.example` (скрипт перечисляет их; например `TOOL_*`, `USE_EDT`, `REPOSITORY_*`) перенесите в `.dev.env`; старые `CONFIG_STORAGE_*` замените на `REPOSITORY_*`.

### 6.3. Что ставится

| Каталог / файл | Содержимое |
|----------------|------------|
| `AGENTS.md` | Всегда активные правила агента |
| `.cursor/rules/*.mdc` | On-demand правила (формы, запросы, архитектура, …) |
| `.cursor/agents/*.md` | Субагенты (`1c-developer`, `1c-explorer`, …) |
| `.cursor/commands/*.md` | Слэш-команды (`/doctor`, `/getconfigfiles`, `/deploy-and-test`, …) |
| `.cursor/skills/*/SKILL.md` | Навыки (`mcp-1c-tools`, `1c-metadata-manage`, `openspec-*`, …) |
| `USER-RULES.md`, `memory.md` | Шаблоны под проект (не перезаписываются при update) |

### 6.4. Проверка

```bash
ls AGENTS.md .ai-rules.json USER-RULES.md memory.md
ls .cursor/rules/*.mdc .cursor/skills/*/SKILL.md .cursor/agents/*.md | wc -l
```

Диагностика готовности: слэш-команда **`/doctor`**.

### 6.5. Порядок с MCP

Если MCP ставите дистрибутивом vibecoding1c.ru (`INSTALL.md`, режим 3 — `GLOBAL_ROOT`), **сначала MCP, потом 1c-rules** — установщик обнаружит внешнюю схему и не затрёт `mcp.json`. Иначе MCP рендерится из каталога 1c-rules при `init`/`update`.

## 7. MCP для AI-агента

Конфигурация проекта: `.cursor/mcp.json`.

| Сервер | Назначение |
|--------|------------|
| `mcp-1c-platform-tools` | Команды Platform Tools через IPC |
| `rlm-tools-bsl` | Локальный поиск по BSL (`127.0.0.1:9000`). Запасной канал, если graph и code-metadata недоступны |
| `1c-syntax-checker-mcp` | Проверка синтаксиса BSL |
| `1C-docs-mcp` | Справка платформы |
| `1c-templates-mcp` | Шаблоны кода |
| `1c-code-check-mcp` | 1С:Напарник |
| `1c-ssl-mcp` | БСП / SSL |
| `1c-data-mcp` | Работа с данными ИБ через HTTP-сервис |

Для Platform Tools MCP включите IPC в `.vscode/settings.json`:

```json
"1c-platform-tools.ipc.enabled": true,
"1c-platform-tools.ipc.port": 40241
```

После изменений: **Ctrl+Shift+P → Developer: Reload Window**.

### 7.1. `1c-data-mcp`

URL — `INFOBASE_DATA_MCP_URL` из `.dev.env`, а если он пуст — `INFOBASE_PUBLISH_URL` + `hs/mcp`. Это всегда база разработки, не рабочая:

```text
http://{DEV_HOST}/{PROJECT_SLUG}/hs/mcp
```

Чтобы нативные инструменты Cursor появились сами, эндпоинт должен быть доступен **без пароля** (отдельная публикация со встроенным пользователем). Публикации создаёт Devbox MCP; образец состава — `deploy/mcp-publish/`.

Если публикация не анонимная, канал один и тот же — и для автономного сервера, и для веб-сервера с паролем. У `ibsrv` нет `default.vrd`: анонимный `GET /hs/mcp` отвечает **503**, на веб-сервере обычно **401**. Тот же запрос с Basic (`IB_USER` / `IB_PASSWORD` из `.dev.env`, логин в UTF-8) отвечает **200**. Пароль — пароль пользователя информационной базы; его читают из `.dev.env` и не считают пустым по умолчанию. Cursor заголовок `Authorization` не шлёт, нативные инструменты не появляются. Агент вызывает `tools/dev-standalone/Invoke-DataMcp.ps1`. Не подключаться через COM и не вызывать `mcp_auth`. Автономный сервер поднимают и останавливают только `start.sh` / `stop.sh`.

### 7.2. Devbox MCP: личный токен

Через Devbox агент узнаёт базы, кластеры, хранилища и публикации, поэтому подключите его до раздела 4. Сервер прописывается не в проекте, а в личных настройках Cursor — `~/.cursor/mcp.json`.

Devbox принимает только личный токен, входа через OAuth у него нет: кнопка «Sign In» не поможет.

1. Попросите токен у администратора Devbox. Он выпускает его в панели Devbox на странице «Токены доступа»; токен показывается один раз. Если записи `devbox` в вашем файле нет, спросите и адрес сервера (на рабочих местах 1commerce она уже есть).
2. Напишите агенту «подключи Devbox» и вставьте токен в чат. Агент сам пропишет его в `~/.cursor/mcp.json`, не меняя остальные серверы.
3. Выключите и включите `devbox` в Settings → MCP.

Запись после настройки:

```json
"devbox": {
  "url": "https://<адрес Devbox>/mcp",
  "headers": { "Authorization": "Bearer <личный токен>" }
}
```

В `.cursor/mcp.json` проекта токен не записывайте: этот файл хранится в Git.

## 8. Навыки AI-агента (skills)

Навыки — инструкции для Cursor Agent: команды Platform Tools, MCP, работа с метаданными 1С.

### 8.1. Навыки Platform Tools (команды и MCP)

В репозитории шаблона их нет: 12 навыков `1c-platform-tools*` ставит расширение **1C: Platform Tools**. Они нужны, только если вы пользуетесь этим расширением.

На новой машине или после обновления расширения:

1. **Инструменты 1С → Навыки → Добавить навыки расширения (команды и MCP)**  
   или **Ctrl+Shift+P → `1C: Навыки: Добавить навыки расширения`**
2. Выберите каталог `.cursor/skills` в корне проекта.

Команда копирует шаблоны из расширения **1C: Platform Tools**; существующие файлы не затираются.

| Навык | Назначение |
|-------|------------|
| `1c-platform-tools` | Обзор команд расширения |
| `1c-platform-tools-mcp` | Вызов MCP-инструментов Platform Tools |
| `1c-platform-tools-configuration` | Выгрузка/загрузка конфигурации |
| `1c-platform-tools-dependencies` | packagedef, opm, структура проекта |
| `1c-platform-tools-infobase` | Операции с ИБ |
| `1c-platform-tools-run` | Запуск Предприятия / Конфигуратора |
| `1c-platform-tools-test` | Vanessa, xUnit, YAxUnit |
| `1c-platform-tools-extensions` | Расширения (cfe) |
| `1c-platform-tools-external` | EPF/ERF |
| `1c-platform-tools-support` | Поддержка конфигурации |
| `1c-platform-tools-setversion` | Смена версии платформы |
| `1c-platform-tools-config` | Настройки расширения |

### 8.2. Навыки разработки 1С (cc-1c-skills)

Опционально — XML, формы, роли, СКД, метаданные:

**Инструменты 1С → Навыки → Добавить навыки разработки 1С (cc-1c-skills)**

В этом проекте уже установлены расширенные навыки (`1c-metadata-manage`, `mcp-1c-tools` и др.) в `.cursor/skills/`.

### 8.3. Проверка

```bash
ls .cursor/skills/1c-platform-tools*/SKILL.md | wc -l
```

Если навыки расширения установлены, ожидается **12** файлов `SKILL.md` с префиксом `1c-platform-tools`.

После добавления навыков перезагрузка окна не обязательна — агент подхватывает их при следующем запросе.

## 9. Git и GitHub

Создайте приватный репозиторий у вашего Git-провайдера и свяжите с локальным каталогом:

```bash
git init
git remote add origin https://github.com/{ORG}/{PROJECT_SLUG}.git
```

Локально настроить автора (один раз):

```bash
git config --global user.name "ваше_имя"
git config --global user.email "ваш_email@example.com"
```

Секреты не попадают в git: `.dev.env`, `env.local.json`, `memory.md`, `oscript_modules/`.

## 10. Первая выгрузка конфигурации

1. Убедитесь, что структура создана (шаг 2) и зависимости установлены (шаг 5).
2. В панели **Инструменты 1С → Конфигурация** выберите **Выгрузить в src/cf**.
3. Дождитесь завершения в терминале.

Альтернатива — слэш-команда `/loadfrom1cbase full` или MCP-инструмент
`configuration_dumpToSrc`.

## 11. Проверочный чеклист

| Проверка | Команда / действие | Ожидание |
|----------|-------------------|----------|
| Структура | `ls -d src/cf features tests` | каталоги есть |
| OneScript | `oscript -version` | `2.0.x` |
| OPM | `opm --version` | `1.x.x` |
| vrunner | `xvfb-run -a oscript_modules/bin/vrunner version` | `2.6.1` |
| Платформа | `ls "{PLATFORM_PATH}/1cv8" "{PLATFORM_PATH}/ibcmd"` | файлы есть |
| MCP IPC | Reload Window, Settings → MCP | `mcp-1c-platform-tools` connected |
| Devbox MCP | Settings → MCP; попросить агента показать список баз | `devbox` connected, список получен (токен — [раздел 7.2](#72-devbox-mcp-личный-токен)) |
| 1c-rules | `ls .ai-rules.json memory.md` | файлы есть |
| Rules и skills | `ls .cursor/rules/*.mdc .cursor/skills/*/SKILL.md` | список не пуст |
| Skills PT | `ls .cursor/skills/1c-platform-tools*/SKILL.md` | 12 файлов, если установлены навыки расширения |
| Выгрузка | «Выгрузить в src/cf» | каталог `src/cf/` заполнен |

## 12. Типичные проблемы

### «OneScript не найден. Установить через OVM?»

OneScript установлен, но не в PATH. См. [раздел 3.2](#32-path--частая-проблема), затем перезапустите Cursor.

### «Установить зависимости» не запускается

Сначала исправьте PATH и перезапустите IDE, затем `opm install -l`.

### Команда vrunner падает с ошибкой авторизации

Проверьте `env.local.json`: `--db-user` и `--db-pwd`.

### MCP `1c-data-mcp` не подключается

- **Веб-сервер, HTTP 401.** Нужна отдельная публикация без пароля, см. `deploy/mcp-publish/README.md`. Пока её нет, запрос с Basic (`IB_USER` / `IB_PASSWORD` из `.dev.env`) работает так же, как к автономному серверу: `tools/dev-standalone/Invoke-DataMcp.ps1`.
- **Автономный сервер, HTTP 503 без Authorization.** Это обычный анонимный ответ `ibsrv`, а не «сервер лежит». Повторите запрос с Basic (`IB_USER` / `IB_PASSWORD`). Если с Basic тоже 503, а корень публикации отвечает 200 — в `config.yml` не перечислен HTTP-сервис `APA_MCP` (`root: mcp`). Если соединение отклонено — сервер не запущен: `tools/dev-standalone/start.sh`. Не останавливайте `ibsrv` через `kill`: `stop.sh` снимает `lock.pid`.

### MCP `devbox`: «HTTP 404: Invalid OAuth error response … {"detail":"Not Found"}»

В `~/.cursor/mcp.json` нет личного токена либо он отозван, просрочен или вписан с ошибкой. Devbox отвечает 401, Cursor пробует вход через OAuth, которого у Devbox нет, и показывает 404. Адрес менять не нужно: получите токен и передайте его агенту, см. [раздел 7.2](#72-devbox-mcp-личный-токен).

### Расширение не видит проект

В корне должен быть `packagedef`. Откройте именно корень репозитория, а не подпапку.

## 13. Структура ключевых файлов

```text
{PROJECT_SLUG}/
├── packagedef              # Маркер проекта 1С + зависимости OPM
├── env.json                # Подключение к ИБ (без паролей)
├── env.local.json          # Локальные учётные данные (gitignore)
├── .dev.env                # Параметры для агентов и слэш-команд (gitignore)
├── tools/
│   ├── vrunner.init.json   # Настройки инициализации vrunner
│   ├── project-structure.json      # Манифест vanessa-bootstrap
│   └── init-project-structure.ps1  # Скрипт инициализации каталогов
├── .vscode/
│   ├── settings.json       # Platform Tools + PATH для терминала
│   └── launch.json         # Отладка 1С
├── .cursor/
│   ├── mcp.json            # MCP-серверы
│   └── skills/             # Навыки AI-агента (Platform Tools, MCP, 1С)
├── docs/                   # Документация проекта
├── src/cf/                 # Исходники конфигурации
├── features/               # Сценарные тесты Vanessa
├── tests/                  # Модульные тесты OneScript
├── deploy/                 # Публикация HTTP-сервисов на ИБ
├── oscript_modules/        # vanessa-runner и пакеты (gitignore)
└── …                       # examples, fixtures, lib, tasks, vendor — см. project-structure.md
```

Полное дерево vanessa-bootstrap: [project-structure.md](project-structure.md).

## Связанные материалы

- [README проекта](../README.md)
- [Структура каталогов проекта](project-structure.md)
- [OpenSpec](../openspec/README.md)
- [AGENTS.md](../AGENTS.md) — правила для AI-агента
- [deploy/mcp-publish/README.md](../deploy/mcp-publish/README.md) — публикация HTTP-сервиса MCP
