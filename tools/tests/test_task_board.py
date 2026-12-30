#!/usr/bin/env python3
"""Проверка tools/task-board.sh check: состояние агента и время проверки на доске (#201); version reserve --major.

Доска — во временном файле (TASK_BOARD_FILE), статус агента — локальный agent-status.json (--file):
ssh и контейнер не нужны.
"""
import datetime
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "task-board.sh"


def utc(hours_ago):
    when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours_ago)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.board = self.dir / "board" / "board.json"
        self.env = dict(os.environ, TASK_BOARD_FILE=str(self.board), TASK_BOARD_NO_PUBLISH="1")
        self.env.pop("TASK_BOARD_CHECK_STALE_MIN", None)

    def run_board(self, *args, env=None):
        res = subprocess.run(["bash", str(TOOL), *args], env=env or self.env, capture_output=True, text=True,
                             encoding="utf-8", check=False)
        return res.returncode, res.stdout + res.stderr

    def status(self, state, hours_ago, **extra):
        path = self.dir / "agent-status.json"
        path.write_text(json.dumps(dict({"task": "t1", "state": state, "updated_at": utc(hours_ago)}, **extra)),
                        encoding="utf-8")
        return str(path)

    def data(self):
        return json.loads(self.board.read_text(encoding="utf-8"))

    def test_waiting_agent_is_visible(self):
        """Агент сдал и стоит: на доске видно «ждёт (review)» и сколько времени."""
        self.run_board("set", "7", "state=working", "executor=1")
        rc, out = self.run_board("check", "7", "1", "t1", "--file", self.status("review", 10))
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"#7 агент: ждёт \(review\) с \d{4}-\d\d-\d\dT[\d:]+Z, 10\.0 ч; проверен 0 мин назад")
        self.assertNotIn("ПРОВЕРЬ АГЕНТА", out)
        task = self.data()["tasks"]["7"]
        self.assertEqual((task["agent_state"], task["agent_task"]), ("review", "t1"))
        self.assertTrue(task["agent_checked_at"])
        self.assertEqual(task["state"], "working", "состояние задачи на доске ведёт архитектор, check его не меняет")
        rc, out = self.run_board("list")
        self.assertRegex(out, r"агент: ждёт \(review\) с .*10\.0 ч; проверен 0 мин назад")

    def test_working_agent(self):
        self.run_board("set", "7", "state=working")
        rc, out = self.run_board("check", "7", "1", "t1", "--file", self.status("working", 0.5))
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"агент: working с .*30 мин; проверен 0 мин назад")
        self.assertNotIn("ждёт", out)

    def test_never_checked_and_stale_check(self):
        """Нет проверки или она старше порога — list требует проверить агента."""
        self.run_board("set", "7", "state=working")
        self.run_board("set", "8", "state=queued")
        rc, out = self.run_board("list")
        self.assertEqual(out.count("ПРОВЕРЬ АГЕНТА"), 1, out)
        self.assertIn("нет ни одной проверки", out)
        self.run_board("check", "7", "1", "t1", "--file", self.status("working", 1))
        rc, out = self.run_board("list")
        self.assertNotIn("ПРОВЕРЬ АГЕНТА", out)
        data = self.data()
        old = datetime.datetime.now().astimezone() - datetime.timedelta(minutes=45)
        data["tasks"]["7"]["agent_checked_at"] = old.isoformat(timespec="seconds")
        self.board.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        rc, out = self.run_board("list")
        self.assertRegex(out, r"проверен 45 мин назад — ПРОВЕРЬ АГЕНТА")
        rc, out = self.run_board("list", env=dict(self.env, TASK_BOARD_CHECK_STALE_MIN="60"))
        self.assertNotIn("ПРОВЕРЬ АГЕНТА", out)
        self.run_board("set", "7", "state=released")
        rc, out = self.run_board("list")
        self.assertNotIn("ПРОВЕРЬ АГЕНТА", out, "выпущенную задачу проверять незачем")

    def test_log_only_on_state_change(self):
        self.run_board("set", "7", "state=working")
        for state in ("working", "working", "review"):
            self.run_board("check", "7", "1", "t1", "--file", self.status(state, 0))
        events = [e for e in self.data()["tasks"]["7"]["log"] if e.get("event") == "agent"]
        self.assertEqual(len(events), 2, events)

    def test_refusals(self):
        rc, out = self.run_board("check", "9", "1", "t1", "--file", self.status("working", 0))
        self.assertEqual(rc, 1, out)
        self.assertIn("Нет задачи #9", out)
        self.run_board("set", "7", "state=working")
        bad = self.dir / "bad.json"
        bad.write_text("{}", encoding="utf-8")
        rc, out = self.run_board("check", "7", "1", "t1", "--file", str(bad))
        self.assertEqual(rc, 1, out)
        rc, out = self.run_board("check", "7", "1")
        self.assertEqual(rc, 2, out)

    def test_usage_still_reads_file(self):
        """Чтение agent-status.json вынесено в общую функцию: usage работает как раньше."""
        self.run_board("set", "7", "state=working")
        path = self.status("committed", 0, usage={"input": 10, "output": 5, "cost_usd": 0.5})
        rc, out = self.run_board("usage", "7", "1", "t1", "--file", path)
        self.assertEqual(rc, 0, out)
        self.assertIn("15 токенов", out)



class VersionReserve(unittest.TestCase):
    """Номер выпуска от тегов origin: origin — локальный репозиторий, в GitHub слот не публикуется."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.repo = self.dir / "repo"
        self.board = self.dir / "board.json"
        self.env = dict(os.environ, TASK_BOARD_FILE=str(self.board), TASK_BOARD_NO_PUBLISH="1",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
        origin = self.dir / "origin"
        self.git(self.dir, "init", "-q", str(origin))
        self.git(origin, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty",
                 "-m", "1")
        for tag in ("v1.9.0.0", "v1.10.2.0"):
            self.git(origin, "tag", tag)
        self.git(self.dir, "clone", "-q", str(origin), str(self.repo))

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True)

    def reserve(self, *args):
        res = subprocess.run(["bash", str(TOOL), "version", "reserve", *args], cwd=self.repo, env=self.env,
                             capture_output=True, text=True, encoding="utf-8", check=False)
        return res.returncode, res.stdout.strip(), res.stderr

    def test_major_minor_patch(self):
        for flags, expected in (((), "1.11.0.0"), (("--patch",), "1.10.3.0"), (("--major",), "2.0.0.0")):
            with self.subTest(flags=flags):
                self.board.unlink(missing_ok=True)
                rc, out, err = self.reserve("7", *flags)
                self.assertEqual((rc, out), (0, expected), err)

    def test_major_only_alone(self):
        for flags in (("--patch",), ("--from", "1.9.0.0"), ("--first", "1.0.0.0")):
            with self.subTest(flags=flags):
                rc, _, err = self.reserve("7", "--major", *flags)
                self.assertEqual(rc, 2, err)
                self.assertIn("--major несовместим", err)


if __name__ == "__main__":
    unittest.main()
