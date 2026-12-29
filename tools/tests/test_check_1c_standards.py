#!/usr/bin/env python3
"""Тесты tools/check-1c-standards.py на временном дереве исходников, без платформы (#191).

    python3 tools/tests/test_check_1c_standards.py
"""
import os
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SCRIPT = os.path.join(TOOLS, "check-1c-standards.py")
MODULE = "CommonModules/Общий/Ext/Module.bsl"

GOOD_MODULE = """\
// Возвращает сумму.
//
// Параметры:
//  А - Число - первое слагаемое.
//
// Возвращаемое значение:
//  Число - сумма.
//
Функция Сумма(А) Экспорт
\tВозврат А + 1;
КонецФункции
"""

# По блокирующей находке на строку; номера строк — в test_blocking_findings.
ERRORS_MODULE = """\
Процедура БезОписания() Экспорт
\tСообщить("текст");
\tПерейти ~Метка;
\t~Метка:
\tПопытка
\t\tА = 1;
\tИсключение
\tКонецПопытки;
\tВыполнить("А = 2");
\tОтвет = Вопрос("Продолжить?", РежимДиалогаВопрос.ДаНет);
\t// Б = 3;
\tЗапрос.Текст = "ВЫБРАТЬ * ИЗ Справочник.Товары";
\tДлинная = "%s";
КонецПроцедуры
""" % ("x" * 130)

WARNINGS_MODULE = """\
// Описание без разделов.
Функция Имя(Ссылка) Экспорт
\tВызватьИсключение "Документ не найден";
\tКод = Ссылка.Код;
\tДата = Ссылка.ПолучитьОбъект().Дата;
\tДля Каждого Стр Из Таблица Цикл
\t\tЗапрос = Новый Запрос;
\t\tРезультат = Запрос.Выполнить();
\tКонецЦикла;
\tВозврат Код;
КонецФункции
"""

# Те же слова в строках, комментариях и методах объектов; безопасный режим; клиентский метод; НСтр.
QUIET_MODULE = """\
// Сообщить пользователю об ошибке и Выполнить повтор.
Процедура Тихая()
\tТекст = "Сообщить(""x""); Перейти ~М; Вопрос(1)";
\tЗапрос.Выполнить();
\tСсылка.ПолучитьОбъект().Записать();
\tУстановитьБезопасныйРежим(Истина);
\tВыполнить(Алгоритм);
\tОбщегоНазначенияКлиентСервер.СообщитьПользователю(НСтр("ru = 'Документ не найден'"));
\tЗапрос.Текст =
\t"ВЫБРАТЬ
\t|\tКОЛИЧЕСТВО(*) КАК Количество,
\t|\tТовары.Цена * Товары.Количество КАК Сумма
\t|ИЗ
\t|\tСправочник.Товары КАК Товары";
КонецПроцедуры

&НаКлиенте
Процедура НаКлиенте()
\tРезультат = Вычислить("1 + 1");
КонецПроцедуры
"""

SUPPRESS_MODULE = """\
Процедура П()
\t// check-1c:ignore DeprecatedMessage — обычная форма, окно сообщений — штатный вывод
\tСообщить("x");
\tСообщить("y"); // check-1c:ignore DeprecatedMessage
КонецПроцедуры
"""

MULTILINE_QUERY = """\
Процедура П()
\tЗапрос.Текст =
\t"ВЫБРАТЬ РАЗРЕШЕННЫЕ ПЕРВЫЕ 10
\t|\t*
\t|ИЗ
\t|\tСправочник.Товары КАК Товары";
\tЗапрос2.Текст = "ВЫБРАТЬ Товары.* ИЗ Справочник.Товары КАК Товары";
КонецПроцедуры
"""

SYNONYM = "<Synonym><v8:item><v8:lang>ru</v8:lang><v8:content>%s</v8:content></v8:item></Synonym>"


def props(name, synonym="Синоним", adopted=False, extra=""):
    if adopted:
        body = f"<Name>{name}</Name>\n<ObjectBelonging>Adopted</ObjectBelonging>"
    else:
        body = f"<Name>{name}</Name>\n" + (SYNONYM % synonym if synonym else "<Synonym/>")
    return f"<Properties>\n{body}\n{extra}\n</Properties>"


def attribute(name, **kw):
    return f'<Attribute uuid="2">\n{props(name, **kw)}\n</Attribute>'


def mdo(kind, name, children="", **kw):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses" xmlns:v8="http://v8.1c.ru/8.1/data/core" version="2.17">\n'
            f'<{kind} uuid="1">\n{props(name, **kw)}\n<ChildObjects>\n{children}\n</ChildObjects>\n</{kind}>\n'
            '</MetaDataObject>\n')


EXTENSION_CONFIG = mdo("Configuration", "Расш1", adopted=True, extra=(
    "<ConfigurationExtensionPurpose>Customization</ConfigurationExtensionPurpose>\n<NamePrefix>Расш1_</NamePrefix>"))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(text)

    def run_check(self, *args, root=None, cwd=None):
        return subprocess.run([sys.executable, "-I", SCRIPT, root or self.root, *args], capture_output=True, text=True,
                              encoding="utf-8", cwd=cwd or self.root)

    def findings(self, res):
        """Находки без описания: «уровень код файл:строка»."""
        return [" ".join(line.split(" ")[:3]) for line in res.stdout.splitlines()]


class BslChecks(Base):
    def test_clean_module_passes(self):
        self.write(MODULE, GOOD_MODULE)
        res = self.run_check()
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)

    def test_blocking_findings(self):
        self.write(MODULE, ERRORS_MODULE)
        res = self.run_check()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(sorted(self.findings(res)), sorted(f"ERROR {code} {MODULE}:{line}" for code, line in (
            ("PublicMethodsDescription", 1), ("DeprecatedMessage", 2), ("UsingGoto", 3), ("MissingCodeTryCatchEx", 7),
            ("ExecuteExternalCode", 9), ("UsingModalWindows", 10), ("CommentedCode", 11), ("SelectAll", 12),
            ("LineLength", 13))))

    def test_warnings_do_not_fail(self):
        self.write(MODULE, WARNINGS_MODULE)
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(sorted(self.findings(res)), sorted(f"WARNING {code} {MODULE}:{line}" for code, line in (
            ("MissingParameterDescription", 2), ("MissingReturnedValueDescription", 2), ("NotLocalizedString", 3),
            ("ReadingAttributeFromDatabase", 4), ("ReadingAttributeFromDatabase", 5), ("CreateQueryInCycle", 7),
            ("CreateQueryInCycle", 8))))

    def test_strings_comments_members_and_safe_mode_are_quiet(self):
        self.write(MODULE, QUIET_MODULE)
        res = self.run_check()
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)

    def test_commented_typical_code_between_markers_is_quiet(self):
        marked = ("Процедура Тест()\n\t// +++ Компания; Разработчик; 29.12.2026; T-1\n\t// ТиповаяПроцедура(А, Б);\n"
                  "\tНоваяПроцедура(А, Б);\n\t// --- Компания; Разработчик; 29.12.2026; T-1\nКонецПроцедуры\n")
        self.write(MODULE, marked)
        res = self.run_check()
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)

    def test_commented_code_outside_or_after_unclosed_marker_is_reported(self):
        self.write(MODULE, "Процедура Тест()\n\t// +++ Компания; Разработчик\n\tА = 1;\n\t// --- Компания; Разработчик\n"
                           "\t// Б = 2;\n\tВ = 3;\n\t// +++ Метка без пары\n\t// Г = 4;\nКонецПроцедуры\n")
        res = self.run_check()
        self.assertEqual(self.findings(res), [f"ERROR CommentedCode {MODULE}:5", f"ERROR CommentedCode {MODULE}:8"])

    def test_select_all_in_multiline_query(self):
        self.write(MODULE, MULTILINE_QUERY)
        res = self.run_check()
        self.assertEqual(self.findings(res), [f"ERROR SelectAll {MODULE}:3", f"ERROR SelectAll {MODULE}:7"])

    def test_execute_without_safe_mode_in_same_method_only(self):
        self.write(MODULE, "Процедура А()\n\tУстановитьБезопасныйРежим(Истина);\nКонецПроцедуры\n\n"
                           "Процедура Б()\n\tВыполнить(Алгоритм);\nКонецПроцедуры\n")
        res = self.run_check()
        self.assertEqual(self.findings(res), [f"ERROR ExecuteExternalCode {MODULE}:6"])

    def test_client_common_module_may_evaluate(self):
        self.write("CommonModules/Общий.xml", mdo("CommonModule", "Общий", extra="<Server>false</Server>"))
        self.write(MODULE, "Процедура А()\n\tЗначение = Вычислить(Формула);\nКонецПроцедуры\n")
        res = self.run_check()
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)

    def test_export_with_multiline_parameters_needs_description(self):
        self.write(MODULE, "Процедура Длинная(Первый,\n\t\tВторой = Неопределено) Экспорт\nКонецПроцедуры\n\n"
                           "Процедура Служебная(Первый,\n\t\tВторой)\nКонецПроцедуры\n")
        res = self.run_check()
        self.assertEqual(self.findings(res), [f"ERROR PublicMethodsDescription {MODULE}:1"])

    def test_not_localized_error_and_message_texts(self):
        self.write(MODULE, "Процедура А()\n"
                           "\tТекстОшибки = \"Документ не найден\";\n"
                           "\tТекстОшибкиКласса = \"Приемник не принимает класс \" + Класс;\n"
                           "\tСообщение.Текст = \"Запись не выполнена\";\n"
                           "\tТекстСообщения = НСтр(\"ru = 'Запись не выполнена'\");\n"
                           "\tТекстОшибки = \"not_found\";\n"
                           "\tЗапрос.Текст = \"ВЫБРАТЬ Товары.Ссылка КАК Ссылка ИЗ Справочник.Товары КАК Товары\";\n"
                           "\tТекстОшибкиЗапроса = \"ВЫБРАТЬ ПЕРВЫЕ 1 ИСТИНА ИЗ Справочник.Товары КАК Товары\";\n"
                           "\tИмяСобытия = \"Обмен данными\";\n"
                           "КонецПроцедуры\n")
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.findings(res), [f"WARNING NotLocalizedString {MODULE}:{line}" for line in (2, 3, 4)])

    def test_database_reads_in_loop(self):
        self.write(MODULE, "Функция Остаток(Товар)\n"
                           "\tЗапрос = Новый Запрос;\n"
                           "\tВозврат Запрос.Выполнить().Выгрузить();\n"
                           "КонецФункции\n\n"
                           "Функция БезЗапроса(Товар)\n"
                           "\tВозврат Товар;\n"
                           "КонецФункции\n\n"
                           "Процедура Обход(Таблица)\n"
                           "\tНачальный = Остаток(Неопределено);\n"
                           "\tДля Каждого Стр Из Таблица Цикл\n"
                           "\t\tЗапись = РегистрыСведений.Очередь.СоздатьМенеджерЗаписи();\n"
                           "\t\tЗапись.Прочитать();\n"
                           "\t\tОбъект = Стр.Товар.ПолучитьОбъект();\n"
                           "\t\tКоличество = Остаток(Стр.Товар);\n"
                           "\t\tТовар = БезЗапроса(Стр.Товар);\n"
                           "\tКонецЦикла;\n"
                           "\tКонечный = Остаток(Неопределено);\n"
                           "КонецПроцедуры\n")
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.findings(res), [f"WARNING CreateQueryInCycle {MODULE}:{line}" for line in (13, 15, 16)])
        self.assertIn("вызов Остаток с запросом внутри", res.stdout)

    def test_message_object_method_is_not_deprecated_message(self):
        self.write(MODULE, "Процедура А()\n\tСообщение = Новый СообщениеПользователю;\n"
                           "\tСообщение.Текст = НСтр(\"ru = 'Запись не выполнена'\");\n\tСообщение.Сообщить();\n"
                           "КонецПроцедуры\n")
        res = self.run_check()
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)

    def test_modal_calls_allowed_when_configuration_uses_modality(self):
        self.write(MODULE, "Процедура А()\n\tПредупреждение(Текст);\nКонецПроцедуры\n")
        self.assertEqual(self.findings(self.run_check()), [f"ERROR UsingModalWindows {MODULE}:2"])
        self.write("Configuration.xml", mdo("Configuration", "Конфигурация",
                                            extra="<ModalityUseMode>Use</ModalityUseMode>"))
        res = self.run_check()
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)


class Suppression(Base):
    def test_comment_with_reason_suppresses_and_without_reason_fails(self):
        self.write(MODULE, SUPPRESS_MODULE)
        res = self.run_check()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(sorted(self.findings(res)), sorted([
            f"SUPPRESSED DeprecatedMessage {MODULE}:3", f"ERROR DeprecatedMessage {MODULE}:4",
            f"ERROR SuppressionWithoutReason {MODULE}:4"]))
        self.assertIn("[причина: обычная форма, окно сообщений — штатный вывод]", res.stdout)

    def test_comment_above_method_suppresses_missing_description(self):
        self.write(MODULE, "// check-1c:ignore PublicMethodsDescription — обработчик подписки, имя задано типовой\n"
                           "&НаСервере\nПроцедура Обработчик() Экспорт\nКонецПроцедуры\n")
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.findings(res), [f"SUPPRESSED PublicMethodsDescription {MODULE}:3"])

    def test_accepted_file(self):
        self.write(MODULE, "Процедура П()\n\tСообщить(\"x\");\nКонецПроцедуры\n")
        self.write("accepted.txt", "# принятые находки\n"
                                   "DeprecatedMessage CommonModules/* # обычное приложение, вывод в окно сообщений\n")
        res = self.run_check("--accepted", os.path.join(self.root, "accepted.txt"))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.findings(res), [f"SUPPRESSED DeprecatedMessage {MODULE}:2"])

    def test_accepted_file_in_current_directory_is_default(self):
        self.write("src/" + MODULE, "Процедура П()\n\tСообщить(\"x\");\nКонецПроцедуры\n")
        self.write(".1c-standards-accepted.txt", "DeprecatedMessage * Сообщить # обычное приложение, окно сообщений\n")
        res = self.run_check(root="src")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_accepted_path_from_project_root_limits_rule_to_one_source_directory(self):
        # Два каталога исходников с одинаковыми относительными путями: исключение одного не действует в другом (#193).
        module = "Процедура П()\n\tСообщить(\"x\");\nКонецПроцедуры\n"
        self.write("src/main/" + MODULE, module)
        self.write("src/ext/" + MODULE, module)
        self.write(".1c-standards-accepted.txt",
                   "DeprecatedMessage src/main/* # обычное приложение, окно сообщений — штатный вывод\n")
        res = self.run_check(root="src/main")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.findings(res), [f"SUPPRESSED DeprecatedMessage {MODULE}:2"])
        res = self.run_check(root="src/ext")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self.findings(res), [f"ERROR DeprecatedMessage {MODULE}:2"])

    def test_accepted_path_from_source_directory_still_applies_everywhere(self):
        module = "Процедура П()\n\tСообщить(\"x\");\nКонецПроцедуры\n"
        self.write("src/main/" + MODULE, module)
        self.write("src/ext/" + MODULE, module)
        self.write(".1c-standards-accepted.txt", "DeprecatedMessage CommonModules/* # вывод в окно сообщений\n")
        for root in ("src/main", "src/ext"):
            res = self.run_check(root=root)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_accepted_line_without_reason_is_launch_error(self):
        self.write(MODULE, GOOD_MODULE)
        self.write("accepted.txt", "DeprecatedMessage CommonModules/*\n")
        res = self.run_check("--accepted", os.path.join(self.root, "accepted.txt"))
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("причина", res.stderr)

    def test_missing_root_is_launch_error(self):
        res = self.run_check(root=os.path.join(self.root, "нет"))
        self.assertEqual(res.returncode, 2)


class MetadataChecks(Base):
    def test_filled_object_passes(self):
        self.write("Catalogs/Товары.xml", mdo("Catalog", "Товары", children=attribute("Артикул")))
        res = self.run_check()
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)

    def test_empty_synonym_and_long_name(self):
        long_name = "Д" * 81
        self.write("Catalogs/Без.xml", mdo("Catalog", "Без", synonym="", children=attribute("Реквизит", synonym="")))
        self.write(f"Catalogs/{long_name}.xml", mdo("Catalog", long_name))
        res = self.run_check()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(sorted(line.split(" ")[1] for line in res.stdout.splitlines()),
                         ["MdoSynonymEmpty", "MdoSynonymEmpty", "MetadataObjectNameLength"])
        self.assertIn("ERROR MdoSynonymEmpty Catalogs/Без.xml:5 Catalog Без", res.stdout)
        self.assertIn("Attribute Реквизит", res.stdout)

    def test_other_xml_is_ignored(self):
        self.write("Catalogs/Товары/Forms/Форма/Ext/Form.xml", "<Form><Name>x</Name></Form>\n")
        self.write("Catalogs/Битый.xml", "<MetaDataObject><Catalog>")
        res = self.run_check()
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)

    def test_extension_prefix(self):
        self.write("Configuration.xml", EXTENSION_CONFIG)
        self.write("Catalogs/Расш1_Свой.xml", mdo("Catalog", "Расш1_Свой", children=attribute("Реквизит")))
        self.write("Catalogs/Расш1_Свой/Ext/ObjectModule.bsl", "Процедура Помощник()\nКонецПроцедуры\n")
        self.write("Catalogs/Чужой.xml", mdo("Catalog", "Чужой"))
        self.write("Catalogs/Товары.xml", mdo("Catalog", "Товары", adopted=True, children="\n".join((
            attribute("Код2", adopted=True), attribute("Доп"), attribute("Расш1_Доп")))))
        self.write("Catalogs/Товары/Ext/ObjectModule.bsl",
                   "&Перед(\"ПередЗаписью\")\nПроцедура Расш1_ПередЗаписью(Отказ)\nКонецПроцедуры\n\n"
                   "Процедура Помощник()\nКонецПроцедуры\n")
        self.write("Catalogs/Товары/Forms/Расш1_Форма.xml", mdo("Form", "Расш1_Форма"))
        self.write("Catalogs/Товары/Forms/Расш1_Форма/Ext/Form/Module.bsl", "Процедура ПриОткрытии()\nКонецПроцедуры\n")
        self.write("Catalogs/Товары/Forms/ФормаБезПрефикса.xml", mdo("Form", "ФормаБезПрефикса"))
        res = self.run_check()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(sorted(line.split(" ", 3)[3] for line in res.stdout.splitlines()), sorted([
            "Catalog Чужой без префикса Расш1_", "Attribute Доп без префикса Расш1_",
            "метод Помощник без префикса Расш1_", "Form ФормаБезПрефикса без префикса Расш1_"]))
        self.assertTrue(all(line.startswith("ERROR ExtensionPrefix ") for line in res.stdout.splitlines()), res.stdout)
        self.assertIn("ERROR ExtensionPrefix Catalogs/Товары/Ext/ObjectModule.bsl:5 ", res.stdout)


class DeltaToBase(Base):
    """--base: проверяются файлы, изменённые в base..HEAD, и выводятся только новые находки."""

    OLD = "src/CommonModules/Старый/Ext/Module.bsl"
    UNTOUCHED = "src/CommonModules/Нетронутый/Ext/Module.bsl"
    NEW = "src/CommonModules/Новый/Ext/Module.bsl"

    def git(self, *args):
        res = subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args],
                             cwd=self.root, capture_output=True, text=True, encoding="utf-8",
                             env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "master")
        self.write(self.OLD, "Процедура П()\n\tСообщить(\"a\");\nКонецПроцедуры\n")
        self.write(self.UNTOUCHED, "Процедура П()\n\tСообщить(\"типовой код\");\nКонецПроцедуры\n")
        self.base = self.commit("база")

    def test_only_new_findings_in_changed_files(self):
        self.write(self.OLD, "Процедура П()\n\n\tСообщить(\"a\");\n\tСообщить(\"b\");\nКонецПроцедуры\n")
        self.write(self.NEW, "Процедура П()\n\tПерейти ~М;\n\t~М:\nКонецПроцедуры\n")
        self.commit("правка")
        res = self.run_check("--base", self.base, root="src")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(sorted(self.findings(res)), [
            "ERROR DeprecatedMessage CommonModules/Старый/Ext/Module.bsl:4",
            "ERROR UsingGoto CommonModules/Новый/Ext/Module.bsl:2"])
        self.assertIn("изменённых файлов: 2", res.stderr)

    def test_moved_lines_are_not_new(self):
        self.write(self.OLD, "\n\nПроцедура П()\n\tСообщить(\"a\");\nКонецПроцедуры\n")
        self.commit("сдвиг")
        res = self.run_check("--base", self.base, root="src")
        self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)

    def test_new_warning_is_reported_but_passes(self):
        self.write(self.OLD, "Процедура П()\n\tСообщить(\"a\");\n\tКод = Ссылка.Код;\nКонецПроцедуры\n")
        self.commit("предупреждение")
        res = self.run_check("--base", self.base, root="src")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.findings(res), ["WARNING ReadingAttributeFromDatabase CommonModules/Старый/Ext/Module.bsl:3"])

    def test_unknown_base_is_launch_error(self):
        res = self.run_check("--base", "0" * 40, root="src")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
