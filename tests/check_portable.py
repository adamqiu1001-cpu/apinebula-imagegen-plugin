"""Exercise an actual extracted package under a disposable home, without API access."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile


def check_package(root):
    windows = platform.system() == "Windows"
    suffix = ".cmd" if windows else ".command"
    with tempfile.TemporaryDirectory(prefix="便携 测试 ") as directory:
        home = Path(directory)
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("APINEBULA_", "PYTHON", "AWS_"))}
        env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home / "Local"))
        if windows:
            env["PATH"] = str(Path(env["SystemRoot"]) / "System32")
        else:
            env["PATH"] = "/usr/bin:/bin"

        def execute(path, *args, answer=""):
            result = subprocess.run([str(path), *args], input=answer.encode(), cwd=home, env=env,
                                    capture_output=True, timeout=150)
            if result.returncode:
                raise RuntimeError((result.stdout + result.stderr).decode("utf-8", "replace"))
            return result.stdout

        execute(root / ("Check-Environment" + suffix), answer="\n")
        execute(root / ("Install" + suffix), answer="3\n\n")
        runtimes = set()
        for host in (".agents", ".claude"):
            skill = home / host / "skills/apinebula-imagegen"
            launch = skill / ("run" + suffix)
            info = json.loads(execute(launch, "--setup"))
            python = Path(info["python"])
            if not python.is_relative_to(home) or "portable" not in python.parts:
                raise AssertionError("Not using the installed portable runtime")
            runtimes.add(python)
            if not json.loads(execute(launch, "--self-test"))["ready"]:
                raise AssertionError("Self-test failed")
            execute(launch, "configure-key", "--help")
            (skill / "previous.txt").write_text("previous")
        if len(runtimes) != 1:
            raise AssertionError("Hosts must share a runtime")
        execute(root / ("Install" + suffix), answer="3\nYES\n\n")
        for host in (".agents", ".claude"):
            if len(list((home / host / "skill-backups").glob("*/previous.txt"))) != 1:
                raise AssertionError("Missing backup")
            execute(home / host / "skills/apinebula-imagegen" / ("run" + suffix), "--self-test")
        print("Both hosts installed, shared runtime, offline checks and upgrade backups OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    check_package(parser.parse_args().package.resolve())
