# 历史工作流与验收记录

日常操作只看 [Actions 升级与发版指南](maintenance.md)。现行目录只有 [4 个工作流](../.github/workflows)。运行列表中的旧名称来自当时的提交，历史记录仍可见不代表入口还在。

## 已退役的入口

| 原用途 | 现在怎么处理 |
| --- | --- |
| 一次性导入或验证 Google、浏览器、Windows 运行库 | 双核心改用 01，工具评估用 02。保留锁文件和迁移测试 |
| 旧 Windows 验证、早期预检、原生登录试验 | 按 02 的范围选择。发布验收由 01 完成 |
| R2 换包、临时发布 | 保留[旧版资产和回退记录](releases/README.md)。R3 由 03 创建独立 RC，不覆盖旧资产 |
| 历史运行批量清理 | [旧清理脚本](https://github.com/rileyaaa/AI-Portable/blob/edf9d5f64bf3d0d70b7d53babc4f4ee04d068ca5/.github/maintenance/archive-action-runs.py)已退役，现有流程没有删除历史的权限 |

## 需要保留的依据

- [R3 运行库入库 #51534557573](https://github.com/rileyaaa/AI-Portable/actions/runs/51534557573) 对应 `df4bd8f`，Windows 15/15、入库 7/7。Node、CPython 和 Corepack 的[审核记录](../ci/ai-upgrade/r3-runtime-adoption.json)与[包差异](../ci/ai-release/r3-package-delta.json)说明首次 R3 过渡。
- [双核心维护 #51699525165](https://github.com/rileyaaa/AI-Portable/actions/runs/51699525165) 和 [同版本复验 #51742354768](https://github.com/rileyaaa/AI-Portable/actions/runs/51742354768) 记录了不同步骤。后续以 [main 收据](../ci/ai-upgrade/accepted.json) 及其对应的提交为准，详见[测试证据](testing.md)。
- [#50226943303](https://github.com/rileyaaa/AI-Portable/actions/runs/50226943303) 和 [#50251555883](https://github.com/rileyaaa/AI-Portable/actions/runs/50251555883) 分别是早期 Windows 原包及候选的固定校验依据。
- [#50210417621](https://github.com/rileyaaa/AI-Portable/actions/runs/50210417621) 和 [#50212127670](https://github.com/rileyaaa/AI-Portable/actions/runs/50212127670) 曾有独立的候选补丁和收据。2026-12-18 归档时记录的工件为 `17190170084`、`17189676541`，另有未确认归属的 `16687674486`。工件会过期，历史编号不保证现在仍可下载。

清理历史前先核对正在使用的收据、脚本引用、未完成的发布和独立工件。失败的运行也可能留有唯一证据。过期链接可按源码提交、文件摘要与正式发布资产交叉核对。
