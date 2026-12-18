# AI Portable 维护与发版

目前维护已暂停。仓库只维护 `main`。这里列的是维护入口，不是定时作业；普通提交不会触发构建、检查或发布。使用指南见 [usage.md](usage.md)，历史证据见 [development.md](development.md)。

## GitHub Actions 只手动启动

| 项目 | 何时使用 |
|---|---|
| [1. 打包並發佈 AI Portable 私有測試版](../.github/workflows/owner-preview.yml) | 发版专用。仅私有仓库、唯一所有者手动输入本次精确 Tag 并确认授权。只从已验的固定源 SHA 重建，逐一比对 ZIP、文件清单与 Windows 收据；不会重用旧版或其他工作流的附件。不要拿它做普通检查。 |
| [2. 驗證 Windows 便攜包與瀏覽器相容性](../.github/workflows/ai-windows.yml) | 核对完整包选 `full` 和明确版本 `r1`／`r2`。只改启动入口选 `launchers`，只检出源码及测试夹具，验证菜单与启动边界，不打包、不发布。 |
| [3. 匯入指定版本的 Google Antigravity](../.github/workflows/import-antigravity.yml) | 按官方版本及固定摘要更新 LFS 内的 Google CLI；必须在私仓由拥有授权的所有者手动确认。 |
| [4. 更新 Cherry 模型資料庫到查詢 BAT](../.github/workflows/update-cherry-models.yml) | 仅更新 `Version_History/AI_API_Get_Models_Cherry_Rules.bat` 内的模型目录与别名；不发版。 |

诊断从 Git 记录可追溯以前的临时测试脚本。仍可在 Windows 的一次性副本中调用 [ci/ai-windows](../ci/ai-windows) 内的定向脚本，例如 `python -I -B -X utf8 ci/ai-windows/public-launchers.py --resize-stream-only` 验证合成终端重绘；其他模式见脚本入口；不再通过往仓库写门铃文件触发。测试夹具及项目回归仍在 [tests/](../tests)。

## 浏览器、Codex 与共用组件

- 浏览器工具仍在 [install-browser.ps1](../tool/automation/install-browser.ps1) 与 [install-browser.py](../tool/automation/install-browser.py)。从便携根目录运行 `tool\python\python.exe -I -B tool\automation\install-browser.py --check` 可只读核对固定版；它不会挑选新版，也不会清空已有浏览器资料。受控安装与固定 Chromium 的版本和摘要以 [versions.json](../tool/automation/versions.json) 及 [browser-manifest.json](../tool/automation/browser-manifest.json) 为准。更新固定版本应在独立维护副本核对官方 Chrome for Testing 下载、完整清单和包内浏览器兼容性，再手动运行第 2 项。没有单独的浏览器自动更新工作流。
- Codex 原版运行时的来源、签名及包内文件按 [.github/maintenance](../.github/maintenance) 的既有脚本核对，需另外验证 Windows 才能交付；不要更新已发布的 R1／R2 资产。
- 发布包内的自编文档模板在 [package/](package/)，与 GitHub 源码说明分开。ZIP 内原入口、`README.md`、`SKILLS.md`、技能入口和厂态还原布局不随本次迁移改变；随包组件、第三方许可证/通知与运行时技能说明继续放在其组件所需的位置。包内 `SKILLS.md` 是按原版本留存的来源说明，其中的历史路径指整理前的源码。

## 发布记录与 Actions 保留

以 [版本记录](releases/README.md) 和发布页为索引，保留 R1／R2 发布运行、验证和关联校验。Actions 只清理能确认不承担发布或故障取证作用的单笔重复、取消或废弃任务。停止使用会删除全部已结束记录的旧入口；不要因为记录较旧或尚未读过就删除。新发布、标签及 ZIP 替换须另行明确授权。
