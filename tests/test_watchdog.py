"""屏幕守护线程测试：开机时 USB 枚举慢、屏幕晚出现，watchdog 要能自动补推流线程。"""
from __future__ import annotations

import sys
import threading
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import app as app_module  # noqa: E402
import msdisplay  # noqa: E402


class _FakeDev:
    """假 MSDisplay：只带 watchdog 用到的字段。"""

    def __init__(self, name: str, serial: str, address: int | None = None) -> None:
        self.name = name
        self.usb_serial = serial
        self.usb = types.SimpleNamespace(address=address if address is not None else name.rsplit("@", 1)[-1])


def _make_engine(monkeypatch, discovered: list[_FakeDev], key: str = "rt0"):
    """不接真实 USB，构造一个只含假 runtime 的 Engine。"""
    started = threading.Event()

    class _FakeRT:
        device_key = key
        binding_key = app_module.ScreenRuntime.binding_key
        delivered = ('', -1)

        def __init__(self):
            self.device_key = key
            self.index = 0
            self.match_serial = ''
            self.missed_scans = 0
            self.stopped = False
            self.heartbeat = 0.5
            self.info = {}
            self.label = "屏幕1"
            self.page_name = ""
            self.logical = None
            self.stream = None
            self.dev = None
            self.frames = 0
            self.errors = 0
            self.real_fps = 0.0
            self._fps = 30.0
            self.fps = 30.0
            self.stage = "启动中"
            self.connected_at = 0.0
            self.last_error = ""
            self.started_at = 0.0
            self.forced_panel = None

        def is_alive(self):
            return True

        def stop(self):
            self.stopped = True

        def start(self):
            started.set()

    rt = _FakeRT()
    engine = app_module.Engine(
        sampler=types.SimpleNamespace(), pages=types.SimpleNamespace(),
        store=None, runtimes=[rt], service=None, server=None, port=0,
    )
    # 停掉自动启动的 watchdog 线程，测试里手动调 _scan_and_attach
    engine._watchdog_stop.set()
    engine._watchdog.join(timeout=2.0)
    monkeypatch.setattr(app_module.ScreenRuntime, 'start', lambda self: None)
    monkeypatch.setattr(msdisplay.MSDisplay, "discover",
                        classmethod(lambda cls, verbose=True: discovered))
    return engine, started


def test_watchdog_attaches_new_screen(monkeypatch):
    """第二块屏开机后才枚举出来：watchdog 扫描后 runtimes 从 1 变 2。"""
    late = _FakeDev("345f:9132@2", "SERIAL-LATE")
    engine, _ = _make_engine(monkeypatch, [late])
    seen = {engine._rt_key(rt) for rt in engine.runtimes}
    assert len(engine.runtimes) == 1

    engine._scan_and_attach(seen)

    assert len(engine.runtimes) == 2
    assert engine.runtimes[1].device_key == "@2"
    assert engine.runtimes[1].match_serial == "SERIAL-LATE"


def test_manual_scan_then_watchdog_does_not_claim_twice(monkeypatch):
    engine, _ = _make_engine(monkeypatch, [_FakeDev('345f:9132@2', '')], key='@1')
    monkeypatch.setattr(app_module.ScreenRuntime, 'start', lambda self: None)
    watchdog_seen = {'@1'}
    engine._scan_and_attach({'@1'})
    engine._scan_and_attach(watchdog_seen)
    assert [rt.device_key for rt in engine.runtimes] == ['@1', '@2']


def test_usb_reorder_and_missing_serial_do_not_steal_cooler(monkeypatch):
    cooler = _FakeDev('345f:9132@1', '')
    case = _FakeDev('345f:9132@2', '')
    devices = [cooler]
    opened = []
    for dev in (cooler, case):
        dev.open = lambda d=dev: opened.append(d.name)
        dev.identify = lambda verbose=False: {}
    monkeypatch.setattr(msdisplay.MSDisplay, 'discover', lambda verbose=False: devices)
    rt = app_module.ScreenRuntime(None, None, index=0, device_key='@2')
    assert not rt._connect()
    assert opened == []
    devices.append(case)
    assert rt._connect() and rt.dev is case and not rt.last_error
    devices.reverse()
    other = app_module.ScreenRuntime(None, None, index=0, device_key='@1')
    assert other._connect() and other.dev is cooler
    assert opened == [case.name, cooler.name]


def test_watchdog_ignores_known_screen(monkeypatch):
    """同一块屏（按 USB 地址判断）重复扫描不会重复建线程。"""
    dev = _FakeDev("345f:9132@1", "SERIAL-KNOWN", address=1)
    engine, _ = _make_engine(monkeypatch, [dev], key="@1")
    seen = {engine._rt_key(rt) for rt in engine.runtimes}
    engine._scan_and_attach(seen)
    assert len(engine.runtimes) == 1  # 已在册：不重复接入
    engine._scan_and_attach(seen)
    assert len(engine.runtimes) == 1


def test_serial_unreadable_screen_is_still_attached(monkeypatch):
    """开机时 MCU 冷启动，serial 可能读不到（空串）：看门狗必须照样接入。

    2026-12-11 开机黑屏事故的回归测试：之前这里会跳过 serial 为空的设备，
    导致开机自启时第二块屏永远接不上，只能手点「重连屏幕」。
    """
    dev = _FakeDev("345f:9132@9", "", address=9)
    engine, _ = _make_engine(monkeypatch, [dev])
    seen = {engine._rt_key(rt) for rt in engine.runtimes}
    engine._scan_and_attach(seen)
    assert len(engine.runtimes) == 2  # serial 为空也要接入
    assert engine.runtimes[1].device_key == "@9"
    assert engine.runtimes[1].match_serial == ""


def test_no_screen_at_boot_is_not_fatal(monkeypatch, tmp_path):
    """启动时一块屏都没有：build_engine 不抛 RuntimeError，engine 正常返回。"""
    monkeypatch.setattr(msdisplay.MSDisplay, "discover",
                        classmethod(lambda cls, verbose=True: []))
    monkeypatch.setattr(app_module, 'Telemetry', lambda: types.SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(app_module.Sampler, 'start', lambda self: None)
    page_store = app_module.PageStore
    monkeypatch.setattr(app_module, 'PageStore', lambda: page_store(tmp_path / 'pages.json'))
    monkeypatch.setattr(app_module, 'AssetStore', object)
    engine = app_module.build_engine(editor=False, verbose=False)
    assert engine.runtimes == []
    engine.stop()


def test_watchdog_survives_hanging_discover(monkeypatch):
    """discover 永久卡住（开机 USB 子系统未就绪）：看门狗超时跳过，不死锁。

    2026-12-12 开机两块屏全黑事故的回归测试：看门狗第一次 discovery
    就挂在 usb.core.find() 里不出来，后续扫描永远不发生。修复后 discovery
    在子线程跑，10 秒超时后本轮跳过、下轮继续。
    """
    release = threading.Event()
    calls = []

    def _hang(cls, verbose=True):  # noqa: ANN001
        calls.append(threading.current_thread())
        release.wait(3)
        return []

    dev = _FakeDev("345f:9132@1", "S1", address=1)
    engine, _ = _make_engine(monkeypatch, [dev], key="@1")
    # _make_engine 装的是"正常返回"的 mock；这里换回"卡住"的 mock
    monkeypatch.setattr(msdisplay.MSDisplay, "discover",
                        classmethod(_hang))
    seen = {engine._rt_key(rt) for rt in engine.runtimes}
    monkeypatch.setattr(app_module, '_SCAN_TIMEOUT', 0.05)
    try:
        for _ in range(3):
            engine._scan_and_attach(seen)
        rt = app_module.ScreenRuntime(None, None, device_key='@1')
        assert not rt._connect() and '等待驱动' in rt.last_error
        assert len(calls) == 2
        assert engine.runtimes[0].missed_scans == 0
    finally:
        release.set()
        for t in calls:
            t.join(1)
    monkeypatch.setattr(msdisplay.MSDisplay, 'discover', lambda verbose: [dev])
    engine._scan_and_attach(seen)
    assert len(engine.runtimes) == 1


def test_retire_offline_and_allow_replug(monkeypatch):
    devices = []
    engine, _ = _make_engine(monkeypatch, devices, key='@1')
    old = engine.runtimes[0]
    seen = {'@1'}
    for _ in range(3):
        engine._scan_and_attach(seen)
    assert old.stopped and not engine.runtimes
    devices.append(_FakeDev('345f:9132@1', 'new'))
    engine._scan_and_attach({'@1'})
    assert engine.runtimes[0].match_serial == 'new'


def test_reused_address_does_not_open_other_screen(monkeypatch):
    dev = _FakeDev('345f:9132@1', 'new')
    opened = []
    dev.open = lambda: opened.append(dev)
    engine, _ = _make_engine(monkeypatch, [dev], key='@1')
    old = app_module.ScreenRuntime(None, None, match_serial='old', device_key='@1')
    engine.runtimes[:] = [old]
    assert not old._connect() and not opened
    engine._scan_and_attach(set())
    assert old._stop_event.is_set() and engine.runtimes[0].match_serial == 'new'


def test_same_address_on_different_buses():
    a, b = _FakeDev('a@1', ''), _FakeDev('b@1', '')
    a.usb.bus, b.usb.bus = 1, 2
    assert app_module._usb_key(a) != app_module._usb_key(b)


def test_ambiguous_address_never_opens(monkeypatch):
    devs = [_FakeDev('a@1', ''), _FakeDev('b@1', '')]
    opened = []
    for d in devs:
        d.open = lambda: opened.append(True)
    monkeypatch.setattr(msdisplay.MSDisplay, 'discover', lambda verbose: devs)
    rt = app_module.ScreenRuntime(None, None, device_key='@1')
    assert not rt._connect() and not opened


def test_scan_finishing_after_shutdown_cannot_start_runtime(monkeypatch):
    engine, _ = _make_engine(monkeypatch, [])
    engine.runtimes.clear()
    engine.sampler = types.SimpleNamespace(stop=lambda: None, telemetry=types.SimpleNamespace(close=lambda: None))

    def delayed(verbose):
        engine.stop()
        return [_FakeDev('screen@2', 'S2')]

    monkeypatch.setattr(msdisplay.MSDisplay, 'discover', delayed)
    engine._scan_and_attach(set())
    assert engine._stopping and not engine.runtimes


def test_friendly_labels_in_status(monkeypatch):
    """status()/screens() 里带中文友好名。"""
    dev = _FakeDev("345f:9132@1", "SERIAL-X")
    engine, _ = _make_engine(monkeypatch, [dev])
    engine.runtimes[0].info = {"model": "MCVKC03"}
    st = engine.status()
    assert st["screens"][0]["label"] == "机箱屏"
    engine.runtimes[0].info = {"model": "VMAXB01"}
    assert engine.status()["screens"][0]["label"] == "冷头屏"
    sc = engine.screens()
    assert sc[0]["label"] == "冷头屏"
