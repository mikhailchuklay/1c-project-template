#!/usr/bin/env python3
"""Сквозная проверка tools/release-gate.sh и tools/designer-batch.sh с поддельным Конфигуратором.

Платформа 1С не нужна: вместо 1cv8 — скрипт, который записывает полученные ключи и списки загрузки и отвечает
как платформа (успех, отказ «Неизвестный объект метаданных … Form.<Имя>.Ext» на пути внутри формы, зависание).
Проверяется:
  #156 — шаг load режима main-config на платформе 8.3.14 и ниже грузит форму целиком, файлы Ext/ вторым списком;
  #157 — предел запуска 90 минут по умолчанию и из настройки контура, «превышен предел N с» в отчёте;
  #170 — хвост /Out при отказе загрузки; main-config без перечня файлов — код 2;
  #171 — шаг bin-files отклоняет добавленные и изменённые Ext/Form.bin и Ext/Interface.bin без --bin-exported;
  #158 — результат привязан к дереву каталога продукта: тяжёлые шаги не повторяются после документального коммита.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]

FAKE_1CV8 = r'''#!/usr/bin/env bash
out=""; res=""; list=""; dump=""; cmd=""
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
	case "${args[i]}" in
		/Out) out="${args[i + 1]}" ;;
		/DumpResult) res="${args[i + 1]}" ;;
		-listFile) list="${args[i + 1]}" ;;
		/DumpCfg) dump="${args[i + 1]}"; cmd=DumpCfg ;;
		/LoadConfigFromFiles) cmd=Load ;;
		/CheckModules) cmd=CheckModules ;;
		/CheckCanApplyConfigurationExtensions) cmd=CheckCanApply ;;
	esac
done
items=""
[[ -n "$list" ]] && items="$(paste -sd'|' "$list")"
printf '%s\t%s\n' "$cmd" "$items" >>"$FAKE_LOG"
case "${FAKE_MODE:-ok}:$cmd" in
	sleep:CheckModules | sleep:DumpCfg) exec sleep 60 ;;
	segv:DumpCfg) exit 139 ;;  # клиент убит SIGSEGV: /Out и /DumpResult не записаны
	strict:Load)
		# Как платформа 8.3.14: путь внутри формы в списке загрузки не принимается.
		if grep -qE '(^|/)(Forms|CommonForms)/[^/]+/Ext/' "$list"; then
			printf 'Загрузка конфигурации из файлов\nНеизвестный объект метаданных Document.Заказ.Form.ФормаДокумента.Ext\n' >"$out"
			echo 1 >"$res"
			exit 1
		fi ;;
esac
[[ -n "$dump" ]] && echo cf >"$dump"
echo 0 >"$res"
exit 0
'''

FAKE_XVFB_RUN = '''#!/usr/bin/env bash
[[ "${1:-}" == -a ]] && shift
exec "$@"
'''

FAKE_VRUNNER = '''#!/usr/bin/env bash
printf 'vrunner\\t%s\\n' "$*" >>"$FAKE_LOG"
'''

DROP_ENV = ("DISPLAY", "WAYLAND_DISPLAY", "EXTENSION_NAME", "EXTENSIONS_PATH", "EXPORT_PATH", "INFOBASE_PATH",
            "INFOBASE_KIND", "PLATFORM_PATH", "PLATFORM_VERSION", "AGENT_LOCKS", "AGENT_HARNESS",
            "GATE_FORBIDDEN_TARGETS", "DEV_ENV_FILE", "LOG_PATH", "RESULT_PATH")
DROP_PREFIX = ("VRUNNER_", "REPOSITORY_", "DESIGNER_", "RELEASE_GATE_", "GIT_")

FORM_MODULE = "src/cf/Documents/Заказ/Forms/ФормаДокумента/Ext/Form/Module.bsl"
OBJECT_MODULE = "src/cf/Documents/Заказ/Ext/ObjectModule.bsl"
COMMON_FORM = "src/cf/CommonForms/Общая/Ext/Form.xml"


class GateCase(unittest.TestCase):
    platform = "8.3.14.1565"
    dev_env_extra = "REPOSITORY_PATH=tcp://srv-1c/repo\nREPOSITORY_USER=agent\n"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.bin = self.tmp / "bin"
        self.platform_dir = self.tmp / "1cv8" / self.platform
        self.log = self.tmp / "fake.log"
        for d in (self.repo, self.bin, self.platform_dir, self.tmp / "tmp"):
            d.mkdir(parents=True)
        for path, text in ((self.platform_dir / "1cv8", FAKE_1CV8), (self.bin / "xvfb-run", FAKE_XVFB_RUN),
                           (self.bin / "vrunner", FAKE_VRUNNER)):
            path.write_text(text, encoding="utf-8")
            path.chmod(0o755)
        shutil.copytree(TOOLS, self.repo / "tools", ignore=shutil.ignore_patterns("*.zip", "__pycache__"))
        self.write(".gitignore", ".dev.env\nout/\n")
        self.write(".dev.env", f"INFOBASE_PATH={self.tmp}/ib\nINFOBASE_KIND=file\nINFOBASE_ROLE=dev\n"
                               f"PLATFORM_PATH={self.platform_dir}\n{self.dev_env_extra}")
        self.env = {k: v for k, v in os.environ.items() if k not in DROP_ENV and not k.startswith(DROP_PREFIX)}
        self.env.update({
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "TMPDIR": str(self.tmp / "tmp"),
            "HOME": str(self.tmp), "FAKE_LOG": str(self.log), "DESIGNER_DISPLAY": ":77",
            "REPOSITORY_PASSWORD_EMPTY": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
        })
        self.git("init", "-q", "-b", "master")
        self.seed()
        self.commit("база")
        self.base = self.git("rev-parse", "HEAD").strip()

    def seed(self):
        self.write("src/cf/Configuration.xml", "<Configuration><Version>1.0.0.1</Version></Configuration>\n")
        self.write("src/cf/Documents/Заказ.xml", "<Document/>\n")
        self.write("src/cf/Documents/Заказ/Forms/ФормаДокумента.xml", "<Form/>\n")
        self.write(FORM_MODULE, "// форма\n")
        self.write(OBJECT_MODULE, "// объект\n")

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args):
        res = subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                              "-c", "core.quotePath=false", *args],
                             cwd=self.repo, env=self.env, capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def run_tool(self, tool, *args, **env):
        return subprocess.run(["bash", f"tools/{tool}", *args], cwd=self.repo, env={**self.env, **env},
                              capture_output=True, text=True, encoding="utf-8", check=False)

    def gate(self, *args, **env):
        res = self.run_tool("release-gate.sh", *args, **env)
        report = self.repo / "out" / "release-gate.json"
        data = json.loads(report.read_text(encoding="utf-8")) if report.exists() else None
        return res, data

    def calls(self, name):
        if not self.log.exists():
            return []
        rows = [line.split("\t", 1) for line in self.log.read_text(encoding="utf-8").splitlines()]
        return [row[1].split("|") if row[1] else [] for row in rows if row[0] == name]

    @staticmethod
    def step(data, name):
        return next(s for s in data["steps"] if s["name"] == name)

    def change_form_and_object(self):
        self.write(FORM_MODULE, "// форма, правка\n")
        self.write(OBJECT_MODULE, "// объект, правка\n")
        self.write("src/cf/CommonForms/Общая.xml", "<CommonForm/>\n")
        self.write(COMMON_FORM, "<Form/>\n")
        self.commit("правка")


class MainConfigLoad(GateCase):
    def test_forms_whole_on_8_3_14(self):
        self.change_form_and_object()
        res, data = self.gate("--load", "--base", self.base, "--files", "src/cf/*", FAKE_MODE="strict")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(data["result"], "PASS")
        self.assertEqual(data["gate_version"], 7)
        self.assertEqual(self.calls("Load"), [
            ["CommonForms/Общая.xml", "Documents/Заказ/Forms/ФормаДокумента.xml"],
            ["Documents/Заказ/Ext/ObjectModule.bsl"],
        ])
        self.assertEqual(len(self.calls("vrunner")), 1, "обновление БД — один раз, после обоих списков")
        load = self.step(data, "load")
        self.assertTrue(load["forms_whole"])
        self.assertEqual(load["platform_version"], "8.3.14.1565")
        self.assertEqual([l["file"] for l in load["load_lists"]],
                         ["out/release-gate/load-list.txt", "out/release-gate/load-list-ext.txt"])
        self.assertEqual(data["sha_head"], self.git("rev-parse", "HEAD").strip())

    def test_old_order_fails_with_out_tail(self):
        """Прежний порядок на такой платформе — отказ; строка отказа платформы видна в отчёте шага (#170)."""
        self.change_form_and_object()
        res, data = self.gate("--load", "--base", self.base, "--files", "src/cf/*",
                              FAKE_MODE="strict", RELEASE_GATE_LOAD_FORMS_WHOLE="0")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        load = self.step(data, "load")
        self.assertEqual(load["status"], "FAIL")
        self.assertFalse(load["forms_whole"])
        tail = "\n".join(load["tail"])
        self.assertIn("хвост /Out", tail)
        self.assertIn("Неизвестный объект метаданных Document.Заказ.Form.ФормаДокумента.Ext", tail)
        self.assertNotIn("/Out: диагностики нет", tail)
        self.assertEqual(self.calls("vrunner"), [], "после отказа загрузки БД не обновляется")

    def test_load_root_adds_configuration_xml(self):
        self.change_form_and_object()
        res, _ = self.gate("--load", "--load-root", "--base", self.base, "--files", "src/cf/*")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("Load")[0], ["CommonForms/Общая.xml", "Configuration.xml",
                                                 "Documents/Заказ/Forms/ФормаДокумента.xml"])

    def test_uncommitted_source_refuses_load(self):
        self.change_form_and_object()
        self.write(OBJECT_MODULE, "// не закоммичено\n")
        res, data = self.gate("--load", "--keep-going", "--base", self.base, "--files", "src/cf/*")
        self.assertEqual(res.returncode, 1)
        self.assertIn("незакоммиченные правки", "\n".join(self.step(data, "load")["tail"]))
        self.assertEqual(self.calls("Load"), [])

    def test_no_files_is_launch_error(self):
        self.change_form_and_object()
        res, data = self.gate("--load", "--base", self.base)
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("не задан перечень файлов задачи", res.stderr)
        self.assertIn(OBJECT_MODULE, res.stderr)
        self.assertIsNone(data, "отчёта нет: гейт не запускался")
        self.assertEqual(self.calls("Load"), [])


class MainConfigLoadModern(GateCase):
    platform = "8.3.27.1859"

    def test_single_list_with_nearest_object_xml(self):
        self.change_form_and_object()
        res, data = self.gate("--load", "--base", self.base, "--files", "src/cf/*")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("Load"), [sorted([
            "CommonForms/Общая.xml", "CommonForms/Общая/Ext/Form.xml",
            "Documents/Заказ.xml", "Documents/Заказ/Ext/ObjectModule.bsl",
            "Documents/Заказ/Forms/ФормаДокумента.xml", "Documents/Заказ/Forms/ФормаДокумента/Ext/Form/Module.bsl",
        ])])
        self.assertFalse(self.step(data, "load")["forms_whole"])
        self.assertEqual((data["timeout_s"], data["timeout_source"]), (21600, "по умолчанию"))


class BinFiles(GateCase):
    FORM_BIN = "src/cf/Documents/Заказ/Forms/Обычная/Ext/Form.bin"
    IFACE_BIN = "src/cf/Interfaces/Общий/Ext/Interface.bin"

    def add_bins(self):
        self.write("src/cf/Documents/Заказ/Forms/Обычная.xml", "<Form/>\n")
        self.write(self.FORM_BIN, "{1}\n")
        self.write("src/cf/Interfaces/Общий.xml", "<Interface/>\n")
        self.write(self.IFACE_BIN, "{2}\n")
        self.write("src/cf/CommonTemplates/Макет/Ext/Template.bin", "данные\n")
        self.commit("bin")

    def test_added_bin_fails(self):
        self.add_bins()
        res, data = self.gate("--base", self.base, "--files", "src/cf/*")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        step = self.step(data, "bin-files")
        self.assertEqual(step["status"], "FAIL")
        self.assertEqual(sorted(step["bin_files"]), sorted([self.FORM_BIN, self.IFACE_BIN]))
        self.assertIn("только выгрузкой из базы", "\n".join(step["tail"]))

    def test_exported_list_passes(self):
        self.add_bins()
        listed = self.tmp / "bin-exported.txt"
        listed.write_text(f"# выгружено владельцем\n{self.FORM_BIN}\nsrc/cf/Interfaces/*\n", encoding="utf-8")
        res, data = self.gate("--base", self.base, "--files", "src/cf/*", "--bin-exported", str(listed))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.step(data, "bin-files")["status"], "PASS")
        self.assertEqual(data["bin_exported"], str(listed))
        self.assertTrue(data["bin_exported_sha256"])

    def test_partial_list_fails(self):
        self.add_bins()
        listed = self.tmp / "bin-exported.txt"
        listed.write_text(f"{self.FORM_BIN}\n", encoding="utf-8")
        res, data = self.gate("--base", self.base, "--files", "src/cf/*", "--bin-exported", str(listed))
        self.assertEqual(res.returncode, 1)
        tail = "\n".join(self.step(data, "bin-files")["tail"])
        self.assertIn(f"ОТКАЗ     {self.IFACE_BIN}", tail)
        self.assertIn(f"ВЫГРУЖЕН  {self.FORM_BIN}", tail)

    def test_no_bin_change_passes(self):
        self.change_form_and_object()
        res, data = self.gate("--base", self.base, "--files", "src/cf/*")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.step(data, "bin-files")["bin_files"], [])


class ExtensionTimeout(GateCase):
    dev_env_extra = "EXTENSION_NAME=Расш1\n"

    def seed(self):
        self.write("src/cfe/Расш1/Configuration.xml", "<Configuration><Version>1.0.0.1</Version></Configuration>\n")
        self.write("src/cfe/Расш1/CommonModules/Расш1_Общий.xml", "<CommonModule/>\n")
        self.write("src/cfe/Расш1/CommonModules/Расш1_Общий/Ext/Module.bsl", "Процедура Тест() Экспорт\nКонецПроцедуры\n")

    def test_default_limit_is_90_minutes(self):
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((data["timeout_s"], data["timeout_source"]), (5400, "по умолчанию"))
        self.assertEqual(self.step(data, "bin-files")["status"], "PASS")
        self.assertEqual([c for c in ("CheckModules", "CheckCanApply", "DumpCfg") if self.calls(c)],
                         ["CheckModules", "CheckCanApply", "DumpCfg"])

    def test_limit_from_contour_setting(self):
        _, data = self.gate(RELEASE_GATE_TIMEOUT="7200")
        self.assertEqual((data["timeout_s"], data["timeout_source"]), (7200, "RELEASE_GATE_TIMEOUT"))
        _, data = self.gate("--timeout", "600", RELEASE_GATE_TIMEOUT="7200")
        self.assertEqual((data["timeout_s"], data["timeout_source"]), (600, "--timeout"))

    def test_exceeded_limit_is_reported(self):
        res, data = self.gate("--timeout", "1", FAKE_MODE="sleep")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        step = self.step(data, "check-modules")
        self.assertEqual(step["status"], "FAIL")
        self.assertEqual(step["timeout_exceeded_s"], 1)
        text = (self.repo / "out" / "release-gate.txt").read_text(encoding="utf-8")
        self.assertIn("превышен предел 1 с: шаг снят по тайм-ауту, результата нет", text)

    def test_bad_limit_is_launch_error(self):
        res, _ = self.gate(RELEASE_GATE_TIMEOUT="полтора часа")
        self.assertEqual(res.returncode, 2)
        self.assertIn("RELEASE_GATE_TIMEOUT", res.stderr)


class ReuseByProductTree(GateCase):
    """#158: коммит вне каталога продукта не требует повторного прогона тяжёлых шагов."""

    dev_env_extra = ExtensionTimeout.dev_env_extra
    seed = ExtensionTimeout.seed

    HEAVY = ("CheckModules", "CheckCanApply", "DumpCfg")

    def heavy_calls(self):
        return [len(self.calls(c)) for c in self.HEAVY]

    def doc_commit(self, text="отметка\n"):
        self.write("openspec/changes/задача/tasks.md", text)
        self.commit("tasks.md")
        return self.git("rev-parse", "HEAD").strip()

    def first_run(self):
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.heavy_calls(), [1, 1, 1])
        self.assertIsNone(data["reused_from"])
        return data

    def test_doc_commit_reuses_heavy_steps(self):
        first = self.first_run()
        head = self.doc_commit()
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.heavy_calls(), [1, 1, 1], "Конфигуратор повторно не запускался")
        self.assertEqual(data["result"], "PASS")
        self.assertEqual(data["sha_head"], head)
        self.assertNotEqual(first["sha_head"], head)
        self.assertEqual(data["product_tree"], first["product_tree"])
        self.assertEqual(data["product_tree"], self.git("rev-parse", "HEAD:src/cfe/Расш1").strip())
        self.assertEqual(data["product_dir"], "src/cfe/Расш1")
        self.assertEqual(data["reused_from"]["sha_head"], first["sha_head"])
        self.assertEqual(data["reused_from"]["steps"], ["check-modules", "check-can-apply", "build-cfe"])
        self.assertEqual(data["cfe_sha256"], first["cfe_sha256"])
        for step in data["steps"]:
            self.assertEqual(bool(step.get("reused")), step["name"] in data["reused_from"]["steps"], step["name"])
        text = (self.repo / "out" / "release-gate.txt").read_text(encoding="utf-8")
        self.assertIn(f"Каталог продукта не менялся с прогона на {first['sha_head']}", text)
        # Второй документальный коммит: исходный прогон остаётся источником.
        self.doc_commit("ещё отметка\n")
        _, data = self.gate()
        self.assertEqual(self.heavy_calls(), [1, 1, 1])
        self.assertEqual(data["reused_from"]["sha_head"], first["sha_head"])

    def test_product_change_runs_everything(self):
        self.first_run()
        self.write("src/cfe/Расш1/CommonModules/Расш1_Общий/Ext/Module.bsl", "Процедура Тест2() Экспорт\nКонецПроцедуры\n")
        self.commit("правка расширения")
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.heavy_calls(), [2, 2, 2])
        self.assertIsNone(data["reused_from"])

    def test_force_runs_everything(self):
        self.first_run()
        self.doc_commit()
        _, data = self.gate("--force")
        self.assertEqual(self.heavy_calls(), [2, 2, 2])
        self.assertIsNone(data["reused_from"])

    def test_failed_run_is_not_reused(self):
        res, _ = self.gate("--timeout", "1", FAKE_MODE="sleep")
        self.assertEqual(res.returncode, 1)
        before = self.heavy_calls()
        self.doc_commit()
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.heavy_calls(), [n + 1 for n in before])
        self.assertIsNone(data["reused_from"])

    def test_missing_build_is_rebuilt(self):
        first = self.first_run()
        Path(first["cfe_path"]).unlink()
        self.doc_commit()
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.heavy_calls(), [1, 1, 2], "проверки взяты из прежнего прогона, сборка — заново")
        self.assertEqual(data["reused_from"]["steps"], ["check-modules", "check-can-apply"])

    def test_dirty_product_dir_is_not_reused(self):
        self.first_run()
        self.doc_commit()
        self.write("src/cfe/Расш1/CommonModules/Расш1_Общий/Ext/Module.bsl", "// не закоммичено\n")
        res, data = self.gate("--keep-going")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(self.heavy_calls(), [2, 2, 2])
        self.assertIsNone(data["reused_from"])

    def test_changed_timeout_changes_command_and_reruns(self):
        self.first_run()
        self.doc_commit()
        _, data = self.gate("--timeout", "600")
        self.assertEqual(self.heavy_calls(), [2, 2, 2], "другая команда шага — прежний результат не подходит")
        self.assertIsNone(data["reused_from"])


class DesignerBatch(GateCase):
    def test_timeout_message(self):
        res = self.run_tool("designer-batch.sh", "--timeout", "1", "--out", str(self.tmp / "o.log"),
                            "--result", str(self.tmp / "o.result"), "--", "/DumpCfg", str(self.tmp / "x.cf"),
                            FAKE_MODE="sleep")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("превышен предел 1 с", res.stdout)
        self.assertIn("хвост /Out: журнал пуст или не записан", res.stdout)

    def test_success_prints_no_tail(self):
        res = self.run_tool("designer-batch.sh", "--out", str(self.tmp / "o.log"), "--result", str(self.tmp / "o.result"),
                            "--", "/DumpCfg", str(self.tmp / "x.cf"))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("/Out: диагностики нет", res.stdout)
        self.assertNotIn("хвост /Out", res.stdout)
        self.assertNotIn("подсказка: код 139", res.stdout)

    def test_segfault_hint(self):
        res = self.run_tool("designer-batch.sh", "--out", str(self.tmp / "o.log"), "--result", str(self.tmp / "o.result"),
                            "--", "/DumpCfg", str(self.tmp / "x.cf"), FAKE_MODE="segv")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("сигнал 1, код возврата: 139", res.stdout)
        self.assertIn("хвост /Out: журнал пуст или не записан", res.stdout)
        self.assertIn("подсказка: код 139", res.stdout)
        self.assertIn("journalctl -k | grep segfault", res.stdout)
        self.assertIn("ВЕРДИКТ: не прошло", res.stdout)


class StandardsStep(GateCase):
    """#191: шаг check-1c-standards — новые к базе блокирующие находки валят гейт, прежние и предупреждения нет."""

    dev_env_extra = ExtensionTimeout.dev_env_extra
    seed = ExtensionTimeout.seed  # в базе — экспортная процедура без описания: прежняя находка
    MODULE = "src/cfe/Расш1/CommonModules/Расш1_Общий/Ext/Module.bsl"

    def branch(self, body):
        self.git("checkout", "-q", "-b", "task")
        self.write(self.MODULE, f"Процедура Тест() Экспорт\n{body}КонецПроцедуры\n")
        self.commit("правка")

    def step_log(self):
        return (self.repo / "out" / "release-gate" / "check-1c-standards.log").read_text(encoding="utf-8")

    def test_new_blocking_finding_fails(self):
        self.branch('\tСообщить("x");\n')
        res, data = self.gate()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        step = self.step(data, "check-1c-standards")
        self.assertEqual(step["status"], "FAIL")
        self.assertIn(f"--base {self.base}", step["command"])
        log = self.step_log()
        self.assertIn("ERROR DeprecatedMessage CommonModules/Расш1_Общий/Ext/Module.bsl:2", log)
        self.assertNotIn("PublicMethodsDescription", log)
        self.assertEqual(self.calls("CheckModules"), [])

    def test_old_finding_and_new_warning_pass(self):
        self.branch("\tКод = Ссылка.Код;\n")
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.step(data, "check-1c-standards")["status"], "PASS")
        self.assertIn("WARNING ReadingAttributeFromDatabase", self.step_log())

    def test_suppressed_with_reason_passes(self):
        self.branch('\tСообщить("x"); // check-1c:ignore DeprecatedMessage — обычная форма, окно сообщений\n')
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("SUPPRESSED DeprecatedMessage", self.step_log())


class StandardsStepMainConfig(GateCase):
    """#191: тот же шаг в режиме main-config — сравнение с --base."""

    def test_new_blocking_finding_fails(self):
        self.write(OBJECT_MODULE, "Процедура П()\n\tПерейти ~М;\n\t~М:\nКонецПроцедуры\n")
        self.commit("правка")
        res, data = self.gate("--base", self.base, "--files", "src/cf/*")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self.step(data, "check-1c-standards")["status"], "FAIL")
        log = (self.repo / "out" / "release-gate" / "check-1c-standards.log").read_text(encoding="utf-8")
        self.assertIn("ERROR UsingGoto Documents/Заказ/Ext/ObjectModule.bsl:2", log)

    def test_comment_only_change_passes_the_step(self):
        self.change_form_and_object()
        _, data = self.gate("--base", self.base, "--files", "src/cf/*")
        self.assertEqual(self.step(data, "check-1c-standards")["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
