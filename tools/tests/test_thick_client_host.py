#!/usr/bin/env python3
"""Отчёт проверки толстого клиента (`1c-thick-client-test/scripts/host.py`): ошибки журнала регистрации и итог.

Платформа 1С не нужна: каталог прогона собирается из готовых файлов."""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOST = ROOT / ".cursor" / "skills" / "1c-thick-client-test" / "scripts" / "host.py"

FORM_ERROR = ("{Документ.ПлатежноеПоручениеВходящее.Форма.ФормаДокумента.Форма(507)}: "
              "Значение не является значением объектного типа (ДоговорКонтрагента)")
OBJECT_ERROR = ("{Документ.РеализацияТоваровУслуг.МодульОбъекта(6655)}: "
                "Поле объекта не обнаружено (ИспользоватьСкидкиПоКоличествуТовара)")
COMMON_ERROR = "{ОбщийМодуль.ОбменДанными.Модуль(12)}: Нет связи с сервером"


def event(level, comment, session="7"):
    return ("<v8e:Event><v8e:Level>%s</v8e:Level><v8e:Date>2026-12-29T19:00:00</v8e:Date>"
            "<v8e:Event>_$PerformError$_</v8e:Event><v8e:Comment>%s</v8e:Comment>"
            "<v8e:Session>%s</v8e:Session></v8e:Event>" % (level, escape(comment), session))


class HostReport(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="thick-client-host-")
        self.addCleanup(temporary.cleanup)
        self.run_dir = pathlib.Path(temporary.name)

    def build(self, metadata, events, **step):
        run = self.run_dir
        scenario = {"steps": [{"action": "open_form", "metadata": metadata, "number": "1", **step}]}
        (run / "scenario.json").write_text(json.dumps(scenario, ensure_ascii=False), encoding="utf-8")
        (run / "step-1.png").write_bytes(b"png")
        (run / "finished").write_text("1", encoding="utf-8")
        processor = {"session": 7, "steps": [
            {"index": 0, "action": "open_form", "status": "PASS", "seconds": 1, "files": ["step-1.png"]}]}
        (run / "processor-result.json").write_text(json.dumps(processor, ensure_ascii=False), encoding="utf-8")
        if events is not None:
            (run / "event-log.xml").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n<v8e:EventLog xmlns:v8e="http://v8.1c.ru/eventLog">%s</v8e:EventLog>'
                % "".join(events), encoding="utf-8")
        (run / "meta.json").write_text(json.dumps({"process_exit": 0}), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(HOST), "build-report", str(run), str(run / "report.json"), str(run / "report.txt"),
             str(run / "meta.json")], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(result.stderr, "")
        report = json.loads((run / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(result.returncode, 0 if report["verdict"] == "PASS" else 1)
        return report, (run / "report.txt").read_text(encoding="utf-8")

    def test_clean_log_passes(self):
        report, _text = self.build("Документ.ПлатежноеПоручениеВходящее", [])
        self.assertEqual(report["verdict"], "PASS")
        self.assertTrue(report["event_log"]["checked"])

    def test_form_module_error_fails_the_step(self):
        report, text = self.build("Документ.ПлатежноеПоручениеВходящее", [event("Error", FORM_ERROR)])
        self.assertEqual(report["verdict"], "FAIL")
        self.assertEqual(report["steps"][0]["status"], "FAIL")
        self.assertEqual(report["steps"][0]["log_errors"], [FORM_ERROR])
        self.assertIn(FORM_ERROR, text)

    def test_object_module_error_fails_the_step(self):
        report, _text = self.build("Документ.РеализацияТоваровУслуг", [event("Error", OBJECT_ERROR)])
        self.assertEqual(report["verdict"], "FAIL")

    def test_name_prefix_is_another_object(self):
        report, _text = self.build("Документ.Реализация", [event("Error", OBJECT_ERROR)])
        self.assertEqual(report["verdict"], "PASS")

    def test_error_elsewhere_is_reported_but_does_not_fail(self):
        report, text = self.build("Документ.ПлатежноеПоручениеВходящее", [event("Error", COMMON_ERROR)])
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual(report["event_log"]["other_errors"], 1)
        self.assertIn("Других ошибок этого сеанса: 1", text)

    def test_warning_and_foreign_session_do_not_fail(self):
        report, _text = self.build("Документ.ПлатежноеПоручениеВходящее",
                                   [event("Warning", FORM_ERROR), event("Error", FORM_ERROR, session="8")])
        self.assertEqual(report["verdict"], "PASS")

    def test_known_error_is_shown_and_does_not_hide_others(self):
        metadata = "Документ.ПлатежноеПоручениеВходящее"
        report, text = self.build(metadata, [event("Error", FORM_ERROR)], known_log_errors=["ДоговорКонтрагента"])
        self.assertEqual(report["verdict"], "PASS")
        self.assertIn("известная ошибка из сценария: " + FORM_ERROR, text)
        other = FORM_ERROR.replace("(ДоговорКонтрагента)", "(Организация)")
        report, _text = self.build(metadata, [event("Error", FORM_ERROR), event("Error", other)],
                                   known_log_errors=["ДоговорКонтрагента"])
        self.assertEqual(report["verdict"], "FAIL")
        self.assertEqual(report["steps"][0]["log_errors"], [other])

    def test_missing_log_is_named(self):
        report, text = self.build("Документ.ПлатежноеПоручениеВходящее", None)
        self.assertFalse(report["event_log"]["checked"])
        self.assertIn("НЕ ПРОВЕРЕН", text)


class ScenarioFields(unittest.TestCase):
    def validate(self, step):
        with tempfile.TemporaryDirectory(prefix="thick-client-scenario-") as temporary:
            path = pathlib.Path(temporary) / "scenario.json"
            path.write_text(json.dumps({"steps": [step]}, ensure_ascii=False), encoding="utf-8")
            return subprocess.run([sys.executable, str(HOST), "validate-scenario", str(path)],
                                  capture_output=True, text=True, encoding="utf-8", timeout=60)

    def test_new_fields(self):
        form = {"action": "open_form", "metadata": "Документ.Счет"}
        self.assertEqual(self.validate({**form, "expect_elements": ["ДействияФормы.АТОЛ"]}).returncode, 0)
        self.assertEqual(self.validate({**form, "known_log_errors": ["текст"]}).returncode, 0)
        for wrong in ({**form, "expect_elements": "АТОЛ"}, {**form, "known_log_errors": [""]},
                      {"action": "wait", "seconds": 1, "expect_elements": ["АТОЛ"]}):
            self.assertNotEqual(self.validate(wrong).returncode, 0, wrong)


if __name__ == "__main__":
    unittest.main()
