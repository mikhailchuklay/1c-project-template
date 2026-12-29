#!/usr/bin/env python3
"""Статические проверки исходников 1С по стандартам разработки и требованиям «1С:Совместимо» (секунды, без базы).

Работает по выгрузке конфигурации или расширения в файлы: модули *.bsl и описания объектов *.xml.
Зависимостей нет: python3 и, для сравнения с базой, git. Коды находок совпадают с ключами диагностик
BSL Language Server там, где такая диагностика есть; расшифровка кода и стандарт — v8std.ru.

Блокируют (ERROR):
  LineLength                    строка модуля длиннее 120 символов (стандарт 456);
  UsingGoto                     оператор Перейти (547);
  CommentedCode                 закомментированный фрагмент кода (456); типовой код между метками изменения
                                «// +++ …» и «// --- …» не считается (dev-standards-change-markers.mdc);
  PublicMethodsDescription      у экспортной процедуры или функции нет описания (453);
  MissingCodeTryCatchEx         в блоке Исключение нет кода (499);
  ExecuteExternalCode           Выполнить / Вычислить в серверном коде без УстановитьБезопасныйРежим(Истина)
                                раньше в том же методе (770);
  DeprecatedMessage             Сообщить вместо СообщениеПользователю (418);
  UsingModalWindows             модальный метод глобального контекста (703); проверка выключена, если в
                                Configuration.xml режим использования модальности — Use;
  SelectAll                     ВЫБРАТЬ * в тексте запроса (правило проекта; оформление запросов — 437);
  MetadataObjectNameLength      имя объекта метаданных длиннее 80 символов (474);
  MdoSynonymEmpty               у объекта метаданных не заполнен синоним (474);
  ExtensionPrefix               у добавленного объекта или метода расширения нет префикса расширения;
  SuppressionWithoutReason      подавление находки без причины.
Предупреждают (WARNING, эвристики без синтаксического дерева и типов — решение за ревью):
  MissingParameterDescription, MissingReturnedValueDescription
                                в описании экспортного метода нет раздела параметров или возвращаемого значения (453);
  NotLocalizedString            текст пользователю не обёрнут в НСтр() (761, 764): литерал с русским текстом в вызовах
                                вывода, в ВызватьИсключение, в заголовках и в переменных текста ошибки или сообщения;
  ReadingAttributeFromDatabase  реквизит через точку от ссылки или ПолучитьОбъект() ради реквизита (496);
                                Строка(<ссылка>) не ловится — без типов не отличить от Строка(<значение>);
  CreateQueryInCycle            запрос, поиск в базе, ПолучитьОбъект(), менеджер записи внутри цикла, а также вызов
                                в цикле метода этого же модуля, который выполняет запрос.

Запуск:
  python3 -I tools/check-1c-standards.py <каталог исходников>               все файлы каталога
  python3 -I tools/check-1c-standards.py <каталог исходников> --base <SHA>  только файлы, изменённые в <SHA>..HEAD;
                                                                            выводятся и считаются только НОВЫЕ находки
                                                                            (те же файлы базового коммита — эталон)
Параметры: --prefix <префикс> (по умолчанию <NamePrefix> из Configuration.xml расширения),
           --accepted <файл> (по умолчанию .1c-standards-accepted.txt в текущем каталоге, если он есть).
Вывод: по строке на находку — «<уровень> <код> <файл>:<строка> <описание>»; подавленные — уровень SUPPRESSED с причиной.
Код возврата: 0 — блокирующих находок нет (предупреждения возможны), 1 — есть, 2 — ошибка запуска.

Подавление одной находки — комментарий с обязательной причиной в той же строке или строкой выше:
  // check-1c:ignore LineLength — текст запроса к внешней системе, перенос ломает подпись
Подавление по файлу (в том числе для XML, где комментария нет) — строка в файле --accepted:
  <код> <файл или шаблон *> [часть описания] # причина
Файл в строке --accepted — путь от каталога исходников (действует в каждом проверяемом каталоге, где такой путь есть)
либо путь от каталога, где лежит сам файл --accepted (обычно корень проекта): «src/cfe/<расширение>/*» действует только
в этом каталоге исходников. Так в проекте с несколькими конфигурациями исключение одной не подавляет находки другой.
Причина обязательна в обоих случаях: подавление без причины само становится блокирующей находкой.
"""
import argparse
import collections
import fnmatch
import pathlib
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ERROR, WARNING, SUPPRESSED = "ERROR", "WARNING", "SUPPRESSED"
LEVELS = {
    "LineLength": ERROR, "UsingGoto": ERROR, "CommentedCode": ERROR, "PublicMethodsDescription": ERROR,
    "MissingCodeTryCatchEx": ERROR, "ExecuteExternalCode": ERROR, "DeprecatedMessage": ERROR,
    "UsingModalWindows": ERROR, "SelectAll": ERROR, "MetadataObjectNameLength": ERROR, "MdoSynonymEmpty": ERROR,
    "ExtensionPrefix": ERROR, "SuppressionWithoutReason": ERROR,
    "MissingParameterDescription": WARNING, "MissingReturnedValueDescription": WARNING,
    "NotLocalizedString": WARNING, "ReadingAttributeFromDatabase": WARNING, "CreateQueryInCycle": WARNING,
}
MAX_LINE = 120
MAX_NAME = 80
MIN_REASON = 5
ACCEPTED_DEFAULT = ".1c-standards-accepted.txt"

Finding = collections.namedtuple("Finding", "level code path line detail reason")

FLAGS = re.I
NOT_MEMBER = r"(?<![\w.])"
DEF_RE = re.compile(r"^\s*(?:(?:Асинх|Async)\s+)?(Процедура|Функция|Procedure|Function)\s+(\w+)\s*\(", FLAGS)
END_RE = re.compile(r"^\s*(?:КонецПроцедуры|КонецФункции|EndProcedure|EndFunction)\b", FLAGS)
EXPORT_RE = re.compile(r"\b(?:Экспорт|Export)\b", FLAGS)
GOTO_RE = re.compile(NOT_MEMBER + r"(?:Перейти|Goto)\s+~", FLAGS)
EMPTY_EXCEPT_RE = re.compile(NOT_MEMBER + r"(?:Исключение|Except)\b[\s;]*(?:КонецПопытки|EndTry)\b", FLAGS)
MESSAGE_RE = re.compile(NOT_MEMBER + r"(?:Сообщить|Message)\s*\(", FLAGS)
# Список методов — как у диагностики BSLLS:UsingModalWindows (методы глобального контекста).
MODAL_RE = re.compile(NOT_MEMBER + r"(Вопрос|ОткрытьФормуМодально|ОткрытьЗначение|Предупреждение|ВвестиДату"
                      r"|ВвестиЗначение|ВвестиСтроку|ВвестиЧисло|УстановитьВнешнююКомпоненту"
                      r"|УстановитьРасширениеРаботыСФайлами|УстановитьРасширениеРаботыСКриптографией|ПоместитьФайл"
                      r"|DoQueryBox|OpenFormModal|OpenValue|DoMessageBox|InputDate|InputValue|InputString|InputNumber"
                      r"|InstallAddIn|InstallFileSystemExtension|InstallCryptoExtension|PutFile)\s*\(", FLAGS)
EXEC_RE = re.compile(NOT_MEMBER + r"(?:(Выполнить|Вычислить|Execute|Eval)\s*\(|(Выполнить|Execute)\s+[\w\"])", FLAGS)
SAFE_MODE_RE = re.compile(r"(?:УстановитьБезопасныйРежим|SetSafeMode)\s*\(\s*(?:Истина|True)\b", FLAGS)
SELECT_ALL_RE = re.compile(
    r"(?<!\w)(?:ВЫБРАТЬ|SELECT)(?:\s+(?:РАЗРЕШЕННЫЕ|РАЗЛИЧНЫЕ|ALLOWED|DISTINCT|(?:ПЕРВЫЕ|TOP)\s+\d+))*\s+\*"
    r"|(?<!\w)\w+\.\*(?=\s*(?:,|ИЗ\b|FROM\b|ПОМЕСТИТЬ\b|INTO\b))", FLAGS)
LOOP_OPEN_RE = re.compile(NOT_MEMBER + r"(?:Цикл|Do)\b", FLAGS)
LOOP_CLOSE_RE = re.compile(NOT_MEMBER + r"(?:КонецЦикла|EndDo)\b", FLAGS)
QUERY_RE = re.compile(
    r"(?:Новый|New)\s+(?:Запрос|Query)\b"
    r"|\w*(?:Запрос|Query)\w*\s*\.\s*(?:Выполнить|ВыполнитьПакет|ВыполнитьПакетСПромежуточнымиДанными"
    r"|Execute|ExecuteBatch|ExecuteBatchWithIntermediateData)\s*\(", FLAGS)
# Обращения к базе помимо запроса: поиск по реквизиту, чтение объекта и записи регистра менеджером записи.
DB_READ_RE = re.compile(
    r"\.\s*(?:НайтиПоКоду|НайтиПоНаименованию|НайтиПоРеквизиту|НайтиПоНомеру|ПолучитьОбъект|СоздатьМенеджерЗаписи"
    r"|FindByCode|FindByDescription|FindByAttribute|FindByNumber|GetObject|CreateRecordManager)\s*\(", FLAGS)
CALL_RE = re.compile(NOT_MEMBER + r"(\w+)\s*\(")
DEREF_RE = re.compile(
    r"\.\s*(?:ПолучитьОбъект|GetObject)\s*\(\s*\)\s*\.\s*(\w+)\b(?!\s*\()"
    r"|(?<!\w)(\w*Ссылка|Ref)\s*\.\s*(\w+)\b(?!\s*\()", FLAGS)
USER_TEXT_RE = re.compile(
    NOT_MEMBER + r"(?:ВызватьИсключение|Raise)\b"
    r"|" + NOT_MEMBER + r"(?:Сообщить|Предупреждение|Вопрос|ПоказатьПредупреждение|ПоказатьВопрос"
    r"|ПоказатьОповещениеПользователя|Состояние)\s*\("
    r"|\.\s*СообщитьПользователю\s*\("
    r"|\.\s*(?:Заголовок|Подсказка)\s*="
    r"|(?<!\w)\w*(?:Текст(?:Ошибки|Сообщения|Предупреждения|Вопроса)|ОписаниеОшибки|СообщениеОбОшибке)\w*\s*="
    r"|(?<!\w)(?!\w*(?:Запрос|Query|Схем))\w+\s*\.\s*Текст\s*=", FLAGS)
QUERY_TEXT_RE = re.compile(r"(?<!\w)(?:ВЫБРАТЬ|SELECT|УНИЧТОЖИТЬ|DROP)(?!\w)")
NSTR_RE = re.compile(r"(?<!\w)(?:НСтр|NStr)\s*\(", FLAGS)
PROSE_RE = re.compile(r"[А-Яа-яЁё]{2,}\s+[А-Яа-яЁё]{2,}")
COMMENTED_CODE_RE = re.compile(
    r"^(?:(?:Если|ИначеЕсли|If|ElsIf)\b.+\b(?:Тогда|Then)"
    r"|(?:Для|Пока|For|While)\b.+\b(?:Цикл|Do)"
    r"|(?:КонецЕсли|КонецЦикла|КонецПопытки|EndIf|EndDo|EndTry)\s*;"
    r"|(?:Возврат|Return)(?:\s+[^\s;]+)?\s*;"
    r"|(?:Процедура|Функция|Procedure|Function)\s+\w+\s*\(.*"
    r"|(?:КонецПроцедуры|КонецФункции|EndProcedure|EndFunction)"
    r"|[\w.\[\]\"]+\s*=\s*[^=\s].*;"
    r"|[\w.]+\s*\(.*\)\s*;)$", FLAGS)
MARKER_OPEN_RE, MARKER_CLOSE_RE = re.compile(r"^\s*\+{3}(?!\+)\s*\S"), re.compile(r"^\s*-{3}(?!-)\s*\S")
SUPPRESS_RE = re.compile(r"check-1c:ignore\b\s*([\w\s,]*?)\s*(?:(?:—|–|-|:)\s*(.*))?$", FLAGS)
PARAMS_DOC_RE = re.compile(r"^\s*(?:Параметры|Parameters)\s*:", FLAGS | re.M)
RETURN_DOC_RE = re.compile(r"^\s*(?:Возвращаемое\s+значение|Returns)\s*:", FLAGS | re.M)


def snippet(text, limit=70):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "…"


def lex(text):
    """Разбирает модуль построчно: (код без литералов и комментариев, текст комментария или None, только литералы)."""
    lines, in_str = [], False
    for raw in text.split("\n"):
        raw = raw.rstrip("\r")
        code, strs, comment, i, n = [], [], None, 0, len(raw)
        if in_str:
            if raw.lstrip().startswith("|"):
                i = raw.index("|") + 1
                code.append(" " * i)
                strs.append(" " * i)
            else:
                in_str = False  # литерал не продолжен строкой «|…» — считаем закрытым
        while i < n:
            ch = raw[i]
            if in_str:
                if ch == '"' and i + 1 < n and raw[i + 1] == '"':
                    code.append("  ")
                    strs.append("  ")
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
                    code.append('"')
                    strs.append(" ")
                else:
                    code.append(" ")
                    strs.append(ch)
            elif ch == '"':
                in_str = True
                code.append('"')
                strs.append(" ")
            elif ch == "/" and i + 1 < n and raw[i + 1] == "/":
                comment = raw[i + 2:]
                break
            else:
                code.append(ch)
                strs.append(" ")
            i += 1
        lines.append((raw, "".join(code), comment, "".join(strs)))
    return lines


class Method:
    __slots__ = ("name", "is_function", "export", "start", "end", "directives", "doc", "doc_lines", "has_params")


def find_methods(lines):
    methods, i, n = [], 0, len(lines)
    while i < n:
        m = DEF_RE.match(lines[i][1])
        if not m:
            i += 1
            continue
        method = Method()
        method.name = m.group(2)
        method.is_function = m.group(1).lower() in ("функция", "function")
        method.start = i
        # Закрывающая скобка параметров: описание параметров может занимать несколько строк.
        depth, pos, j, params = 0, m.end() - 1, i, []
        tail = ""
        while j < n and j < i + 200:
            code = lines[j][1]
            closed = False
            while pos < len(code):
                if code[pos] == "(":
                    depth += 1
                elif code[pos] == ")":
                    depth -= 1
                    if depth == 0:
                        tail = code[pos + 1:]
                        closed = True
                        break
                elif depth == 1:
                    params.append(code[pos])
                pos += 1
            if closed:
                break
            j, pos = j + 1, 0
        method.has_params = bool("".join(params).strip())
        method.export = bool(EXPORT_RE.search(tail))
        end = j
        while end < n and not END_RE.match(lines[end][1]):
            end += 1
        method.end = min(end, n - 1)
        # Вверх от объявления: директивы и аннотации (&…), над ними — комментарий-описание.
        directives, doc, doc_lines, k = [], [], [], i - 1
        while k >= 0:
            code, comment = lines[k][1].strip(), lines[k][2]
            if code.startswith("&"):
                directives.append(code.lower())
            elif not code and comment is not None:
                if not SUPPRESS_RE.search(comment):
                    doc.append(comment)
                doc_lines.append(k)
            else:
                break
            k -= 1
        method.directives = " ".join(directives)
        method.doc = "\n".join(reversed(doc))
        method.doc_lines = doc_lines
        methods.append(method)
        i = method.end + 1
    return methods


class Context:
    """Сведения о конфигурации или расширении, общие для всех файлов одного состояния (HEAD или база)."""

    def __init__(self, read, prefix=None):
        self.read = read
        self._adopted = {}
        self._server = {}
        cfg = read("Configuration.xml") or ""
        self.is_extension = "<ConfigurationExtensionPurpose>" in cfg
        m = re.search(r"<NamePrefix>([^<]*)</NamePrefix>", cfg)
        self.prefix = prefix if prefix is not None else (m.group(1).strip() if m else "")
        m = re.search(r"<ModalityUseMode>\s*(\w+)\s*</ModalityUseMode>", cfg)
        self.modal_allowed = bool(m) and m.group(1) == "Use"

    def adopted(self, xml_rel):
        """Объект из файла описания заимствован расширением (у собственного объекта заимствованных частей нет)."""
        if xml_rel not in self._adopted:
            text = self.read(xml_rel)
            self._adopted[xml_rel] = None if text is None else "<ObjectBelonging>Adopted</ObjectBelonging>" in text
        return self._adopted[xml_rel]

    def owner_adopted(self, rel):
        """Модуль или вложенный объект принадлежит заимствованному объекту; None — описание владельца не найдено."""
        parts = rel.split("/")
        candidates = [owner_xml(rel)]
        if len(parts) >= 3:
            candidates.append("/".join(parts[:2]) + ".xml")
        for xml_rel in candidates:
            if xml_rel and xml_rel != rel and self.adopted(xml_rel) is not None:
                return self.adopted(xml_rel)
        return None

    def client_only_module(self, rel):
        parts = rel.split("/")
        if "CommonModules" not in parts[:-1]:
            return False
        idx = parts.index("CommonModules")
        xml_rel = "/".join(parts[:idx + 1] + [parts[idx + 1] + ".xml"])
        if xml_rel not in self._server:
            text = self.read(xml_rel) or ""
            self._server[xml_rel] = not re.search(r"<Server>\s*false\s*</Server>", text, re.I)
        return not self._server[xml_rel]


def owner_xml(rel):
    """Файл описания объекта, которому принадлежит модуль или вложенный объект; None — объект верхнего уровня."""
    parts = rel.split("/")
    for marker in ("Forms", "Templates", "Commands"):
        if marker in parts[2:-1]:
            idx = parts.index(marker, 2)
            if rel.endswith(".bsl") or idx + 2 < len(parts):
                return "/".join(parts[:idx + 2]) + ".xml"
    if len(parts) >= 3:
        return "/".join(parts[:2]) + ".xml"
    return None


def check_bsl(rel, text, ctx):
    lines = lex(text)
    methods = find_methods(lines)
    found = []

    def add(code, idx, detail):
        found.append((code, idx, detail))

    doc_lines = {k for m in methods for k in m.doc_lines}
    method_at = {}
    for m in methods:
        for k in range(m.start, m.end + 1):
            method_at[k] = m

    for idx, (raw, code, comment, strs) in enumerate(lines):
        if len(raw) > MAX_LINE:
            add("LineLength", idx, f"{snippet(raw)}")
        if GOTO_RE.search(code):
            add("UsingGoto", idx, snippet(raw))
        is_def = bool(DEF_RE.match(code))
        if not is_def and MESSAGE_RE.search(code):
            add("DeprecatedMessage", idx, snippet(raw))
        if not is_def and not ctx.modal_allowed:
            m = MODAL_RE.search(code)
            if m:
                add("UsingModalWindows", idx, f"{m.group(1)}: {snippet(raw)}")
        m = USER_TEXT_RE.search(code)
        if (m and not is_def and not NSTR_RE.search(code) and PROSE_RE.search(strs[m.start():])
                and not QUERY_TEXT_RE.search(strs)):
            add("NotLocalizedString", idx, snippet(raw))
        if not is_def:
            for m in DEREF_RE.finditer(code):
                add("ReadingAttributeFromDatabase", idx, snippet(m.group(0).lstrip(". ")))

    # Закомментированный код: одна находка на блок подряд идущих строк-комментариев; описания методов не в счёт.
    # Внутри пары меток изменения типового кода закомментированный оригинал обязателен; метка без пары ничего не снимает.
    marked, opened = set(), None
    for idx, (raw, code, comment, strs) in enumerate(lines):
        if code.strip() or comment is None:
            continue
        if MARKER_OPEN_RE.match(comment):
            opened = idx
        elif MARKER_CLOSE_RE.match(comment) and opened is not None:
            marked.update(range(opened, idx + 1))
            opened = None
    in_block = False
    for idx, (raw, code, comment, strs) in enumerate(lines):
        if code.strip() or comment is None:
            in_block = False
            continue
        if idx in marked or idx in doc_lines or SUPPRESS_RE.search(comment):
            continue
        if COMMENTED_CODE_RE.match(comment.strip()):
            if not in_block:
                add("CommentedCode", idx, snippet(comment))
            in_block = True

    code_text = "\n".join(line[1] for line in lines)
    for m in EMPTY_EXCEPT_RE.finditer(code_text):
        idx = code_text.count("\n", 0, m.start())
        owner = method_at.get(idx)
        add("MissingCodeTryCatchEx", idx, f"метод {owner.name}" if owner else "тело модуля")
    str_text = "\n".join(line[3] for line in lines)
    for m in SELECT_ALL_RE.finditer(str_text):
        idx = str_text.count("\n", 0, m.start())
        add("SelectAll", idx, snippet(m.group(0)))

    client_module = ctx.client_only_module(rel)
    # Методы модуля, которые сами выполняют запрос: их вызов в цикле — тоже запрос в цикле (один уровень вложенности).
    querying = {m.name.casefold() for m in methods
                if any(QUERY_RE.search(lines[k][1]) for k in range(m.start + 1, m.end + 1))}
    prefix_required = False
    if ctx.is_extension and ctx.prefix:
        prefix_required = bool(ctx.owner_adopted(rel))
    for m in methods:
        if m.export and not m.doc.strip():
            add("PublicMethodsDescription", m.start, f"метод {m.name}")
        elif m.export:
            if m.has_params and not PARAMS_DOC_RE.search(m.doc):
                add("MissingParameterDescription", m.start, f"метод {m.name}")
            if m.is_function and not RETURN_DOC_RE.search(m.doc):
                add("MissingReturnedValueDescription", m.start, f"метод {m.name}")
        if prefix_required and not m.name.casefold().startswith(ctx.prefix.casefold()):
            add("ExtensionPrefix", m.start, f"метод {m.name} без префикса {ctx.prefix}")
        client = client_module or ("&наклиенте" in m.directives and "насервере" not in m.directives)
        safe, depth = False, 0
        for idx in range(m.start + 1, m.end + 1):
            code = lines[idx][1]
            if not client and not safe and EXEC_RE.search(code):
                add("ExecuteExternalCode", idx, f"метод {m.name}: {snippet(lines[idx][0])}")
            if SAFE_MODE_RE.search(code):
                safe = True
            depth = max(0, depth - len(LOOP_CLOSE_RE.findall(code)))
            if depth > 0:
                called = next((c.group(1) for c in CALL_RE.finditer(code) if c.group(1).casefold() in querying), None)
                if QUERY_RE.search(code) or DB_READ_RE.search(code):
                    add("CreateQueryInCycle", idx, f"метод {m.name}: {snippet(lines[idx][0])}")
                elif called:
                    add("CreateQueryInCycle", idx, f"метод {m.name}: вызов {called} с запросом внутри")
            depth += len(LOOP_OPEN_RE.findall(code))

    # Подавления: комментарий действует на свою строку, а стоящий отдельно — на следующую строку кода.
    suppress = collections.defaultdict(dict)
    for idx, (raw, code, comment, strs) in enumerate(lines):
        m = SUPPRESS_RE.search(comment) if comment is not None else None
        if not m:
            continue
        codes = [c for c in re.split(r"[\s,]+", m.group(1)) if c]
        reason = (m.group(2) or "").strip()
        if not codes or len(reason) < MIN_REASON:
            add("SuppressionWithoutReason", idx, snippet(raw))
            continue
        target = idx
        if not code.strip():
            target = idx + 1
            while target < len(lines) and (not lines[target][1].strip() or lines[target][1].strip().startswith("&")):
                target += 1
        for c in codes:
            suppress[target][c] = reason

    result = []
    for code, idx, detail in sorted(found, key=lambda f: (f[1], f[0])):
        reason = suppress.get(idx, {}).get(code) if code != "SuppressionWithoutReason" else None
        result.append(Finding(SUPPRESSED if reason else LEVELS[code], code, rel, idx + 1, detail, reason))
    return result


def local(tag):
    return tag.rsplit("}", 1)[-1]


def check_xml(rel, text, ctx):
    if "<MetaDataObject" not in text[:4000]:
        return []
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as exc:
        print(f"{rel}: XML не разобран ({exc}) — файл пропущен", file=sys.stderr)
        return []
    top = next(iter(root), None)
    if top is None:
        return []
    raw_lines = text.split("\n")

    def line_of(name):
        needle = f"<Name>{name}</Name>"
        return next((i + 1 for i, line in enumerate(raw_lines) if needle in line), 1)

    def child(el, name):
        return next((c for c in el if local(c.tag) == name), None)

    found = []
    top_adopted = False
    nested = rel.count("/") >= 2
    for el in root.iter():
        props = child(el, "Properties")
        name_el = child(props, "Name") if props is not None else None
        if name_el is None or not (name_el.text or "").strip():
            continue
        name, kind = name_el.text.strip(), local(el.tag)
        belonging = child(props, "ObjectBelonging")
        own = belonging is None or (belonging.text or "").strip() != "Adopted"
        if el is top:
            top_adopted = not own
        if len(name) > MAX_NAME:
            found.append(("MetadataObjectNameLength", line_of(name), f"{kind} {snippet(name, 40)} — {len(name)} > {MAX_NAME}"))
        synonym = child(props, "Synonym")
        if own and synonym is not None and not any(
                local(c.tag) == "content" and (c.text or "").strip() for c in synonym.iter()):
            found.append(("MdoSynonymEmpty", line_of(name), f"{kind} {name}"))
        if ctx.is_extension and ctx.prefix and own and kind != "Configuration":
            if el is top:
                needs = not nested or ctx.owner_adopted(rel) is not False
            else:
                needs = top_adopted
            if needs and not name.casefold().startswith(ctx.prefix.casefold()):
                found.append(("ExtensionPrefix", line_of(name), f"{kind} {name} без префикса {ctx.prefix}"))
    return [Finding(LEVELS[code], code, rel, line, detail, None) for code, line, detail in found]


def load_accepted(path):
    rules = []
    for no, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        body, sep, reason = line.partition(" # ")
        fields = body.split(None, 2)
        if not sep or len(reason.strip()) < MIN_REASON or len(fields) < 2 or fields[0] not in LEVELS:
            raise ValueError(f"{path}:{no}: нужна строка «<код> <файл или шаблон> [часть описания] # причина»: {raw}")
        rules.append((fields[0], fields[1], fields[2] if len(fields) > 2 else "", reason.strip()))
    return rules


def accepted_scope(root, accepted):
    """Путь каталога исходников от каталога файла принятых находок с «/» на конце; пусто — каталог не внутри него."""
    try:
        rel = root.resolve().relative_to(accepted.resolve().parent).as_posix()
    except ValueError:
        return ""
    return "" if rel == "." else rel + "/"


def apply_accepted(findings, rules, scope=""):
    result = []
    for f in findings:
        if f.level != SUPPRESSED and f.code != "SuppressionWithoutReason":
            for code, pattern, part, reason in rules:
                # Шаблон — путь от каталога исходников либо, чтобы различать каталоги проекта, от каталога файла (#193).
                matched = fnmatch.fnmatchcase(f.path, pattern) or \
                    (scope and fnmatch.fnmatchcase(scope + f.path, pattern))
                if code == f.code and matched and part in f.detail:
                    f = f._replace(level=SUPPRESSED, reason=reason)
                    break
        result.append(f)
    return result


def scan(files, read, prefix, rules, scope=""):
    ctx = Context(read, prefix)
    findings = []
    for rel in files:
        text = read(rel)
        if text is None:
            continue
        if rel.endswith(".bsl"):
            findings.extend(check_bsl(rel, text, ctx))
        elif rel.endswith(".xml"):
            findings.extend(check_xml(rel, text, ctx))
    return apply_accepted(findings, rules, scope)


def cached(fn):
    cache = {}

    def read(rel):
        if rel not in cache:
            cache[rel] = fn(rel)
        return cache[rel]
    return read


def fs_reader(root):
    def read(rel):
        path = root / rel
        try:
            return path.read_text(encoding="utf-8-sig", errors="replace") if path.is_file() else None
        except OSError:
            return None
    return cached(read)


def git(root, *args):
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=root, capture_output=True, check=False)


def git_reader(root, rev):
    def read(rel):
        res = git(root, "show", f"{rev}:./{rel}")
        if res.returncode != 0:
            return None
        text = res.stdout.decode("utf-8", errors="replace")
        return text[1:] if text.startswith("﻿") else text
    return cached(read)


def fmt(f):
    line = f"{f.level} {f.code} {f.path}:{f.line} {f.detail}"
    return f"{line} [причина: {f.reason}]" if f.reason else line


def key(f):
    return (f.level, f.code, f.path, f.detail)


def main():
    ap = argparse.ArgumentParser(description="Проверки исходников 1С по стандартам разработки")
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--base", help="коммит-база: проверить файлы, изменённые в <база>..HEAD, вывести новые находки")
    ap.add_argument("--prefix", help="префикс расширения (по умолчанию <NamePrefix> из Configuration.xml)")
    ap.add_argument("--accepted", type=pathlib.Path, help=f"файл принятых находок (по умолчанию {ACCEPTED_DEFAULT})")
    args = ap.parse_args()
    root = args.root
    if not root.is_dir():
        print(f"нет каталога {root}", file=sys.stderr)
        return 2
    accepted = args.accepted
    if accepted is None and pathlib.Path(ACCEPTED_DEFAULT).is_file():
        accepted = pathlib.Path(ACCEPTED_DEFAULT)
    rules = []
    scope = ""
    if accepted is not None:
        try:
            rules = load_accepted(accepted)
            scope = accepted_scope(root, accepted)
        except (OSError, ValueError) as exc:
            print(exc, file=sys.stderr)
            return 2

    if args.base:
        res = git(root, "diff", "-z", "--name-only", "--no-renames", "--diff-filter=AM", "--relative",
                  args.base, "HEAD", "--", ".")
        if res.returncode != 0:
            print(f"git diff {args.base} HEAD: {res.stderr.decode('utf-8', errors='replace').strip()}", file=sys.stderr)
            return 2
        files = sorted(p for p in res.stdout.decode("utf-8").split("\0") if p.endswith((".bsl", ".xml")))
        head = scan(files, fs_reader(root), args.prefix, rules, scope)
        base = scan(files, git_reader(root, args.base), args.prefix, rules, scope)
        budget = collections.Counter(key(f) for f in base if f.level != SUPPRESSED)
        findings = []
        for f in head:
            if f.level != SUPPRESSED and budget[key(f)] > 0:
                budget[key(f)] -= 1  # находка была и в базе — не новая
                continue
            findings.append(f)
        summary = f"изменённых файлов: {len(files)}, находок в них в базе {args.base[:12]}: " \
                f"{sum(1 for f in base if f.level != SUPPRESSED)}, новых"
    else:
        files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.suffix in (".bsl", ".xml"))
        findings = scan(files, fs_reader(root), args.prefix, rules, scope)
        summary = f"файлов: {len(files)}, находок"

    for level in (ERROR, WARNING, SUPPRESSED):
        for f in findings:
            if f.level == level:
                print(fmt(f))
    count = collections.Counter(f.level for f in findings)
    print(f"{summary}: блокирующих {count[ERROR]}, предупреждений {count[WARNING]}, подавлено {count[SUPPRESSED]}",
          file=sys.stderr)
    return 1 if count[ERROR] else 0


if __name__ == "__main__":
    sys.exit(main())
