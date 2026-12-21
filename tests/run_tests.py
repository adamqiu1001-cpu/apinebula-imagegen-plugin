"""Run the repository tests using the same environment as the plugin."""
from pathlib import Path
import runpy
import subprocess
import sys

TESTS = Path(__file__).resolve().parent
LAUNCHER = TESTS.parent / "plugin/skills/apinebula-imagegen/scripts/run.py"


if __name__ == "__main__":
    python = runpy.run_path(str(LAUNCHER))["ensure_env"]()
    if not any(TESTS.glob("test_*.py")):
        sys.exit("No tests found")
    sys.exit(subprocess.call([str(python), "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", str(TESTS), "-b"]))
