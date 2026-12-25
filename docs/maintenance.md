# GitHub Actions 使用指南

**日常更新只开一次 [01 · 自动维护与发版](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml)。** 选择 **Run workflow → main → maintain**，两个版本框留空，保持 `public_release` 关闭，点击运行。公开库和私库的操作相同。结束后到本次运行的 **Summary** 查看结果。

四个入口均由人手动启动。没有定时、推送或合并触发器。只有 01 的 `release` 能在同轮调用 03。维护只更新仓库，已解压到个人电脑的程序和账号不受影响。

## 按目的选入口

| 目的 | 选择 | 结果 |
|---|---|---|
| 平时更新，暂不发包 | [01](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml) → `maintain` | 查双核心、刷新 Cherry、查工具与 Python 依赖、验 Windows 整包。必测项通过后自动写回已核准的变更。没有变化就不提交 |
| 先看能否升级 | 01 → `check`（默认） | 有新版或已审核的适配变更才构建和验证候选。只留摘要收据 |
| 本次升级就要发包 | 01 → `release` | 自动验双核心候选、入库、调用 03、核对并发布 RC。沿用仓库内的 Cherry 目录。没有待升级项时结束 |
| 同版本重新验收并保留可发母本 | 01 → `revalidate` | 不更新核心或 Cherry，不改库存锁；完整 Windows 整包及33项专项都通过才写单独的新收据。未创建 Release。 |
| 核对当前锁定核心与上游接口 | 01 → `baseline-test` | 只验原版本。若发现核心升级则停止。上游已有新版时，想单验仓库现状请用 02 |
| 改过启动器、配置、清理或打包代码 | [02 · Windows 验证与工具检查](https://github.com/rileyaaa/AI-Portable/actions/workflows/r3-windows.yml) → `full` | 从选定提交重新打包、测试，不写主线，不上传 ZIP |
| 已有 01 入库收据，现在要发包 | [03 · 补发已验收版本](https://github.com/rileyaaa/AI-Portable/actions/workflows/owner-preview.yml) | 填入 01 摘要给出的完整标签并勾选 `authorized`。要求 main 仍是那次入库提交，且没有同名草稿、标签或发布 |
| 只想更新模型查询 BAT | [04 · 更新 Cherry 模型目录](https://github.com/rileyaaa/AI-Portable/actions/workflows/update-cherry-models.yml) | 单独校验模型目录、别名与脚本语法。有变化只提交该 BAT |

**不需要先后跑 01、02、03、04。** 02 的专项适合缩小问题范围。需要核对模型、三种权限和清理保留时用 `profiles`，验证技能与扩展用 `extensions`；只补 PDF、AI 入口、IPv4/IPv6 SOCKS 和 PyInstaller 未逐项验收场景用 `remaining`（33 项必须通过，1 项仅非 Windows 的全形重定向案例允许跳过；其他跳过判失败）。跨两个真实 NTFS 卷用 `relocation`，仅查询工具和依赖版本用 `versions`，在临时目录试验已审核的 ADB、浏览器与 Playwright 配对用 `tools`。专项通过只证明该范围。

## 一次维护会做什么

1. 固定启动时的 main 提交，查询 Codex 和 Antigravity 的官方 Windows 稳定版。任一核心可单独更新。指定版本时用 X.Y.Z，Google 必须与当前稳定通道一致。拒绝预览版、降级以及同版本换包。
2. 在独立临时目录生成 Cherry 目录。仅更新数据和别名，保留人工审核的家族规则。并行查询工具与发包用的 Python wheel。来源缺失会在摘要标出，保留对应原件。
3. 在 Windows 重新核对来源，比较配置与命令行差异，验证干净 ZIP、首次隔离、三种权限、双开、代理、账号备份恢复、清理、MCP 和跨盘移动。即使核心没更新，`maintain` 也验整包。测试用模拟凭证，不登录真人账号。
4. 独立任务按固定上游版本重建变更，核对收据、文件和所需的 LFS 远端读回。若目录和核心都有变化，先生成独立的目录提交，再生成核心验收提交，最后一次快进 main。不会强推。没有变更不会产生空提交。
5. 查看摘要中的主线链接、待发标签和未核实项。只有双核心或已审核适配成功入库才会生成待发标签名。仅刷新目录不会产生可补发的新版本。

## 公开库和私库

- 写入由原仓库所有者在 main 手动启动。仓库需允许 Actions、相应运行器和 LFS，写入模式还需允许工作流令牌更新 main。分支保护、额度和权限仍然生效。工作流不会修改仓库可见性。
- **公开库的 main 变更对所有人可见**，包括入库的核心文件。仅做评估用 `check`。选择 `maintain` 允许写回 main，不会上传发行包。
- 公开库执行 01 的 `release` 或 03 时，需要确认有权公开分发完整 ZIP 及随附组件，并勾选 `public_release`。私库保持关闭，发布还要求只有所有者可读取仓库。发布路径不会覆盖旧标签或资产。

## 失败后怎么处理

| 看到的结果 | 下一步 |
|---|---|
| `noop` 或部分作业灰色跳过 | 对照所选模式。没有待升级项时 `check` 和 `release` 不启动 Windows。已维护入库、只差发布时用 03 |
| 上游暂时不可用 | 核心读取遇超时或指定的临时 HTTP 错误最多重试两次。独立查询出现警告时查对应摘要，可用 02 的 `versions` 或 04 复核 |
| 摘要、接口、配置语义或 Windows 验收不通过 | 查看第一个失败步骤。核对[参数取舍](configuration-audit.md)和[测试证据](testing.md)，修正后从最新 main 重新 **Run workflow**。重跑旧任务仍使用旧提交 |
| 无法确认入库 | 先核对 main、写入权限、LFS 和可见性。主线已前进时从新 main 启动，避免覆盖别人的提交 |
| 已入库，发布中断 | 先检查草稿、标签和三件资产。仅在 03 条件满足时补发。已有同名记录就保留现场核对，不自动删除或替换 |

## 已完成的 R3 工具接纳

[Windows #51534557573](https://github.com/rileyaaa/AI-Portable/actions/runs/51534557573) 已完成 Node、CPython、Corepack 的一次性入库。Windows 验证 15/15，入库 7/7，源码 `df4bd8f`。该临时入口已退役。[运行库记录](../ci/ai-upgrade/r3-runtime-adoption.json)与[其余变更](../ci/ai-release/r3-package-delta.json)共同约束首次 R3 过渡。后续按新库存锁校验。

共享运行库、浏览器配对、原生 wheel、技能及权限变更仍需审核来源、兼容性和再分发权。新版本只列入报告，不会自行替换。独立候选可用 [noncore-transaction.py](../ci/ai-upgrade/noncore-transaction.py) 比较变更前后 ZIP、清单和摘要，在测试目录恢复原件并执行 02 的 `full`。详见[组件清单](tools.md)、[升级校验细节](core-upgrade.md)和[已退役流程记录](actions-history.md)。
