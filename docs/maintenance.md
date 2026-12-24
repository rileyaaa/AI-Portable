# Actions 使用指南

所有入口都在 `main` 手动运行。日常升级只需打开 [01 · 双核心升级与发版](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml)。不切换仓库可见性，不覆盖旧标签或旧资产。

| 入口 | 什么时候用 | 对仓库的影响 |
|---|---|---|
| [01 · 双核心升级与发版](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml) | 留空两个版本框查稳定版。默认 `check`，选 `release` 完成验证、入库和发布，选 `baseline-test` 验现版 | 只有 `release` 写 main 和发布预发布版。无新核心且没有待采用变更时结束 |
| [02 · Windows 验证与工具检查](https://github.com/rileyaaa/AI-Portable/actions/workflows/r3-windows.yml) | `full` 整包、`profiles` 配置、`tools` 工具候选、`extensions` 技能与扩展、`versions` 版本、`relocation` 跨盘 | 只读 |
| [03 · 补发已验收版本](https://github.com/rileyaaa/AI-Portable/actions/workflows/owner-preview.yml) | 01 已入库但未发布，且 main 仍在对应提交，填写完整标签并勾选 authorized | 仅补发。已有同名草稿、标签或 Release 时停止 |
| [04 · 更新 Cherry 模型目录](https://github.com/rileyaaa/AI-Portable/actions/workflows/update-cherry-models.yml) | 单独刷新模型查询 BAT | 有变化时更新 main，不发版 |

## 日常核对

- 运行 02 的 `versions` 后，摘要列出仓库锁定值、上游值、候选和未核实项。Python 同系列补丁与跨系列分开，浏览器和 Playwright 需配套验证。Python 依赖另列暂缓升级和无法验证的项目。查询失败的来源不会计入已核实。
- 运行 02 的 `full` 后，按提交号和 ZIP 摘要核对各专项结果。单项通过不能代替整轮结论，检查步骤跳过时先确认选择的范围。
- R3 过渡期的打包清单由[已入库运行库记录](../ci/ai-upgrade/r3-runtime-adoption.json)与[其余文件变更](../ci/ai-release/r3-package-delta.json)合并。前者保留原始记录，后者只列其余路径。两份记录都不进入 ZIP。变更需复核旧值和新值，打包器验证合并摘要，再核对整包基线。正式轮换整包锁后，后续构建使用新锁。

## 私有与公开发版

- 私有仓库保持 `public_release` 关闭。仍检查所有者和其他读取者。
- 公开仓库的 01 发布及 03 补发均须勾选 `public_release`。这会向所有人提供完整的 Windows ZIP、清单和校验文件。勾选前须确认有权公开分发所有随包组件，包括 Google CLI 和浏览器。勾选不会授予许可。只做检查时无需勾选。
- 发布前、上传各文件前、公开草稿前均重新读取仓库可见性与 main。发现变化停止。核对 [升级细节](core-upgrade.md) 和 [组件清单](tools.md)。
- 旧版 R1/R2 验证、固定 Google 版本导入和特定旧 RC 同标签替换入口已退役。历史代码可从 [整理前的提交](https://github.com/rileyaaa/AI-Portable/tree/8e6a6f6933bd7794d7fbd0dae59ab14a2761e841/.github/workflows) 查阅。旧运行和发布记录保留。

## 已完成的 R3 工具接纳

[Windows #51534557573](https://github.com/rileyaaa/AI-Portable/actions/runs/51534557573) 已完成一次性 Node、CPython、Corepack 入库：Windows 验证 15/15，入库 7/7，源码 `df4bd8f`。原工作流已退役，历史控制脚本和固定验收记录仍可追溯，不应重复运行。

以后使用 01 的 `check`（有待采用修改时也会验证）或 02 的 `full`。01 的 `check` 只建本地候选并留下去敏 JSON 收据；不是 `release`，不会入库或发布。02 的全量检查不上传工件。新增发布必须另经所有者明确选择 01 的 `release` 或适用的 03；旧标签及资产不覆盖。真人账户认证、再次打开和聊天显示仍由真实用户验证。


## 非核心组件独立升级与回退

仍使用 02 的既有范围；`versions` 查官方稳定工具和 实际发包的 50 个 CPython 兼容 wheel（源码锁 49 项，打包时替换 HTTPX、Rich 并新增 Click），不安装；`tools` 从已核验的干净包分别验证 ADB、Chromium/Playwright 配对，检查允许改变的组件路径，再回到完全相同的原 ZIP 成员摘要。不会下载已采用的 Node/Python 再做重复升级，不在主线或用户目录上覆盖。只需查已选技能或扩展时使用 `extensions`。

维护者如要另审 Python 依赖或技能候选，沿现有 `tool/python-lock.py`、固定 wheel/技能清单与打包器在独立干净源码候选中构建。使用 [noncore-transaction.py](../ci/ai-upgrade/noncore-transaction.py) 指定组件、前后两份经核验的 ZIP 和 manifest 及各自 SHA-256；它拒绝非所属产品成员的变动，逐件核对两份真实清单，在独立测试树还原原 ZIP，最后再走 02 full。新版本、许可、锁或服务权限不合格时不入库；不会自动写 main，不操作用户安装，保留旧发行用于回退。三模式与用户 MCP 的最终原生验证也在 02 full 和 01 正式候选门槛里，不另开入口。
