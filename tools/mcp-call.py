#!/usr/bin/env python3
"""Один вызов читающего инструмента MCP свежей сессией: синтаксис, справка и стандарты, БСП, шаблоны.

Зачем. Серверы закрывают сессию MCP после простоя (syntax и docs — 30 минут), а клиент Cursor CLI новую не открывает:
до конца процесса каждый вызов отвечает `Session not found`. Скрипт открывает свою сессию, делает один вызов и
закрывает её. Для `check_1c_code` / `review_1c_code` — `tools/mcp-code-check.py`: там части и отчёт о покрытии.

  tools/mcp-call.py syntaxcheck --file <модуль.bsl> [--arg min_severity=Error] [--out <task-dir>/logs/syntax.txt]
  tools/mcp-call.py docinfo   --arg name=Массив.Найти
  tools/mcp-call.py standards --arg name=locks-and-transactions
  tools/mcp-call.py docsearch --arg "query=записать файл на сервере" --args-json '{"top_k": 5}'
  tools/mcp-call.py ssl_search --arg query=ЗначениеРеквизитаОбъекта

Инструменты — только из списка TOOLS (чтение и проверка). Запись, удаление заметок и перезагрузка плагинов
(`remember`, `forget`, `add_template`, `plugin_reload`) через скрипт не вызываются.
Адрес: --url или сервер из конфигурации MCP проекта (.cursor/mcp.json, .mcp.json; имя — --server, по умолчанию
первое с подходящей частью имени). На сервер уходят только аргументы вызова и текст --file: секреты не передавать.

Вывод: stdout и --out — текст ответа сервера как есть; stderr — ход и причина отказа.

Коды возврата:
  0 — ответ получен. Это НЕ «замечаний нет»: отчёт `syntaxcheck` надо прочитать;
  1 — сервер ответил ошибкой инструмента или пустым ответом;
  2 — ошибка запуска (инструмент не из списка, нет файла, нет адреса, неверный аргумент);
  3 — сервер недоступен, ответа нет.
Коды 1, 2, 3 — «не проверено» с причиной.
"""
import argparse
import importlib.util
import json
import pathlib
import sys

# Инструмент → часть имени его сервера в конфигурации MCP.
TOOLS = {
    "syntaxcheck": "syntax",
    "docsearch": "docs",
    "docinfo": "docs",
    "standards": "docs",
    "formatspec": "docs",
    "ssl_search": "ssl",
    "templatesearch": "templates",
    "get_template": "templates",
    "recall": "templates",
}
EXIT_OK, EXIT_TOOL_ERROR, EXIT_LAUNCH, EXIT_UNAVAILABLE = 0, 1, 2, 3


def load_client_module():
    """Клиент MCP — из соседнего mcp-code-check.py (в имени дефис, обычный import не годится)."""
    path = pathlib.Path(__file__).resolve().with_name("mcp-code-check.py")
    spec = importlib.util.spec_from_file_location("mcp_code_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def log(message):
    print(f"mcp-call: {message}", file=sys.stderr)


def build_arguments(args):
    """Аргументы вызова; ValueError — с текстом для пользователя."""
    arguments = {}
    if args.args_json:
        try:
            arguments = json.loads(args.args_json)
        except ValueError as err:
            raise ValueError(f"--args-json — не JSON: {err}") from None
        if not isinstance(arguments, dict):
            raise ValueError("--args-json — нужен объект JSON")
    for pair in args.arg:
        name, sep, value = pair.partition("=")
        if not sep or not name:
            raise ValueError(f"--arg {pair!r} — нужно имя=значение")
        arguments[name] = value
    if args.file:
        if args.tool != "syntaxcheck":
            raise ValueError("--file — только для syntaxcheck")
        path = pathlib.Path(args.file)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as err:
            raise ValueError(f"не прочитать {path}: {err}") from None
        if not text.strip():
            raise ValueError(f"файл {path} пуст — проверять нечего")
        arguments["code"] = text
        if path.suffix.lower() == ".bsl":
            arguments.setdefault("file_name", path.name)
    if args.tool == "syntaxcheck" and not arguments.get("code"):
        raise ValueError("syntaxcheck — нужен --file <модуль.bsl>")
    return arguments


def result_text(answer):
    """(текст ответа, ошибка ли это): result.content[*].text, без него — structuredContent."""
    if "error" in answer:
        return json.dumps(answer["error"], ensure_ascii=False), True
    result = answer.get("result") or {}
    text = "\n".join(item["text"] for item in result.get("content") or []
                     if isinstance(item, dict) and isinstance(item.get("text"), str))
    if not text.strip() and result.get("structuredContent"):
        text = json.dumps(result["structuredContent"], ensure_ascii=False, indent=2)
    return text, bool(result.get("isError"))


def main():
    parser = argparse.ArgumentParser(description="Один вызов читающего инструмента MCP свежей сессией")
    parser.add_argument("tool", choices=sorted(TOOLS))
    parser.add_argument("--file", help="модуль .bsl для syntaxcheck: текст уходит аргументом code")
    parser.add_argument("--arg", action="append", default=[], metavar="ИМЯ=ЗНАЧЕНИЕ", help="строковый аргумент; можно несколько")
    parser.add_argument("--args-json", help="аргументы объектом JSON — для чисел и логических значений")
    parser.add_argument("--url", help="адрес сервера (иначе конфигурация MCP проекта)")
    parser.add_argument("--server", help="имя сервера в конфигурации MCP")
    parser.add_argument("--timeout", type=int, default=120, help="предел ожидания ответа, с (по умолчанию 120)")
    parser.add_argument("--out", help="записать ответ в файл")
    args = parser.parse_args()

    try:
        arguments = build_arguments(args)
    except ValueError as err:
        log(str(err))
        return EXIT_LAUNCH

    mcp = load_client_module()
    url, headers, source = args.url, {}, "--url"
    if not url:
        url, headers, source = mcp.url_from_config(mcp.project_root(), args.server, TOOLS[args.tool])
    if not url:
        log(f"адрес сервера для {args.tool} не найден: --url или сервер в {', '.join(mcp.CONFIGS)}")
        return EXIT_LAUNCH
    log(f"{args.tool} → {url} ({source}), свежая сессия")

    client = mcp.Client(url, headers, args.timeout)
    try:
        answer, error, _ = mcp.call_part(client, args.tool, arguments, log)
    finally:
        client.close()
    if answer is None:
        log(f"не проверено, сервер недоступен: {error}")
        return EXIT_UNAVAILABLE

    text, failed = result_text(answer)
    if args.out:
        pathlib.Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    if failed or not text.strip():
        log("не проверено: " + ("ошибка инструмента" if failed else "пустой ответ"))
        return EXIT_TOOL_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
