#!/usr/bin/env python3
"""Проверка tools/agent-tasks-audit.sh: .cf в out/ — мусор только в проекте с хранилищем.

ssh подменён заглушкой: удалённая часть выполняется здесь же, домашний каталог — временный.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "agent-tasks-audit.sh"
GARBAGE = "мусор: out/app.cf 0МБ .cf в out/ при хранилище"
CHECK = "проверь: out/app.cf"


class AuditCfInOut(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        bindir = Path(tmp.name) / "bin"
        bindir.mkdir(parents=True)
        stub = bindir / "ssh"
        stub.write_text('#!/bin/sh\nHOME="$FIXTURE_HOME" MIN_MB=100 exec python3 -\n', encoding="utf-8")
        stub.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", FIXTURE_HOME=str(self.home))

    def task(self, env=None, state="committed", file="out/app.cf", **status):
        task, ws = self.home / "tasks" / "t1", self.home / "work" / "app"
        (task / file).parent.mkdir(parents=True, exist_ok=True)
        (task / file).write_bytes(b"cf")
        (task / "workspace").write_text(f"{ws}\n", encoding="utf-8")
        (task / "agent-status.json").write_text(json.dumps({"state": state, **status}), encoding="utf-8")
        if env is not None:
            ws.mkdir(parents=True)
            (ws / ".dev.env").write_text(env, encoding="utf-8")

    def audit(self):
        r = subprocess.run(["bash", str(TOOL), "1"], env=self.env, capture_output=True, text=True)
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return r.returncode, r.stdout

    def assert_clean(self):
        rc, out = self.audit()
        self.assertEqual((rc, "ЗАДАЧА" in out), (0, False), out)

    def test_repository_project(self):
        self.task("INFOBASE_PATH=x\nREPOSITORY_PATH=tcp://srv/app\n")
        rc, out = self.audit()
        self.assertEqual(rc, 1)
        self.assertIn(GARBAGE, out)

    def test_export_and_quotes(self):
        self.task('export REPOSITORY_PATH="tcp://srv/app"\n')
        self.assertIn(GARBAGE, self.audit()[1])

    def test_project_without_repository(self):
        for env in ("REPOSITORY_PATH=\n", "INFOBASE_PATH=x\n", "# REPOSITORY_PATH=tcp://srv/app\n", 'REPOSITORY_PATH=""\n'):
            with self.subTest(env=env):
                self.setUp()
                self.task(env)
                self.assert_clean()

    def test_open_task_is_not_reported(self):
        self.task("REPOSITORY_PATH=tcp://srv/app\n", state="review")
        self.assert_clean()

    def test_workspace_removed_status_knows(self):
        self.task(storage=True)
        self.assertIn(GARBAGE, self.audit()[1])

    def test_workspace_removed_status_knows_no_repository(self):
        self.task(storage=False)
        self.assert_clean()

    def test_dev_env_wins_over_status(self):
        self.task("REPOSITORY_PATH=tcp://srv/app\n", storage=False)
        self.assertIn(GARBAGE, self.audit()[1])

    def test_workspace_removed_unknown(self):
        self.task()
        rc, out = self.audit()
        self.assertEqual(rc, 1)
        self.assertIn(CHECK, out)
        self.assertNotIn("мусор:", out)

    def test_keep_large_reason_is_printed(self):
        self.task("REPOSITORY_PATH=tcp://srv/app\n", cleanup={"keep_large": "ждём клиента"})
        out = self.audit()[1]
        self.assertIn(GARBAGE, out)
        self.assertIn("оставлено осознанно: ждём клиента", out)

    def test_cf_outside_out_as_before(self):
        self.task("REPOSITORY_PATH=\n", file="evidence/app.cf")
        self.assertIn("мусор: evidence/app.cf 0МБ .cf вне out/", self.audit()[1])


if __name__ == "__main__":
    unittest.main()
