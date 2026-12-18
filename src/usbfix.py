"""只读诊断 USB 描述符异常。VID_0000/PID_0005 不能证明设备归属，
即使曾接过屏幕，也绝不自动移除节点、重扫或重置共享 Hub。
"""
from __future__ import annotations

import re
import subprocess


def _pnputil(args: list[str], timeout: float = 3.0) -> tuple[int, str]:
    r = subprocess.run(['pnputil', *args], capture_output=True, text=True,
                       timeout=timeout, encoding='utf-8', errors='replace',
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return r.returncode, r.stdout or ''


def find_ghosts() -> list[str]:
    """只查在线 Code 43；只匹配完整实例 ID，不依赖本地化的标签名。"""
    try:
        rc, out = _pnputil(['/enum-devices', '/connected', '/problem', '43'])
    except (OSError, subprocess.SubprocessError):
        return []
    if rc != 0:
        return []
    matches = re.findall(r'(?<!\S)USB\\VID_0000&PID_0005\\[0-9A-F&]+(?=\s|$)', out, re.I)
    return list(dict.fromkeys(inst.upper() for inst in matches))


def display_port_error() -> bool:
    """异常节点与历史屏幕实例后缀相同，只能作为端口故障提示。"""
    try:
        import winreg
    except ImportError:
        return False
    for inst in find_ghosts():
        suffix = inst.rsplit('\\', 1)[-1]
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                'SYSTEM\\CurrentControlSet\\Enum\\USB\\VID_345F&PID_9132\\' + suffix):
                return True
        except OSError:
            continue
    return False
