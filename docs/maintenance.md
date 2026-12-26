# GitHub Actions 升级与发版指南

日常维护只运行一次 [01 · 自动维护与发版](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml)。点 **Run workflow**，选 `main`，把默认的 `check` 改为 **`maintain`**，两个版本框留空，公开发布框不勾。结束后点开这次运行的 **Summary**，看有没有入库提交和待发标签。

四个入口都由人手动启动。没有定时任务，也不会因提交代码、合并或推送标签而启动。写入只影响仓库，不会升级电脑上已经解压的程序。

## 按目标选流程

| 想做什么 | 入口与选项 | 成功后会发生什么 |
| --- | --- | --- |
| 只查双核心有没有新版 | [01](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml) → `check` | 有升级或已审核适配时才验候选，不写库 |
| 更新仓库，先不发包 | 01 → `maintain` | 查双核心、刷新 Cherry、查工具与依赖、验 Windows 整包，有变化才提交 |
| 发现新版就升级并发包 | 01 → `release` | 核心或已审核适配有变化才验收、入库并自动调用 03。沿用现有 Cherry 目录 |
| 版本不变，改了文档、测试或 AC，准备发包 | 01 → `revalidate` | 复验当前锁定包，只提交新收据。成功后用 03 |
| 只核对当前版本与上游 | 01 → `baseline-test` | 只读验原版，发现待升级核心会停止 |
| 排查 Windows、工具或技能问题 | [02 · Windows 验证与工具检查](https://github.com/rileyaaa/AI-Portable/actions/workflows/r3-windows.yml) | 默认 `full`，其他范围见下表。不写库，不产生发版收据 |
| 已经有可发布的入库提交 | [03 · 发布已验收版本](https://github.com/rileyaaa/AI-Portable/actions/workflows/owner-preview.yml) | 从该提交重建并发布 RC，首次发布和中断后重试共用此入口 |
| 只更新模型查询脚本 | [04 · 更新 Cherry 模型目录](https://github.com/rileyaaa/AI-Portable/actions/workflows/update-cherry-models.yml) | 没有选项。校验模型目录、别名及脚本语法，有变化只提交该 BAT |

**不用按编号跑一遍。** `release` 遇到没有升级的情况会正常结束。已验收的包要发布，直接用 03。元数据或维护文件改动导致主线前进时，按下面的同版本流程操作。

## 同版本发布示例 · R3 RC1

适用于 [R3 首版说明](releases/v0.180.0-portable.3-rc.1.md) 对应的 Codex 0.180.0 和 Antigravity 1.6.4。先在 [Releases](https://github.com/rileyaaa/AI-Portable/releases) 和 [Tags](https://github.com/rileyaaa/AI-Portable/tags) 确认没有同名草稿、发行或标签。以后以当次摘要为准，不复用示例标签。

1. 由仓库所有者打开 [01](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml)，点 **Run workflow**，分支选 `main`。设 `profile = revalidate`，`codex_version` 和 `google_version` 留空，`public_release` 关闭。
2. 等 **Windows 整包验收**、**复核并按需入库** 和 **本轮结果** 全部成功。Summary 应明确显示新收据已入库，并列出完整标签 `v0.180.0-portable.3-rc.1`。复制标签，核对摘要中的入库提交仍为 [main 顶端](https://github.com/rileyaaa/AI-Portable/commits/main)。验收运行启动时的 SHA 是它的父提交。
3. 中间不要再修改文档、跑 04 或推送其他提交。打开 [03](https://github.com/rileyaaa/AI-Portable/actions/workflows/owner-preview.yml)，分支选 `main`，`release_tag` 粘贴完整标签，勾选 `authorized`。按下表决定 `public_release`，然后运行。
4. 查看 03 的 Summary 中的发布链接、说明和 ZIP 摘要。打开对应的 **Pre-release**，应有 Windows x64 ZIP、`release-manifest.json` 和 `SHA256SUMS` 三件上传资产。GitHub 自动生成的 Source code 不算在内。RC 不设为 Latest。

如果第 1 步检测到上游新版本，复验会停止。想采用新版就改用 `maintain`，按新摘要决定何时发布。若只是想测仓库原样，选 02 的 `full`。不要用旧收据强发，也不要拿一次 `check` 或 02 的成功记录替代入库。

## 仓库和参数怎么设

| 仓库与操作 | `public_release` | 还要满足什么 |
| --- | --- | --- |
| 任意仓库的检查、维护或复验 | 关闭 | 公开库的主线和写入的文件也公开可见 |
| 私库执行 01 的 `release` 或手动 03 | 关闭 | 只允许所有者可读的私库，手动 03 还要勾 `authorized` |
| 公开库执行 01 的 `release` 或手动 03 | 有完整 ZIP 和随附组件的公开再分发权才勾 | 手动 03 还要勾 `authorized`。只供自己使用时应先确认仓库已为私有 |

- 在 **Settings → Actions → General** 确认启用 Actions，允许工作流引用的 GitHub 官方 checkout、upload-artifact 和 download-artifact。确认 Windows、Ubuntu 运行器及 Git LFS 存储和流量可用。
- 作业使用 GitHub 自动签发的令牌。无需配置个人令牌、Google 登录或模型密钥，也不必把全仓库的默认权限调成可写。入库时规则需允许指定作业写 `main`，发布时需允许创建标签和 Release。工作流不会绕过分支保护或自动切换可见性。
- 写入流程限原仓库所有者从 `main` 新开运行。版本一般留空，指定时只填 `X.Y.Z`，不加 `v`。Codex 可指定不低于现版的官方稳定版本，Google 必须匹配实时 Windows 稳定通道。拒绝同版本换包。
- `maintain` 即使核心未更新也验整包。工具、浏览器配对、Python 依赖和技能的新版进入报告，涉及兼容性或分发权的替换仍需审核。Cherry 保留已审核的家族规则。只有目录变化时不会生成新的待发标签。

## 02 的 scope 怎么选

| scope | 检查内容 |
| --- | --- |
| `full` | 仓库整包、真实 BAT、双开、代理、三种审批、清理、浏览器、工具和跨盘 |
| `profiles` | 模型、配置、三种审批模式和清理后 MCP 保留 |
| `remaining` | PDF 21 项、启动入口 8 项、IPv4/IPv6 SOCKS 3 项、PyInstaller 1 项。另 1 项只适用非 Windows，其他跳过判失败 |
| `versions` | 只读查询工具和 Python 依赖版本，不换包 |
| `tools` | 在临时目录试验受审的 ADB、浏览器与 Playwright 配对 |
| `extensions` | 随包技能、扩展适配器、指令安装和本地 MCP 配置 |
| `relocation` | 在两个真实 NTFS 卷之间搬移并校验整包 |

## 发布说明怎么维护

- **普通软件升级不用写文案。** 03 比较上一次已发布 RC 标签下的核心清单，只列发生变化的 Codex 或 Antigravity 版本。两者没变就如实说明。无法读取上一版时只报告收据能证明的本次入库变化。
- **重构、修复或迁移有变化时**，在复验前提交 `docs/releases/<完整标签>.md`。参考 [R3 示例](releases/v0.180.0-portable.3-rc.1.md)，第一行写 `<!-- codex=0.180.0 google=1.6.4 -->`，替换成目标版本，正文写用户能感知的改动和操作。只读取与标签同名的文件，版本不符或正文空白会在建草稿前停止。
- 脚本自动附下载文件名、版本、文件数、摘要、源码与运行链接。无需手填哈希。若同一版本已发布，改说明文件或重新验收都不能覆盖它。

## 看懂结果与恢复

| 现象 | 处理 |
| --- | --- |
| 显示 `noop` 或很多灰色步骤 | `check` 和 `release` 没有升级时跳过构建。02 仅跑所选范围。03 整个作业跳过时核对所有者、分支和两个确认框，未见发布链接要检查 Releases |
| 工具查询有警告或 Cherry 为 `held` | 对应原件保留，查看具体来源。用 02 的 `versions` 或 04 单独复核，后者可能写主线 |
| 来源、参数、包锁或 Windows 测试失败 | 找第一个红色步骤，对照[参数取舍](configuration-audit.md)和[测试记录](testing.md)。修好后从最新 main 点 **Run workflow**，旧任务的 **Re-run** 仍用旧提交 |
| 入库失败、主线已变化 | 先查主线、LFS、可见性和仓库规则。确认实际已写入哪些内容，再从新 main 启动。改变包内容时需要正常升级与审核 |
| 上传中断或摘要不符 | 查同名草稿、标签和三件资产。都不存在且 main 仍指向验收提交，才可重试 03。有任何同名记录先保留现场核对，禁止盲目覆盖 |

[升级校验细节](core-upgrade.md) · [组件与审核范围](tools.md) · [历史流程与保留依据](actions-history.md) · [版本及回退记录](releases/README.md)
