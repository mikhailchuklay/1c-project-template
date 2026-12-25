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
        self.server.state = {"count": 0, "closed": set(), "expire_calls": 0, "tool_error": False, "log": [], "code": None}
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
        self.assertEqual(out.read_text(encoding="utf-8").strip(), "Замечаний нет (review_1c_code)")
        self.assertEqual([m for m, _ in self.state["log"]].count("initialize"), 2)
        self.assertEqual(self.state["log"][-2:], [("tools/call", "s2"), ("DELETE", "s2")])

    def test_expired_twice_is_not_checked(self):
        self.state["expire_calls"] = 2
        res = self.run_script("check_1c_code", str(self.module), "--url", self.url)
        self.assertEqual(res.returncode, 3)
        self.assertIn("не проверено", res.stderr)
        self.assertEqual(res.stdout, "")

    def test_tool_error(self):
        self.state["tool_error"] = True
        res = self.run_script("check_1c_code", str(self.module), "--url", self.url)
        self.assertEqual(res.returncode, 1)
        self.assertIn("внутренняя ошибка", res.stdout)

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

    def test_no_url_and_no_file(self):
        res = self.run_script("check_1c_code", str(self.module), env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(res.returncode, 2)
        self.assertIn("адрес сервера проверки кода не найден", res.stderr)
        res = self.run_script("check_1c_code", str(self.dir / "нет.bsl"), "--url", self.url)
        self.assertEqual(res.returncode, 2)

    def test_server_down(self):
        res = self.run_script("check_1c_code", str(self.module), "--url", "http://127.0.0.1:1/mcp", "--timeout", "5")
        self.assertEqual(res.returncode, 3)
        self.assertIn("не проверено", res.stderr)


if __name__ == "__main__":
    unittest.main()
