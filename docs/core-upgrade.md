# Codex／Antigravity 稳定版升级

在私有仓库打开 [6. 检查并验证 Codex／Antigravity 稳定版候选](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml)，选 **Run workflow**、分支 **main**。日常保持 **profile = check**，两个版本都留空。不需要 Token、Google 授权码或上传已有包。

可填稳定版 X.Y.Z 锁定候选：Codex 必须是 OpenAI 已正式发布的稳定版；Google 必须等于官方 Windows x64 稳定通道当前值，不从版本号猜旧下载地址和校验值。两边都拒绝 alpha／beta／RC／降级。同版本的官方文件或摘要被换掉也会停止。

| 运行结果 | 怎么做 |
|---|---|
| Summary 显示 **noop**、Windows skipped | 两个核心都已是所选官方稳定版。没拉二进制、没开 Windows、没入库或发布。不用再做什么。 |
| **upgrade**，Windows 与收据均通过 | 只创建隔离候选。ZIP 不上传、不替换已发版本。核对版本、基线、候选源码、包校验及未测项。下载唯一的去敏摘要收据 **ai-core-upgrade-receipt.json**；要采用时，先明确批准入库。 |
| Linux 或 Windows 失败 | 看第一条失败是官方版本／SHA／架构，还是 Windows 启动、代理、清理、兼容。失败不签发完整收据、不更新核心或发布；修原因后再开新 Run。 |

只在专门验证此工作流的 Windows 路径且两个官方版本未变化时选 **baseline-test**，版本同样留空。它用已锁定的真实官方核心跑一次原生 Windows，不虚构有升级；不是日常检查。

## 验证边界

- 真 Windows：完整包移到中文路径、两个包内原版、隔离检查、双开、最小 Chromium／Node／Python 验证。覆盖 Codex loopback 模型请求、Google 本机代理握手，实际清理 BAT 的 work=Y / plugins=N / skills=N 取消与确认，凭证占位、保留项和 PS1 不动。重新核对 ZIP、manifest、SHA256SUMS。
- 设置加载、子进程收到值、原版实际消费分开记录；有新增或修改环境变量但未观察到实际效果，则不能通过。Google 真 OAuth、凭证二次按 2、登录后打字和斜杠重影、真账号模型／思考强度，未被 CI 验收。
- 未变更的浏览器和共用工具只核成员完整性与最小原生启动；工具／浏览器另升级时做对应专项，不混进核心候选。

## 采用候选、发布或回退

1. **先批准入库**。第 6 项仅有读取权限。按收据的基线、固定官方来源和摘要，在干净检出重建候选，复核改动、候选 SHA、LFS 对象及包校验。经批准后才上传并读回确切 LFS 对象，再将两核心、对应适配器和核准后的新库存摘要原子纳入正式提交。第 3 项不能替代双核心验收。
2. **再单独批准发布**。默认新 Tag；先将第 1 项绑定到新提交和本次验证，确认不会覆盖已有 Tag／Release。第 6 项不会触发第 1 项或拿旧 Actions 结果当授权。把去敏收据保存到私库的 [版本记录](releases/README.md) 所在目录，作为可审计、可重建输入；需要时用固定来源重新验。发布后再回读三份正式资产及旧资产。
3. **回退**：未入库的候选不用回退；已入库的修订按先前核准的提交和 LFS 恢复，不重写历史。新版发布后仍可使用此前 Tag 的 ZIP；第 5 项只适用于已有同 Tag RC 的备份，不能用来回退任意新版。详见 [维护与发版](maintenance.md)。

不要把 ZIP、原始运行日志、登入文件或代理凭证放进仓库、收据或公开附件。
