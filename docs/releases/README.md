# 版本与核验记录

本目录保存各版本随仓库维护的说明，不代替 [GitHub Releases](https://github.com/rileyaaa/AI-Portable/releases) 上的正式 ZIP、`release-manifest.json` 或 `SHA256SUMS`。

## R3 发布说明

[0.180.0 R3 RC1 说明](v0.180.0-portable.3-rc.1.md) 供 03 按标签读取。说明文件可以先于发布提交。是否已经发行、可下载哪些资产，以 [Releases](https://github.com/rileyaaa/AI-Portable/releases) 为准。生成规则及发布步骤见 [AC 指南](../maintenance.md)。

## 0.180.0 R2 RC1

2026-12-23 已发布 [v0.180.0-portable.2-rc.1](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.180.0-portable.2-rc.1)，Release ID 494625951、8,726 个 ZIP 成员。以当前已发布三件为准：

| 标准文件 | 资产 ID | 字节 | SHA-256 |
| --- | ---: | ---: | --- |
| `AI-Portable-v0.180.0-portable.2-rc.1-windows-x64.zip` | 928178621 | 640,098,687 | `0160005f713b06269b6bed490ef4bbc9e568cda8560ce1b36ad5216d2b70a8f9` |
| `release-manifest.json` | 928182905 | 1,602,234 | `2736ecf1e4afa2e4e4ab5f8f0bb99cab69fb9bb119b8c37dafe147b79a05162d` |
| `SHA256SUMS` | 928183093 | 207 | `446784bc755d124bd442bee2e7617fc6e49ed62e8770eabc50dfdf0a0204440a` |

## 0.179.0 r2 RC1

2026-12-18 发布并在同一 Tag 更新的私有 Windows x64 测试版，内置 Codex **0.179.0**、Google Antigravity CLI **1.6.0**。[发布与下载](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.179.0-portable.2-rc.1) · [Windows 只读预检](https://github.com/rileyaaa/AI-Portable/actions/runs/50259553416) · [换包与三件回读](https://github.com/rileyaaa/AI-Portable/actions/runs/50260520112) · [环境核验](../environment-audit.md)

该版本下载时选下列三件标准名称资产，**不要混用 `.previous-91638db1`**。使用 `Get-FileHash -Algorithm SHA256` 与本次 `SHA256SUMS` 核对。GitHub 自动生成的源码 ZIP 不是便携发行包。

| 当前标准文件 | 资产 ID | 字节 | SHA-256 |
|---|---:|---:|---|
| `AI-Portable-v0.179.0-portable.2-rc.1-windows-x64.zip` | 900232425 | 634,485,980 | `4dc970e0c1aab24517e45676b8265365e60ca9f724ce633391ccede32e14491a` |
| `release-manifest.json` | 900234596 | 1,602,234 | `cb1d476138e8c703739db50355db0799f0ad5cfe8cabaeb2118adfe0f530466e` |
| `SHA256SUMS` | 900234813 | 207 | `68a7d2b520caa177b8191cb884f788d7fc451070f9b1ea18d196b5c237099c29` |

更换后的产品来源为 [`bdd2b0e6`](https://github.com/rileyaaa/AI-Portable/commit/bdd2b0e685f4caac5d25f821d8877d13ba0641de)，完整文件 **8,726**，实际文件映射 SHA-256 `404dc2664e2df811b7fb160cb43c400c2e49d9246cd91d0e7c33b91d968cbd72`；清洁包库存规则 pin 和实际文件映射是不同摘要。Release ID `487513976` 与原 [Tag 提交 `ef5c9a4a`](https://github.com/rileyaaa/AI-Portable/commit/ef5c9a4ac61e630b03c69add299993efc2192e55) 不变。Tag 对应历史确认入口，实际包源以当前清单的 `source_commit` 为准。

原发版 [#50244979907](https://github.com/rileyaaa/AI-Portable/actions/runs/50244979907) 以 [`5072c018`](https://github.com/rileyaaa/AI-Portable/commit/5072c01879bb18cd3301c51a718e03d15c4a87ec) 打包 8,725 文件，[当时的发版模板](v0.179.0-portable.2-rc.1.md) 留存作历史。原三件按同 ID 和原内容保留，只改成以下备份名。旧第 5 项换包与回退入口已退役，保留以下备份和原始证据。若以后需要恢复历史资产，应另行核对并由所有者授权；现行 03 只创建未存在的新 RC，不自动替换或回退。

| 原版回退文件 | 原资产 ID | 字节 | SHA-256 |
|---|---:|---:|---|
| `AI-Portable-v0.179.0-portable.2-rc.1-windows-x64.zip.previous-91638db1` | 899838702 | 634,478,602 | `91638db1c13e467a47eaca00b97585907438fe87ba37491a55e2a9b5ee5b8f3f` |
| `release-manifest.json.previous-91638db1` | 899842105 | 1,602,086 | `08372a6e5a1d928c99e05c43c14a2c2b231efd0916b79fceaa6f48a1c3862964` |
| `SHA256SUMS.previous-91638db1` | 899842264 | 207 | `3a4e29086809dfb01edfc61cc95157fa88bf00b737412648c20465abb72569ee` |

独立的 0.177.3 R1／旧 R2 未变动。现行 ZIP 新增 Google 的同机同 Windows 用户单文件备份。真 Windows 已验证在删除拋弃式来源目录后还原仅携带的一份加密文件，以及不覆盖已有登录（合成登录样本）。真人 Google 登录后的续用、跨机器／跨账号迁移，以及聊天输入或斜线重影仍未验证。

## 较早版本

- [AI Portable 0.177.3 r2 RC1](v0.177.3-portable.2-rc.1.md)：[发布](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.177.3-portable.2-rc.1) · [发布核验 50117937603](https://github.com/rileyaaa/AI-Portable/actions/runs/50117937603) · [发版前 Windows 验证 50106651716](https://github.com/rileyaaa/AI-Portable/actions/runs/50106651716) · [早期预检 50095499932](https://github.com/rileyaaa/AI-Portable/actions/runs/50095499932)
- [AI Portable 0.177.3 r1 RC1](v0.177.3-portable.1-rc.1.md)：[发布](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.177.3-portable.1-rc.1) · 定向核验 `49451487942` 是此前已清理的运行；保留版本说明与原资产
- 较早的 Codex Portable 归档：[0.172.0 r2](v0.172.0-portable.2.md) · [0.172.0 r3](v0.172.0-portable.3.md) · [0.172.0 r4](v0.172.0-portable.4.md)

发布和检查的职责不同：验证通过不是新的发布授权。历次测试的范围及未验证事项见 [开发记录](../development.md)。
