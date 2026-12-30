#!/usr/bin/env python3
"""Сквозная проверка tools/release-gate.sh и tools/designer-batch.sh с поддельным Конфигуратором.

Платформа 1С не нужна: вместо 1cv8 — скрипт, который записывает полученные ключи и списки загрузки и отвечает
как платформа (успех, отказ «Неизвестный объект метаданных … Form.<Имя>.Ext» на пути внутри формы, зависание).
Проверяется:
  #156 — шаг load режима main-config на платформе 8.3.14 и ниже грузит форму целиком, файлы Ext/ вторым списком;
  #157 — предел запуска 90 минут по умолчанию и из настройки контура, «превышен предел N с» в отчёте;
  #170 — хвост /Out при отказе загрузки; main-config без перечня файлов — код 2;
  #171 — шаг bin-files отклоняет добавленные и изменённые Ext/Form.bin и Ext/Interface.bin без --bin-exported;
  #158 — результат привязан к дереву каталога продукта: тяжёлые шаги не повторяются после документального коммита;
  #196 — промежуточный прогон --quick, сверка отчёта --verify-report, пропуск проверки модулей неизменённого расширения;
  файл выгрузки designer-batch.sh: старый, пустой или не созданный файл не сходит за результат запуска;
  #198 — гейт по изменению --delta: состав режимов /CheckModules по изменениям от последнего полного гейта,
         отказ на изменении метаданных, строгая сверка для релиза --verify-report --release;
  учётка загрузки vrunner вне agent-run: тот же источник, что у designer-batch.sh, и ib_user_source в отчёте.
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
		/LoadExternalDataProcessorOrReportFromFiles) dump="${args[i + 2]}"; cmd=BuildEpf ;;
		/LoadConfigFromFiles) cmd=Load ;;
		/CheckModules) cmd=CheckModules ;;
		/CheckCanApplyConfigurationExtensions) cmd=CheckCanApply ;;
	esac
done
items=""
[[ -n "$list" ]] && items="$(paste -sd'|' "$list")"
printf '%s\t%s\n' "$cmd" "$items" >>"$FAKE_LOG"
if [[ "$cmd" == CheckModules ]]; then
	modes=""
	for a in "${args[@]}"; do
		case "$a" in -ThinClient | -WebClient | -Server | -ExternalConnection | -ThickClientManagedApplication) modes+="${modes:+|}$a" ;; esac
	done
	printf 'CheckModulesModes\t%s\n' "$modes" >>"$FAKE_LOG"
fi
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
# Замечания /CheckModules из файла теста: как платформа, код 1 и строки в /Out; у второй проверки /Out не пуст.
[[ "$cmd" == CheckCanApply && -n "${FAKE_FINDINGS:-}" ]] && echo "Ошибок не обнаружено" >"$out"
if [[ "$cmd" == CheckModules && -n "${FAKE_FINDINGS:-}" ]]; then
	cat "$FAKE_FINDINGS" >"$out"
	echo 1 >"$res"
	exit 1
fi
# Успех платформы без годного файла: не записан, пустой или под другим расширением.
case "${FAKE_MODE:-ok}" in
	nofile) dump="" ;;
	empty) : >"$dump"; dump="" ;;
	rename) dump="${dump%.*}.erf" ;;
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
printf 'vrunner_user\\t%s|%s\\n' "${VRUNNER_DBUSER-нет}" "${VRUNNER_DBPWD-нет}" >>"$FAKE_LOG"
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
        self.assertEqual(data["gate_version"], 9)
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



class LoadUser(GateCase):
    """Учётка шага load: VRUNNER_DBUSER, иначе DESIGNER_IB_USER, IB_USER из .dev.env, IB_USER из окружения."""
    platform = "8.3.27.1859"

    def setUp(self):
        super().setUp()
        for name in ("IB_USER", "IB_PASSWORD"):
            self.env.pop(name, None)
        self.change_form_and_object()

    def check_user(self, user, password, source, dev_env="", **env):
        path = self.repo / ".dev.env"
        path.write_text(path.read_text(encoding="utf-8") + dev_env, encoding="utf-8")
        res, data = self.gate("--load", "--base", self.base, "--files", "src/cf/*", **env)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("vrunner_user"), [[user, password]])
        self.assertEqual(data["ib_user_source"], source)
        return data

    def test_dev_env_wins_over_environment(self):
        data = self.check_user("из-файла", "секрет-1", "IB_USER", "IB_USER=из-файла\nIB_PASSWORD=секрет-1\n",
                               IB_USER="из-окружения", IB_PASSWORD="секрет-2")
        self.assertNotIn("секрет", json.dumps(data, ensure_ascii=False), "пароль в отчёт не пишется")

    def test_environment_when_not_in_dev_env(self):
        self.check_user("из-окружения", "п", "IB_USER", IB_USER="из-окружения", IB_PASSWORD="п")

    def test_agent_run_user_is_kept(self):
        self.check_user("агент", "п", "VRUNNER_DBUSER", "IB_USER=из-файла\n", VRUNNER_DBUSER="агент", VRUNNER_DBPWD="п")

    def test_designer_user(self):
        self.check_user("разовый", "", "DESIGNER_IB_USER", "IB_USER=из-файла\nIB_PASSWORD=п\n",
                        DESIGNER_IB_USER_SET="1", DESIGNER_IB_USER="разовый")

    def test_no_user_leaves_vrunner_env_untouched(self):
        self.check_user("нет", "нет", "не задан")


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


class QuickRun(GateCase):
    """#196: промежуточный прогон — быстрые шаги и /CheckModules в сокращённом составе; для сдачи не принимается."""

    dev_env_extra = ExtensionTimeout.dev_env_extra
    seed = ExtensionTimeout.seed
    MODULE = "src/cfe/Расш1/CommonModules/Расш1_Общий/Ext/Module.bsl"
    FULL_MODES = ["-ThinClient", "-WebClient", "-Server", "-ExternalConnection", "-ThickClientManagedApplication"]

    def setUp(self):
        super().setUp()
        self.git("checkout", "-q", "-b", "task")
        self.write(self.MODULE, "Процедура Тест() Экспорт\n\tКод = Ссылка.Код;\nКонецПроцедуры\n")
        self.commit("правка расширения")

    def quick(self, *args, **env):
        res = self.run_tool("release-gate.sh", "--quick", *args, **env)
        report = self.repo / "out" / "release-gate-quick.json"
        return res, json.loads(report.read_text(encoding="utf-8")) if report.exists() else None

    def verify(self, *args):
        return self.run_tool("release-gate.sh", "--verify-report", *args)

    def test_quick_runs_fast_steps_and_reduced_modes(self):
        res, data = self.quick("--load")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((data["result"], data["quick"], data["gate_version"]), ("PASS", True, 9))
        self.assertEqual([s["name"] for s in data["steps"]],
                         ["clean-tree", "conflict-markers", "check-bsl-calls", "bin-files", "check-1c-standards",
                          "load", "check-modules"])
        self.assertEqual(self.calls("CheckModulesModes"), [["-ThinClient", "-Server"]])
        self.assertEqual(data["quick_check_modes"], "-ThinClient -Server")
        self.assertEqual([c for c in ("CheckCanApply", "DumpCfg") if self.calls(c)], [], "сборки и check-can-apply нет")
        self.assertEqual(len(self.calls("vrunner")), 2, "загрузка расширения и обновление БД")
        self.assertEqual((data["cfe_path"], data["cfe_sha256"]), ("", ""))
        for name in ("check-can-apply", "build-cfe", "sha256", "contains-main", "version"):
            self.assertIn(name, data["not_run"])
        text = (self.repo / "out" / "release-gate-quick.txt").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("release-gate --quick: PASS\nПРОМЕЖУТОЧНЫЙ ПРОГОН: для сдачи в review"), text)
        self.assertFalse((self.repo / "out" / "release-gate.json").exists(), "отчёт полного гейта не создаётся")

    def test_quick_modes_from_project_setting(self):
        res, data = self.quick(RELEASE_GATE_QUICK_CHECK_MODES="-Server -ThickClientManagedApplication")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("CheckModulesModes"), [["-Server", "-ThickClientManagedApplication"]])
        self.assertEqual(data["quick_check_modes"], "-Server -ThickClientManagedApplication")

    def test_quick_mode_outside_full_set_is_launch_error(self):
        res, data = self.quick(RELEASE_GATE_QUICK_CHECK_MODES="-Server -ThickClientOrdinaryApplication")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("RELEASE_GATE_QUICK_CHECK_MODES", res.stderr)
        self.assertIsNone(data)

    def test_quick_rejects_release_keys(self):
        for key in (["--baseline"], ["--cfe", str(self.tmp / "x.cfe")], ["--demo-bases", "demo"]):
            res, _ = self.quick(*key)
            self.assertEqual(res.returncode, 2, key)
            self.assertIn("--quick не совмещается", res.stderr)
        self.assertEqual(self.calls("CheckModules"), [])

    def test_full_gate_without_key_is_unchanged(self):
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("CheckModulesModes"), [self.FULL_MODES])
        self.assertEqual((data["quick"], data["not_run"], data["skipped_steps"]), (False, [], []))
        self.assertIsNone(data["delta"], "без --delta отчёт — обычный полный гейт")
        self.assertEqual([s["name"] for s in data["steps"]],
                         ["clean-tree", "contains-main", "conflict-markers", "version", "check-bsl-calls", "bin-files",
                          "check-1c-standards", "check-modules", "check-can-apply", "build-cfe", "sha256"])
        self.assertTrue((self.repo / "out" / "release-gate.txt").read_text(encoding="utf-8").startswith("release-gate: PASS\n"))

    def test_quick_report_is_rejected_for_delivery(self):
        res, _ = self.quick()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        # Полного отчёта нет: сверка по умолчанию говорит об этом и называет промежуточный.
        res = self.verify()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("промежуточный out/release-gate-quick.json", res.stderr)
        # Промежуточный отчёт, переданный явно, отклоняется.
        res = self.verify("out/release-gate-quick.json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("НЕДЕЙСТВИТЕЛЕН", res.stdout)
        self.assertIn("отчёт промежуточный (--quick)", res.stdout)

    def test_quick_does_not_touch_or_feed_full_report(self):
        res, full = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        res, _ = self.quick()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(json.loads((self.repo / "out" / "release-gate.json").read_text(encoding="utf-8")), full)
        self.assertEqual(self.verify().returncode, 0)
        # После промежуточного PASS полный гейт выполняет свои шаги сам: из промежуточного отчёта ничего не берётся.
        (self.repo / "out" / "release-gate.json").unlink()
        before = len(self.calls("CheckModules"))
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIsNone(data["reused_from"])
        self.assertEqual(len(self.calls("CheckModules")), before + 1)
        self.assertEqual(self.calls("CheckModulesModes")[-1], self.FULL_MODES)

    def test_quick_compares_with_full_baseline_as_subset(self):
        """Базовая линия снята в пяти режимах; в промежуточном прогоне новая строка — та, которой в ней нет."""
        old = "{ОбщийМодуль.Сосед.Модуль(5,1)}: Переменная не определена (Старая)"
        findings = self.tmp / "findings.txt"
        findings.write_text(old + "\n", encoding="utf-8")
        self.git("checkout", "-q", "master")
        res = self.run_tool("release-gate.sh", "--baseline", "--base", "master", FAKE_FINDINGS=str(findings))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.git("checkout", "-q", "task")
        res, data = self.quick("--base", "master", FAKE_FINDINGS=str(findings))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.step(data, "check-modules")["status"], "PASS")
        findings.write_text(old + "\n{ОбщийМодуль.Расш1_Общий.Модуль(2,1)}: Переменная не определена (Новая)\n", encoding="utf-8")
        res, data = self.quick("--base", "master", "--force", FAKE_FINDINGS=str(findings))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("Переменная не определена (Новая)", "\n".join(self.step(data, "check-modules")["tail"]))


class QuickRunMainConfig(GateCase):
    """#196: промежуточный прогон в режиме main-config — быстрые шаги и загрузка, без полной проверки и сборки."""

    platform = "8.3.27.1859"

    def test_quick_skips_full_check_and_build(self):
        self.change_form_and_object()
        res = self.run_tool("release-gate.sh", "--quick", "--load", "--base", self.base, "--files", "src/cf/*",
                            RELEASE_GATE_FULL_CHECK="1", RELEASE_GATE_CHECK_MODES="-ThinClient -Server")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads((self.repo / "out" / "release-gate-quick.json").read_text(encoding="utf-8"))
        self.assertEqual((data["result"], data["quick"], data["full_check"]), ("PASS", True, False))
        self.assertEqual([s["name"] for s in data["steps"]],
                         ["clean-tree", "base", "conflict-markers", "diff-scope", "patch", "check-bsl-calls", "bin-files",
                          "check-1c-standards", "load"])
        self.assertEqual(self.calls("CheckModules"), [])
        self.assertEqual(len(self.calls("Load")), 1)
        self.assertEqual(self.step(data, "load")["load_lists"][0]["file"], "out/release-gate-quick/load-list.txt")
        res = self.run_tool("release-gate.sh", "--quick", "--full-check", "--base", self.base, "--files", "src/cf/*")
        self.assertEqual(res.returncode, 2)
        self.assertIn("--quick не совмещается с --full-check", res.stderr)


class VerifyReport(GateCase):
    """#196: отчёт полного гейта действителен для головы, пока каталог продукта не менялся."""

    dev_env_extra = ExtensionTimeout.dev_env_extra
    seed = ExtensionTimeout.seed
    MODULE = "src/cfe/Расш1/CommonModules/Расш1_Общий/Ext/Module.bsl"

    def setUp(self):
        super().setUp()
        res, self.report = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.gate_sha = self.report["sha_head"]

    def verify(self, *args):
        return self.run_tool("release-gate.sh", "--verify-report", *args)

    def test_same_head_is_valid(self):
        res = self.verify()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(f"Отчёт гейта действителен для {self.gate_sha}", res.stdout)

    def test_doc_commit_keeps_report_valid(self):
        self.write("docs/заметка.md", "документация\n")
        self.write("openspec/changes/задача/tasks.md", "- [x] сделано\n")
        self.commit("документация")
        head = self.git("rev-parse", "HEAD").strip()
        calls = len(self.calls("CheckModules"))
        res = self.verify()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(f"Отчёт гейта действителен для {head}", res.stdout)
        self.assertIn(f"Гейт шёл на {self.gate_sha}; после него коммитов: 1", res.stdout)
        self.assertEqual(len(self.calls("CheckModules")), calls, "сверка ничего не запускает")

    def test_module_change_invalidates_report(self):
        self.write(self.MODULE, "Процедура Тест() Экспорт\n\tА = 1;\nКонецПроцедуры\n")
        self.commit("правка модуля после гейта")
        res = self.verify()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("НЕДЕЙСТВИТЕЛЕН", res.stdout)
        self.assertIn("каталог src/cfe/Расш1 менялся после гейта", res.stdout)
        self.assertIn("изменён: " + self.MODULE, res.stdout)
        # Сверка с коммитом гейта (--head) по-прежнему проходит: отчёт привязан к нему.
        self.assertEqual(self.verify("--head", self.gate_sha).returncode, 0)

    def test_uncommitted_module_change_invalidates_report(self):
        self.write(self.MODULE, "// не закоммичено\n")
        res = self.verify()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("незакоммиченные правки", res.stdout)

    def test_failed_report_is_rejected(self):
        res, _ = self.gate("--force", "--timeout", "1", FAKE_MODE="sleep")
        self.assertEqual(res.returncode, 1)
        res = self.verify()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("итог гейта — FAIL", res.stdout)

    def test_missing_report_is_launch_error(self):
        res = self.verify(str(self.tmp / "нет.json"))
        self.assertEqual(res.returncode, 2)
        self.assertIn("Нет отчёта гейта", res.stderr)

    def test_report_file_and_head_given_explicitly(self):
        """Архитектор сверяет копию отчёта агента с головой PR в своём клоне."""
        copy = self.tmp / "evidence.json"
        shutil.copy(self.repo / "out" / "release-gate.json", copy)
        shutil.rmtree(self.repo / "out")
        self.write("README.md", "документация\n")
        self.commit("документация")
        res = self.verify(str(copy), "--head", "HEAD")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class SkipUnchangedExtension(GateCase):
    """#196: check-modules расширения не запускается, когда расширение к базе не менялось, — и это не PASS шага."""

    dev_env_extra = ExtensionTimeout.dev_env_extra

    def seed(self):
        ExtensionTimeout.seed(self)
        self.write("src/cf/Configuration.xml", "<Configuration><Version>1.0.0.1</Version></Configuration>\n")
        self.write(OBJECT_MODULE, "// объект\n")

    def main_config_only_change(self):
        self.git("checkout", "-q", "-b", "task")
        self.write(OBJECT_MODULE, "// объект, правка основной конфигурации\n")
        self.commit("правка основной конфигурации")

    def test_skipped_with_project_setting(self):
        self.main_config_only_change()
        res, data = self.gate(RELEASE_GATE_SKIP_UNCHANGED_EXTENSION="1")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        step = self.step(data, "check-modules")
        self.assertEqual((step["status"], step["skip_ok"]), ("SKIPPED", True))
        self.assertIn("расширение не менялось", step["skip_reason"])
        self.assertEqual(data["result"], "PASS")
        self.assertEqual([s["name"] for s in data["skipped_steps"]], ["check-modules"])
        self.assertTrue(data["skip_unchanged_extension"])
        self.assertEqual(self.calls("CheckModules"), [])
        self.assertEqual(len(self.calls("CheckCanApply")), 1, "остальные шаги полного гейта выполняются")
        text = (self.repo / "out" / "release-gate.txt").read_text(encoding="utf-8")
        self.assertIn("[SKIPPED] check-modules", text)
        self.assertIn("пропущен: расширение не менялось", text)
        res = self.run_tool("release-gate.sh", "--verify-report")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("Шаг check-modules не выполнялся: расширение не менялось", res.stdout)
        # #198: строгая сверка для релиза отчёт с невыполненным шагом не принимает.
        res = self.run_tool("release-gate.sh", "--verify-report", "--release")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("шаги не выполнялись — check-modules", res.stdout)

    def test_key_is_same_as_setting(self):
        self.main_config_only_change()
        _, data = self.gate("--skip-unchanged-extension")
        self.assertEqual(self.step(data, "check-modules")["status"], "SKIPPED")

    def test_not_skipped_by_default(self):
        self.main_config_only_change()
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.step(data, "check-modules")["status"], "PASS")
        self.assertEqual(len(self.calls("CheckModules")), 1)
        self.assertEqual(data["skipped_steps"], [])

    def test_not_skipped_when_extension_changed(self):
        self.main_config_only_change()
        self.write("src/cfe/Расш1/CommonModules/Расш1_Общий/Ext/Module.bsl", "Процедура Тест() Экспорт\n\tКод = Ссылка.Код;\nКонецПроцедуры\n")
        self.commit("правка расширения")
        _, data = self.gate(RELEASE_GATE_SKIP_UNCHANGED_EXTENSION="1")
        self.assertEqual(self.step(data, "check-modules")["status"], "PASS")
        self.assertEqual(len(self.calls("CheckModules")), 1)

    def test_not_skipped_without_base(self):
        """Основной ветки нет и --base не задан: сравнивать не с чем — шаг выполняется."""
        self.git("branch", "-q", "-m", "master", "work")
        res, data = self.gate("--keep-going", RELEASE_GATE_SKIP_UNCHANGED_EXTENSION="1")
        self.assertEqual(self.step(data, "check-modules")["status"], "PASS")
        self.assertEqual(len(self.calls("CheckModules")), 1)

    def test_quick_skips_without_setting(self):
        self.main_config_only_change()
        res = self.run_tool("release-gate.sh", "--quick")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads((self.repo / "out" / "release-gate-quick.json").read_text(encoding="utf-8"))
        self.assertEqual(self.step(data, "check-modules")["status"], "SKIPPED")
        self.assertEqual(self.calls("CheckModules"), [])


def common_module_xml(name, client=False, server=True, server_call=False):
    flag = lambda value: "true" if value else "false"
    return (f"<MetaDataObject><CommonModule><Properties><Name>{name}</Name><Synonym><v8:item>{name}</v8:item></Synonym>"
            f"<Global>false</Global><ClientManagedApplication>{flag(client)}</ClientManagedApplication>"
            f"<Server>{flag(server)}</Server><ExternalConnection>true</ExternalConnection>"
            f"<ClientOrdinaryApplication>true</ClientOrdinaryApplication><ServerCall>{flag(server_call)}</ServerCall>"
            "<Privileged>false</Privileged></Properties></CommonModule></MetaDataObject>\n")


class DeltaRun(GateCase):
    # #198: гейт по изменению — после полного гейта /CheckModules повторяется только там, где изменённые модули компилируются.

    dev_env_extra = ExtensionTimeout.dev_env_extra
    EXT = "src/cfe/Расш1"
    SERVER = f"{EXT}/CommonModules/Расш1_Общий/Ext/Module.bsl"
    SERVER_XML = f"{EXT}/CommonModules/Расш1_Общий.xml"
    CLIENT = f"{EXT}/CommonModules/Расш1_ОбщийКлиент/Ext/Module.bsl"
    SERVER_CALL = f"{EXT}/CommonModules/Расш1_ОбщийВызовСервера/Ext/Module.bsl"
    FORM = f"{EXT}/CommonForms/Расш1_Форма/Ext/Form/Module.bsl"
    FORM_XML = f"{EXT}/CommonForms/Расш1_Форма/Ext/Form.xml"
    OBJECT = f"{EXT}/DataProcessors/Расш1_Обработка/Ext/ObjectModule.bsl"
    HTTP = f"{EXT}/HTTPServices/Расш1_Сервис/Ext/Module.bsl"
    FULL_MODES = ["-ThinClient", "-WebClient", "-Server", "-ExternalConnection", "-ThickClientManagedApplication"]
    SERVER_MODES = ["-Server", "-ExternalConnection", "-ThickClientManagedApplication"]
    FULL_STEPS = ["clean-tree", "contains-main", "conflict-markers", "version", "check-bsl-calls", "bin-files",
                  "check-1c-standards", "check-modules", "check-can-apply", "build-cfe", "sha256"]

    def seed(self):
        self.write(f"{self.EXT}/Configuration.xml", "<Configuration><Version>1.0.0.1</Version></Configuration>\n")
        self.write(self.SERVER_XML, common_module_xml("Расш1_Общий"))
        self.write(f"{self.EXT}/CommonModules/Расш1_ОбщийКлиент.xml", common_module_xml("Расш1_ОбщийКлиент", client=True, server=False))
        self.write(f"{self.EXT}/CommonModules/Расш1_ОбщийВызовСервера.xml",
                   common_module_xml("Расш1_ОбщийВызовСервера", server_call=True))
        for path in (self.SERVER, self.CLIENT, self.SERVER_CALL, self.OBJECT, self.HTTP):
            self.write(path, self.body())
        self.write(self.FORM, "&НаКлиенте\n" + self.body())
        self.write(self.FORM_XML, "<Form/>\n")

    @staticmethod
    def body(lines=0):
        return "Процедура Тест()\n" + "".join(f"\tА = {n};\n" for n in range(lines)) + "КонецПроцедуры\n"

    def setUp(self):
        super().setUp()
        self.git("checkout", "-q", "-b", "task")
        res, self.full = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("CheckModulesModes"), [self.FULL_MODES])
        self.full_sha = self.full["sha_head"]
        self.edits = 0

    def edit(self, *paths):
        self.edits += 1
        for path in paths:
            prefix = "&НаКлиенте\n" if path == self.FORM else ""
            self.write(path, prefix + self.body(self.edits))
        self.commit(f"правка {self.edits}")
        return self.git("rev-parse", "HEAD").strip()

    def delta(self, *args, **env):
        return self.gate("--delta", *args, **env)

    def verify(self, *args, **env):
        return self.run_tool("release-gate.sh", "--verify-report", *args, **env)

    def assert_reduced(self, res, data, head):
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((data["result"], data["gate_version"], data["sha_head"]), ("PASS", 9, head))
        self.assertTrue(data["delta"]["reduced"])
        self.assertEqual(data["delta"]["check_modes"], " ".join(self.SERVER_MODES))
        self.assertEqual(data["delta"]["full_check_modes"], " ".join(self.FULL_MODES))
        self.assertEqual(self.calls("CheckModulesModes")[-1], self.SERVER_MODES)
        self.assertEqual([s["name"] for s in data["steps"]], self.FULL_STEPS, "остальные шаги — как в полном гейте")

    def test_server_common_module_skips_thin_and_web_client(self):
        head = self.edit(self.SERVER)
        res, data = self.delta()
        self.assert_reduced(res, data, head)
        delta = data["delta"]
        self.assertEqual((delta["full_gate"]["sha_head"], delta["full_gate"]["product_tree"]),
                         (self.full_sha, self.full["product_tree"]))
        self.assertEqual(delta["previous"], {"sha_head": self.full_sha, "finished_at": self.full["finished_at"], "delta": False})
        self.assertEqual([(c["path"], c["status"], c["kind"], c["modes"]) for c in delta["changed"]],
                         [(self.SERVER, "M", "общий модуль, серверный", self.SERVER_MODES)])
        self.assertIn("-ThinClient -WebClient", delta["reason"])
        self.assertTrue(data["cfe_sha256"], "сборка и контрольная сумма выполняются")
        self.assertEqual(len(self.calls("CheckCanApply")), 2)
        text = (self.repo / "out" / "release-gate.txt").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("release-gate --delta: PASS\nПРОГОН ПО ИЗМЕНЕНИЮ"), text)
        self.assertIn(f"Полный гейт: {self.full_sha}", text)
        self.assertIn(f"M {self.SERVER} — общий модуль, серверный", text)

    def test_object_module_keeps_thick_client(self):
        head = self.edit(self.OBJECT)
        res, data = self.delta()
        self.assert_reduced(res, data, head)
        self.assertEqual(data["delta"]["changed"][0]["kind"], "модуль объекта")

    def test_client_flag_module_runs_all_modes_as_full_gate(self):
        self.edit(self.SERVER, self.CLIENT)
        res, data = self.delta()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("CheckModulesModes")[-1], self.FULL_MODES)
        self.assertFalse(data["delta"]["reduced"])
        self.assertIn("клиент управляемого приложения", data["delta"]["reason"])
        text = (self.repo / "out" / "release-gate.txt").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("release-gate: PASS\nЗапрошен прогон по изменению (--delta), выполнен полный гейт"), text)
        # Это полный гейт: строгая сверка для релиза его принимает.
        res = self.verify("--release")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_form_module_runs_all_modes(self):
        self.edit(self.FORM)
        res, data = self.delta()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("CheckModulesModes")[-1], self.FULL_MODES)
        self.assertEqual((data["delta"]["reduced"], data["delta"]["changed"][0]["kind"]), (False, "модуль формы"))

    def test_unconfirmed_kinds_run_all_modes(self):
        for path, kind in ((self.SERVER_CALL, "общий модуль, вызов сервера"), (self.HTTP, "модуль HTTP- или веб-сервиса")):
            self.edit(path)
            res, data = self.delta()
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertEqual(self.calls("CheckModulesModes")[-1], self.FULL_MODES, kind)
            self.assertEqual((data["delta"]["reduced"], data["delta"]["changed"][0]["kind"]), (False, kind))

    def assert_refused(self, res, *expected):
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("--delta: нужен полный гейт", res.stderr)
        for text in expected:
            self.assertIn(text, res.stderr)
        self.assertEqual(len(self.calls("CheckModules")), 1, "отказ — до любых шагов")
        report = json.loads((self.repo / "out" / "release-gate.json").read_text(encoding="utf-8"))
        self.assertEqual(report, self.full, "прежний отчёт остаётся на месте")

    def test_metadata_change_is_refused(self):
        self.write(self.FORM_XML, "<Form><Item/></Form>\n")
        self.write(self.SERVER, self.body(1))
        self.commit("форма")
        res, _ = self.delta()
        self.assert_refused(res, f"M {self.FORM_XML} — изменены метаданные")
        self.assertNotIn(self.SERVER + " —", res.stderr)

    def test_added_and_deleted_module_is_refused(self):
        added = f"{self.EXT}/DataProcessors/Расш1_Обработка/Ext/ManagerModule.bsl"
        self.write(added, self.body())
        self.commit("новый модуль")
        res, _ = self.delta()
        self.assert_refused(res, f"A {added} — файл модуля добавлен")
        self.git("rm", "-q", added, self.OBJECT)
        self.commit("удалён модуль")
        res, _ = self.delta()
        self.assert_refused(res, f"D {self.OBJECT} — файл модуля удалён")

    def test_module_flags_change_is_refused(self):
        self.write(self.SERVER_XML, common_module_xml("Расш1_Общий", client=True))
        self.write(self.SERVER, self.body(1))
        self.commit("флаги модуля")
        res, _ = self.delta()
        self.assert_refused(res, f"M {self.SERVER_XML} — изменены метаданные")

    def test_modes_are_union_of_changes_since_last_full_gate(self):
        # Серия мелких правок не накапливает непроверенное: режимы считаются от последнего ПОЛНОГО гейта.
        second = self.edit(self.SERVER)
        res, data = self.delta()
        self.assert_reduced(res, data, second)
        third = self.edit(self.OBJECT)
        res, data = self.delta()
        self.assert_reduced(res, data, third)
        self.assertEqual(data["delta"]["full_gate"]["sha_head"], self.full_sha, "опора — полный гейт, не прошлый прогон")
        self.assertEqual(data["delta"]["previous"]["sha_head"], second)
        self.assertTrue(data["delta"]["previous"]["delta"])
        self.assertEqual(sorted(c["path"] for c in data["delta"]["changed"]), sorted([self.SERVER, self.OBJECT]))
        # Клиентский модуль после двух серверных правок: полный состав на объединении, новый отчёт — полный гейт.
        fourth = self.edit(self.CLIENT)
        res, data = self.delta()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("CheckModulesModes")[-1], self.FULL_MODES)
        self.assertFalse(data["delta"]["reduced"])
        self.assertEqual(len(data["delta"]["changed"]), 3)
        # Следующий прогон по изменению опирается уже на него.
        fifth = self.edit(self.SERVER)
        res, data = self.delta()
        self.assert_reduced(res, data, fifth)
        self.assertEqual(data["delta"]["full_gate"]["sha_head"], fourth)
        self.assertEqual([c["path"] for c in data["delta"]["changed"]], [self.SERVER])

    def test_metadata_change_after_delta_is_refused_from_full_gate(self):
        self.edit(self.SERVER)
        res, _ = self.delta()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.write(self.SERVER_XML, common_module_xml("Расш1_Общий", client=True))
        self.commit("флаги модуля")
        res, _ = self.delta()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn(f"M {self.SERVER_XML} — изменены метаданные", res.stderr)
        self.assertIn(f"после полного гейта на {self.full_sha}", res.stderr)

    def test_doc_commit_after_delta_reuses_heavy_steps(self):
        self.edit(self.SERVER)
        res, first = self.delta()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        calls = len(self.calls("CheckModules"))
        self.write("docs/заметка.md", "документация\n")
        self.commit("документация")
        res, data = self.delta()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(len(self.calls("CheckModules")), calls, "Конфигуратор повторно не запускался")
        self.assertTrue(data["delta"]["reduced"])
        self.assertEqual(data["reused_from"]["sha_head"], first["sha_head"])
        # Без --delta после прогона по изменению — полный гейт во всех режимах, ничего не переносится.
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.calls("CheckModulesModes")[-1], self.FULL_MODES)
        self.assertIsNone(data["delta"])
        self.assertIsNone(data["reused_from"])

    def test_unchanged_product_is_plain_gate(self):
        self.write("docs/заметка.md", "документация\n")
        self.commit("документация")
        res, data = self.delta()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("после полного гейта не менялся", res.stdout)
        self.assertIsNone(data["delta"])
        self.assertEqual(len(self.calls("CheckModules")), 1)

    def test_release_verification_rejects_delta_report(self):
        head = self.edit(self.SERVER)
        res, _ = self.delta()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        # По умолчанию приёмка задачи — релиз: отчёт прогона по изменению не принимается.
        res = self.verify()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("отчёт прогона по изменению (--delta)", res.stdout)
        self.assertIn("RELEASE_GATE_ACCEPTANCE=task", res.stdout)
        # Проект объявил, что приёмка задачи — не релиз: принимается, состав режимов пересчитан по git.
        res = self.verify(RELEASE_GATE_ACCEPTANCE="task")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(f"Отчёт гейта действителен для {head}: прогон по изменению (--delta)", res.stdout)
        self.assertIn("Для релиза НЕ годится", res.stdout)
        # Строгая сверка для релиза отклоняет его при любой настройке.
        res = self.verify("--release", RELEASE_GATE_ACCEPTANCE="task")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("Сверка строгая (--release)", res.stdout)
        res = self.verify(RELEASE_GATE_ACCEPTANCE="иногда")
        self.assertEqual(res.returncode, 2)
        # Полный гейт на той же голове — годится для релиза.
        res, data = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        res = self.verify("--release")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("отчёт годится для релиза", res.stdout)

    def test_verification_recomputes_modes_from_git(self):
        # Отчёт, в котором состав режимов уже, чем следует из изменений, сверку не проходит.
        self.edit(self.SERVER)
        res, data = self.delta()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        report = self.repo / "out" / "release-gate.json"
        data["delta"]["check_modes"] = "-Server"
        step = self.step(data, "check-modules")
        step["command"] = step["command"].replace(" -ExternalConnection -ThickClientManagedApplication", "")
        report.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        res = self.verify(RELEASE_GATE_ACCEPTANCE="task")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("а в отчёте нет: -ExternalConnection -ThickClientManagedApplication", res.stdout)
        # Правка клиентского модуля после прогона: дерево другое — отчёт недействителен.
        self.edit(self.CLIENT)
        res = self.verify(RELEASE_GATE_ACCEPTANCE="task")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("менялся после гейта", res.stdout)

    def test_delta_needs_valid_full_gate_report(self):
        self.edit(self.SERVER)
        report = self.repo / "out" / "release-gate.json"
        report.unlink()
        res, _ = self.delta()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("--delta: нет отчёта out/release-gate.json", res.stderr)
        failed = dict(self.full, result="FAIL")
        report.write_text(json.dumps(failed, ensure_ascii=False), encoding="utf-8")
        res, _ = self.delta()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("итог прежнего гейта — FAIL", res.stderr)
        self.assertEqual(len(self.calls("CheckModules")), 1)

    def test_delta_rejects_other_run_kinds(self):
        for key in ("--quick", "--baseline"):
            res, _ = self.delta(key)
            self.assertEqual(res.returncode, 2, key)
            self.assertIn("--delta не совмещается", res.stderr)
        res = self.run_tool("release-gate.sh", "--release")
        self.assertEqual(res.returncode, 2)
        self.assertIn("--release действует только с --verify-report", res.stderr)


class DeltaRunMainConfig(GateCase):
    # #198: в режиме main-config правило не действует — проверка модулей типовой включается только --full-check.

    def test_delta_is_extension_only(self):
        self.change_form_and_object()
        res, data = self.gate("--delta", "--base", self.base, "--files", "src/cf/*")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("--delta — ключ режима extension", res.stderr)
        self.assertIsNone(data)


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


    # --- файл выгрузки -----------------------------------------------------
    def dump(self, mode="ok", target=None, cmd=("/DumpCfg",)):
        self.target = target or self.tmp / "dump" / "x.cf"
        res = self.run_tool("designer-batch.sh", "--out", str(self.tmp / "o.log"), "--result", str(self.tmp / "o.result"),
                            "--", *cmd, str(self.target), FAKE_MODE=mode)
        parent = self.target.parent
        self.assertEqual([p.name for p in parent.glob(".designer-batch.*")] if parent.exists() else [], [],
                         "временный каталог убран")
        return res

    def old_file(self):
        path = self.tmp / "dump" / "x.cf"
        path.parent.mkdir()
        path.write_text("прежний", encoding="utf-8")
        return path

    def test_output_replaced_on_success(self):
        old = self.old_file()
        res = self.dump()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(old.read_text(encoding="utf-8"), "cf\n")
        self.assertIn("файл выгрузки: записан", res.stdout)

    def test_stale_output_is_not_a_result(self):
        old = self.old_file()
        for mode, text in (("nofile", "не создан"), ("empty", "пустой")):
            with self.subTest(mode=mode):
                res = self.dump(mode)
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertIn(f"файл выгрузки: {text}", res.stdout)
                self.assertIn("прежний файл не тронут", res.stdout)
                self.assertIn("ВЕРДИКТ: не прошло", res.stdout)
                self.assertEqual(old.read_text(encoding="utf-8"), "прежний")

    def test_missing_output_without_old_file(self):
        res = self.dump("nofile")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertFalse(self.target.exists())
        self.assertNotIn("прежний файл", res.stdout)

    def test_failed_run_keeps_old_file(self):
        old = self.old_file()
        res = self.dump("segv")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(old.read_text(encoding="utf-8"), "прежний")

    def test_epf_output_and_other_extension(self):
        cmd = ("/LoadExternalDataProcessorOrReportFromFiles", str(self.tmp / "src.xml"))
        res = self.dump(target=self.tmp / "Мой каталог" / "Отчёт.epf", cmd=cmd)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(self.target.is_file())
        self.target.unlink()
        res = self.dump("rename", target=self.target, cmd=cmd)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(self.target.with_suffix(".erf").is_file())
        self.assertIn("под именем", res.stdout)

    def test_directory_as_output_is_refused(self):
        (self.tmp / "каталог").mkdir()
        res = self.dump(target=self.tmp / "каталог")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertEqual(self.calls("DumpCfg"), [])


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
