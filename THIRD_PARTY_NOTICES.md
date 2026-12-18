# 第三方软件与来源 / Third-party software and sources

**ScreenDash 2.2.0 · Windows x64** — [MIT](LICENSE) 适用于 ScreenDash 自有代码，不改变依赖或素材的许可。公开仓库和下载包包含源码、13 套双屏成片及本机安装、启动脚本，不附 Python 运行时、第三方依赖包、DLL、驱动、字体文件或打包 EXE。安装时另行获取软件。成片来源与使用条件见[作品说明](docs/ARTWORK.md)。

The [MIT license](LICENSE) covers ScreenDash's own code, not third-party software or artwork. The repository and public download include source, 13 finished dual-screen themes and local setup/launch scripts. They ship no interpreter, dependency packages, DLLs, drivers, font files or frozen EXE. Software is obtained separately. See [artwork credits and terms](docs/ARTWORK.md).

## 运行依赖 / Runtime dependencies

下表列出 [Windows 依赖清单](requirements.txt)中的直接和间接依赖。链接指向对应版本的 PyPI 下载页；许可列仅指包本身，**不涵盖全部内嵌库**。

These are the direct and transitive [Windows dependencies](requirements.txt). Links point to versioned PyPI downloads. The license column describes each project, **not every component inside its wheel**.

| 用途 / Use | 包与下载 / Package and download | 主许可 / Project license |
| --- | --- | --- |
| USB 通信 / USB access | [pyusb 1.3.1](https://pypi.org/project/pyusb/1.3.1/) | BSD-3-Clause |
| 图像 / Imaging | [Pillow 12.3.0](https://pypi.org/project/pillow/12.3.0/) | MIT-CMU |
| 数值运算 / Array operations | [NumPy 2.3.5](https://pypi.org/project/numpy/2.3.5/) | BSD-3-Clause |
| 系统指标 / System metrics | [psutil 7.2.2](https://pypi.org/project/psutil/7.2.2/) | BSD-3-Clause |
| 视频 / Video | [av (PyAV) 19.0.2](https://pypi.org/project/av/19.0.2/) | BSD-3-Clause **仅绑定层 / bindings only** |
| 桌面窗口 / Desktop window | [pywebview 6.2.1](https://pypi.org/project/pywebview/6.2.1/) | BSD-3-Clause |
| 窗口支持 / Webview helpers | [bottle 0.13.5](https://pypi.org/project/bottle/0.13.5/), [proxy_tools 0.1.0](https://pypi.org/project/proxy_tools/0.1.0/) | MIT |
| 类型支持 / Typing | [typing_extensions 4.16.0](https://pypi.org/project/typing_extensions/4.16.0/) | PSF-2.0 |
| 系统托盘 / System tray | [pystray 0.19.5](https://pypi.org/project/pystray/0.19.5/) | LGPL-3.0-or-later |
| 兼容层 / Compatibility | [six 1.17.0](https://pypi.org/project/six/1.17.0/) | MIT |
| .NET 桥接 / CLR bridge | [pythonnet 3.2.1](https://pypi.org/project/pythonnet/3.2.1/), [clr_loader 0.3.1](https://pypi.org/project/clr_loader/0.3.1/) | MIT |
| 原生接口 / Native interface | [cffi 2.1.1](https://pypi.org/project/cffi/2.1.1/) | MIT-0 |
| C 解析器 / C parser | [pycparser 3.12](https://pypi.org/project/pycparser/3.12/) | BSD-3-Clause |

> **视频库 / Video libraries:** 此 Windows wheel 内的 FFmpeg 9.0.2 自报 LGPL v3+，但实际链接了 x264 和 x265。不要据此认定整个 wheel 可按 LGPL 或 BSD 转发。详见[二进制核查与待办](docs/BINARY-DISTRIBUTION.md)。  
> FFmpeg 9.0.2 in this Windows wheel reports LGPL v3+ but links to x264 and x265. Do not assume the wheel can be redistributed under LGPL or BSD alone. See the [binary review and checklist](docs/BINARY-DISTRIBUTION.md).

## 安装、测试与打包 / Setup, testing and packaging

| 阶段 / Stage | 软件与下载 / Software and download | 主许可 / Project license |
| --- | --- | --- |
| 本机安装 / Local setup | [CPython 3.13.14 x64 (NuGet)](https://www.nuget.org/packages/python/3.13.14), [pip 26.1.2](https://pypi.org/project/pip/26.1.2/) | [Python license & notices](https://docs.python.org/3.13/license.html); pip: MIT |
| [构建引导 / Bootstrap](requirements-bootstrap.txt) | [setuptools 84.2.1](https://pypi.org/project/setuptools/84.2.1/), [wheel 0.46.3](https://pypi.org/project/wheel/0.46.3/) | MIT |
| 版本处理 / Versions | [packaging 26.4](https://pypi.org/project/packaging/26.4/) | Apache-2.0 OR BSD-2-Clause |
| [开发测试 / Development](requirements-dev.txt) | [pytest 9.2.0](https://pypi.org/project/pytest/9.2.0/), [iniconfig 2.3.1](https://pypi.org/project/iniconfig/2.3.1/), [pluggy 1.7.0](https://pypi.org/project/pluggy/1.7.0/) | MIT |
| 测试输出 / Test output | [colorama 0.4.6](https://pypi.org/project/colorama/0.4.6/), [Pygments 2.21.0](https://pypi.org/project/pygments/2.21.0/) | BSD-3-Clause; BSD-2-Clause |
| 浏览器测试 / Browser tests | [websocket-client 1.9.2](https://pypi.org/project/websocket-client/1.9.2/), [Node.js](https://nodejs.org/en/download) | Apache-2.0; [Node.js MIT & notices](https://github.com/nodejs/node/blob/main/LICENSE) |
| 本地打包 / Local builds | [PyInstaller 6.22.3](https://pypi.org/project/pyinstaller/6.22.3/) | GPL-2.0-or-later + [bootloader exception](https://pyinstaller.org/en/stable/license.html); runtime hooks: Apache-2.0 |
| 打包钩子 / Hooks | [pyinstaller-hooks-contrib 2026.11](https://pypi.org/project/pyinstaller-hooks-contrib/2026.11/) | GPL-2.0-or-later; runtime hooks: Apache-2.0 |
| 打包辅助 / Build helpers | [altgraph 0.17.5](https://pypi.org/project/altgraph/0.17.5/), [pefile 2024.8.26](https://pypi.org/project/pefile/2024.8.26/) | MIT |
| Windows API | [pywin32-ctypes 0.2.3](https://pypi.org/project/pywin32-ctypes/0.2.3/) | BSD-3-Clause |

## 平台与可选组件 / Platform and optional components

- **Windows:** [WebView2 Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/) 与 [.NET Framework](https://dotnet.microsoft.com/en-us/download/dotnet-framework) 由系统或 Microsoft 提供，适用各自条款。pywebview 内的 WebView2 SDK 文件与运行时不是同一产品。 / Obtain the runtimes from Windows or Microsoft under their own terms. The WebView2 SDK files in pywebview are distinct from the Runtime.
- **USB:** PyUSB 不含设备驱动。使用硬件厂商提供的匹配驱动；[libusb-win32](https://github.com/mcuee/libusb-win32) 或 [libusb](https://libusb.info/) 后端的许可不代表厂商整个驱动包的许可。 / PyUSB does not supply a driver. Use the hardware vendor's compatible driver. A USB backend's license does not cover the entire vendor package.
- **传感器 / Sensors:** 可选的 LibreHardwareMonitorLib 0.9.6 与依赖从 NuGet 单独恢复，见[来源与许可](docs/SENSORS.md)及[版本和哈希](tools/sensors.lock.json)。 / Optional sensor assemblies are restored separately from NuGet. See [sources and licenses](docs/SENSORS.md) and [versions and hashes](tools/sensors.lock.json).
