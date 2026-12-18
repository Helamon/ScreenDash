"""Install a hash-locked environment for ScreenDash.cmd. Never touch system Python."""
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / '.runtime'
LOCKS = ('requirements-bootstrap.txt', 'requirements.txt')


def main():
    if Path(sys.executable).resolve() != RUNTIME / 'tools' / 'python.exe':
        raise SystemExit('Use ScreenDash.cmd or follow the manual venv instructions.')
    marker = RUNTIME / 'installed.sha256'
    digest = hashlib.sha256(b''.join((ROOT / f).read_bytes() for f in LOCKS)).hexdigest()
    if marker.exists() and marker.read_text('ascii') == digest:
        return

    def run(*args):
        subprocess.run([sys.executable, '-I', '-m', *args], check=True, cwd=ROOT)

    run('ensurepip')
    pip = ('pip', '--isolated', '--disable-pip-version-check')
    for name in LOCKS:
        run(*pip, 'install', '--no-input', '--no-warn-script-location', '--require-hashes', '--no-build-isolation',
            '--index-url', 'https://pypi.org/simple', '-r', name)
    run(*pip, 'check')
    marker.write_text(digest, encoding='ascii')


if __name__ == '__main__':
    main()
