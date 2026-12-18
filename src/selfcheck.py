"""首次运行环境自检：USB 驱动、官方软件占用、管理员权限、屏幕连接。

设计原则：
- 每项真实系统访问都封装成「探测函数」，返回值固定为 ``(ok, detail)``；
- 测试通过参数注入探测函数，完全脱离真实硬件与真实进程；
- 任何探测失败（包括超时、文件缺失、导入失败）都降级为 ok=False + 中文说明，
  ``run_selfcheck()`` 永远不向外抛异常。
"""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

#: 探测函数签名：返回 (是否通过, 给人看的中文说明)
Probe = Callable[[], tuple[bool, str]]

#: MS912x 屏幕的 USB 设备实例标识
VID_PID = "VID_345F&PID_9132"
_VID_PID_LOWER = VID_PID.lower()

#: 所有子进程调用共用同一超时，不超过 5 秒
_SUBPROCESS_TIMEOUT = 5.0

#: 打包成 --windowed 后不要弹出黑色控制台窗口
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_CHECK_META: dict[str, str] = {
    "driver": "USB 驱动",
    "enum": "USB 枚举异常",
    "mythcool": "官方软件已退出",
    "admin": "管理员权限",
    "screens": "屏幕连接",
}

_CHECK_ORDER = ("driver", "enum", "mythcool", "admin", "screens")

_ACTIONS: dict[str, str] = {
    "driver": "检查设备管理器中的 MS USB Display；确认驱动缺失后使用设备厂商提供的签名驱动",
    "enum": "先在设备管理器确认异常设备；仅当确认为屏幕时，按厂商说明断电后重新插接 USB 线",
    "mythcool": "退出 Myth.Cool（包括托盘图标）后重试，本程序运行期间不要启动它",
    "admin": "装饰播放不需要提权。仅在需要 CPU 温度等受限数据时，才考虑以管理员身份运行",
    "screens": "检查屏幕 USB 线与供电，确认设备管理器中可见 MS912x 后重试",
}

# 当前厂商 INF 的 Windows x64 文件布局，不接受散放的 SYS 代替签名安装包。
DRIVER_FILES = ('msusbdisplay.inf', 'MSUSBDisplay.cat', 'amd64/libusb0.sys',
                'amd64/libusb0.dll', 'x86/libusb0_x86.dll')


def driver_package_status(root: Path) -> dict:
    """构建与桌面共用的离线结构检查；签名和文件摘要仍须由 Windows 验证。"""
    try:
        root = Path(root).resolve()
        missing = [name for name in DRIVER_FILES if not (root / name).is_file()
                   or not (root / name).resolve().is_relative_to(root) or not (root / name).stat().st_size]
        if missing:
            return {'available': False, 'missing': missing,
                    'error': '未附完整驱动包，请使用设备厂商提供的签名驱动。仍可离线创作。'}
        data = (root / DRIVER_FILES[0]).read_bytes()
        inf = data.decode('utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'latin-1')
        inf = re.sub(r';[^\r\n]*', '', inf).lower()
        if (_VID_PID_LOWER + '&mi_03' not in inf or not re.search(
                r'(?m)^\s*catalogfile\s*=\s*"?msusbdisplay\.cat"?\s*$', inf)):
            return {'available': False, 'missing': [], 'error': '驱动包与屏幕接口或签名目录不匹配'}
    except (OSError, UnicodeError) as exc:
        return {'available': False, 'missing': [], 'error': f'无法读取驱动包：{exc}'}
    return {'available': True, 'missing': []}


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------
def _decode_output(raw: bytes | str | None) -> str:
    """把子进程输出解码成 str；Windows 控制台通常是 mbcs/OEM 代码页。"""
    if isinstance(raw, str):
        return raw
    if not raw:
        return ""
    encodings = ("mbcs", "gbk", "utf-8") if os.name == "nt" else ("utf-8",)
    for enc in encodings:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _run_command(args: list[str]) -> subprocess.CompletedProcess:
    """运行外部命令，禁止弹窗，并强制 5 秒超时。"""
    return subprocess.run(
        args,
        capture_output=True,
        timeout=_SUBPROCESS_TIMEOUT,
        creationflags=_CREATE_NO_WINDOW,
        check=False,
    )


def _call_probe(probe: Probe) -> tuple[bool, str]:
    """执行探测函数并兜底：探测函数抛任何异常都不向外扩散。"""
    try:
        ok, detail = probe()
        return bool(ok), str(detail)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - 自检必须容错
        return False, f"检测异常：{type(exc).__name__}: {exc}"


def _run_check(check_id: str, probe: Probe) -> dict:
    ok, detail = _call_probe(probe)
    return {
        "id": check_id,
        "name": _CHECK_META[check_id],
        "ok": ok,
        "detail": detail,
        "action": "无需处理" if ok else _ACTIONS[check_id],
    }


# ---------------------------------------------------------------------------
# driver：libusb-win32 驱动是否就位
# ---------------------------------------------------------------------------
def _inspect_pnputil_output(text: str) -> tuple[bool, str]:
    """从 ``pnputil /enum-devices`` 输出里判断屏幕和 libusb-win32 驱动。"""
    lower = text.lower()
    if _VID_PID_LOWER not in lower:
        return False, "未发现 VID_345F&PID_9132 设备（屏幕未连接或未被系统识别）"

    # 按设备条目切块，避免把别的 USB 设备的驱动名当成屏幕的驱动。
    blocks = re.split(r"(?im)^\s*(?:设备实例 ID|实例 ID|(?:Device )?Instance ID)\s*[:：]", text)
    matching = [block for block in blocks if _VID_PID_LOWER in block.lower()]
    if not matching:
        matching = [text]

    # 官方 INF 会以 oemN.inf 发布，真正可靠的是 Service 行里的 libusb0；
    # 同时兼容直接显示 libusb-win32 / msusbdisplay.inf 的安装方式。
    markers = ("libusb0", "libusb-win32", "msusbdisplay")
    interfaces = [block.lower() for block in matching if _VID_PID_LOWER + '&mi_03' in block.lower()]
    if interfaces and all(any(marker in block for marker in markers) for block in interfaces):
        return True, f"已发现 {len(interfaces)} 个 MS9132 视频接口，libusb-win32 驱动已就位"
    if interfaces:
        return False, "已发现 MS9132 屏幕，但部分视频接口未确认绑定 libusb-win32"
    return False, "已发现 MS9132 屏幕，但驱动不是 libusb-win32（可能被系统默认驱动接管）"


def _default_driver_probe() -> tuple[bool, str]:
    # 不能只查 /class USB：MS9132 是复合设备，视频接口属于 MSDisplay 类，
    # 只有 /services 才会显示真正绑定的 Service: libusb0。
    try:
        proc = _run_command(
            ["pnputil", "/enum-devices", "/connected", "/services"]
        )
    except subprocess.TimeoutExpired:
        return False, f"读取 USB 设备列表超时（>{_SUBPROCESS_TIMEOUT:.0f}s）"
    except FileNotFoundError:
        return False, "找不到 pnputil，无法检查 USB 驱动"
    except OSError as exc:
        return False, f"无法运行 pnputil：{exc}"

    text = _decode_output(proc.stdout)
    if proc.returncode or not text.strip():
        stderr = _decode_output(proc.stderr).strip()
        return False, f"pnputil 未返回设备列表（退出码 {proc.returncode}）：{stderr[:120]}"
    return _inspect_pnputil_output(text)


def check_driver(probe: Probe | None = None) -> dict:
    result = _run_check('driver', probe or _default_driver_probe)
    if not result['ok'] and '未发现 VID_' in result['detail']:
        result['action'] = '无法判断驱动状态。请先确认屏幕供电和 USB 连接，再重新检查'
    return result


# ---------------------------------------------------------------------------
# mythcool：官方软件是否正在运行（会独占设备）
# ---------------------------------------------------------------------------
def _normalize_process_name(name: str) -> str:
    return name.lower().replace(".", "").replace(" ", "")


def _probe_mythcool_psutil() -> tuple[bool, str] | None:
    """用 psutil 查进程；psutil 不可用或扫描失败时返回 None 以便回退。"""
    try:
        import psutil
    except ImportError:
        return None
    try:
        for proc in psutil.process_iter(["name"]):
            try:
                name = proc.info.get("name") or ""
            except Exception:  # noqa: BLE001 - 单个进程读不到就跳过
                continue
            if "mythcool" in _normalize_process_name(name):
                return False, f"Myth.Cool 正在运行（PID {proc.pid}），会独占屏幕设备"
        return True, "未检测到 Myth.Cool 进程"
    except Exception:  # noqa: BLE001 - psutil 整体异常时回退 tasklist
        return None


def _inspect_tasklist_output(text: str) -> tuple[bool, str]:
    """从 tasklist 输出判断 MythCool 是否在跑；兼容中英文提示。"""
    for line in text.splitlines():
        if "mythcool" not in _normalize_process_name(line):
            continue
        pid = ""
        match = re.search(r'"([^"]+)"\s*,\s*"(\d+)"', line)
        if match and "mythcool" in _normalize_process_name(match.group(1)):
            pid = match.group(2)
        detail = "Myth.Cool 正在运行，会独占屏幕设备"
        if pid:
            detail = f"Myth.Cool 正在运行（PID {pid}），会独占屏幕设备"
        return False, detail
    return True, "未检测到 Myth.Cool 进程"


def _default_mythcool_probe() -> tuple[bool, str]:
    via_psutil = _probe_mythcool_psutil()
    if via_psutil is not None:
        return via_psutil

    try:
        proc = _run_command(
            ["tasklist", "/FI", "IMAGENAME eq MythCool.exe", "/FO", "CSV", "/NH"]
        )
    except subprocess.TimeoutExpired:
        return False, f"读取进程列表超时（>{_SUBPROCESS_TIMEOUT:.0f}s），无法确认 Myth.Cool 是否已退出"
    except FileNotFoundError:
        return False, "找不到 tasklist，无法确认 Myth.Cool 是否已退出"
    except OSError as exc:
        return False, f"无法运行 tasklist：{exc}"
    if proc.returncode or not _decode_output(proc.stdout).strip():
        return False, '无法确认 Myth.Cool 是否已退出，请检查系统托盘'
    return _inspect_tasklist_output(_decode_output(proc.stdout))


def check_mythcool(probe: Probe | None = None) -> dict:
    return _run_check("mythcool", probe or _default_mythcool_probe)


# ---------------------------------------------------------------------------
# admin：是否以管理员身份运行
# ---------------------------------------------------------------------------
def _default_admin_probe() -> tuple[bool, str]:
    if os.name != "nt":
        return False, "仅 Windows 支持管理员权限检测"
    try:
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001
        return False, f"管理员权限检测失败：{type(exc).__name__}: {exc}"
    if is_admin:
        return True, "当前以管理员身份运行，传感器支持情况仍取决于硬件"
    return False, "普通权限可正常创作和播放，部分温度数据可能不可用"


def check_admin(probe: Probe | None = None) -> dict:
    return _run_check("admin", probe or _default_admin_probe)


# ---------------------------------------------------------------------------
# screens：只枚举，不打开设备
# ---------------------------------------------------------------------------
def _describe_devices(devices: list) -> tuple[bool, str]:
    if not devices:
        return False, "未枚举到屏幕（检查 USB 连接、供电，以及设备管理器是否出现 MS912x）"
    return True, f"枚举到 {len(devices)} 块 MS912x 屏幕"


def _default_screens_probe() -> tuple[bool, str]:
    """优先用 app 的枚举函数；当前版本没有则回退 msdisplay.discover()。

    两者都只做枚举，不会调用 open()，因此不会干扰正在运行的程序。
    """
    app_error: BaseException | None = None
    try:
        import app  # noqa: F401 - 运行时才导入，避免模块加载时就拖起 UI 依赖
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        app = None  # type: ignore[assignment]
        app_error = exc

    if app is not None:
        for attr in ("find_devices", "list_devices", "enumerate_devices"):
            fn = getattr(app, attr, None)
            if not callable(fn):
                continue
            try:
                devices = list(fn())
            except (Exception, SystemExit) as exc:  # noqa: BLE001
                return False, f"调用 app.{attr}() 枚举屏幕失败：{type(exc).__name__}: {exc}"
            return _describe_devices(devices)

    try:
        import msdisplay

        devices = list(msdisplay.MSDisplay.discover(verbose=False))
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - 无 libusb 后端时 discover 会抛 SystemExit
        detail = f"枚举屏幕失败：{type(exc).__name__}: {exc}"
        if app_error is not None:
            detail += f"；导入 app 也失败：{type(app_error).__name__}: {app_error}"
        return False, detail
    return _describe_devices(devices)


def _default_enum_probe() -> tuple[bool, str]:
    """只检查能确定设备身份的接口，未知设备不能直接归咎于屏幕。"""
    if os.name != "nt":
        return True, ""
    script = r"""$ErrorActionPreference='Stop'; Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\VID_345F&PID_9132*' -and $_.Status -ne 'OK' } | ForEach-Object { $_.Status + '|' + $_.InstanceId }"""
    proc = _run_command(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
    if proc.returncode:
        return False, f'无法检查 USB 枚举状态（退出码 {proc.returncode}）'
    text = _decode_output(proc.stdout).strip()
    bad = [line.strip() for line in text.splitlines() if line.strip()]
    if not bad:
        return True, "未发现 Windows 标为异常的 MS9132 接口"
    detail = "；".join(bad[:3])
    return False, f"Windows 报告 {len(bad)} 个 MS9132 接口状态异常：{detail}"


def check_enum(probe: Probe | None = None) -> dict:
    return _run_check("enum", probe or _default_enum_probe)


def check_screens(probe: Probe | None = None) -> dict:
    return _run_check("screens", probe or _default_screens_probe)


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------
def run_selfcheck(
    *,
    driver_probe: Probe | None = None,
    enum_probe: Probe | None = None,
    mythcool_probe: Probe | None = None,
    admin_probe: Probe | None = None,
    screens_probe: Probe | None = None,
) -> dict:
    """执行五项自检并返回固定结构。

    参数均为可选的探测函数，测试时可整体替换，不接触真实硬件。
    返回：
        {"ok": bool, "checks": [{"id", "name", "ok", "detail", "action"}, ...]}
    """
    try:
        checks = [
            check_driver(driver_probe),
            check_enum(enum_probe),
            check_mythcool(mythcool_probe),
            check_admin(admin_probe),
            check_screens(screens_probe),
        ]
    except Exception as exc:  # noqa: BLE001 - 防御性兜底，理论上不会走到
        checks = [
            {
                "id": check_id,
                "name": _CHECK_META[check_id],
                "ok": False,
                "detail": f"自检异常中止：{type(exc).__name__}: {exc}",
                "action": _ACTIONS[check_id],
            }
            for check_id in _CHECK_ORDER
        ]
    return {"ok": all(check["ok"] for check in checks), "checks": checks}


if __name__ == "__main__":  # 便于手动运行：python src/selfcheck.py
    import json

    _result = run_selfcheck()
    print(json.dumps(_result, ensure_ascii=False, indent=2))
    sys.exit(0 if _result["ok"] else 1)
