"""desktop.py 桥接 API 测试：手动扫描、重复启动窗口唤醒、加载页错误显示。

不碰真实 USB / GUI：Engine 与 Window 全部用假对象注入。
"""
from __future__ import annotations

import sys
import threading
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import desktop  # noqa: E402


def test_web_editor_has_manual_scan_button_and_handler():
    """产品入口应把手动扫描放在一级工具栏，且前端绑定桌面 API。"""
    html = (Path(desktop.__file__).parent / "web" / "index.html").read_text(encoding="utf-8")
    js = (Path(desktop.__file__).parent / "web" / "editor.js").read_text(encoding="utf-8")
    assert 'id="btn-scan-screen"' in html
    assert "api.connect_screen(0)" in js
    assert "els.scanScreen?.addEventListener('click', quickScanScreen)" in js


# ---------------------------------------------------------------- Bridge.connect_screen
class _FakeEngine:
    """只实现 connect_screen 会用到的字段/方法。"""

    def __init__(self, screens: int = 1) -> None:
        self.runtimes = [types.SimpleNamespace(device_key=f"@{i}") for i in range(screens)]
        self._scan_calls = 0
        self._raise = None
        # 每次扫描追加一块屏
        self._grow = 1

    def _rt_key(self, rt):  # noqa: ANN001
        return rt.device_key

    def _scan_and_attach(self, seen):  # noqa: ANN001
        self._scan_calls += 1
        if self._raise is not None:
            raise self._raise
        for _ in range(self._grow):
            self.runtimes.append(types.SimpleNamespace(device_key=f"@new{self._scan_calls}"))

    def status(self) -> dict:
        return {"running": True, "screens": len(self.runtimes)}


def _make_bridge(engine) -> desktop.Bridge:  # noqa: ANN001
    b = desktop.Bridge()
    b.engine = engine
    return b


def test_connect_screen_adds_and_reports():
    bridge = _make_bridge(_FakeEngine(screens=1))
    result = bridge.connect_screen(0)
    assert result["ok"] is True
    assert result["added"] == 1
    assert result["screens"] == 2
    assert result["status"]["running"] is True


def test_connect_screen_without_engine_reports_error():
    bridge = desktop.Bridge()  # 没有 engine
    result = bridge.connect_screen(0)
    assert result["ok"] is False
    assert "尚未启动" in result["error"]


def test_connect_screen_negative_index_rejected():
    bridge = _make_bridge(_FakeEngine())
    result = bridge.connect_screen(-1)
    assert result["ok"] is False
    assert "负数" in result["error"]


def test_connect_screen_scan_failure_returns_error():
    eng = _FakeEngine()
    eng._raise = RuntimeError("libusb 卡死")
    bridge = _make_bridge(eng)
    result = bridge.connect_screen(0)
    assert result["ok"] is False
    assert "libusb" in result["error"]


def test_connect_screen_hung_scan_returns_pending(monkeypatch):
    """扫描卡住 12 秒以上时，返回 pending 而不是永远阻塞 UI。"""
    eng = _FakeEngine()

    def _hang(seen):  # noqa: ANN001
        threading.Event().wait(60)  # 永不返回

    eng._scan_and_attach = _hang
    bridge = _make_bridge(eng)
    result = bridge.connect_screen(0)
    assert result["pending"] is True
    assert result["screens"] == 1  # 没变


# ---------------------------------------------------------------- acquire_single_instance
def test_duplicate_instance_restores_window(monkeypatch):
    """重复启动时唤醒主窗口并返回 False，避免再启动第二套推流。"""
    monkeypatch.setattr(desktop, '_create_mutex', lambda: (123, 183))

    calls = []

    class _User32:
        @staticmethod
        def FindWindowW(_class, title):
            assert title == desktop.APP_TITLE
            return 456

        @staticmethod
        def ShowWindow(hwnd, command):
            calls.append(("show", hwnd, command))
            return True

        @staticmethod
        def SetForegroundWindow(hwnd):
            calls.append(("foreground", hwnd))
            return True

    class _Windll:
        kernel32 = types.SimpleNamespace(CloseHandle=lambda handle: calls.append(('closed', handle.value)))
        user32 = _User32()

    monkeypatch.setattr(desktop.ctypes, "windll", _Windll(), raising=False)
    assert desktop.acquire_single_instance() is False
    assert ("show", 456, 9) in calls
    assert ("foreground", 456) in calls
    assert ('closed', 123) in calls


def test_admin_mutex_access_denied_never_starts_duplicate(monkeypatch):
    """普通权限无法打开管理员实例的 Global 互斥量时也要阻止第二进程。"""
    monkeypatch.setattr(desktop, '_create_mutex', lambda: (None, 5))
    monkeypatch.setattr(desktop, '_notify_existing_instance', lambda: False)

    class _User32:
        @staticmethod
        def FindWindowW(*_args):
            return 0  # 管理员窗口可能因权限隔离而不可见

        @staticmethod
        def MessageBoxW(*_args):
            return 1

    class _Windll:
        user32 = _User32()

    monkeypatch.setattr(desktop.ctypes, "windll", _Windll(), raising=False)
    assert desktop.acquire_single_instance() is False


def test_first_instance_returns_true(monkeypatch):
    monkeypatch.setattr(desktop, '_create_mutex', lambda: (123, 0))
    assert desktop.acquire_single_instance() is True
    monkeypatch.setattr(desktop, '_create_mutex', lambda: (None, 6))
    assert desktop.acquire_single_instance() is False


def test_elevated_handoff_waits_for_old_mutex(monkeypatch):
    results = iter([(124, 183), (125, 0)])
    monkeypatch.setattr(desktop, '_create_mutex', lambda: next(results))
    monkeypatch.setattr(desktop.ctypes, 'windll', types.SimpleNamespace(
        kernel32=types.SimpleNamespace(CloseHandle=lambda handle: None)))
    assert desktop.acquire_single_instance(wait_for_exit=True)


def test_scan_counts_new_keys_when_stale_devices_removed():
    engine = _FakeEngine(3)
    def scan(seen):
        seen.add('@new')
        engine.runtimes[:] = [engine.runtimes[0], types.SimpleNamespace(device_key='@new')]
    engine._scan_and_attach = scan
    result = _make_bridge(engine).connect_screen()
    assert result['added'] == 1 and result['screens'] == 2


def test_shutdown_during_boot_stops_late_engine_and_blocks_retry(monkeypatch):
    b = desktop.Bridge()
    entered, release, stopped = threading.Event(), threading.Event(), threading.Event()
    def build(**options):
        entered.set()
        assert release.wait(3)
        return types.SimpleNamespace(port=8765, stop=stopped.set)
    monkeypatch.setattr(desktop.app_module, 'build_engine', build)
    t = threading.Thread(target=lambda: b.restart_engine(initial=True))
    t.start()
    assert entered.wait(2)
    assert not b.restart_engine()['ok']
    b.shutdown()
    release.set()
    t.join(3)
    assert stopped.is_set() and b.engine is None and not b.boot_url
    assert not b.restart_engine()['ok']


def test_retry_preserves_launch_options(monkeypatch):
    b = desktop.Bridge()
    b.engine_options.update(port=9100, rotate=90)
    calls = []
    def build(**options):
        calls.append(options)
        if len(calls) == 1:
            raise RuntimeError('offline')
        return types.SimpleNamespace(port=9100, runtimes=[])
    monkeypatch.setattr(desktop.app_module, 'build_engine', build)
    assert b.restart_engine(initial=True)['error'] == 'offline'
    assert b.restart_engine()['url'] == 'http://127.0.0.1:9100/'
    assert calls == [b.engine_options] * 2 and not b.boot_error


def test_tray_failure_restores_and_disables_hide(monkeypatch):
    b = desktop.Bridge()
    calls = []
    b.window = types.SimpleNamespace(show=lambda: calls.append('show'), restore=lambda: None,
                                     hide=lambda: calls.append('hide'))
    assert not b.hide_window()['ok']
    monkeypatch.setattr(desktop.autostart, 'is_enabled', lambda: False)
    class Icon:
        def run(self, setup):
            setup(self)
            assert b.tray_ready.is_set()
            raise RuntimeError('tray failed')
        def update_menu(self):
            pass
    desktop._run_tray(b, Icon())
    assert calls == ['show'] and not b.tray_ready.is_set()


def test_hide_requires_shell_confirmation(monkeypatch):
    import ctypes
    b = desktop.Bridge()
    calls = []
    class Data(ctypes.Structure):
        _fields_ = [('cbSize', ctypes.c_int), ('hWnd', ctypes.c_void_p), ('uFlags', ctypes.c_int)]
    replies = iter([False, True])
    def probe(code, data):
        assert code == 1 and data.hWnd == 42 and not data.uFlags
        return next(replies)
    win32 = types.SimpleNamespace(NIM_MODIFY=1, NOTIFYICONDATAW=Data, Shell_NotifyIcon=probe)
    monkeypatch.setitem(sys.modules, 'pystray._util', types.SimpleNamespace(win32=win32))
    b._tray = types.SimpleNamespace(_hwnd=42)
    b.tray_ready.set()
    b.window = types.SimpleNamespace(hide=lambda: calls.append('hide'))
    assert not b.hide_window()['ok'] and not calls
    assert b.hide_window()['ok'] and calls == ['hide']


def test_duplicate_start_does_not_query_or_migrate_tasks(monkeypatch):
    monkeypatch.setattr(desktop, 'setup_logging', lambda: None)
    monkeypatch.setattr(desktop, 'acquire_single_instance', lambda **kw: False)
    calls = []
    monkeypatch.setattr(desktop.autostart, 'migrate_task_to_limited', lambda: calls.append('migration'))
    monkeypatch.setattr(desktop.autostart, '_run', lambda args: calls.append(args))
    assert desktop.main(['--show-console', '--show']) == 0
    assert not calls


# ---------------------------------------------------------------- Api 反射安全
def test_api_exposes_connect_screen():
    """pywebview 靠 dir() 反射生成函数表：connect_screen 必须是可调用属性。"""
    bridge = _make_bridge(_FakeEngine())
    api = desktop.Api(bridge)
    assert callable(getattr(api, "connect_screen", None))
    # 下划线属性不允许出现在公开名字里（防止 pywebview 递归大对象）
    public = [n for n in dir(api) if not n.startswith("_")]
    assert all(callable(getattr(api, n, None)) for n in public), \
        f"非 callable 公开属性: {[n for n in public if not callable(getattr(api, n, None))]}"
