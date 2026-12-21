#!/usr/bin/env python3
"""Install the skill as a plain (non-plugin) skill for Codex and/or Claude Code.

Prefer the plugin install described in README.md. This copies
plugin/skills/apinebula-imagegen/ without any personal credentials and prepares the
shared Python environment through scripts/run.py.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent / "plugin" / "skills" / "apinebula-imagegen"
SKILL_FILES = (
    "SKILL.md", "agents/openai.yaml", "requirements.txt", "requirements.lock",
    "references/api.md", "references/setup.md", "scripts/apinebula_image.py", "scripts/run.py",
)
TARGETS = {
    # Codex (CLI and ChatGPT desktop) personal skills location.
    "codex": Path.home() / ".agents" / "skills" / SOURCE.name,
    # Claude Code personal skills location (terminal and desktop Code tab).
    "claude": Path.home() / ".claude" / "skills" / SOURCE.name,
}


def copy_skill(target):
    if target.exists():
        raise SystemExit(f"{target} already exists. Preserve it and review an update manually, or pass --destination.")
    for name in SKILL_FILES:
        if not (SOURCE / name).is_file():
            raise SystemExit(f"Missing skill file: {name}. Download and extract the complete package.")
    target.mkdir(parents=True)
    for name in SKILL_FILES:
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCE / name, dest)
    print("Skill copied to:", target, flush=True)


def install(hosts, destination=None, dependencies=True):
    # run.py locates a Python 3.10+ for the environment even if this one is older.
    targets = [destination] if destination else [TARGETS[h] for h in hosts]
    for target in targets:
        copy_skill(target)
    run = targets[0] / "scripts" / "run.py"
    if dependencies:
        subprocess.run([sys.executable, str(run), "--setup"], check=True)
    print("Configure the key for each APINebula group you use, in your own terminal:")
    for group in ("nanobanana", "gpt-image", "image2-4k"):
        print(f'  "{sys.executable}" "{run}" configure-key --group {group}')
    print("PowerShell: prefix the quoted command with &")
    print("Start a new Codex / Claude Code conversation and ask for an APINebula image.")
    return targets


if __name__ == "__main__":
    # Redirected Windows streams may use a code page that cannot print the skill path.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=["codex", "claude", "both"], default="codex",
                        help="codex: ~/.agents/skills; claude: ~/.claude/skills; both")
    parser.add_argument("--destination", type=Path, help="Override the full skill destination folder")
    parser.add_argument("--no-deps", action="store_true", help="Copy only; the environment is created on first use")
    args = parser.parse_args()
    hosts = ["codex", "claude"] if args.host == "both" else [args.host]
    try:
        install(hosts, args.destination, not args.no_deps)
    except subprocess.CalledProcessError:
        raise SystemExit("Environment setup failed; skill files remain. Run scripts/run.py --setup again after fixing network/Python.")
