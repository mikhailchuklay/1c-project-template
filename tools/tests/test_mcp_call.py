#!/usr/bin/env python3
"""Проверка tools/mcp-call.py на поддельном сервере MCP, который закрывает сессии как настоящий (404)."""
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "mcp-call.py"
LOST = {"jsonrpc": "2.0", "id": "server-error", "error": {"code": -32600, "message": "Session not found"}}


class FakeMcp(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, message=None, session=None):
        body = json.dumps(message, ensure_ascii=False).encode("utf-8") if message is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if session:
            self.send_header("mcp-session-id", session)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        state = self.server.state
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        session = self.headers.get("Mcp-Session-Id")
        state["log"].append(payload["method"])
        if payload["method"] == "initialize":
            state["count"] += 1
            state["live"].add(f"s{state['count']}")
            return self.reply(200, {"jsonrpc": "2.0", "id": 0, "result": {}}, f"s{state['count']}")
        if session not in state["live"]:
            return self.reply(404, LOST)
        if payload["method"] == "notifications/initialized":
            return self.reply(202)
        if state["expire_calls"] > 0:
            state["expire_calls"] -= 1
            state["live"].discard(session)
            return self.reply(404, LOST)
        state["params"] = payload["params"]
        return self.reply(200, {"jsonrpc": "2.0", "id": payload["id"], **state["answer"]})

    def do_DELETE(self):
        self.server.state["log"].append("DELETE")
        self.server.state["live"].discard(self.headers.get("Mcp-Session-Id"))
        self.reply(200)


class McpCall(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.module = self.dir / "Module.bsl"
        self.module.write_text("Процедура Тест()\nКонецПроцедуры\n", encoding="utf-8-sig")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeMcp)
        self.state = self.server.state = {
            "count": 0, "live": set(), "expire_calls": 0, "log": [], "params": None,
            "answer": {"result": {"content": [{"type": "text", "text": "ответ"}]}}}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/mcp"

    def run_script(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], cwd=cwd or self.dir,
                              capture_output=True, text=True, encoding="utf-8", check=False, timeout=60)

    def test_syntaxcheck_sends_file_text_and_closes_session(self):
        out = self.dir / "syntax.txt"
        res = self.run_script("syntaxcheck", "--file", str(self.module), "--arg", "min_severity=Error",
                              "--url", self.url, "--out", str(out))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.state["params"], {"name": "syntaxcheck", "arguments": {
            "code": "Процедура Тест()\nКонецПроцедуры\n", "file_name": "Module.bsl", "min_severity": "Error"}})
        self.assertEqual(out.read_text(encoding="utf-8"), "ответ\n")
        self.assertEqual(self.state["log"], ["initialize", "notifications/initialized", "tools/call", "DELETE"])

    def test_lost_session_is_reopened_once(self):
        self.state["expire_calls"] = 1
        res = self.run_script("standards", "--arg", "name=locks-and-transactions", "--url", self.url)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "ответ")
        self.assertEqual(self.state["log"].count("initialize"), 2)

    def test_lost_session_twice_is_unavailable(self):
        self.state["expire_calls"] = 2
        res = self.run_script("docinfo", "--arg", "name=Массив", "--url", self.url)
        self.assertEqual(res.returncode, 3)
        self.assertIn("не проверено", res.stderr)

    def test_typed_arguments_and_value_with_equals_sign(self):
        res = self.run_script("docsearch", "--arg", "query=а=б", "--args-json", '{"top_k": 5}', "--url", self.url)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.state["params"]["arguments"], {"query": "а=б", "top_k": 5})

    def test_tool_error_rpc_error_and_empty_answer(self):
        for answer in ({"result": {"isError": True, "content": [{"type": "text", "text": "сбой"}]}},
                       {"error": {"code": -32602, "message": "сбой"}}, {"result": {"content": []}}):
            with self.subTest(answer=answer):
                self.state["answer"] = answer
                res = self.run_script("docinfo", "--arg", "name=Массив", "--url", self.url)
                self.assertEqual(res.returncode, 1)
                self.assertIn("не проверено", res.stderr)

    def test_structured_content_without_text(self):
        self.state["answer"] = {"result": {"content": [], "structuredContent": {"summary": {"total": 0}}}}
        res = self.run_script("syntaxcheck", "--file", str(self.module), "--url", self.url)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout), {"summary": {"total": 0}})

    def test_server_is_chosen_by_tool_from_project_config(self):
        (self.dir / ".git").mkdir()
        (self.dir / ".cursor").mkdir()
        dead = "http://127.0.0.1:1/mcp"
        (self.dir / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": {
            "1c-code-check-mcp": {"url": dead}, "1c-syntax-checker-mcp": {"url": dead},
            "1C-docs-mcp": {"url": self.url}}}), encoding="utf-8")
        res = self.run_script("docinfo", "--arg", "name=Массив")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(".cursor/mcp.json: 1C-docs-mcp", res.stderr)
        self.assertEqual(self.run_script("ssl_search", "--arg", "query=а").returncode, 2)

    def test_project_in_subfolder_of_repository(self):
        (self.dir / ".git").mkdir()
        project = self.dir / "handlers"
        (project / ".cursor").mkdir(parents=True)
        (project / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": {
            "1C-docs-mcp": {"url": self.url}}}), encoding="utf-8")
        res = self.run_script("docinfo", "--arg", "name=Массив", cwd=project)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_launch_errors_do_not_call_server(self):
        empty = self.dir / "Empty.bsl"
        empty.write_text("\n", encoding="utf-8")
        for args in (["syntaxcheck"], ["syntaxcheck", "--file", "нет.bsl"], ["syntaxcheck", "--file", str(empty)],
                     ["docinfo", "--file", str(self.module)], ["docinfo", "--arg", "name"],
                     ["docinfo", "--args-json", "[1]"], ["docinfo", "--args-json", "{"],
                     ["forget", "--arg", "id=1"], ["remember", "--arg", "text=а"], ["plugin_reload"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_script(*args, "--url", self.url).returncode, 2)
        self.assertEqual(self.state["log"], [])

    def test_server_down(self):
        res = self.run_script("docinfo", "--arg", "name=Массив", "--url", "http://127.0.0.1:1/mcp")
        self.assertEqual(res.returncode, 3)
        self.assertEqual(res.stdout, "")


if __name__ == "__main__":
    unittest.main()
