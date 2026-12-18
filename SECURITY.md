# 安全策略 / Security policy

## 支持范围

当前公开版本是 **2.2.x（Windows x64 源码发行）**。更早本地版本和自行修改的构建不在公开安全支持范围内。我们按能力尽力评估与修复，不提供安全认证或响应时限承诺。

## 负责任披露

**请不要在公开 issue 发布可利用漏洞、令牌、个人目录、原始硬件序列号或完整日志。** 仓库公开后，请优先通过 GitHub 的 **Security → Report a vulnerability / Advisories** 私密提交。维护者应在仓库设置里启用 Private vulnerability reporting（这一步需要仓库管理员完成）。

报告中尽量包含：受影响版本/提交、Windows 与浏览器运行时版本、影响、最小复现、修复建议（可选）。示例中请替换个人数据。我们会在核对后协调公开说明；未经确认不将外部报告当既定事实。

## 信任边界与常见误区

- **`127.0.0.1` 不是可公网暴露的认证机制。** 本地编辑器 HTTP 服务只应留在回环；不要做端口转发、反向代理暴露或让不可信浏览器页面访问。`X-ScreenDash: 1` 与同源校验用于约束普通跨站/跨源写请求，不等于登录身份认证。
- **导入主题 ZIP、媒体、个人备份都算不可信输入。** 只导入你信任的内容，保留大小与路径校验；不要关闭校验以提高便利性。
- **不要粘贴密钥或运行不明脚本。** 公开仓库没有服务端密钥；依赖从官方源按锁安装。哈希只确认文件与锁定值一致，不等于独立审计或许可证明。
- **驱动、管理员和 .NET 组件另属高风险面。** 应用不附驱动；不要禁用驱动签名检查，不使用来源不明 INF/SYS。可选 LHM 读取只给管理员权限时尝试；纯装饰不需要提权。
- **开发者通道。** `SCREENDASH_DEVTOOLS=1` 只在诊断时显式开启浏览器检查/调试端口；正常使用不要设置，更不要暴露。
- **第三方库漏洞。** 请同时确认上游版本是否受影响；ScreenDash 不承担未捆绑的第三方运行时或厂商驱动的修复。

## 二进制分发安全

目前源码发行不提供签名 EXE。任何未来 Windows 二进制应在发布前解决依赖许可与安全清单、启用可验证的构建/校验记录并签名，不要在 release 里随手放本地 `dist/` 产物。见 [docs/RELEASING.md](docs/RELEASING.md)。

## English summary

Use GitHub private vulnerability reporting once public; never disclose secrets or personal logs in a public issue. The local loopback editor is not meant for internet exposure, and its request header is not user authentication. Imported archives and media are untrusted input. No drivers or signed executables are distributed in this source release.
