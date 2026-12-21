"""Ensure the two marketplaces and the plain installer ship only runtime files."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"
INSTALLER = ROOT / "install.py"
FILES = set(runpy.run_path(str(INSTALLER))["SKILL_FILES"])


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def files_under(folder):
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"}


class DistributionTests(unittest.TestCase):
    def test_marketplaces_use_runtime_directory(self):
        codex = read_json(ROOT / ".agents/plugins/marketplace.json")["plugins"][0]
        claude = read_json(ROOT / ".claude-plugin/marketplace.json")["plugins"][0]
        self.assertEqual(codex["source"]["path"], "./plugin")
        self.assertEqual(claude["source"], "./plugin")
        manifests = {".codex-plugin/plugin.json", ".claude-plugin/plugin.json"}
        self.assertEqual(len({read_json(PLUGIN / p)["version"] for p in manifests}), 1)
        self.assertEqual(files_under(PLUGIN), manifests | {"skills/apinebula-imagegen/" + p for p in FILES})

    def test_plain_install_and_self_test_ignore_developer_files(self):
        with tempfile.TemporaryDirectory(prefix="技能 安装 ") as tmp:
            target = Path(tmp) / "apinebula-imagegen"
            cmd = [sys.executable, str(INSTALLER), "--no-deps", "--destination", str(target)]
            result = subprocess.run(cmd, capture_output=True, check=True,
                                    env={**os.environ, "PYTHONIOENCODING": "cp1252"})
            self.assertIn(str(target), result.stdout.decode("utf-8"))
            self.assertEqual(files_under(target), FILES)
            self.assertFalse(any("tests" in Path(p).parts for p in FILES))
            # Simulate a leftover test suite from a previous installation.
            (target / "tests").mkdir()
            (target / "tests/test_old.py").write_text("raise AssertionError()", encoding="utf-8")
            result = subprocess.run([sys.executable, str(target / "scripts/run.py"), "--self-test"],
                                    capture_output=True, check=True)
            self.assertTrue(json.loads(result.stdout)["ready"])
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertTrue((target / "tests/test_old.py").exists())
