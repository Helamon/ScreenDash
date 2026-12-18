"""本地打包双屏视觉工作室。第三方二进制再分发前请阅读 docs/BINARY-DISTRIBUTION.md。

用法：
    python tools/build.py --desktop --name ScreenDashLocal  # 不覆盖登录自启入口
    python tools/build.py                 # 控制台版 dist/ScreenDashConsole.exe
    python tools\\build.py --onedir        # 目录版，启动更快，便于排错

产物在 dist\\，不嵌入驱动、系统字体或管理员清单。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from version import APP_NAME, APP_VERSION  # noqa: E402

APP = ROOT / "src" / "app.py"
APP_DESKTOP = ROOT / "src" / "desktop.py"
ICON = ROOT / "assets" / "icon" / "screendash.ico"
VENDOR = ROOT / "vendor" / "bin"


def _version_tuple() -> tuple[int, int, int, int]:
    parts = [int(x) for x in APP_VERSION.split(".") if x.isdigit()][:3]
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2], 0)


VERSION_TEXT = f'''VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={_version_tuple()},
    prodvers={_version_tuple()},
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        u'080404B0',
        [StringStruct(u'CompanyName', u'ScreenDash contributors'),
         StringStruct(u'FileDescription', u'ScreenDash · 双屏视觉创作与控制'),
         StringStruct(u'FileVersion', u'{APP_VERSION}.0'),
         StringStruct(u'InternalName', u'{APP_NAME}'),
         StringStruct(u'LegalCopyright', u'Copyright (c) 2026 the ScreenDash authors'),
         StringStruct(u'OriginalFilename', u'{APP_NAME}.exe'),
         StringStruct(u'ProductName', u'ScreenDash'),
         StringStruct(u'ProductVersion', u'{APP_VERSION}.0')])
    ]),
    VarFileInfo([VarStruct(u'Translation', [2052, 1200])])
  ]
)
'''


def write_version_file() -> Path:
    """生成 exe 的版本资源，右键"属性 -> 详细信息"里能看到名字和版本。"""
    d = ROOT / "build"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "version_info.txt"
    p.write_text(VERSION_TEXT, encoding="utf-8")
    return p

# 这些模块是"运行时才 import"的，PyInstaller 静态分析会漏，必须显式声明
HIDDEN = [
    "usb.backend.libusb0",   # pyusb 用 importlib 动态加载后端
    "usb.backend.libusb1",
    "usb.backend.openusb",
    "hidwin",                # msdisplay 的兄弟模块
    "lhm",                   # telemetry 在函数内部才 import
    "usbfix",                # app.Engine 里的 USB 幽灵设备自愈（函数内 import）
    "clr",                   # pythonnet（LibreHardwareMonitor 桥）
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "webview.util",
    "pystray._win32",
]

# 明显用不到的大件，排掉能小不少
EXCLUDE = [
    # clr.py 是 pythonnet 的垫片（只调用 load()），打包后被 import clr 抢先命中，
    # 结果模块上没有 AddReference，pywebview 的 winforms 后端直接崩。
    # 真正的 clr 由 pythonnet.load() 在运行时注册进 sys.modules，所以这里排除掉。
    "clr",
    "pytest", "pandas", "matplotlib", "scipy", "IPython", "notebook",
    "tkinter", "unittest", "pydoc_data", "test",
]


def build(windowed: bool, onedir: bool, desktop: bool = False, sensors: bool = False,
          name_override: str | None = None) -> int:
    if desktop:
        name = name_override or "ScreenDash"  # 可并行生成独立测试包
    elif windowed:
        name = "ScreenDashConsole"
    else:
        name = "ScreenDashConsole"
    target = ROOT / 'dist' / f'{name}.exe'
    if not onedir and target.is_file() and target.stat().st_nlink > 1:
        print(f'[build] {target} 是共享的程序入口，不能覆盖。请用 --name 指定独立产物名。')
        return 1
    version_file = write_version_file()
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onedir" if onedir else "--onefile",
        "--console" if not windowed else "--windowed",
        # 不强制 UAC 提权：桌面 UI、WebView2、USB 推流与用户交互统一在登录用户权限中运行；
        # 传感器权限不足时由 telemetry 优雅降级。--no-uac 参数保留仅为兼容旧构建脚本。
        "--name", name,
        "--icon", str(ICON),
        "--version-file", str(version_file),
        "--paths", str(ROOT / "src"),
        "--add-data", f"{ROOT / 'src' / 'web'};src/web",   # 可视化编辑器的前端资源
        # 目录版单独放 dist/onedir，避免和单文件版的中间文件（*.sys）抢位置
        "--distpath", str(ROOT / "dist" / "onedir" if onedir else ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    if sensors:
        from restore_sensors import LOCK, read_lock, restore
        packages = read_lock(LOCK)
        restore(VENDOR, packages, None, check=True)
        for package in packages:
            cmd += ['--add-data', f'{VENDOR / package.dll};vendor/bin']
    if desktop:
        # webview 自带的 WebView2Loader.dll 与 pystray 的平台插件都是运行时动态加载，
        # 静态分析会漏掉，用 collect-all 整包带进去。
        # pythonnet 的 Python.Runtime.dll / deps.json 在包内 runtime/ 下，只有
        # hook-clr 会收集；而 clr 被 EXCLUDE 掉后 hook 不再触发，所以这里手动整包收集。
        cmd += ["--collect-all", "webview", "--collect-all", "pystray",
                "--collect-all", "pythonnet"]
        # 新图标套装（ICO + 1024 PNG），运行时代码按 assets/icon/ 相对路径读取
        cmd += ["--add-data", f"{ROOT / 'assets' / 'icon'};assets/icon"]
    # Keep the installer and the gallery on the same catalogue.
    if desktop:
        from studio import COLLECTION
        for theme in COLLECTION:
            folder = {'tide': 'abyss', 'nocturne': 'nocturne'}.get(theme, 'collection')
            for slot in ('square', 'tall'):
                root = ROOT / 'src' / 'web' / folder
                for filename in (f'{theme}-{slot}.jpg', f'{slot}.json' if theme == 'nocturne' else f'{theme}-{slot}.mp4'):
                    if not (root / filename).is_file() or not (root / filename).stat().st_size:
                        raise FileNotFoundError(root / filename)
    try:
        import av  # noqa: F401
        cmd += ["--collect-all", "av"]
    except ImportError:
        if desktop:
            raise
        print("[build] 未安装 av，打包产物将不支持视频背景", file=sys.stderr)
    for h in HIDDEN:
        cmd += ["--hidden-import", h]
    for e in EXCLUDE:
        cmd += ["--exclude-module", e]
    cmd.append(str(APP_DESKTOP if desktop else APP))

    print("[build]", " ".join(cmd), flush=True)
    rc = subprocess.call(cmd, cwd=ROOT)
    if rc != 0:
        print("[build] 失败", rc, file=sys.stderr)
        return rc

    out_name = name
    base = ROOT / "dist" / "onedir" if onedir else ROOT / "dist"
    exe = base / (f"{out_name}.exe" if not onedir else f"{out_name}/{out_name}.exe")
    if not exe.exists():
        print("[build] 没找到产物", exe, file=sys.stderr)
        return 1

    # PyInstaller 在 --windowed 构建时会留下一个 <name>.sys 的中间引导文件，
    # 放在 dist 里容易被误点，清掉（有时刚构建完还占着句柄，忽略失败即可）。
    stray = base / f"{out_name}.sys"
    if stray.exists():
        try:
            stray.unlink()
        except OSError:
            print(f"[build] 提示：{stray.name} 暂时删不掉，稍后可手动删除（不影响运行）")

    print(f"[build] 完成：{exe}  {exe.stat().st_size / 1024 / 1024:.1f} MB")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--windowed", action="store_true", help="不显示控制台窗口")
    ap.add_argument("--onedir", action="store_true", help="输出目录而非单文件")
    ap.add_argument("--with-sensors", action="store_true", help="仅限本地：包含已校验的可选传感器依赖")
    ap.add_argument("--desktop", action="store_true",
                    help="打包桌面窗口版（入口 src/desktop.py，产品版）")
    ap.add_argument("--clean-only", action="store_true", help="清理构建产物，保留共享程序入口和驱动")
    ap.add_argument("--name", help="覆盖产物名（例如 ScreenDashTest，避免覆盖正在运行的正式包）")
    args = ap.parse_args()

    if args.clean_only:
        for p in (ROOT / 'build', ROOT / 'dist' / 'onedir'):
            if p.is_dir() and p.resolve() == p:
                shutil.rmtree(p)
        dist = ROOT / 'dist'
        if dist.resolve() == dist:
            for p in dist.glob('ScreenDash*.exe'):
                if p.is_file() and p.resolve() == p and p.stat().st_nlink == 1:
                    p.unlink()
        print('[build] 已清理构建产物，保留共享入口和驱动。')
        return 0
    # 桌面版必须是窗口程序，否则会多一个黑框；一律不带管理员清单，
    # 保证与登录用户同权限运行（WebView2/托盘/USB 独占都依赖这一点）。
    return build(args.windowed or args.desktop, args.onedir, args.desktop, sensors=args.with_sensors,
                 name_override=args.name)


if __name__ == "__main__":
    raise SystemExit(main())
