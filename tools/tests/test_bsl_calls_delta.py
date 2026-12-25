#!/usr/bin/env python3
"""Проверка tools/lib/bsl_calls_delta.py: новые находки check-bsl-calls к базе (release-gate.sh, шаг check-bsl-calls).

Находки файлов вне git (полная выгрузка типовой рядом со своими объектами под git) новыми не считаются;
находки в файлах под git сравниваются с базой без номеров строк. Платформа 1С и git не нужны.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
DELTA = TOOLS / "lib" / "bsl_calls_delta.py"
GATE = TOOLS / "release-gate.sh"

TYPICAL = "UNDEFINED Catalogs/ВидыНоменклатуры/Ext/ObjectModule.bsl:12 ЭтоНовый"
OWN_OLD = "UNDEFINED CommonModules/ао1к_Обмен/Ext/Module.bsl:40 СтараяНаходка"
OWN_NEW = "NOMETHOD  CommonModules/ао1к_Обмен/Ext/Module.bsl:55 ао1к_Сервис.НетТакого"
OWN_FILE = "CommonModules/ао1к_Обмен/Ext/Module.bsl"


class Delta(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_delta(self, base, head, tracked=None):
        (self.dir / "base.txt").write_text("".join(f"{l}\n" for l in base), encoding="utf-8")
        (self.dir / "head.txt").write_text("".join(f"{l}\n" for l in head), encoding="utf-8")
        cmd = [sys.executable, "-I", str(DELTA), str(self.dir / "base.txt"), str(self.dir / "head.txt")]
        if tracked is not None:
            (self.dir / "tracked.txt").write_text("".join(f"{l}\n" for l in tracked), encoding="utf-8")
            cmd += ["--tracked", str(self.dir / "tracked.txt")]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=False)
        return res.returncode, res.stdout

    def test_untracked_typical_findings_are_not_new(self):
        rc, out = self.run_delta([OWN_OLD], [TYPICAL, OWN_OLD], tracked=[OWN_FILE])
        self.assertEqual(rc, 0, out)
        self.assertIn("новых 0", out)
        self.assertIn("вне git пропущено 1", out)

    def test_new_finding_in_tracked_file_fails(self):
        rc, out = self.run_delta([OWN_OLD], [TYPICAL, OWN_OLD, OWN_NEW], tracked=[OWN_FILE])
        self.assertEqual(rc, 1, out)
        self.assertIn("ао1к_Сервис.НетТакого", out)
        self.assertNotIn("ВидыНоменклатуры", out)

    def test_line_shift_is_not_new(self):
        moved = OWN_OLD.replace(":40 ", ":47 ")
        rc, out = self.run_delta([OWN_OLD], [moved], tracked=[OWN_FILE])
        self.assertEqual(rc, 0, out)

    def test_without_tracked_or_with_empty_list_compares_everything(self):
        for tracked in (None, []):
            rc, out = self.run_delta([OWN_OLD], [TYPICAL, OWN_OLD], tracked=tracked)
            self.assertEqual(rc, 1, out)
            self.assertIn("ВидыНоменклатуры", out)

    def test_all_files_tracked_keeps_old_behaviour(self):
        tracked = [OWN_FILE, "Catalogs/ВидыНоменклатуры/Ext/ObjectModule.bsl"]
        rc, out = self.run_delta([OWN_OLD], [TYPICAL, OWN_OLD], tracked=tracked)
        self.assertEqual(rc, 1, out)
        self.assertNotIn("вне git", out)

    def test_gate_uses_library(self):
        text = GATE.read_text(encoding="utf-8")
        start = text.index("step_bsl_calls_delta() {")
        body = text[start:text.index("\n}\n", start)]
        self.assertIn('"$TOOLS/lib/bsl_calls_delta.py"', body)
        self.assertIn("ls-files", body)
        self.assertIn("--tracked", body)


if __name__ == "__main__":
    unittest.main()
