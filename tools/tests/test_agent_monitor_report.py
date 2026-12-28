#!/usr/bin/env python3
"""Проверка tools/agent-monitor.sh --report: зависшие задачи и свободное место на диске данных (#166).

ssh подменён заглушкой: удалённая часть выполняется здесь же, домашний каталог — временный;
значения ключей «docker exec -e» заглушка переносит в окружение.
"""
import datetime
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "agent-monitor.sh"
STUB = '''#!/bin/sh
while [ $# -gt 0 ]; do
	if [ "$1" = -e ]; then export "$2"; shift; fi
	shift
done
HOME="$FIXTURE_HOME" exec python3 -
'''


def stamp(hours_ago):
    when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours_ago)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


class Report(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        (self.home / "tasks").mkdir(parents=True)
        (self.home / "work").mkdir()
        bindir = Path(tmp.name) / "bin"
        bindir.mkdir()
        stub = bindir / "ssh"
        stub.write_text(STUB, encoding="utf-8")
        stub.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", FIXTURE_HOME=str(self.home))

    def task(self, name, state, hours_ago, pid=None, message=""):
        folder = self.home / "tasks" / name
        folder.mkdir()
        (folder / "agent-status.json").write_text(json.dumps(
            {"task": name, "state": state, "pid": pid, "message": message, "updated_at": stamp(hours_ago)}),
            encoding="utf-8")

    def report(self, *args):
        res = subprocess.run(["bash", str(TOOL), "--report", "--disk-stop-gb", "0", *args, "1"], env=self.env,
                             capture_output=True, text=True, encoding="utf-8", check=False)
        return res.returncode, res.stdout + res.stderr

    def test_clean_board(self):
        self.task("t-live", "working", 30 * 24, pid=os.getpid())
        self.task("t-fresh-question", "question", 1, message="Какой вариант?")
        self.task("t-done", "committed", 400)
        self.task("t-review", "review", 0)
        rc, out = self.report()
        self.assertEqual(rc, 0, out)
        self.assertIn("== dev-agent1", out)
        self.assertIn("ИТОГО       замечаний: 0", out)
        self.assertNotIn("ЗАВИСЛА", out)
        self.assertNotIn("БЕЗ ОТВЕТА", out)
        self.assertNotIn("ЖДЁТ РЕВЬЮ", out)
        self.assertIn("ДИСК", out)

    def test_working_without_process(self):
        self.task("t-stuck", "working", 28 * 24, pid=2 ** 22 + 12345)
        self.task("t-no-pid", "working", 5)
        rc, out = self.report()
        self.assertEqual(rc, 4, out)
        self.assertRegex(out, r"ЗАВИСЛА\s+t-stuck\s+working без процесса агента \(pid \d+\), состояние не менялось 28 д")
        self.assertRegex(out, r"ЗАВИСЛА\s+t-no-pid\s+working без процесса агента \(pid не записан\), состояние не менялось 5 ч")

    def test_old_question(self):
        self.task("t-old", "question", 30, message="Какую базу брать?\nподробности")
        self.task("t-new", "question", 2)
        rc, out = self.report()
        self.assertEqual(rc, 4, out)
        self.assertRegex(out, r"БЕЗ ОТВЕТА\s+t-old\s+question 30 ч: Какую базу брать\?")
        self.assertNotIn("t-new", out)
        rc, out = self.report("--question-hours", "1")
        self.assertIn("t-new", out)

    def test_old_review(self):
        """Агент сдал и стоит: review старше порога — замечание с временем, с которого он ждёт (#201)."""
        self.task("t-waits", "review", 10)
        self.task("t-just", "review", 0)
        rc, out = self.report()
        self.assertEqual(rc, 4, out)
        self.assertRegex(out, r"ЖДЁТ РЕВЬЮ\s+t-waits\s+review 10 ч, с \d{4}-\d\d-\d\dT")
        self.assertNotIn("t-just", out)
        rc, out = self.report("--review-hours", "24")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("t-waits", out)

    def test_disk_warning(self):
        res = subprocess.run(["bash", str(TOOL), "--report", "--disk-stop-gb", "100000000", "1"], env=self.env,
                             capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("ПОРОГ ПРОЙДЕН", res.stdout)
        self.assertEqual(res.stdout.count("ДИСК"), 1, "tasks и work на одном диске — одна строка")

    def test_ssh_failure_and_arguments(self):
        stub = Path(self.env["PATH"].split(":")[0]) / "ssh"
        stub.write_text("#!/bin/sh\nexit 255\n", encoding="utf-8")
        rc, out = self.report()
        self.assertEqual(rc, 1, out)
        self.assertIn("ssh fail", out)
        res = subprocess.run(["bash", str(TOOL), "--report"], env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 2)


if __name__ == "__main__":
    unittest.main()
