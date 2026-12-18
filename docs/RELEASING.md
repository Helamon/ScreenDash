# 发布与维护 / Releasing ScreenDash

本文件给仓库维护者。它区分**现在可以发布的源码候选**与**尚不能发布的 Windows 二进制**；不要用后者冒充前者。

## 这次准备到了哪一步

本地已经建立独立的 `ScreenDash/` Git 仓库和标准 `main` 分支，只暂存/提交白名单内容。**没有创建远端、上传仓库、建 Release、启动登录自启、改驱动或覆盖原来的 2.2 安装。** 下面的 GitHub 操作需要你的账户与明确操作。

| 源码首发项目 | 状态 |
|---|---|
| 公开目录白名单与许可范围 | 已整理，见 `tools/verify_public_tree.py` 与 [素材](ARTWORK.md)/[第三方](BINARY-DISTRIBUTION.md)说明 |
| 双语 README、真实隔离截图、安装与贡献指南 | 已生成在仓库 |
| 干净依赖锁、本地测试、隔离客户端 | 通过记录见 [验证](VERIFICATION.md)；有网络和无网络的边界在那里写清 |
| Windows CI 与仅源码 Tag 工作流 | 已配置；首次在 GitHub 真正跑通后才能说远端 CI 通过 |
| 远端仓库、Tag 与 Release | **未执行**，由你在 GitHub 创建后推送 |
| 二进制发布 | **暂停**，见下方阻断条件 |

## 1. 首次发布到 GitHub

仓库已有本地初始提交时，不需要再次 `git init` 或重提交。登录 GitHub（浏览器或 `gh auth login`），创建一个**空的公开仓库** `ScreenDash`，不要勾选 README、LICENSE 或 .gitignore（本仓库已自带）。不一定要用 GitHub CLI，下面的 URL 换成你的账户：

```powershell
# 在项目的 ScreenDash/ 目录运行；先核对远端和分支
git branch --show-current
git status --short
git remote -v

git remote add origin https://github.com/<your-account>/ScreenDash.git
git push -u origin main
```

若本地提交使用了占位作者，想以自己的 GitHub 身份显示，先设置你自己的提交身份，再 `git commit --amend --reset-author --no-edit`，然后推送。不要在任何文件中写入 token；让 Git Credential Manager 或 `gh auth login` 管理登录。

创建后检查仓库页面：

1. About 描述：`Windows dual-screen living gallery, creative studio and optional hardware monitor`；话题可用 `windows`、`dual-screen`、`desktop-customization`、`creative-tools`、`python`、`pywebview`、`usb-display`、`mit-license`。
2. **Settings → Security**：启用 Private vulnerability reporting 与 Dependabot alerts/security updates；按需要加 secret scanning、push protection。
3. **Rules / Branch protection**：保护 `main`，要求 PR、CI 成功、禁止强制推送。首次公开前至少你自己走通一次 PR；若单人项目暂时直接推送，也应保留 CI 检查。
4. 在 Actions 里确认 `CI` 的测试与打包冒烟都通过；Dependabot 的 PR 可能升级依赖，**不要直接合并带新版 PyAV 的 PR**，先重做[二进制核查](BINARY-DISTRIBUTION.md)。
5. 仓库显示 README、4 张核心截图和许可信息正常；Issue 模板可正常渲染。README 中的英文是第一方简要说明，完整细节集中在链接文档。

## 2. 发布纯源码版本（推荐现在做）

前提：`src/version.py` 的版本、CHANGELOG、Git tag 一致；`origin/main` CI 绿色；公开白名单与权利核实仍然成立。

```powershell
# ScreenDash/ 根目录，发布前重新检查
.\.venv\Scripts\python.exe -B -X utf8 tools\verify_public_tree.py
git diff --exit-code
git tag -a v2.2.0 -m "ScreenDash 2.2.0 — curated open-source release"
git push origin v2.2.0
```

`.github/workflows/release.yml` 在 tag 推送后：

- 再次运行公开目录检查与 Python 离线测试；
- 用 `git archive` 从**该 tag 的已跟踪文件**制作 `ScreenDash-2.2.0-source.zip`（不包含 `.runtime`、.venv、dist、配置、DLL、字体或本地二进制）；
- 生成 `SHA256SUMS.txt` 并创建带自动生成说明的 GitHub Release。

这是**源码归档发布**，不运行二进制打包任务，也不上传 EXE。下载者用 `ScreenDash.cmd` 在本机安装依赖。若 Release 已存在，工作流不会覆盖它；需要人工检查已有附件与重新发布策略。先删除错误 tag/Release 属于破坏性操作，应仅在你确认是自己的未发布标签时进行。

本发布工作流不执行真实浏览器 QA 或打包客户端自检，那些由 `CI` 在主分支/PR 上负责。打 tag 前先确认同一提交 CI 通过；若 tag 指向未经过 CI 的提交，应先补验证再发布。

## 3. 绝不直接上传的东西

- 原来的 `output/ScreenDash-2.2.0-Windows-x64.zip`、`dist/ScreenDash.exe`、本地构建或 `.runtime/`、`.venv/`、pip 缓存；
- `vendor/bin` 的传感器 DLL、厂商驱动包、字体或截图里的个人数据；
- 未入白名单的原画、遥感原图、原始个人主题、`.art/`、历史逆向资料。

本地 `tools/build.py --desktop --name ScreenDashOpenCheck` 用来验证构建和客户端，**不是发布产物**。验证后应删除这些忽略目录以保持工作树干净。提交前先 `git add` 白名单文件并运行 `tools/verify_public_tree.py --staged`；只 `git add -A` 后不看 diff 不合格。

## 4. 将来发布二进制的硬门槛

没有勾完以下项目，不创建附加 EXE 的 release：

- [ ] **先解决媒体许可证。** 当前 PyAV wheel 的 FFmpeg/x264/x265 核查见 [BINARY-DISTRIBUTION.md](BINARY-DISTRIBUTION.md)。优先换成未改许可的 FFmpeg 构建并验证解码、13 套素材及 CI；仅删除 DLL 不可行。替代 GPL 路线时须审查完整义务与可再分发许可，不由技术绕过检查。
- [ ] **从空环境做真实产物清单。** 版本、哈希、动态库/静态库、字体与运行时；补齐所需全文许可、版权、NOTICE、源码/重链接材料和 PyInstaller 例外/对 LGPL 的实际履行证据。可选项一旦打包同类审查。
- [ ] **硬件验证。** 在受支持的 Windows 与两块目标屏上做启动、草稿/应用、断开重连、发送/回执、安全退出；记录驱动与固件版本、未覆盖组合。不要误导为已测完所有设备。
- [ ] **安全交付。** 代码签名或发布可验证校验、记录构建来源、扫描产物、确认无个人路径/配置/测试日志。排障 `--check-ui` 只写临时资料。
- [ ] **公开发行说明。** 注明已知限制、版本更新日志、支持 Windows x64 与依赖获取方式；同步更新 `THIRD_PARTY_NOTICES.md`、版本号及本表。

## 5. 新版本日常流程

1. 创建分支与 issue，修改并补测试，跑三项本地验收和 `tools/verify_public_tree.py`。
2. 更新 `src/version.py`、`CHANGELOG.md`；主题/媒体改动更新 `docs/ARTWORK.md` 并保留来源与许可。不要直接覆盖已发布的授权素材。
3. 提 PR，看 Windows CI 后再合并。改动依赖时检查新锁、许可与是否出现新的二进制。
4. 需要刷新截图时运行 `tools/qa_studio.py`，从 `.tmp/v2/qa/` 只挑选经人工查看、无个人数据的图，复制到 `docs/media/`；不要把临时目录带入版本库。
5. 按[更新日志](../CHANGELOG.md)说明变化。正式打 tag 前确认版本一致、工作树干净。

## English quick reference

The local repository is prepared but **no remote, release, upload or binary distribution was performed**. Create an empty GitHub repository, add `origin`, push `main`, enable private vulnerability reporting and branch protection, and wait for CI. To publish a **source-only** release, push a semver tag such as `v2.2.0`; the workflow verifies the tree, runs offline Python tests, creates a `git archive` ZIP with SHA-256 and uses GitHub CLI to publish. Never attach local builds, wheels, drivers, fonts, logs or personal configuration. Binary distribution stays on hold until the PyAV/FFmpeg licensing issue and every item in [BINARY-DISTRIBUTION.md](BINARY-DISTRIBUTION.md) is resolved and real-device verification is documented.
