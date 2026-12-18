"""Offline desktop / USB integration. No desktop, sensor, driver or USB access."""
from __future__ import annotations

import sys
import threading
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import app
import autostart
import desktop
import selfcheck
import usbfix
from assets import AssetStore
from pages import PageStore
from schema import Page


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    def unexpected(*args, **kwargs):
        pytest.fail('unexpected device / OS access')

    monkeypatch.setattr(app, '_discover', unexpected)
    monkeypatch.setattr(app, 'Telemetry', unexpected)
    monkeypatch.setattr(desktop, 'AssetStore', lambda: AssetStore(tmp_path / 'assets'))
    monkeypatch.setattr(usbfix, 'display_port_error', lambda: False)
    monkeypatch.setattr(autostart, 'is_admin', lambda: False)
    monkeypatch.setattr(autostart, '_run', unexpected)
    monkeypatch.setattr(selfcheck, '_run_command', unexpected)
    monkeypatch.setattr(desktop.ctypes, 'windll', NS(shell32=NS(ShellExecuteW=unexpected)))


def _runtime(tmp_path, store, model, on_send):
    sampler = NS(latest=Mock(side_effect=AssertionError('unexpected sample')), request=Mock())
    rt = app.ScreenRuntime(sampler, store, store=AssetStore(tmp_path / 'assets'))
    rt.info = {'model': model}
    rt.dev = NS(usb_serial='shared', panel=None, stream=None, init_stream=Mock(),
                send_frame=lambda *args, **kwargs: on_send(rt, *args))
    return rt


def test_decoration_pair_drafts_and_restore(tmp_path):
    store = PageStore(tmp_path / 'pages.json')
    square = Page('square', '月', 480, 480, target={'serial': 'model:VMAXB01'})
    wide = Page('wide', '星', 960, 360, target={'serial': 'model:MCVKC03', 'rotate': 90})
    rev = store.apply_pair([square, wide], publish=True)
    assert store.save(Page('square', '草稿'), publish=False) == rev
    sent = []

    def send(rt, w, h, frame):
        assert rt.delivered == ('', -1)
        sent.append((w, h, len(frame)))
        rt.stop()

    for model, page in [('MCVKC03', wide), ('VMAXB01', square)]:
        rt = _runtime(tmp_path, store, model, send)
        rt._stream_loop()
        assert rt.delivered == (page.id, rev) and rt.page_name == page.name
        rt.sampler.request.assert_not_called()
        rt.sampler.latest.assert_not_called()
    assert sent == [(360, 960, 360 * 960 * 3), (480, 480, 480 * 480 * 3)]
    store.save(Page('other', '另一个'))
    restored = store.restore_previous('square')
    rt = _runtime(tmp_path, store, 'VMAXB01', send)
    rt._stream_loop()
    assert rt.delivered == ('square', restored) and rt.page_name == '月'


def test_pump_only_correction_updates_static_frame_without_publishing(tmp_path):
    from panel_color import PanelColor
    store = PageStore(tmp_path / 'pages.json')
    settings = PanelColor(tmp_path)
    bg = {'type': '纯色', 'color': '#606060'}
    store.apply_pair([Page('s', '冷头', 480, 480, background=bg),
                      Page('w', '机箱', 960, 360, background=bg, target={'rotate': 90})], publish=True)
    saved = store.archive()
    frames = []

    def send(rt, w, h, frame):
        frames.append(frame[:3])
        if len(frames) == 1:
            settings.save('original')
        else:
            rt.stop()

    for name in ('VMAXB01', 'MCVKC03'):
        settings.save('clear')
        rt = _runtime(tmp_path, store, name, send)
        rt.panel_color = settings
        rt._stream_loop()
    assert store.archive() == saved
    assert len(frames) == 3 and frames[1] == frames[2] == bytes([96]*3)
    assert frames[0][0] < 96 and len(set(frames[0])) == 1


def test_no_old_frame_after_revision_changes_during_render(monkeypatch, tmp_path):
    store = PageStore(tmp_path / 'pages.json')
    store.save(Page('old', '旧版'))
    render = app.PageRenderer.render
    times = []

    def replace_during_render(renderer, data, now):
        times.append(now)
        if renderer.page.id == 'old':
            store.save(Page('new', '新版'))
        return render(renderer, data, now)

    monkeypatch.setattr(app.PageRenderer, 'render', replace_during_render)
    rt = _runtime(tmp_path, store, 'VMAXB01', lambda r, *args: r.stop())
    rt._stream_loop()
    assert rt.frames == 1 and len(times) == 2 and all(times)
    assert rt.delivered == ('new', store.revision)


@pytest.mark.parametrize('scenario', ['offline-target', 'broken-media', 'send-failure'])
def test_no_false_delivery(tmp_path, scenario):
    store = PageStore(tmp_path / 'pages.json')
    p = Page('no-ack', '不应回执')
    if scenario == 'offline-target':
        p.target['serial'] = 'elsewhere'
    if scenario == 'broken-media':
        p.background = {'type': '视频', 'path': 'assets/not-here.mp4'}
    store.save(p)

    def send(rt, *args):
        rt.stop()
        if scenario == 'send-failure':
            raise OSError('no transfer')

    rt = _runtime(tmp_path, store, 'VMAXB01', send)
    if scenario == 'send-failure':
        with pytest.raises(OSError, match='no transfer'):
            rt._stream_loop()
    else:
        rt._stream_loop()
        assert rt.frames == 1
        assert rt.paused if scenario == 'offline-target' else rt.last_error
    assert rt.delivered == ('', -1)


def test_monitoring_lazy_and_shared(monkeypatch):
    page = Page('reactive', '温感')
    assert not app._needs_monitoring(page)
    page.background['reactive'] = 'cpu.temp'
    assert app._needs_monitoring(page)
    page.background['reactive'] = ''
    page.widgets = [NS(props={'bind': 'time', 'bind_outer': 'ram.percent'})]
    assert app._needs_monitoring(page)
    sampler = app.Sampler(interval=0.1)
    sampled, closed = threading.Event(), threading.Event()
    sensor = Mock(sample=Mock(side_effect=lambda: sampled.set() or sampler._empty()), close=closed.set)
    constructor = Mock(return_value=sensor)
    monkeypatch.setattr(app, 'Telemetry', constructor)
    sampler.start()
    try:
        assert sampler.latest().cpu_percent is None and not constructor.called
        sampler.request()
        sampler.request()
        assert sampled.wait(2)
        with sampler._lock:
            sampler._until = 0
        assert closed.wait(2)
        constructor.assert_called_once()
    finally:
        sampler.stop()
        sampler.join(2)
    assert not sampler.is_alive()


def test_failed_discovery_visible_and_stale_worker_not_counted(monkeypatch, tmp_path):
    monkeypatch.setattr(app.Engine, '_watch_loop', lambda self: None)
    monkeypatch.setattr(app, 'PageStore', lambda: PageStore(tmp_path / 'pages.json'))
    monkeypatch.setattr(app, 'AssetStore', object)
    monkeypatch.setattr(app, '_discover', Mock(side_effect=[SystemExit('driver missing'),
                                                         TimeoutError('no response'), []]))
    b = desktop.Bridge()
    engine = b.engine = app.build_engine(editor=False)
    try:
        assert engine.status()['scan']['error'] == 'driver missing'
        stale = app.ScreenRuntime(None, None, device_key='@1')
        stale.delivered = ('old', 5)
        engine.runtimes.append(stale)
        failure = b.connect_screen()
        assert not failure['ok'] and failure['error'] == 'no response'
        assert not engine.status()['scan']['ok'] and stale.missed_scans == 0
        report = b.connect_screen()
        assert report['ok'] and stale.missed_scans == 1
        assert report['screens'] == report['connected'] == report['delivered'] == 0
        assert engine.status()['screens'][0]['delivered'] == ('', -1)
    finally:
        engine.runtimes.clear()
        engine.stop()


def test_driver_missing_incomplete_wrong_and_pending(monkeypatch, tmp_path):
    b = desktop.Bridge()
    api = desktop.Api(b)
    root = tmp_path / '驱动 包'
    monkeypatch.setattr(b, '_driver_root', lambda: root)
    for name in selfcheck.DRIVER_FILES:
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b'example')
    inf = root / 'msusbdisplay.inf'
    assert not api.install_driver()['ok']
    inf.write_text('CatalogFile=MSUSBDisplay.cat\nDevice=USB\\VID_345F&PID_9132&MI_03', encoding='utf-16')
    assert api.driver_status()['available']
    shell = Mock(side_effect=[5, 42])
    monkeypatch.setattr(desktop.ctypes.windll.shell32, 'ShellExecuteW', shell)
    cancelled = api.install_driver()
    assert not cancelled['ok'] and cancelled['error']
    assert api.install_driver()['pending']
    assert shell.call_args.args[2].endswith('pnputil.exe') and str(inf) in shell.call_args.args[3]
    (root / 'amd64/libusb0.sys').write_bytes(b'')
    (root / 'libusb0.sys').write_bytes(b'example')
    assert api.install_driver()['missing'] == ['amd64/libusb0.sys'] and shell.call_count == 2


def test_driver_diagnostic_requires_each_interface():
    good = 'Instance ID: USB\\VID_345F&PID_9132&MI_03\\A\nService: libusb0\n'
    bad = 'Instance ID: USB\\VID_345F&PID_9132&MI_03\\B\nService: other\n'
    assert selfcheck._inspect_pnputil_output(good)[0]
    assert not selfcheck._inspect_pnputil_output(good + bad)[0]
    assert not selfcheck._inspect_pnputil_output(good.replace('MI_03', 'MI_01'))[0]
    assert '驱动状态' in selfcheck.check_driver(lambda: selfcheck._inspect_pnputil_output(''))['action']


def test_admin_optional_and_failed_selfcheck(monkeypatch):
    b = desktop.Bridge()
    monkeypatch.setattr(b, 'engine_status', lambda: {'ok': True, 'screens': [{'connected': True}]})
    for name in ['driver', 'mythcool', 'enum']:
        monkeypatch.setattr(selfcheck, '_default_' + name + '_probe', lambda: (True, 'pass'))
    monkeypatch.setattr(selfcheck, '_default_admin_probe', lambda: (False, 'ordinary user'))
    result = b.selfcheck()
    assert result['ok'] and result['ready']
    assert [c['id'] for c in result['checks'] if c['optional']] == ['admin']
    monkeypatch.setattr(b, 'engine_status', lambda: {'ok': True, 'screens': []})
    result = b.selfcheck()
    assert result['ok'] and not result['ready']
    monkeypatch.setattr(selfcheck, 'run_selfcheck', Mock(side_effect=RuntimeError('probe')))
    result = b.selfcheck()
    assert not result['ready'] and result['error'] and not result['checks']


def test_autostart_and_uac_failure_are_read_back(monkeypatch):
    api = desktop.Api(desktop.Bridge())
    monkeypatch.setattr(autostart, 'mode', lambda: 'run')
    monkeypatch.setattr(autostart, '_run_value', lambda: autostart.launch_command(True))
    monkeypatch.setattr(autostart, 'enable', lambda minimized: True)
    assert api.autostart_set(True, True)['ok']
    assert not api.autostart_set(True, False)['ok']
    assert '普通权限' in api.autostart_get()['note']
    monkeypatch.setattr(desktop.ctypes.windll.shell32, 'ShellExecuteW', lambda *args: 5)
    assert not api.restart_as_admin()['ok']


def test_stop_event_is_local_and_preserves_unsaved_work(monkeypatch, tmp_path):
    a = desktop._stop_event_name(tmp_path / 'A')
    assert a.startswith('Local\\ScreenDash.Stop.')
    assert a == desktop._stop_event_name(tmp_path / 'a') != desktop._stop_event_name(tmp_path / 'b')
    b = desktop.Bridge()
    b.window = NS(evaluate_js=Mock(side_effect=[False, RuntimeError('not ready'), True]))
    monkeypatch.setattr(b, 'shutdown', Mock())
    monkeypatch.setattr(b, 'show_window', Mock())
    b.request_safe_exit()
    b.request_safe_exit()
    assert not b.shutdown.called and b.show_window.call_count == 2
    b.request_safe_exit()
    b.shutdown.assert_called_once()
