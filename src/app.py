"""双屏实时监控 —— 低占用替代 demo 的主程序。

设计目标（对照官方 Myth.Cool 的实测问题）
  1. 低占用：单采集线程 1Hz + 每屏一个推送线程；渲染静态层缓存，
     方屏 1.0ms/帧、竖屏 2.2ms/帧；无 Electron 多进程、无 GPU 合成。
  2. 不卡顿：USB 带宽按 UYVY 计（480×480 约 27MB/s 可跑满 59fps），
     目标帧率默认 30fps，留出余量，避免官方 60fps 推流导致的背压掉帧。
  3. 不闪烁：使用厂自定义 VIC（0x8F / 0xA0），不用 VIC=0。
  4. 可恢复：USB 掉线自动重连，buffer 卡死时重新初始化流。
  5. 可降级：温度读不到（非管理员）显示 --，不影响其余数据与推送。
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
import time
import traceback
from concurrent.futures import Future
from pathlib import Path
from typing import Any

# 必须在 numpy 被导入之前设好：OpenBLAS 会按 CPU 线程数预留大块缓冲，本机 20 线程
# 时打包版进程工作集实测从 219MB 涨到 827MB，而我们只用 numpy 做整型数组切片，
# 根本用不到多线程 BLAS。写成 setdefault，用户想改还能在外部覆盖。
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image  # noqa: E402

import msdisplay  # noqa: E402
from assets import AssetStore  # noqa: E402
from editor_server import EditorService, snapshot_data, start_editor  # noqa: E402
from imaging import enhance_frame, output_frame  # noqa: E402
from panel_color import PanelColor, compensate
from pages import PageStore  # noqa: E402
from telemetry import Snapshot, Telemetry  # noqa: E402
from widgets import PageRenderer  # noqa: E402

COLOR_MAP = {"uyvy": msdisplay.COLOR_UYVY, "bgr888": msdisplay.COLOR_BGR888}


class Sampler(threading.Thread):
    """按需共享硬件采样。纯装饰不创建 Telemetry，更不启动外部传感器进程。"""

    def __init__(self, interval: float = 1.0):
        super().__init__(name="sampler", daemon=True)
        self.telemetry: Telemetry | None = None
        self.interval = max(0.1, interval)
        self._lock = threading.Lock()
        self._snap = self._empty()
        self._demand = threading.Event()
        self._until = 0.0
        self.error = ''
        self._stop_event = threading.Event()

    @staticmethod
    def _empty() -> Snapshot:
        # None 本身会被离线编辑器转换成示例数据；未采样不能假扮实测值。
        return Snapshot(timestamp=0, cpu_percent=None, cpu_freq_mhz=None,
                        ram_percent=None, ram_used_gb=None)

    def request(self) -> None:
        with self._lock:
            self._until = time.monotonic() + max(5.0, self.interval * 2)
            self._demand.set()

    def latest(self) -> Snapshot:
        with self._lock:
            return self._snap

    def _release(self) -> None:
        telemetry, self.telemetry = self.telemetry, None
        if telemetry is not None:
            try:
                telemetry.close()
            except Exception:
                logging.exception('释放传感器失败')
        with self._lock:
            self._snap = self._empty()
            self.error = ''

    def run(self) -> None:
        try:
            while self._demand.wait() and not self._stop_event.is_set():
                with self._lock:
                    expired = time.monotonic() >= self._until
                    if expired:
                        self._demand.clear()
                if expired:
                    self._release()
                    continue
                try:
                    if self.telemetry is None:
                        self.telemetry = Telemetry()
                    snap = self.telemetry.sample()
                    if snap is None:
                        raise RuntimeError('传感器没有返回数据')
                    self.error = ''
                except Exception as exc:
                    if not self.error:
                        logging.warning('传感器采样失败：%s', exc)
                    self.error = str(exc) or type(exc).__name__
                    snap = self._empty()
                with self._lock:
                    self._snap = snap
                self._stop_event.wait(self.interval)
        finally:
            self._release()

    def stop(self) -> None:
        self._stop_event.set()
        self._demand.set()


def _needs_monitoring(page) -> bool:
    return page.background.get('reactive') == 'cpu.temp' or any(
        str(widget.props.get(key, '')).startswith(('cpu.', 'gpu.', 'ram.', 'net.'))
        for widget in page.widgets for key in ('bind', 'bind_outer'))


def _usb_key(device) -> str:
    bus = getattr(device.usb, 'bus', None)
    address = getattr(device.usb, 'address', None)
    return '@' + (f'{bus}:' if bus is not None else '') + str(address if address is not None else device.name)


# 原生 USB 调用不可强制中断；跨引擎共用上限，防止重启、手动扫描和重连
# 每轮各泄漏一个线程。保留第二个槽，允许一次永久挂起后继续枚举。
_PROBE_SLOTS = threading.BoundedSemaphore(2)
_SCAN_TIMEOUT = 10.0


def _discover(timeout: float, verbose: bool = False) -> list:
    deadline = time.monotonic() + timeout
    if not _PROBE_SLOTS.acquire(timeout=timeout):
        raise TimeoutError('USB 枚举仍在等待驱动响应')
    result = Future()

    def probe():
        try:
            result.set_result(msdisplay.MSDisplay.discover(verbose=verbose))
        except BaseException as exc:  # 后端缺失时可能抛 SystemExit
            result.set_exception(exc)
        finally:
            _PROBE_SLOTS.release()

    try:
        threading.Thread(target=probe, daemon=True, name='usb-discover').start()
    except BaseException:
        _PROBE_SLOTS.release()
        raise
    try:
        return result.result(timeout=max(0.0, deadline - time.monotonic()))
    except TimeoutError as exc:
        raise TimeoutError(f'USB 枚举超过 {timeout:g} 秒') from exc


class ScreenRuntime(threading.Thread):
    """一块屏的完整生命周期：连接 → 初始化流 → 渲染推帧 → 断线重连。"""

    def __init__(
        self,
        sampler: Sampler,
        pages: PageStore,
        *,
        store=None,
        panel: tuple[int, int] | None = None,
        rotate: int | None = None,
        fps: float | None = None,
        color: int | None = None,
        brightness: int | None = None,
        contrast: int | None = None,
        match_serial: str = "",
        index: int = 0,
        heartbeat: float = 0.5,
        name: str = "",
        device_key: str = "",
        panel_color: PanelColor | None = None,
    ):
        super().__init__(name=name or "screen", daemon=True)
        self.sampler = sampler
        self.pages = pages
        self.store = store
        self.panel_color = panel_color
        self.started_at = time.time()
        self.forced_panel = panel
        self.forced_rotate = rotate
        self.forced_fps = fps
        self.forced_color = color
        self.forced_brightness = brightness
        self.forced_contrast = contrast
        self._fps = fps or 30.0
        self.color = color or msdisplay.COLOR_BGR888
        self.brightness = brightness or 100
        self.contrast = contrast or 100
        self.match_serial = match_serial
        self.index = index
        self.device_key = device_key or match_serial or name
        self.heartbeat = heartbeat
        self.label = name
        self.page_name = ""
        self.delivered = ('', -1)
        self.last_sent_at = 0.0
        self.paused = False
        self.logical: tuple[int, int] | None = None   # 逻辑（排版）尺寸
        self.stream: tuple[int, int] | None = None    # 实际推流尺寸
        self.sent_total = 0
        self._stop_event = threading.Event()
        self.dev: msdisplay.MSDisplay | None = None
        self.info: dict = {}
        self.frames = 0
        self.errors = 0
        self.real_fps = 0.0
        self.busy_ms = 0.0
        self.last_error = ""
        # 给界面看的阶段：未连接 / 连接中 / 推流中 / 断线重连
        self.stage = "启动中"
        self.connected_at = 0.0
        self.missed_scans = 0

    @property
    def fps(self) -> float:
        """目标帧率（取自页面配置或命令行覆盖），实时帧率看 real_fps。"""
        return self._fps

    # ------------------------------------------------------------------ 生命周期
    def stop(self) -> None:
        self._stop_event.set()

    def _connect(self) -> bool:
        log = logging.getLogger("screendash.screen")
        try:
            devs = _discover(_SCAN_TIMEOUT)
        except SystemExit as e:  # 找不到 libusb
            self.last_error = str(e)
            return False
        except Exception as e:  # noqa: BLE001
            self.last_error = f"枚举失败：{e}"
            return False
        if not devs:
            self.last_error = "未发现 345f:9132 屏幕（检查 USB 连接与 libusb-win32 驱动）"
            return False
        # 两次发现之间可能出现另一块屏，列表顺序会变。已分配地址的线程只打开
        # 自己的地址；拔插换地址后由看门狗接入，旧线程不能改抢另一块屏。
        if self.device_key.startswith('@'):
            matches = [d for d in devs if _usb_key(d) == self.device_key]
            if len(matches) > 1:
                self.last_error = 'USB 地址重复，无法安全区分屏幕'
                return False
            target = matches[0] if matches else None
        elif self.match_serial:
            target = next((d for d in devs if d.usb_serial == self.match_serial), None)
        else:
            target = devs[self.index] if self.index < len(devs) else None
        if target is None:
            self.last_error = f"找不到目标屏幕 {self.device_key or f'#{self.index}'}"
            return False
        if self._stop_event.is_set():
            return False
        if self.match_serial and target.usb_serial and self.match_serial != target.usb_serial:
            self.last_error = 'USB 地址已被其他屏幕复用，等待重新扫描'
            return False
        if target.usb_serial:
            self.match_serial = target.usb_serial
        try:
            target.open()
            info = target.identify(verbose=False)
        except Exception as e:  # noqa: BLE001
            self.last_error = f"{target.name} 打开失败：{e}"
            log.warning("[%s] %s；尝试释放后重试", self.label, self.last_error)
            try:
                target.close()
            except Exception:  # noqa: BLE001
                pass
            return False
        self.info = info
        self.last_sent_at = 0.0
        self.page_name = ''
        self.dev = target
        self.last_error = ''
        return True

    def _resolve_panel(self) -> tuple[tuple[int, int], tuple[int, int], int]:
        """返回 (逻辑尺寸, 流尺寸, 默认旋转)。

        逻辑尺寸 = 编辑器里排版的尺寸（也是这块屏"正向所见"的尺寸）；
        流尺寸 = 面板固件真正接收的尺寸（VIC 表里的那一个）。
        两者不一致时由输出层旋转补正，比如 960×360 的横条屏要转成 360×960 再推。
        """
        assert self.dev is not None
        model = str(self.info.get("model") or "")
        if self.forced_panel is not None:
            # 命令行显式指定时以它为准，逻辑=流，不做补正旋转
            return tuple(self.forced_panel), tuple(self.forced_panel), \
                int(self.forced_rotate or 0) % 360
        logical = self.dev.panel or self.info.get("panel") or msdisplay.PANEL_MODELS.get(model)
        stream = self.dev.stream or self.info.get("stream") or (
            msdisplay.PANEL_STREAM.get(model, logical) if logical else None)
        if logical is None:
            # 型号未知时不再瞎猜分辨率，直接报错，避免把 480×272 的屏按 480×480 推
            raise RuntimeError(
                f"无法识别面板分辨率（型号='{model}'）。请用 --panel WxH 显式指定。"
            )
        rotate = self.forced_rotate
        if rotate is None:
            rotate = msdisplay.PANEL_ROTATE.get(model, 0)
        return tuple(logical), tuple(stream or logical), int(rotate) % 360

    def run(self) -> None:
        backoff = 1.0
        while not self._stop_event.is_set():
            self.stage = "连接中"
            if not self._connect():
                self.stage = "未连接"
                logging.getLogger("screendash.screen").info(
                    "[%s] 连接失败：%s，%.0fs 后重试", self.label, self.last_error, backoff)
                self._stop_event.wait(backoff)
                backoff = min(5.0, backoff * 1.6)  # 封顶 5 秒：开机慢枚举下 10 秒太迟钝
                continue
            backoff = 1.0
            self.connected_at = time.time()
            self.stage = "等待首帧"
            try:
                if not self._stop_event.is_set():
                    self._stream_loop()
            except Exception as e:  # noqa: BLE001
                self.errors += 1
                self.last_error = str(e)
                self.stage = "断线重连"
                logging.getLogger("screendash.screen").warning(
                    "[%s] 推流中断：%s", self.label, e)
            finally:
                self.delivered = ('', -1)
                self.paused = False
                if self.dev is not None:
                    try:
                        self.dev.close()
                    except Exception:  # noqa: BLE001
                        pass
                    self.dev = None
                self.real_fps = 0.0
                self.connected_at = 0.0
            if not self._stop_event.is_set():
                self.stage = "断线重连"
                self._stop_event.wait(1.0)

    # ------------------------------------------------------------------ 推帧主循环
    def _pick_page(self, logical: tuple[int, int]):
        """给这块屏挑一张页面：按序列号/物理尺寸绑定（尺寸优先于枚举顺序）。"""
        return self.pages.pick_with_revision(self.binding_key(), self.index, logical)

    def binding_key(self):
        model = self.info.get('model')
        if model in msdisplay.PANEL_MODELS:
            return 'model:' + model
        return getattr(self.dev, 'usb_serial', '') or self.match_serial or ''

    def _stream_loop(self) -> None:
        assert self.dev is not None
        dev = self.dev
        logical, (stream_w, stream_h), panel_rotate = self._resolve_panel()
        self.logical, self.stream = logical, (stream_w, stream_h)
        correct = self.info.get('model') == 'VMAXB01' and self.stream == (480, 480)
        # 页面按"屏幕正向所见"设计（= 逻辑尺寸）；旋转只发生在输出阶段

        # 页面来自编辑器；命令行显式给出的参数优先（方便压测/排查）
        page, page_rev = self._pick_page(logical)
        monitoring = _needs_monitoring(page)
        request = getattr(self.sampler, 'request', None)
        next_request = 0.0
        color = self.forced_color if self.forced_color is not None else COLOR_MAP.get(
            str(page.target.get("color") or "bgr888"), msdisplay.COLOR_BGR888)
        brightness = (self.forced_brightness if self.forced_brightness is not None
                      else int(page.target.get("brightness", 100)))
        contrast = (self.forced_contrast if self.forced_contrast is not None
                    else int(page.target.get("contrast", 100)))
        fps = self.forced_fps or float(page.target.get("fps") or 30)
        rotate = self.forced_rotate if self.forced_rotate is not None else int(
            page.target.get("rotate", panel_rotate))
        rotate = rotate % 360

        dev.init_stream(stream_w, stream_h, color=color)
        renderer = PageRenderer(page, self.store)
        self._fps, self.color = fps, color
        self.brightness, self.contrast = brightness, contrast
        self.page_name = ''
        self.delivered = ('', -1)

        logging.getLogger("screendash.screen").info(
            "[%s] 已连接 型号=%s 页面=%s 流=%dx%d 逻辑=%dx%d 旋转=%d° 目标=%.0ffps",
            self.label, self.info.get("model") or "未知", page.name,
            stream_w, stream_h, logical[0], logical[1], rotate, fps)

        sent = 0
        t_start = time.perf_counter()
        first = True
        next_t = t_start
        last_key: tuple | None = None
        last_sent_at = 0.0
        heartbeat = self.heartbeat
        while not self._stop_event.is_set():
            # 播放版本变化才热更新；仅保存草稿不会打断播放。
            if self.pages.revision != page_rev:
                last_key = None
                page, page_rev = self._pick_page(logical)
                monitoring = _needs_monitoring(page)
                renderer = PageRenderer(page, self.store)
                self.stage = '等待新画面'
                new_color = self.forced_color if self.forced_color is not None else COLOR_MAP.get(
                    str(page.target.get("color") or "bgr888"), msdisplay.COLOR_BGR888)
                new_fps = self.forced_fps or float(page.target.get("fps") or 30)
                new_rotate = (self.forced_rotate if self.forced_rotate is not None else int(
                    page.target.get("rotate", panel_rotate))) % 360
                new_brightness = (self.forced_brightness if self.forced_brightness is not None
                                  else int(page.target.get("brightness", 100)))
                new_contrast = (self.forced_contrast if self.forced_contrast is not None
                                else int(page.target.get("contrast", 100)))
                if new_color != color:
                    first = True
                    color = new_color
                    dev.init_stream(stream_w, stream_h, color=color)
                fps, rotate = new_fps, new_rotate
                brightness, contrast = new_brightness, new_contrast
                self._fps, self.color = fps, color
                self.brightness, self.contrast = brightness, contrast
                print(f"[{self.label}] 页面已更新：{page.name}，"
                      f"{page.width}x{page.height} → {logical[0]}x{logical[1]}，{fps:.0f}fps", file=sys.stderr)

            if monitoring and request and time.monotonic() >= next_request:
                request()
                next_request = time.monotonic() + 1.0
            data = snapshot_data(self.sampler.latest() or Sampler._empty()) if monitoring else {}
            elapsed = max(0, int(time.time() - self.started_at))
            hours, rem = divmod(elapsed, 3600)
            data['uptime'] = f'{hours}小时{rem // 60}分' if hours < 24 else f'{hours // 24}天{hours % 24}小时'
            data["fps"] = round(self.real_fps, 1)
            data["screen.name"] = self.info.get("model") or self.label

            # 数据只有 1Hz，30fps 里绝大多数帧与上一帧像素完全相同。
            # 先比指纹，相同就连绘制、编码、推流一起跳过，只留心跳（固件停推过久会 blank）。
            frame_time = time.time()
            profile = self.panel_color.profile if correct and self.panel_color else 'original'
            key = (renderer.fingerprint(data, frame_time), profile)
            now_p = time.perf_counter()
            if key == last_key and not first and now_p - last_sent_at < heartbeat:
                next_t += 1.0 / fps
                now = time.perf_counter()
                if next_t > now:
                    self._stop_event.wait(next_t - now)
                elif now - next_t > 0.5:
                    next_t = now
                continue

            t_frame = time.perf_counter()
            im = renderer.render(data, frame_time)
            im = output_frame(im, rotate, size=(stream_w, stream_h))
            if brightness != 100 or contrast != 100:
                # 交付前整帧调色：USB 屏没有背光，观感亮度只能靠这一层
                im = enhance_frame(im, brightness, contrast)
            raw = compensate(im, profile).tobytes()
            body = msdisplay.encode(raw, stream_w, stream_h, color)
            if self.pages.revision != page_rev or self._stop_event.is_set():
                continue  # 解码期间作品已经被替换，不再发送陈旧帧。
            dev.send_frame(
                stream_w, stream_h, body,
                color=color, trigger=True, enable_output=first,
            )
            last_key = key
            # 只有本次 USB 写入完成且素材有效才确认这件作品；待机黑帧不算发布。
            self.last_error = getattr(renderer, 'media_error', '')
            self.paused = page.id in ('__idle_square', '__idle_tall')
            self.page_name = page.name if not self.paused else ''
            self.last_sent_at = time.time()
            self.stage = '等待作品' if self.paused else '素材异常' if self.last_error else '推流中'
            self.delivered = ('', -1) if self.paused or self.last_error else (page.id, page_rev)
            last_sent_at = time.perf_counter()
            first = False
            self.frames += 1
            self.sent_total += 1
            sent += 1
            self.real_fps = sent / max(0.2, last_sent_at - t_start)
            self.busy_ms = (last_sent_at - t_frame) * 1000.0

            # 固定步长节流：超时则立刻补下一帧（不累积延迟）
            next_t += 1.0 / fps
            now = time.perf_counter()
            if next_t > now:
                self._stop_event.wait(next_t - now)
            elif now - next_t > 0.5:
                next_t = now  # 落后太多就重新对齐，避免长时间追赶


def parse_panel(text: str | None) -> tuple[int, int] | None:
    if not text:
        return None
    try:
        w, h = text.lower().split("x")
        return int(w), int(h)
    except ValueError as e:
        raise SystemExit(f"--panel 需要形如 480x480，收到 {text!r}") from e


def _setup_streams() -> None:
    """打包成 --windowed 的 exe 时没有控制台，把输出改写到日志文件里，别让 print 炸掉。

    控制台场景统一改成 UTF-8，避免被父进程按 GBK 解码成乱码。
    """
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
            except (AttributeError, ValueError):
                pass
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ScreenDash"
        base.mkdir(parents=True, exist_ok=True)
        f = open(base / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f  # type: ignore[assignment]
    except Exception:  # noqa: BLE001
        devnull = open(os.devnull, "w", encoding="utf-8")
        sys.stdout = sys.stderr = devnull  # type: ignore[assignment]


def _diag() -> None:
    """打印自身内存构成的粗粒度诊断（排查打包后 RSS 偏大时用）。"""
    import ctypes
    import gc

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    c = PROCESS_MEMORY_COUNTERS()
    c.cb = ctypes.sizeof(c)
    fn = ctypes.windll.psapi.GetProcessMemoryInfo
    fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), ctypes.c_ulong]
    fn.restype = ctypes.c_int
    fn(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    print(f"[diag] WorkingSet={c.WorkingSetSize / 1048576:.1f}MB "
          f"PeakWS={c.PeakWorkingSetSize / 1048576:.1f}MB "
          f"Pagefile={c.PagefileUsage / 1048576:.1f}MB")
    print(f"[diag] modules={len(sys.modules)} gc_objects={len(gc.get_objects())} "
          f"allocated_blocks={sys.getallocatedblocks()}")


class Engine:
    """一次运行的全部活动部件：采样器 + 每屏推流线程 + 编辑器 HTTP 服务。

    app.py（控制台版）和 desktop.py（桌面窗口版）都通过 build_engine() 拿它，
    避免两套入口各自拼装、行为漂移。
    """

    def __init__(self, *, sampler, pages, store, runtimes: list["ScreenRuntime"],
                 service: EditorService | None, server, port: int, runtime_options=None,
                 scan_error: str = ''):
        self.sampler = sampler
        self.pages = pages
        self.store = store
        self.runtimes = runtimes
        self._runtime_options = dict(runtime_options or {})
        self._stopping = False
        self.service = service
        self.server = server
        self.port = port
        self.started_at = time.time()
        # 屏幕守护：开机时 USB 枚举有先后，第二块屏可能比我们晚几十秒才出现；
        # 这个线程周期性重扫，发现新屏就补一条推流线程，用户不用手点「重连」。
        self._rt_lock = threading.Lock()
        self._scan_lock = threading.Lock()
        self.last_scan = self._scan_report(None if scan_error else len(runtimes), scan_error)
        self._watchdog_stop = threading.Event()
        self._watchdog = threading.Thread(
            target=self._watch_loop, name="screen-watchdog", daemon=True)
        self._watchdog.start()

    def _rt_key(self, rt: "ScreenRuntime") -> str:
        """运行中的设备按总线及地址去重。"""
        return rt.device_key

    @staticmethod
    def _scan_report(count: int | None, error: str = '') -> dict:
        return {'ok': not error, 'discovered': count, 'error': error, 'at': time.time()}

    def _scan_and_attach(self, seen: set[str]) -> dict:
        # 手动扫描和看门狗各有自己的 seen，必须在同一临界区同步当前设备。
        with self._scan_lock:
            if self._stopping:
                return self._scan_report(None, '引擎正在停止')
            seen.clear()
            seen.update(rt.device_key for rt in self.runtimes)
            self.last_scan = self._discover_and_attach(seen)
            return self.last_scan

    def _discover_and_attach(self, seen: set[str]) -> dict:
        """扫一遍 USB，给新出现的屏幕补推流线程。watchdog 与测试都走这里。

        去重键用 USB 地址而不是序列号：设备被本程序 claim 后 iSerialNumber 会读不到
        （变空串），按序列号去重会把同一块屏当成"新屏"再起一条线程去抢它。
        serial 读不到的设备也必须接入：开机时 MCU 冷启动，字符串描述符可能要几秒
        才能读到，跳过它会让看门狗永远扫不进这块屏（2026-12-11 的开机黑屏事故）。
        防"重复接入"只靠地址去重；防"抢占别的进程"靠 libusb claim 失败自然重试。

        discovery 在子线程里跑，带 10 秒超时：开机时 USB 子系统可能
        未就绪，usb.core.find() 枚举会永久卡住——2026-12-12 的开机两块屏
        全黑事故正是因为看门狗第一次 discovery 就挂在里面不出来。
        超时后本轮跳过，下个周期再来；子线程是 daemon 的，进程退出时自然回收。
        """
        log = logging.getLogger("screendash.watchdog")
        try:
            result = _discover(_SCAN_TIMEOUT)
        except (Exception, SystemExit) as exc:
            log.warning('USB 扫描失败，保留已有连接：%s', exc)
            return self._scan_report(None, str(exc) or type(exc).__name__)

        present = {_usb_key(d): d.usb_serial for d in result}
        errors = []
        with self._rt_lock:
            if self._stopping:
                return self._scan_report(None, '引擎正在停止')
            for rt in list(self.runtimes):
                serial = present.get(rt.device_key)
                replaced = bool(serial and rt.match_serial and serial != rt.match_serial)
                rt.missed_scans = rt.missed_scans + 1 if rt.device_key not in present else 0
                if rt.dev is None and (replaced or rt.missed_scans >= 3):
                    rt.stop()
                    self.runtimes.remove(rt)
                    seen.discard(rt.device_key)
                    log.info('回收已离线或地址被复用的屏幕 %s', rt.device_key)

        for d in result:
            key = _usb_key(d)
            if key in seen:
                continue
            try:
                used = {r.index for r in self.runtimes}
                index = next(i for i in range(len(used) + 1) if i not in used)
                rt = ScreenRuntime(
                    self.sampler, self.pages, store=self.store,
                    match_serial=d.usb_serial, index=index,
                    **self._runtime_options,
                    name=f"屏幕{index + 1}", device_key=key,
                )
                with self._rt_lock:
                    if self._stopping:
                        return self._scan_report(None, '引擎正在停止')
                    rt.start()
                    self.runtimes.append(rt)
                seen.add(key)
                log.info("发现新屏幕 %s serial=%r key=%s，已自动拉起推流线程",
                         d.name, d.usb_serial, key)
            except Exception as exc:  # noqa: BLE001 单块屏失败不拖垮看门狗
                errors.append(f'接入 {key} 失败：{exc}')
                log.warning("接入新屏 %s 失败：%s", key,
                            traceback.format_exc(limit=2))
        return self._scan_report(len(present), '；'.join(errors))

    def _watch_loop(self) -> None:
        log = logging.getLogger("screendash.watchdog")
        seen = {self._rt_key(rt) for rt in self.runtimes}
        log.info("看门狗启动：初始 %d 块屏 %s", len(seen), sorted(seen))
        boot_at = time.time()
        # 开机前 60 秒 2 秒一扫（覆盖 USB 慢枚举），5 分钟内 3 秒，之后 15 秒（热插拔兜底）
        while not self._watchdog_stop.wait(
                2.0 if time.time() - boot_at < 60 else
                (3.0 if time.time() - boot_at < 300 else 15.0)):
            try:
                self._scan_and_attach(seen)
            except Exception:  # noqa: BLE001 看门狗永远不许死
                log.warning("扫描周期异常：%s", traceback.format_exc(limit=2))
                seen = {self._rt_key(rt) for rt in self.runtimes}  # 防泄漏：重建 seen


    # -- 对外状态 -----------------------------------------------------------
    @property
    def running(self) -> bool:
        return any(rt.is_alive() for rt in self.runtimes)

    def status(self) -> dict[str, Any]:
        runtimes = tuple(self.runtimes)
        return {
            "running": any(rt.is_alive() for rt in runtimes),
            "scan": self.last_scan.copy(),
            "monitoring": getattr(self.sampler, 'telemetry', None) is not None,
            "monitorError": getattr(self.sampler, 'error', ''),
            "fps": round(sum(rt.real_fps for rt in runtimes), 1),
            "frames": sum(rt.frames for rt in runtimes),
            "errors": sum(rt.errors for rt in runtimes),
            "uptime": round(max(0.0, time.time() - self.started_at), 1),
            "screens": [
                {"name": rt.label,
                 "label": msdisplay.PANEL_LABELS.get(str(rt.info.get("model") or ""), rt.label),
                 "model": rt.info.get("model") or "",
                 "page": rt.page_name,
                 "delivered": rt.delivered if rt.dev is not None else ('', -1),
                 "paused": getattr(rt, 'paused', False),
                 "lastSentAt": getattr(rt, 'last_sent_at', 0.0),
                 "serial": rt.binding_key(), "index": rt.index,
                  "panel": list(rt.logical or getattr(rt.dev, 'panel', None) or []),
                 "stream": "x".join(str(v) for v in (rt.stream or ())),
                 "sent": rt.frames, "fps": round(rt.real_fps, 1),
                 "target_fps": round(rt.fps, 1),
                 "errors": rt.errors, "stage": rt.stage,
                 "connected": rt.dev is not None,
                 "connected_s": round(max(0.0, time.time() - rt.connected_at), 1)
                 if rt.connected_at else 0.0,
                 "error": rt.last_error}
                 for rt in runtimes
            ],
        }

    def extra_data(self) -> dict[str, Any]:
        """补充 Sampler 不采集的推流实时字段。"""
        runtimes = tuple(self.runtimes)
        uptime_s = max(0, int(time.time() - min((rt.started_at for rt in runtimes),
                                                default=self.started_at)))
        days, rem = divmod(uptime_s, 86400)
        hours, rem = divmod(rem, 3600)
        minutes = rem // 60
        uptime = f"{days}天{hours}小时" if days else f"{hours}小时{minutes}分"
        return {
            "fps": round(sum(rt.real_fps for rt in runtimes), 1),
            "screen.name": "双屏" if len(runtimes) > 1 else (
                runtimes[0].label if runtimes else ""),
            "uptime": uptime,
        }

    def screens(self) -> list[dict[str, Any]]:
        """给编辑器的屏幕清单：用运行中的线程信息，别再去 discover（USB 已被独占）。"""
        out = []
        for rt in tuple(self.runtimes):
            dev = rt.dev
            panel = rt.logical or rt.forced_panel or (
                dev.panel if dev else None) or rt.info.get("panel")
            out.append({
                "index": rt.index,
                "connected": dev is not None,
                "serial": rt.binding_key(),
                "model": rt.info.get("model") or "",
                "label": msdisplay.PANEL_LABELS.get(str(rt.info.get("model") or ""), rt.label),
                "panel": list(panel or []),
                "stream": list(rt.stream or ()),
                "page": rt.page_name,
            })
        return out

    def stop(self) -> None:
        self._watchdog_stop.set()
        with self._rt_lock:
            self._stopping = True
            for rt in self.runtimes:
                rt.stop()
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:  # noqa: BLE001
                pass
        for rt in self.runtimes:
            rt.join(timeout=3.0)
        self.sampler.stop()
        if isinstance(self.sampler, Sampler) and self.sampler.is_alive():
            self.sampler.join(timeout=3.0)


def build_engine(*, port: int = 8765, panel: tuple[int, int] | None = None,
                 rotate: int | None = None, fps: float | None = None,
                 color: int | None = None, brightness: int | None = None,
                 contrast: int | None = None, interval: float = 1.0,
                 heartbeat: float = 0.5, verbose: bool = True,
                 editor: bool = True) -> Engine:
    """发现屏幕、拉起推流线程与编辑器服务。屏幕一块都没有时不再报错退出：
    开机自启场景 USB 枚举可能比程序晚，Engine 的守护线程会在后台等屏出现。"""
    pages = PageStore()
    store = AssetStore()

    # libusb 在提权且存在 USB Code 43 幽灵节点时可能卡在系统枚举调用。
    # 放入 daemon 子线程并加硬超时：宁可先显示空屏控制台，也不能让 UI 永久停在启动页。
    log = logging.getLogger("screendash.engine")
    scan_error = ''
    try:
        devs = _discover(8.0, verbose)
    except (Exception, SystemExit) as exc:
        scan_error = str(exc) or type(exc).__name__
        log.warning("启动 USB discover 失败：%s", exc)
        devs = []
    if not devs:
        log.info("本次启动未发现屏幕（USB 枚举可能尚未完成），看门狗将持续扫描")
    else:
        log.info("启动发现 %d 块屏幕：%s", len(devs),
                 [f"{d.name} serial={d.usb_serial!r}" for d in devs])

    sampler = Sampler(interval=interval)
    sampler.start()
    runtimes: list[ScreenRuntime] = []
    panel_color = PanelColor(pages.path.parent)
    options = dict(panel_color=panel_color, panel=panel, rotate=rotate, fps=fps, color=color, brightness=brightness,
                   contrast=contrast, heartbeat=heartbeat)
    keys = set()
    for d in devs:
        key = _usb_key(d)
        if key in keys:
            continue
        keys.add(key)
        i = len(runtimes)
        rt = ScreenRuntime(
            sampler, pages, store=store, **options,
            match_serial=d.usb_serial, index=i,
            name=f"屏幕{i + 1}", device_key=key,
        )
        runtimes.append(rt)
    for rt in runtimes:
        rt.start()

    engine = Engine(sampler=sampler, pages=pages, store=store, runtimes=runtimes,
                    service=None, server=None, port=port, runtime_options=options,
                    scan_error=scan_error)
    if editor:
        service = EditorService(pages=pages, store=store,
                                panel_color=panel_color,
                                monitor_request=sampler.request,
                                data_provider=sampler.latest, status_provider=engine.status,
                                screens_provider=engine.screens, extra_provider=engine.extra_data)
        try:
            server, _ = start_editor(service, port=port, open_browser=False)
        except OSError as e:
            engine.stop()
            raise RuntimeError(f"编辑器端口 {port} 被占用：{e}") from e
        engine.service, engine.server = service, server
    return engine


def main(argv: list[str] | None = None) -> int:
    _setup_streams()
    ap = argparse.ArgumentParser(description="MS912x 双屏可视化控制（Myth.Cool 低占用替代实现）")
    ap.add_argument("--fps", type=float, default=None,
                    help="强制目标帧率（缺省用页面里配的值，页面默认 30）")
    ap.add_argument("--color", choices=["uyvy", "bgr888"], default=None,
                    help="强制像素格式（缺省用页面里配的值，页面默认 bgr888）")
    ap.add_argument("--brightness", type=int, default=None,
                    help="强制画面亮度百分比（40–200，缺省用页面设置）")
    ap.add_argument("--contrast", type=int, default=None,
                    help="强制画面对比度百分比（40–200，缺省用页面设置）")
    ap.add_argument("--panel", default=None, help="强制分辨率，如 480x480")
    ap.add_argument("--rotate", type=int, default=None, choices=[0, 90, 180, 270],
                    help="强制旋转角，缺省按型号自动选择")
    ap.add_argument("--seconds", type=float, default=0.0, help="运行秒数，0 表示一直运行")
    ap.add_argument("--interval", type=float, default=1.0, help="采样间隔秒数")
    ap.add_argument("--heartbeat", type=float, default=0.5,
                    help="画面静止时的保活间隔秒数（默认 0.5，设为 0 则每帧都推）")
    ap.add_argument("--diag", action="store_true", help="每 10 秒打印一次内存诊断")
    ap.add_argument("--editor", dest="editor", action="store_true", default=True,
                    help="启动可视化编辑器（默认开启）")
    ap.add_argument("--no-editor", dest="editor", action="store_false", help="不启动可视化编辑器")
    ap.add_argument("--port", type=int, default=8765, help="编辑器端口（默认 8765）")
    ap.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = ap.parse_args(argv)

    color = msdisplay.COLOR_UYVY if args.color == "uyvy" else (
        msdisplay.COLOR_BGR888 if args.color == "bgr888" else None)
    panel = parse_panel(args.panel)

    try:
        engine = build_engine(port=args.port, panel=panel, rotate=args.rotate,
                              fps=args.fps, color=color,
                              brightness=args.brightness, contrast=args.contrast,
                              interval=args.interval,
                              heartbeat=args.heartbeat, editor=args.editor)
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        return 2
    runtimes = engine.runtimes
    sampler = engine.sampler
    editor_server = engine.server
    if editor_server is not None:
        print(f"[editor] 可视化编辑器：http://127.0.0.1:{engine.port}/", file=sys.stderr)
        if not args.no_browser:
            import webbrowser
            webbrowser.open(f"http://127.0.0.1:{engine.port}/")

    stopping = threading.Event()

    def _on_signal(signum, frame):  # noqa: ANN001, ARG001
        stopping.set()

    signal.signal(signal.SIGINT, _on_signal)
    try:
        signal.signal(signal.SIGTERM, _on_signal)
    except (AttributeError, ValueError):
        pass

    t0 = time.perf_counter()
    next_diag = 0.0
    try:
        while not stopping.is_set():
            now = time.perf_counter()
            if args.seconds and now - t0 >= args.seconds:
                break
            if args.diag and now >= next_diag:
                _diag()
                next_diag = now + 10.0
            stopping.wait(0.5)
            if args.seconds:
                continue
    except KeyboardInterrupt:
        pass
    finally:
        engine.stop()
        total = sum(rt.frames for rt in runtimes)
        dt = max(1e-6, time.perf_counter() - t0)
        print(f"共推送 {total} 帧，平均 {total / dt:.1f} fps，错误 {sum(rt.errors for rt in runtimes)} 次")
        for rt in runtimes:
            if rt.last_error:
                print(f"  {rt.label}: {rt.last_error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
