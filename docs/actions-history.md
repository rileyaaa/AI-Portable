# Actions 历史归档（已结束）

2026-12-18 最终从 GitHub API 回读：**4 条 Actions 运行、3 份工件**，没有额外成功、失败或清理运行。全库历史删除是所有者手动操作，未代触发。仓库仍为私有并可继续手动维护。

- 最早 333 条，第一次已核对删除 12 条（含当次运行后留下 322 条）；第二次在第二批回读遇 GitHub 分页数量短暂不一致，实证已删 72 条（含当次运行后留下 251 条）。最后完整读取时只剩下面的四条，247 条续清候选和清理运行本身均已不存在。已删除的最后清理运行无法再读取作业日志，不另声称有其成功日志。
- 三份剩余工件：两个独立的候选 patch（IDs `17190170084`、`17189676541`），以及无可见 run 归属的 `16687674486`。四份已证可由旧 R2 正式校验或同一文件映射代替的工件已不在清单中；这不是 Release 资产丢失。
- 一次性历史清理入口与其脚本／测试已退役，不要再运行。需回看清理规则可读[退役前的文件](https://github.com/rileyaaa/AI-Portable/blob/edf9d5f64bf3d0d70b7d53babc4f4ee04d068ca5/.github/maintenance/archive-action-runs.py)；现在没有自动、周期性或批量历史清理。

## 四个有实质依赖或独立工件的运行

| 运行 | 保留原因 |
|---|---|
| [#50226943303](https://github.com/rileyaaa/AI-Portable/actions/runs/50226943303) | 第 1 项需要的原包 Windows 固定收据。 |
| [#50251555883](https://github.com/rileyaaa/AI-Portable/actions/runs/50251555883) | 第 5 项需要的 Windows 候选验收。 |
| [#50210417621](https://github.com/rileyaaa/AI-Portable/actions/runs/50210417621)、[#50212127670](https://github.com/rileyaaa/AI-Portable/actions/runs/50212127670) | 两份独立的早期候选工件；各自包含来源、差异 patch 和整包收据，并非普通失败日志。 |

历史清理没有改变 [现行正式包及其旧文件回退组](releases/README.md)，或 0.177.3 R1／旧 R2 的 Release、Tag 和各资产。过去记录中的 Actions 链接可能因本轮清理已无法打开；仍可依已存的文件摘要、打包源 Git 提交和正式发布资产核对。日常手动入口见[维护与发版](maintenance.md)。
