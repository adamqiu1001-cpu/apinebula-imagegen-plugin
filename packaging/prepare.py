"""Fetch pinned runtimes/wheels; use only on the native packaging platform."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from urllib.request import urlopen
import time
import ssl

ROOT = Path(__file__).resolve().parents[1]
DOWNLOADS = ROOT / ".build/downloads"

TARGETS = {
    'macos': [('macos-arm64', 'aarch64-apple-darwin', 'macosx_11_0_arm64'),
              ('macos-x64', 'x86_64-apple-darwin', 'macosx_11_0_x86_64')],
    'windows': [('windows-x64', 'x86_64-pc-windows-msvc', 'win_amd64')],
}
LICENSES = ['LICENSE', 'LICENSE.bdb.txt', 'LICENSE.bzip2.txt', 'LICENSE.cpython.txt',
            'LICENSE.expat.txt', 'LICENSE.libX11.txt', 'LICENSE.libXau.txt', 'LICENSE.libedit.txt',
            'LICENSE.libffi.txt', 'LICENSE.liblzma.txt', 'LICENSE.libuuid.txt', 'LICENSE.libxcb.txt',
            'LICENSE.mpdecimal.txt', 'LICENSE.ncurses.txt', 'LICENSE.openssl-3.txt', 'LICENSE.sqlite.txt',
            'LICENSE.tcl.txt', 'LICENSE.tix.txt', 'LICENSE.zlib-ng.txt', 'LICENSE.zlib.txt',
            'LICENSE.zstd.txt', 'python-licenses.rst']


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def download(url, path, expected=None):
    if path.exists() and (expected is None or digest(path) == expected):
        return
    partial = path.with_suffix(path.suffix + '.part')
    for attempt in range(3):
        try:
            context = ssl.create_default_context()
            if not context.get_ca_certs() and sys.platform == 'darwin':
                context.load_verify_locations('/etc/ssl/cert.pem')
            with urlopen(url, timeout=45, context=context) as r, partial.open('wb') as f:
                shutil.copyfileobj(r, f, length=1024 * 1024)
            if expected and digest(partial) != expected:
                raise ValueError('Downloaded runtime checksum mismatch: ' + path.name)
            partial.replace(path)
            return
        except (OSError, ValueError):
            if attempt == 2:
                raise
            print('Retrying download:', path.name, flush=True)
            time.sleep(1)


def check_lock(lock, requirements):
    pins = {line.split()[0] for line in lock.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")}
    expected = set(requirements.read_text(encoding="utf-8").splitlines())
    if pins != expected:
        raise ValueError(f"{lock.name} does not match requirements.lock")


def prepare(target, requirements):
    if sys.version_info[:2] != (3, 13):
        raise ValueError('Maintainer build tools require Python 3.13; end users do not need Python')
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    manifest_path = ROOT / 'packaging/runtime-manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    shutil.copy2(manifest_path, DOWNLOADS / manifest_path.name)
    for name, triple, wheel_platform in TARGETS[target]:
        lock = ROOT / 'packaging/locks' / (name + '.txt')
        check_lock(lock, requirements)
        asset = next(x for x in manifest['assets'] if triple in x['name'])
        archive = DOWNLOADS / asset['name']
        print('Preparing', name, flush=True)
        download(asset['browser_download_url'], archive, asset['digest'].split(':')[1])
        runtime = DOWNLOADS / ('runtime-' + name)
        stage = DOWNLOADS / ('extract-' + name)
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir()
        try:
            with tarfile.open(archive) as t:
                t.extractall(stage, filter='data')
            if runtime.exists():
                shutil.rmtree(runtime)
            (stage / 'python').rename(runtime)
        finally:
            shutil.rmtree(stage)
        wheels = DOWNLOADS / ('wheels-' + name)
        wheels.mkdir(exist_ok=True)
        common = ['--only-binary=:all:', '--platform', wheel_platform, '--python-version', '3.13',
                  '--implementation', 'cp', '--abi', 'cp313', '--require-hashes', '-r', str(lock),
                  '--disable-pip-version-check']
        hashes = {line.split('sha256:')[-1].strip() for line in lock.read_text().splitlines() if 'sha256:' in line}
        cached = {digest(w) for w in wheels.glob('*.whl')}
        if hashes != cached:
            subprocess.run([sys.executable, '-m', 'pip', 'download', '--dest', str(wheels),
                            '--find-links', str(wheels)] + common, check=True)
        if {digest(w) for w in wheels.glob('*.whl')} != hashes:
            raise ValueError(f"Unexpected wheel cache contents. Move {wheels} aside and rebuild.")
        site = runtime / ('Lib/site-packages' if target == 'windows' else 'lib/python3.13/site-packages')
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--target', str(site), '--upgrade',
                        '--no-compile', '--no-index', '--find-links', str(wheels)] + common, check=True)
        # Console-script wrappers contain the build machine's interpreter path.
        for folder in ('bin', 'Scripts'):
            if (site / folder).is_dir():
                shutil.rmtree(site / folder)
        print('Ready:', name, flush=True)
    licenses = DOWNLOADS / 'runtime-licenses' / manifest['release']
    licenses.mkdir(parents=True, exist_ok=True)
    for name in LICENSES:
        download('https://raw.githubusercontent.com/astral-sh/python-build-standalone/'
                 + manifest['release'] + '/' + name, licenses / name)
    return licenses
