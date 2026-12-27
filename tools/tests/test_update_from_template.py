#!/usr/bin/env python3
"""Тесты tools/update-from-template.sh: синхронизация проекта из шаблона за один прогон (#193).

Шаблон и проект — временные git-репозитории, сеть не нужна. Список копируемых файлов записан в самом
скрипте, поэтому прогон, в котором скрипт изменился в шаблоне, должен продолжаться его новой версией:
иначе файл, добавленный в список, приходит в проект только со второго прогона.

    python3 tools/tests/test_update_from_template.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
SCRIPT = TOOLS / "update-from-template.sh"
SELF = "tools/update-from-template.sh"

# Строка списка, после которой «новая версия шаблона» добавляет свой файл.
ANCHOR = 'copy_file tools/release-gate.sh && echo "  OK tools/release-gate.sh"\n'
NEW_FILE = "tools/newdir/new-tool.py"
NEW_LINE = f'copy_file {NEW_FILE} && echo "  OK {NEW_FILE}"\n'


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args],
                   cwd=cwd, check=True, capture_output=True)


class UpdateFromTemplate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="uft-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.template = self.tmp / "template"
        self.project = self.tmp / "project"
        self.scratch = self.tmp / "tmp"  # TMPDIR прогона: кэш шаблона и копия скрипта — не общие с машиной
        self.scratch.mkdir()

        # Шаблон версии 1: текущий скрипт и одно правило.
        self.write(self.template / SELF, SCRIPT.read_text(encoding="utf-8"), executable=True)
        self.write(self.template / ".cursor/rules/sample.mdc", "v1\n")
        git(self.template, "init", "-q", "-b", "master")
        self.commit_template("v1")

        # Проект: тот же скрипт, как после прошлой синхронизации.
        self.write(self.project / SELF, SCRIPT.read_text(encoding="utf-8"), executable=True)
        git(self.project, "init", "-q", "-b", "master")

    def write(self, path, text, executable=False):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if executable:
            path.chmod(0o755)

    def commit_template(self, message):
        git(self.template, "add", "-A")
        git(self.template, "commit", "-q", "-m", message)

    def release_new_tool(self):
        """Версия 2 шаблона: новый файл в новом каталоге и строка о нём в списке скрипта."""
        text = (self.template / SELF).read_text(encoding="utf-8")
        self.assertEqual(text.count(ANCHOR), 1, "в скрипте нет строки-якоря списка файлов")
        self.write(self.template / SELF, text.replace(ANCHOR, ANCHOR + NEW_LINE), executable=True)
        self.write(self.template / NEW_FILE, "print('new tool')\n")
        self.write(self.template / ".cursor/rules/sample.mdc", "v2\n")
        self.commit_template("v2: new tool")

    def sync(self, *args):
        env = dict(os.environ, TMPDIR=str(self.scratch))
        env.pop("UFT_SELF_COPY", None)
        env.pop("UFT_REEXEC", None)
        return subprocess.run(["bash", SELF, "--template-url", self.template.as_uri(), "--no-dsh-import", *args],
                              cwd=self.project, env=env, capture_output=True, text=True, encoding="utf-8")

    def synced_v1(self):
        res = self.sync()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((self.project / ".cursor/rules/sample.mdc").read_text(encoding="utf-8"), "v1\n")
        return res

    def test_unchanged_script_runs_once(self):
        res = self.synced_v1()
        self.assertNotIn("restarting", res.stdout)
        self.assertEqual(res.stdout.count("==> Done (template @"), 1, res.stdout)

    def test_new_file_in_new_directory_arrives_in_one_run(self):
        self.synced_v1()
        self.release_new_tool()
        report = self.tmp / "report.txt"
        res = self.sync("--report", str(report))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        # Один прогон: новый файл на месте, скрипт проекта — версии 2, правило обновлено.
        self.assertTrue((self.project / NEW_FILE).is_file(), res.stdout + res.stderr)
        self.assertIn(NEW_LINE, (self.project / SELF).read_text(encoding="utf-8"))
        self.assertEqual((self.project / ".cursor/rules/sample.mdc").read_text(encoding="utf-8"), "v2\n")
        self.assertIn("restarting", res.stdout)
        self.assertEqual(res.stdout.count("==> Done (template @"), 1, res.stdout)
        # Параметры запуска дошли до новой версии скрипта.
        self.assertIn(f"owned {NEW_FILE}", report.read_text(encoding="utf-8").splitlines())
        # Временные копии скрипта за собой убраны.
        self.assertEqual(sorted(p.name for p in self.scratch.glob("update-from-template.*")), [])

    def test_new_file_arrives_on_first_sync_with_empty_cache(self):
        # Кэша шаблона ещё нет (первый прогон на машине), а скрипт проекта старше шаблона.
        self.release_new_tool()
        res = self.sync()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue((self.project / NEW_FILE).is_file(), res.stdout + res.stderr)

    def test_dry_run_lists_new_file_and_writes_nothing(self):
        self.synced_v1()
        self.release_new_tool()
        res = self.sync("--dry-run")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(f"[dry-run] Added {NEW_FILE}", res.stdout)
        self.assertFalse((self.project / NEW_FILE).exists())
        self.assertNotIn(NEW_LINE, (self.project / SELF).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
