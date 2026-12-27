#!/usr/bin/env python3
"""Гейт по изменению (#198): состав режимов /CheckModules для повторной проверки после полного гейта.

Вызывают tools/release-gate.sh --delta и --verify-report. Читает только git: разницу каталога продукта между коммитом
последнего полного гейта и проверяемой головой и XML-описания изменённых общих модулей в этой голове.

Состав режимов решает таблица ниже — по виду файла модуля и флагам общего модуля. Ключа, которым состав задаётся
вручную, нет: другой состав — правка таблицы PR'ом, с источником. При сомнении — полный состав; изменение метаданных,
добавленный, удалённый или переименованный файл — отказ («нужен полный гейт»).

Основания (таблица с источниками — docs/headless-agent.md, «Гейт по изменению»):
  - общий модуль компилируется в тонком и веб-клиенте только с флагом «Клиент (управляемое приложение)», модуль
    с одним флагом «Сервер» — только на сервере (документация платформы, «Компиляция общих модулей»; стандарт #469);
  - модули объекта, менеджера и сеанса в толстом клиенте управляемого приложения могут компилироваться на клиенте
    (стандарт #680), поэтому -ThickClientManagedApplication для них обязателен;
  - не подтверждено документацией, что режимы -ExternalConnection и -ThickClientManagedApplication не компилируют
    серверные модули, поэтому из состава они не исключаются: исключаются только -ThinClient и -WebClient.
Директивы препроцессора не разбираются: набор контекстов модуля задают его вид и флаги.

Использование: gate_delta.py --dir <каталог продукта> --from <коммит полного гейта> --to <голова> --modes "<режимы полного гейта>"
Вывод — JSON: decision (unchanged | reduced | full | refuse), modes, reason, changed, refusals, table_version.
Код возврата: 0 — решение принято (любое), 2 — ошибка запуска или git.
"""
import argparse
import json
import re
import subprocess
import sys

TABLE_VERSION = 1

# Режимы, в которых серверный модуль не компилируется наверняка. Остальные режимы полного гейта остаются.
CLIENT_ONLY_MODES = ("-ThinClient", "-WebClient")

SERVER_SIDE = "server"   # все режимы полного гейта, кроме CLIENT_ONLY_MODES
FULL = "full"            # все режимы полного гейта

# Модули вне общих модулей: имя файла → (вид, состав, основание).
MODULE_FILES = {
    "ObjectModule.bsl": ("модуль объекта", SERVER_SIDE,
                         "на клиенте компилируется только в толстом клиенте (стандарт #680)"),
    "ManagerModule.bsl": ("модуль менеджера", SERVER_SIDE,
                          "на клиенте компилируется только в толстом клиенте (стандарт #680)"),
    "SessionModule.bsl": ("модуль сеанса", SERVER_SIDE,
                          "на клиенте компилируется только в толстом клиенте (стандарт #680)"),
    "RecordSetModule.bsl": ("модуль набора записей", FULL, "контексты компиляции не подтверждены — полный состав"),
    "ValueManagerModule.bsl": ("модуль менеджера значения", FULL, "контексты компиляции не подтверждены — полный состав"),
    "CommandModule.bsl": ("модуль команды", FULL, "клиентский код команды"),
    "ManagedApplicationModule.bsl": ("модуль управляемого приложения", FULL, "выполняется в клиентских приложениях"),
    "OrdinaryApplicationModule.bsl": ("модуль обычного приложения", FULL, "выполняется в клиентском приложении"),
    "ExternalConnectionModule.bsl": ("модуль внешнего соединения", FULL,
                                     "контексты компиляции не подтверждены — полный состав"),
}

COMMON_MODULE = re.compile(r"^CommonModules/([^/]+)/Ext/Module\.bsl$")
FORM_MODULE = re.compile(r"(^|/)(Forms|CommonForms)/[^/]+/Ext/Form/Module\.bsl$")
FLAGS = ("Server", "ClientManagedApplication", "ServerCall", "Global")


def git(*args):
    res = subprocess.run(["git", "-c", "core.quotePath=false", *args], capture_output=True)
    return res.returncode, res.stdout.decode("utf-8", "replace"), res.stderr.decode("utf-8", "replace")


def common_module_flags(xml):
    """Флаги общего модуля из XML-описания; None у флага, которого в описании нет."""
    flags = {}
    for name in FLAGS:
        m = re.search(rf"<{name}>\s*(true|false)\s*</{name}>", xml)
        flags[name] = None if m is None else m.group(1) == "true"
    return flags


def classify_common_module(name, product_dir, head):
    rc, xml, _ = git("show", f"{head}:{product_dir}/CommonModules/{name}.xml")
    if rc != 0:
        return "общий модуль", FULL, f"нет описания CommonModules/{name}.xml — контекст не определить, полный состав"
    flags = common_module_flags(xml)
    missing = [k for k, v in flags.items() if v is None]
    if missing:
        return ("общий модуль", FULL,
                f"в CommonModules/{name}.xml нет флагов {', '.join(missing)} — контекст не определить, полный состав")
    if flags["ClientManagedApplication"]:
        return "общий модуль, клиент управляемого приложения", FULL, "компилируется в тонком и веб-клиенте (стандарт #469)"
    if flags["ServerCall"]:
        return ("общий модуль, вызов сервера", FULL,
                "экспортные методы вызывает клиентский код; влияние на клиентские режимы не подтверждено — полный состав")
    if flags["Global"]:
        return "общий модуль, глобальный", FULL, "контексты компиляции не подтверждены — полный состав"
    if not flags["Server"]:
        return "общий модуль без флага «Сервер»", FULL, "контексты компиляции не подтверждены — полный состав"
    return ("общий модуль, серверный", SERVER_SIDE,
            "без флага «Клиент (управляемое приложение)» в тонком и веб-клиенте не компилируется (стандарт #469)")


def classify(rel, product_dir, head):
    """(вид, состав, основание) изменённого файла модуля; rel — путь от каталога продукта."""
    m = COMMON_MODULE.match(rel)
    if m:
        return classify_common_module(m.group(1), product_dir, head)
    if FORM_MODULE.search(rel):
        return "модуль формы", FULL, "клиентский код формы"
    base = rel.rsplit("/", 1)[-1]
    if base in MODULE_FILES and "/Ext/" in "/" + rel:
        return MODULE_FILES[base]
    if re.match(r"^(HTTPServices|WebServices)/[^/]+/Ext/Module\.bsl$", rel):
        return "модуль HTTP- или веб-сервиса", FULL, "контексты компиляции не подтверждены — полный состав"
    return "модуль неизвестного вида", FULL, "вид модуля таблице не известен — полный состав"


STATUS_WORDS = {"A": "добавлен", "D": "удалён", "T": "сменил тип", "R": "переименован", "C": "скопирован"}


def decide(product_dir, base, head, full_modes):
    rc, out, err = git("diff", "--name-status", "--no-renames", "-z", base, head, "--", product_dir)
    if rc != 0:
        raise RuntimeError(f"git diff {base} {head} -- {product_dir}: {err.strip()}")
    parts = [p for p in out.split("\0") if p]
    changed, refusals = [], []
    prefix = product_dir.rstrip("/") + "/"
    for status, path in zip(parts[0::2], parts[1::2]):
        rel = path[len(prefix):] if path.startswith(prefix) else path
        st = status[:1]
        if not rel.endswith(".bsl"):
            refusals.append({"path": path, "status": st,
                             "why": "изменены метаданные или файл, который не является модулем"})
            continue
        if st != "M":
            refusals.append({"path": path, "status": st,
                             "why": f"файл модуля {STATUS_WORDS.get(st, 'изменён как ' + st)}: меняется состав модулей"})
            continue
        kind, scope, why = classify(rel, product_dir, head)
        modes = list(full_modes) if scope == FULL else [m for m in full_modes if m not in CLIENT_ONLY_MODES]
        changed.append({"path": path, "status": st, "kind": kind, "modes": modes, "why": why})
    result = {"table_version": TABLE_VERSION, "full_modes": list(full_modes), "changed": changed, "refusals": refusals}
    if refusals:
        result.update(decision="refuse", modes=[],
                      reason="изменения, которые таблица режимов не оценивает: " + "; ".join(
                          sorted({r["why"] for r in refusals})))
        return result
    if not changed:
        result.update(decision="unchanged", modes=[], reason="каталог продукта после полного гейта не менялся")
        return result
    needed = {m for c in changed for m in c["modes"]}
    modes = [m for m in full_modes if m in needed]
    if modes == list(full_modes):
        widest = [c for c in changed if c["modes"] == list(full_modes)]
        result.update(decision="full", modes=modes,
                      reason="полный состав режимов: " + "; ".join(sorted({f"{c['kind']} — {c['why']}" for c in widest})))
    else:
        result.update(decision="reduced", modes=modes,
                      reason="изменены только модули, которые в режимах " + " ".join(
                          m for m in full_modes if m not in modes) + " не компилируются: " + "; ".join(
                          sorted({c["kind"] for c in changed})))
    return result


def main():
    ap = argparse.ArgumentParser(description="Состав режимов /CheckModules для гейта по изменению")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--from", dest="base", required=True)
    ap.add_argument("--to", dest="head", required=True)
    ap.add_argument("--modes", required=True)
    a = ap.parse_args()
    try:
        result = decide(a.dir, a.base, a.head, a.modes.split())
    except RuntimeError as err:
        print(err, file=sys.stderr)
        return 2
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
