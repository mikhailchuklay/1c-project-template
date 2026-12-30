#!/usr/bin/env python3
"""Вызов сервера проверки кода 1С свежей сессией MCP: текст модуля, части по границам процедур, отчёт о покрытии.

Зачем. (1) Сервер проверки кода работает в своём контейнере и рабочую копию не видит: вызов `check_1c_code` /
`review_1c_code` с путём (`files`) из рабочей копии или worktree он отклоняет («находится вне каталогов,
объявленных в ONEC_AI_WORKSPACE_ROOTS»). Скрипт читает модуль сам и передаёт его текст (`code`). (2) Сервер
закрывает сессию MCP после 10–15 минут простоя, а клиент некоторых харнессов новую не открывает (`session_expired`,
`Session not found`): скрипт открывает свежую сессию и закрывает её. (3) Ответ — текст ИИ-проверяльщика: на большом
модуле он покрывает не весь код и может прийти пустым. Скрипт делит модуль на части по границам процедур,
по каждой части фиксирует «проверено / не проверено» и считает покрытие по строкам.

  tools/mcp-code-check.py check_1c_code  <модуль.bsl>
  tools/mcp-code-check.py review_1c_code <модуль.bsl> [<модуль.bsl> …] --out <task-dir>/logs/review.md \
      --summary <task-dir>/logs/review.json

Адрес сервера — по порядку: --url, переменная MCP_CODE_CHECK_URL, сервер проверки кода из конфигурации MCP проекта
(.cursor/mcp.json, .mcp.json; имя сервера — --server, по умолчанию первое с «code-check» в имени).
На сервер уходит только текст модуля (внешний сервис проверки): данные баз и секреты не передавать.

Части. Модуль длиннее --chunk-lines строк (по умолчанию 600; 0 — не делить) режется только после
`КонецПроцедуры` / `КонецФункции`; метод длиннее предела уходит одной частью. Каждая часть — отдельный вызов;
вместе они — один проход валидатора по модулю. Часть многочастного модуля начинается строкой-комментарием
с номерами строк, поэтому номер строки модуля = номер строки в ответе по части + сдвиг (он напечатан в заголовке).

Часть «не проверена», если ответа нет: пустой ответ, оборванный ответ (незакрытый блок кода), ошибка инструмента
или отказ сервера в тексте ответа («Ошибка: …»), текст передан серверу не полностью (поле `truncation`),
сервер недоступен. После двух отказов связи подряд оставшиеся части не запрашиваются.

Вывод: stdout — ответы (и строка «НЕ ПРОВЕРЕНО» по каждой части без ответа); stderr — ход и итог по строкам;
--out — ответы и итог по строкам одним файлом; --summary — сводка JSON (вызовы, без ответа, покрытие по файлам).

Коды возврата:
  0 — проверено полностью, замечаний нет (каждый ответ короткий и прямо говорит, что замечаний нет);
  4 — проверено полностью, в ответах есть утверждения проверяльщика: это подсказки, каждое сверяется с кодом;
  1 — не проверено или проверено не полностью: по части строк ответа нет (диапазоны — в итоге и в сводке);
  2 — ошибка запуска (нет файла, нет адреса, пустой модуль);
  3 — сервер недоступен: ни одного ответа.
Коды 1, 2, 3 — «не проверено» с причиной, а не «чисто». Ответ проверяльщика не детерминирован: «замечаний нет»
и «есть утверждения» различаются по тексту ответа, и сомнение всегда решается в сторону «есть утверждения».
Правила — .cursor/rules/mcp-policy.mdc → B.3 и C. Server answers → actions; verification-gates.mdc → Evidence classes.
"""
import argparse
import argparse
import hashlib
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

PROTOCOL = "2025-03-26"
TOOLS = ("check_1c_code", "review_1c_code")
CONFIGS = (".cursor/mcp.json", ".mcp.json")
SCHEMA = "mcp-code-check/1"
CHUNK_LINES = 600
EXIT_CLEAN, EXIT_INCOMPLETE, EXIT_LAUNCH, EXIT_UNAVAILABLE, EXIT_FINDINGS = 0, 1, 2, 3, 4
RESULT_BY_EXIT = {EXIT_CLEAN: "clean", EXIT_INCOMPLETE: "incomplete", EXIT_LAUNCH: "launch_error",
                  EXIT_UNAVAILABLE: "unavailable", EXIT_FINDINGS: "findings"}
REASONS = {
    "empty_answer": "пустой ответ",
    "answer_cut": "ответ оборван (незакрытый блок кода)",
    "tool_error": "ошибка инструмента или отказ сервера",
    "truncated_input": "текст передан серверу не полностью",
    "unavailable": "сервер недоступен",
    "not_requested": "не запрашивалось: сервер не отвечал два раза подряд",
}
METHOD_END = re.compile(r"^\s*(КонецПроцедуры|КонецФункции|EndProcedure|EndFunction)\b", re.IGNORECASE)
SERVER_REFUSAL = re.compile(r"^\s*Ошибка(:| сети| API| авторизации)")
NO_FINDINGS = re.compile(r"(замечаний|ошибок|проблем|нарушений)\s+(нет|не\s+(обнаружено|найдено|выявлено))"
                         r"|нет\s+(замечаний|ошибок|проблем|нарушений)", re.IGNORECASE)
CLEAN_MAX_CHARS = 400


class Unavailable(Exception):
    """Сервер недоступен или отвечает не по протоколу."""


class SessionLost(Exception):
    """Ответ 404: сессия закрыта сервером — нужна новая."""


def project_root():
    """Ближайшая папка с конфигурацией MCP или .git: проект может лежать во вложенной папке репозитория."""
    here = pathlib.Path.cwd()
    for folder in (here, *here.parents):
        if (folder / ".git").exists() or any((folder / rel).is_file() for rel in CONFIGS):
            return folder
    return here


def url_from_config(root, server, hint="code-check"):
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
            if (server and name == server) or (not server and hint in name.lower()):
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

    def call(self, tool, arguments):
        _, headers, raw = self.request({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": tool, "arguments": arguments}})
        try:
            answer = parse_body(raw, headers.get("Content-Type", ""))
        except ValueError:
            answer = None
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
    """(текст, ошибка инструмента, служебные поля): полезная часть — result.content[*].text, внутри бывает JSON
    с полем answer и служебными полями сервера — truncation (передан ли текст целиком), fallback_reason, error."""
    meta = {"truncation": [], "fallback_reason": None}
    if "error" in answer:
        return json.dumps(answer["error"], ensure_ascii=False), True, meta
    result = answer.get("result") or {}
    parts, failed = [], bool(result.get("isError"))
    for item in result.get("content") or []:
        text = item.get("text") if isinstance(item, dict) else None
        if not isinstance(text, str):
            continue
        try:
            inner = json.loads(text)
        except ValueError:
            inner = None
        if isinstance(inner, dict) and isinstance(inner.get("answer"), str):
            parts.append(inner["answer"])
            if isinstance(inner.get("truncation"), list):
                meta["truncation"] += [t for t in inner["truncation"] if isinstance(t, dict)]
            if inner.get("fallback_reason"):
                meta["fallback_reason"] = inner["fallback_reason"]
            if inner.get("error"):
                failed = True
                parts.append(inner["error"] if isinstance(inner["error"], str)
                             else json.dumps(inner["error"], ensure_ascii=False))
        else:
            parts.append(text)
    return "\n".join(parts), failed, meta


def split_module(lines, limit):
    """Диапазоны строк (с 1, включительно), покрывающие модуль целиком. Резать можно только сразу после конца
    метода; часть не длиннее limit строк, кроме случая, когда один метод (или код без методов) длиннее предела."""
    total = len(lines)
    if limit <= 0 or total <= limit:
        return [(1, total)]
    cuts = [i + 1 for i, line in enumerate(lines) if METHOD_END.match(line) and i + 1 < total]
    parts, start = [], 1
    while total - start + 1 > limit:
        fitting = [c for c in cuts if start <= c <= start + limit - 1]
        following = [c for c in cuts if c > start + limit - 1]
        if fitting:
            cut = fitting[-1]
        elif following:
            cut = following[0]
        else:
            break
        parts.append((start, cut))
        start = cut + 1
    parts.append((start, total))
    return parts


def judge(text, failed, meta):
    """(проверено, причина, вердикт). Проверено — только непустой целый ответ на целиком переданный текст."""
    if failed or SERVER_REFUSAL.match(text):
        return False, "tool_error", None
    if not text.strip():
        return False, "empty_answer", None
    for item in meta["truncation"]:
        if item.get("truncated") or (isinstance(item.get("original_length"), int)
                                     and isinstance(item.get("transmitted_length"), int)
                                     and item["transmitted_length"] < item["original_length"]):
            return False, "truncated_input", None
    if text.count("```") % 2:
        return False, "answer_cut", None
    clean = len(text.strip()) <= CLEAN_MAX_CHARS and "```" not in text and bool(NO_FINDINGS.search(text))
    return True, None, "clean" if clean else "findings"


def ranges_text(ranges):
    return ", ".join(f"{a}–{b}" for a, b in ranges) or "—"


def merge_ranges(ranges):
    merged = []
    for a, b in sorted(ranges):
        if merged and a <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def call_part(client, tool, arguments, log):
    """Один вызов инструмента; на 404 — один раз заново initialize и повтор. Возвращает (ответ | None, ошибка, повторов)."""
    reopened = 0
    try:
        for attempt in (1, 2):
            try:
                if not client.session:
                    client.open()
                return client.call(tool, arguments), None, reopened
            except SessionLost as err:
                client.session = None
                if attempt == 2:
                    raise Unavailable(f"сессия закрыта сервером и после повтора: {err}") from None
                reopened += 1
                log("сервер закрыл сессию (404) — открываю новую и повторяю один раз")
    except Unavailable as err:
        return None, str(err), reopened
    return None, "нет ответа", reopened


def check_module(client, tool, path, text, limit, log, state):
    """Проверить модуль по частям. state — счётчики вызовов и отказов подряд на весь запуск."""
    lines = re.split(r"\r\n|\r|\n", text)
    if lines and not lines[-1]:
        lines.pop()
    total = len(lines)
    ranges = split_module(lines, limit)
    name = pathlib.Path(path).name
    parts, blocks = [], []
    for index, (first, last) in enumerate(ranges, 1):
        part = {"lines": [first, last], "status": "not_checked", "reason": None, "verdict": None,
                "answer_chars": 0, "line_shift": 0, "oversized": bool(limit > 0 and last - first + 1 > limit)}
        body = text  # одна часть — текст файла как есть
        if len(ranges) > 1:
            body = "\n".join(lines[first - 1:last]) + "\n"
            # Строка-заголовок: проверяльщик видит, что это фрагмент, и не считает вызовы соседних методов ошибкой.
            body = (f"// Фрагмент модуля {name}: строки {first}–{last} из {total}, часть {index} из {len(ranges)}; "
                    "остальные методы модуля есть и проверяются отдельно.\n") + body
            part["line_shift"] = first - 2
        answer_body = ""
        if state["failures_in_row"] >= 2:
            part["reason"] = "not_requested"
        else:
            log(f"{tool} {path}: строки {first}–{last} из {total} (часть {index} из {len(ranges)})")
            started = time.monotonic()
            answer, error, reopened = call_part(client, tool, {"code": body}, log)
            part["seconds"] = round(time.monotonic() - started, 1)
            state["calls"] += 1
            state["reopened"] += reopened
            if answer is None:
                part["reason"], part["detail"] = "unavailable", error
            else:
                answer_body, failed, meta = answer_text(answer)
                checked, reason, verdict = judge(answer_body, failed, meta)
                part.update(status="checked" if checked else "not_checked", reason=reason, verdict=verdict,
                            answer_chars=len(answer_body.strip()))
                if meta["truncation"]:
                    part["truncation"] = meta["truncation"]
                if meta["fallback_reason"]:
                    part["fallback_reason"] = meta["fallback_reason"]
            if part["status"] == "checked":
                state["answered"] += 1
            else:
                state["no_answer"] += 1
            # Подряд считаются только отказы связи: пустой ответ на одну часть не отменяет остальные.
            state["failures_in_row"] = state["failures_in_row"] + 1 if answer is None else 0
        heading = ""
        if len(ranges) > 1 or state["many_modules"]:
            shift = ""
            if part["line_shift"]:
                sign = "+" if part["line_shift"] > 0 else "−"
                shift = f"; номер строки модуля = номер строки в ответе {sign} {abs(part['line_shift'])}"
            heading = f"===== {path}: строки {first}–{last} (часть {index} из {len(ranges)}{shift}) =====\n\n"
        mark = ""
        if part["status"] != "checked":
            detail = f" ({part['detail']})" if part.get("detail") else ""
            mark = f"НЕ ПРОВЕРЕНО: {path} строки {first}–{last} — {REASONS[part['reason']]}{detail}\n"
        blocks.append(heading + (answer_body.rstrip() + "\n" if answer_body.strip() else "") + mark)
        parts.append(part)
    checked = merge_ranges([tuple(p["lines"]) for p in parts if p["status"] == "checked"])
    unchecked = merge_ranges([tuple(p["lines"]) for p in parts if p["status"] != "checked"])
    lines_checked = sum(b - a + 1 for a, b in checked)
    if unchecked:
        result = "incomplete"
    elif any(p["verdict"] == "findings" for p in parts):
        result = "findings"
    else:
        result = "clean"
    return {"path": str(path), "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "lines": total,
            "lines_checked": lines_checked, "coverage": round(lines_checked / total, 4), "result": result,
            "checked_ranges": [list(r) for r in checked], "unchecked_ranges": [list(r) for r in unchecked],
            "parts": parts}, "\n".join(blocks)


def coverage_report(tool, files, exit_code):
    """Итог по строкам: что проверено, что нет и почему."""
    verdicts = {EXIT_CLEAN: "ПРОВЕРЕНО ПОЛНОСТЬЮ, замечаний нет",
                EXIT_FINDINGS: "ПРОВЕРЕНО ПОЛНОСТЬЮ, есть утверждения проверяльщика — подсказки, сверить каждое с кодом",
                EXIT_INCOMPLETE: "НЕ ПРОВЕРЕНО ПОЛНОСТЬЮ — по перечисленным строкам ответа нет",
                EXIT_UNAVAILABLE: "НЕ ПРОВЕРЕНО — сервер недоступен, ответов нет"}
    out = [f"mcp-code-check: итог {tool}"]
    for item in files:
        percent = f"{item['coverage'] * 100:.1f}".replace(".", ",")
        out.append(f"  {item['path']}: строк {item['lines']}, частей {len(item['parts'])}, "
                   f"проверено строк {item['lines_checked']} ({percent} %)")
        if item["checked_ranges"]:
            out.append(f"    строки {ranges_text(item['checked_ranges'])} — проверены")
        for part in item["parts"]:
            if part["status"] != "checked":
                out.append(f"    строки {part['lines'][0]}–{part['lines'][1]} — НЕ ПРОВЕРЕНЫ: {REASONS[part['reason']]}")
            elif part.get("oversized"):
                out.append(f"    строки {part['lines'][0]}–{part['lines'][1]} — часть длиннее предела: "
                           "один метод, границы для разреза нет")
    out.append(f"  итог: {verdicts[exit_code]} (код возврата {exit_code})")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(
        description="check_1c_code / review_1c_code свежей сессией MCP: текст модуля, части, отчёт о покрытии")
    parser.add_argument("tool", choices=TOOLS)
    parser.add_argument("modules", nargs="+", metavar="module", help="файл модуля (.bsl); можно несколько")
    parser.add_argument("--url", help="адрес сервера проверки кода (иначе MCP_CODE_CHECK_URL или конфигурация MCP проекта)")
    parser.add_argument("--server", help="имя сервера в конфигурации MCP (по умолчанию — с «code-check» в имени)")
    parser.add_argument("--timeout", type=int, default=900, help="предел ожидания ответа на один вызов, с (по умолчанию 900)")
    parser.add_argument("--chunk-lines", type=int, default=CHUNK_LINES,
                        help=f"предел строк в одной части (по умолчанию {CHUNK_LINES}; 0 — не делить)")
    parser.add_argument("--out", help="записать ответы и итог по строкам в файл")
    parser.add_argument("--summary", help="записать сводку JSON (вызовы, без ответа, покрытие по файлам) в файл")
    args = parser.parse_args()

    def log(message):
        print(f"mcp-code-check: {message}", file=sys.stderr)

    def write_summary(exit_code, files, state, source=""):
        if not args.summary:
            return
        summary = {"schema": SCHEMA, "tool": args.tool, "server": source, "chunk_lines": args.chunk_lines,
                   "exit_code": exit_code, "result": RESULT_BY_EXIT[exit_code],
                   "calls": {"total": state["calls"], "answered": state["answered"], "no_answer": state["no_answer"],
                             "not_requested": sum(1 for f in files for p in f["parts"] if p["reason"] == "not_requested"),
                             "session_reopened": state["reopened"]},
                   "lines": {"total": sum(f["lines"] for f in files),
                             "checked": sum(f["lines_checked"] for f in files)},
                   "files": files}
        pathlib.Path(args.summary).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    state = {"calls": 0, "answered": 0, "no_answer": 0, "reopened": 0, "failures_in_row": 0,
             "many_modules": len(args.modules) > 1}
    texts = []
    for module in args.modules:
        try:
            text = pathlib.Path(module).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as err:
            log(f"не прочитать модуль {module}: {err}")
            write_summary(EXIT_LAUNCH, [], state)
            return EXIT_LAUNCH
        if not text.strip():
            log(f"модуль {module} пуст — проверять нечего")
            write_summary(EXIT_LAUNCH, [], state)
            return EXIT_LAUNCH
        texts.append((module, text))
    url, headers, source = args.url, {}, "--url"
    if not url and os.environ.get("MCP_CODE_CHECK_URL"):
        url, source = os.environ["MCP_CODE_CHECK_URL"], "MCP_CODE_CHECK_URL"
    if not url:
        url, headers, source = url_from_config(project_root(), args.server)
    if not url:
        log(f"адрес сервера проверки кода не найден: --url, MCP_CODE_CHECK_URL или сервер в {', '.join(CONFIGS)}")
        write_summary(EXIT_LAUNCH, [], state)
        return EXIT_LAUNCH
    log(f"{args.tool} → {url} ({source}), свежая сессия, модулей: {len(texts)}")

    client = Client(url, headers, args.timeout)
    files, blocks = [], []
    try:
        for module, text in texts:
            item, block = check_module(client, args.tool, module, text, args.chunk_lines, log, state)
            files.append(item)
            blocks.append(block)
    finally:
        client.close()

    if state["answered"] == 0 and all(p["reason"] in ("unavailable", "not_requested")
                                      for f in files for p in f["parts"]):
        exit_code = EXIT_UNAVAILABLE
    elif any(f["result"] == "incomplete" for f in files):
        exit_code = EXIT_INCOMPLETE
    elif any(f["result"] == "findings" for f in files):
        exit_code = EXIT_FINDINGS
    else:
        exit_code = EXIT_CLEAN

    answers = "\n".join(blocks).rstrip("\n")
    report = coverage_report(args.tool, files, exit_code)
    if answers:
        print(answers)
    print(report, file=sys.stderr)
    if exit_code in (EXIT_INCOMPLETE, EXIT_UNAVAILABLE):
        log("не проверено — в отчёт идут диапазоны строк и причина, а не «чисто»")
    if args.out:
        pathlib.Path(args.out).write_text((answers + "\n\n---\n\n" if answers else "") + report + "\n", encoding="utf-8")
    write_summary(exit_code, files, state, source)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
