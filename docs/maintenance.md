# AI Portable 维护与发版

仓库只维护 `main`。所有面向用户的入口都手动运行，正式发布另需所有者明确授权；不再用 push、schedule 或门铃自动启动。普通 Windows 验证不写仓库、上传包或调用发布。下列 R3 受审工具接纳是独立的仅所有者手动入口，验证成功才更新已准备的源文件，从不发布。

## 日常维护分类

| 任务 | 去哪里 |
| --- | --- |
| 双核心查新与候选 | [双核心升级](core-upgrade.md)先用 `check`，并查看来源、权限与结果。不要把检查当发布。 |
| 共用工具做候选 | [R3 Windows verification](../.github/workflows/r3-windows.yml) 选 `tools`。只测试有固定来源和摘要的候选，不写入 LFS 或打正式包。 |
| 技能、插件及 MCP | 同一只读入口选 `extensions`，在 Windows 验技能解析、合法绑定、共享适配及本地 MCP。手动 Cherry 查询目录不和它混用。 |
| 完整兼容性 | 同一入口选 `full`。只查配置和模型时选 `profiles`；旧发布格式或旧 Google 恢复仍用下表第 2 项。 |
| 纯净打包和发布 | 第 1 项只消费已验证、入库的精确来源；同标签回退另走第 5 项，不让普通验证进入写路径。 |

## 一次性的 R3 共用工具接纳

- [R3 - validate and adopt reviewed shared runtime](https://github.com/rileyaaa/AI-Portable/actions/workflows/r3-runtime-adoption.yml) 是固定来源的整包验证及入库，不是常设拉新或正式发布。仅私有仓库所有者从 `main` 启动、输入 `adopt-r3-runtime`，不使用旧 run 的重新执行。
- 第一段复现 Node 26.15.1、Python 3.14.11、Corepack 0.37.0；npm 11.21.3 的 1,927 个官方文件逐一比对，原样保留。用同一纯净 ZIP 验中文路径、两颗官方核心、普通配置、代理、浏览器、技能、实际清理及两个不同 NTFS 卷的迁移。只留下可对照的提交、清单、ZIP/manifest/SHA256SUMS 摘要；不留候选包附件。
- 只有全部成功，第二段才用同一批固定官方输入重建完全相同的 Git 提交，独立从 Git LFS 取回核验 Node，再以 fast-forward 更新 `main`。前置失败保持现状，不能把部分验证当作成功，也不触发发布。真人 Google 认证续用、聊天重影及线上实际模型／配额仍分别验证。

## 升级和发版手动启动

| 项目 | 何时使用 |
|---|---|
| [1. 纯净打包并发布私有 RC](../.github/workflows/owner-preview.yml) | 从第 6 项验收并入库的精确提交重新打包。仅在入库后尚无草稿、Release 或 Tag 时，可手动填写完整标签并勾选授权补发。 |
| [2. 驗證 Windows 便攜包與瀏覽器相容性](../.github/workflows/ai-windows.yml) | 核对当前源码的完整包选 `full` 并指定 `r1`／`r2` 打包规格；这不是选择 GitHub Release 已存的 ZIP。只改启动入口选 `launchers`，只检出源码及测试夹具，验证菜单与启动边界，不打包、不发布。`agy-recovery` 和 `r2` 一起选，在私仓由所有者手动完成 Google 登录备份、隔离及清理复验；本地打包但不上传或发布。 |
| [3. 匯入指定版本的 Google Antigravity](../.github/workflows/import-antigravity.yml) | 按官方版本及固定摘要更新 LFS 内的 Google CLI；必须在私仓由拥有授权的所有者手动确认。 |
| [4. 更新 Cherry 模型資料庫到查詢 BAT](../.github/workflows/update-cherry-models.yml) | 仅更新 `Version_History/AI_API_Get_Models_Cherry_Rules.bat` 内的模型目录与别名；不发版。 |
| [5. 私有 RC 同 Tag 替換（預檢／替換／恢復）](https://github.com/rileyaaa/AI-Portable/actions/workflows/owner-refresh.yml) | 保留给已发布的 `v0.179.0-portable.2-rc.1` 安全回退；已完成替换，不再日常执行。 |
| [6. 双核心升级与发版](core-upgrade.md) | 选 `release` 完成升级、验证、入库和发版。默认 `check` 只验证，两项版本留空查最新稳定版。 |

诊断从 Git 记录可追溯以前的临时测试脚本。仍可在 Windows 的一次性副本中调用 [ci/ai-windows](../ci/ai-windows) 内的定向脚本，例如 `python -I -B -X utf8 ci/ai-windows/public-launchers.py --resize-stream-only` 验证合成终端重绘；其他模式见脚本入口；不再通过往仓库写门铃文件触发。测试夹具及项目回归仍在 [tests/](../tests)。

## 浏览器、Codex 与共用组件

- 浏览器工具仍在 [install-browser.ps1](../tool/automation/install-browser.ps1) 与 [install-browser.py](../tool/automation/install-browser.py)。从便携根目录运行 `tool\python\python.exe -I -B tool\automation\install-browser.py --check` 可只读核对固定版；它不会挑选新版，也不会清空已有浏览器资料。受控安装与固定 Chromium 的版本和摘要以 [versions.json](../tool/automation/versions.json) 及 [browser-manifest.json](../tool/automation/browser-manifest.json) 为准。更新固定版本应在独立维护副本核对官方 Chrome for Testing 下载、完整清单和包内浏览器兼容性，再手动运行第 2 项。没有单独的浏览器自动更新工作流。
- Codex 原版运行时的来源、签名及包内文件按 [.github/maintenance](../.github/maintenance) 的既有脚本核对，需另外验证 Windows 才能交付；不要更新已发布的 R1／R2 资产。
- 发布包内的自编文档模板在 [package/](package/)，与 GitHub 源码说明分开。ZIP 内原入口、`README.md`、`SKILLS.md`、技能入口和厂态还原布局不随本次迁移改变；随包组件、第三方许可证/通知与运行时技能说明继续放在其组件所需的位置。包内 `SKILLS.md` 是按原版本留存的来源说明，其中的历史路径指整理前的源码。

## 同 Tag 换包与回退

确认确有回退需求且得到明确授权后，由仓库所有者手动打开 [第 5 项](https://github.com/rileyaaa/AI-Portable/actions/workflows/owner-refresh.yml)，选 `main`，`mode=rollback`，输入 `release_tag=v0.179.0-portable.2-rc.1`，勾选 `authorized`。它只会用 [原三份资产 ID](releases/README.md#01790-r2-rc1) 恢复标准文件名，并验证原 ZIP 与两份校验文件，不新建 Release 或 Tag。GitHub 不支持三件原子交换；看到发布页切换提示时先不要下载或混用。不要为普通下载、查看旧版或手动清除 Actions 而运行回退。保留 #5、#50259553416 与 #50260520112 的细节，确保现行回退证据可追溯。

## 发布记录与 Actions 保留

以 [版本记录](releases/README.md) 和发布页为索引，保留发版、LFS 入库、验收、校验和独有故障证据。[历史清理已经完成](actions-history.md)，只留下 4 条有实际依赖或独立工件的运行；一次性入口已退役。新发布、标签及 ZIP 替换须另行明确授权。
