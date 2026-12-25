#!/usr/bin/env python3
"""Проверка tools/lib/load-list.sh: список адресной загрузки основной конфигурации (release-gate.sh main-config).

В список идут изменённые файлы и XML-описание ближайшего объекта для файлов внутри «Ext/»; XML владельцев выше
по пути не попадают: они требуют захвата всего объекта (HIMTRUST-1086). Для платформы 8.3.14 и ниже — два списка:
описания объектов и формы целиком, затем остальные файлы «Ext/» (#156). Платформа 1С не нужна.
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
LIB = TOOLS / "lib" / "load-list.sh"
GATE = TOOLS / "release-gate.sh"

# Фиктивная выгрузка: описания объектов и форм лежат рядом с каталогами, как в выгрузке Конфигуратора.
TREE = [
    "Configuration.xml",
    "Ext/ManagedApplicationModule.bsl",
    "ExchangePlans/ЛУ_WebСервис.xml",
    "ExchangePlans/ЛУ_WebСервис/Ext/Content.xml",
    "ExchangePlans/ЛУ_WebСервис/Forms/ПересчетСебестоимости.xml",
    "ExchangePlans/ЛУ_WebСервис/Forms/ПересчетСебестоимости/Ext/Form.bin",
    "DataProcessors/Выгрузка.xml",
    "DataProcessors/Выгрузка/Ext/ObjectModule.bsl",
    "DataProcessors/Выгрузка/Templates/Макет.xml",
    "DataProcessors/Выгрузка/Templates/Макет/Ext/Template.xml",
    "Documents/Заказ.xml",
    "Documents/Заказ/Forms/ФормаДокумента.xml",
    "Documents/Заказ/Forms/ФормаДокумента/Ext/Form.xml",
    "Documents/Заказ/Forms/ФормаДокумента/Ext/Form/Module.bsl",
]


class LoadList(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "src" / "cf"
        for rel in TREE:
            p = self.src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x", encoding="utf-8")

    def load_list(self, *changed):
        res = subprocess.run(
            ["bash", "-c", 'set -euo pipefail; source "$1"; main_config_load_list "$2"', "_", str(LIB), str(self.src)],
            input="".join(f"{c}\n" for c in changed), capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.splitlines()

    def test_ordinary_form_without_exchange_plan_xml(self):
        got = self.load_list("ExchangePlans/ЛУ_WebСервис/Forms/ПересчетСебестоимости/Ext/Form.bin")
        self.assertEqual(sorted(got), sorted([
            "ExchangePlans/ЛУ_WebСервис/Forms/ПересчетСебестоимости/Ext/Form.bin",
            "ExchangePlans/ЛУ_WebСервис/Forms/ПересчетСебестоимости.xml",
        ]))
        self.assertNotIn("ExchangePlans/ЛУ_WebСервис.xml", got)

    def test_managed_form_module_takes_form_xml_only(self):
        got = self.load_list("Documents/Заказ/Forms/ФормаДокумента/Ext/Form/Module.bsl")
        self.assertEqual(sorted(got), sorted([
            "Documents/Заказ/Forms/ФормаДокумента/Ext/Form/Module.bsl",
            "Documents/Заказ/Forms/ФормаДокумента.xml",
        ]))

    def test_object_module_keeps_object_xml(self):
        got = self.load_list("DataProcessors/Выгрузка/Ext/ObjectModule.bsl")
        self.assertEqual(sorted(got), sorted([
            "DataProcessors/Выгрузка/Ext/ObjectModule.bsl",
            "DataProcessors/Выгрузка.xml",
        ]))

    def test_template_without_owner_xml(self):
        got = self.load_list("DataProcessors/Выгрузка/Templates/Макет/Ext/Template.xml")
        self.assertEqual(sorted(got), sorted([
            "DataProcessors/Выгрузка/Templates/Макет/Ext/Template.xml",
            "DataProcessors/Выгрузка/Templates/Макет.xml",
        ]))
        self.assertNotIn("DataProcessors/Выгрузка.xml", got)

    def test_changed_object_xml_alone(self):
        self.assertEqual(self.load_list("Documents/Заказ/Forms/ФормаДокумента.xml"),
                         ["Documents/Заказ/Forms/ФормаДокумента.xml"])
        self.assertEqual(self.load_list("DataProcessors/Выгрузка.xml"), ["DataProcessors/Выгрузка.xml"])

    def test_root_ext_and_duplicates(self):
        got = self.load_list(
            "Ext/ManagedApplicationModule.bsl",
            "DataProcessors/Выгрузка/Ext/ObjectModule.bsl",
            "DataProcessors/Выгрузка.xml",
            "",
        )
        self.assertEqual(sorted(got), sorted([
            "Ext/ManagedApplicationModule.bsl",
            "DataProcessors/Выгрузка/Ext/ObjectModule.bsl",
            "DataProcessors/Выгрузка.xml",
        ]))
        self.assertEqual(len(got), len(set(got)))

    def lists_forms_whole(self, *changed):
        objects, ext = self.src.parent / "objects.txt", self.src.parent / "ext.txt"
        res = subprocess.run(
            ["bash", "-c", 'set -euo pipefail; source "$1"; main_config_load_lists_forms_whole "$2" "$3"', "_",
             str(LIB), str(objects), str(ext)],
            input="".join(f"{c}\n" for c in changed), capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(res.returncode, 0, res.stderr)
        return objects.read_text(encoding="utf-8").splitlines(), ext.read_text(encoding="utf-8").splitlines()

    def test_forms_whole_form_paths_become_form_xml(self):
        """Платформа 8.3.14 и ниже: пути внутри формы заменяются описанием формы, файлы Ext/ — второй список (#156)."""
        objects, ext = self.lists_forms_whole(
            "Documents/Заказ/Forms/ФормаДокумента/Ext/Form/Module.bsl",
            "Documents/Заказ/Forms/ФормаДокумента/Ext/Form.xml",
            "ExchangePlans/ЛУ_WebСервис/Forms/ПересчетСебестоимости/Ext/Form.bin",
            "CommonForms/Общая/Ext/Form/Module.bsl",
            "CommonForms/Общая.xml",
            "DataProcessors/Выгрузка/Ext/ObjectModule.bsl",
            "DataProcessors/Выгрузка/Templates/Макет/Ext/Template.xml",
            "ExchangePlans/ЛУ_WebСервис/Ext/Content.xml",
            "Roles/Роль/Ext/Rights.xml",
            "Ext/ManagedApplicationModule.bsl",
            "InformationRegisters/Регистр.xml",
            "Configuration.xml",
        )
        self.assertEqual(objects, [
            "CommonForms/Общая.xml",
            "Configuration.xml",
            "Documents/Заказ/Forms/ФормаДокумента.xml",
            "ExchangePlans/ЛУ_WebСервис/Forms/ПересчетСебестоимости.xml",
            "InformationRegisters/Регистр.xml",
        ])
        self.assertEqual(ext, [
            "DataProcessors/Выгрузка/Ext/ObjectModule.bsl",
            "DataProcessors/Выгрузка/Templates/Макет/Ext/Template.xml",
            "ExchangePlans/ЛУ_WebСервис/Ext/Content.xml",
            "Ext/ManagedApplicationModule.bsl",
            "Roles/Роль/Ext/Rights.xml",
        ])
        self.assertFalse([p for p in objects + ext if "/Forms/" in p and "/Ext/" in p], "путей внутри формы нет")

    def test_forms_whole_empty_second_list(self):
        objects, ext = self.lists_forms_whole("Documents/Заказ/Forms/ФормаДокумента/Ext/Form/Module.bsl", "")
        self.assertEqual(objects, ["Documents/Заказ/Forms/ФормаДокумента.xml"])
        self.assertEqual(ext, [])

    def test_platform_version_boundary(self):
        def whole(version):
            return subprocess.run(["bash", "-c", 'source "$1"; platform_loads_forms_whole "$2"', "_", str(LIB), version],
                                  check=False).returncode == 0
        for version in ("8.3.14.1565", "8.3.14", "8.3.10.2667", "8.2.19.130"):
            self.assertTrue(whole(version), version)
        for version in ("8.3.15.1000", "8.3.27.1859", "8.5.1.1343", "", "8.3", "не определена"):
            self.assertFalse(whole(version), version)

    def test_gate_uses_library(self):
        text = GATE.read_text(encoding="utf-8")
        start = text.index("step_load_cf() {")
        body = text[start:text.index("run_step load 1", start)]
        self.assertIn('source "$TOOLS/lib/load-list.sh"', text)
        self.assertIn("main_config_load_list", body)
        self.assertIn("--diff-filter=D", body, "удалённые файлы по-прежнему дают отказ")


if __name__ == "__main__":
    unittest.main()
