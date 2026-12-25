#!/usr/bin/env python3
"""Запасной вызов сервера проверки кода 1С в обход клиента MCP харнесса.

Зачем. Сервер проверки кода закрывает транспортную сессию MCP после 10–15 минут простоя, а клиент некоторых
харнессов открывает сессии при старте прогона и после ответа 404 новую не открывает: `check_1c_code` и
`review_1c_code` отвечают `session_expired` (или `Session not found`) до конца процесса, повтор через клиент
бесполезен. Скрипт открывает свежую сессию, делает один вызов по файлу модуля и закрывает её.

  tools/mcp-code-check.py check_1c_code  <модуль.bsl>
  tools/mcp-code-check.py review_1c_code <модуль.bsl> --out <task-dir>/logs/review-Модуль.md

Адрес сервера — по порядку: --url, переменная MCP_CODE_CHECK_URL, сервер проверки кода из конфигурации MCP проекта
(.cursor/mcp.json, .mcp.json; имя сервера — --server, по умолчанию первое с «code-check» в имени).
На сервер уходит только текст модуля (внешний сервис проверки): данные баз и секреты не передавать.

Коды возврата: 0 — ответ получен (замечания — в выводе); 1 — сервер вернул ошибку инструмента;
2 — ошибка запуска (нет файла, нет адреса); 3 — сервер недоступен или сессия не установилась и после повтора.
При коде, отличном от 0, проверка не выполнена: в отчёте — «не проверено» с текстом ошибки.
Правило — .cursor/rules/mcp-policy.mdc → C. Server answers → actions.
"""
import argparse
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

PROTOCOL = "2025-03-26"
TOOLS = ("check_1c_code", "review_1c_code")
CONFIGS = (".cursor/mcp.json", ".mcp.json")


class Unavailable(Exception):
    """Сервер недоступен или отвечает не по протоколу."""


class SessionLost(Exception):
    """Ответ 404: сессия закрыта сервером — нужна новая."""


def project_root():
    here = pathlib.Path.cwd()
    for folder in (here, *here.parents):
        if (folder / ".git").exists():
            return folder
    return here


def url_from_config(root, server):
    """Адрес и заголовки сервера из конфигурации MCP проекта; заголовки с подстановками окружения не берутся."""
    for rel in CONFIGS:
        path = root / rel
        if not path.is_file():
            continue
        try:
            servers = json.loads(path.read_text(encoding="utf-8-sig")).get("mcpServers", {})
        except (OSError, ValueError, AttributeError):
            continue
        for name, spec in servers.items():
            if not isinstance(spec, dict) or not spec.get("url"):
                continue
            if (server and name == server) or (not server and "code-check" in name.lower()):
                headers = {k: v for k, v in (spec.get("headers") or {}).items()
                           if isinstance(v, str) and "${" not in v}
                return spec["url"], headers, f"{rel}: {name}"
    return None, {}, ""


def parse_body(raw, content_type):
    """Тело ответа: JSON или кадры SSE («data: {…}»); возвращается последнее сообщение JSON-RPC с id."""
    text = raw.decode("utf-8", "replace")
    if "text/event-stream" not in content_type:
        return json.loads(text) if text.strip() else None
    message, data = None, []
    for line in text.splitlines() + [""]:
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif not line.strip() and data:
            try:
                item = json.loads("\n".join(data))
            except ValueError:
                item = None
            data = []
            if isinstance(item, dict) and ("result" in item or "error" in item):
                message = item
    return message


class Client:
    def __init__(self, url, headers, timeout):
        self.url, self.extra, self.timeout, self.session = url, headers, timeout, None

    def request(self, payload=None, method="POST"):
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **self.extra}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(self.url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as err:
            raw = err.read()
            if err.code == 404:
                raise SessionLost(raw.decode("utf-8", "replace")[:300]) from None
            raise Unavailable(f"HTTP {err.code}: {raw.decode('utf-8', 'replace')[:300]}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise Unavailable(f"{type(err).__name__}: {err}") from None

    def open(self):
        self.session = None
        _, headers, raw = self.request({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
            "protocolVersion": PROTOCOL, "capabilities": {},
            "clientInfo": {"name": "mcp-code-check", "version": "1"}}})
        self.session = headers.get("Mcp-Session-Id")
        answer = parse_body(raw, headers.get("Content-Type", ""))
        if not isinstance(answer, dict) or "result" not in answer:
            raise Unavailable(f"initialize: неожиданный ответ {raw.decode('utf-8', 'replace')[:300]}")
        self.request({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, tool, code):
        _, headers, raw = self.request({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": tool, "arguments": {"code": code}}})
        answer = parse_body(raw, headers.get("Content-Type", ""))
        if not isinstance(answer, dict):
            raise Unavailable(f"tools/call: неожиданный ответ {raw.decode('utf-8', 'replace')[:300]}")
        return answer

    def close(self):
        """Закрыть сессию; 404 — норма (сервер уже снял её), прочие отказы закрытия вердикт не меняют."""
        if not self.session:
            return
        try:
            self.request(method="DELETE")
        except (SessionLost, Unavailable):
            pass
        self.session = None


def answer_text(answer):
    """(текст, ошибка инструмента): полезная часть — result.content[*].text, внутри бывает JSON с полем answer."""
    if "error" in answer:
        return json.dumps(answer["error"], ensure_ascii=False), True
    result = answer.get("result") or {}
    parts = []
    for item in result.get("content") or []:
        text = item.get("text") if isinstance(item, dict) else None
        if not isinstance(text, str):
            continue
        try:
            inner = json.loads(text)
        except ValueError:
            inner = None
        parts.append(inner["answer"] if isinstance(inner, dict) and isinstance(inner.get("answer"), str) else text)
    return "\n".join(parts), bool(result.get("isError"))


def main():
    parser = argparse.ArgumentParser(description="Запасной вызов check_1c_code / review_1c_code свежей сессией MCP")
    parser.add_argument("tool", choices=TOOLS)
    parser.add_argument("module", help="файл модуля (.bsl)")
    parser.add_argument("--url", help="адрес сервера проверки кода (иначе MCP_CODE_CHECK_URL или конфигурация MCP проекта)")
    parser.add_argument("--server", help="имя сервера в конфигурации MCP (по умолчанию — с «code-check» в имени)")
    parser.add_argument("--timeout", type=int, default=900, help="предел ожидания ответа, с (по умолчанию 900)")
    parser.add_argument("--out", help="записать ответ в файл (и напечатать)")
    args = parser.parse_args()

    try:
        code = pathlib.Path(args.module).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as err:
        print(f"mcp-code-check: не прочитать модуль {args.module}: {err}", file=sys.stderr)
        return 2
    url, headers, source = args.url, {}, "--url"
    if not url and os.environ.get("MCP_CODE_CHECK_URL"):
        url, source = os.environ["MCP_CODE_CHECK_URL"], "MCP_CODE_CHECK_URL"
    if not url:
        url, headers, source = url_from_config(project_root(), args.server)
    if not url:
        print("mcp-code-check: адрес сервера проверки кода не найден: --url, MCP_CODE_CHECK_URL "
              f"или сервер в {', '.join(CONFIGS)}", file=sys.stderr)
        return 2
    print(f"mcp-code-check: {args.tool} {args.module} → {url} ({source}), свежая сессия", file=sys.stderr)

    client = Client(url, headers, args.timeout)
    answer = None
    try:
        # На любой 404 — один раз заново initialize и повтор вызова; второй отказ — сервер недоступен.
        for attempt in (1, 2):
            try:
                client.open()
                answer = client.call(args.tool, code)
                break
            except SessionLost as err:
                if attempt == 2:
                    raise Unavailable(f"сессия закрыта сервером и после повтора: {err}") from None
                print("mcp-code-check: сервер закрыл сессию (404) — открываю новую и повторяю один раз", file=sys.stderr)
    except Unavailable as err:
        print(f"mcp-code-check: не проверено — {err}", file=sys.stderr)
        return 3
    finally:
        client.close()

    text, failed = answer_text(answer)
    if args.out:
        pathlib.Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    if failed:
        print("mcp-code-check: не проверено — сервер вернул ошибку инструмента", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
