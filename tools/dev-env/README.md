# Профиль рабочего места

В git лежат **исходные** настройки IDE в корне (`.vscode/settings.json`, `.vscode/launch.json`, `.cursor/mcp.json`). Профиль [`linux/`](linux/) подставляет в них пути рабочего места (Cursor Remote, ibsrv, ibcmd). Windows не поддерживается.

## Применение

После `git clone` / `git pull`:

```bash
bash tools/dev-env/linux/apply.sh
```

Скрипт:

1. Копирует профиль в `.vscode/settings.json`, `.vscode/launch.json`, `.cursor/mcp.json`.
2. Создаёт `env.local.json` из `env.local.example.json`, если файла ещё нет (`env.local.json` в `.gitignore`).
3. Ставит `git update-index --skip-worktree` на три IDE-файла — `git pull` не затронет вашу локальную копию.

Снять защиту (принять версию из git):

```bash
git update-index --no-skip-worktree .vscode/settings.json .vscode/launch.json .cursor/mcp.json
```

## QA MCP (`1c-qa`)

Сервер QA MCP есть только в рабочем месте `dev-<логин>` на dev-workplaces: парный контейнер `qa-<логин>` в приватной сети пары, адрес `http://qa:8020/mcp`. Профиль `linux/cursor-mcp.json` подключает его включённым; в исходном `.cursor/mcp.json` блок `1c-qa` выключен — публичного стенда на mcp.1commerce.ru нет с 08.11.2026. Без доступного сервера `TOOL_QA=auto` равносилен `off`, UI-проверки идут веб-клиентом.

## Что остаётся локальным (не в git)

- `.dev.env` — параметры ИБ, платформы, публикации
- `env.local.json` — vrunner-профиль `local`
- `memory.md`
