"""桌面窗口版入口 —— 独立应用窗口，不再让你去浏览器里点点点。

结构：
  * 后台：采样线程 + 两块屏的推流线程 + 编辑器 HTTP 服务（复用 app.build_engine）
  * 前台：pywebview（Windows 上是 WebView2）承载编辑界面，带自己的标题栏、最小化、关闭
  * 外壳能力：系统托盘常驻、开机自启开关、原生文件选择对话框、日志/资源目录一键打开

窗口只是"外壳"，渲染与 USB 推送全在 Python 侧，关掉窗口推流照常跑。
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import io
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import webview  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import app as app_module  # noqa: E402
import autostart  # noqa: E402
from assets import AssetStore, VIDEO_EXTS, bundle_dir  # noqa: E402
from version import APP_NAME, APP_VERSION, TASKBAR_ID  # noqa: E402

APP_TITLE = "ScreenDash · 双屏控制台"
MUTEX_NAME = "Global\\ScreenDash.SingleInstance"
LOG_MAX_BYTES = 1_000_000

LOADING_PAGE = """﻿<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>ScreenDash</title><style>
:root { color-scheme: dark; }
body { margin:0; min-height:100vh; display:flex; flex-direction:column; align-items:center;
       justify-content:center; gap:22px; background:radial-gradient(1100px 700px at 50% 0%, #16233f 0%, #070a12 62%);
       font:15px/1.7 "Microsoft YaHei UI","PingFang SC",sans-serif; color:#dbe4f3; }
.logo { width:88px; height:88px; filter:drop-shadow(0 10px 26px #269cff33); }
.logo svg { width:100%; height:100%; display:block; }
@media (prefers-reduced-motion:no-preference) {
  .step.on .dot { animation:pulse 1.3s ease-in-out infinite alternate; }
  @keyframes pulse { to { opacity:.36; } }
}
h1 { margin:0; font-size:17px; font-weight:600; letter-spacing:.6px; }
.steps { display:flex; flex-direction:column; gap:9px; min-width:260px; }
.step { display:flex; align-items:center; gap:9px; color:#64748b; font-size:13px; transition:color .2s; }
.step .dot { width:7px; height:7px; border-radius:50%; background:#334155; }
.step.on { color:#e2e8f0; }
.step.on .dot { background:#38bdf8; box-shadow:0 0 9px rgba(56,189,248,.7); }
.step.done { color:#94a3b8; }
.step.done .dot { background:#22c55e; }
.card { max-width:640px; padding:30px 34px; border-radius:20px; background:rgba(17,22,34,.9);
        border:1px solid rgba(120,160,255,.18); box-shadow:0 24px 80px rgba(0,0,0,.55); }
.card h1 { font-size:20px; margin-bottom:12px; }
.card p { margin:6px 0; color:#9fb0cc; font-size:13.5px; white-space:pre-wrap; }
.tip { margin-top:14px; padding:12px 14px; border-radius:12px; background:rgba(250,204,21,.08);
       border:1px solid rgba(250,204,21,.25); color:#fde68a; font-size:12.5px; line-height:1.65; }
.actions { display:flex; gap:10px; margin-top:20px; flex-wrap:wrap; }
button { padding:10px 20px; border-radius:11px; border:0; cursor:pointer; font-size:13.5px; font-weight:700;
         background:linear-gradient(135deg,#38bdf8,#6366f1); color:#04121f; letter-spacing:.3px; }
button.ghost { background:transparent; border:1px solid rgba(148,163,184,.35); color:#cbd5e1; font-weight:500; }
button:disabled { opacity:.55; cursor:progress; }
</style></head><body>
<div id="booting" style="display:flex;flex-direction:column;align-items:center;gap:22px">
  <div class="logo" aria-hidden="true"><!--brand--></div>
  <h1>ScreenDash 正在启动</h1>
  <div class="steps">
    <div class="step on" id="s1"><i class="dot"></i><span>加载运行环境</span></div>
    <div class="step" id="s2"><i class="dot"></i><span>连接屏幕</span></div>
    <div class="step" id="s3"><i class="dot"></i><span>启动控制台</span></div>
  </div>
</div>
<div id="failed" hidden>
  <div class="card">
    <h1 id="errTitle">控制台未能启动</h1>
    <p id="errMsg"></p>
    <div class="tip" id="errTip">无需连接屏幕即可离线创作。请查看错误详情和日志，再重试启动。</div>
    <div class="actions">
      <button id="retry">重试启动</button>
      <button class="ghost" id="logBtn">打开日志</button>
      <button class="ghost" id="quitBtn">退出</button>
    </div>
  </div>
</div>
<script>
const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let done = false;

function showError(msg, title) {
  if (done) return;
  done = true;
  $('booting').style.display = 'none';
  $('failed').hidden = false;
  if (title) $('errTitle').textContent = title;
  $('errMsg').textContent = msg || '未知错误';
}

async function loop() {
  const t0 = Date.now();
  let api = null;
  for (let i = 0; i < 40 && !api; i++) {
    api = window.pywebview && window.pywebview.api;
    if (!api) await sleep(150);
  }
  if (!api) { showError('窗口的原生接口没有注入成功，请重启程序。', '初始化失败'); return; }
  while (!done) {
    let st = null;
    try { st = await api.boot_state(); } catch (e) { st = null; }
    if (st) {
      if (st.error) { showError(st.error); return; }
      if (st.url) {
        $('s3').className = 'step done';
        // 原生端先导航；只有加载页仍在时才补一次，不排队反复刷新。
        setTimeout(() => { if (!done) location.replace(st.url); }, 2500);
        return;
      }
      if (st.stage === 'screen') { $('s1').className = 'step done'; $('s2').className = 'step on'; }
      else if (st.stage === 'server') { $('s2').className = 'step done'; $('s3').className = 'step on'; }
    }
    if (Date.now() - t0 > 30000) {
      showError('启动超过 30 秒仍未完成。请打开日志查看详情，或重试启动。',
                '启动超时');
      return;
    }
    await sleep(350);
  }
}

function wire() {
  if (wire.done) return;
  wire.done = true;
  $('retry').addEventListener('click', async () => {
    $('retry').disabled = true;
    $('retry').textContent = '正在重连…';
    try {
      const result = await window.pywebview.api.restart_engine();
      if (result?.ok && result.url) { location.replace(result.url); return; }
      $('errMsg').textContent = result?.error || '重试失败';
    } catch (e) { $('errMsg').textContent = String(e); }
    $('retry').disabled = false;
    $('retry').textContent = '重试启动';
  });
  $('logBtn').addEventListener('click', () => { try { window.pywebview.api.open_log(); } catch (e) {} });
  $('quitBtn').addEventListener('click', () => { try { window.pywebview.api.quit(); } catch (e) {} });
  loop();
}
window.addEventListener('pywebviewready', wire);
setTimeout(wire, 1500);
</script>
</body></html>"""

# The local server isn't up yet. Use the same bundled vector as the gallery.
try:
    _mark = (bundle_dir() / 'src' / 'web' / 'screendash.svg').read_text(encoding='utf-8')
    LOADING_PAGE = LOADING_PAGE.replace('<!--brand-->', _mark)
except OSError:
    logging.getLogger(__name__).debug('启动图标不可用', exc_info=True)

ERROR_PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>ScreenDash</title><style>
:root { color-scheme: dark; }
body { margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center;
       background:radial-gradient(1200px 800px at 50% -10%, #16203a 0%, #070a12 60%);
       font:15px/1.7 "Microsoft YaHei UI","PingFang SC",sans-serif; color:#dbe4f3; }
.card { max-width:620px; padding:34px 38px; border-radius:20px; background:rgba(17,22,34,.86);
        border:1px solid rgba(120,160,255,.18); box-shadow:0 24px 80px rgba(0,0,0,.55); }
h1 { margin:0 0 14px; font-size:21px; letter-spacing:.4px; }
p { margin:8px 0; color:#9fb0cc; }
code { background:#0d1220; padding:2px 6px; border-radius:6px; color:#7dd3fc; }
.tip { margin-top:16px; padding:14px 16px; border-radius:12px; background:rgba(250,204,21,.08);
       border:1px solid rgba(250,204,21,.25); color:#fde68a; font-size:13.5px; }
button { margin-top:22px; padding:11px 22px; border-radius:11px; border:0; cursor:pointer;
         background:linear-gradient(135deg,#38bdf8,#6366f1); color:#04121f; font-weight:700;
         font-size:14px; letter-spacing:.5px; }
button:disabled { opacity:.55; cursor:progress; }
</style></head><body><div class="card">
<h1>屏幕没有连上</h1>
<p id="msg"></p>
<div class="tip">常见原因：Myth.Cool 还开着（USB 设备同一时间只允许一个程序占用）；
libusb-win32 驱动被卸载；屏幕 USB 线被拔掉。</div>
<button id="retry">重新连接屏幕</button>
</div><script>
document.getElementById('msg').textContent = __MESSAGE__;
const btn = document.getElementById('retry');
btn.addEventListener('click', async () => {
  btn.disabled = true; btn.textContent = '正在重连…';
  try { await window.pywebview.api.restart_engine(); } catch (e) {}
  setTimeout(() => window.location && window.location.reload(), 2500);
});
</script></body></html>"""


# --------------------------------------------------------------------------- 基础设施
def log_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base / "app.log"


def setup_logging() -> None:
    from logging.handlers import RotatingFileHandler

    handler = RotatingFileHandler(log_path(), maxBytes=LOG_MAX_BYTES, backupCount=2,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:
        root.addHandler(logging.StreamHandler(sys.stderr))


def hide_console() -> None:
    """源码方式用 python.exe 启动时也把黑框藏起来（打包版本来就无控制台）。"""
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:  # noqa: BLE001
        pass


def _create_mutex() -> tuple[int | None, int]:
    # ctypes 独立保存 last_error，避免首次解析其他 DLL 符号污染错误码。
    create = ctypes.WinDLL('kernel32', use_last_error=True).CreateMutexW
    create.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    create.restype = ctypes.c_void_p
    ctypes.set_last_error(0)
    handle = create(None, False, MUTEX_NAME)
    return handle, ctypes.get_last_error()


def acquire_single_instance(*, wait_for_exit: bool = False) -> bool:
    """命名互斥量：重复启动时唤醒现有窗口，避免创建第二个进程抢 USB。

    Global 命名互斥量可能因管理员实例的 ACL 导致普通进程无法打开。
    CreateMutexW 在这种情况下返回 NULL、GetLastError=5；这必须视作
    "已有更高权限实例"，而不是允许第二实例继续运行。
    """
    ERROR_ACCESS_DENIED = 5
    ERROR_ALREADY_EXISTS = 183
    try:
        deadline = time.monotonic() + 20 if wait_for_exit else 0
        while True:
            handle, error = _create_mutex()
            if not handle or error != ERROR_ALREADY_EXISTS:
                break  # 成功句柄由进程持有，退出时由系统关闭。
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))
            if time.monotonic() >= deadline:
                break
            time.sleep(0.2)
        if error == ERROR_ACCESS_DENIED:
            logging.warning("无法打开单实例互斥量（管理员实例可能正在运行），拒绝启动第二实例 (Win32 error=%d)" % error)
            activated = _notify_existing_instance()
            if not activated:
                try:
                    ctypes.windll.user32.MessageBoxW(
                        None,
                        "ScreenDash 已在管理员权限下运行，但 Windows 阻止了普通权限程序唤醒它。\n\n"
                        "请从右下角系统托盘图标打开主窗口；不要重复启动。",
                        APP_TITLE,
                        0x40,  # MB_ICONINFORMATION
                    )
                except Exception:  # noqa: BLE001
                    pass
            return False
        if not handle:
            logging.error('无法建立单实例互斥量，拒绝重复运行：Win32 error=%d', error)
            return False
        already = error == ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001
        logging.exception('检查单实例失败')
        return False
    if not already:
        return True

    _notify_existing_instance()
    return False


def _notify_existing_instance() -> bool:
    """提示并尽量恢复已运行实例；返回是否成功把窗口拉到前台。

    即使跨权限无法激活（管理员实例对普通进程的窗口操作会被 UIPI 拦下），
    也绝不启动第二实例——两个实例抢 USB / WebView2 目录正是黑屏的根源。
    """
    activated = False
    # 已有实例时通过 Win32 直接恢复其窗口，避免用户点击快捷方式后只静默退出。
    # 使用 ctypes 枚举 HWND，避免依赖额外打包的 pywin32 模块。
    hwnd = 0
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, APP_TITLE)
        if not hwnd:
            current_pid = os.getpid()
            target_pids = {p.pid for p in __import__('psutil').process_iter(['pid', 'name'])
                           if p.info.get('name', '').lower() == 'screendash.exe'
                           and p.pid != current_pid}
            enum_proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def _activate_window(candidate, _):
                nonlocal hwnd
                owner_pid = ctypes.c_ulong()
                user32.GetWindowThreadProcessId(candidate, ctypes.byref(owner_pid))
                if owner_pid.value in target_pids and user32.IsWindowVisible(candidate):
                    hwnd = candidate
                    return False
                return True
            callback = enum_proc_type(_activate_window)
            user32.EnumWindows(callback, 0)
        if hwnd:
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            foreground = user32.SetForegroundWindow(hwnd)
            activated = bool(foreground or user32.IsWindowVisible(hwnd))
            logging.info("重复启动请求 hwnd=%s，窗口可见或已激活=%s", hwnd, activated)
        else:
            logging.warning("检测到运行实例但找不到主窗口句柄")
    except Exception:
        logging.warning("尝试恢复现有窗口失败", exc_info=True)
    return activated


def app_icon_path() -> str:
    """打包后图标随资源一同解压；源码运行时就在仓库 assets/ 下。

    优先用流光图标套装（assets/icon/screendash.ico），
    兼容旧路径 assets/app.ico。
    """
    new = bundle_dir() / "assets" / "icon" / "screendash.ico"
    if new.is_file():
        return str(new)
    return str(bundle_dir() / "assets" / "app.ico")


def tray_icon_image(size: int = 64) -> Image.Image:
    """托盘/窗口统一用新图标（assets/icon/screendash-1024.png），读不到再退回自绘圆环。"""
    for candidate in (
        bundle_dir() / 'assets' / 'icon' / f'screendash-{size}.png',
        bundle_dir() / "assets" / "icon" / "screendash-1024.png",
        bundle_dir() / "assets" / "app.png",
    ):
        try:
            im = Image.open(candidate).convert("RGBA")
            return im.resize((size, size), Image.LANCZOS)
        except (OSError, ValueError):
            continue
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((2, 2, size - 3, size - 3), radius=14, fill=(11, 16, 30, 255))
    d.ellipse((10, 10, size - 11, size - 11), outline=(56, 189, 248, 255), width=5)
    d.arc((10, 10, size - 11, size - 11), start=-90, end=40, fill=(167, 243, 208, 255), width=5)
    return im


def set_taskbar_identity() -> bool:
    """Set the process identity before WinForms or the tray creates an HWND."""
    try:
        assign = ctypes.WinDLL('shell32').SetCurrentProcessExplicitAppUserModelID
        assign.argtypes = [ctypes.c_wchar_p]
        assign.restype = ctypes.c_long
        hr = assign(TASKBAR_ID)
        if hr == 0:
            return True
        logging.warning('任务栏身份设置失败：%#x', hr & 0xffffffff)
    except (AttributeError, OSError):
        logging.warning('任务栏身份不可用', exc_info=True)
    return False


def _start_webview(**options):
    # WinForms sets Form.Icon in its constructor. A shown-event override is
    # too late for the shell's first taskbar association and runs off-thread.
    path = app_icon_path()
    webview.start(gui='edgechromium', icon=path if os.path.isfile(path) else None, **options)


# --------------------------------------------------------------------------- 桥接 API
class Api:
    """只放要暴露给网页的方法，真实状态藏在下划线属性里。

    pywebview 对 js_api 对象做 dir() 反射：每个公开属性都要检查，遇到非 callable 的对象
    还会**递归进去**。所以这里绝不能直接挂 Window/Engine/AssetStore 这类大对象 ——
    递归遍历 WebView2 窗口对象会让函数表生成失败，前端拿到的 window.pywebview.api
    就成了空对象（表现为 "api.app_info is not a function"）。
    """

    def __init__(self, bridge: "Bridge"):
        self._b = bridge

    def pick_image(self) -> dict:
        return self._b.pick_image()

    def save_backup(self) -> dict:
        return self._b.save_backup()

    def save_theme(self, theme_id: str) -> dict:
        return self._b.save_theme(theme_id)

    def open_assets(self) -> dict:
        return self._b.open_assets()

    def open_config(self) -> dict:
        return self._b.open_config()

    def driver_status(self) -> dict:
        return self._b.driver_status()

    def install_driver(self) -> dict:
        return self._b.install_driver()

    def open_log(self) -> dict:
        return self._b.open_log()

    def open_pages_file(self) -> dict:
        return self._b.open_pages_file()

    def autostart_get(self) -> dict:
        return self._b.autostart_get()

    def autostart_set(self, enabled: bool = False, minimized: bool = False) -> dict:
        return self._b.autostart_set(enabled, minimized)

    def instance_diagnostics(self) -> dict:
        return self._b.instance_diagnostics()

    def migrate_autostart(self) -> dict:
        return self._b.migrate_autostart()

    def engine_status(self) -> dict:
        return self._b.engine_status()

    def restart_engine(self) -> dict:
        return self._b.restart_engine()

    def connect_screen(self, index: int = 0) -> dict:
        return self._b.connect_screen(index)

    def show_window(self) -> dict:
        return self._b.show_window()

    def restart_as_admin(self) -> dict:
        return self._b.restart_as_admin()

    def app_info(self) -> dict:
        return self._b.app_info()

    def selfcheck(self) -> dict:
        return self._b.selfcheck()

    def hide_window(self) -> dict:
        return self._b.hide_window()

    def toggle_maximize(self) -> dict:
        return self._b.toggle_maximize()

    def quit(self) -> dict:
        return self._b.quit()

    def boot_state(self) -> dict:
        return self._b.boot_state()


class Bridge:
    """暴露给网页（window.pywebview.api.*）的原生能力。返回值必须能 JSON 序列化。"""

    def __init__(self) -> None:
        self.window: webview.Window | None = None
        self.engine: app_module.Engine | None = None
        self.store = AssetStore()
        self.lock = threading.Lock()
        self._manual_scan = threading.Lock()
        self._autostart_lock = threading.Lock()
        self._starting = False
        self.engine_options = {"port": 8765, "verbose": False}
        self.tray_ready = threading.Event()
        self.autostart_checked = False
        self._tray = None
        self.closing = False
        # 启动阶段：加载页（LOADING_PAGE）靠这三个字段决定显示什么
        self.boot_stage = "env"
        self.boot_error = ""
        self.boot_url = ""

    # -- 启动状态 -------------------------------------------------------------
    def boot_state(self) -> dict:
        """加载页轮询这个接口：拿不到 url 就一直显示进度，拿得到就跳编辑器。"""
        return {"stage": self.boot_stage, "error": self.boot_error, "url": self.boot_url}

    # -- 文件 -----------------------------------------------------------------
    def save_backup(self) -> dict:
        return self._save_zip('备份', 'ScreenDash', lambda service: service.export_config())

    def save_theme(self, theme_id: str) -> dict:
        if not isinstance(theme_id, str) or not theme_id.strip():
            return {'error': '请选择要分享的主题'}
        return self._save_zip('主题包', 'ScreenDash-Theme', lambda service: service.export_theme(theme_id))

    def _save_zip(self, label: str, prefix: str, export) -> dict:
        """桌面版不依赖 WebView2 的下载权限，只写入用户在系统对话框确认的 ZIP。"""
        engine = self.engine
        if self.window is None or engine is None or engine.service is None:
            return {'error': '作品库尚未就绪'}
        temp = None
        try:
            picked = self.window.create_file_dialog(
                webview.FileDialog.SAVE, save_filename=time.strftime(f'{prefix}-%Y%m%d-%H%M%S.zip'),
                file_types=(f'ScreenDash {label} (*.zip)',))
            if not picked:
                return {'cancelled': True}
            path = Path(picked if isinstance(picked, str) else picked[0])
            if path.suffix.lower() != '.zip':
                return {'error': f'请用 .zip 扩展名保存{label}'}
            data = export(engine.service)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                temp = Path(f.name)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            temp.replace(path)
            return {'ok': True, 'name': path.name}
        except Exception as exc:
            logging.exception('导出%s失败', label)
            return {'error': str(exc) or f'导出{label}失败'}
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    logging.warning('无法清理临时 ZIP', exc_info=True)

    def pick_image(self) -> dict:
        if self.window is None:
            return {"error": "窗口尚未就绪"}
        pictures = Path.home() / "Pictures"
        start = str(pictures) if pictures.is_dir() else ""
        try:
            picked = self.window.create_file_dialog(
                webview.OPEN_DIALOG, directory=start, allow_multiple=False,
                file_types=("图片或视频 (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.mp4;*.webm;*.mov;*.m4v;*.mkv)",
                            "图片文件 (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp)",
                            "视频文件 (*.mp4;*.webm;*.mov;*.m4v;*.mkv)",
                            "所有文件 (*.*)"))
        except Exception as exc:  # noqa: BLE001
            logging.warning("原生文件对话框失败，退回网页上传：%s", exc)
            return {}
        if not picked:
            return {}
        src = Path(picked[0])
        is_video = src.suffix.lower() in VIDEO_EXTS
        try:
            limit = 64 * 1024 * 1024
            with src.open('rb') as source:
                data = source.read(limit + 1)
            if not data:
                return {"error": "文件是空的"}
            if len(data) > limit:
                return {"error": "文件超过 64 MB，请先压缩"}
            from editor_server import validate_upload
            validate_upload(data, src.name)
            # 视频与网页上传共用同一解码校验和清理逻辑。
            rel = self.store.save_upload(data, src.name)
        except Exception as exc:  # noqa: BLE001
            logging.warning("导入文件失败 %s: %s", src, exc)
            return {"error": f"{type(exc).__name__}: {exc}"}
        logging.info("导入素材 %s → %s", src, rel)
        kind = 'video' if is_video else 'gif' if src.suffix.lower() == '.gif' else 'image'
        return {"path": rel, "name": src.name, 'type': kind}

    def open_assets(self) -> dict:
        try:
            os.startfile(str(self.store.root))  # type: ignore[attr-defined]
            return {"ok": True}
        except OSError as exc:
            return {"error": str(exc)}

    def open_log(self) -> dict:
        try:
            os.startfile(str(log_path()))  # type: ignore[attr-defined]
            return {"ok": True}
        except OSError as exc:
            return {"error": str(exc)}

    def _pages_path(self) -> Path:
        engine = self.engine
        return engine.pages.path if engine is not None else app_module.PageStore.default_path()

    def open_config(self) -> dict:
        try:
            os.startfile(str(self._pages_path().parent))
            return {'ok': True}
        except OSError as exc:
            return {'ok': False, 'error': str(exc)}

    def open_pages_file(self) -> dict:
        try:
            os.startfile(str(self._pages_path()))  # type: ignore[attr-defined]
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}

    # -- 系统设置 -------------------------------------------------------------
    def autostart_get(self) -> dict:
        return autostart.detail()

    def autostart_set(self, enabled: bool = False, minimized: bool = False) -> dict:
        with self._autostart_lock:
            changed = False
            try:
                if enabled:
                    changed = autostart.enable(minimized)
                else:
                    autostart.disable()
                    changed = True
            except OSError:
                logging.exception('写入登录启动设置失败')
            detail = autostart.detail()
            self.autostart_checked = detail['enabled']
            ok = changed and detail['enabled'] == enabled and (
                not enabled or bool(detail['command']) and detail['minimized'] == minimized)
            detail['ok'] = ok
            if not ok:
                detail['error'] = '无法确认登录启动设置，请检查任务计划程序和当前用户权限'
            logging.info('登录启动设置：%s，确认=%s', detail['note'], ok)
        if self.tray_ready.is_set():
            self._tray.update_menu()
        return detail

    def instance_diagnostics(self) -> dict:
        """报告提权/单实例相关的只读信息，供设置面板诊断。"""
        return {
            "admin": autostart.is_admin(),
            "taskRunLevel": autostart.task_run_level(),
            "taskCommand": autostart.task_command(),
        }

    def migrate_autostart(self) -> dict:
        """把历史最高权限自启任务迁移到普通权限，并返回核验结果。"""
        changed = autostart.migrate_task_to_limited()
        return {
            "changed": changed,
            "taskRunLevel": autostart.task_run_level(),
            "taskCommand": autostart.task_command(),
            "admin": autostart.is_admin(),
        }

    # -- 运行状态 -------------------------------------------------------------
    def engine_status(self) -> dict:
        engine = self.engine
        if engine is None:
            return {"ok": False, "error": "推流未启动"}
        try:
            info = engine.status()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}
        info["ok"] = True
        info["port"] = engine.port
        return info

    def connect_screen(self, index: int = 0) -> dict:
        """手动触发屏幕 USB 重新扫描；成功接入后由看门狗启动推流。"""
        if index < 0:
            return {"ok": False, "error": "屏幕序号不能为负数"}
        engine = self.engine
        if engine is None:
            return {"ok": False, "error": "控制引擎尚未启动"}
        pending = {'ok': False, 'pending': True, 'added': 0, 'screens': len(engine.runtimes),
                   'message': 'USB 扫描仍在后台执行，稍后查看屏幕状态'}
        if not self._manual_scan.acquire(blocking=False):
            return pending
        result = {'ok': True, 'added': 0}
        def _scan() -> None:
            try:
                seen = {engine._rt_key(rt) for rt in engine.runtimes}
                scan = engine._scan_and_attach(seen.copy())
                if engine is not self.engine:
                    raise RuntimeError('控制引擎已更换，请重新扫描')
                if scan is not None and not scan['ok']:
                    result.update(scan)
                    return
                result["added"] = len({engine._rt_key(rt) for rt in engine.runtimes} - seen)
                result["status"] = engine.status()
                result['screens'] = result['discovered'] = scan['discovered'] if scan else len(engine.runtimes)
                screens = result['status']['screens']
                connected = [s for s in screens if s.get('connected')] if isinstance(screens, list) else []
                result['connected'] = len(connected)
                result['delivered'] = sum(bool(s.get('delivered') and s['delivered'][0]) for s in connected)
                if result["screens"] < 2:
                    from usbfix import display_port_error
                    if display_port_error():
                        result['message'] = '曾接过屏幕的端口报告 Code 43，不能确定设备归属。请先在设备管理器核实。'
                logging.info("手动扫描屏幕：新增 %d，当前 %d", result["added"], result["screens"])
            except (Exception, SystemExit) as exc:
                result["ok"] = False
                result["error"] = str(exc) or type(exc).__name__
                logging.warning("手动扫描屏幕失败：%s", exc, exc_info=True)
            finally:
                self._manual_scan.release()
        worker = threading.Thread(target=_scan, daemon=True, name="manual-screen-scan")
        try:
            worker.start()
        except RuntimeError as exc:
            self._manual_scan.release()
            return {'ok': False, 'error': str(exc)}
        worker.join(timeout=12.0)
        if worker.is_alive():
            return pending
        return result

    def show_window(self) -> dict:
        """从托盘/重复启动请求中恢复主窗口。"""
        try:
            if self.window is None:
                return {"ok": False, "error": "窗口尚未就绪"}
            self.window.show()
            self.window.restore()
            logging.info("收到显示窗口请求")
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            logging.warning("恢复主窗口失败：%s", exc)
            return {"ok": False, "error": str(exc)}

    def restart_engine(self, *, initial: bool = False) -> dict:
        """首次启动与重连共用一个入口；不持有状态锁等待硬件或窗口。"""
        with self.lock:
            if self.closing:
                return {"ok": False, "error": "正在退出"}
            if self._starting or (initial and self.engine is not None):
                return {"ok": False, "error": "引擎正在启动，请稍后再试"}
            self._starting = True
            old, self.engine = self.engine, None
            self.boot_error = ""
            self.boot_url = ""
            self.boot_stage = "screen"
        try:
            if old is not None:
                old.stop()
                time.sleep(0.8)  # 让 libusb 把设备句柄放干净
            if self.closing:
                return {"ok": False, "error": "正在退出"}
            engine = app_module.build_engine(**self.engine_options)
            url = f"http://127.0.0.1:{engine.port}/"
            with self.lock:
                cancelled = self.closing
                if not cancelled:
                    self.engine = engine
                    self.boot_stage = "server"
                    self.boot_url = url
            if cancelled:
                engine.stop()
                return {"ok": False, "error": "正在退出"}
            logging.info("推流已启动 %s，屏幕数 %d", url, len(engine.runtimes))
            return {"ok": True, "screens": len(engine.runtimes), "url": url}
        except Exception as exc:
            logging.exception("启动推流失败")
            self.boot_error = str(exc) or type(exc).__name__
            return {"ok": False, "error": self.boot_error}
        finally:
            with self.lock:
                self._starting = False

    def app_info(self) -> dict:
        return {"app": APP_NAME, "version": APP_VERSION, "frozen": bool(getattr(sys, "frozen", False)),
                "log": str(log_path()), "assets": str(self.store.root),
                "pages": str(self._pages_path())}

    def selfcheck(self) -> dict:
        """首次运行环境自检：驱动 / 官方软件占用 / 管理员权限 / 屏幕连接。

        延迟导入，让编辑器即使在自检模块异常时也能打开。
        """
        try:
            import selfcheck as selfcheck_module

            def screens():
                status = self.engine_status()
                if not status['ok']:
                    return False, status['error']
                scan = status.get('scan', {})
                if scan.get('error'):
                    return False, '上次 USB 扫描失败：' + scan['error']
                count = sum(bool(s['connected']) for s in status['screens'])
                return bool(count), f'当前连接 {count} 块屏幕' if count else '暂未连接屏幕，仍可离线创作'

            result = selfcheck_module.run_selfcheck(screens_probe=screens)
            checks = result['checks']
            for check in checks:
                check['optional'] = check['id'] == 'admin'
                if check['optional']:
                    check['name'] = '受限传感器权限'
                elif check['id'] == 'enum':
                    check['name'] = '屏幕 USB 接口状态'
            # 桌面 API 的 ok 表示探测完整返回，ready 只看必要项目。
            ids = {check['id'] for check in checks}
            result['ok'] = not result.get('error') and ids == {'driver', 'enum', 'mythcool', 'admin', 'screens'}
            result['ready'] = result['ok'] and all(check['ok'] or check['optional'] for check in checks)
            return result
        except Exception as exc:  # noqa: BLE001
            logging.warning("环境自检执行失败：%s", exc)
            return {"ok": False, 'ready': False, "checks": [], "error": f"{type(exc).__name__}: {exc}"}

    # -- 窗口 -----------------------------------------------------------------
    def tray_available(self) -> bool:
        if not self.tray_ready.is_set() or self._tray is None:
            return False
        try:
            # pystray 的 visible 不检查 Shell_NotifyIcon 返回值。用相同 HWND/ID
            # 发一次不改变任何字段的 NIM_MODIFY，避免 Explorer 未就绪时误藏窗口。
            from pystray._util import win32
            data = win32.NOTIFYICONDATAW(cbSize=ctypes.sizeof(win32.NOTIFYICONDATAW),
                                         hWnd=self._tray._hwnd, hID=id(self._tray), uFlags=0)
            return bool(win32.Shell_NotifyIcon(win32.NIM_MODIFY, data))
        except Exception:
            logging.warning('托盘验证失败', exc_info=True)
            return False

    def hide_window(self) -> dict:
        if not self.tray_available():
            return {"ok": False, "error": "托盘不可用"}
        try:
            if self.window is not None:
                self.window.hide()
                if not self.tray_ready.is_set() and not self.closing:
                    self.show_window()
                    return {"ok": False, "error": "托盘已退出"}
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}

    def toggle_maximize(self) -> dict:
        try:
            if self.window is not None:
                if self.window.state == "maximized":
                    self.window.restore()
                else:
                    self.window.maximize()
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}

    def quit(self) -> dict:
        self.shutdown()
        return {"ok": True}

    def request_safe_exit(self) -> None:
        """托盘及本目录停止请求：编辑器状态不明时不替用户丢稿。"""
        if self.closing:
            return
        try:
            clean = self.window.evaluate_js(
                "document.documentElement.dataset.editorReady === '1' && "
                "document.documentElement.dataset.unsaved === '0' && "
                "!document.activeElement?.matches('input,textarea,[contenteditable=true]') && "
                "!document.querySelector('dialog[open]')")
        except Exception:
            clean = False
        if clean is True:
            self.shutdown()
        else:
            logging.info('无法确认编辑器已保存，保留窗口')
            self.show_window()

    def restart_as_admin(self) -> dict:
        """普通权限启动时要求用户确认 UAC，以兼容需要管理员权限的硬件操作。"""
        if autostart.is_admin():
            return {"ok": True, "already": True}
        try:
            if getattr(sys, "frozen", False):
                exe, params = sys.executable, "--show --wait-for-exit"
            else:
                exe = sys.executable
                params = f'"{Path(__file__).resolve()}" --show --wait-for-exit'
            rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
            if rc <= 32:
                return {'ok': False, "error": "已取消或无法启动管理员实例，已保留当前窗口"}
        except Exception as exc:  # noqa: BLE001
            return {'ok': False, "error": str(exc)}
        threading.Timer(0.8, self.shutdown).start()
        return {"ok": True}

    @staticmethod
    def _driver_root() -> Path:
        base = Path(bundle_dir())
        return base / 'drivers' if getattr(sys, 'frozen', False) else base / 'dist' / 'drivers'

    def driver_status(self) -> dict:
        from selfcheck import driver_package_status
        return driver_package_status(self._driver_root())

    def install_driver(self) -> dict:
        """仅向 Windows 请求安装随包驱动；不把 UAC 放行当作驱动已生效。"""
        status = self.driver_status()
        if not status['available']:
            return {'ok': False, **status}
        try:
            root = self._driver_root()
            tool = Path(os.environ['SystemRoot']) / 'System32' / 'pnputil.exe'
            args = subprocess.list2cmdline(['/add-driver', str(root / 'msusbdisplay.inf'), '/install'])
            rc = ctypes.windll.shell32.ShellExecuteW(None, 'runas', str(tool), args, str(tool.parent), 1)
            if rc <= 32:
                return {'ok': False, 'error': f'已取消或无法启动驱动安装（代码 {rc}）'}
            return {'ok': True, 'pending': True, 'message': '已请求 Windows 安装，完成后请重新扫描并自检。'}
        except Exception as exc:  # noqa: BLE001
            return {'ok': False, 'error': str(exc)}

    # -- 生命周期 -------------------------------------------------------------
    def shutdown(self, *, destroy: bool = True) -> None:
        with self.lock:
            if self.closing:
                return
            self.closing = True
            engine, self.engine = self.engine, None
        logging.info("退出中…")
        try:
            if engine is not None:
                engine.stop()
        except Exception:  # noqa: BLE001
            logging.exception("停止推流时出错")
        try:
            if self._tray is not None:
                self._tray.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            if destroy and self.window is not None:
                self.window.destroy()
        except Exception:  # noqa: BLE001
            pass


def _stop_event_name(root: Path) -> str:
    folder = str(root.absolute()).rstrip('\\').upper().encode('utf-8')
    return 'Local\\ScreenDash.Stop.' + hashlib.sha256(folder).hexdigest()


def _watch_stop_request(bridge: Bridge) -> None:
    """stop.bat 与当前桌面实例仅共享本会话、本安装目录的自动重置事件。"""
    root = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent.parent
    kernel = ctypes.windll.kernel32
    kernel.CreateEventW.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.CreateEventW(None, False, False, _stop_event_name(root)))
    if not handle:
        logging.warning('无法创建本目录停止事件；仍可从界面退出')
        return
    try:
        while not bridge.closing:
            rc = kernel.WaitForSingleObject(handle, 1000)
            if rc == 0:
                bridge.request_safe_exit()
            elif rc != 258:  # WAIT_TIMEOUT
                break
    finally:
        kernel.CloseHandle(handle)


# --------------------------------------------------------------------------- 托盘
def build_tray(bridge: Bridge):
    try:
        import pystray
        return _start_tray(bridge, pystray)
    except Exception as exc:  # noqa: BLE001
        logging.warning("托盘不可用：%s", exc)
        return None


def _start_tray(bridge: Bridge, pystray):
    def show(_icon=None, _item=None):
        bridge.show_window()

    def quit_app(_icon=None, _item=None):
        threading.Thread(target=bridge.request_safe_exit, daemon=True, name='tray-exit').start()

    def toggle_autostart(_icon=None, _item=None):
        threading.Thread(target=lambda: bridge.autostart_set(not autostart.is_enabled()),
                         daemon=True, name='tray-autostart').start()

    menu = pystray.Menu(
        pystray.MenuItem("打开控制台", show, default=True),
        pystray.MenuItem("登录后自动启动", toggle_autostart,
                         checked=lambda _item: bridge.autostart_checked),
        pystray.MenuItem("重新连接屏幕", lambda: threading.Thread(
            target=bridge.restart_engine, daemon=True, name='tray-restart').start()),
        pystray.MenuItem("打开配置目录", lambda: bridge.open_config()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", quit_app),
    )
    icon = pystray.Icon(APP_NAME, tray_icon_image(), APP_TITLE, menu)
    bridge._tray = icon
    threading.Thread(target=_run_tray, args=(bridge, icon), daemon=True, name="tray").start()
    return icon


def _run_tray(bridge: Bridge, icon) -> None:
    stopped = threading.Event()

    def refresh():
        bridge.autostart_checked = autostart.is_enabled()
        if not stopped.is_set() and not bridge.closing:
            icon.update_menu()

    def setup(active):
        try:
            if bridge.closing or stopped.is_set():
                active.stop()
                return
            active.visible = True
            bridge.tray_ready.set()
            if stopped.is_set() or bridge.closing:
                bridge.tray_ready.clear()
                active.stop()
                return
            threading.Thread(target=refresh, daemon=True, name='tray-state').start()
        except Exception:
            bridge.tray_ready.clear()
            logging.exception('托盘初始化失败')
            active.stop()

    try:
        icon.run(setup=setup)
    except Exception:
        logging.exception('托盘运行异常')
    finally:
        stopped.set()
        was_ready = bridge.tray_ready.is_set()
        bridge.tray_ready.clear()
        if was_ready and not bridge.closing:
            bridge.show_window()


# --------------------------------------------------------------------------- 入口
def error_html(message: str) -> str:
    import json as _json
    return ERROR_PAGE.replace("__MESSAGE__", _json.dumps(message, ensure_ascii=False))


def do_uninstall(confirm: bool) -> int:
    """卸载：清开机自启（计划任务 + Run 键）与 %LOCALAPPDATA%/ScreenDash。

    默认只预演并打印清单，加 --yes 才真正删除 —— 避免双击时手滑清掉配置。
    不删 exe 本身，也不碰官方 Myth.Cool 装的驱动（那是共用组件）。
    """
    target = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
    try:
        enabled = autostart.is_enabled()
    except Exception:  # noqa: BLE001
        enabled = False
    print(f"[预演] 开机自启：{'已开启，将被移除' if enabled else '未开启，无需处理'}")
    print(f"[预演] 数据目录：{target} {'（存在，将被整个删除）' if target.exists() else '（不存在）'}")
    print("[预演] 不删除 exe 本身；不碰官方 Myth.Cool 的驱动。")
    if not confirm:
        print("未做任何修改。确认清理请追加 --yes：ScreenDash.exe --uninstall --yes")
        return 0
    try:
        autostart.disable()
    except Exception as exc:  # noqa: BLE001
        print(f"移除开机自启失败：{exc}")
    if target.exists():
        import shutil

        shutil.rmtree(target, ignore_errors=True)
    print("已清理。屏幕驱动仍在，需要时重新运行 exe 即可重建配置。")
    return 0


def _log_viewport(window) -> None:
    """把窗口视口与关键控件位置写进日志——布局问题时这是第一手资料。"""
    try:
        data = window.evaluate_js(
            "JSON.stringify({w:innerWidth,h:innerHeight,dpr:devicePixelRatio,"
            "href:location.href,title:document.title,"
            "topbarH:Math.round((document.querySelector('.topbar')||{getBoundingClientRect:()=>({height:0})}).getBoundingClientRect().height),"
            "settingsRight:Math.round((document.querySelector('#btn-settings')||{getBoundingClientRect:()=>({right:0})}).getBoundingClientRect().right)})"
        )
        logging.info("窗口视口：%s", data)
    except Exception:  # noqa: BLE001
        logging.debug("视口探测失败", exc_info=True)


def _editor_ready(window, url: str) -> bool:
    """首页会隐藏画布，设备按钮也可能在对话框内；以初始化信号为准。"""
    import json
    try:
        return bool(window.evaluate_js(
            'location.href === ' + json.dumps(url) + ' && '
            "document.documentElement.dataset.editorReady === '1' && "
            "!document.querySelector('#fatal-overlay:not(.hidden)')"))
    except Exception:
        return False


def _check_ui() -> int:
    """独立窗口验收：临时页面与独立缓存，不加载 USB、托盘、自启或原生写操作。"""
    import tempfile
    from editor_server import EditorService, start_editor
    from assets import AssetStore
    from schema import Page
    from lhm import ensure_clr
    ensure_clr()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root = Path(folder)
        service = EditorService(pages=app_module.PageStore(root / 'pages.json'),
                                store=AssetStore(root / 'assets'), screens_provider=lambda: [])
        try:
            for key, pair in service.bootstrap()['themes'].items():
                for raw in pair.values():
                    page = Page.from_dict(raw)
                    service.check_media([page])
                    image = Image.open(io.BytesIO(service.preview(page, motion=True)))
                    if image.size != (page.width, page.height) or image.convert('L').getextrema()[1] < 60:
                        raise ValueError(f'{key} 尺寸或亮度异常')
                logging.info('双屏素材校验通过：%s', key)
        finally:
            service.store.close()
        service.pages.replace_all([Page('ui-check', '界面自检 · 空白页')])
        server, _ = start_editor(service, port=0, open_browser=False)
        url = f'http://127.0.0.1:{server.server_port}/'
        passed = threading.Event()
        try:
            win = webview.create_window('ScreenDash · 界面自检', html=LOADING_PAGE,
                                        width=1500, height=980, hidden=False)
            def verify():
                try:
                    win.load_url(url)
                    for phase in ('首次打开', '隐藏后恢复'):
                        for _ in range(60):
                            if _editor_ready(win, url):
                                logging.info('界面自检 %s：控制台就绪', phase)
                                break
                            time.sleep(0.25)
                        else:
                            logging.warning('界面自检 %s 超时', phase)
                            return
                        if phase == '首次打开':
                            # 真正经过打包前端、请求头校验、临时配置落盘和发布链路。
                            win.evaluate_js("document.querySelector('[data-act=open-editor]').click()")
                            win.evaluate_js("document.querySelector('#widget-library [data-type=text]').click()")
                            if not win.evaluate_js("document.documentElement.dataset.unsaved === '1'"):
                                logging.warning('自检添加文字组件失败')
                                return
                            for button, draft in [('btn-save', True), ('btn-push', False)]:
                                rev = service.pages.revision
                                win.evaluate_js(f"document.getElementById('{button}').click()")
                                for _ in range(50):
                                    pending = 'ui-check' in service.pages.export()['draftIds']
                                    if pending == draft and win.evaluate_js("!document.getElementById('btn-save').disabled"):
                                        break
                                    time.sleep(0.1)
                                else:
                                    logging.warning('自检 %s 未完成', button)
                                    return
                                saved = service.pages.get('ui-check')
                                live, current_rev = service.pages.pick_with_revision('model:VMAXB01', 0, (480, 480))
                                if (current_rev != rev + int(not draft) or live.id != 'ui-check'
                                        or [w.type for w in saved.widgets] != ['text']
                                        or live.widgets != ([] if draft else saved.widgets)):
                                    logging.warning('自检 %s 发布版本异常', button)
                                    return
                                logging.info('自检 %s：草稿组件 %d，播放组件 %d，版本 %d', button,
                                             len(saved.widgets), len(live.widgets), current_rev)
                            win.hide()
                            time.sleep(0.5)
                            win.show()
                            win.restore()
                            time.sleep(0.5)
                    passed.set()
                    _log_viewport(win)
                except Exception:
                    logging.exception('隔离客户端验收异常')
                finally:
                    win.destroy()
            _start_webview(func=verify, storage_path=str(root / 'view'))
        finally:
            server.shutdown()
            server.server_close()
            service.store.close()
        logging.info('独立客户端界面自检：%s', passed.is_set())
        return 0 if passed.is_set() else 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="ScreenDash 桌面窗口版")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--minimized", action="store_true", help="启动后收进托盘")
    ap.add_argument("--show", action="store_true", help="启动时显示主窗口")
    ap.add_argument("--wait-for-exit", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument('--check-ui', action='store_true', help='隔离检查客户端渲染后退出，不连接 USB')
    ap.add_argument("--no-tray", action="store_true", help="不建托盘图标")
    ap.add_argument("--show-console", action="store_true", help="保留控制台窗口（调试用）")
    ap.add_argument("--fps", type=float, default=None)
    ap.add_argument("--panel", default=None)
    ap.add_argument("--rotate", type=int, default=None, choices=[0, 90, 180, 270])
    ap.add_argument("--color", choices=["uyvy", "bgr888"], default=None)
    ap.add_argument("--brightness", type=int, default=None, help="画面亮度 40-200（%%）")
    ap.add_argument("--contrast", type=int, default=None, help="画面对比 40-200（%%）")
    ap.add_argument("--uninstall", action="store_true", help="清理开机自启与数据目录（预演，不动手）")
    ap.add_argument("--yes", action="store_true", help="配合 --uninstall 真正执行清理")
    args = ap.parse_args(argv)
    if args.show or args.no_tray:
        args.minimized = False

    if args.check_ui:
        # Self-check must not rotate the log of an installed instance.
        logging.basicConfig(level=logging.INFO)
        set_taskbar_identity()
        return _check_ui()
    setup_logging()
    if not args.show_console:
        hide_console()

    if args.uninstall:
        return do_uninstall(confirm=args.yes)
    set_taskbar_identity()
    # 仅显式设置时修改计划任务，登录和重复启动不查询、不迁移。
    if not acquire_single_instance(wait_for_exit=args.wait_for_exit):
        logging.info("已有一个 ScreenDash 在运行，本次启动退出")
        return 0

    bridge = Bridge()
    color = None
    if args.color == "uyvy":
        color = app_module.msdisplay.COLOR_UYVY
    elif args.color == "bgr888":
        color = app_module.msdisplay.COLOR_BGR888

    bridge.engine_options.update(port=args.port, panel=app_module.parse_panel(args.panel),
                                 rotate=args.rotate, fps=args.fps, color=color,
                                 brightness=args.brightness, contrast=args.contrast)

    # webview 的 WinForms 后端在 start() 内需要 clr。PyInstaller 包内已排除 clr 垫片，
    # 所以需要先用 pythonnet.load() 注册真正的 clr，否则 WebView 初始化会报 No module named clr。
    # 注：实测此步不阻塞；真正可能挂住的是 build_engine 里的 libusb 枚举，
    # 那部分已挪进 worker 线程并由 app 层超时兜底。
    try:
        from lhm import ensure_clr
        ensure_clr()
    except Exception:  # noqa: BLE001
        logging.warning("CLR 预加载失败（温度可能显示 --，界面仍可启动）：%s",
                        traceback.format_exc(limit=3))
    # minimized 自启先以可见窗口初始化 WebView2，避免 hidden window 下
    # Chromium 合成器拿到 0×0 viewport 后永久保留黑屏；窗口稳定后再收进托盘。
    window = webview.create_window(
        APP_TITLE,
        url=None,
        html=LOADING_PAGE,
        js_api=Api(bridge),
        width=1500, height=980, min_size=(1080, 700),
        background_color="#070A12",
        hidden=False,
        text_select=True,
        confirm_close=False,
    )
    bridge.window = window
    if window is None:
        logging.error("窗口创建失败")
        bridge.shutdown()
        return 1

    def boot_engine() -> None:
        """在 GUI 起来之后再连屏幕/起服务，窗口先给用户看到。"""
        threading.Thread(target=_watch_stop_request, args=(bridge,), daemon=True,
                         name='stop-request').start()
        # webview.start(func=...) 已在后台线程运行。
        result = bridge.restart_engine(initial=True)
        if result['ok'] and not bridge.closing:
            try:
                window.load_url(result['url'])
            except Exception:
                logging.exception('原生导航失败，等待启动页回退导航')
            timer = threading.Timer(4.0, lambda: _log_viewport(window))
            timer.daemon = True
            timer.start()

    if not args.no_tray:
        bridge._tray = build_tray(bridge)

    def on_closing() -> bool:
        # 有托盘时按 X 收进托盘（推流继续跑）；没有托盘就直接退出
        if bridge.closing or not bridge.tray_available():
            # 原生关闭事件已负责销毁窗口，避免递归触发 closing。
            bridge.shutdown(destroy=False)
            return True
        bridge.hide_window()
        return False

    try:
        window.events.closing += on_closing
    except Exception:  # noqa: BLE001
        logging.warning("关闭事件挂载失败，按 X 将直接退出")

    try:
        if args.minimized and bridge._tray is not None:
            def hide_after_boot():
                for _ in range(60):
                    if bridge.closing or bridge.boot_error:
                        return
                    if bridge.tray_ready.is_set() and bridge.boot_url and _editor_ready(window, bridge.boot_url):
                        if bridge.hide_window().get('ok'):
                            logging.info("自启编辑器已渲染，窗口已收进托盘")
                        else:
                            logging.warning("自启窗口收进托盘失败")
                        return
                    time.sleep(0.5)
                logging.warning('自启界面未就绪，保留窗口供诊断')
            threading.Thread(target=hide_after_boot, daemon=True, name="startup-hide").start()
    except Exception:  # noqa: BLE001
        logging.debug("启动后收起窗口失败", exc_info=True)

    logging.info("窗口已创建，后台开始连接屏幕")
    # 启动参数在设置窗口句柄前解析完毕；到这里可写清实际模式，便于排查黑屏和自启行为。
    logging.info("WebView 初始化：minimized=%s, hidden=%s", args.minimized, False)
    # 排障用：设置 SCREENDASH_DEVTOOLS=1 后窗口带右键「检查」并开放 CDP（127.0.0.1:9222），
    # 白屏/脚本报错时可以直接看控制台。默认关闭。
    devtools = str(os.environ.get("SCREENDASH_DEVTOOLS") or "").strip().lower() in {"1", "true", "yes", "on"}
    if devtools:
        logging.info("已开启开发者工具（CDP 127.0.0.1:9222）")
    # WebView2 的用户数据目录必须每个实例独占：两个进程共用同一目录时，
    # 浏览器进程会拒绝/挂起，窗口表现为永久黑屏（实测复现）。
    # 用可执行文件名区分目录，测试版/正式版互不干扰。
    exe_tag = (Path(sys.executable).stem if getattr(sys, "frozen", False) else "dev")
    webview_data_dir = str(Path(os.environ.get("LOCALAPPDATA") or Path.home())
                           / APP_NAME / "webview" / exe_tag)
    Path(webview_data_dir).mkdir(parents=True, exist_ok=True)
    logging.info("WebView 用户数据目录：%s", webview_data_dir)
    try:
        _start_webview(debug=devtools, private_mode=False,
                       func=lambda: threading.Thread(target=boot_engine, daemon=True,
                                                     name='engine-boot').start(),
                       storage_path=webview_data_dir)
    except Exception:  # noqa: BLE001
        logging.exception("WebView 启动失败")
        bridge.shutdown()
        return 1
    bridge.shutdown()
    logging.info("已退出")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        raise SystemExit(1)
