"""Offline regressions for the installer and platform build inputs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))
try:
    import build_packages as build
    import installer
    import prepare
finally:
    sys.path.pop(0)


class PortableTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="安装 测试 ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "package"
        (self.root / "runtime/macos-arm64").mkdir(parents=True)
        build.packaged_skill(self.root / "skill")
        hashes = {name: build.checksum(self.root / "skill" / name) for name in build.SKILL_FILES}
        (self.root / "BUILD-MANIFEST.json").write_text(json.dumps({"skill_sha256": hashes}))
        for name, value in (("platform.system", "Darwin"), ("platform.machine", "arm64"),
                            ("runtime_root", self.home / "portable"), ("Path.home", self.home)):
            mock = patch("installer." + name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        check = patch.object(installer, "check_skill")
        self.check = check.start()
        self.addCleanup(check.stop)
        self.hosts = ["codex", "claude"]
        self.targets = [installer.skill_path(h) for h in self.hosts]

    def existing(self):
        for target in self.targets:
            target.mkdir(parents=True)
            (target / "old").write_text("keep")

    def test_build_targets_and_locks(self):
        self.assertEqual(installer.runtime_name("Windows", "AMD64"), "windows-x64")
        self.assertEqual(installer.runtime_name("Darwin", "x86_64"), "macos-x64")
        with self.assertRaises(installer.InstallError):
            installer.runtime_name("Windows", "ARM64")
        with self.assertRaises(ValueError):
            build.check_build_host("windows", "Darwin")
        for entries in prepare.TARGETS.values():
            for name, _, _ in entries:
                lock = ROOT / f"packaging/locks/{name}.txt"
                prepare.check_lock(lock, build.SKILL_SOURCE / "requirements.lock")
                for line in lock.read_text().splitlines():
                    if not line.startswith("#"):
                        self.assertRegex(line, r" --hash=sha256:[0-9a-f]{64}$")
        with self.assertRaises(ValueError):
            prepare.check_lock(lock, build.SKILL_SOURCE / "requirements.txt")

    def test_windows_launchers(self):
        installer.write_launcher(self.home, "windows-x64-123", "Windows")
        text = (self.home / "run.cmd").read_bytes()
        self.assertIn(b'%LOCALAPPDATA%', text)
        self.assertIn(b'--bundled %*', text)
        for script in (text, build.cmd_launcher("--configure-key")):
            self.assertIn(b'-I -B', script)
            self.assertNotIn(b'\n', script.replace(b'\r\n', b''))

    def test_packaging_rejects_private_files(self):
        for name in ("apinebula-api-key", "apinebula-nanobanana-key", "apinebula-image2-4k-key",
                     "apinebula-storage.json", "resume.json", "state.json", ".env.local"):
            file = self.root / name
            file.touch()
            with self.assertRaises(ValueError):
                build.validate_distribution(self.root)
            file.unlink()

    def test_install_both_preserves_keys_and_copies_allowlist_only(self):
        key = self.home / ".config/codex-imagegen/apinebula-api-key"
        key.parent.mkdir(parents=True)
        key.write_text("fixture")
        (self.root / "skill/extra").touch()
        installer.install_package(self.root, self.hosts)
        self.assertEqual(key.read_text(), "fixture")
        self.assertEqual(len(list(installer.runtime_root().iterdir())), 1)
        self.assertEqual(self.check.call_count, 2)
        for target in self.targets:
            self.assertFalse((target / "extra").exists())
            self.assertTrue((target / "scripts/run.py").is_file())
            self.assertIn("--bundled", (target / "run.command").read_text())

    def test_bad_skill_stops_before_install(self):
        (self.root / "skill/scripts/run.py").write_text("damaged")
        with self.assertRaises(installer.InstallError):
            installer.install_package(self.root, self.hosts)
        self.assertFalse(any(t.exists() for t in self.targets))

    def test_cancel_upgrade(self):
        self.existing()
        with patch.object(sys, "argv", ["installer", "--host", "both"]), patch("builtins.input", return_value=""):
            self.assertEqual(installer.main(), 0)
        self.check.assert_not_called()
        self.assertTrue(all((t / "old").exists() for t in self.targets))

    def test_backup_and_default_refusal(self):
        self.existing()
        with self.assertRaises(installer.InstallError):
            installer.install_package(self.root, self.hosts)
        backups = installer.install_package(self.root, self.hosts, replace=True)
        for target in self.targets:
            self.assertEqual((backups[target] / "old").read_text(), "keep")
            self.assertFalse((target / "old").exists())

    def test_validation_failure_preserves_existing(self):
        self.existing()
        self.check.side_effect = [None, installer.InstallError("bad runtime")]
        with self.assertRaises(installer.InstallError):
            installer.install_package(self.root, self.hosts, replace=True)
        self.assertTrue(all((t / "old").exists() for t in self.targets))
        self.assertFalse(list(installer.runtime_root().iterdir()))

    def test_failed_second_rename_rolls_back_both_hosts(self):
        self.existing()
        rename = Path.rename

        def fail_second(path, to):
            if path.name.startswith(".apinebula-install-") and to == self.targets[1]:
                raise OSError("locked")
            return rename(path, to)

        with patch.object(Path, "rename", fail_second), self.assertRaises(OSError):
            installer.install_package(self.root, self.hosts, replace=True)
        self.assertTrue(all((t / "old").exists() for t in self.targets))
        self.assertFalse(list(installer.runtime_root().iterdir()))

    def test_group_forwarding(self):
        with patch.object(sys.stdin, "isatty", return_value=True), patch.object(subprocess, "call") as call:
            for group in installer.GROUPS:
                installer.configure_key(self.root, group)
                self.assertEqual(call.call_args.args[0][-4:], ["--bundled", "configure-key", "--group", group])

    def test_bundled_skips_venv(self):
        run = self.root / "skill/scripts/run.py"
        result = subprocess.run([sys.executable, "-I", "-B", str(run), "--bundled", "--setup"],
                                capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout)["python"], sys.executable)
