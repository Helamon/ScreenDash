"""开机自启 —— 计划任务优先，注册表 Run 键兜底。

桌面程序以普通权限启动，保证 WebView2、托盘和用户交互都在登录用户会话中；
硬件监控能力按权限降级（CPU 温度可能显示 --）。不使用最高权限计划任务，
避免与普通权限手动启动争抢 USB 设备、WebView2 用户目录和单实例互斥量。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "ScreenDash"
TASK_NAME = "ScreenDash"
MODE_TASK = "task"
MODE_RUN = "run"


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def _pythonw(python: str) -> str:
    """把 python.exe 换成同目录的 pythonw.exe，运行时不出黑框。"""
    p = Path(python)
    candidate = p.with_name("pythonw.exe")
    return str(candidate if candidate.exists() else p)


def launch_command(minimized: bool = False) -> str:
    """自启要执行的命令行（不含外层引号处理）。"""
    suffix = ' --minimized' if minimized else ''
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"{suffix}'
    entry = Path(__file__).resolve().parent / "desktop.py"
    return f'"{_pythonw(sys.executable)}" "{entry}"{suffix}'


def launch_task() -> bool:
    """立即按计划任务定义启动一份（当前任务级别决定进程权限）。"""
    if not task_exists():
        return False
    rc, _ = _run(["schtasks", "/Run", "/TN", TASK_NAME])
    return rc == 0


# --------------------------------------------------------------------------- 计划任务
def _run(args: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, encoding="gbk",
                              errors="replace", timeout=20,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


def task_exists() -> bool:
    rc, _ = _run(["schtasks", "/Query", "/TN", TASK_NAME])
    return rc == 0


def task_command() -> str | None:
    """从 schtasks 的表格输出里取出任务命令行（XML 更稳，但表格足够）。"""
    rc, out = _run(["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST", "/V"])
    if rc != 0:
        return None
    for line in out.splitlines():
        if "要运行的任务" in line or "Task To Run" in line:
            _, _, value = line.partition(":")
            return value.strip() or None
    return None


def _enable_task(minimized: bool = False) -> bool:
    # 仅在用户显式开启时注册；仅当前交互用户登录触发，取消默认 72 小时上限。
    frozen = getattr(sys, 'frozen', False)
    executable = sys.executable if frozen else _pythonw(sys.executable)
    arguments = '' if frozen else f'"{Path(__file__).resolve().with_name("desktop.py")}"'
    if minimized:
        arguments = (arguments + ' --minimized').strip()
    def literal(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"
    script = (
        "$ErrorActionPreference='Stop'; $s=New-Object -ComObject Schedule.Service; $s.Connect(); "
        "$d=$s.NewTask(0); $user=[Security.Principal.WindowsIdentity]::GetCurrent().Name; "
        "$d.Principal.UserId=$user; $d.Principal.LogonType=3; $d.Principal.RunLevel=0; "
        "$trigger=$d.Triggers.Create(9); $trigger.UserId=$user; "
        "$d.Settings.ExecutionTimeLimit='PT0S'; $d.Settings.DisallowStartIfOnBatteries=$false; "
        "$d.Settings.StopIfGoingOnBatteries=$false; "
        f"$a=$d.Actions.Create(0); $a.Path={literal(executable)}; $a.Arguments={literal(arguments)}; "
        f"$s.GetFolder('\\').RegisterTaskDefinition('{TASK_NAME}',$d,6,$user,$null,3,$null) | Out-Null"
    )
    rc, out = _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script])
    if rc != 0:
        print(f"[autostart] 建计划任务失败：{out.strip()}", file=sys.stderr)
    return rc == 0


def _disable_task() -> bool:
    if task_exists():
        rc, _ = _run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
        return rc == 0
    return True


def task_run_level() -> str | None:
    """读取计划任务的权限级别；任务不存在/查询失败返回 None。"""
    if not task_exists():
        return None
    rc, out = _run(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"])
    if rc != 0:
        return None
    if "HighestAvailable" in out:
        return "highest"
    if "LeastPrivilege" in out or "LIMITED" in out.upper():
        return "limited"
    return "unknown"


def migrate_task_to_limited(dry_run: bool = False) -> bool:
    """把旧版「最高权限」计划任务迁移为普通权限。

    历史版本为读 CPU 温度把任务建成 /RL HIGHEST，导致每次登录都拉起一个
    管理员实例；用户再双击图标时是普通权限，被单实例互斥量的 ACL 拦在
    门外，第二实例照旧启动、抢 USB/WebView2 目录（白屏）。
    本函数不要求以管理员运行：修改自己的登录任务通常允许；失败时返回 False，
    由设置面板在提权实例里重试。

    dry_run=True 只查询不修改。
    """
    if task_run_level() != "highest":
        return False
    if dry_run:
        return True
    # schtasks /Create /F 在任务以最高权限运行时即使原属当前用户，也常被拒绝访问。
    # 用 Task Scheduler COM 更新 Principal.RunLevel，可在拥有任务的交互用户下完成。
    script = (
        "$s=New-Object -ComObject Schedule.Service; $s.Connect(); "
        f"$t=$s.GetFolder('\\').GetTask('{TASK_NAME}'); "
        "$d=$t.Definition; $d.Principal.RunLevel=0; "
        f"$s.GetFolder('\\').RegisterTaskDefinition('{TASK_NAME}',$d,"
        "6,$null,$null,3,$null) | Out-Null"
    )
    rc, out = _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script])
    if rc != 0:
        print(f"[autostart] 计划任务迁移失败：{out.strip()}", file=sys.stderr)
        return False
    # 不启动新实例，修改仅对后续登录生效。
    print("[autostart] 计划任务权限已降为普通用户")
    return task_run_level() == "limited"


# --------------------------------------------------------------------------- 注册表 Run
def _run_value() -> str | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return str(value)
    except (FileNotFoundError, OSError):
        return None


def _enable_run(minimized: bool = False) -> bool:
    import winreg

    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command(minimized))
        return True
    except OSError as exc:
        print(f"[autostart] 写 Run 键失败：{exc}", file=sys.stderr)
        return False


def _disable_run() -> None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except (FileNotFoundError, OSError):
        pass


# --------------------------------------------------------------------------- 对外
def mode() -> str | None:
    """返回当前生效的自启方式：'task' / 'run' / None。"""
    if task_exists():
        return MODE_TASK
    if _run_value() is not None:
        return MODE_RUN
    return None


def is_enabled() -> bool:
    return mode() is not None


def current() -> str | None:
    m = mode()
    if m == MODE_TASK:
        return task_command() or launch_command()
    if m == MODE_RUN:
        return _run_value()
    return None


def detail() -> dict:
    m = mode()
    command = task_command() if m == MODE_TASK else _run_value() if m == MODE_RUN else None
    minimized = '--minimized' in (command or '').split()
    level = task_run_level() if m == MODE_TASK else None
    note = '未开启。默认在登录后以普通权限显示窗口'
    if m:
        source = '计划任务' if m == MODE_TASK else '当前用户 Run 键'
        privilege = ('旧版最高权限' if level == 'highest' else '权限未知'
                     if m == MODE_TASK and level != 'limited' else '普通权限')
        behavior = '启动命令未知' if not command else '就绪后收进托盘' if minimized else '显示窗口'
        note = f'{source} · {privilege} · 登录后{behavior}'
    return {
        "enabled": m is not None,
        "mode": m,
        "command": command,
        "minimized": minimized,
        "suggested": launch_command(minimized),
        "admin": is_admin(),
        "note": note,
    }


def enable(minimized: bool = False) -> bool:
    """开启自启：管理员时创建普通权限计划任务；普通用户时写当前用户 Run 键。"""
    # 清理另一种机制，避免任务与 Run 键双启动，导致抢占 USB。
    if is_admin():
        if _enable_task(minimized):
            _disable_run()
            return _run_value() is None
        return False if task_exists() else _enable_run(minimized)
    if not _disable_task():
        return False
    return _enable_run(minimized)


def disable() -> None:
    _disable_task()
    _disable_run()


def set_enabled(enabled: bool) -> bool:
    """开/关自启，返回操作后的真实状态（不信自己的返回值，读回来为准）。"""
    try:
        if enabled:
            enable()
        else:
            disable()
    except OSError as exc:
        print(f"[autostart] 设置失败：{exc}", file=sys.stderr)
    return is_enabled()


__all__ = ["VALUE_NAME", "TASK_NAME", "MODE_TASK", "MODE_RUN", "is_admin", "launch_command",
           "mode", "current", "detail", "is_enabled", "enable", "disable", "set_enabled",
           "task_exists"]
