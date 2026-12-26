# AI Portable

适用于 **Windows x64、Windows PowerShell 5.1、本地 NTFS**。当前源码内置官方 **Codex 0.180.0**（含同版本 Code Mode Host，不含语音组件）和 **Google Antigravity CLI 1.6.4**。两个 AI 共用工具和浏览器，各自保存账号和工作状态，可以各开一个窗口。

## 下载和使用

在 [Releases](https://github.com/rileyaaa/AI-Portable/releases) 选择对应版本的 Windows x64 ZIP，用同版 `SHA256SUMS` 核对。不要选 GitHub 自动生成的源码包或带 `.previous-` 的历史备份。完整解压到新目录，运行 `启动AI.bat`。按 **1** 进 Codex，按 **2** 进 Antigravity，按 **G** 管理 Google 账号、偏好与历史。R3 首次进入 Google 自动保存默认值，R2 首次需先按 G 保存。

**第一次配置**　新版 Windows 包里，API 地址、密钥和模型统一填在 `config/api.env`。官方账号不用改文件，待导入的账号 JSON 放在 `login_json/`。手上有旧包的用户，详见[换包说明](docs/usage.md)。

- [使用与换包](docs/usage.md) · [配置与优先级](docs/variables.md) · [版本说明与回退](docs/releases/README.md)

## 维护和发布

先看 **[Actions 升级与发版指南](docs/maintenance.md)**。平时运行 [01](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml) 的 `maintain` 自动维护。想在升级时直接发布选 `release`。发布已验收的当前版本用 [03](https://github.com/rileyaaa/AI-Portable/actions/workflows/owner-preview.yml)，主线有新提交时先核对是否需要重新验收。

- [重构与目录](docs/architecture.md) · [组件清单](docs/tools.md) · [升级校验](docs/core-upgrade.md)
- [测试与需求复核](docs/testing.md) · [开发记录](docs/development.md) · [历史流程](docs/actions-history.md)
