# 隐私说明 / Privacy

## 简短版

ScreenDash 是**本地优先**的 Windows 工具。没有 ScreenDash 账号、云同步、广告或分析 SDK。你的主题、作品、媒体与设置留在本机。应用内监测的 CPU、GPU、磁盘、内存与网络计数来自本机只读采样。

## 会发生哪些网络访问

1. **首次安装运行环境（仅由启动脚本/包管理器发起）。** `ScreenDash.cmd` 从 NuGet 官方源下载固定版本 CPython 包，从 PyPI 下载所需包；手册中的 `pip`、`npm` 或 `git` 等命令同理。上游站点会收到常用网络元数据（IP、客户端信息），受其隐私政策约束。
2. **正常使用应用不需要账号，不会上传你的媒体或主题。** 本地 UI 服务绑定回环地址供自带窗口访问。代码没有内置统计或行为遥测服务；硬件模块名 `telemetry.py` 指本地传感器读数，不是向第三方上报。
3. **你主动打开发布页面/文档外链**（如 NASA、JPL、Unsplash、Wikimedia、GitHub）时才访问对应站点。文档链接不在运行时由应用自动抓取。
4. **未来如引入任何在线功能，** 必须在该版本明确说明收集、用途、退出方式与接收者；未经说明不得静默添加到当前版本。项目没有网络服务后端。

## 保存了什么，保存在哪里

| 项目 | 位置与内容 |
|---|---|
| 源码模式设置与作品 | 仓库根 `config/`：作品 JSON、主题、素材库、播放设置、颜色配置、自定义模板等 |
| 源码模式素材 | 仓库根 `assets/`：用户添加媒体、个人主题资源与应用内分配文件 |
| 打包模式（若自行构建） | `%LOCALAPPDATA%\ScreenDash\config`、`assets` 与 `app.log` |
| 启动器环境 | `.runtime/`：仅在项目本地下载的 Python 与 pip 包；不是应用账号 |
| 传感器可选文件 | `vendor/bin/`：经明确同意从 NuGet 恢复的 .NET 库 |
| 设备/自启设置 | 登录自启可能由应用设置写入当前用户 Windows 计划任务或 Run 注册项；驱动由用户另装 |

应用不会自动把这些目录上传到 GitHub。导出主题、作品备份或报告问题由你主动触发，发送前请检查内容。调试日志可能含本机路径、设备信息或错误上下文；**不要原样公开完整日志**。

## 删除与控制

- 退出应用后，可自行删除本地 `.runtime`、`.venv`、测试目录或不再需要的 `config`/`assets`。删除前备份你要保留的个人内容。公开版不提供清理你原安装的脚本，原本地程序保持独立。
- 不用可选传感器时跳过恢复；已恢复可手动移走 `vendor/bin/`。运行时可设 `SCREENDASH_NO_LHM=1` 禁用该加载路径。
- 如曾启用自启，先在应用设置关闭。仅删除应用目录不等于移除了登录项。
- GitHub Issues/PR 的公开内容按 GitHub 规则保存；不要把隐私材料放进去。需要私密披露时使用 Security Advisory。

## English summary

ScreenDash has no account, cloud sync, ads or analytics SDK. Themes, media and settings stay local. The first-run launcher fetches Python and packages from NuGet/PyPI; the app itself sends no product telemetry or uploads. Loopback HTTP is for the app UI, not an internet service. Logs, backups and exports may contain personal data — review before sharing. See the Chinese sections above for paths and deletion controls.
