# 使用指南

适用 Windows x64、Windows PowerShell 5.1、本地 NTFS。使用发布页的完整 Windows ZIP 和同版 SHA256SUMS，不用源码 ZIP；解压到新目录，不覆盖原包。日常操作以[随包说明](package/README.md)为准；旧发行见[版本记录](releases/README.md)。

## 当前集成

当前主客户端与 Code Mode Host 均为官方 **0.180.0**。发布前须核对运行组件的查找顺序。官方来源与固定内容见[清单](../cores/codex/runtime-manifest.json)。

### Google Antigravity 1.6.4

优先从统一入口启动；不要直接替换包内 EXE。Google 的官方来源及摘要见[清单](../cores/antigravity/antigravity-core.json)。

## 每天使用

- 双击 `启动AI.bat`：**1** Codex，**2** Google，**G** 管理 Google 账号、保存偏好、备份和历史。R3 首次进 Google 可自动保存默认值。R2 首次按 G 保存。每家限一个实例，两家可各开一窗；不要同时写同一项目。
- **智能**是熟悉的日常默认；处理陌生工作区可改**安全**。**YOLO**只对本次操作有效，也不能超越系统与账号权限。它不适合作为日常默认。
- 已有有效官方凭证时沿用。没有时，在终端复制完整官方网址到自己选的浏览器，再按官方流程完成；不要把授权码或 API 密钥发给别人。
- 工作项目放 `work/`。长效模型、思考强度、工作目录与网络设置见[变量与优先级](variables.md)。Google 已登录后如出现输入重影，可打开 G → 4 → T，尝试「减少闪烁（全屏缓冲）」；不保证所有主机、分辨率或终端都一样。
- 本机代理开不开由本次会话决定；保存端口不等同于自动走代理。连不上可以改回直连。授权网页使用你所选浏览器自己的网络和账号，不借用包内自动化的登录状态。

## 登录凭证和换目录

1. 两个客户端及自动化工具正常退出后，再搬工作项目或非私密设置。不要把旧 `cores/`、`tool/`、脚本、缓存或整个个人目录盖到新版。
2. **Codex**：官方网页和账号 JSON 使用分开的快照 `data/codex/auth/auth-browser.json`、`data/codex/auth/auth-account-json.json`；旧版快照在 `home/`。只保留实际用到的快照，别单搬或编辑活动 `home/auth.json`。API 模式在本机私下配置原 Provider 密钥。
3. **Google**：G → 4 → B 可备份或还原单文件 `data/antigravity/auth/auth-google-antigravity.dat`。同机同 Windows 用户的新包可从这一个加密文件还原，无需保留原包，但不会覆盖新包已有效的登录。换机器或 Windows 用户通常重新登录。不要共享这个文件、真实凭证、私密配置、浏览器 Cookie 或会话。
4. 重新打开后用套餐自己的登录状态和一个普通任务确认。命令返回成功不保证云端模型权限、额度、聊天显示或跨机器恢复。

## 诊断、清理和脚本

清理预览会分别统计将还原和删除的文件，并标出工作区、插件或技能中会受影响的文件数。名单中若有需要保留的内容，在最终确认时直接回车取消。

| 入口 | 用途 |
| --- | --- |
| `检查隔离.bat -PackageOnly` | 检查固定路径与摘要及配置格式，不启动 AI；尚未生成的工作数据不是损坏。默认不查用户目录与注册表。 |
| `检查隔离.bat -ScanHostResidue` | 你本次明确同意后，只读固定宿主位置。同名路径不代表由本包写入，也不是一道宿主写入监控。 |
| `清理缓存.bat -WhatIf` | 先看预览。正式执行时未选择的工作区、插件和技能默认保留。键入 RESET 后才清理其他运行数据；历史和浏览器网站登录可能删除，账号备份、现有配置与 PS1 保留。 |
| `检查login_json.bat` | 独立检查 Codex 待导入账号。会访问认证服务；不可读或网络故障不能用来判断应删账号。 |
| `启动AI.bat --codex --version` / `启动AI.bat --antigravity --version` | 核对包内官方核心。Google 的 `login --status` 检查账号，`--antigravity-check` 做不启动会话的环境诊断。 |

清理被占用或发现无法验证的路径时，退出正在用的 AI 和浏览器并按报告核对，不要强删或绕开保护。两个检查和清理入口互不代替。PDF 所需系统 Microsoft C++ 运行库未固定入包，静态通过不代表特定 Windows 的 PDF 转换通过。

在包根打开 CMD，Codex 可以读取 UTF-8 标准输入。Schema 与输出是相对 `work/` 的路径；命令失败先查看退出码。

```bat
启动AI.bat --codex exec --skip-git-repo-check --json --output-schema schema.json --output-last-message result.json < "work\prompt.txt"
```

命令行可显式使用 `--portable-auth=api`、`account_json`、`browser` 或 `menu`。Google 的 `--continue` 续聊，官方 `login` 可用 Ctrl+C 取消；脚本应把 130 作为取消而非成功。用名称续聊遇到未知或同名时，请改用准确 UUID；不会静默另开会话。

## 可选工具

- 共有技能的正式来源和边界见[技能清单](package/sources.md)。SSH 只使用你明确授权的主机及包内文件，[操作见技能](../home/skills/portable-ssh/SKILL.md)。课件辅助也只对你有权处理的页面运行，不自动登录、代交或绕过站点规则，[操作见技能](../home/skills/course-assistant/SKILL.md)。
- 浏览器自动化按任务选择，使用同一个包内 Chromium，不读个人浏览器档案。公开网页读取与允许交互的 Playwright 是两个范围；不要将公开读取权限当登录、表单、上传或运行下载程序的权限。
- 系统若已安装官方 PowerShell 7 且明确授权任务，可从包根运行 `tool/automation/start-powershell7.ps1 -TaskAuthorized -TaskScript work/task.ps1`；不会自动安装 PS7。它是受控的例外，不能替代 Windows PowerShell 5.1 主入口。
- 仓库另备[离线账号格式转换器](../Version_History/AI%20account%20format%20conversion/index.html)，不是必装依赖。它只做格式处理，不能产生缺失凭证、刷新账号或验证服务端；预览隐去字段不改变导出内容。

更多见[目录与权限边界](architecture.md)、[保留的测试证据](testing.md)。没有必要修改 `env.ps1` 或运行底层 EXE 来启动软件。
