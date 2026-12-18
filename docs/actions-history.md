# Actions 历史归档

2026-12-18 最后一次完整盘点：**333** 条 Actions 运行与 **7** 份有效工件。逐项核对下面 **12** 条均已结束、无附件，且失败只属于已被后续证据覆盖的夹具／测试前置，不是正式发布、验收母本或者独有故障。这里既是固定的删选理由，也可打开每条 GitHub 记录单独查看。列在这里不代表已经删除。

## 所有者的单一操作

在私库 [第 6 项](https://github.com/rileyaaa/AI-Portable/actions/workflows/archive-actions-history.yml) 选择 `main`。默认 `mode=preview` 只核对名单、查现有工件与保留证据，不删除。若确认清理，直接选 `mode=delete` 并勾选 `confirm_delete`，同一次运行会先完成自己的只读预检，只有证据一致才开始逐条删。不需要先手动再跑一次 preview。

此入口只能由拥有者手动运行，不接受输入 run ID，也不会遍历删除其余历史。精确核对工作流、提交、尝试号、状态和零附件；每一笔只在 GitHub 响应删除且随后查询为不存在时才记为已删除。中途异常会停住、保留其它记录并给出实删数。不上传、打包、发布或变更可见性。若愿意用 GitHub 手动处理，进入每条 run 右上角 `⋯ → Delete workflow run → Yes`。

## 可删的固定试跑

| 试跑 | 不需要保留的原因 | 保留的后继证据 |
|---|---|---|
| [#49821529688](https://github.com/rileyaaa/AI-Portable/actions/runs/49821529688) | 一次性等效树夹具的启动器 pin 不符；后续修正 pin 并拿到等效树收据。 | [#49821840146](https://github.com/rileyaaa/AI-Portable/actions/runs/49821840146) |
| [#49825460071](https://github.com/rileyaaa/AI-Portable/actions/runs/49825460071) | 一次性单元测试目录漏了固定 CLI 清单；补文件后原候选不改、87 个单测通过。 | [#49825687754](https://github.com/rileyaaa/AI-Portable/actions/runs/49825687754) |
| [#49863296477](https://github.com/rileyaaa/AI-Portable/actions/runs/49863296477) | 显示验证夹具未建出测试项目目录，缺 theme.fixture 输出；后续颜色与显示模式分离实测通过。 | [#49863941341](https://github.com/rileyaaa/AI-Portable/actions/runs/49863941341) |
| [#49863558739](https://github.com/rileyaaa/AI-Portable/actions/runs/49863558739) | 过渡显示夹具尚未给出正确原位/默认标记；后续同项 Windows BAT 夹具通过。 | [#49863941341](https://github.com/rileyaaa/AI-Portable/actions/runs/49863941341) |
| [#49920388142](https://github.com/rileyaaa/AI-Portable/actions/runs/49920388142) | 旧 Cloud 子菜单路径没到可编辑区域；后续按实际可见选择验证。 | [#49920577301](https://github.com/rileyaaa/AI-Portable/actions/runs/49920577301) |
| [#49939749720](https://github.com/rileyaaa/AI-Portable/actions/runs/49939749720) | 手动夹具误找不随包发送的旧模式启动器；后续用实际启动入口通过。 | [#49939849250](https://github.com/rileyaaa/AI-Portable/actions/runs/49939849250) |
| [#49948470831](https://github.com/rileyaaa/AI-Portable/actions/runs/49948470831) | 稀疏 checkout 漏包内 Console 观察脚本；补入后续调用及 Windows 对照已保留。 | [#49948659817](https://github.com/rileyaaa/AI-Portable/actions/runs/49948659817) |
| [#49950656387](https://github.com/rileyaaa/AI-Portable/actions/runs/49950656387) | 初次对照未命中切换前情境；后续标准离线 BAT 覆盖拒绝及更正原账户选择。 | [#49950867420](https://github.com/rileyaaa/AI-Portable/actions/runs/49950867420) |
| [#49951880283](https://github.com/rileyaaa/AI-Portable/actions/runs/49951880283) | 浅层 checkout 无 HEAD^，未跑到整包目标；同项 Windows 整包验证后续通过。 | [#49952017710](https://github.com/rileyaaa/AI-Portable/actions/runs/49952017710) |
| [#50223886385](https://github.com/rileyaaa/AI-Portable/actions/runs/50223886385) | 早期子进程调用夹具未跑通；后续同一作用域实测收据已保存。 | [#50226620229](https://github.com/rileyaaa/AI-Portable/actions/runs/50226620229) |
| [#50257552285](https://github.com/rileyaaa/AI-Portable/actions/runs/50257552285) | 旧收据的步骤名称比对错误；按三个真实步骤修正并在正式预检通过。 | [#50259553416](https://github.com/rileyaaa/AI-Portable/actions/runs/50259553416) |
| [#50258212133](https://github.com/rileyaaa/AI-Portable/actions/runs/50258212133) | 稀疏检出漏了固定的 workflow 自检文件；正式预检同步骤已通过。 | [#50259553416](https://github.com/rileyaaa/AI-Portable/actions/runs/50259553416) |

## 保留

- 发布、替换、恢复链：[#50244979907](https://github.com/rileyaaa/AI-Portable/actions/runs/50244979907)、[#50260520112](https://github.com/rileyaaa/AI-Portable/actions/runs/50260520112)、[#50259553416](https://github.com/rileyaaa/AI-Portable/actions/runs/50259553416)、[#50251555883](https://github.com/rileyaaa/AI-Portable/actions/runs/50251555883)，以及旧 R1／R2 的现有发布资产和 [版本记录](releases/README.md)。
- 已验母本和发布依赖：[#50226943303](https://github.com/rileyaaa/AI-Portable/actions/runs/50226943303)、[#50228116860](https://github.com/rileyaaa/AI-Portable/actions/runs/50228116860)、[#50117937603](https://github.com/rileyaaa/AI-Portable/actions/runs/50117937603)、[#50106651716](https://github.com/rileyaaa/AI-Portable/actions/runs/50106651716)、[#50095499932](https://github.com/rileyaaa/AI-Portable/actions/runs/50095499932)，现有独立校验／回归证明及所有有效工件。
- 独有失败证据保留，包括 [历史发版 403 #50242170621](https://github.com/rileyaaa/AI-Portable/actions/runs/50242170621)、[#50214533290](https://github.com/rileyaaa/AI-Portable/actions/runs/50214533290) 双核心推送失败、[#50202907724](https://github.com/rileyaaa/AI-Portable/actions/runs/50202907724) 旧批量入口实际停在第七项。未判定、仍在执行或有附件的运行也不删。旧按时间扫描并删除全历史的入口不恢复。

此归档不改变已发布的 ZIP、清单、SHA 或回退资产。实际删前后计数和逐件回读见第 6 项的执行日志。
