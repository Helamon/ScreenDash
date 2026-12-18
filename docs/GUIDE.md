# 使用与安装指南 / Installation & user guide

适用于 **ScreenDash 公开源码版 2.2.0 · Windows x64**。界面主要语言为简体中文。首次使用看[快速开始](#快速开始)，连接屏幕与故障处理看后半部分。

## 快速开始

### 推荐：免预装启动器

1. 把整个仓库解压或克隆到你有写入权限的普通目录。不要只复制 `src`，也不需要管理员权限。
2. 双击 `ScreenDash.cmd`。首次运行需要网络：
   - 从 `api.nuget.org` 下载 NuGet 的 `python 3.13.14` 官方包（名称是 NuGet，不是第三方 Python 捆绑包），核对固定 SHA-256；
   - 仅解压到项目专用 `.runtime/`，不修改系统 Python、PATH 或注册表；
   - 从 `pypi.org` 以 `--require-hashes` 安装 `requirements-bootstrap.txt` 与 `requirements.txt`，再运行 `pip check`。
   - 完成后只启动本项目的 `.runtime/tools/pythonw.exe`。
3. 等待主界面。关闭按钮默认收进托盘；在托盘退出后才算结束进程。

第一次启动约需下载和解压数十 MB，时间取决于网络。`.runtime/`、`.venv/`、`.tmp/`、`dist/` 和构建缓存都被 `.gitignore` 忽略，**不要上传它们**。公开发布包不携带它们。

启动器命令：

```powershell
.\ScreenDash.cmd                 # 启动桌面窗口（首次自动准备环境）
.\ScreenDash.cmd --setup-only    # 仅安装/校验环境，不开窗口
.\ScreenDash.cmd --check-ui      # 隔离 WebView2 与公开素材自检，不连接 USB
```

启动器里的运行时标识只对应仓库内固定版本，不等同于你在系统装的 Python。网络下载失败不会回退到不明来源的镜像；请查看终端报错或切到下面的手动步骤。

### 手动虚拟环境（开发者）

要求 **Windows x64 与 CPython 3.13**。推荐 3.13.14；其他 3.13 补丁版应可用但需重新验证。没有锁定其他 Python 次版本。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-bootstrap.txt
.\.venv\Scripts\python.exe -m pip install --require-hashes --no-build-isolation -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -X utf8 src\desktop.py
```

不运行测试或打包可只装 `requirements.txt`。启动桌面会读仓库自己的 `config/` 与 `assets/`；第一次接触真实既有数据前先备份。`node` 仅用于 JS 测试，不是运行应用的前置条件。

桌面壳需要系统提供 **Microsoft Edge WebView2 Runtime** 与 **.NET Framework 4.7.2+**（Windows 10/11 通常已包含）。WebView2 与普通 Edge 浏览器是相关但不同的组件。

## 第一次打开，做什么

1. 点 **主题探索**。左右箭头切主题，可按「像素、自然、科幻、名画、电影感、光影、监控」筛选；爱心是收藏。可切换单屏/双屏；点击播放器或放大按钮进入沉浸预览，方向按钮只改变**预览**，不会擅自发送到设备。
2. 点 **应用到双屏**。应用会把这对主题设为两块屏的播放版本。浏览、筛选、收藏不会误发布。
3. 点 **我的双屏**。查看当前播放版本、连接状态、发送回执。离线时可以继续准备编辑；显示「USB 已发送」表示发送端回执，**不是从设备回传的实屏截图**。
4. 点 **主题探索 → 创建主题** 或当前画面的「存为主题」，命名、选分类、写一句描述，保存为 **我的主题**。换另一套时从下拉框为每块屏选择播放版、草稿、作品或另一套主题画面。
5. 点 **创作工坊**。从零做作品，或在上方主题点「再创作」。工坊里更换背景/图层是草稿修改；`Ctrl+S` 保存草稿，`Ctrl+Shift+S` 保存并应用到整张作品。

> 「极夜」是可选实时监控主题。CPU 温度/封装功耗依赖 LHM 与权限，缺失是可见状态，不是异常。纯装饰主题不需要这些条件。

## 我的主题、作品、素材

- **主题** 是两块屏的搭配快照；**作品** 是编辑器的一幅画布；**素材** 是可用媒体。三者互相引用但有独立删除流程。
- 「我的主题」有回收站，可恢复、永久删除或导入/导出主题 ZIP。内置主题删除后只从可浏览列表隐藏，可在回收站恢复。导入只新增主题，不覆盖现有播放。
- 「我的作品」有独立回收站与上一播放版；保留至少一幅可编辑作品。素材库隐藏素材不会删除文件。
- 主题包只应按需包含个人内容；分享前检查版权、隐私、本机路径与素材授权。备份包不含所有个人数据，迁移整套数据应另存配置与素材目录。
- 媒体：PNG、JPG、BMP、GIF、WebP；MP4、M4V、MOV、WebM、MKV。单文件最大 64 MB，视频最长 180 秒；推荐 8–30 秒 H.264 MP4。格式在名单内也可能因编码、分辨率或解码器而失败，预览会给出状态。
- **色彩补偿** 位于「我的双屏 → 冷头屏色彩」：原色 / 去灰（默认）/ 浓郁。只对满足型号和输出尺寸的冷头屏最终帧生效，不改作品、预览或机箱屏；软件曲线不等于仪器校色。

## 本机数据、备份与回退

源码运行时数据在仓库根：

```text
config/   作品、主题、素材库、配色和自定义模板等设置
assets/   用户加入媒体、个人主题和内部分配的素材
app.log   窗口日志（若对应版本生成）
```

打包运行时会改用 `%LOCALAPPDATA%\ScreenDash\` 下的 `config`、`assets` 和日志；两者互不等价。请在退出程序后复制**配置和素材两份**。仅复制 `pages.json` 或 `.bak` 不是完整备份；素材库引用、主题、回收站、收藏与独立模板不都在作品集中。

升级或试用新版本前，先存一份完整目录。需要回退时从托盘退出，再恢复旧版对应的 `config` 与 `assets`。不要用旧配置直接搭配缺少媒体的新安装。公开版比本地完整 2.2 包少了 12 套内置主题；旧个人主题若引用那些成片，在新的公开版里会缺少引用资源。不要为了运行公开版覆盖原有本地安装目录。

## 连接屏幕

仅在需要真正向硬件发送时配置：

1. 目标为 USB `VID 345F / PID 9132`。冷头屏型号 `VMAXB01`（480×480）；机箱屏 `MCVKC03`（逻辑 960×360，设备物理输出常为竖排 360×960，默认顺时针旋转 90°）。
2. 安装设备厂商提供、与硬件及 Windows 版本匹配的**完整签名驱动**（包含 `libusb-win32` 视频接口绑定）。驱动授权与软件不同，须自行向厂商确认。仓库不附驱动，不下载来源不明的 INF/SYS，不关闭签名验证，不推荐强制替换系统驱动。
3. 同一设备不能同时被两个推流程序占用。若屏幕不出现，先退出其他同类屏幕程序（例如 Myth.Cool），检查线材、USB 口与设备管理器。
4. 正常播放装饰不自动安装驱动，也不自动提权。需要受限 CPU 数据时应用可提供明确的 UAC 重启入口；是否给管理员权限由你决定。

**没有连接真实 USB 设备的电脑也能使用画廊、创作品与模拟界面**。公开版验收不包含重装驱动、重启实机或所有硬件组合，见[验证记录](VERIFICATION.md)。

## 可选 CPU 传感器

基本环境采样不依赖 LibreHardwareMonitor。若希望尝试 CPU 温度或封装功耗，先关闭应用，阅读并接受 [传感器依赖许可说明](SENSORS.md)，再执行：

```powershell
.\.venv\Scripts\python.exe -B tools\restore_sensors.py --accept-licenses
.\.venv\Scripts\python.exe -B tools\restore_sensors.py --check
```

恢复的是 21 个固定版本 .NET 程序集，只校验后写入被忽略的 `vendor/bin/`，不加载 DLL、不运行包脚本、不安装驱动。运行时仅在管理员权限下尝试加载。要退出这一可选路径，可在启动前设 `SCREENDASH_NO_LHM=1`。这些第三方 DLL 不得进入公开源码下载包。

## 常见问题

| 现象 | 怎么处理 |
|---|---|
| 首次启动下载失败或哈希不符 | 检查能否访问 nuget.org / pypi.org，关闭强制代理或公司拦截；哈希不符应停止并报告，不绕过。重试前确认 `.runtime/` 不残缺。 |
| 界面打不开/窗口白屏 | 确认 WebView2 Runtime 已安装；运行 `.\ScreenDash.cmd --check-ui` 并能读终端错误。源码手动模式加 `--show-console` 观察日志。 |
| 中文显示为方框 | 公开版不再随包分发微软雅黑；请在本机 Windows 安装合法可用的中文字体（微软雅黑或脚本回退的黑体等）。无字体时 Pillow 可能退化到默认字体。 |
| 素材显示异常 | 尝试 H.264/AAC（视频不带音轨也可）的短 MP4 或标准 PNG/JPG；检查大小、时长、实际编码是否被支持。 |
| 一直显示设备离线 | 检查 USB 与设备管理器、退出其他占用程序、确认已通过完整匹配的签名厂商驱动安装；导出诊断信息前遮住序列号。 |
| 温度显示 `--` 或没有传感器 | 纯装饰无需处理。硬件采样需管理员权限、支持的主板/CPU/固件与可选传感器依赖，不是每个设备都能读到。 |
| 保存后没有上屏 | 分别在「我的双屏」看播放版本与连接状态；草稿保存不会自动应用；确认设备绑定到对应面板与目标作品。 |
| 需要彻底退出/移除 | 从托盘选择退出；删除本地 `.runtime` / `.venv` 前先确认应用已退出。如仅在测试目录运行，删除该目录即可；若曾启用登录自启，先在应用设置中关闭。不要删除原安装包或其数据，除非明确要移除它。 |
| 为什么没有 Release EXE | 当前只建议源码发布。见[二进制分发核查](BINARY-DISTRIBUTION.md)；未经解决的依赖许可不随包转发。 |

## English quick reference

Run `ScreenDash.cmd` on Windows x64. The launcher installs a private CPython 3.13.14 into `.runtime/`, verifies hashes, installs from PyPI and opens the app. No system Python change or administrator rights are needed. `--setup-only` prepares dependencies; `--check-ui` runs a disposable WebView2 check. To use a standard virtual environment, install `requirements-bootstrap.txt`, then `requirements-dev.txt` with `--require-hashes --no-build-isolation`, and launch `python -B -X utf8 src\desktop.py`.

Source runs keep `config/` and `assets/` in this checkout; frozen builds use `%LOCALAPPDATA%\ScreenDash\`. Back up both directories after exiting. Offline authoring works without a screen or driver. Real output targets USB `345F:9132` and requires a separately obtained, signed vendor driver. Optional sensors are restored separately; read [SENSORS.md](SENSORS.md) first. There is **no public EXE in this round**; read [BINARY-DISTRIBUTION.md](BINARY-DISTRIBUTION.md) for the release blocker. Support, privacy and reporting boundaries are in the repository root documents.
