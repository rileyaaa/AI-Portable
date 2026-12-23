# Codex 和 Antigravity 稳定版升级

在 [第 6 号工作流](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml) 选择 **Run workflow**，分支选 `main`，`profile` 选 **release**，两个版本框留空。仓库所有者手动启动一次即可。如果两个核心都已是最新稳定版，工作流在 Linux 检查后结束。

| 模式 | 有新版时的操作 |
|---|---|
| `release` | Windows 验证 → 重新生成同一候选 → LFS 上传和独立回读 → 提交 main → 调用第 1 项干净重建并发布私有 RC |
| `check`（默认） | 只验证并上传摘要收据，不改仓库和 Release |
| `baseline-test` | 仅测试已锁版本，如发现有更新则停止 |

如需固定版本，请填写正式的 X.Y.Z。Google 必须匹配 Windows x64 当前稳定通道。拒绝降级、预览核心和相同版本下的资产变更。

## 验证边界

- 真 Windows：完整包移到中文路径、两个包内原版、隔离检查、双开、最小 Chromium／Node／Python 验证。覆盖 Codex loopback 模型请求、Google 本机代理握手，实际清理 BAT 的 work=Y / plugins=N / skills=N 取消与确认，凭证占位、保留项和 PS1 不动。重新核对 ZIP、manifest、SHA256SUMS。
- 设置加载、子进程收到值、原版实际消费分开记录；有新增或修改环境变量但未观察到实际效果，则不能通过。Google 真 OAuth、凭证二次按 2、登录后打字和斜杠重影、真账号模型／思考强度，未被 CI 验收。
- 未变更的浏览器和共用工具只核成员完整性与最小原生启动；工具／浏览器另升级时做对应专项，不混进核心候选。

## 入库和发布

- Codex 模拟请求在本机检查模型、认证和两类自定义请求头。Google 验证代理握手。静态引用和默认值校验无法证明每一个可选设置在真实账号下都生效。
- 仅在 Windows 全部通过后，独立任务重新下载固定来源，逐文件核对并重建同一候选提交。确认 LFS 字节、源码和基线一致后，一次快进提交核心、适配器、库存摘要及 `ci/ai-upgrade/accepted.json`。如果 main 前进，重新运行第 6 项。
- 第 1 项从新提交全量检出，按 R2 规格重建。ZIP 必须与验收时逐字节一致，清单记录正式来源。仅上传 Windows x64 ZIP、`release-manifest.json`、`SHA256SUMS`，在草稿中回读三件资产，通过后才公布为私有预发布，不标 Latest。
- Codex 更新时新标签为 `v<版本>-portable.2-rc.1`，只有 Google 更新时递增 RC 序号。已有同名草稿、标签或发布一律停止。入库后如发布失败，先查看错误和草稿。若 main 仍为原入库提交且没有同名记录，可手动在第 1 项填写完整标签并确认授权补发。旧版本原样保留。
