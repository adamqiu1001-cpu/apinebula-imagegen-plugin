"""Build offline platform folders and ZIPs from checksum-verified inputs."""
import argparse
import platform
import json
import os
from pathlib import Path
import shutil
import stat
import runpy
import zipfile

from prepare import DOWNLOADS, LICENSES, ROOT, digest as checksum, prepare
from installer import check_skill, runtime_name

SOURCE = Path(__file__).resolve().parent
STAGE = ROOT / ".build/packages"
OUTPUTS = ROOT / "dist"
INSTALL = runpy.run_path(str(ROOT / "install.py"))
SKILL_SOURCE = INSTALL["SOURCE"]
SKILL_FILES = INSTALL["SKILL_FILES"]


def version():
    versions = {json.loads((ROOT / f"plugin/.{host}-plugin/plugin.json").read_text(encoding="utf-8"))["version"]
                for host in ("codex", "claude")}
    if len(versions) != 1:
        raise ValueError("Plugin versions must match")
    return versions.pop()


def packaged_skill(target):
    for name in SKILL_FILES:
        dst = target / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SKILL_SOURCE / name, dst)


def shell_launcher(action):
    text = """#!/bin/sh
APINEBULA_PACKAGE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || exit 1
case "$(uname -m)" in
  arm64) APINEBULA_RUNTIME=macos-arm64 ;;
  x86_64) APINEBULA_RUNTIME=macos-x64 ;;
  *) echo "Unsupported Mac architecture."; exit 1 ;;
esac
"$APINEBULA_PACKAGE_DIR/runtime/$APINEBULA_RUNTIME/bin/python3" -I -B "$APINEBULA_PACKAGE_DIR/installer.py" ACTION
APINEBULA_RESULT=$?
if [ -t 0 ]; then
  printf '\\nPress Enter to close. '
  read -r APINEBULA_CLOSE
fi
exit "$APINEBULA_RESULT"
"""
    return text.replace("ACTION", action)


def cmd_launcher(action):
    text = ('@echo off\r\nsetlocal\r\nchcp 65001 >nul\r\n'
            '"%~dp0runtime\\windows-x64\\python.exe" -I -B "%~dp0installer.py" ACTION\r\n'
            'set "APINEBULA_RESULT=%ERRORLEVEL%"\r\necho.\r\npause\r\n'
            'exit /b %APINEBULA_RESULT%\r\n')
    return text.replace("ACTION", action).encode("ascii")


def guide(system):
    suffix = "cmd" if system == "Windows" else "command"
    platform_note = "Windows x64" if system == "Windows" else "macOS Apple 芯片或 Intel"
    return f"""APINebula ImageGen {version()}  ·  {platform_note}

1. 完整解压。此测试包未签名或公证，请核对来源和 SHA-256。若系统拦截，请勿关闭安全保护。
2. 先停用同名插件。双击 Install.{suffix}，按数字选择 Codex、Claude Code 或两者。
   已有普通技能时，输入 YES 才会备份并升级。安装不会改动 Key。
3. 双击 Configure-Key.{suffix}，按需选择 nanobanana、gpt-image（控制台 gpt-image-2-1k）或 image2-4k。
   在本机粘贴自己的 Key 后回车，输入时不显示字符。每次只配置一组。不要把 Key 发到聊天。
4. 在所选客户端新开对话，试试“用 APINebula 画一片森林”，然后说“改成秋天”。
   生成图片需联网并使用个人额度。普通 GPT 的本地参考图会在授权后临时上传到 tmpfiles.org。

双击 Check-Environment.{suffix} 离线检查本包，不验证 Key 或出图。无需另装 Python。
升级、备份路径和启动排错见 skill/references/setup.md。使用说明见 skill/SKILL.md。
"""


def build_folder(system, runtimes, licenses):
    name = "APINebula-Windows-x64" if system == "Windows" else "APINebula-macOS"
    root = STAGE / f"{name}-{version()}"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    packaged_skill(root / "skill")
    shutil.copy2(ROOT / "LICENSE", root / "LICENSE")
    shutil.copy2(SOURCE / "installer.py", root / "installer.py")
    runtime_manifest = json.loads((DOWNLOADS / "runtime-manifest.json").read_text())
    (root / "licenses/runtime").mkdir(parents=True)
    for filename in LICENSES:
        shutil.copy2(licenses / filename, root / "licenses/runtime" / filename)
    runtime_source = "https://github.com/astral-sh/python-build-standalone/releases/tag/" + runtime_manifest["release"]
    wheels = {}
    for target in runtimes:
        src = DOWNLOADS / ("runtime-" + target)
        shutil.copytree(src, root / "runtime" / target, symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        wheels[target] = [{"file": w.name, "sha256": checksum(w)}
                          for w in sorted((DOWNLOADS / ("wheels-" + target)).glob("*.whl"))]
    suffix = "cmd" if system == "Windows" else "command"
    for entry, action in [("Install", ""), ("Configure-Key", "--configure-key"),
                          ("Check-Environment", "--check-package")]:
        path = root / (entry + "." + suffix)
        if system == "Windows":
            path.write_bytes(cmd_launcher(action))
        else:
            path.write_text(shell_launcher(action), encoding="utf-8")
            path.chmod(0o755)
    (root / "先读我-安装与使用.txt").write_text(guide(system), encoding="utf-8")
    (root / "BUILD-MANIFEST.json").write_text(json.dumps({"version": version(), "built_for": system, "runtimes": runtimes,
         "runtime_source": runtime_source,
         "runtime_assets": runtime_manifest, "wheels": wheels,
         "skill_sha256": {f: checksum(root / "skill" / f) for f in SKILL_FILES}}, indent=2), encoding="utf-8")
    (root / "THIRD-PARTY-NOTICES.txt").write_text(f"""This distribution includes CPython from astral-sh/python-build-standalone.
Source: {runtime_source}
CPython license: runtime/*/lib/python3.13/LICENSE.txt (macOS), runtime/*/LICENSE.txt or Lib/LICENSE.txt (Windows).
Third-party Python package licenses are included in each runtime's site-packages, in the corresponding .dist-info directories.
Pillow's license file includes its bundled image-library notices. Runtime sources, asset SHA-256 values and wheel hashes are recorded in BUILD-MANIFEST.json.
No credentials, private reference images or task records are distributed.
""", encoding="utf-8")
    return root


def zip_folder(root):
    validate_distribution(root)
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    output = OUTPUTS / (root.name + ".zip")
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted(root.rglob("*")):
            relative = path.relative_to(root.parent).as_posix()
            if path.is_symlink():
                item = zipfile.ZipInfo(relative)
                item.create_system = 3
                item.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(item, os.readlink(path))
            elif path.is_file():
                z.write(path, relative)
    print(output.name, output.stat().st_size, checksum(output), flush=True)
    return output


def check_build_host(target, host=None):
    expected = {"windows": "Windows", "macos": "Darwin"}[target]
    if (host or platform.system()) != expected:
        raise ValueError(f"Build {target} on its native {expected} host; cross-platform packaging is disabled")


def validate_distribution(root):
    forbidden = {"apinebula-api-key", "apinebula-image2-4k-key", "apinebula-nanobanana-key",
                 "apinebula-storage.json", "state.json", "resume.json", "resume.lock", ".env",
                 ".apinebula", ".config", "download.part", ".DS_Store"}
    for p in root.rglob("*"):
        public_ca = (p.name == "cacert.pem" and p.parent.name in {"certifi", "botocore"}
                     and "runtime" in p.relative_to(root).parts)
        if p.name in forbidden or p.name.startswith(".env.") or (p.suffix in {".pyc", ".pem", ".key"} and not public_ca):
            raise ValueError("Personal, secret, task or cache file in distribution: " + p.name)
        if p.is_symlink():
            if not p.resolve().is_relative_to(root.resolve()):
                raise ValueError("Distribution symlink escapes package")


def main():
    parser = argparse.ArgumentParser(description="Build a native, offline APINebula distribution")
    parser.add_argument("target", choices=["macos", "windows"])
    args = parser.parse_args()
    check_build_host(args.target)
    licenses = prepare(args.target, SKILL_SOURCE / "requirements.lock")
    targets = {"macos": ("macOS", ["macos-arm64", "macos-x64"]),
               "windows": ("Windows", ["windows-x64"])}
    root = build_folder(*targets[args.target], licenses)
    native = runtime_name(platform.system(), platform.machine())
    check_skill(root / "runtime" / native, root / "skill", platform.system())
    verification = {"native_runtime_checked": native,
        "offline_codecs_checked": ["PNG", "JPEG", "WEBP"], "paid_requests": 0,
        "other_architectures": "not executed by this build", "code_signed": False,
        "notes": "Run the tests and fresh-extraction steps in docs/build.md before sharing."}
    (root / "verification.json").write_text(json.dumps(verification, indent=2), encoding="utf-8")
    output = zip_folder(root)
    output.with_suffix(".sha256").write_text(checksum(output) + "  " + output.name + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
