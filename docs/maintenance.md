# Actions 使用指南

所有入口都在 `main` 手动运行。日常升级只需打开 [01 · 双核心升级与发版](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml)。不切换仓库可见性，不覆盖旧标签或旧资产。

| 入口 | 什么时候用 | 对仓库的影响 |
|---|---|---|
| [01 · 双核心升级与发版](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml) | 留空两个版本框查稳定版。默认 `check`，选 `release` 完成验证、入库和发布，选 `baseline-test` 验现版 | 只有 `release` 写 main 和发布预发布版。无新核心且没有待采用变更时结束 |
| [02 · Windows 验证与工具检查](https://github.com/rileyaaa/AI-Portable/actions/workflows/r3-windows.yml) | `full` 整包、`profiles` 配置、`tools` 工具候选、`extensions` 技能与扩展、`versions` 版本、`relocation` 跨盘 | 只读 |
| [03 · 补发已验收版本](https://github.com/rileyaaa/AI-Portable/actions/workflows/owner-preview.yml) | 01 已入库但未发布，且 main 仍在对应提交，填写完整标签并勾选 authorized | 仅补发。已有同名草稿、标签或 Release 时停止 |
| [04 · 更新 Cherry 模型目录](https://github.com/rileyaaa/AI-Portable/actions/workflows/update-cherry-models.yml) | 单独刷新模型查询 BAT | 有变化时更新 main，不发版 |

## 私有与公开发版

- 私有仓库保持 `public_release` 关闭。仍检查所有者和其他读取者。
- 公开仓库的 01 发布及 03 补发均须勾选 `public_release`。这会向所有人提供完整的 Windows ZIP、清单和校验文件。勾选前须确认有权公开分发所有随包组件，包括 Google CLI 和浏览器。勾选不会授予许可。只做检查时无需勾选。
- 发布前、上传各文件前、公开草稿前均重新读取仓库可见性与 main。发现变化停止。核对 [升级细节](core-upgrade.md) 和 [组件清单](tools.md)。
- 旧版 R1/R2 验证、固定 Google 版本导入和特定旧 RC 同标签替换入口已退役。历史代码可从 [整理前的提交](https://github.com/rileyaaa/AI-Portable/tree/8e6a6f6933bd7794d7fbd0dae59ab14a2761e841/.github/workflows) 查阅。旧运行和发布记录保留。

## 一次性的 R3 共用工具接纳

- [临时 · R3 运行库验收与入库（不发版）](https://github.com/rileyaaa/AI-Portable/actions/workflows/r3-runtime-adoption.yml) 是固定来源的整包验证及入库，不是常设拉新或正式发布。仅私有仓库所有者从 `main` 启动、输入 `adopt-r3-runtime`，不使用旧 run 的重新执行。
- 第一段复现 Node 26.15.1、Python 3.14.11、Corepack 0.37.0；npm 11.21.3 的 1,927 个官方文件逐一比对，原样保留。用同一纯净 ZIP 验中文路径、两颗官方核心、普通配置、代理、浏览器、技能、实际清理及两个不同 NTFS 卷的迁移。只留下可对照的提交、清单、ZIP/manifest/SHA256SUMS 摘要；不留候选包附件。
- 只有全部成功，第二段才用同一批固定官方输入重建完全相同的 Git 提交，独立从 Git LFS 取回核验 Node，再以 fast-forward 更新 `main`。前置失败保持现状，不能把部分验证当作成功，也不触发发布。真人 Google 认证续用、聊天重影及线上实际模型／配额仍分别验证。

