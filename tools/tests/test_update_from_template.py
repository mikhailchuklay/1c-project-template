#!/usr/bin/env python3
"""Тесты tools/update-from-template.sh: синхронизация проекта из шаблона за один прогон (#193).

Шаблон и проект — временные git-репозитории, сеть не нужна. Список копируемых файлов записан в самом
скрипте, поэтому прогон, в котором скрипт изменился в шаблоне, должен продолжаться его новой версией:
иначе файл, добавленный в список, приходит в проект только со второго прогона.

    python3 tools/tests/test_update_from_template.py
"""
import json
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
HOOKS = ".cursor/hooks.json"
HOOK_SCRIPT = ".cursor/hooks/1c-rules/hook.mjs"
NEW_LINE = f'copy_file {NEW_FILE} && echo "  OK {NEW_FILE}"\n'


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args],
                   cwd=cwd, check=True, capture_output=True)


class TemplateCase(unittest.TestCase):
    """Временные шаблон и проект, запуск синхронизации."""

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


class UpdateFromTemplate(TemplateCase):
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

    # Файл, убранный из шаблона вместе с поддержкой Windows, и сосед, который остаётся.
    RETIRED = ".cursor/skills/powershell-windows/SKILL.md"
    RETIRED_TOOL = "tools/dev-standalone/start.ps1"
    KEPT = "tools/dev-standalone/own.ps1"

    def seed_retired(self):
        for rel in (self.RETIRED, self.RETIRED_TOOL, self.KEPT):
            self.write(self.project / rel, "old\n")

    def test_retired_files_are_removed_and_reported(self):
        self.seed_retired()
        report = self.tmp / "report.txt"
        res = self.sync("--report", str(report))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse((self.project / self.RETIRED).parent.exists(), "пустой каталог навыка остался")
        self.assertFalse((self.project / self.RETIRED_TOOL).exists())
        self.assertTrue((self.project / self.KEPT).is_file(), "удалён файл проекта")
        lines = report.read_text(encoding="utf-8").splitlines()
        self.assertIn(f"owned {self.RETIRED}", lines)
        self.assertIn(f"owned {self.RETIRED_TOOL}", lines)
        self.assertIn("removed: 0", self.sync().stdout)

    def test_dry_run_keeps_retired_files(self):
        self.seed_retired()
        res = self.sync("--dry-run")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(f"[dry-run] Removed {self.RETIRED}", res.stdout)
        self.assertTrue((self.project / self.RETIRED).is_file())

    def test_retired_path_present_in_template_is_kept(self):
        self.write(self.template / self.RETIRED, "again\n")
        self.commit_template("restored")
        res = self.sync()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((self.project / self.RETIRED).read_text(encoding="utf-8"), "again\n")


class CursorHooks(TemplateCase):
    """Хуки Cursor: скрипты шаблона доставляются, hooks.json и файлы проекта не затираются."""

    OURS = "node .cursor/hooks/1c-rules/hook.mjs shell"

    def setUp(self):
        super().setUp()
        self.write(self.template / HOOKS, self.hooks(self.OURS, timeout=10))
        self.write(self.template / HOOK_SCRIPT, "// v1\n")
        self.commit_template("hooks")
        self.report = self.tmp / "report.txt"

    @staticmethod
    def hooks(*commands, **extra):
        entries = [{"command": c, **extra} for c in commands]
        return json.dumps({"version": 1, "hooks": {"beforeShellExecution": entries}}, indent=2) + "\n"

    def run_sync(self, *args):
        res = self.sync("--report", str(self.report), *args)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res, self.report.read_text(encoding="utf-8").splitlines()

    def text(self, rel):
        return (self.project / rel).read_text(encoding="utf-8")

    def assert_kept(self, own):
        self.write(self.project / HOOKS, own)
        res, report = self.run_sync()
        self.assertEqual(self.text(HOOKS), own)
        self.assertIn(f"skip {HOOKS} local-differs", report)
        self.assertNotIn(f"owned {HOOKS}", report)
        # Скрипты приходят и сюда: без записи в hooks.json они не запускаются.
        self.assertEqual(self.text(HOOK_SCRIPT), "// v1\n")
        return res

    def test_hooks_arrive_in_project_without_hooks(self):
        _, report = self.run_sync()
        self.assertEqual(json.loads(self.text(HOOKS))["hooks"]["beforeShellExecution"][0]["command"], self.OURS)
        self.assertEqual(self.text(HOOK_SCRIPT), "// v1\n")
        self.assertIn(f"owned {HOOKS}", report)
        self.assertIn(f"owned {HOOK_SCRIPT}", report)

    def test_template_only_hooks_json_is_updated(self):
        self.run_sync()
        newer = self.hooks(self.OURS, "node .cursor/hooks/1c-rules/hook.mjs before-edit", timeout=20)
        self.write(self.template / HOOKS, newer)
        self.write(self.template / HOOK_SCRIPT, "// v2\n")
        self.commit_template("hooks v2")
        self.run_sync()
        self.assertEqual(self.text(HOOKS), newer)
        self.assertEqual(self.text(HOOK_SCRIPT), "// v2\n")

    def test_project_hooks_json_is_kept_with_warning(self):
        res = self.assert_kept(self.hooks(".cursor/hooks/format.sh"))
        self.assertIn("project's own hooks - kept", res.stderr)

    def test_project_hooks_next_to_template_entries_are_kept_silently(self):
        res = self.assert_kept(self.hooks(self.OURS, ".cursor/hooks/format.sh"))
        self.assertNotIn("project's own hooks - kept", res.stderr)
        self.assertIn("and the template entries - kept", res.stdout)

    def test_minified_prompt_empty_and_wrapped_hooks_are_kept(self):
        own = {
            "в одну строку": json.dumps(json.loads(self.hooks(self.OURS, "./audit.sh")), separators=(",", ":")),
            "проверка моделью": json.dumps({"version": 1, "hooks": {
                "beforeShellExecution": [{"command": self.OURS}],
                "stop": [{"type": "prompt", "prompt": "Всё готово?"}]}}, ensure_ascii=False),
            "хуки убраны проектом": '{"version": 1, "hooks": {}}',
            "своя команда вокруг нашей": self.hooks(f"./log.sh && {self.OURS}"),
        }
        for name, content in own.items():
            with self.subTest(name):
                self.assert_kept(content)

    def test_project_files_in_hooks_directory_are_kept(self):
        self.write(self.project / ".cursor/hooks/format.sh", "#!/bin/sh\n")
        self.write(self.project / ".cursor/hooks/hook.mjs", "// проект\n")
        self.run_sync()
        self.assertEqual(self.text(".cursor/hooks/format.sh"), "#!/bin/sh\n")
        self.assertEqual(self.text(".cursor/hooks/hook.mjs"), "// проект\n")

    def test_dry_run_writes_no_hooks(self):
        self.run_sync("--dry-run")
        self.assertFalse((self.project / HOOKS).exists())
        self.assertFalse((self.project / HOOK_SCRIPT).exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
