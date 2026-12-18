"""桌面主题分享；仅使用临时文件，不碰真实进程、设备和启动项。"""
from __future__ import annotations

import io
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import desktop


@pytest.fixture
def native():
    bridge = desktop.Bridge.__new__(desktop.Bridge)
    service = Mock(spec=['export_theme', 'export_config'])
    bridge.engine = SimpleNamespace(service=service)
    picker = Mock()
    bridge.window = SimpleNamespace(create_file_dialog=picker)
    return desktop.Api(bridge), picker, service


@pytest.mark.parametrize('as_tuple', [False, True])
def test_native_share_only_requested_theme(native, tmp_path, as_tuple):
    api, picker, service = native
    path = tmp_path / '分享 双屏.ZIP'
    picker.return_value = (str(path),) if as_tuple else str(path)
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, 'w') as archive:
        archive.writestr('theme.json', b'{}')
    service.export_theme.return_value = payload.getvalue()
    assert api.save_theme('my-theme') == {'ok': True, 'name': path.name}
    assert path.read_bytes() == payload.getvalue()
    service.export_theme.assert_called_once_with('my-theme')
    service.export_config.assert_not_called()
    assert picker.call_args.args == (desktop.webview.FileDialog.SAVE,)
    assert picker.call_args.kwargs['save_filename'].startswith('ScreenDash-Theme-')


def test_native_share_rejects_missing_id_cancel_and_wrong_suffix(native, tmp_path):
    api, picker, service = native
    assert api.save_theme(None)['error']
    assert api.save_theme(' ')['error']
    picker.assert_not_called()
    picker.return_value = None
    assert api.save_theme('sample') == {'cancelled': True}
    picker.return_value = str(tmp_path / 'not.zip.exe')
    assert '.zip' in api.save_theme('sample')['error']
    service.export_theme.assert_not_called()
    service.export_config.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_native_share_failure_keeps_previous_file(native, tmp_path, monkeypatch):
    api, picker, service = native
    path = tmp_path / 'previous.zip'
    path.write_bytes(b'previous')
    picker.return_value = str(path)
    service.export_theme.side_effect = ValueError('主题已删除')
    assert api.save_theme('removed') == {'error': '主题已删除'}
    service.export_theme.side_effect = None
    service.export_theme.return_value = b'new'
    monkeypatch.setattr(desktop.os, 'fsync', Mock(side_effect=OSError('磁盘已满')))
    assert api.save_theme('new') == {'error': '磁盘已满'}
    assert list(tmp_path.iterdir()) == [path] and path.read_bytes() == b'previous'

