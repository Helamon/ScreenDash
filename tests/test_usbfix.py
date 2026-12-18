"""只读 USB 诊断：所有系统命令及注册表访问均使用替身。"""
import io
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import usbfix


@pytest.mark.parametrize('label', ['Device Instance ID:', '实例 ID:'])
def test_find_ghosts_is_read_only_and_localized(monkeypatch, label):
    inst = r'USB\VID_0000&PID_0005\7&2639B447&0&1'
    sample = '\n'.join(f'{label} {s}' for s in [inst, inst.lower(), inst + "'", inst.replace('0000', '345F')])
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout=sample)

    monkeypatch.setattr(subprocess, 'run', fake_run)
    assert usbfix.find_ghosts() == [inst]
    assert calls == [['pnputil', '/enum-devices', '/connected', '/problem', '43']]


@pytest.mark.parametrize('rc', [0, 87])
def test_find_ghosts_empty_or_unsupported(monkeypatch, rc):
    monkeypatch.setattr(usbfix, '_pnputil', lambda args: (rc, 'Microsoft PnP Utility'))
    assert usbfix.find_ghosts() == []


def test_timeout_is_not_a_positive_diagnosis(monkeypatch):
    def timeout(args):
        raise subprocess.TimeoutExpired('pnputil', 3)

    monkeypatch.setattr(usbfix, '_pnputil', timeout)
    assert usbfix.find_ghosts() == []


@pytest.mark.parametrize('known', [True, False])
def test_display_port_error_requires_screen_history(monkeypatch, known):
    def check_key(root, path):
        assert path == r'SYSTEM\CurrentControlSet\Enum\USB\VID_345F&PID_9132\7&AB&0&1'
        if not known:
            raise FileNotFoundError
        return io.StringIO()

    monkeypatch.setitem(sys.modules, 'winreg', SimpleNamespace(HKEY_LOCAL_MACHINE=1, OpenKey=check_key))
    monkeypatch.setattr(usbfix, '_pnputil', lambda args: (0, r'USB\VID_0000&PID_0005\7&AB&0&1'))
    assert usbfix.display_port_error() is known
