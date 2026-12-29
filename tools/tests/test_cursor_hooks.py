#!/usr/bin/env python3
"""Тесты хуков Cursor: .cursor/hooks.json и .cursor/hooks/1c-rules.

Хук запускается той же командой, что записана в hooks.json, из корня временного проекта. Нужны Node 18+ и git.
Cursor, платформа 1С и сеть не нужны: формат ввода и вывода взят из документации Cursor, сам Cursor не проверяется.

    python3 tools/tests/test_cursor_hooks.py
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONFIG = json.loads((REPO / ".cursor/hooks.json").read_text(encoding="utf-8"))
SHELL, BEFORE, AFTER = "beforeShellExecution", "preToolUse", "postToolUse"
KEYS_ON = "DANGEROUS_COMMANDS_HOOK=on\nSUPPORT_GUARD_HOOK=on\nCODE_HINTS_HOOK=on\n"

ROOT_UUID = "00000000-0000-0000-0000-000000000001"
LOCKED_UUID = "00000000-0000-0000-0000-000000000002"
OPEN_UUID = "00000000-0000-0000-0000-000000000003"


def metadata(kind, uuid):
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses">\n'
            f'\t<{kind} uuid="{uuid}">\n\t</{kind}>\n</MetaDataObject>\n')


class HookCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="cursor-hooks-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        shutil.copytree(REPO / ".cursor/hooks", self.root / ".cursor/hooks")
        self.write(".dev.env", KEYS_ON)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def raw(self, event, data, **kwargs):
        command = CONFIG["hooks"][event][0]["command"]
        return subprocess.run(command, shell=True, cwd=self.root, input=data, capture_output=True, timeout=30, **kwargs)

    def hook(self, event, **fields):
        data = {"hook_event_name": event, "workspace_roots": [str(self.root)], "cwd": str(self.root), **fields}
        res = self.raw(event, json.dumps(data, ensure_ascii=False).encode("utf-8"))
        self.assertEqual(res.returncode, 0, res.stderr.decode("utf-8", "replace"))
        self.assertEqual(res.stderr, b"")
        return json.loads(res.stdout) if res.stdout.strip() else None

    def shell(self, command):
        """Решение по команде: None, ask или deny. Учитывает matcher, как это делает Cursor."""
        if not re.search(CONFIG["hooks"][SHELL][0]["matcher"], command):
            return None
        out = self.hook(SHELL, command=command, sandbox=False)
        if out is None:
            return None
        self.assertEqual(set(out), {"permission", "user_message", "agent_message"})
        return out["permission"]


class Registration(unittest.TestCase):
    def test_config_never_blocks_on_failure(self):
        self.assertEqual(CONFIG["version"], 1)
        self.assertEqual(set(CONFIG["hooks"]), {SHELL, BEFORE, AFTER})  # stop не подключён: работу не удерживаем
        for entries in CONFIG["hooks"].values():
            for entry in entries:
                self.assertNotIn("failClosed", entry)
                # По этому виду команды update-from-template узнаёт записи шаблона.
                self.assertRegex(entry["command"], r"^node \.cursor/hooks/1c-rules/[a-z.-]+( [a-z-]+)?$")
                self.assertTrue((REPO / entry["command"].split()[1]).is_file())


class Switches(HookCase):
    def events(self):
        module = self.write("src/Модуль.bsl", 'Процедура А()\n\tВыполнить("Б()");\nКонецПроцедуры\n')
        edit = {"tool_name": "Write", "tool_input": {"file_path": str(module), "old_string": "", "new_string": module.read_text(encoding="utf-8")}}
        return [(SHELL, {"command": "git reset --hard"}), (AFTER, edit)]

    def test_silent_without_keys(self):
        for env in (None, "", "DANGEROUS_COMMANDS_HOOK=\nCODE_HINTS_HOOK=off\n", "# DANGEROUS_COMMANDS_HOOK=on\n"):
            with self.subTest(env=env):
                (self.root / ".dev.env").unlink(missing_ok=True)
                if env is not None:
                    self.write(".dev.env", env)
                for event, fields in self.events():
                    self.assertIsNone(self.hook(event, **fields))

    def test_each_key_enables_its_own_part(self):
        (shell, command), (after, edit) = self.events()
        self.write(".dev.env", '\ufeffDANGEROUS_COMMANDS_HOOK = "on"\r\n')
        self.assertIsNotNone(self.hook(shell, **command))
        self.assertIsNone(self.hook(after, **edit))
        self.write(".dev.env", "CODE_HINTS_HOOK=on\n")
        self.assertIsNone(self.hook(shell, **command))
        self.assertIsNotNone(self.hook(after, **edit))

    def test_without_node_action_is_not_blocked(self):
        empty = self.root / "empty-path"
        empty.mkdir()
        for event in CONFIG["hooks"]:
            res = self.raw(event, b"{}", env={**os.environ, "PATH": str(empty)})
            self.assertNotIn(res.returncode, (0, 2), "код 2 означал бы запрет")
            self.assertEqual(res.stdout, b"")

    def test_unreadable_input_is_not_blocked(self):
        for data in (b"", b"not json", b"[]", b"{}", b'\xef\xbb\xbf{"command": 1}'):
            for event in CONFIG["hooks"]:
                with self.subTest(event=event, data=data):
                    res = self.raw(event, data)
                    self.assertEqual((res.returncode, res.stdout), (0, b""))


class Commands(HookCase):
    def check(self, expected, commands):
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(self.shell(command), expected)

    def test_denied(self):
        self.check("deny", [
            "/opt/1cv8/x86_64/8.3.27.2130/1cv8 DESIGNER /F /base /EraseData",
            "xvfb-run -a -s '-screen 0 1x1x8' timeout 60 1cv8 DESIGNER /F /base /EraseData /Out log",
            "/opt/1cv8/x86_64/8.3.27.2130/1cv8 DESIGNER \\\n  /F /base \\\n  /EraseData",
            '"$exe" DESIGNER /F "$base" /EraseData',
            "1cv8 DESIGNER /F /base /ManageCfgSupport -disableSupport -force",
            "1cv8 DESIGNER /F /base /DeleteCfg -AllExtensions",
            "git reset --hard; 1cv8 DESIGNER /F /base /EraseData",
        ])

    def test_asked(self):
        self.check("ask", [
            "git reset --hard", "cd /repo && git reset --hard HEAD~1", "git -C /repo -c a.b=c reset -q --hard",
            "sudo -u dev git reset --hard", "bash -lc 'git reset --hard'", 'pwsh -NoProfile -Command "git reset --hard"',
            "echo $(git reset --hard)", "git clean -fd", "git clean -x --force", "git checkout .", "git checkout HEAD -- .",
            "git restore .", "git restore --staged --worktree .", "git push --force", "git push -f origin x",
            "git push --force-with-lease=x origin x", "git push origin +master",
            "1cv8 DESIGNER /F /base /RestoreIB /tmp/a.dt", "1cv8 DESIGNER /F /base /ConfigurationRepositoryUnbindCfg -force",
            "1cv8 DESIGNER /F /base /ConfigurationRepositoryUnLock -Objects o.xml -force",
            "ibcmd infobase --db-path=/base restore a.dt", "/opt/1cv8/ibcmd infobase clear --db-path=/base",
            "rac localhost:1545 infobase --cluster=1 drop --infobase=2 --drop-database",
            "pkill -9 -f 1cv8c", "killall rphost",
            "pgrep -f 1cv8c | xargs -r kill -9", "kill -9 $(pgrep 1cv8)", "kill `pidof rphost`", 'kill "$(pidof 1cv8)"',
            "ps aux | grep '[1]cv8' | awk '{print $2}' | xargs kill", "kill -9 $(ps aux | grep 1cv8 | awk '{print $2}')",
        ])

    def test_standard_procedures_pass(self):
        self.check(None, [
            # Обёртка сама отклоняет запрещённое и сама знает о согласовании архитектора.
            "tools/designer-batch.sh -- /CheckModules -Extension Расш1 -Server",
            "DESIGNER_BATCH_REPO_BIND_APPROVED=1 bash tools/designer-batch.sh -- /ConfigurationRepositoryUnbindCfg -Extension Расш1 -force",
            "tools/designer-batch.sh --repository -- /ConfigurationRepositoryUpdateCfg -Extension Расш1 -force",
            "tools/release-gate.sh --load --force", "tools/release-gate.sh --delta",
            # /restore-testbase и /update1cbase
            "tools/designer-batch.sh -- /DumpIB ~/scratch/base.dt",
            "/opt/1cv8/x86_64/8.3.27.2130/ibcmd infobase config import --db-path=/base src/cf",
            "ibcmd infobase config apply --db-path=/base --force --dynamic=force --session-terminate=force",
            "/opt/1cv8/x86_64/8.3.27.2130/1cv8 DESIGNER /F /base /LoadConfigFromFiles src/cf -updateConfigDumpInfo /UpdateDBCfg",
            "1cv8 DESIGNER /F /base /DeleteCfg -Extension Расш1", "kill -9 4242",
            "pgrep -a 1cv8", "ps aux | grep 1cv8", 'pgrep -a 1cv8; kill "$PID"', "pgrep 1cv8; kill -9 4242", "pkill -P $$ 1cv8",
            "pgrep -f vite | xargs kill", "kill $(cat ibsrv.pid)", "pgrep 1cv8; cat my.pid | xargs kill",
            "ibcmd infobase dump --db-path=/base ~/scratch/ISSUE-1/base.dt", "rac infobase summary list --cluster=1",
            # Уборка ~/scratch и каталогов задач
            "rm -rf ~/scratch/ISSUE-1", "rm -rf -- ~/scratch/ISSUE-1/*.dt", "find ~/scratch/ISSUE-1 -name '*.cf' -delete",
            "git worktree remove --force ~/scratch/wt && git worktree prune", "tools/agent-workspace-cleanup.sh --apply",
            # Обычная работа с git
            "git status", "git reset --soft HEAD~1", "git reset HEAD file", "git clean -nfd", "git checkout -b feature/x",
            "git checkout -- src/cf/Module.bsl", "git restore --staged .", "git push -u origin feature/x", "git push --dry-run -f",
        ])

    def test_mention_is_not_a_launch(self):
        self.check(None, [
            'grep -rn "/EraseData" .cursor/rules', "rg 'git reset --hard' docs", 'echo "git reset --hard"',
            'git commit -m "Запрет git reset --hard и git push --force"', "git log --grep='reset --hard'",
            "cat > notes.md <<'EOF'\ngit reset --hard\n1cv8 DESIGNER /EraseData\nEOF\ngit add notes.md",
            "ls # git reset --hard", "git status 2>&1 | tee /tmp/git.log",
        ])

    def test_command_after_heredoc_is_checked(self):
        self.assertEqual(self.shell("cat > a <<EOF\ntext\nEOF\ngit reset --hard"), "ask")


class Hints(HookCase):
    LOOP = ('Процедура Тест(Ссылки)\n\tДля Каждого Ссылка Из Ссылки Цикл\n\t\tЗапрос = Новый Запрос("ВЫБРАТЬ 1");\n'
            '\t\tРезультат = Запрос.Выполнить();\n\t\tОбъект = Ссылка.ПолучитьОбъект();\n\tКонецЦикла;\nКонецПроцедуры\n')

    def edited(self, source, old=None, new=None, rel="src/cf/CommonModules/Тест/Ext/Module.bsl", **extra):
        path = self.write(rel, source)
        args = {"file_path": str(path), "old_string": old or "", "new_string": source if new is None else new, **extra}
        out = self.hook(AFTER, tool_name="StrReplace", tool_input=args, tool_output="{}")
        if out is None:
            return []
        self.assertEqual(set(out), {"additional_context"})
        return [(m[1], int(m[0])) for m in re.findall(r":(\d+) \[([a-z-]+)\]", out["additional_context"])]

    def test_loop(self):
        self.assertEqual(self.edited(self.LOOP), [("query-in-loop", 4), ("get-object-in-loop", 5)])

    def test_query_before_loop_is_clean(self):
        self.assertEqual(self.edited('Запрос = Новый Запрос("ВЫБРАТЬ 1");\nВыборка = Запрос.Выполнить().Выбрать();\n'
                                     'Пока Выборка.Следующий() Цикл\n\tСообщить(Выборка.А);\nКонецЦикла;\n'), [])

    def test_unchanged_lines_are_not_reported(self):
        source = self.LOOP + "// новая строка\n"
        self.assertEqual(self.edited(source, "КонецПроцедуры\n", "КонецПроцедуры\n// новая строка\n"), [])

    def test_loop_added_around_old_query(self):
        header = "\tДля Каждого Ссылка Из Ссылки Цикл\n"
        self.assertIn(("query-in-loop", 4), self.edited(self.LOOP, "\tЕсли Истина Тогда\n", header))

    def test_dynamic_code(self):
        source = 'Процедура Выполнить() Экспорт\n\tА = Вычислить("1");\n\tВыполнить("Б = 1");\n\t// Выполнить("В")\nКонецПроцедуры\n'
        self.assertEqual(self.edited(source), [("dynamic-code", 2), ("dynamic-code", 3)])

    def query(self, text):
        return self.edited('Запрос.Текст =\n"' + text.replace("\n", "\n|") + '";\n')

    def test_allowed(self):
        self.assertEqual(self.query("ВЫБРАТЬ\n\tТ.Ссылка\nИЗ\n\tСправочник.Товары КАК Т"), [("query-allowed", 2)])
        self.assertEqual(self.query("ВЫБРАТЬ РАЗРЕШЕННЫЕ РАЗЛИЧНЫЕ\n\tТ.Ссылка\nИЗ\n\tСправочник.Товары КАК Т"), [])
        self.assertEqual(self.query("ВЫБРАТЬ\n\tВТ.Ссылка\nИЗ\n\tВТ КАК ВТ"), [])
        # Пакет: замечание — ко второму запросу.
        self.assertEqual(self.query("ВЫБРАТЬ А.Б ПОМЕСТИТЬ В ИЗ &А КАК А;\nВЫБРАТЬ Д.Ссылка ИЗ Документ.Заказ КАК Д"), [("query-allowed", 3)])

    def test_whole_file_write_uses_git_difference(self):
        def git(*args):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=self.root, check=True, capture_output=True)
        path = self.write("src/Модуль.bsl", self.LOOP)
        write = {"tool_name": "Write", "tool_input": {"file_path": str(path), "contents": "…"}}
        self.assertIsNone(self.hook(AFTER, **write), "вне git изменённые строки неизвестны")
        git("init", "-q")
        self.assertIn("query-in-loop", self.hook(AFTER, **write)["additional_context"])
        git("add", "-A")
        git("commit", "-q", "-m", "v1")
        path.write_text(self.LOOP + '\nА = Вычислить("1");\n', encoding="utf-8")
        text = self.hook(AFTER, **write)["additional_context"]
        self.assertIn("dynamic-code", text)
        self.assertNotIn("query-in-loop", text)

    def test_other_files_and_missing_file_are_silent(self):
        self.assertEqual(self.edited('Выполнить("А");', rel="notes.md"), [])
        self.assertIsNone(self.hook(AFTER, tool_name="Write", tool_input={}))


class Support(HookCase):
    def setUp(self):
        super().setUp()
        self.write("src/cf/Configuration.xml", metadata("Configuration", ROOT_UUID))
        for name, uuid in (("Замок", LOCKED_UUID), ("Открыт", OPEN_UUID)):
            self.write(f"src/cf/Catalogs/{name}.xml", metadata("Catalog", uuid))
            self.write(f"src/cf/Catalogs/{name}/Ext/ObjectModule.bsl", "// модуль\n")
        self.state(f"{{6,0,1,{ROOT_UUID},1,0,{ROOT_UUID},0,0,{LOCKED_UUID},1,0,{OPEN_UUID}}}")

    def state(self, text):
        self.write("src/cf/Ext/ParentConfigurations.bin", "\ufeff" + text)

    def run_edit(self, event, rel):
        return self.hook(event, tool_name="Write", tool_input={"file_path": str(self.root / rel), "contents": ""})

    def before(self, rel):
        out = self.run_edit(BEFORE, rel)
        return out and out["permission"]

    def test_locked_object(self):
        self.assertEqual(self.before("src/cf/Catalogs/Замок/Ext/ObjectModule.bsl"), "deny")
        self.assertEqual(self.before("src/cf/Catalogs/Замок.xml"), "deny")
        patch = "*** Begin Patch\n*** Update File: src/cf/Catalogs/Замок.xml\n@@\n-a\n+b\n*** End Patch"
        self.assertEqual(self.hook(BEFORE, tool_name="ApplyPatch", tool_input=patch)["permission"], "deny")

    def test_allowed(self):
        self.write("src/cfe/Расш/Configuration.xml", metadata("Configuration", LOCKED_UUID))
        for rel in ("src/cf/Catalogs/Открыт/Ext/ObjectModule.bsl", "src/cf/Catalogs/Новый.xml", "src/cf/заметки.md",
                    "src/cfe/Расш/Catalogs/Замок/Ext/ObjectModule.bsl", "README.md"):
            with self.subTest(rel):
                self.assertIsNone(self.before(rel))

    def test_whole_configuration_read_only(self):
        self.state(f"{{6,1,1,{ROOT_UUID}}}")
        self.assertEqual(self.before("src/cf/Catalogs/Открыт.xml"), "deny")

    def test_support_removed(self):
        for data in (b"\xff" * 16, f"\ufeff{{6,0,0,{'0' * 40}}}".encode()):
            (self.root / "src/cf/Ext/ParentConfigurations.bin").write_bytes(data)
            self.assertIsNone(self.before("src/cf/Catalogs/Замок.xml"))

    def test_warn_and_off(self):
        rel = "src/cf/Catalogs/Замок.xml"
        self.write(".dev.env", KEYS_ON + "SUPPORT_GUARD=warn\n")
        self.assertIsNone(self.before(rel))
        self.assertIn("на замке", self.run_edit(AFTER, rel)["additional_context"])
        self.write(".dev.env", KEYS_ON + "SUPPORT_GUARD=off\n")
        self.assertIsNone(self.before(rel))
        self.assertIsNone(self.run_edit(AFTER, rel))

    def test_unknown_state_warns_but_does_not_block(self):
        self.state("неизвестный формат файла состояния поддержки")
        self.assertIsNone(self.before("src/cf/Catalogs/Замок.xml"))
        self.assertIn("Не удалось разобрать", self.run_edit(AFTER, "src/cf/Catalogs/Замок.xml")["additional_context"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
