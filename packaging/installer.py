"""Offline installer, launched only by the bundled platform interpreter."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import uuid


class InstallError(Exception):
    pass


def runtime_name(system, machine):
    mapping = {("Darwin", "arm64"): "macos-arm64", ("Darwin", "aarch64"): "macos-arm64",
               ("Darwin", "x86_64"): "macos-x64", ("Windows", "amd64"): "windows-x64",
               ("Windows", "x86_64"): "windows-x64"}
    try:
        return mapping[(system, machine.lower())]
    except KeyError:
        raise InstallError("此安装包不支持当前系统或芯片。Windows 请使用 x64 电脑；Mac 支持 Apple 芯片和 Intel。") from None


def python_path(runtime, system):
    return runtime / ("python.exe" if system == "Windows" else "bin/python3")


def validate_runtime(runtime, system):
    executable = python_path(runtime, system)
    if not executable.is_file():
        raise InstallError("运行环境不完整，请完整解压安装包后重试。")
    probe = """import io, ssl, requests, boto3, certifi
from PIL import Image
for fmt in ('PNG', 'JPEG', 'WEBP'):
    b = io.BytesIO()
    Image.new('RGB', (4, 4), 'blue').save(b, format=fmt)
    b.seek(0)
    with Image.open(b) as im: im.verify()
assert ssl.create_default_context(cafile=certifi.where())
print('runtime-ok')
"""
    result = subprocess.run([str(executable), "-I", "-B", "-c", probe],
                            capture_output=True, text=True, timeout=45)
    if result.returncode or "runtime-ok" not in result.stdout:
        raise InstallError("自带运行环境检查未通过。请确认安装包与系统匹配，并完整解压；未修改原有技能。")


HOSTS = {"codex": ".agents", "claude": ".claude"}
GROUPS = ("nanobanana", "gpt-image", "image2-4k")


def skill_path(host):
    return Path.home() / HOSTS[host] / "skills" / "apinebula-imagegen"


def runtime_root():
    base = Path(os.environ["LOCALAPPDATA"]) if os.name == "nt" else Path.home() / ".local/share"
    return base / "apinebula-imagegen/portable"


def write_launcher(skill, name, system):
    if system == "Windows":
        text = ('@echo off\r\nsetlocal DisableDelayedExpansion\r\n'
                f'"%LOCALAPPDATA%\\apinebula-imagegen\\portable\\{name}\\python.exe" -I -B '
                '"%~dp0scripts\\run.py" --bundled %*\r\nexit /b %ERRORLEVEL%\r\n')
        (skill / "run.cmd").write_bytes(text.encode("ascii"))
    else:
        launcher = skill / "run.command"
        launcher.write_text(
            '#!/bin/sh\n'
            'skill=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || exit 1\n'
            f'exec "$HOME/.local/share/apinebula-imagegen/portable/{name}/bin/python3" '
            '-I -B "$skill/scripts/run.py" --bundled "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)


def check_skill(runtime, skill, system):
    validate_runtime(runtime, system)
    args = [str(python_path(runtime, system)), "-I", "-B", str(skill / "scripts/run.py"),
            "--bundled", "--self-test"]
    if subprocess.run(args, capture_output=True, timeout=60).returncode:
        raise InstallError("技能启动检查失败，请重新解压安装包。")


def verify_skill(root):
    manifest = json.loads((root / "BUILD-MANIFEST.json").read_text(encoding="utf-8"))
    source = root / "skill"
    expected = manifest["skill_sha256"]
    for name, digest in expected.items():
        path = source / name
        if (Path(name).anchor or ".." in Path(name).parts or not path.is_file() or not path.resolve().is_relative_to(source.resolve())
                or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
            raise InstallError("技能文件不完整或已更改，请重新下载并完整解压。")
    return expected


def install_package(root, hosts, replace=False):
    system = platform.system()
    selected = runtime_name(system, platform.machine())
    targets = [skill_path(h) for h in hosts]
    for target in targets:
        if target.is_symlink() or (target.exists() and (not replace or not target.is_dir())):
            raise InstallError(f"已保留原位置 {target}，请检查后再安装。")
    files = verify_skill(root)
    source = root / "skill"
    runtime = runtime_root() / (selected + "-" + uuid.uuid4().hex[:12])
    stages = {}
    backups = {}
    installed = []
    runtime.parent.mkdir(parents=True, exist_ok=True)
    runtime.mkdir()
    try:
        shutil.copytree(root / "runtime" / selected, runtime, symlinks=True, dirs_exist_ok=True)
        for target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            # Keep staging and backups outside the hosts' skill discovery directories.
            stage = Path(tempfile.mkdtemp(prefix=".apinebula-install-", dir=target.parent.parent))
            stages[target] = stage
            for name in files:
                (stage / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source / name, stage / name)
            write_launcher(stage, runtime.name, system)
            check_skill(runtime, stage, system)
        for target, stage in stages.items():
            if target.exists():
                if not replace or target.is_symlink() or not target.is_dir():
                    raise InstallError("安装位置已发生变化，请检查后重试。")
                backup = target.parent.parent / "skill-backups" / (
                    target.name + "-" + datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8])
                backup.parent.mkdir(exist_ok=True)
                target.rename(backup)
                backups[target] = backup
            stage.rename(target)
            installed.append(target)
    except BaseException:
        for target in reversed(targets):
            if target in installed:
                target.rename(stages[target])
            if target in backups:
                backups[target].rename(target)
        shutil.rmtree(runtime, ignore_errors=True)
        raise
    finally:
        for stage in stages.values():
            shutil.rmtree(stage, ignore_errors=True)
    return backups


def configure_key(root, group):
    if not sys.stdin.isatty():
        raise InstallError("请双击 Configure-Key 在本机终端隐藏输入，勿在聊天中提供密钥。")
    system = platform.system()
    runtime = root / "runtime" / runtime_name(system, platform.machine())
    return subprocess.call([str(python_path(runtime, system)), "-I", "-B",
                            str(root / "skill/scripts/run.py"), "--bundled",
                            "configure-key", "--group", group])


def choose(options, question):
    print(question)
    for i, option in enumerate(options, 1):
        print(f"  {i}. {option}")
    choice = input("输入数字，直接回车取消 > ").strip()
    if not choice:
        return None
    if choice not in [str(i) for i in range(1, len(options) + 1)]:
        raise InstallError("请输入菜单中的数字。")
    return options[int(choice) - 1]


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="APINebula 离线安装器")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--host", choices=[*HOSTS, "both"])
    mode.add_argument("--configure-key", action="store_true")
    mode.add_argument("--check-package", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    if args.check_package:
        verify_skill(root)
        system = platform.system()
        check_skill(root / "runtime" / runtime_name(system, platform.machine()), root / "skill", system)
        print("离线检查通过，未验证 Key，未发起绘图。")
        return 0
    if args.configure_key:
        verify_skill(root)
        group = choose(GROUPS, "选择要配置或替换的分组。普通 GPT 的 gpt-image 对应 gpt-image-2-1k。")
        return configure_key(root, group) if group else 0
    selection = args.host
    if not selection:
        choices = {"Codex": "codex", "Claude Code": "claude", "两者都装": "both"}
        selection = choices.get(choose(list(choices), "请先停用同名插件，然后选择要安装的客户端。"))
        if not selection:
            return 0
    hosts = list(HOSTS) if selection == "both" else [selection]
    existing = [skill_path(h) for h in hosts if skill_path(h).exists()]
    if existing:
        print("以下目录将移入各自的 skill-backups 后再安装：", *existing, sep="\n")
        if input("确认备份并升级？输入 YES 继续 > ").strip() != "YES":
            print("已取消，原技能保持不变。")
            return 0
    backups = install_package(root, hosts, replace=bool(existing))
    for backup in backups.values():
        print("旧版已备份到", backup)
    print("安装完成，已保留现有密钥。首次使用请双击 Configure-Key 配置对应分组。")
    print("在所选客户端新开对话，试试“用 APINebula 画一张雨后的森林”。实际出图会使用个人额度。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit("操作已取消。")
    except (OSError, InstallError, subprocess.SubprocessError) as exc:
        sys.exit(f"操作失败，请检查安装包、磁盘空间和目录权限。{exc}")
