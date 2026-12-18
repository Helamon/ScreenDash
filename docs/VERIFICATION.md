# 2.2.0 公开源码候选验证记录 / Verification record

日期：2026-12-19（Asia/Shanghai）。本地环境：Windows 11 x64（构建号 26300）、CPython 3.13.14 x64、Microsoft Edge；项目放在包含中文字符的本地路径。以下区分**本地证据**与**GitHub Actions 远端证据**；二者都不等同于真实屏幕硬件验收。

## 结果摘要

| 检查 | 结果 | 说明 |
|---|---|---|
| 启动器首次安装（中文路径） | 通过 | 隔离副本用 `--setup-only` 验收下载/校验/解包；最终公开树再用 `ScreenDash.cmd --check-ui` 新建私有运行时，按哈希安装、`pip check` 无冲突并进入客户端自检 |
| 独立干净虚拟环境的离线回归 | **246 passed, 1 skipped** | 用时约 23 秒；依赖仅按三份哈希锁安装。跳过项是需显式开启的真实系统自检 |
| Node 编辑器/几何/静态资源/mock 检查 | **38 项通过** | 无 404、资源加载与本机无头浏览器检查通过 |
| 真正 Edge 界面验收（隔离数据） | 通过 | 13 套可浏览；12 对无声成片全部可播放；主题创建/编辑/收藏/回收恢复/导入/删除及作品恢复链路通过，浏览未发布 |
| 响应式宽度 | 通过 | 1920、1366、1080 宽下的标题、滚动区、控制条显示；核对关键容器 `scrollWidth <= clientWidth` |
| 源码 + 锁定环境启动 WebView2 `--check-ui` | **退出码 0** | 13 套素材校验；隔离客户端首次打开、隐藏恢复、草稿/发布版本区分均通过 |
| 用公开构建脚本生成临时 EXE | 成功（仅测试，不发布） | 111.4 MB；`CArchiveReader` 共 514 条，未发现 `font_*` 资产或 `vendor/` 数据 |
| 临时 EXE 的隔离 WebView2 `--check-ui` | **退出码 0** | 独立打包产物的启动/隐藏/保存/应用路径验证；未连接物理硬件 |
| 公开树白名单与归档 | 通过 | 精确允许清单共 162 个文件（60.9 MB）；无已安装 EXE、驱动、字体、DLL、缓存；媒体为 24 MP4 + 26 JPG + 2 JSON；源码归档由提交生成并核对，SHA-256 见交付说明 |
| GitHub Actions 远端 CI | **通过** | [run 50364231511](https://github.com/Helamon/ScreenDash/actions/runs/50364231511)，代码提交 `2737a5f`：`Offline, mock and real browser tests` 与 `Package smoke test (never uploaded)` 均为 success；后者仅在 runner 上验证构建和启动，不上传 EXE |

## 具体做了什么

### 安装与运行环境

- 按 `ScreenDash.cmd` 的 PowerShell 下载、SHA-256 校验、解压逻辑在一份干净测试目录实测。运行目录含中文字符；启动器调用 `tools/bootstrap.py` 在私有 `.runtime` 下使用 `ensurepip`、固定索引 URL 与 `--require-hashes` 安装。
- `pip check` 报告 `No broken requirements found`。公开测试另在一个全新 `.venv` 中从锁定文件安装全部运行/测试/打包依赖，避免借用原项目已安装的包。
- 用内嵌私有 Python 启动公开副本 `src/desktop.py --check-ui --show-console`，观察到全部 13 套素材校验、草稿保存保持 `播放组件 0, 版本 2`、应用后 `播放组件 1, 版本 3`、隐藏恢复及最终自检通过。
- 启动器只写项目内目录；未安装系统 Python、未配置计划任务、未改驱动。

### 回归与界面

- `pytest tests -q`：所有当前公开测试在干净虚拟环境通过；一项真实系统探测被条件跳过，不是失败或偷偷执行的实机测试。新增的公开树、传感器恢复脚本测试包含其中。
- `node tools/test_editor_js.mjs`：几何函数、静态资源、mock 服务和可选本机无头浏览器路径均通过。
- `python -B -X utf8 tools/qa_studio.py`：用临时配置、临时素材与临时 Edge profile 驱动真实前端。逐套点击全部 12 对视频并等待双视频可解码、当前时间推进；抽查风格筛选、前/后翻主题、浅色/沉浸/时钟、个人主题与回收恢复、导入/导出、删除恢复等。浏览资产快照没有变更；显式应用与发布才递增版本。测试输出全部为临时数据，截图存于被忽略目录再人工挑选。
- 选择并归档的界面截图只展示公开 13 套和隔离验收生成的虚构个人主题；没有从用户配置读取内容。

### 打包与边界

- 使用干净环境的 PyInstaller 构建 `ScreenDashOpenCheck.exe`。构建脚本不嵌入 `font_regular.ttf` / `font_bold.ttf`，也不包含 `vendor/bin`、厂商驱动或管理员清单；`--collect-all av` 仍会收集本机依赖，因此该临时 EXE **只用于验证，不是可发布的合规二进制**。
- 检查生成的归档条目确认没有公开版被移除的字体/传感器资产；执行 `--check-ui` 再次通过。输出只保留在测试目录，最终清理；证据见本页。
- 归档源码 ZIP 与校验值另由打包前验证生成，不包含 `dist`/`build`/`.runtime` 等忽略文件或本地测试目录。

## 没有声称完成的事

- **公开仓库已推送，远端 CI 已实测通过；没有创建 GitHub Release、tag 或上传 EXE。** `2737a5f6f208a1dc7e70ccc2b310a4af666ee68e` 的两次 CI 任务均成功：离线/mock/真实 Edge 验收，以及无字体/驱动/传感器的临时 PyInstaller 构建和隔离 WebView2 自检。随后仅补充本验证记录，不改变已验收代码。
- **没有连接真实屏幕、安装/卸载或修改驱动、做 USB 吞吐/帧率/重连实机测量。** 协议与设备测试用模拟对象；此前原项目做过本地 Windows 开发，但不能替代本次公开版的新实机验收。
- **没有对每个 Windows 硬件配置、GPU、海量用户媒体编码或屏幕型号做兼容保证。** 支持范围仅为文档列出的 Windows x64/MS912x 目标。
- **没有发布 Windows EXE。** PyAV/FFmpeg 的未解决许可问题见[二进制分发核查](BINARY-DISTRIBUTION.md)，不能将本地通过 UI 检验误写成已获再分发许可。

原始安装包、登录入口及个人数据保持不动，与上述验证隔离。
