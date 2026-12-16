#!/usr/bin/env python3
"""Тесты tools/check-bsl-calls.py на временном дереве исходников, без платформы.

    python3 tools/tests/test_check_bsl_calls.py
"""
import os
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SCRIPT = os.path.join(TOOLS, "check-bsl-calls.py")

# Фрагмент общего модуля авторазмещения himtrust-upp (HIMTRUST-1083): гейт main-config дал на нём
# 5 ложных UNDEFINED — методы глобального контекста платформы не были в tools/lists/bsl-global-names.txt.
LOCKING_MODULE = """\
Функция ЗаблокироватьДокументы(ЗаказПокупателя, ВнутреннийЗаказ) Экспорт
\tПопытка
\t\tЗаблокироватьДанныеДляРедактирования(ЗаказПокупателя);
\t\tЕсли ЗначениеЗаполнено(ВнутреннийЗаказ) Тогда
\t\t\tЗаблокироватьДанныеДляРедактирования(ВнутреннийЗаказ);
\t\tКонецЕсли;
\tИсключение
\t\tРазблокироватьДанныеДляРедактирования(ЗаказПокупателя);
\t\tВозврат Ложь;
\tКонецПопытки;
\tВозврат Истина;
КонецФункции

Процедура РазблокироватьДокументы(ЗаказПокупателя, ВнутреннийЗаказ) Экспорт
\tРазблокироватьДанныеДляРедактирования(ЗаказПокупателя);
\tРАЗБЛОКИРОВАТЬДАННЫЕДЛЯРЕДАКТИРОВАНИЯ(ВнутреннийЗаказ);
КонецПроцедуры
"""

FORM_MODULE = """\
&НаСервере
Процедура ЗаблокироватьПрограмму(Программа)
\tЗаблокироватьДанныеДляРедактирования(Программа, , УникальныйИдентификатор);
КонецПроцедуры

&НаСервере
Процедура РазблокироватьПрограмму(Программа)
\tРазблокироватьДанныеДляРедактирования(Программа, УникальныйИдентификатор);
КонецПроцедуры
"""

# HIMTRUST-1084: гейт пометил UNDEFINED вызов ПолучитьТекущийСеансИнформационнойБазы(); рядом — другие методы
# сеансов и соединений глобального контекста (Сервер, ТолстыйКлиент, ВнешнееСоединение).
SESSIONS_MODULE = """\
Функция ОписаниеСеанса() Экспорт
\tСеанс = ПолучитьТекущийСеансИнформационнойБазы();
\tНомер = НомерСеансаИнформационнойБазы();
\tСоединение = НомерСоединенияИнформационнойБазы();
\tВсего = ПолучитьСеансыИнформационнойБазы().Количество() + ПолучитьСоединенияИнформационнойБазы().Количество();
\tБлокировка = ПолучитьБлокировкуСеансов();
\tУстановитьБлокировкуСеансов(Блокировка);
\tВозврат Новый Структура("Сеанс, Номер, Соединение, Всего", Сеанс, Номер, Соединение, Всего);
КонецФункции
"""


class CheckBslCalls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(text)

    def run_check(self):
        return subprocess.run([sys.executable, "-I", SCRIPT, self.root], capture_output=True, text=True)

    def test_data_lock_methods_are_platform_globals(self):
        self.write("CommonModules/к_АвторазмещениеЗаказов/Ext/Module.bsl", LOCKING_MODULE)
        self.write("CommonForms/НастройкиПодписи/Ext/Form/Module.bsl", FORM_MODULE)
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertIn("находок: 0", r.stderr)

    def test_session_methods_are_platform_globals(self):
        self.write("CommonModules/к_АвторазмещениеЗаказовСервер/Ext/Module.bsl", SESSIONS_MODULE)
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")

    def test_unknown_procedure_is_still_undefined(self):
        # список встроенных методов не глушит настоящие опечатки рядом с ними
        self.write("CommonModules/Модуль/Ext/Module.bsl", LOCKING_MODULE +
                   "\nПроцедура Вызов() Экспорт\n\tЗаблокироватьДанныеДляРедактированья(Ссылка);\nКонецПроцедуры\n")
        r = self.run_check()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("UNDEFINED "), lines)
        self.assertTrue(lines[0].endswith(" ЗаблокироватьДанныеДляРедактированья"), lines)

    def test_globals_list_entries_are_unique(self):
        names = []
        with open(os.path.join(TOOLS, "lists", "bsl-global-names.txt"), encoding="utf-8-sig") as f:
            for raw in f:
                raw = raw.split("#")[0].strip()
                if raw:
                    names.append(raw.lower())
        dupes = sorted({n for n in names if names.count(n) > 1})
        self.assertEqual(dupes, [])


if __name__ == "__main__":
    unittest.main()
