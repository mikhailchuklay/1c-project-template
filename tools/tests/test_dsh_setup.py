#!/usr/bin/env python3
"""Тесты tools/dsh-setup.py без DSH: временный проект и временный HOME, DSH_ROOT указывает в пустоту.

    python3 tools/tests/test_dsh_setup.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dsh-setup.py")


class DshSetup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        self.root = os.path.join(self.tmp.name, "proj")
        os.makedirs(os.path.join(self.root, ".cursor/skills/demo"))
        os.makedirs(os.path.join(self.root, ".git/info"))
        os.makedirs(os.path.join(self.home, ".cursor"))
        self.write(".cursor/mcp.json", {"mcpServers": {
            "1c-code-metadata-mcp": {"url": "http://mcp:8000/mcp"},
            "1c-graph-metadata-mcp": {"url": "http://mcp:8006/{PROJECT_SLUG}/mcp"},
            "1c-data-mcp": {"url": "{INFOBASE_PUBLISH_URL}/hs/mcp"},
            "1C-docs-mcp": {"url": "http://docs:8003/mcp"},
            "platform-tools": {"command": "bash", "args": ["tools/mcp-platform-tools-launcher.sh"]},
        }})
        with open(os.path.join(self.home, ".cursor/mcp.json"), "w") as f:
            json.dump({"mcpServers": {"jira": {"url": "https://jira/mcp", "headers": {"X-API-Key": "secret-value-1234567890"}},
                                      "platform-tools": {"command": "other"}}}, f)
        with open(os.path.join(self.root, ".dev.env"), "w") as f:
            f.write("INFOBASE_ROLE=dev\n")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, doc):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(doc, f)

    def run_setup(self, *args):
        env = dict(os.environ, HOME=self.home, DSH_ROOT=os.path.join(self.tmp.name, "no-dsh"))
        env.pop("DSH_HOME", None)
        r = subprocess.run([sys.executable, "-I", SCRIPT, "--project-root", self.root, *args],
                           env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def load_home(self, rel):
        with open(os.path.join(self.home, rel), encoding="utf-8") as f:
            return json.load(f)

    def read(self, rel):
        with open(os.path.join(self.root, rel)) as f:
            return f.read()

    def test_dry_run_writes_nothing_and_masks_secrets(self):
        out = self.run_setup()
        self.assertFalse(os.path.exists(os.path.join(self.root, ".mcp.json")))
        self.assertEqual(self.read(".dev.env"), "INFOBASE_ROLE=dev\n")
        self.assertNotIn("secret-value-1234567890", out)
        self.assertIn("DSH не найден", out)

    def test_apply_and_repeat(self):
        self.run_setup("--apply")
        devenv = self.read(".dev.env")
        self.assertTrue(devenv.startswith("INFOBASE_ROLE=dev\n"))
        self.assertIn("ONEC_MCP_CODE_URL=http://mcp:8000/mcp", devenv)
        self.assertIn("ONEC_MCP_GRAPH=off", devenv)  # незаполненная заготовка
        self.assertIn("ONEC_MCP_DATA=on", devenv)
        mcp = json.loads(self.read(".mcp.json"))["mcpServers"]
        self.assertEqual(set(mcp), {"platform-tools", "jira"})
        self.assertEqual(mcp["platform-tools"]["command"], "bash")  # проектный сервер побеждает общий
        self.assertEqual(oct(os.stat(os.path.join(self.root, ".mcp.json")).st_mode & 0o777), "0o600")
        self.assertEqual(os.readlink(os.path.join(self.root, ".dsh/skills")), "../.cursor/skills")
        self.assertIn(".dsh/", self.read(".git/info/exclude"))
        general = self.load_home(".dsh/onec-mcp-settings.json")
        self.assertEqual(general["values"]["ONEC_MCP_DOCS_URL"], "http://docs:8003/mcp")
        ws = self.load_home(".dsh/storages/workspace.json")
        self.assertEqual([w["path"] for w in ws["tables"]["workspaces"].values()], [os.path.realpath(self.root)])
        # первый запуск изменил существующий .dev.env — его копия ожидаема; повтор новых копий не делает
        baks = sorted(f for f in os.listdir(self.root) if ".bak-dsh-" in f)
        self.assertEqual([b.split(".bak-dsh-")[0] for b in baks], [".dev.env"])
        out = self.run_setup("--apply")
        self.assertEqual(self.read(".dev.env").count("# >>> dsh-setup"), 1)
        self.assertNotIn("  * ", out)
        self.assertEqual(sorted(f for f in os.listdir(self.root) if ".bak-dsh-" in f), baks)

    def test_override_and_old_block(self):
        with open(os.path.join(self.root, ".dev.env"), "a") as f:
            f.write("# >>> dsh-from-cursor: старый блок\nONEC_MCP_CODE=off\n# <<< dsh-from-cursor\n")
        self.write(".dsh/mcp.override.json", {"mcpServers": {"jira": {"url": "https://metamcp/jira/mcp"}}})
        self.run_setup("--apply", "--no-workspace")
        devenv = self.read(".dev.env")
        self.assertNotIn("dsh-from-cursor", devenv)
        self.assertNotIn("ONEC_MCP_CODE=off", devenv)
        self.assertEqual(json.loads(self.read(".mcp.json"))["mcpServers"]["jira"]["url"], "https://metamcp/jira/mcp")
        self.assertFalse(os.path.exists(os.path.join(self.home, ".dsh/storages/workspace.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
