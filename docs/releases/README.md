# 版本与核验记录

本目录保存各版本随仓库维护的说明，不代替 [GitHub Releases](https://github.com/rileyaaa/AI-Portable/releases) 上的正式 ZIP、`release-manifest.json` 或 `SHA256SUMS`。

## 0.179.0 r2 RC1

2026-12-18 发布的私有 Windows x64 测试版，内置 Codex **0.179.0**、Google Antigravity CLI **1.6.0**。[发布与下载](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.179.0-portable.2-rc.1) · [Windows 发版及读回复核](https://github.com/rileyaaa/AI-Portable/actions/runs/50244979907) · [环境核验](../environment-audit.md) · [发版模板](v0.179.0-portable.2-rc.1.md)

| 正式资产 | 字节 | SHA-256 |
|---|---:|---|
| `AI-Portable-v0.179.0-portable.2-rc.1-windows-x64.zip` | 634,478,602 | `91638db1c13e467a47eaca00b97585907438fe87ba37491a55e2a9b5ee5b8f3f` |
| `release-manifest.json` | 1,602,086 | `08372a6e5a1d928c99e05c43c14a2c2b231efd0916b79fceaa6f48a1c3862964` |
| `SHA256SUMS` | 207 | `3a4e29086809dfb01edfc61cc95157fa88bf00b737412648c20465abb72569ee` |

打包产品固定在 [5072c018](https://github.com/rileyaaa/AI-Portable/commit/5072c01879bb18cd3301c51a718e03d15c4a87ec)，Tag 指向 [ef5c9a4a](https://github.com/rileyaaa/AI-Portable/commit/ef5c9a4ac61e630b03c69add299993efc2192e55)。独立于旧 R1／R2，不替换旧资产。发布流程以 RC 创建且未指定 Latest；后续标记以 GitHub 发布页为准。Google 真人授权后的第二次按 `2`，以及放大后在聊天框输入文字或斜线是否仍有重影，均未验证。

## 较早版本

- [AI Portable 0.177.3 r2 RC1](v0.177.3-portable.2-rc.1.md)：[发布](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.177.3-portable.2-rc.1) · [发布核验 50117937603](https://github.com/rileyaaa/AI-Portable/actions/runs/50117937603) · [发版前 Windows 验证 50106651716](https://github.com/rileyaaa/AI-Portable/actions/runs/50106651716) · [早期预检 50095499932](https://github.com/rileyaaa/AI-Portable/actions/runs/50095499932)
- [AI Portable 0.177.3 r1 RC1](v0.177.3-portable.1-rc.1.md)：[发布](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.177.3-portable.1-rc.1) · 定向核验 `49451487942` 是此前已清理的运行；保留版本说明与原资产
- 较早的 Codex Portable 归档：[0.172.0 r2](v0.172.0-portable.2.md) · [0.172.0 r3](v0.172.0-portable.3.md) · [0.172.0 r4](v0.172.0-portable.4.md)

发布和检查的职责不同：验证通过不是新的发布授权。历次测试的范围及未验证事项见 [开发记录](../development.md)。
