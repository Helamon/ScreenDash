<div align="center">
  <img src="assets/icon/screendash-128.png" width="104" alt="ScreenDash 流光图标">
  <h1>ScreenDash</h1>
  <p><strong>给你的双屏，一座会呼吸的画廊。</strong></p>
  <p>Windows 双屏动态美学、自由创作与可选硬件监控。</p>
  <p>
    <strong>Windows 10 / 11 · x64</strong> &nbsp;|&nbsp;
    <strong>Python 3.13</strong> &nbsp;|&nbsp;
    <strong>480 × 480 + 960 × 360</strong> &nbsp;|&nbsp;
    <strong><a href="LICENSE">MIT</a></strong>
  </p>
</div>

![ScreenDash 主题大厅：月牙咖啡双屏预览](docs/media/home1366.png)

> 从水母缓缓舒展的触须、梵高笔触里的星涡，到雪夜里的灯笼和会眨眼的霓虹兔。  
> **不只是看硬件数据。先把你喜欢的画面放上屏幕。**

这是一个**完全开源、可离线创作**的 Windows 桌面项目。它把一块 480×480 的冷头屏与一块 960×360 的机箱屏当作一张双联画布：选一对画面、做一套属于自己的主题，或者用文字、图片、视频和可选传感器组件从零排版。

这是 **公开源码版 2.2.0**：首批提供经过审核的 13 套即用双屏主题。另有 12 套主题保留完整制作程序，但不附带待核实的原始素材或成片。范围与原因写在[素材来源与许可](docs/ARTWORK.md)中。

## 为什么值得试

| | 你会得到什么 |
|---|---|
| **双屏，不是两张重复的壁纸** | 冷头屏与机箱屏各有独立取景、动效或播放版本。可以成套应用，也可以只换其中一块。 |
| **像一个真正的画廊** | 深色主题大厅同时呈现两块屏的效果，按风格筛选、收藏、单屏/双屏预览，再进入沉浸看片与旋转检查。**浏览不会发布。** |
| **从观众变成作者** | 在创作工坊更换背景、裁切、调色、叠加文字与时钟；也可以新建作品、自由配对、把喜欢的搭配存成主题。 |
| **你的作品可以由两块视频组成** | 支持图片、动图、视频背景，带缩放、调色、轮播和温感响应；一图双屏可以分别给两块屏取景。 |
| **不装传感器也能享受** | 纯装饰不要求管理员权限或传感器 DLL。极夜主题与硬件组件是给需要的人准备的；读不到数据时不会伪造数值。 |
| **认真对待「没连设备」** | 草稿、保存、应用到播放版本、USB 已发送是不同状态。设备离线仍可准备和修改；真正的发送回执与连接状态分开显示。 |
| **可恢复，也可以只删除一套** | 我的主题和我的作品有独立回收站；内置主题可隐藏、恢复；作品有上一播放版本。 |

想看更多？[看 REAL 浏览器验收截图](#界面一瞥)。

## 两分钟开始

**你需要：** Windows 10/11 x64、Microsoft Edge WebView2 Runtime（新版 Windows 通常已有）。第一次安装运行环境时需要访问 `nuget.org` 与 `pypi.org`，不需要管理员权限。

1. 获取本仓库（下载 ZIP 或 `git clone` 都可以）。
2. 双击 **[ScreenDash.cmd](ScreenDash.cmd)**。首次运行会下载固定版本的 CPython 3.13.14 到项目内的 `.runtime/`，再校验哈希并从 PyPI 安装运行依赖。不会修改你的系统 Python。
3. 等待主题大厅打开。选一个主题，按「应用到双屏」。没有连接硬件也能先搭配、编辑、预览。

```powershell
# 可选：只准备运行时，不打开窗口；也可验证公开版客户端链路
.\ScreenDash.cmd --setup-only
.\ScreenDash.cmd --check-ui
```

关闭按钮在有托盘时会把程序收进托盘；从托盘菜单退出。首次安装步骤、手动虚拟环境、数据备份与故障排查见 **[使用与安装指南](docs/GUIDE.md)**。

> **目前没有公开的预编译 EXE。** 公开下载是源码、成片和启动脚本。本机安装的第三方包不会被再次打包。做二进制发布前，[媒体依赖许可](docs/BINARY-DISTRIBUTION.md)还有必须解决的阻断项；字体也已改为只读取系统安装的字体。想了解原因，不粉饰现状，可以看那份核查记录。

## 界面一瞥

以下均为公开仓库自身在**隔离测试数据**下的真实界面截图：无个人作品、无设备凭据、无外部主题素材。

| 沉浸预览 · 光子环 | 创作工坊 · 霓裳 |
|:---:|:---:|
| ![沉浸双屏预览与模拟输出方向](docs/media/cinema.png) | ![创作工坊](docs/media/editor.png) |
| **我的主题 · 双屏搭配** | **默认可选监控布局 · 极夜** |
| ![把双屏搭配保存成个人主题](docs/media/personal.png) | ![极夜实时监控布局示例](docs/media/nocturne.png) |

「深海引力」是测试中由水母与光子环拼出的临时个人主题，用来展示双屏搭配，不是仓库内置作品。测试结束即丢弃。

## 你可以做什么

### 主题探索 → 我的双屏

- **13 套即用主题**：像素治愈、自然光谱、东方山水、名画再创作、电影感合成与硬件仪表。
- **我的主题**：保存当前双屏搭配或从零创建主题；支持编辑、再创作、收藏、导出 ZIP 与导入。
- **删除与恢复**：主题、作品独立回收站；内置主题只隐藏，不清除素材。
- **我的双屏**：一眼分清草稿与当前播放版本，可单独恢复某块屏。冷头屏另有原色 / 去灰 / 浓郁色彩补偿（仅匹配设备且输出尺寸合适时生效）。

### 创作工坊 → 我的作品 → 素材库

- 在画布上添加文字、时钟、图片、卡片、分隔线、图表与可选硬件指标。
- 背景支持纯色、渐变、图片、动图、视频；内置素材，也可带自己的作品。
- **`Ctrl+S` 保存草稿**，**`Ctrl+Shift+S` 保存并应用整张作品**。应用是一个明确动作，不是换个预览就自动发布。
- 一图双屏分别取景；自由配对；保存为可复用的个人主题。
- 支持的媒体容器：PNG/JPG/BMP/GIF/WebP 与 MP4/M4V/MOV/WebM/MKV；单文件上限 64 MB、视频最长 180 秒，解码仍取决于实际编码。推荐 8–30 秒的 H.264 MP4。

### 审美与操作细节

- 深色工作台与青绿色主操作按钮；选择、保存、发布、错误与空状态分别反馈。
- 编辑器支持吸附、多选/拖拽手柄、层级、撤销/重做、方向与缩放，以及桌面端沉浸预览。
- 自适应布局已做宽度验收：1920、1366、1080 宽的浏览器窗口均无横向溢出；内嵌客户端另有真实 WebView2 隔离自检。
- 尊重减少动态偏好，预览可暂停；纯装饰播放不采样温度或启动传感器。

## 兼容性与现实边界

| 范围 | 当前状态 |
|---|---|
| **操作系统** | 仅 Windows x64；本机界面验收环境为 Windows 11（构建号 26300），不提供 Linux 或 macOS 版本。 |
| **硬件目标** | USB `345F:9132`；冷头屏 `VMAXB01`（480×480），机箱屏 `MCVKC03`（逻辑 960×360，物理竖排接收 360×960）。 |
| **驱动** | 需要设备厂商匹配且签名的 `libusb-win32` 驱动。**仓库和源码发行包不提供驱动**；不要关闭驱动签名检查，也不要运行残缺驱动包。 |
| **实机验证** | 公开版准备期间只做离线回归、模拟设备、真实浏览器与隔离 WebView2 启动检查；**没有重新连接实机或安装驱动**。因此不能把离线通过等同于所有固件、线材与 USB 接口均通过。 |
| **CPU 温度 / 封装功耗** | 可选的 LibreHardwareMonitor 传感器 DLL 与 `pythonnet` / .NET Framework 4.7.2+ 有关，需单独恢复并阅读[传感器说明](docs/SENSORS.md)。普通装饰与多数基础采样不依赖它；数据随固件与权限不同可能缺失。 |
| **现有 Windows 本地包** | 之前本机的 2.2 交付包保持不动。它不是这个开源发行包，包含字体、第三方二进制与更多待审素材，不要直接拿来当 GitHub Release 附件。 |

## 隐私与安全：按默认最小暴露设计

- **本地优先。** 没有账号、云同步或产品内分析服务。作品、素材与设置保存在本机。
- **Web 服务只监听 `127.0.0.1`。** 编辑器请求头 `X-ScreenDash: 1` 是跨站请求约束，不是身份认证；不要把端口映射到公网。
- **只读传感器。** 不写风扇、PWM 或电压。没有管理员权限时不会强行提升权限来播放装饰画面。
- **公开仓库不含个人历史。** 已排除本地配置、日志、缓存、已安装程序、驱动包、传感器 DLL、个人照片、原始摄影底图、字体子集与历史逆向分析文档；设备测试样本使用虚构序列号。

细节见[隐私说明](PRIVACY.md)与[安全策略](SECURITY.md)。若发现漏洞，请使用 GitHub 私密漏洞报告，不要在公开 issue 贴日志、序列号或本机用户名。

## 开源、素材与依赖不是同一份许可证

- **ScreenDash 自有代码与作者原创美术贡献：** [MIT](LICENSE)。
- **随仓库的成片：** 包括程序绘制的 12 套动景与 1 套监控布局。其中 `noir`、`ronin`、`drive`、`wave`、`cypress` 的改编成片涉及五种外部输入。逐项署名、来源、授权与改写方式见 **[美术来源与再生成](docs/ARTWORK.md)**。我们不把公有领域作品、CC0 输入与第三方摄影统统改写成 MIT。
- **仅配方、不附素材：** 航天/摄影/插画等 12 套制作源码支持自带合法底图后在 `.art/local/` 本地再生成，不会伪装成内置主题。原生成图的链接、限制与替换说明都已列出。
- **第三方软件：** 版本清单见 **[第三方声明](THIRD_PARTY_NOTICES.md)**。仓库不捆绑其二进制；脚本安装的是各自许可下的上游发行物。**PyAV 当前 Windows wheel 的视频库许可存在风险，详见[二进制分发核查](docs/BINARY-DISTRIBUTION.md)**。
- **字体：** 公开版不打包微软雅黑或其子集；绘图时读取本机已经安装的中文字体。字体不受项目 MIT 覆盖。
- **下架或更正：** 如果你是素材权利人并认为归属或使用有问题，请通过仓库 Issue 提供作品 ID、原作品链接与希望更正的说明；核实后会下架相关媒体并保留来源变更记录。

## 参与开发

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-bootstrap.txt
.\.venv\Scripts\python.exe -m pip install --require-hashes --no-build-isolation -r requirements-dev.txt

.\.venv\Scripts\python.exe -X utf8 -B -m pytest tests -q
node tools/test_editor_js.mjs
.\.venv\Scripts\python.exe -B -X utf8 tools/qa_studio.py
```

本地打包与可选传感器：

```powershell
# 仅验证打包；产物不上传、不用于公开发布
.\.venv\Scripts\python.exe -B -X utf8 tools/build.py --desktop --name ScreenDashLocal
# 如已阅读并接受可选传感器许可
.\.venv\Scripts\python.exe -B tools/restore_sensors.py --accept-licenses
.\.venv\Scripts\python.exe -B -X utf8 tools/build.py --desktop --with-sensors --name ScreenDashLocal
```

贡献流程、测试范围、主题与版权要求见 **[贡献指南](CONTRIBUTING.md)**；版本变化见 **[更新日志](CHANGELOG.md)**。

<details>
<summary><strong>源码地图</strong>（点击展开）</summary>

| 路径 | 职责 |
|---|---|
| `src/desktop.py`, `src/app.py` | Windows 窗口/托盘/原生对话框桥接、设备工作线程、采样与发送回执 |
| `src/msdisplay.py`, `src/hidwin.py`, `src/usbfix.py`, `src/selfcheck.py` | MS912x USB 协议、HID 控制面与设备环境自检 |
| `src/pages.py`, `src/theme_store.py`, `src/studio.py` | 事务式作品库、回收站、个人主题与内置目录 |
| `src/assets.py`, `src/imaging.py`, `src/schema.py`, `src/widgets.py`, `src/render.py` | 媒体解码、裁切调色、组件模型与双屏渲染 |
| `src/editor_server.py`, `src/web/` | 回环 HTTP API、原生前端 JS/CSS、动效素材与编辑器 |
| `tools/art_*.py`, `tools/abyss.py`, `tools/make_icon_v2.py` | 动效/封面/图标制作工具；输出位置与外部输入见美术来源文档 |
| `tools/restore_sensors.py`, `tools/sensors.lock.json` | 可选的带哈希校验的依赖恢复，不运行安装脚本或加载 DLL |
| `tools/build.py`, `tools/bootstrap.py`, `ScreenDash.cmd` | 本地安装启动与打包。公开包不包含第三方二进制 |
| `tests/`, `tools/test_editor_js.mjs`, `tools/qa_studio.py` | Python 离线回归、Node 前端静态/mock 检查、Edge 真实界面验收 |

</details>

## English

**ScreenDash is an MIT-licensed Windows desktop studio for expressive dual displays.** One square 480×480 screen and one panoramic 960×360 screen become a coordinated canvas: pick a curated animated pair, save your own theme, or compose a layout from media, text, clocks and optional hardware widgets.

**This release candidate is source-first.** The 2.2.0 public tree includes **13 ready-to-use themes** (12 silent animated pairs and one optional live dashboard), the complete editor, and recipes for 12 additional themes that require inputs you supply and license yourself. The curated set has passed offline, real-browser and isolated WebView2 checks; physical hardware was not re-tested for this edition. No prebuilt Windows executable is published while the video dependency's binary redistribution terms remain unresolved.

### Quick start on Windows

1. Get this repository (ZIP or `git clone`).
2. Run `ScreenDash.cmd`. On first start it downloads pinned CPython 3.13.14 from NuGet and hash-locked packages from PyPI into the project's `.runtime/` — no system Python or administrator changes.
3. Apply a theme to both screens. Offline arrangement and creation work without hardware. Device output targets USB `345F:9132` (`VMAXB01` / `MCVKC03`) with a separately installed, signed vendor driver; **no drivers are shipped**.

Read the **[installation and user guide](docs/GUIDE.md)** for requirements, backups, recovery and troubleshooting. For maintainers, **[releasing](docs/RELEASING.md)** covers repository setup, CI and the source-only release workflow.

### What is inside

| Path | Why it matters |
|---|---|
| [Artwork provenance](docs/ARTWORK.md) | What ships, what stays a recipe, exactly which inputs and rights are involved, and reproducible commands |
| [Third-party notices](THIRD_PARTY_NOTICES.md) | Versions and licenses of separately obtained Python/.NET dependencies |
| [Binary distribution review](docs/BINARY-DISTRIBUTION.md) | Why the current PyAV wheel is held; concrete checklist before any EXE ships |
| [Optional sensors](docs/SENSORS.md) | Local, hash-verified asset recovery; MPL/Apache/MIT notices; no automatic driver installation |
| [Privacy](PRIVACY.md) · [Security](SECURITY.md) | Local data boundaries and responsible disclosure |
| [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) | What changed, how to run checks, what contributions need |

### Testing from source

With CPython 3.13 x64 (the launcher above or a fresh `.venv`), install the hash-locked development requirements and run `pytest tests -q`, `node tools/test_editor_js.mjs`, and `python -B -X utf8 tools/qa_studio.py`. Browser acceptance uses installed Microsoft Edge with disposable data; it never touches a device. See [Contributing](CONTRIBUTING.md) for exact commands.

### License and credits

ScreenDash source and the authors' original creative contributions are available under the [MIT License](LICENSE). External artworks, inputs, fonts, codecs, runtimes and dependencies retain their own terms; attribution does not imply endorsement. NASA/JPL/Caltech, artists and photographers have not endorsed this project.

<div align="center">
  <sub>Made for the joy of two quiet screens doing something beautiful together.</sub>
</div>
