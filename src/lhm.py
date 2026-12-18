"""CPU/GPU 传感器：优先 LibreHardwareMonitor(.NET Framework 4.7.2 版)。

net472 版的依赖程序集不带 binding redirect，这里用 AppDomain.AssemblyResolve
按同目录探测，绕开 pythonnet 的探测限制。
"""
from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

def _bundle_dir() -> Path:
    """源码运行取仓库根，PyInstaller 打包后取解包目录（sys._MEIPASS）。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


VENDOR = _bundle_dir() / "vendor" / "bin"


def _install_resolver() -> None:
    from System import AppDomain, Reflection

    def _resolve(sender, args):  # noqa: ANN001
        name = str(args.Name).split(",")[0]
        p = VENDOR / f"{name}.dll"
        if p.exists():
            return Reflection.Assembly.LoadFile(str(p))
        return None

    from System import ResolveEventHandler

    AppDomain.CurrentDomain.AssemblyResolve += ResolveEventHandler(_resolve)


def ensure_clr():
    """确保拿到的是真正的 clr 模块。

    PyInstaller 打包后，site-packages 里的 clr.py（它只是 `pythonnet.load()` 的垫片）
    会被放进 PYZ；运行时 `import clr` 先命中这个垫片，于是模块上只有 load() 的副作用、
    没有 AddReference/GetClrType 等成员，pywebview 的 winforms 后端就会炸。
    所以这里显式调用 pythonnet.load()，让 Python.Runtime 自己把真 clr 注册进
    sys.modules，再 import clr 就命中真模块了。
    """
    os.environ.setdefault("PYTHONNET_RUNTIME", "netfx")
    import pythonnet

    if not getattr(pythonnet, "_LOADED", False):
        try:
            pythonnet.load(os.environ.get("PYTHONNET_RUNTIME") or "netfx")
        except RuntimeError as exc:
            # 运行时已被别人（pywebview/winforms）先初始化过，复用即可
            if "already initialized" not in str(exc).lower():
                raise
    import clr  # type: ignore

    if not hasattr(clr, "AddReference"):
        # PyInstaller 冻结包的 site-packages/clr.py 会优先命中不完整垫片，
        # 即使 pythonnet.load 已成功注册真 clr 也可能遗留在 sys.modules。
        # 明确清除后重新导入，确保 pywebview 的 WinForms 后端拿到 AddReference。
        shim = sys.modules.get("clr")
        shim_path = str(getattr(shim, "__file__", "") or "").lower()
        if shim is not None and ("site-packages" in shim_path or getattr(shim, "__spec__", None)):
            sys.modules.pop("clr", None)
        import clr  # type: ignore  # noqa: F811

    if not hasattr(clr, "AddReference"):
        raise RuntimeError(f"pythonnet CLR 已初始化，但 clr 模块不完整：{getattr(clr, '__file__', '?')}")

    return clr


def load_lhm():
    clr = ensure_clr()

    dll = VENDOR / "LibreHardwareMonitorLib.dll"
    if not dll.exists():
        raise FileNotFoundError(dll)
    _install_resolver()
    clr.AddReference(str(dll))
    from LibreHardwareMonitor.Hardware import Computer  # type: ignore

    return Computer


if __name__ == "__main__":
    print("is_admin:", bool(ctypes.windll.shell32.IsUserAnAdmin()))
    Computer = load_lhm()
    c = Computer()
    c.IsCpuEnabled = True
    c.IsGpuEnabled = True
    c.IsMotherboardEnabled = True
    c.IsMemoryEnabled = True
    c.Open()
    try:
        for hw in c.Hardware:
            hw.Update()
            print(f"== {hw.HardwareType} | {hw.Name}")
            for s in hw.Sensors:
                print(f"   {str(s.SensorType):12} {str(s.Name):35} = {s.Value}")
            for sub in hw.SubHardware:
                sub.Update()
                print(f"  -- sub {sub.HardwareType} | {sub.Name}")
                for s in sub.Sensors:
                    print(f"     {str(s.SensorType):12} {str(s.Name):35} = {s.Value}")
    finally:
        c.Close()
