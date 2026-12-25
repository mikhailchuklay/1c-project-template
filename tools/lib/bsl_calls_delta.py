#!/usr/bin/env python3
"""Новые находки check-bsl-calls.py к базовому коммиту (release-gate.sh, шаг check-bsl-calls).

  bsl_calls_delta.py <находки базы> <находки HEAD> [--tracked <файл>]

Находки сравниваются без номеров строк. С --tracked (пути файлов под git относительно каталога исходников,
по строке) из находок HEAD берутся только находки в этих файлах. База выгружается из git, HEAD читается
из рабочего каталога: в проекте, где в каталоге лежит полная выгрузка типовой, а под git только свои объекты
(выгрузка из хранилища вне git), находки типовых модулей есть только в HEAD и без отбора считались новыми
(ао1к, BM-1769, 25.12.2026). Пустой или отсутствующий список отбор выключает.
Код: 0 — новых нет, 1 — есть.
"""
import argparse
import collections
import re
import sys


def load(path):
    with open(path, encoding="utf-8") as f:
        return collections.Counter(re.sub(r":\d+ ", " ", line.strip()) for line in f if line.strip())


def finding_file(finding):
    # «UNDEFINED <путь> <имя>» после снятия номера строки; путь выгрузки пробелов не содержит.
    parts = finding.split()
    return parts[1] if len(parts) > 1 else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("head")
    ap.add_argument("--tracked")
    args = ap.parse_args()
    base, head = load(args.base), load(args.head)
    skipped = 0
    if args.tracked:
        with open(args.tracked, encoding="utf-8") as f:
            tracked = {line.strip().replace("\\", "/") for line in f if line.strip()}
        if tracked:
            kept = collections.Counter({k: v for k, v in head.items() if finding_file(k).replace("\\", "/") in tracked})
            skipped = sum(head.values()) - sum(kept.values())
            head = kept
    new = head - base
    note = f"; вне git пропущено {skipped}" if skipped else ""
    print(f"Находок: база {sum(base.values())}, HEAD {sum(head.values())}; новых {sum(new.values())}{note}")
    for line in list(new.elements())[:100]:
        print(f"  + {line}")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
