# AI Portable

适用于 **Windows x64、Windows PowerShell 5.1、本地 NTFS** 的便携启动器。Codex、Google Antigravity、浏览器与共用工具放在同一包内；两个 AI 分开保存各自的工作状态，可以各开一个窗口。当前源码内置官方 **Codex 0.180.0**（含同版本 Code Mode Host，不含语音组件）和 **Google Antigravity CLI 1.6.3**。

从 [版本列表](https://github.com/rileyaaa/AI-Portable/releases) 下载有权使用的 Windows ZIP，选择标准文件名，不用 `.previous-91638db1` 备份或 GitHub 自动生成的源码 ZIP。完整解压到新目录，运行 `启动AI.bat`：按 **1** 进 Codex，按 **2** 进 Antigravity；R3 开发版首次进入 Google 自动保存默认值，按 **G** 管理账号和历史。已发布的 R2 仍需先按 **G** 保存偏好。

- [使用指南](docs/usage.md)：登录、模型与思考强度、代理、迁移、清理和故障排查。
- [组件清单](docs/tools.md)：上游、固定版本、发布包字节和验证边界。
- [维护与发版](docs/maintenance.md)　日常更新选 [01](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml) → `main` → `maintain`，版本留空。自动验收并按需入库，发布另选 `release` 或 03。
- [结构](docs/architecture.md) · [配置](docs/variables.md) · [测试](docs/testing.md) · [版本记录](docs/releases/README.md)
