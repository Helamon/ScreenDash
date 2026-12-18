# 参与贡献 / Contributing to ScreenDash

谢谢你把时间花在这里。我们欢迎可复现的缺陷、体验改进、测试、文档与许可明确的作品；**Windows x64 是唯一支持平台**，硬件测例可以离线模拟，不以「没有实机」作为拒绝所有贡献的理由。

## 开始之前

- 行为上保持尊重、具体，讨论代码和体验，不针对个人。维护者可用 GitHub 的 moderation 功能处理滥用。
- 安全漏洞请走私密渠道，见 [SECURITY.md](SECURITY.md)。隐私或素材权利争议不要用自动合并绕过人工复核。
- 提交 issue 时先搜重复。日志、截图和备份先去除用户名、目录、设备序列号、个人主题和商业敏感信息。
- 大范围界面/数据迁移、增加新运行时依赖或再分发第三方二进制，请先开 issue 描述目标、兼容与许可影响；不要先写一个天大的 PR。

## 开发与测试

要求 Windows x64、CPython 3.13（推荐 3.13.14）与 Node.js（只测试 JS 时需要）。全新虚拟环境：

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-bootstrap.txt
.\.venv\Scripts\python.exe -m pip install --require-hashes --no-build-isolation -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -X utf8 -m pytest tests -q
node tools/test_editor_js.mjs
.\.venv\Scripts\python.exe -B -X utf8 tools/qa_studio.py
```

- 默认测试使用 `tmp_path`、模拟设备与临时素材，不读取你的 `config/`、已安装程序或实际硬件。`test_run_selfcheck_default_never_raises` 需显式设置 `SCREENDASH_HARDWARE_TESTS=1` 才做真实系统探测。
- `qa_studio.py` 需要已安装 Microsoft Edge；保留临时 `.tmp/v2/qa/` 日志即可排查。勿把截图/日志直接提交公开仓库。
- 不要用 `python src/desktop.py` 替代隔离测试：普通启动会连接真实设备、可能迁移源码配置。新 UI 自检用 `--check-ui`，不对真实数据执行写测例。
- Python 代码保持 UTF-8；调试日志与异常信息不要包含密钥、串口序列或整个用户配置。
- 改变持久化/分享包结构时补迁移、回滚或拒绝策略测试；改变发布状态反馈时补失败路径。

## 提交内容

1. 分支保持单一目标，写清「用户遇到的问题 → 改了什么 → 如何验证」。PR 模板有核对表。
2. 附带最小可复现步骤或失败测试；视觉改动最好附隔离截图（前/后）并说明显示器宽度、缩放、是否减少动态偏好。
3. 不提交个人数据、`.env`、令牌、证书、厂商 DLL、签名驱动、系统字体、安装 EXE、日志、缓存和批量渲染的原图。遵守 [.gitignore](.gitignore)。
4. 涉及第三方代码：保留原声明，说明来源与版本；新增依赖须列出许可、哈希与二进制风险，不可只改 `requirements.txt` 后假定可再分发。

## 作品与素材政策

- 欢迎提交作者拥有明确权利的原创动效、主题或工具。说明创作工具、是否使用生成式辅助、外部输入、第三人素材和许可。
- 首次公开仓库只直接提供经整理的 13 套；其余制作器不随附外部底图。想增加内置主题，先在 issue 附素材来源、许可依据和成片样张，不先打包大文件。原作者作品、影视/游戏截图、未确认用途的 AI 输出和第三方品牌标志不能因「从网上找的」成为 MIT 素材。
- 不要移除现有署名或暗示 NASA/JPL/Caltech、博物馆、原作者或贡献者为产品背书。使用外部数据必须遵守原条款；照片可替换为自制或明确许可素材。
- 可复用制作程序在 `tools/`；新输出默认本地 `.art/local/`，只有经审核并更新 `studio.py`、来源说明和验证的主题才列入内置目录。
- 发现错误署名、权利疑虑或过期链接，请开 issue 提供原文与更正证据；严重权利争议可先隐藏相关内容再复核。

## 开源许可

提交代码或原创作品即表示你同意按仓库 [MIT License](LICENSE) 贡献，并确认有权这样贡献。第三方内容仍按自己的许可提供。不要把 MIT 当作全部素材、传感器或视频编码器的统一许可。

## English summary

Use Windows x64 and CPython 3.13. Install bootstrap then development requirements with hashes, and run `pytest tests -q`, `node tools/test_editor_js.mjs` and `python -B -X utf8 tools/qa_studio.py`. Tests use temporary data and simulated devices by default; don't submit secrets, personal data, binary dependencies, font files or unverified artwork. Open an issue before large behavioral changes or new bundled art. By contributing you agree to license your original contribution under MIT and confirm you have the rights to do so; external works retain their own terms.
