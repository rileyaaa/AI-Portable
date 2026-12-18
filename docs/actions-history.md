# Actions 历史范围清理

2026-12-18：第一轮由所有者手动运行 [#50264596568](https://github.com/rileyaaa/AI-Portable/actions/runs/50264596568)，已核实删除 12 条；333 条加这次运行、再减 12，留下 **322 条**（199 成功、123 失败，均已结束）。当前要求是移除不影响以后打包、换包或必要工件的所有已结束记录；不是仅删失败，也不是无条件删光。

所有者第二轮 [#50266011213](https://github.com/rileyaaa/AI-Portable/actions/runs/50266011213) 的只读预检通过。第二批 DELETE 返回成功后，GitHub 的分页短暂出现不一样的总数，旧版停止继续写入。完整三页复查证实 **72 条** 已经删除，余 **251 条**，七份工件及三份 Release 与 Tag 保持原样。现在可继续处理 **247 条**（未完成的 246 条、加上一条已结束的上轮清理记录），不用重删已不存在的 ID。

## 本次续清：可删 247 条、保留 4 条

| 保留记录 | 原因 |
|---|---|
| [#50226943303](https://github.com/rileyaaa/AI-Portable/actions/runs/50226943303) | 第 1 项的固定原包 Windows 收据，正式打包控制脚本会查询。 |
| [#50251555883](https://github.com/rileyaaa/AI-Portable/actions/runs/50251555883) | 第 5 项的固定 Windows 恢复候选验收，换包预检会查询。 |
| [#50210417621](https://github.com/rileyaaa/AI-Portable/actions/runs/50210417621)、[#50212127670](https://github.com/rileyaaa/AI-Portable/actions/runs/50212127670) | 两份有效且不同的早期候选工件，各含项目 source、一次性候选差异 patch 和整包收据；保留原工件。两条运行虽不是全绿，但并非普通失败日志。 |

原发版、换包、只读预检编号仍在 [版本记录](releases/README.md) 和 [开发记录](development.md)。它们不被现行打包、换包或回退作为 runtime 输入。可删对应 Actions 日志，删除后旧记录链接不可再打开；Git 提交、Release、Tag、ZIP、manifest、SHA256SUMS 与备份资产不动。第 5 项回退核对的是现有 Release 资产和 Tag，并不查询原换包 run。

七份现存 Actions 工件中，`17147167058`、`17141179395` 的内部 manifest 和 SHA256SUMS 与正式旧 R2 逐位元相同；`17137360112`、`17136578652` 是同一完整文件映射的旧中间收据，不参与当前流程。它们的 Actions 副本可随记录删除。一份无可见 run 归属的工件 `16687674486` 不单独处理；清理前后核对它和两份候选工件。若发现不在审核范围的有效工件，流程停止、保留原状态待判断。

## 所有者只需运行一次

从私库 [第 6 项](https://github.com/rileyaaa/AI-Portable/actions/workflows/archive-actions-history.yml) 选择 `main`、`mode=delete`、勾选 `confirm_delete`。默认 `preview` 仍是纯只读。选择 `delete` 的同一次运行会先只读完整分页，核对精确 ID 集合、四项保留、工件和仓库身份，随后按小批低速逐条处理并复查整个分页结果；不需先手动另跑预览。

- GitHub 会随 run 删除其关联工件和日志，不能恢复。使用的是 [GitHub 官方删除运行端点](https://docs.github.com/en/rest/actions/workflow-runs#delete-a-workflow-run)；只有遇到正式限流响应及明示等待才按 [GitHub 的限流规则](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) 等待一次，不换出口。
- 不会取消、修改或删正在运行／排队的其它 run，不会处理别的仓库、任何 Release 或 Tag。发现真实的范围外记录变化、队列、未核验工件、权限或回读错误时停止。只有刚收到 204 的本批范围内、分页计数尚不一致时才作有限次数的只读复查；期间不再发送 DELETE。日志给出实证已删及未核实/剩余清单；修明问题后可新开第 6 项接续，重新盘点后只处理当时仍存在且符合条件的记录。
- 以本次续清前盘点预计再删除 247 条；新的清理记录本身运行中不能删。成功时通常剩 **四个保留记录加本次清理记录**。如不想留本次记录，等待成功后，在该次 run 右上角 `⋯ → Delete workflow run → Yes` 删除最后这条清理记录；[GitHub 只允许删除已结束或超过两周的运行](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/delete-a-workflow-run)。实际结果以 API 回读为准。
