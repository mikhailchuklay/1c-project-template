#!/usr/bin/env python3
"""Проверка tools/mcp-code-check.py на поддельном сервере MCP (Streamable HTTP, ответы как у сервера проверки кода).

Сеть и настоящий сервер не нужны: сервер поднимается на 127.0.0.1 в том же процессе.
"""
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "mcp-code-check.py"
EXPIRED = {"error": "session_expired", "reason": "expired_idle", "detail": "Транспортная сессия закрыта"}


class FakeMcp(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", content_type="application/json", session=None):
        self.send_response(status)
        if body:
            self.send_header("Content-Type", content_type)
        if session:
            self.send_header("mcp-session-id", session)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def sse(self, message, session=None):
        body = f"event: message\ndata: {json.dumps(message, ensure_ascii=False)}\n\n".encode("utf-8")
        self.reply(200, body, "text/event-stream", session)

    def do_POST(self):
        state = self.server.state
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        session = self.headers.get("Mcp-Session-Id")
        state["log"].append((payload.get("method"), session))
        if payload["method"] == "initialize":
            if session:
                return self.reply(400, b'{"error":"initialize with session"}')
            state["count"] += 1
            return self.sse({"jsonrpc": "2.0", "id": payload["id"], "result": {"protocolVersion": "2025-03-26"}},
                            session=f"s{state['count']}")
        if session not in {f"s{n}" for n in range(1, state["count"] + 1)} - state["closed"]:
            return self.reply(404, json.dumps(EXPIRED, ensure_ascii=False).encode("utf-8"))
        if payload["method"] == "notifications/initialized":
            return self.reply(202)
        if state["expire_calls"] > 0:
            state["expire_calls"] -= 1
            state["closed"].add(session)
            return self.reply(404, json.dumps(EXPIRED, ensure_ascii=False).encode("utf-8"))
        args = payload["params"]["arguments"]
        state["code"] = args["code"]
        state["codes"].append(args["code"])
        if state["http_500"] > 0:
            state["http_500"] -= 1
            return self.reply(500, b'{"error":"upstream"}')
        if state["answers"]:
            # Очередь ответов: словарь — поля ответа сервера (answer, truncation, error), строка — текст как есть.
            item = state["answers"].pop(0)
            if item is not None:
                text = item if isinstance(item, str) else json.dumps(
                    {"truncation": [], "sources": [], "fallback_reason": None, "error": None, **item}, ensure_ascii=False)
                return self.sse({"jsonrpc": "2.0", "id": payload["id"],
                                 "result": {"content": [{"type": "text", "text": text}]}})
        if state["tool_error"]:
            return self.sse({"jsonrpc": "2.0", "id": payload["id"],
                             "result": {"isError": True, "content": [{"type": "text", "text": "внутренняя ошибка"}]}})
        inner = json.dumps({"answer": f"Замечаний нет ({payload['params']['name']})"}, ensure_ascii=False)
        self.sse({"jsonrpc": "2.0", "id": payload["id"], "result": {"content": [{"type": "text", "text": inner}]}})

    def do_DELETE(self):
        state = self.server.state
        session = self.headers.get("Mcp-Session-Id")
        state["log"].append(("DELETE", session))
        state["closed"].add(session)
        self.reply(200)


class CodeCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.module = self.dir / "Module.bsl"
        self.module.write_text("Процедура Тест()\nКонецПроцедуры\n", encoding="utf-8")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeMcp)
        self.server.state = {"count": 0, "closed": set(), "expire_calls": 0, "tool_error": False, "log": [],
                             "code": None, "codes": [], "answers": [], "http_500": 0}
        self.state = self.server.state
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/mcp"

    def run_script(self, *args, cwd=None, env=None):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], cwd=cwd or self.dir, env=env,
                              capture_output=True, text=True, encoding="utf-8", check=False, timeout=60)

    def test_fresh_session_call_and_close(self):
        res = self.run_script("check_1c_code", str(self.module), "--url", self.url)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "Замечаний нет (check_1c_code)")
        self.assertEqual(self.state["code"], self.module.read_text(encoding="utf-8"))
        self.assertEqual(self.state["log"], [("initialize", None), ("notifications/initialized", "s1"),
                                             ("tools/call", "s1"), ("DELETE", "s1")])

    def test_expired_session_reopens_once(self):
        self.state["expire_calls"] = 1
        out = self.dir / "review.md"
        res = self.run_script("review_1c_code", str(self.module), "--url", self.url, "--out", str(out))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("открываю новую", res.stderr)
        report = out.read_text(encoding="utf-8")
        self.assertTrue(report.startswith("Замечаний нет (review_1c_code)\n"), report)
        self.assertIn("строки 1–2 — проверены", report)
        self.assertIn("код возврата 0", report)
        self.assertEqual([m for m, _ in self.state["log"]].count("initialize"), 2)
        self.assertEqual(self.state["log"][-2:], [("tools/call", "s2"), ("DELETE", "s2")])

    def test_expired_twice_is_not_checked(self):
        self.state["expire_calls"] = 2
        res = self.run_script("check_1c_code", str(self.module), "--url", self.url)
        self.assertEqual(res.returncode, 3)
        self.assertIn("не проверено", res.stderr)
        self.assertIn("НЕ ПРОВЕРЕНО", res.stdout)
        self.assertIn("строки 1–2", res.stdout)

    def test_tool_error(self):
        self.state["tool_error"] = True
        res = self.run_script("check_1c_code", str(self.module), "--url", self.url)
        self.assertEqual(res.returncode, 1)
        self.assertIn("внутренняя ошибка", res.stdout)
        self.assertIn("НЕ ПРОВЕРЕНО", res.stdout)

    def test_url_from_project_config(self):
        project = self.dir / "project"
        (project / ".cursor").mkdir(parents=True)
        (project / ".git").mkdir()
        (project / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": {
            "1c-ssl-mcp": {"url": "http://127.0.0.1:1/ssl"}, "1c-code-check-mcp": {"url": self.url}}}), encoding="utf-8")
        nested = project / "src"
        nested.mkdir()
        res = self.run_script("check_1c_code", str(self.module), cwd=nested)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(".cursor/mcp.json: 1c-code-check-mcp", res.stderr)

    def test_project_in_subfolder_of_repository(self):
        repo = self.dir / "repo"
        nested = repo / "handlers" / "src"
        nested.mkdir(parents=True)
        (repo / ".git").mkdir()
        (repo / "handlers" / ".cursor").mkdir()
        (repo / "handlers" / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": {
            "1c-code-check-mcp": {"url": self.url}}}), encoding="utf-8")
        for cwd in (repo / "handlers", nested):
            with self.subTest(cwd=cwd):
                res = self.run_script("check_1c_code", str(self.module), cwd=cwd)
                self.assertEqual(res.returncode, 0, res.stderr)

    def test_no_url_and_no_file(self):
        res = self.run_script("check_1c_code", str(self.module), env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(res.returncode, 2)
        self.assertIn("адрес сервера проверки кода не найден", res.stderr)
        res = self.run_script("check_1c_code", str(self.dir / "нет.bsl"), "--url", self.url)
        self.assertEqual(res.returncode, 2)
        empty = self.dir / "Empty.bsl"
        empty.write_text("\n", encoding="utf-8")
        res = self.run_script("check_1c_code", str(empty), "--url", self.url)
        self.assertEqual(res.returncode, 2)
        self.assertEqual(self.state["codes"], [])

    def test_server_down(self):
        res = self.run_script("check_1c_code", str(self.module), "--url", "http://127.0.0.1:1/mcp", "--timeout", "5")
        self.assertEqual(res.returncode, 3)
        self.assertIn("не проверено", res.stderr)

    # --- части, покрытие, статусы (#194) ---

    def big_module(self, methods=10, body_lines=27):
        """Модуль из одинаковых методов по body_lines + 3 строки: комментарий, заголовок, тело, конец."""
        lines = []
        for number in range(1, methods + 1):
            lines.append(f"// Метод {number}.")
            lines.append(f"Процедура Метод{number}() Экспорт")
            lines += [f"\tЗначение{row} = {row};" for row in range(body_lines)]
            lines.append("КонецПроцедуры")
        path = self.dir / "Big.bsl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path, lines

    def summary(self, *args):
        path = self.dir / "summary.json"
        res = self.run_script(*args, "--url", self.url, "--summary", str(path))
        return res, json.loads(path.read_text(encoding="utf-8"))

    def test_big_module_is_split_at_method_boundaries(self):
        module, lines = self.big_module()  # 10 методов по 30 строк = 300 строк
        res, summary = self.summary("check_1c_code", str(module), "--chunk-lines", "100")
        self.assertEqual(res.returncode, 0, res.stderr)
        parts = summary["files"][0]["parts"]
        self.assertEqual([p["lines"] for p in parts], [[1, 90], [91, 180], [181, 270], [271, 300]])
        sent = []
        for code, part in zip(self.state["codes"], parts):
            head, _, body = code.partition("\n")
            self.assertIn(f"строки {part['lines'][0]}–{part['lines'][1]} из 300", head)
            self.assertTrue(head.startswith("//"))
            self.assertTrue(body.rstrip("\n").endswith("КонецПроцедуры"))
            self.assertEqual(part["line_shift"], part["lines"][0] - 2)
            sent += body.rstrip("\n").split("\n")
        self.assertEqual(sent, lines)  # части вместе — весь модуль, без пропусков и повторов
        self.assertEqual(summary["files"][0]["coverage"], 1.0)
        self.assertEqual(summary["files"][0]["unchecked_ranges"], [])
        self.assertEqual(summary["calls"], {"total": 4, "answered": 4, "no_answer": 0, "not_requested": 0,
                                            "session_reopened": 0})
        self.assertEqual(summary["result"], "clean")
        self.assertIn(f"===== {module}: строки 1–90 (часть 1 из 4; номер строки модуля = номер строки в ответе − 1) =====",
                      res.stdout)
        self.assertIn("строки 91–180 (часть 2 из 4; номер строки модуля = номер строки в ответе + 89)", res.stdout)
        self.assertIn("строки 1–300 — проверены", res.stderr)
        self.assertEqual([m for m, _ in self.state["log"]].count("initialize"), 1)  # одна сессия на все части

    def test_small_module_is_sent_as_is(self):
        self.module.write_bytes("Процедура Тест()\r\nКонецПроцедуры".encode("utf-8"))
        res, summary = self.summary("check_1c_code", str(self.module))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.state["codes"], ["Процедура Тест()\nКонецПроцедуры"])  # без заголовка и добавок
        self.assertEqual(summary["files"][0]["lines"], 2)
        self.assertNotIn("=====", res.stdout)

    def test_method_longer_than_limit_is_not_cut(self):
        module, _ = self.big_module(methods=3, body_lines=57)  # методы по 60 строк, предел 50
        res, summary = self.summary("check_1c_code", str(module), "--chunk-lines", "50")
        self.assertEqual(res.returncode, 0, res.stderr)
        parts = summary["files"][0]["parts"]
        self.assertEqual([p["lines"] for p in parts], [[1, 60], [61, 120], [121, 180]])
        self.assertTrue(all(p["oversized"] for p in parts))
        self.assertIn("длиннее предела", res.stderr)

    def test_no_split_when_disabled(self):
        module, _ = self.big_module()
        res, summary = self.summary("check_1c_code", str(module), "--chunk-lines", "0")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self.state["codes"]), 1)
        self.assertEqual(summary["files"][0]["parts"][0]["lines"], [1, 300])

    def test_empty_answer_is_not_checked(self):
        module, _ = self.big_module()
        self.state["answers"] = [None, {"answer": ""}, {"answer": "  \n"}, None]
        out = self.dir / "report.md"
        res, summary = self.summary("review_1c_code", str(module), "--chunk-lines", "100", "--out", str(out))
        self.assertEqual(res.returncode, 1)
        item = summary["files"][0]
        self.assertEqual(item["result"], "incomplete")
        self.assertEqual(item["checked_ranges"], [[1, 90], [271, 300]])
        self.assertEqual(item["unchecked_ranges"], [[91, 270]])
        self.assertEqual(item["lines_checked"], 120)
        self.assertEqual(item["coverage"], 0.4)
        self.assertEqual([p["reason"] for p in item["parts"]], [None, "empty_answer", "empty_answer", None])
        self.assertEqual(summary["calls"]["no_answer"], 2)
        self.assertEqual(summary["result"], "incomplete")
        self.assertIn("строки 91–180 — пустой ответ", res.stdout)
        for text in (res.stderr, out.read_text(encoding="utf-8")):
            self.assertIn("строки 1–90, 271–300 — проверены", text)
            self.assertIn("строки 181–270 — НЕ ПРОВЕРЕНЫ: пустой ответ", text)
            self.assertIn("НЕ ПРОВЕРЕНО ПОЛНОСТЬЮ", text)

    def test_single_empty_answer_is_not_clean(self):
        self.state["answers"] = [{"answer": ""}]
        res, summary = self.summary("review_1c_code", str(self.module))
        self.assertEqual(res.returncode, 1)
        self.assertIn("НЕ ПРОВЕРЕНО", res.stdout)
        self.assertEqual(summary["files"][0]["coverage"], 0.0)

    def test_findings_exit_code(self):
        self.state["answers"] = [{"answer": "### Строка 1\nПроцедура без описания. " + "Подробности. " * 40}]
        res, summary = self.summary("review_1c_code", str(self.module))
        self.assertEqual(res.returncode, 4)
        self.assertEqual(summary["result"], "findings")
        self.assertEqual(summary["files"][0]["coverage"], 1.0)
        self.assertEqual(summary["files"][0]["parts"][0]["verdict"], "findings")
        self.assertIn("сверить каждое с кодом", res.stderr)

    def test_short_answer_with_a_claim_is_findings(self):
        self.state["answers"] = [{"answer": "Строка 1: синтаксическая ошибка."}]
        res, _ = self.summary("check_1c_code", str(self.module))
        self.assertEqual(res.returncode, 4)

    def test_truncated_input_is_not_checked(self):
        self.state["answers"] = [{"answer": "Замечаний нет", "truncation": [
            {"field": "code", "truncated": True, "original_length": 9000, "transmitted_length": 4000}]}]
        res, summary = self.summary("check_1c_code", str(self.module))
        self.assertEqual(res.returncode, 1)
        self.assertEqual(summary["files"][0]["parts"][0]["reason"], "truncated_input")
        self.assertIn("передан серверу не полностью", res.stdout)

    def test_cut_answer_is_not_checked(self):
        self.state["answers"] = [{"answer": "Замечание.\n```bsl\nПроцедура Тест()"}]
        res, summary = self.summary("check_1c_code", str(self.module))
        self.assertEqual(res.returncode, 1)
        self.assertEqual(summary["files"][0]["parts"][0]["reason"], "answer_cut")

    def test_server_refusal_in_answer_text_is_not_checked(self):
        self.state["answers"] = [{"answer": "Ошибка сети при отправке сообщения: timeout"}]
        res, summary = self.summary("check_1c_code", str(self.module))
        self.assertEqual(res.returncode, 1)
        self.assertEqual(summary["files"][0]["parts"][0]["reason"], "tool_error")
        self.state["answers"] = [{"answer": "", "error": {"code": "upstream_failed"}}]
        res, summary = self.summary("check_1c_code", str(self.module))
        self.assertEqual(res.returncode, 1)
        self.assertIn("upstream_failed", res.stdout)

    def test_two_failures_in_a_row_stop_the_run(self):
        module, _ = self.big_module()
        self.state["http_500"] = 10
        res, summary = self.summary("check_1c_code", str(module), "--chunk-lines", "100")
        self.assertEqual(res.returncode, 3)
        self.assertEqual(len(self.state["codes"]), 2)
        self.assertEqual([p["reason"] for p in summary["files"][0]["parts"]],
                         ["unavailable", "unavailable", "not_requested", "not_requested"])
        self.assertEqual(summary["calls"]["not_requested"], 2)
        self.assertEqual(summary["result"], "unavailable")

    def test_partial_outage_is_incomplete(self):
        module, _ = self.big_module()
        self.state["http_500"] = 1
        res, summary = self.summary("check_1c_code", str(module), "--chunk-lines", "100")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(summary["files"][0]["unchecked_ranges"], [[1, 90]])
        self.assertEqual(summary["files"][0]["checked_ranges"], [[91, 300]])

    def test_several_modules_and_summary(self):
        module, _ = self.big_module(methods=2)
        self.state["answers"] = [None, {"answer": "Строка 5: запрос в цикле. " + "Пояснение. " * 40}]
        res, summary = self.summary("check_1c_code", str(self.module), str(module))
        self.assertEqual(res.returncode, 4)
        self.assertEqual(summary["schema"], "mcp-code-check/1")
        self.assertEqual(summary["tool"], "check_1c_code")
        self.assertEqual([f["result"] for f in summary["files"]], ["clean", "findings"])
        self.assertEqual(summary["lines"], {"total": 62, "checked": 62})
        self.assertEqual(len(summary["files"][1]["sha256"]), 64)
        self.assertIn(f"===== {self.module}: строки 1–2", res.stdout)
        self.assertIn(f"===== {module}: строки 1–60", res.stdout)


if __name__ == "__main__":
    unittest.main()
